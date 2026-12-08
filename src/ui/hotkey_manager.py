"""
快捷鍵管理模組
處理 pynput 鍵盤監聽、快捷鍵捕捉邏輯

## 命名空間隔離

系統維護兩個獨立快捷鍵命名空間：**技能** 與 **指令**（指令頁，含
指令下特定名稱）。相同按鍵可同時指定給一個技能與一個指令：

- 設定時互不清除 —— 衝突清除僅在同一命名空間內執行
- 觸發時也不互斥 —— 同一按鍵兩邊都綁了，技能與指令會一起觸發

## 執行緒安全

pynput Listener 在 daemon thread 執行，所有 UI 操作
必須透過 `app.after(0, func)` 排回 Qt 主執行緒執行。
禁止在此模組中直接操作任何 Qt widget。
"""

from pynput import keyboard
from src.ui.theme import AppTheme


# 右側數字鍵區（numpad）Windows virtual-key code → 顯示名稱
# pynput 在某些狀態下（Num Lock off 或特定按鍵）回傳 KeyCode(char=None, vk=..)
# 直接 str(None) 會變成 "None" / .upper() 成 "NONE"，無法作為快捷鍵使用
_NUMPAD_VK_LABELS = {
    96:  "NUM0", 97:  "NUM1", 98:  "NUM2", 99:  "NUM3", 100: "NUM4",
    101: "NUM5", 102: "NUM6", 103: "NUM7", 104: "NUM8", 105: "NUM9",
    106: "NUM*", 107: "NUM+", 109: "NUM-", 110: "NUM.", 111: "NUM/",
}

_APP_FILTER_BLOCKED_MSG = "目前視窗不是指定的目標視窗，快捷鍵未觸發"


def _key_to_name(key, listener=None) -> str:
    """將 pynput Key / KeyCode 轉為穩定的名稱字串。

    優先順序：
      1. Key.name（特殊鍵：f1 / space / ctrl_l / …）
      2. VK 對應的 numpad 標籤（NUM0..9 / NUM+ / …）
      3. 一般字元鍵 → 先用 listener.canonical() 還原「沒按修飾鍵時」的字元
      4. KeyCode.char（拿不到 listener 時的退路）
      5. fallback "VK{vk}"，完全無法辨識則回 "UNKNOWN"

    ## 為什麼第 3 步要正規化

    pynput 回報的 char **跟著當下修飾鍵狀態跑**：它內部用
    `GetAsyncKeyState(SHIFT/CTRL/ALT)` 組出 (shift, ctrl, alt)，再用那個
    組合去查不同的鍵盤佈局表。所以按住修飾鍵時同一顆實體鍵會變臉：

        綁的鍵   無修飾   +Shift   +Ctrl       +Alt
          1       '1'      '!'      None       '1'
          a       'a'      'A'      ''     'a'
          /       '/'      '?'      None       '/'

    直接拿它去查技能，使用者只要按著 Ctrl（或對數字／符號鍵按著 Shift）
    就查不到、技能不會觸發。字母 +Shift 之所以沒事，是因為查詢時兩邊都
    `.lower()`，`'A'` 剛好被救回來 —— 那是運氣，不是設計。

    `canonical()` 用 scan code 去查「無修飾」那張表，正是我們要的。

    ## 為什麼不整顆 key 丟進 canonical()

    那樣會壞掉兩種鍵（實測）：

    - `Key.f1` → `KeyCode(vk=112)`，`.name` 變成 None，名稱會從 "f1" 變
      "VK112"，**所有 F 鍵的既有綁定全失效**
    - `NUM+` → `'+'`，vk 被丟掉，會跟主鍵盤的 `+` 撞在一起

    所以先擋掉有 `.name` 的與 numpad，剩下的一般字元鍵才正規化。

    Args:
        key:      pynput 的 Key / KeyCode
        listener: 正在監聽的 keyboard.Listener（提供 canonical）；
                  None 時退回未正規化的行為

    Returns:
        穩定的按鍵名稱
    """
    name = getattr(key, "name", None)
    if name:
        return name
    vk = getattr(key, "vk", None)
    if vk in _NUMPAD_VK_LABELS:
        return _NUMPAD_VK_LABELS[vk]

    # 一般字元鍵：還原成沒按修飾鍵時的字元
    if listener is not None:
        try:
            canon = listener.canonical(key)
            canon_char = getattr(canon, "char", None)
            if canon_char:
                return canon_char
        except Exception:
            pass  # 佈局查詢失敗 → 退回原始 char，至少維持舊行為

    char = getattr(key, "char", None)
    if char:
        return char
    return f"VK{vk}" if vk else "UNKNOWN"


