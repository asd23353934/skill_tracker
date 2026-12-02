"""
技能視窗管理模組
處理技能視窗的生命週期、定位、群組拖曳

定位採固定順序：顯示中的小窗依技能頁順序（見 _slot_ids）緊密排列，
不因按鍵先後改變相對順序；中間的小窗關閉後，後面的往前補位。
"""

import logging
import os
import sys

from src.domain.job_groups import sort_sections
from src.infrastructure.helpers import resource_path
from src.infrastructure.key_state import is_ctrl_shift_held
from src.infrastructure.window_enum import get_foreground_hwnd

logger = logging.getLogger(__name__)

# 固定位置的技能分類順序（與技能頁三欄一致）
SLOT_CATEGORY_ORDER = ("player", "boss", "item")


def _get_skill_window_cls():
    """延遲匯入 SkillWindow（Phase 4 前使用 tkinter 版本，失敗傳回 None）"""
    try:
        from src.ui.skill_window import SkillWindow as _SW
        return _SW
    except Exception:
        return None


class WindowManager:
    """技能視窗管理器"""

    # 前景切換輪詢間隔（毫秒）—— 只比對前景 hwnd，變了才重申 z-order
    TOPMOST_WATCH_MS = 500
    # 滑鼠穿透開啟時，輪詢 Ctrl+Shift 是否按住的間隔（毫秒）
    CLICK_THROUGH_POLL_MS = 100

    def __init__(self, app):
        self.app = app
        self.active_windows = {}
        self.window_order = []

        # 佈局常數
        self.H_GAP = 6
        self.V_GAP = 6
        self.MAX_PER_ROW = 10

        # 置頂重申 watcher（start_topmost_watch 才建立 QTimer）
        self._topmost_timer = None
        self._last_foreground_hwnd = 0

        # 滑鼠穿透：click_through_enabled = 設定值；_click_through_active = 目前實際
        # 套用到小窗的狀態（按住 Ctrl+Shift 時暫時為 False）。輪詢 timer 只在
        # 「設定開啟且有小窗」時存在。
        self.click_through_enabled = bool(getattr(app, "skill_window_click_through", False))
        self._click_through_active = self.click_through_enabled
        self._click_through_timer  = None

        # 群組拖曳數據
        self.drag_data = {
            "x": 0, "y": 0,
            "dragging": False,
            "start_x": 0, "start_y": 0,
            "screen_x": 0, "screen_y": 0,
        }

    # ==================== 置頂重申（前景切換偵測）====================

    def start_topmost_watch(self):
        """啟動「前景視窗換了 → 重申小窗置頂」的輪詢

        `WS_EX_TOPMOST` 只保證壓過非置頂視窗；遊戲 / 模擬器 / 其他 overlay 這類
        同樣置頂的視窗一旦後取得前景，就會排到小窗前面。原本只在按鍵觸發與提前
        提示時重申，待機中的常駐 / 循環小窗因此會一直被蓋住。

        這裡每 TOPMOST_WATCH_MS 只做一次 GetForegroundWindow 比對，**前景真的換了**
        才對所有小窗重申一次 z-order —— 穩態成本是一次整數呼叫（沒有小窗時連這個
        都省下），切視窗當下才有實際工作，不會有持續的 SetWindowPos 造成閃爍。

        非 Windows 平台不啟動（bring_to_topmost 本來就是 no-op）。
        """
        if self._topmost_timer is not None or sys.platform != "win32":
            return
        from PySide6.QtCore import QTimer

        self._topmost_timer = QTimer()
        self._topmost_timer.setInterval(self.TOPMOST_WATCH_MS)
        self._topmost_timer.timeout.connect(self._topmost_tick)
        self._topmost_timer.start()

    def stop_topmost_watch(self):
        """停止置頂重申輪詢"""
        if self._topmost_timer is not None:
            self._topmost_timer.stop()
            self._topmost_timer = None

    def _topmost_tick(self):
        """輪詢一次 —— 前景視窗換了才重申所有小窗置頂"""
        if not self.active_windows:
            return
        hwnd = get_foreground_hwnd()
        if not hwnd or hwnd == self._last_foreground_hwnd:
            return
        self._last_foreground_hwnd = hwnd
        self.reassert_topmost()

    def reassert_topmost(self):
        """對所有存活的小窗重申一次 topmost（不移動、不搶焦點）"""
        for window in list(self.active_windows.values()):
            try:
                window.raise_to_top(show=False)
            except Exception:
                logger.debug("重申置頂失敗", exc_info=True)

    # ==================== 滑鼠穿透（含 Ctrl+Shift 暫時解除）====================

    def set_click_through_enabled(self, enabled: bool):
        """切換滑鼠穿透設定，立即套用到所有小窗並同步 Ctrl+Shift 輪詢

        Args:
            enabled: True = 所有小窗滑鼠穿透
        """
        self.click_through_enabled = bool(enabled)
        self._apply_click_through(self.click_through_enabled)
        self._sync_click_through_poll()

    def _apply_click_through(self, active: bool):
        """把穿透狀態套到所有存活小窗"""
        self._click_through_active = bool(active)
        for window in list(self.active_windows.values()):
            try:
                window.set_click_through(self._click_through_active)
            except Exception:
                logger.debug("套用滑鼠穿透失敗", exc_info=True)

    def _sync_click_through_poll(self):
        """依「設定開啟且有小窗」啟停 Ctrl+Shift 輪詢"""
        need = self.click_through_enabled and bool(self.active_windows)
        if need and self._click_through_timer is None:
            from PySide6.QtCore import QTimer

            self._click_through_timer = QTimer()
            self._click_through_timer.setInterval(self.CLICK_THROUGH_POLL_MS)
            self._click_through_timer.timeout.connect(self._click_through_tick)
            self._click_through_timer.start()
        elif not need and self._click_through_timer is not None:
            self._click_through_timer.stop()
            self._click_through_timer = None
            # 停止輪詢時回到設定值（例如暫時解除中最後一個小窗被關掉），
            # 之後新建的小窗才會照設定直接穿透
            self._click_through_active = self.click_through_enabled

    def _click_through_tick(self):
        """輪詢一次：按住 Ctrl+Shift → 暫時可互動；放開 → 恢復穿透

        拖曳中放開時延到拖曳結束才恢復 —— 拖到一半小窗突然收不到滑鼠事件，
        mouseRelease 會落到遊戲，拖曳狀態就卡住了。
        """
        if not self.click_through_enabled:
            return
        if is_ctrl_shift_held():
            target = False
        elif self.drag_data["dragging"]:
            return
        else:
            target = True
        if target != self._click_through_active:
            self._apply_click_through(target)

    def _register_window(self, window_id, window):
        """登記新建立的小窗，並套用目前的滑鼠穿透狀態

        新小窗可能插在既有小窗之間（依技能頁順序），登記後整組重排。
        """
        self.active_windows[window_id] = window
        self.reposition_all()
        try:
            window.set_click_through(self._click_through_active)
        except Exception:
            logger.debug("新小窗套用滑鼠穿透失敗", exc_info=True)
        self._sync_click_through_poll()

    def _urgent_color_enabled(self) -> bool:
        """全域「最後階段文字變色」設定（app 沒有該屬性時視為開啟）"""
        return bool(getattr(self.app, "countdown_urgent_color", True))

    # ==================== 技能視窗管理 ====================

    def trigger_skill(self, skill_id, player_name=None):
        """觸發技能"""
        skill = self.app.skill_manager.get_skill(skill_id)
        if not skill:
            return

        player = player_name or self.app.player_name

        if skill_id in self.active_windows:
            is_permanent = self.app.skill_permanent.get(skill_id, False)
            is_loop = self.app.skill_loop.get(skill_id, False)
            if is_permanent or is_loop:
                self.active_windows[skill_id].restart_countdown()
            else:
                self.active_windows[skill_id].close()
            return

        if skill_id not in self.window_order:
            self.window_order.append(skill_id)

        position = self._calculate_position(skill_id)
        is_permanent = self.app.skill_permanent.get(skill_id, False)
        is_loop = self.app.skill_loop.get(skill_id, False)
        # Phase 4: qpixmaps 取代舊的 skill_images
        skill_image      = getattr(self.app.skill_manager, "skill_images", {}).get(skill_id)
        skill_image_path = self.app.skill_manager.skill_image_paths.get(skill_id)
        alert_enabled    = self.app.skill_alert_enabled.get(skill_id, False)

        SkillWindow = _get_skill_window_cls()
        if SkillWindow is None:
            return

        try:
            skill_window = SkillWindow(
                skill, player, position, skill_image,
                lambda w: self._on_window_close(w, skill_id),
                self.app.enable_sound, skill_id,
                enable_end_sound=self.app.enable_end_sound,
                enable_alert_sound=self.app.enable_alert_sound,
                is_permanent=is_permanent,
                is_loop=is_loop,
                window_alpha=self.app.window_alpha,
                alert_enabled=alert_enabled,
                alert_before_seconds=self.app.get_alert_seconds(skill_id),
                on_drag_start=self.on_drag_start,
                on_drag_motion=self.on_drag_motion,
                on_drag_end=self.on_drag_end,
                window_size=self.app.window_size,
                skill_image_path=skill_image_path,
                sound_manager=self.app.sound_manager,
                sound_filename=self.app.get_sound_for_skill(skill_id),
                alert_sound_filename=self.app.get_alert_sound_for_skill(skill_id),
                urgent_color_enabled=self._urgent_color_enabled(),
            )
            self._register_window(skill_id, skill_window)
        except Exception:
            logger.exception("skill window 建立失敗 sid=%r", skill_id)
            try:
                import traceback
                from src.infrastructure.helpers import user_data_path
                with open(user_data_path("error.log"), "a", encoding="utf-8") as f:
                    f.write(f"[window_manager] sid={skill_id}\n")
                    f.write(traceback.format_exc())
                    f.write("---\n")
            except Exception:
                pass

    def trigger_monster(self, monster_id):
        """觸發怪物重生計時（正數模式：從 0 數到目標秒數）"""
        if monster_id in self.active_windows:
            # 已有視窗：重新開始計時
            self.active_windows[monster_id].restart_countdown()
            return

        monster = self.app.get_monster(monster_id)
        if not monster:
            return

        is_permanent = monster.get("permanent", False)
        self._create_monster_window(monster_id, is_permanent=is_permanent)

    def create_permanent_monster_window(self, monster_id):
        """建立常駐怪物視窗（idle 狀態，等待按鍵觸發計時）"""
        self._create_monster_window(monster_id, is_permanent=True, idle_start=True)

    def _create_monster_window(self, monster_id, *, is_permanent: bool, idle_start: bool = False):
        """建立怪物視窗的共用邏輯（供 trigger_monster / create_permanent_monster_window 呼叫）

        Args:
            monster_id: 怪物 ID
            is_permanent: 是否常駐（視窗結束後自動重置為 idle）
            idle_start: 是否以 idle 狀態啟動（常駐視窗啟動時使用）
        """
        monster = self.app.get_monster(monster_id)
        if not monster:
            return

        if monster_id not in self.window_order:
            self.window_order.append(monster_id)

        position = self._calculate_position(monster_id)
        img_path = self._resolve_monster_image_path(monster)

        alert_before = monster.get("alert_before", 10)
        monster_alert_sound   = monster.get("alert_sound", "")
        effective_alert_sound = monster_alert_sound or self.app.global_alert_sound
        monster_end_sound     = monster.get("sound", "")
        effective_end_sound   = monster_end_sound or self.app.global_sound
        is_loop = monster.get("loop", True)

        SkillWindow = _get_skill_window_cls()
        if SkillWindow is None:
            return

        try:
            skill_window = SkillWindow(
                monster, self.app.player_name, position, None,
                lambda w: self._on_window_close(w, monster_id),
                self.app.enable_sound, monster_id,
                enable_end_sound=self.app.enable_end_sound,
                enable_alert_sound=self.app.enable_alert_sound,
                is_permanent=is_permanent,
                is_loop=is_loop,
                window_alpha=self.app.window_alpha,
                alert_enabled=(alert_before > 0),
                alert_before_seconds=alert_before,
                on_drag_start=self.on_drag_start,
                on_drag_motion=self.on_drag_motion,
                on_drag_end=self.on_drag_end,
                window_size=self.app.window_size,
                skill_image_path=img_path,
                sound_manager=self.app.sound_manager,
                sound_filename=effective_end_sound,
                alert_sound_filename=effective_alert_sound,
                count_up=True,
                idle_start=idle_start,
                urgent_color_enabled=self._urgent_color_enabled(),
            )
            self._register_window(monster_id, skill_window)
        except Exception:
            pass

    def _resolve_monster_image_path(self, monster: dict) -> str | None:
        """解析怪物圖片的完整路徑，若檔案不存在則回傳 None

        Args:
            monster: 怪物資料字典

        Returns:
            存在的圖片路徑，或 None
        """
        icon_file = monster.get("icon", "")
        if not icon_file:
            return None
        candidate = resource_path(f"images/{icon_file}")
        return candidate if os.path.exists(candidate) else None

    def create_permanent_window(self, skill_id):
        """建立技能待機視窗（常駐 / 循環共用）

        常駐與循環都以 0 待機顯示、等待快捷鍵觸發；差別只在計時結束後的行為
        （常駐回到待機、循環直接跑下一輪）。呼叫端負責保證兩者其一已開啟。
        """
        skill = self.app.skill_manager.get_skill(skill_id)
        if not skill:
            return

        if skill_id not in self.window_order:
            self.window_order.append(skill_id)

        position = self._calculate_position(skill_id)
        # Phase 4: qpixmaps 取代舊的 skill_images
        skill_image      = getattr(self.app.skill_manager, "skill_images", {}).get(skill_id)
        skill_image_path = self.app.skill_manager.skill_image_paths.get(skill_id)
        alert_enabled    = self.app.skill_alert_enabled.get(skill_id, False)
        is_loop          = self.app.skill_loop.get(skill_id, False)
        # 循環開啟時 permanent 必為 False（兩者互斥）；都沒開時仍以常駐待機呈現
        is_permanent     = self.app.skill_permanent.get(skill_id, False) or not is_loop

        SkillWindow = _get_skill_window_cls()
        if SkillWindow is None:
            return

        try:
            skill_window = SkillWindow(
                skill, self.app.player_name, position, skill_image,
                lambda w: self._on_window_close(w, skill_id),
                self.app.enable_sound, skill_id,
                enable_end_sound=self.app.enable_end_sound,
                enable_alert_sound=self.app.enable_alert_sound,
                is_permanent=is_permanent, is_loop=is_loop,
                start_at_zero=True,
                window_alpha=self.app.window_alpha,
                alert_enabled=alert_enabled,
                alert_before_seconds=self.app.get_alert_seconds(skill_id),
                on_drag_start=self.on_drag_start,
                on_drag_motion=self.on_drag_motion,
                on_drag_end=self.on_drag_end,
                window_size=self.app.window_size,
                skill_image_path=skill_image_path,
                sound_manager=self.app.sound_manager,
                sound_filename=self.app.get_sound_for_skill(skill_id),
                alert_sound_filename=self.app.get_alert_sound_for_skill(skill_id),
                urgent_color_enabled=self._urgent_color_enabled(),
            )
            self._register_window(skill_id, skill_window)
        except Exception:
            logger.exception("skill window 建立失敗 sid=%r", skill_id)
            try:
                import traceback
                from src.infrastructure.helpers import user_data_path
                with open(user_data_path("error.log"), "a", encoding="utf-8") as f:
                    f.write(f"[window_manager] sid={skill_id}\n")
                    f.write(traceback.format_exc())
                    f.write("---\n")
            except Exception:
                pass

    def initialize_persistent_skills(self):
        """初始化常駐 / 循環技能與常駐怪物（皆以 0 待機顯示，等待按鍵觸發）"""
        persistent_ids = [sid for sid, on in self.app.skill_permanent.items() if on]
        persistent_ids += [sid for sid, on in self.app.skill_loop.items() if on]
        for skill_id in persistent_ids:
            if skill_id not in self.active_windows:
                self.create_permanent_window(skill_id)

        for monster in self.app.get_all_monsters():
            if monster.get("permanent", False) and monster["id"] not in self.active_windows:
                self.create_permanent_monster_window(monster["id"])

    def _row_stride(self) -> int:
        """多排排列的行距：小窗實際高度（含倒數文字與按鍵字幕）+ V_GAP

        只用圖示邊長當行距會比小窗矮（96px 尺寸時小窗高 174px），
        第 11 個起就會和上一排重疊。
        """
        ws = self.app.window_size
        cls = _get_skill_window_cls()
        height = cls.layout_height(ws) if cls is not None else ws
        return height + self.V_GAP

    def _slot_ids(self) -> list[str]:
        """小窗的固定排列順序：有設定的技能（依技能頁排列，含拖曳排序）→ 有設定的怪物

        「有設定」= 技能有快捷鍵／常駐／循環（與技能頁「只看已設定」相同），
        怪物有快捷鍵／常駐。顯示中的小窗依此順序緊密排列（見 _layout_indices）。
        """
        app = self.app
        ids: list[str] = []
        # owner 沒有技能／怪物資料時（精簡替身）視為沒有固定位置 → 退回依出現先後排列
        sm = getattr(app, "skill_manager", None)
        if sm is not None and callable(getattr(sm, "get_categories", None)):
            permanent = getattr(app, "skill_permanent", {}) or {}
            loop = getattr(app, "skill_loop", {}) or {}
            # 與技能頁同一個來源（含拖曳排序）；精簡替身沒有時退回預設順序
            get_sections = getattr(app, "get_skill_sections", None)
            for category in SLOT_CATEGORY_ORDER:
                if callable(get_sections):
                    ordered = get_sections(category)
                else:
                    ordered = sort_sections(
                        category, list((sm.get_categories(category) or {}).items()))
                for _sub, skill_ids in ordered:
                    for sid in skill_ids:
                        if ((sm.get_skill(sid) or {}).get("hotkey")
                                or permanent.get(sid, False)
                                or loop.get(sid, False)):
                            ids.append(sid)
        get_monsters = getattr(app, "get_all_monsters", None)
        if callable(get_monsters):
            for monster in get_monsters() or []:
                if monster.get("hotkey") or monster.get("permanent", False):
                    ids.append(monster["id"])
        return ids

    def _layout_indices(self, pending: str | None = None) -> dict[str, int]:
        """目前顯示中小窗的排列序號（緊密排列，不留空格）

        依 _slot_ids() 的順序排；沒有排序位置的（例如點圖示試倒數）依出現先後
        接在後面。只算顯示中的小窗，所以中間的小窗關閉後，後面的會往前補位。

        Args:
            pending: 正在建立、尚未登記進 active_windows 的小窗 ID
        """
        rank = {wid: i for i, wid in enumerate(self._slot_ids())}
        shown = [wid for wid in self.window_order
                 if wid in self.active_windows or wid == pending]
        # sorted 為穩定排序：沒有排序位置的同列最後，彼此保留出現先後
        shown.sort(key=lambda wid: rank.get(wid, len(rank)))
        return {wid: i for i, wid in enumerate(shown)}

    def _calculate_position(self, skill_id, indices: dict[str, int] | None = None):
        """計算小窗位置（從右往左；超過一排往上疊）

        Args:
            skill_id: 技能／怪物 ID（呼叫前須已加入 window_order）
            indices:  _layout_indices() 結果；批次重排時傳入避免重算
        """
        if indices is None:
            indices = self._layout_indices(pending=skill_id)
        index = indices[skill_id]
        col = index % self.MAX_PER_ROW
        row = index // self.MAX_PER_ROW

        x = self.app.skill_start_x - col * (self.app.window_size + self.H_GAP)
        y = self.app.skill_start_y - row * self._row_stride()
        return (x, y)

    def reposition_all(self):
        """重新定位所有小窗（固定位置有變動、起始點移動、小窗關閉時呼叫）"""
        indices = self._layout_indices()
        for skill_id in self.window_order:
            if skill_id in self.active_windows:
                x, y = self._calculate_position(skill_id, indices)
                self.active_windows[skill_id].update_position(x, y)

    def close_all(self):
        """關閉所有技能/怪物視窗（切換配置、套用新設定時使用）"""
        for sid in list(self.active_windows.keys()):
            try:
                self.active_windows[sid].close()
            except Exception:
                logger.exception("close_all: 關閉視窗失敗 sid=%r", sid)
        self.active_windows.clear()
        self.window_order.clear()
        self._sync_click_through_poll()

    def refresh_window_sound_params(self, skill_id):
        """同步技能的音效與提前秒數至活躍視窗（細節設定/全域設定變更後呼叫）"""
        win = self.active_windows.get(skill_id)
        if win is None:
            return
        win.alert_before_seconds = self.app.get_alert_seconds(skill_id)
        win.sound_filename       = self.app.get_sound_for_skill(skill_id)
        win.alert_sound_filename = self.app.get_alert_sound_for_skill(skill_id)

    def _on_window_close(self, window, skill_id):
        """技能視窗關閉回調

        race-safe：只在 active_windows 內仍是「同一個 window 實例」時才刪除。
        避免 close_all() + initialize_persistent_skills() 後，舊 window 的延遲
        close 事件清掉新 window 的 entry。
        """
        if self.active_windows.get(skill_id) is window:
            del self.active_windows[skill_id]
            if skill_id in self.window_order:
                self.window_order.remove(skill_id)
            self.reposition_all()
            self._sync_click_through_poll()

    # ==================== 群組拖曳 ====================

    def on_drag_start(self, global_x: int, global_y: int):
        """開始拖曳技能（整組）

        Args:
            global_x: 滑鼠螢幕 X 座標（由 SkillWindow.mousePressEvent 提供）
            global_y: 滑鼠螢幕 Y 座標
        """
        self.drag_data["screen_x"] = global_x
        self.drag_data["screen_y"] = global_y
        self.drag_data["dragging"] = True
        self.drag_data["start_x"] = self.app.skill_start_x
        self.drag_data["start_y"] = self.app.skill_start_y

    def on_drag_motion(self, global_x: int, global_y: int):
        """拖曳技能中（整組移動）

        Args:
            global_x: 滑鼠螢幕 X 座標
            global_y: 滑鼠螢幕 Y 座標
        """
        if not self.drag_data["dragging"]:
            return

        delta_x = global_x - self.drag_data["screen_x"]
        delta_y = global_y - self.drag_data["screen_y"]

        self.app.skill_start_x = self.drag_data["start_x"] + delta_x
        self.app.skill_start_y = self.drag_data["start_y"] + delta_y

        self.reposition_all()

    def on_drag_end(self, global_x: int, global_y: int):
        """結束拖曳技能

        Args:
            global_x: 滑鼠螢幕 X 座標
            global_y: 滑鼠螢幕 Y 座標
        """
        if self.drag_data["dragging"]:
            self.drag_data["dragging"] = False

            self.app.config_manager.set_settings("skill_start_x", self.app.skill_start_x)
            self.app.config_manager.set_settings("skill_start_y", self.app.skill_start_y)
            self.app.config_manager.save()
