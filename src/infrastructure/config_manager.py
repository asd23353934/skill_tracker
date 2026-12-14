"""
配置管理模組
處理配置文件的讀寫、配置檔案的管理
"""

import json
import logging
import os
import shutil

from src.infrastructure.helpers import (
    BAD_FILENAME_CHARS, RESERVED_WINDOWS_NAMES, atomic_write_json, user_data_path,
)

logger = logging.getLogger(__name__)

# 檔名長度上限（NTFS 單一 component 限 255；保留 .json 副檔名 + 安全 buffer）
_MAX_FILENAME_LEN = 200

# 指令頁「最近使用的玩家名稱」清單上限
_MAX_RECENT_COMMAND_NAMES = 20


def promote_recent(names: list[str], name: str,
                   cap: int = _MAX_RECENT_COMMAND_NAMES) -> list[str]:
    """把 name 提到清單最前、去重、截斷到 cap（純函式，供指令頁名稱記憶用）

    Args:
        names: 既有清單（最近在前）
        name: 要加入 / 提前的名稱（呼叫端應已去前後空白）
        cap: 清單長度上限

    Returns:
        新清單（最近在前、無重複、長度 ≤ cap）；name 為空字串時不新增、僅回傳去重後的既有清單
    """
    result = [name] if name else []
    for n in names:
        if n and n != name and n not in result:
            result.append(n)
    return result[:cap]