class HotkeyManager:
    """快捷鍵管理器"""

    def __init__(self, app):
        self.app = app
        self.enabled = True
        self.waiting_for = None
        self.waiting_name = None
        # _key_to_name 需要它做 canonical()（還原修飾鍵影響前的字元）
        self._listener = None

    def start(self):
        """啟動鍵盤監聽"""
        listener = keyboard.Listener(on_press=self._on_key_press)
        listener.daemon = True
        listener.start()
        self._listener = listener

    def begin_capture(self, skill_id, skill_name):
        """開始捕捉快捷鍵（進入捕捉模式）

        前置條件：目前不在捕捉模式（waiting_for 為 None）
        後置效果：
          - waiting_for 設為 skill_id（技能 ID，或指令頁的
            cmd_key / "cmd_key::name"）
          - enabled 設為 False（暫停正常快捷鍵觸發）
          - header 顯示等待提示（ACCENT_YELLOW）

        Args:
            skill_id:   目標技能 ID，或指令頁的快捷鍵目標字串
            skill_name: 顯示名稱（用於提示訊息）
        """
        self.waiting_for = skill_id
        self.waiting_name = skill_name
        self.enabled = False
        self.app.header.show_hotkey_hint(
            f"⌨️ 請按下 '{skill_name}' 的快捷鍵...",
            AppTheme.ACCENT_YELLOW,
        )

    def _app_filter_blocks(self) -> bool:
        """快捷鍵限定：已啟用且前景視窗 exe 不符目標時回 True（應忽略此次觸發）。

        只在「已比對到註冊快捷鍵之後」才呼叫，平常按鍵不付出查前景的成本。
        僅用 ctypes（window_enum），無 Qt，於 pynput daemon thread 安全。
        未啟用或未設定目標時一律放行（回 False）。
        """
        if not getattr(self.app, "hotkey_app_filter_enabled", False):
            return False
        target = (getattr(self.app, "hotkey_app_target_exe", "") or "").lower()
        if not target:
            return False
        try:
            from src.infrastructure.window_enum import get_foreground_exe
            return get_foreground_exe() != target
        except Exception:
            return False  # 查詢失敗時不阻擋，避免快捷鍵整個失效

    def _notify_app_filter_blocked(self):
        """快捷鍵限定攔截觸發時提示使用者（需排回主執行緒才能碰 Qt toast）"""
        self.app.after(0, lambda: self.app.toast.show(_APP_FILTER_BLOCKED_MSG, "warning"))

    def _on_key_press(self, key):
        """按鍵處理（pynput daemon thread 回呼）

        觸發邏輯（技能／指令兩個命名空間不互斥，同一按鍵命中兩者
        時會一起觸發）：
          1. 捕捉模式：waiting_for 非 None 時路由到 _capture_hotkey
          2. 分別查出兩個命名空間是否命中這次按鍵：
             skill_manager.get_skill_by_hotkey() /
             config_manager.get_command_hotkey_target()（僅在有 command_page
             且指令頁「啟用快捷鍵觸發」總開關開啟時才查詢）
          3. 兩者皆未命中則直接返回，平常按鍵不付出查前景的成本
          4. 只要至少一個命中，才呼叫一次 _app_filter_blocks()；若被攔截，
             只提示一次（_notify_app_filter_blocked）後返回，不會對每個
             命中的命名空間各自重複檢查、各自跳一次 toast
          5. 未被攔截時，對每個命中的命名空間各自分派觸發，彼此互不影響
        所有 UI 操作均透過 app.after(0, ...) 排回 Qt 主執行緒。
        """
        if self.waiting_for is not None:
            self._capture_hotkey(key)
            return

        if not self.enabled:
            return

        try:
            key_name = _key_to_name(key, self._listener)

            skill_id = self.app.skill_manager.get_skill_by_hotkey(key_name)

            cmd_page = getattr(self.app, "command_page", None)
            cmd_target = None
            if cmd_page is not None and self.app.config_manager.get_command_hotkeys_enabled():
                cmd_target = self.app.config_manager.get_command_hotkey_target(key_name)

            if not (skill_id or cmd_target):
                return

            if self._app_filter_blocks():
                self._notify_app_filter_blocked()
                return

            if skill_id:
                self.app.after(
                    0, lambda sid=skill_id: self.app.window_manager.trigger_skill(sid)
                )
            if cmd_target:
                cmd_key, name = cmd_target
                self.app.after(
                    0, lambda ck=cmd_key, nm=name: cmd_page.trigger_hotkey(ck, nm)
                )
        except Exception as e:
            import sys
            print(f"[HotkeyManager] _on_hotkey error: {e}", file=sys.stderr)

    def _capture_hotkey(self, key):
        """捕捉按鍵並設定（支援技能／指令）"""
        if self.waiting_for is None:
            return

        try:
            key_name = _key_to_name(key, self._listener)
            key_str = key_name.upper()

            waiting_id = self.waiting_for
            waiting_name = self.waiting_name

            # 判斷是技能／指令（指令為獨立命名空間，僅在非技能時才判定）
            # 指令的 waiting_id 由 CommandPageV2.parse_hotkey_target 解析：
            # 純 cmd_key → 指令層級（MRU 觸發）；"cmd_key::name" → 該指令下特定名稱專屬
            is_skill = self.app.skill_manager.get_skill(waiting_id) is not None
            cmd_page = getattr(self.app, "command_page", None)
            command_target = (
                cmd_page.parse_hotkey_target(waiting_id)
                if (not is_skill and cmd_page is not None)
                else None
            )
            is_command = command_target is not None

            if is_skill:
                # 先清掉其他技能的同一按鍵（技能與指令互相獨立，不互相清除）
                for sid, skill in self.app.skill_manager.get_all_skills().items():
                    if skill.get("hotkey") == key_str and sid != waiting_id:
                        skill["hotkey"] = ""
                        self.app.after(
                            0, lambda s=sid: self.app.update_hotkey_display(s, "", False)
                        )

                # 再設定目標技能
                skill = self.app.skill_manager.get_skill(waiting_id)
                skill["hotkey"] = key_str
                self.app.after(
                    0,
                    lambda wid=waiting_id, ks=key_str: (
                        self.app.update_hotkey_display(wid, ks, True),
                        self.app.auto_save_current_profile(),
                    ),
                )

            elif is_command:
                # 設定指令快捷鍵（獨立命名空間，去重交給 config_manager 處理；
                # 指令層級與特定名稱層級共用同一份去重池，見 ConfigManager 註解）
                cmd, name = command_target
                if name:
                    self.app.config_manager.set_command_name_hotkey(cmd.key, name, key_str)
                else:
                    self.app.config_manager.set_command_hotkey(cmd.key, key_str)
                self.app.after(0, cmd_page.refresh_hotkey_badges)

            self.app.after(
                0,
                lambda wn=waiting_name, ks=key_str: self.app.header.show_hotkey_hint(
                    f"✓ '{wn}' 設定為 {ks}",
                    AppTheme.ACCENT_GREEN,
                ),
            )
            self.app.after(2000, self.app.header.clear_hotkey_hint)

            self.waiting_for = None
            self.waiting_name = None
            self.enabled = True

        except Exception as e:
            self.app.after(
                0,
                lambda err=e: self.app.header.show_hotkey_hint(
                    f"✗ 設定失敗: {err}",
                    AppTheme.ACCENT_RED,
                ),
            )
            self.app.after(3000, self.app.header.clear_hotkey_hint)
            self.waiting_for = None
            self.waiting_name = None
            self.enabled = True