class ConfigManager:
    """配置管理器"""
    
    # ── user 可變區預設值（_load_or_migrate_user_config + strip script 共用） ──
    DEFAULT_USER_SETTINGS = {
        "player_name":          "玩家1",
        "skill_start_x":        200,
        "skill_start_y":        200,
        "enable_sound":         True,                  # 舊版相容（= 完成或提前任一開啟）
        "enable_end_sound":     True,                  # 完成提示音開關
        "enable_alert_sound":   True,                  # 提前提示音開關
        "sound_volume":         100,
        "window_size":          96,                    # 大
        "alert_before_seconds": 10,
        "hint_position_x":      0,
        "hint_position_y":      0,
        "global_sound":         "alert_urgent.wav",    # 緊急提示
        "global_alert_sound":   "alert_urgent.wav",
        "hotkey_app_filter_enabled": False,            # 快捷鍵僅在指定視窗前景時觸發
        "hotkey_app_target_exe":     "",               # 目標程式 exe（小寫 basename）
        "hotkey_app_target_label":   "",               # 目標視窗顯示標題
        "command_hotkeys_enabled":  True,              # 指令頁快捷鍵觸發總開關
        "command_hotkey_overlay_enabled": False,       # 指令頁「顯示快捷鍵小窗」勾選狀態
        "messages":             [],                    # 複製訊息頁：使用者存的訊息（新的在前）
        "countdown_urgent_color":     True,            # 倒數小窗最後階段文字警示色
        "skill_window_click_through": False,           # 倒數小窗滑鼠穿透（按住 Ctrl+Shift 暫時解除）
        "last_seen_version":    "",                    # 看過「這次更新」的版本；"" = 全新安裝
        "skill_voice_texts":       {},                 # 技能自訂語音（完成）：skill_id → 文字
        "skill_alert_voice_texts": {},                 # 技能自訂語音（提前提示）：skill_id → 文字
        "skill_name_overrides":    {},                 # 技能自訂名稱：skill_id → 名稱
        "skill_icon_overrides":    {},                 # 技能自訂圖示：skill_id → skill_icons/ 內的檔名
        "item_prices":          {},                    # 收支頁單價記憶：item_id → 單價
        "training_level":       0,                     # 藥水挑選器的練功等級門檻（0 = 未設定）
        "current_profile":      "預設配置",
    }

    # 一次性遷移清單：v4.10.2 以前寫在 _internal/ 的 user 檔。
    #
    # **凍結於 v4.11.0，不要因為「一致性」而擴充。** 之後新增的 user 檔從第一天就
    # 寫在 user_dir，從來沒進過 _internal/，加進來只是雜訊。新增 user 檔要改的是
    # helpers.USER_DATA_FILES / USER_DATA_DIRS（打包排除清單）。
    #
    # 不標記「是否為目錄」—— 那是搬遷時 stat 一下就知道的事，多帶一個旗標等於多
    # 一個會填錯的地方，而填錯的後果是 copy2 對目錄拋例外被 except 吞掉、該份
    # 使用者資料在升級時靜默消失。
    _LEGACY_MIGRATION_ENTRIES = (
        'config_user.json',
        'potion_autosave.json',
        'profiles',
        'potion_saves',
    )

    def __init__(self, config_path, user_dir=None):
        """
        Args:
            config_path: config.json 路徑（靜態唯讀區；打包後在 PyInstaller bundle 內）
            user_dir:    user 可變區目錄；**省略時取 `user_data_path("")`（exe 同層 /
                         開發模式的專案根）**，也就是正確的落點。只有測試需要明確傳入
                         tmp 目錄。

                         預設值刻意不是「與 config.json 同層」—— 那正是 v4.10.2 出事
                         的位置（config.json 在 `_internal/`，該目錄每次更新會被 ZIP
                         逐檔覆寫，user 檔放進去會被洗成預設值）。讓「忘記傳」的結果
                         是安全的，而不是重演該 bug。
        """
        self.config_path = config_path
        self.user_dir = user_dir or user_data_path("")
        self.user_config_path = self._user_path('config_user.json')

        # user 目錄搬家後，先把舊位置（config.json 同層）的既有資料接過來
        self._migrate_legacy_user_dir(os.path.dirname(config_path))

        self.config = self._load_config()
        # 載入 user 可變區（settings），覆蓋 in-memory config
        self._load_or_migrate_user_config()

        # 分離出 skills 和 items（只讀，不會被保存）
        self.initial_skills = self.config.get('skills', [])
        self.initial_items = self.config.get('items', [])
        # 覆寫是就地改寫元資料，套下去之前先記住出廠值（「還原預設」要用）
        self._factory_appearance = {
            entry['id']: (entry.get('name', ''), entry.get('icon', ''))
            for entry in list(self.initial_skills) + list(self.initial_items)
            if entry.get('id')
        }
        # 使用者自訂名稱 / 圖示（全域）就地套到元資料上，讓下游一律讀到生效後的值
        self._apply_appearance_overrides()

        self.profiles_dir = self._user_path('profiles')
        self._ensure_profiles_dir()

    def _user_path(self, name: str) -> str:
        """組出 user 可變區內某個檔案 / 目錄的路徑

        所有 user 檔一律經此取得路徑，`self.user_dir` 只在這裡被 join 一次，
        避免各處散落字面量而漏掉某一支沒跟著搬家。
        """
        return os.path.join(self.user_dir, name)

    def _migrate_legacy_user_dir(self, legacy_dir: str):
        """把舊版寫在 config.json 同層的 user 資料複製到 self.user_dir（一次性）。

        v4.10.2 以前打包版把 config_user.json / profiles/ 等寫進 PyInstaller 的
        `_internal/`（= config.json 同層），每次更新解壓都會被 ZIP 內容覆蓋。
        改用 exe 同層後，這裡負責把既有資料接過來，讓升級的使用者不會掉設定。

        只在目標不存在時複製（絕不覆蓋新位置已有的資料）；用 copy 而非 move，
        舊檔留著也無害 —— 目標一旦存在就不會再搬。

        Args:
            legacy_dir: 舊落點（config.json 同層）；與 user_dir 相同時整段跳過
        """
        if os.path.abspath(self.user_dir) == os.path.abspath(legacy_dir):
            return
        for name in self._LEGACY_MIGRATION_ENTRIES:
            src = os.path.join(legacy_dir, name)
            dst = self._user_path(name)
            if not os.path.exists(src) or os.path.exists(dst):
                continue
            try:
                os.makedirs(self.user_dir, exist_ok=True)
                # 是檔是目錄由來源決定，不靠額外旗標（填錯會靜默吃掉整份資料）
                copy = shutil.copytree if os.path.isdir(src) else shutil.copy2
                copy(src, dst)
                logger.info("user 資料已從舊位置遷移：%s → %s", src, dst)
            except Exception:
                logger.exception("user 資料遷移失敗：%s → %s", src, dst)

    def _load_config(self):
        """載入配置文件"""
        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            print(f"無法載入 config.json: {e}")
            raise

    def _load_or_migrate_user_config(self):
        """user 可變區（settings）分檔載入。

        三種情境：
        1. config_user.json 已存在 → 讀入後覆蓋 self.config['settings']
        2. config_user.json 不存在 + config.json 已被 strip（含 _user_data_stripped）
           → 建空白 user 檔（settings 用 DEFAULT_USER_SETTINGS）
        3. config_user.json 不存在 + config.json 仍含 user data（migration from
           pre-split 版本） → 從現有 self.config 抽出 settings 寫成 user 檔

        舊版的 monsters / overlays 欄位（怪物重生 / 浮動圖片，功能已移除）
        讀到就忽略，不再寫回 user 檔。
        """
        if os.path.exists(self.user_config_path):
            try:
                with open(self.user_config_path, 'r', encoding='utf-8') as f:
                    user = json.load(f)
                if isinstance(user.get('settings'), dict):
                    self.config['settings'] = user['settings']
                return
            except Exception as e:
                print(f"無法載入 config_user.json: {e}")
                # 故障時退回 fresh 邏輯（下面）

        # 第一次跑：判斷 config.json 來源
        if self.config.get('_user_data_stripped') is True:
            # fresh install：settings 的個人欄位不可信，改用 default
            self.config['settings'] = dict(self.DEFAULT_USER_SETTINGS)
        # else: pre-split 版本升上來，self.config 內的 settings
        # 即為 user data，直接持有；接著寫成 user 檔保留下來
        self._write_user_config()

    def _write_user_config(self):
        """把 self.config 的 settings 寫成 config_user.json。"""
        user = {
            'settings': self.config.get('settings', {}),
        }
        try:
            atomic_write_json(self.user_config_path, user)
            return True
        except Exception:
            logger.exception("保存 config_user.json 失敗")
            return False

    def _ensure_profiles_dir(self):
        """確保配置檔案目錄存在"""
        if not os.path.exists(self.profiles_dir):
            os.makedirs(self.profiles_dir)

    def save(self):
        """儲存設定（只寫 config_user.json；config.json 保持磁碟原樣）"""
        return self._write_user_config()
    
    def get(self, key, default=None):
        """獲取配置值"""
        return self.config.get(key, default)
    
    def get_settings(self, key, default=None):
        """獲取設定值"""
        return self.config.get('settings', {}).get(key, default)
    
    def set_settings(self, key, value):
        """設定設定值"""
        if 'settings' not in self.config:
            self.config['settings'] = {}
        self.config['settings'][key] = value

    def get_recent_command_names(self) -> list[str]:
        """取得舊版共用「最近使用玩家名稱」清單（legacy）

        自 command-name-chips 起，名稱改為 per-command 儲存（見 get_command_names）；
        本方法保留為「整個 command_names map 不存在」時的唯讀 fallback 來源。
        缺鍵時回空清單（向後相容舊 config_user.json）；防禦性過濾非字串元素。
        """
        names = self.get_settings('command_recent_names', [])
        if not isinstance(names, list):
            return []
        return [n for n in names if isinstance(n, str) and n]

    # ── 指令頁 per-command 名稱（settings.command_names: {key: [name, ...]}）──

    def get_command_names(self, key: str) -> list[str]:
        """取得某指令的名稱清單（最近在前）

        升級相容（per-key fallback）：未曾寫入過的 key（不在 command_names map 中）
        以舊版共用 command_recent_names 作為唯讀初始來源；一旦該 key 被寫入（含被刪到空），
        即以 map 內的值為準、不再回填舊清單。fallback 判斷以「key 是否在 map 中」為準，
        而非「map 是否存在」——否則對任一指令的首次刪除會連帶清空其他尚未操作指令的繼承名單。
        非字串元素一律過濾。

        Args:
            key: 指令 key（_Command.key）

        Returns:
            該指令的名稱清單；key 非法回空清單
        """
        if not isinstance(key, str) or not key:
            return []
        m = self.get_settings('command_names')
        if not isinstance(m, dict) or key not in m:
            # 此 key 從未寫入 → 舊共用清單作為該指令的初始來源（read-only）
            return self.get_recent_command_names()
        names = m.get(key)
        if not isinstance(names, list):
            return []
        return [n for n in names if isinstance(n, str) and n]

    def _set_command_names(self, key: str, names: list[str]):
        """寫入某指令的名稱清單到 settings.command_names 並持久化"""
        m = self.get_settings('command_names')
        if not isinstance(m, dict):
            m = {}
        m[key] = names
        self.set_settings('command_names', m)
        self.save()

    def add_command_name(self, key: str, name: str) -> list[str]:
        """為某指令記住一個名稱：去空白、提到最前、去重、截斷上限，持久化

        名稱含「#代碼」原樣保存。名稱為空白或 key 非法則不動作。

        Returns:
            更新後清單（供 UI 直接刷新）
        """
        if not isinstance(key, str) or not key:
            return []
        name = (name or "").strip()
        if not name:
            return self.get_command_names(key)
        new_list = promote_recent(self.get_command_names(key), name)
        self._set_command_names(key, new_list)
        return new_list

    def remove_command_name(self, key: str, name: str) -> list[str]:
        """從某指令的名稱清單移除一個名稱，持久化

        連帶清除該名稱專屬的快捷鍵（避免孤兒綁定佔用按鍵卻永遠觸發不到）。

        Returns:
            更新後清單
        """
        if not isinstance(key, str) or not key:
            return []
        new_list = [n for n in self.get_command_names(key) if n != name]
        self._set_command_names(key, new_list)
        if self.get_command_name_hotkey(key, name):
            self.set_command_name_hotkey(key, name, "")
        return new_list

    def rename_command_name(self, key: str, old: str, new: str) -> list[str]:
        """就地把某指令清單中的 old 改名為 new（去空白），持久化

        new 為空白 → 視為刪除 old；new 與既有重複 → 去重（保留最前出現）；
        old 不在清單時，new 非空則當作新增。old 的專屬快捷鍵會跟著遷移到 new
        （new 本身已有快捷鍵則保留 new 的，old 的直接捨棄，避免覆蓋使用者剛設定的）。

        Returns:
            更新後清單
        """
        if not isinstance(key, str) or not key:
            return []
        new = (new or "").strip()
        current = self.get_command_names(key)
        if old not in current:
            return self.add_command_name(key, new) if new else current
        if not new:
            return self.remove_command_name(key, old)
        # 以 new 取代 old 的位置，再去重（dict.fromkeys 保序）並濾空、截斷上限
        replaced = [new if n == old else n for n in current]
        new_list = [n for n in dict.fromkeys(replaced) if n][:_MAX_RECENT_COMMAND_NAMES]
        self._set_command_names(key, new_list)
        old_hotkey = self.get_command_name_hotkey(key, old)
        if old_hotkey and old != new:
            if not self.get_command_name_hotkey(key, new):
                self.set_command_name_hotkey(key, new, old_hotkey)
            self.set_command_name_hotkey(key, old, "")
        return new_list

    # ── 指令頁快捷鍵（獨立命名空間，僅指令彼此之間去重，不與技能比對衝突）──
    # 同一按鍵若同時綁在技能上，HotkeyManager 觸發時兩個命名空間不互斥，
    # 該按鍵會讓技能與指令一起觸發。
    #
    # 兩層儲存：
    #   settings.command_hotkeys      = {cmd_key: KEY}             指令層級（無名稱／MRU 觸發）
    #   settings.command_name_hotkeys = {cmd_key: {name: KEY}}     特定名稱專屬（needs_name 指令）
    # 兩層共用同一份按鍵去重池：設定其中一筆時，會清掉另一層裡值相同的按鍵，
    # 確保同一實體按鍵在指令命名空間裡只對應唯一一個觸發目標。

    def get_command_hotkeys_enabled(self) -> bool:
        """指令快捷鍵總開關（settings.command_hotkeys_enabled）；預設啟用

        關閉時只影響「觸發」（HotkeyManager 按鍵比對階段直接跳過指令命名空間），
        不影響設定／清除快捷鍵本身 —— 關閉狀態下一樣能綁鍵，重新啟用立刻生效。
        """
        return bool(self.get_settings('command_hotkeys_enabled', True))

    def set_command_hotkeys_enabled(self, enabled: bool) -> None:
        self.set_settings('command_hotkeys_enabled', bool(enabled))
        self.save()

    def get_command_hotkey_overlay_enabled(self) -> bool:
        """指令頁「顯示快捷鍵小窗」的勾選狀態；預設不顯示

        小窗是切回遊戲時的常駐對照窗，開著它的人下次啟動也還是要它 —— 不記住
        就變成每開一次程式都得重勾一次。
        """
        return bool(self.get_settings('command_hotkey_overlay_enabled', False))

    def set_command_hotkey_overlay_enabled(self, enabled: bool) -> None:
        self.set_settings('command_hotkey_overlay_enabled', bool(enabled))
        self.save()

    # ── 更新後「這次更新」提示（settings.last_seen_version）────────

    def get_last_seen_version(self) -> str | None:
        """最後看過「這次更新」的版本號

        Returns:
            版本字串；"" = 全新安裝（沒有上一版可比，不跳提示）；
            None = 設定檔沒有這個 key（從加入此功能前的版本升上來）
        """
        value = self.get_settings('last_seen_version')
        return value if isinstance(value, str) else None

    def set_last_seen_version(self, ver: str) -> None:
        self.set_settings('last_seen_version', str(ver))
        self.save()

    # ── 技能自訂語音（settings.skill_voice_texts / skill_alert_voice_texts）──

    @staticmethod
    def _voice_texts_key(alert: bool) -> str:
        return 'skill_alert_voice_texts' if alert else 'skill_voice_texts'

    def get_skill_voice_texts(self, *, alert: bool) -> dict[str, str]:
        """技能自訂語音文字 { skill_id: 文字 }（全域、跨配置）；格式不對的項目一律丟棄"""
        raw = self.get_settings(self._voice_texts_key(alert))
        if not isinstance(raw, dict):
            return {}
        return {
            sid: text.strip() for sid, text in raw.items()
            if isinstance(sid, str) and isinstance(text, str) and text.strip()
        }

    def set_skill_voice_text(self, skill_id: str, text: str, *, alert: bool) -> None:
        """設定某技能的自訂語音文字；空字串＝移除（回到念技能名稱）"""
        texts = self.get_skill_voice_texts(alert=alert)
        text = (text or "").strip()
        if text:
            texts[skill_id] = text
        else:
            texts.pop(skill_id, None)
        self.set_settings(self._voice_texts_key(alert), texts)
        self.save()

    # ── 技能外觀覆寫（settings.skill_name_overrides / skill_icon_overrides）──
    #
    # 全域、跨配置：改一次所有配置都跟著變（刻意不放 profiles/ —— 名稱與圖示是
    # 「這個技能長什麼樣」，不是「這份配置怎麼用它」）。
    #
    # 靜態區（config.json 的 skills / items）保持唯讀不動；覆寫在
    # `_apply_appearance_overrides()` 套到 initial_skills / initial_items 上，
    # SkillLoader 與 SkillRepository 都從那裡取資料，因此兩邊自動一致。

    SKILL_NAME_MAX_LEN = 12          # 自訂名稱上限（原始資料最長 9 字）

    def get_skill_name_overrides(self) -> dict[str, str]:
        """技能自訂名稱 { skill_id: 名稱 }；格式不對或空白的項目一律丟棄"""
        raw = self.get_settings('skill_name_overrides')
        if not isinstance(raw, dict):
            return {}
        return {
            sid: name.strip()[:self.SKILL_NAME_MAX_LEN]
            for sid, name in raw.items()
            if isinstance(sid, str) and sid
            and isinstance(name, str) and name.strip()
        }

    def get_skill_icon_overrides(self) -> dict[str, str]:
        """技能自訂圖示 { skill_id: 檔名 }；檔名帶路徑成分的項目一律丟棄

        值是 `skill_icons/` 內的純檔名。磁碟上的 config_user.json 使用者改得到，
        所以這裡也擋 path traversal —— 與 SkillPixmapCache 同一個理由。
        """
        raw = self.get_settings('skill_icon_overrides')
        if not isinstance(raw, dict):
            return {}
        out: dict[str, str] = {}
        for sid, filename in raw.items():
            if not (isinstance(sid, str) and sid and isinstance(filename, str)):
                continue
            name = filename.strip()
            if not name or os.path.basename(name) != name or name in ('.', '..'):
                continue
            out[sid] = name
        return out

    def set_skill_name_override(self, skill_id: str, name: str) -> None:
        """設定某技能的自訂名稱；空字串＝移除（回到 config.json 的原始名稱）"""
        overrides = self.get_skill_name_overrides()
        name = (name or "").strip()[:self.SKILL_NAME_MAX_LEN]
        if name:
            overrides[skill_id] = name
        else:
            overrides.pop(skill_id, None)
        self.set_settings('skill_name_overrides', overrides)
        self.save()

    def set_skill_icon_override(self, skill_id: str, filename: str) -> None:
        """設定某技能的自訂圖示檔名；空字串＝移除（回到 images/ 的原始圖示）"""
        overrides = self.get_skill_icon_overrides()
        filename = (filename or "").strip()
        if filename:
            overrides[skill_id] = filename
        else:
            overrides.pop(skill_id, None)
        self.set_settings('skill_icon_overrides', overrides)
        self.save()

    def get_factory_appearance(self, skill_id: str) -> tuple[str, str]:
        """config.json 內的原始 (名稱, 圖示檔名)；查無此技能回 ("", "")

        覆寫是就地改寫元資料，所以生效後再從元資料是讀不到原始值的 ——
        「還原預設」一律從這份啟動時的快照取。
        """
        return self._factory_appearance.get(skill_id, ("", ""))

    def _apply_appearance_overrides(self) -> None:
        """把自訂名稱 / 圖示套到 initial_skills / initial_items 的元資料上。

        就地改寫 dict（`self.config['skills']` 的同一批物件）—— `save()` 只寫
        config_user.json，config.json 的磁碟內容不受影響。

        自訂圖示會多帶一個 `icon_custom: True`，讓 SkillPixmapCache 知道該去
        `skill_icons/` 而不是 `images/` 找檔。
        """
        names = self.get_skill_name_overrides()
        icons = self.get_skill_icon_overrides()
        if not names and not icons:
            return
        for entry in list(self.initial_skills) + list(self.initial_items):
            sid = entry.get('id')
            if not sid:
                continue
            if sid in names:
                entry['name'] = names[sid]
            if sid in icons:
                entry['icon'] = icons[sid]
                entry['icon_custom'] = True

    # ── 練功等級（settings.training_level）────────────────────

    def get_training_level(self) -> int:
        """藥水挑選器用的練功等級；未設定或不合法回 0

        用途是濾掉回復量太小、該等級根本用不上的藥水。0 表示沒設定過，
        呼叫端自行決定預設值。
        """
        try:
            level = int(self.get_settings('training_level') or 0)
        except (TypeError, ValueError):
            return 0
        return level if 1 <= level <= 200 else 0

    def set_training_level(self, level) -> bool:
        """記住練功等級；超出 1–200 視為清除。有變更才寫檔並回 True"""
        try:
            value = int(level)
        except (TypeError, ValueError):
            return False
        if not 1 <= value <= 200:
            value = 0
        if self.get_training_level() == value:
            return False
        self.set_settings('training_level', value)
        self.save()
        return True

    # ── 收支頁單價記憶（settings.item_prices）─────────────────

    def get_item_prices(self) -> dict[int, int]:
        """道具單價記憶 { item_id: 單價 }（全域、跨配置共用）

        選地圖帶出掉落時用來回填單價 —— 使用者改過一次就不用每次重打。
        市場價只有使用者自己知道（Artale 拍賣關閉後沒有可抓的行情），所以這份
        記憶會蓋過道具自帶的 NPC 收購價（NPC 價是遊戲定值，卷軸一律 1 元）。

        JSON 的鍵一律是字串，這裡轉回 int；轉不動或非正數的項目一律丟棄。
        """
        raw = self.get_settings('item_prices')
        if not isinstance(raw, dict):
            return {}
        out: dict[int, int] = {}
        for key, value in raw.items():
            try:
                item_id, price = int(key), int(value)
            except (TypeError, ValueError):
                continue
            if item_id > 0 and price > 0:
                out[item_id] = price
        return out

    def set_item_price(self, item_id, price) -> bool:
        """記住某道具的單價；price <= 0 ＝ 清掉該筆記憶

        Returns:
            True 表示有寫入變更（值有變），False 表示 item_id 不合法或值沒變
        """
        try:
            item_id, price = int(item_id), int(price)
        except (TypeError, ValueError):
            return False
        if item_id <= 0:
            return False
        prices = self.get_item_prices()
        if price > 0:
            if prices.get(item_id) == price:
                return False
            prices[item_id] = price
        else:
            if item_id not in prices:
                return False
            prices.pop(item_id)
        # 寫回時鍵轉字串，避免 json.dump 自己轉而與讀取端的假設脫鉤
        self.set_settings('item_prices', {str(k): v for k, v in prices.items()})
        self.save()
        return True

    # ── 複製訊息頁（settings.messages）────────────────────────

    MESSAGES_LIMIT = 100      # 上限；滿了拒絕新增（不靜默丟掉舊的）

    def get_messages(self) -> list[str]:
        """取得已存的訊息清單（新的在前）；非字串 / 空字串一律過濾"""
        items = self.get_settings('messages')
        if not isinstance(items, list):
            return []
        return [m for m in items if isinstance(m, str) and m.strip()]

    def _set_messages(self, messages: list[str]) -> list[str]:
        self.set_settings('messages', messages)
        self.save()
        return messages

    def add_message(self, text: str) -> str:
        """新增一則訊息到最前面

        重複的訊息不重覆存（存兩份一樣的話沒有意義，只會讓清單變難找）；
        達到 MESSAGES_LIMIT 時拒絕新增而不是擠掉最舊的 —— 使用者自己寫的內容
        不該被靜默丟棄，由呼叫端提示。

        回傳原因字串而非 bool：拒絕的兩種情形要給的提示完全不同，只回 bool
        會逼呼叫端再讀一次清單才能分辨。

        Returns:
            "ok" 已存入 / "blank" 空白內容 / "duplicate" 已有相同內容 /
            "full" 已達 MESSAGES_LIMIT
        """
        text = (text or "").strip()
        if not text:
            return "blank"
        messages = self.get_messages()
        if text in messages:
            return "duplicate"
        if len(messages) >= self.MESSAGES_LIMIT:
            return "full"
        self._set_messages([text] + messages)
        return "ok"

    def remove_message(self, text: str) -> list[str]:
        """刪除一則訊息（比對完整內容）

        Returns:
            更新後清單
        """
        messages = [m for m in self.get_messages() if m != text]
        return self._set_messages(messages)

    def update_message(self, old: str, new: str) -> bool:
        """就地改寫一則訊息，保持原本在清單中的位置

        Returns:
            True 表示有改動；False = 找不到原訊息 / 新內容空白 / 撞到其他訊息
        """
        new = (new or "").strip()
        if not new:
            return False
        messages = self.get_messages()
        if old not in messages or new == old or new in messages:
            return False        # 找不到原訊息 / 沒有改動 / 會和另一則重複
        messages[messages.index(old)] = new
        self._set_messages(messages)
        return True

    def get_command_hotkeys(self) -> dict[str, str]:
        """取得指令層級快捷鍵 map（{cmd_key: KEY}）；過濾非法型別"""
        m = self.get_settings('command_hotkeys')
        if not isinstance(m, dict):
            return {}
        return {k: v for k, v in m.items()
                if isinstance(k, str) and isinstance(v, str) and v}

    def get_command_hotkey(self, key: str) -> str:
        """取得某指令目前綁定的指令層級按鍵，未綁定回空字串"""
        return self.get_command_hotkeys().get(key, "")

    def get_all_command_name_hotkeys(self) -> dict[str, dict[str, str]]:
        """取得所有指令的「特定名稱」快捷鍵 map（{cmd_key: {name: KEY}}）；過濾非法型別與空 map"""
        m = self.get_settings('command_name_hotkeys')
        if not isinstance(m, dict):
            return {}
        result: dict[str, dict[str, str]] = {}
        for cmd_key, names_map in m.items():
            if not isinstance(cmd_key, str) or not isinstance(names_map, dict):
                continue
            clean = {n: v for n, v in names_map.items()
                     if isinstance(n, str) and isinstance(v, str) and v}
            if clean:
                result[cmd_key] = clean
        return result

    def get_command_name_hotkeys(self, cmd_key: str) -> dict[str, str]:
        """取得某指令下所有「特定名稱」快捷鍵（{name: KEY}）"""
        return self.get_all_command_name_hotkeys().get(cmd_key, {})

    def get_command_name_hotkey(self, cmd_key: str, name: str) -> str:
        """取得某指令下特定名稱目前綁定的按鍵，未綁定回空字串"""
        return self.get_command_name_hotkeys(cmd_key).get(name, "")

    def _iter_command_bindings(self):
        """走訪指令命名空間目前所有綁定，yield (cmd_key, name, hotkey)；name="" 為指令層級

        供 get_command_hotkey_target 等只需要「找」的呼叫端共用同一份走訪邏輯。
        """
        for cmd_key, hk in self.get_command_hotkeys().items():
            yield cmd_key, "", hk
        for cmd_key, names_map in self.get_all_command_name_hotkeys().items():
            for name, hk in names_map.items():
                yield cmd_key, name, hk

    def get_command_hotkey_target(self, key_name: str) -> tuple[str, str] | None:
        """按鍵名稱反查指令命名空間目前綁定的觸發目標。

        Returns:
            (cmd_key, name)：name 為空字串表示指令層級（MRU 觸發）；
            非空字串表示綁在該指令下的特定名稱。查無回 None。
        """
        key_name = (key_name or "").upper()
        if not key_name:
            return None
        for cmd_key, name, hk in self._iter_command_bindings():
            if hk == key_name:
                return cmd_key, name
        return None

    def _clear_command_hotkey(self, hotkey: str) -> tuple[dict, dict]:
        """從指令層級與所有「特定名稱」層級移除等於 hotkey 的綁定（尚未寫入）

        Returns:
            (cmd_map, name_map_all)：清過重複值、可直接疊加新綁定後寫入的兩份 map
        """
        cmd_map = {k: v for k, v in self.get_command_hotkeys().items() if v != hotkey}
        name_map_all: dict[str, dict[str, str]] = {}
        for cmd_key, names_map in self.get_all_command_name_hotkeys().items():
            cleaned = {n: v for n, v in names_map.items() if v != hotkey}
            if cleaned:
                name_map_all[cmd_key] = cleaned
        return cmd_map, name_map_all

    def _save_command_hotkey_maps(self, cmd_map: dict, name_map_all: dict) -> None:
        self.set_settings('command_hotkeys', cmd_map)
        self.set_settings('command_name_hotkeys', name_map_all)
        self.save()

    def set_command_hotkey(self, key: str, hotkey: str) -> None:
        """設定（或以空字串清除）某指令的指令層級快捷鍵，持久化。

        指令命名空間內部去重（含「特定名稱」層級）：新按鍵原本綁在其他指令或
        其他名稱上會自動清除。
        """
        if not isinstance(key, str) or not key:
            return
        hk = (hotkey or "").upper()
        if hk:
            cmd_map, name_map_all = self._clear_command_hotkey(hk)
            cmd_map[key] = hk
        else:
            cmd_map = dict(self.get_command_hotkeys())
            cmd_map.pop(key, None)
            name_map_all = self.get_all_command_name_hotkeys()
        self._save_command_hotkey_maps(cmd_map, name_map_all)

    def set_command_name_hotkey(self, cmd_key: str, name: str, hotkey: str) -> None:
        """設定（或以空字串清除）某指令下特定名稱的快捷鍵，持久化。

        指令命名空間內部去重（含指令層級）：新按鍵原本綁在其他指令／名稱上會自動清除。
        """
        if not isinstance(cmd_key, str) or not cmd_key:
            return
        if not isinstance(name, str) or not name:
            return
        hk = (hotkey or "").upper()
        if hk:
            cmd_map, name_map_all = self._clear_command_hotkey(hk)
            names_map = dict(name_map_all.get(cmd_key, {}))
            names_map[name] = hk
            name_map_all[cmd_key] = names_map
        else:
            cmd_map = dict(self.get_command_hotkeys())
            name_map_all = self.get_all_command_name_hotkeys()
            names_map = dict(name_map_all.get(cmd_key, {}))
            names_map.pop(name, None)
            if names_map:
                name_map_all[cmd_key] = names_map
            else:
                name_map_all.pop(cmd_key, None)
        self._save_command_hotkey_maps(cmd_map, name_map_all)

    def reset_all_command_hotkeys(self) -> None:
        """清空指令命名空間所有快捷鍵（指令層級 + 每個名稱的專屬快捷鍵），持久化"""
        self._save_command_hotkey_maps({}, {})

    def reset_all_command_names(self) -> None:
        """清空所有指令記住的名稱清單，連帶清除其專屬快捷鍵（避免孤兒綁定），持久化

        不影響指令層級快捷鍵（不綁定特定名稱，MRU 觸發用，跟名稱清單無關）。
        """
        self.set_settings('command_names', {})
        self.set_settings('command_name_hotkeys', {})
        self.save()

    # ==================== 內部工具 ====================

    @staticmethod
    def _validate_filename(name: str) -> bool:
        """驗證存檔名稱安全性，防止 Path Traversal 攻擊與 Windows 寫檔失敗

        擋住：
            - 空 / 過長（> 200 char）
            - path traversal：`/` / `\\` / `..`
            - 結尾 `.` 或空白（Windows trim 規則導致歧義）
            - 開頭空白（Windows 視為非法）
            - Windows 不允許字元：`< > : " | ? *`
            - 控制字元（含 NUL 與 RTL override）
            - Windows 保留名：CON / PRN / AUX / NUL / COM0-9 / LPT0-9

        Args:
            name: 待驗證的名稱（不含副檔名）

        Returns:
            合法回傳 True，否則回傳 False
        """
        if not name:
            return False
        if len(name) > _MAX_FILENAME_LEN:
            return False
        if name.startswith(" "):
            return False
        if any(c in name for c in ("/", "\\", "..")):
            return False
        if name[-1] in (" ", "."):
            return False
        if any(c in BAD_FILENAME_CHARS for c in name):
            return False
        if any(ord(c) < 0x20 for c in name):
            return False
        stem = name.split(".", 1)[0].upper()
        if stem in RESERVED_WINDOWS_NAMES:
            return False
        return True

    # ==================== 配置檔案管理 ====================

    def list_profiles(self):
        """列出所有配置檔案"""
        if not os.path.exists(self.profiles_dir):
            return []
        profiles = []
        for filename in os.listdir(self.profiles_dir):
            if filename.endswith('.json'):
                profiles.append(filename[:-5])
        return sorted(profiles)
    
    def save_profile(self, profile_name, skill_settings):
        """儲存配置檔案

        Args:
            profile_name:   配置名稱
            skill_settings: 技能設定字典

        Returns:
            成功返回 True，失敗返回 False
        """
        if not self._validate_filename(profile_name):
            logger.warning("save_profile: 非法配置名稱 %r", profile_name)
            return False
        profile_path = os.path.join(self.profiles_dir, f"{profile_name}.json")
        try:
            atomic_write_json(profile_path, skill_settings)
            return True
        except Exception:
            logger.exception("save_profile: 儲存失敗 name=%r", profile_name)
            return False

    def load_profile(self, profile_name):
        """載入配置檔案，並補足缺少的結構欄位

        Args:
            profile_name: 配置名稱

        Returns:
            成功返回設定字典，失敗返回 None
        """
        if not self._validate_filename(profile_name):
            logger.warning("load_profile: 非法配置名稱 %r", profile_name)
            return None
        profile_path = os.path.join(self.profiles_dir, f"{profile_name}.json")
        try:
            with open(profile_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            # 結構驗證：確保必要欄位存在（填入空字典預設值）
            for key in ("hotkeys", "permanent", "loop", "alert_enabled", "cooldown_overrides"):
                if key not in data:
                    logger.debug("load_profile: 補足缺少欄位 %r in %r", key, profile_name)
                    data[key] = {}
            return data
        except Exception:
            logger.exception("load_profile: 載入失敗 name=%r", profile_name)
            return None

    def delete_profile(self, profile_name):
        """刪除配置檔案

        Args:
            profile_name: 配置名稱

        Returns:
            成功返回 True，失敗返回 False
        """
        if not self._validate_filename(profile_name):
            logger.warning("delete_profile: 非法配置名稱 %r", profile_name)
            return False
        profile_path = os.path.join(self.profiles_dir, f"{profile_name}.json")
        try:
            os.remove(profile_path)
            return True
        except Exception:
            logger.exception("delete_profile: 刪除失敗 name=%r", profile_name)
            return False

    def rename_profile(self, old_name, new_name):
        """重命名配置檔案

        Args:
            old_name: 舊名稱
            new_name: 新名稱

        Returns:
            成功返回 True，失敗返回 False
        """
        if not self._validate_filename(old_name) or not self._validate_filename(new_name):
            logger.warning("rename_profile: 非法名稱 %r → %r", old_name, new_name)
            return False
        old_path = os.path.join(self.profiles_dir, f"{old_name}.json")
        new_path = os.path.join(self.profiles_dir, f"{new_name}.json")
        try:
            os.rename(old_path, new_path)
            return True
        except Exception:
            logger.exception("rename_profile: 重命名失敗 %r → %r", old_name, new_name)
            return False
    
    def retarget_profile_sounds(self, mapping: dict[str, str],
                                skip: str | None = None) -> int:
        """把所有配置檔裡的音效覆寫檔名依 mapping 換掉

        技能改名用：「念名稱」模式在某些情況下會把 `tts_{名稱}.wav` 明確寫進配置
        （見 SkillDetailDialogV2._save_sound_mode），改名後那些值仍指向舊名稱的
        語音檔 —— 不換的話那份配置會繼續念舊名字。名稱是全域的，所以每份配置都要跟。

        Args:
            mapping: { 舊檔名: 新檔名 }
            skip:    要跳過的配置名（當前配置由呼叫端改記憶體內的狀態再存檔，
                     這裡再寫一次會蓋掉它尚未存檔的其他變更）

        Returns:
            實際改寫的配置檔數量
        """
        if not mapping:
            return 0
        changed = 0
        for name in self.list_profiles():
            if name == skip:
                continue
            data = self.load_profile(name)
            if not data:
                continue
            dirty = False
            for key in ('sound_overrides', 'alert_sound_overrides'):
                overrides = data.get(key)
                if not isinstance(overrides, dict):
                    continue
                for sid, filename in list(overrides.items()):
                    if filename in mapping:
                        overrides[sid] = mapping[filename]
                        dirty = True
            if dirty and self.save_profile(name, data):
                changed += 1
        return changed

    def get_current_profile(self):
        """獲取當前配置名稱"""
        return self.get_settings('current_profile', '預設配置')
    
    def set_current_profile(self, profile_name):
        """設定當前配置名稱"""
        self.set_settings('current_profile', profile_name)
        self.save()
    
    def ensure_default_profile(self):
        """確保預設配置存在"""
        default_name = '預設配置'
        if default_name not in self.list_profiles():
            # 創建預設配置（所有技能都是初始狀態）
            default_settings = {
                'hotkeys': {},
                'permanent': {},
                'loop': {},
                'alert_enabled': {},
                'cooldown_overrides': {},
                'alert_seconds_overrides': {},
                'sound_overrides': {},
                'alert_sound_overrides': {},
            }
            self.save_profile(default_name, default_settings)

        # 如果沒有當前配置，設定為預設配置
        if not self.get_current_profile():
            self.set_current_profile(default_name)

    # ==================== 練功水錢存檔管理 ====================

    def _potion_saves_dir(self) -> str:
        """建立並回傳練功水錢存檔目錄的絕對路徑"""
        path = self._user_path("potion_saves")
        if not os.path.exists(path):
            os.makedirs(path)
        return path

    def list_potion_saves(self) -> list:
        """列出所有練功水錢存檔名稱，按修改時間倒序排列

        Returns:
            名稱列表（不含 .json，最新在前）
        """
        saves_dir = self._potion_saves_dir()
        entries = []
        for filename in os.listdir(saves_dir):
            if filename.endswith(".json"):
                full_path = os.path.join(saves_dir, filename)
                mtime = os.path.getmtime(full_path)
                entries.append((filename[:-5], mtime))
        entries.sort(key=lambda x: x[1], reverse=True)
        return [name for name, _ in entries]

    def save_potion_record(self, name: str, data: dict) -> bool:
        """儲存練功水錢紀錄

        Args:
            name: 存檔名稱（不含 .json）
            data: 完整表單資料字典

        Returns:
            成功返回 True，失敗返回 False
        """
        if not self._validate_filename(name):
            logger.warning("save_potion_record: 非法名稱 %r", name)
            return False
        path = os.path.join(self._potion_saves_dir(), f"{name}.json")
        try:
            atomic_write_json(path, data)
            return True
        except Exception:
            logger.exception("save_potion_record: 儲存失敗 name=%r", name)
            return False

    def load_potion_record(self, name: str):
        """載入練功水錢紀錄

        Args:
            name: 存檔名稱

        Returns:
            資料字典，載入失敗返回 None
        """
        if not self._validate_filename(name):
            logger.warning("load_potion_record: 非法名稱 %r", name)
            return None
        path = os.path.join(self._potion_saves_dir(), f"{name}.json")
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            logger.exception("load_potion_record: 載入失敗 name=%r", name)
            return None

    def delete_potion_record(self, name: str) -> bool:
        """刪除練功水錢紀錄

        Args:
            name: 存檔名稱

        Returns:
            成功返回 True，失敗返回 False
        """
        if not self._validate_filename(name):
            logger.warning("delete_potion_record: 非法名稱 %r", name)
            return False
        path = os.path.join(self._potion_saves_dir(), f"{name}.json")
        try:
            os.remove(path)
            return True
        except Exception:
            logger.exception("delete_potion_record: 刪除失敗 name=%r", name)
            return False

    # ==================== 練功水錢自動保存 ====================

    def _potion_autosave_path(self) -> str:
        """練功水錢自動保存檔案路徑（user 可變區目錄）"""
        return self._user_path("potion_autosave.json")

    def save_potion_autosave(self, data: dict) -> bool:
        """寫入練功水錢自動保存"""
        try:
            atomic_write_json(self._potion_autosave_path(), data)
            return True
        except Exception:
            logger.exception("save_potion_autosave: 寫入失敗")
            return False

    def load_potion_autosave(self):
        """讀取練功水錢自動保存，無檔或錯誤回傳 None"""
        path = self._potion_autosave_path()
        if not os.path.exists(path):
            return None
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            logger.exception("load_potion_autosave: 讀取失敗")
            return None

    def delete_potion_autosave(self) -> bool:
        """刪除練功水錢自動保存"""
        path = self._potion_autosave_path()
        if not os.path.exists(path):
            return True
        try:
            os.remove(path)
            return True
        except Exception:
            logger.exception("delete_potion_autosave: 刪除失敗")
            return False

    def rename_potion_record(self, old_name: str, new_name: str) -> bool:
        """重命名練功水錢紀錄

        Args:
            old_name: 舊名稱
            new_name: 新名稱

        Returns:
            成功返回 True，失敗返回 False
        """
        if not self._validate_filename(old_name) or not self._validate_filename(new_name):
            logger.warning("rename_potion_record: 非法名稱 %r → %r", old_name, new_name)
            return False
        saves_dir = self._potion_saves_dir()
        old_path = os.path.join(saves_dir, f"{old_name}.json")
        new_path = os.path.join(saves_dir, f"{new_name}.json")
        try:
            os.rename(old_path, new_path)
            return True
        except Exception:
            logger.exception("rename_potion_record: 重命名失敗 %r → %r", old_name, new_name)
            return False

