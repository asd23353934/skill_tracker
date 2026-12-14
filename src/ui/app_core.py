"""
AppCoreMixin — V1 App 與 V2AppContext 共用的 domain backing。

職責：
    - 建立完整的 Manager / Service 鏈（SkillManager / SkillService /
      HotkeyManager / WindowManager / SoundManager …）
    - 載入當前 profile 狀態（同步到 SkillService，並暴露常用全域設定屬性）
    - 提供 SkillService 委派 property（skill_permanent / skill_loop / …）
    - 初始化 V1/V2 共用的 widget 登錄 dict（cooldown_buttons /
      hotkey_buttons / skill_card_widgets …）

不負責：
    - UI 建構（Header / Sidebar / Pages 由 V1 App 自行 _build_ui）
    - Toast 系統（V1 用 ToastManager；V2 用 NoopToast）
    - hotkey_manager.start() / window_manager.initialize_persistent_skills()
      — 由呼叫方在適當時機觸發（V1 在 __init__ 末段；V2 視需要）
    - QMessageBox 例外處理（V1 自行包 try）

繼承方式：
    class App(QMainWindow, AppCoreMixin):
        def __init__(self):
            super().__init__()
            ...
            self._init_domain_backing(self.config_manager)

    class V2AppContext(AppCoreMixin):
        def __init__(self):
            cm = ConfigManager(resource_path("config.json"))
            self._init_domain_backing(cm)
"""

from PySide6.QtWidgets import QApplication, QInputDialog, QWidget

from src.infrastructure.config_manager import ConfigManager
from src.infrastructure.repositories import SkillRepository
from src.infrastructure.skill_icon_store import import_icon, remove_icon
from src.infrastructure.skill_loader import SkillLoader
from src.infrastructure.sound_manager import SoundManager
from src.domain.services import SkillService, tts_filename_for
from src.domain.job_groups import (
    apply_custom_order, build_template_overrides, collapse_key,
    is_group_collapsed as _resolve_group_collapsed, move_before, sort_sections,
)
from src.ui.skill_pixmap_cache import SkillPixmapCache
from src.ui.hotkey_manager import HotkeyManager
from src.ui.window_manager import WindowManager
from src.ui.theme import AppTheme


class AppCoreMixin:
    """V1 App / V2AppContext 共用的 domain backing。

    呼叫 `_init_domain_backing(config_manager)` 後，self 上會有：
        config_manager / skill_loader / skill_manager / skill_repo /
        sound_manager / skill_service /
        hotkey_manager / window_manager
        + current_profile_name / 各全域設定屬性 + widget 登錄 dict

    注意：呼叫前 QApplication 必須已存在（_load_profile_state 取
    primaryScreen geometry 作預設視窗位置）。
    """

    # --------------------------------------------------
    # SkillService 委派屬性（向後相容；實際狀態由 SkillService 持有）
    # --------------------------------------------------

    @property
    def skill_permanent(self):
        return self.skill_service._permanent

    @skill_permanent.setter
    def skill_permanent(self, value):
        self.skill_service._permanent = value

    @property
    def skill_loop(self):
        return self.skill_service._loop

    @skill_loop.setter
    def skill_loop(self, value):
        self.skill_service._loop = value

    @property
    def skill_alert_enabled(self):
        return self.skill_service._alert_enabled

    @skill_alert_enabled.setter
    def skill_alert_enabled(self, value):
        self.skill_service._alert_enabled = value

    @property
    def skill_alert_seconds_overrides(self):
        return self.skill_service._alert_seconds_overrides

    @skill_alert_seconds_overrides.setter
    def skill_alert_seconds_overrides(self, value):
        self.skill_service._alert_seconds_overrides = value

    @property
    def skill_sound_overrides(self):
        return self.skill_service._sound_overrides

    @skill_sound_overrides.setter
    def skill_sound_overrides(self, value):
        self.skill_service._sound_overrides = value

    @property
    def skill_alert_sound_overrides(self):
        return self.skill_service._alert_sound_overrides

    @skill_alert_sound_overrides.setter
    def skill_alert_sound_overrides(self, value):
        self.skill_service._alert_sound_overrides = value

    # --------------------------------------------------
    # 單一進入點：建構完整 domain 鏈
    # --------------------------------------------------

    def _init_domain_backing(self, config_manager):
        """建立 Manager / Service 鏈 + 載入 profile + 初始化 widget 登錄 dict。

        Args:
            config_manager: 已 ready 的 ConfigManager 實例
        """
        self.config_manager = config_manager

        # 1. 領域層
        self.skill_loader   = SkillLoader(config_manager)
        self.skill_manager  = SkillPixmapCache(self.skill_loader)
        self.skill_repo     = SkillRepository(config_manager)
        self.sound_manager  = SoundManager()
        self.skill_service  = SkillService(
            skill_repo=self.skill_repo,
            skill_loader=self.skill_loader,
        )

        # 為 boss 類技能背景生成 TTS（缺檔才生）；提供「{name}」/「{name}準備」兩段
        self._ensure_skill_tts()

        # 2. 第一次啟動：用 mixin factory default 自建「預設配置」；之後都跳過
        default_name = "預設配置"
        if default_name not in config_manager.list_profiles():
            config_manager.save_profile(
                default_name, self._build_factory_default_profile_state()
            )
        # safety net：若仍缺（例如儲存失敗）由 ConfigManager 用空殼補
        config_manager.ensure_default_profile()
        self._load_profile_state(config_manager.get_current_profile())

        # 3. 控制管理器（self 作為 owner）
        self.hotkey_manager  = HotkeyManager(self)
        self.window_manager  = WindowManager(self)

        # 4. UI widget 登錄 dict（V1 / V2 共用）
        self.permanent_vars               = {}
        self.loop_vars                    = {}
        self.alert_enabled_vars           = {}
        self.hotkey_buttons               = {}
        self.cooldown_buttons             = {}
        self.alert_seconds_buttons        = {}
        self.skill_card_widgets           = {}

    def _load_profile_state(self, profile_name):
        """載入指定 profile，同步到 SkillService 與全域設定屬性。

        被 _init_domain_backing 呼叫；亦可在切 profile 時重呼。
        """
        cm = self.config_manager
        self.current_profile_name = profile_name

        profile_data = cm.load_profile(profile_name)
        settings = cm.config.get("settings", {})

        # 螢幕尺寸 → 計算預設技能視窗位置
        screen = QApplication.primaryScreen().geometry()
        default_x = screen.width() // 2
        default_y = screen.height() // 2

        self.player_name          = settings.get("player_name") or "玩家1"
        # skill_start_x/y 在 DEFAULT_USER_SETTINGS 預設為 None（QApplication 尚未建時無法算螢幕中心），
        # 這裡第一次跑才以 primary screen 計算 fallback；`or` 處理 None / 0 / 缺席
        self.skill_start_x        = settings.get("skill_start_x") or default_x
        self.skill_start_y        = settings.get("skill_start_y") or default_y
        # 完成音 / 提前音各自獨立開關；舊檔僅有 enable_sound 時兩者沿用其值（遷移）
        _legacy_enable_sound      = settings.get("enable_sound", True)
        self.enable_end_sound     = settings.get("enable_end_sound", _legacy_enable_sound)
        self.enable_alert_sound   = settings.get("enable_alert_sound", _legacy_enable_sound)
        self.enable_sound         = self.enable_end_sound or self.enable_alert_sound
        self.sound_volume         = settings.get("sound_volume", 100)
        self.sound_manager.set_volume(self.sound_volume / 100.0)
        self.window_alpha         = 0.95
        self.window_size          = settings.get("window_size", 64)
        self.alert_before_seconds = settings.get("alert_before_seconds", 0)
        # 倒數小窗顯示設定（缺 key＝舊版設定檔，用 DEFAULT_USER_SETTINGS 的預設值）
        _defaults = ConfigManager.DEFAULT_USER_SETTINGS
        self.countdown_urgent_color = bool(settings.get(
            "countdown_urgent_color", _defaults["countdown_urgent_color"]))
        self.skill_window_click_through = bool(settings.get(
            "skill_window_click_through", _defaults["skill_window_click_through"]))

        # 快捷鍵限定前景視窗
        self.hotkey_app_filter_enabled = settings.get("hotkey_app_filter_enabled", False)
        self.hotkey_app_target_exe     = settings.get("hotkey_app_target_exe", "")
        self.hotkey_app_target_label   = settings.get("hotkey_app_target_label", "")

        # 音效設定（遷移舊檔名）
        self.global_sound = self.sound_manager.migrate_sound_filename(
            settings.get("global_sound", "")
        )
        self.global_alert_sound = self.sound_manager.migrate_sound_filename(
            settings.get("global_alert_sound", "")
        )

        # 同步到 SkillService
        self.skill_service.alert_before_seconds = self.alert_before_seconds
        self.skill_service.global_sound = self.global_sound
        self.skill_service.global_alert_sound = self.global_alert_sound
        # 技能自訂語音（全域、跨配置）：配置沒設定音效的技能預設念這段文字
        self.skill_service.voice_texts = cm.get_skill_voice_texts(alert=False)
        self.skill_service.alert_voice_texts = cm.get_skill_voice_texts(alert=True)

        if profile_data:
            migrated_data = dict(profile_data)
            migrated_data["sound_overrides"] = {
                k: self.sound_manager.migrate_sound_filename(v)
                for k, v in profile_data.get("sound_overrides", {}).items()
            }
            migrated_data["alert_sound_overrides"] = {
                k: self.sound_manager.migrate_sound_filename(v)
                for k, v in profile_data.get("alert_sound_overrides", {}).items()
            }
            self.skill_service.load_from_profile(migrated_data)
            self._adopt_profile_custom_voices()
        else:
            self.skill_service.reset_all_to_defaults()

    def _adopt_profile_custom_voices(self):
        """v4.18.0 存在配置裡的自訂語音 → 收為全域自訂語音，並寫回設定與配置檔"""
        adopted = self.skill_service.adopt_profile_custom_voices()
        if not adopted:
            return
        for skill_id, text, alert in adopted:
            self.config_manager.set_skill_voice_text(skill_id, text, alert=alert)
        self.auto_save_current_profile()

    def get_skill_voice_text(self, skill_id: str, *, alert: bool) -> str:
        """技能的全域自訂語音文字；沒設定回空字串"""
        svc = self.skill_service
        return (svc.alert_voice_texts if alert else svc.voice_texts).get(skill_id, "")

    def set_skill_voice_text(self, skill_id: str, text: str, *, alert: bool) -> None:
        """設定技能的全域自訂語音文字（所有配置共用）；空字串＝移除"""
        self.config_manager.set_skill_voice_text(skill_id, text, alert=alert)
        svc = self.skill_service
        texts = svc.alert_voice_texts if alert else svc.voice_texts
        text = (text or "").strip()
        if text:
            texts[skill_id] = text
        else:
            texts.pop(skill_id, None)

    # --------------------------------------------------
    # 技能外觀（自訂名稱 / 圖示 —— 全域，所有配置一起變）
    # --------------------------------------------------

    def get_skill_appearance(self, skill_id: str) -> dict:
        """技能目前的外觀狀態（外觀對話框用）

        Returns:
            dict：
                name / icon_path                 — 目前生效的名稱與圖片路徑
                factory_name / factory_icon_path — config.json 的出廠值
                name_overridden / icon_overridden — 是否有自訂（決定「還原預設」要不要亮）
            技能不存在時各欄位為空字串 / False。
        """
        meta = self.skill_loader.get_skill(skill_id) or {}
        factory_name, factory_icon = self.config_manager.get_factory_appearance(skill_id)
        return {
            "name": meta.get("name", ""),
            "icon_path": self.skill_manager.skill_image_paths.get(skill_id),
            "factory_name": factory_name,
            "factory_icon_path": SkillPixmapCache.resolve_icon_path({"icon": factory_icon}),
            "name_overridden": bool(meta.get("name", "")) and meta.get("name") != factory_name,
            "icon_overridden": bool(meta.get("icon_custom")),
        }

    def set_skill_appearance(self, skill_id: str, *, name: str | None = None,
                             icon_source: str | None = None,
                             reset_icon: bool = False) -> bool:
        """更新技能的自訂名稱 / 圖示並即時套用到各層（全域，所有配置共用）

        名稱與圖示是「這個技能長什麼樣」，不是「這份配置怎麼用它」，所以存在
        config_user.json 的 settings 而非 profiles/ —— 改一次所有配置都跟著變。

        Args:
            skill_id:    技能 ID
            name:        新名稱；None＝不動名稱，空字串或與出廠名相同＝還原預設
            icon_source: 來源圖片路徑；None＝不動圖示
            reset_icon:  True＝還原出廠圖示（優先於 icon_source）

        Returns:
            全部成功回傳 True；指定了 icon_source 但來源不是能解碼的圖片回傳 False
            （名稱部分仍會套用）
        """
        cm = self.config_manager
        meta = self.skill_loader.get_skill(skill_id)
        if meta is None:
            return False
        factory_name, factory_icon = cm.get_factory_appearance(skill_id)

        old_name = meta.get("name", "")
        new_name = old_name
        new_icon = meta.get("icon", "")
        new_custom = bool(meta.get("icon_custom"))
        icon_ok = True

        # ── 名稱 ──
        if name is not None:
            candidate = (name or "").strip()[:cm.SKILL_NAME_MAX_LEN]
            # 清空或打回出廠名 → 移除覆寫，而不是存一份和出廠值相同的覆寫
            new_name = candidate if candidate else factory_name
            cm.set_skill_name_override(
                skill_id, "" if new_name == factory_name else new_name
            )

        # ── 圖示 ──
        claimed = cm.get_skill_icon_overrides()
        old_file = claimed.get(skill_id, "")
        if reset_icon:
            if old_file:
                cm.set_skill_icon_override(skill_id, "")
                remove_icon(old_file, cm.get_skill_icon_overrides())
            new_icon, new_custom = factory_icon, False
        elif icon_source:
            filename = import_icon(skill_id, icon_source, claimed)
            if filename:
                cm.set_skill_icon_override(skill_id, filename)
                if old_file and old_file != filename:
                    remove_icon(old_file, cm.get_skill_icon_overrides())
                new_icon, new_custom = filename, True
            else:
                icon_ok = False

        # ── 套用：元資料（小窗共用同一個 dict）→ repo（念名稱 TTS 的來源）→ 圖片快取 ──
        self.skill_loader.update_appearance(
            skill_id, new_name, new_icon, icon_custom=new_custom
        )
        self.skill_repo.update_appearance(skill_id, new_name, new_icon)
        self.skill_manager.invalidate(skill_id)

        # 改名後「念名稱」要念新的，TTS 檔名含名稱 → 缺檔才生，背景跑
        if new_name and new_name != old_name:
            self.sound_manager.ensure_tts({new_name, f"{new_name}準備"})
            self._retarget_name_tts(skill_id, old_name, new_name)

        # 活躍小窗：重載圖片 + 重算音效檔名（念名稱模式的檔名跟著改了）
        wm = getattr(self, "window_manager", None)
        if wm is not None:
            wm.refresh_window_icon(skill_id)
            wm.refresh_window_sound_params(skill_id)

        # V2 技能頁：卡片與頁首快捷鍵列都顯示名稱與圖示
        page = getattr(self, "skill_page_v2", None)
        if page is not None and hasattr(page, "refresh_appearance"):
            page.refresh_appearance(skill_id)
        return icon_ok

    def _retarget_name_tts(self, skill_id: str, old_name: str, new_name: str) -> None:
        """改名後，把各配置裡指向「舊名稱語音檔」的音效覆寫換成新名稱的

        「念名稱」模式在該技能有全域自訂語音時，會把 `tts_{名稱}.wav` 明確寫進
        配置（SkillDetailDialogV2._save_sound_mode）。名稱改了那個值就過時了，
        不一起換的話該配置會繼續念舊名字 —— 而名稱是全域的，每份配置都該跟上。
        """
        if not old_name:
            return
        mapping = {}
        for alert in (False, True):
            old_file = tts_filename_for(f"{old_name}準備" if alert else old_name)
            new_file = tts_filename_for(f"{new_name}準備" if alert else new_name)
            if old_file and new_file and old_file != new_file:
                mapping[old_file] = new_file
        if not mapping:
            return

        # 當前配置改記憶體內的狀態（磁碟上那份由 auto_save_current_profile 覆寫）
        dirty = False
        for overrides in (self.skill_sound_overrides, self.skill_alert_sound_overrides):
            current = overrides.get(skill_id)
            if current in mapping:
                overrides[skill_id] = mapping[current]
                dirty = True
        if dirty:
            self.auto_save_current_profile()
        self.config_manager.retarget_profile_sounds(
            mapping, skip=self.current_profile_name
        )

    def _ensure_skill_tts(self):
        """為所有技能預備 TTS 音檔（背景生成，缺檔才生）

        產生兩段：
            「{name}」     → 冷卻歸零時播放
            「{name}準備」 → 提前提示時播放
        對應 SkillService._default_tts_sound 的查找規則。
        """
        texts = set()
        for meta in self.skill_loader.get_all_skills().values():
            name = (meta.get("name") or "").strip()
            if name:
                texts.add(name)
                texts.add(f"{name}準備")
        # 全域自訂語音文字也先生好，第一次播放不用等
        cm = self.config_manager
        for alert in (False, True):
            texts.update(cm.get_skill_voice_texts(alert=alert).values())
        if texts:
            self.sound_manager.ensure_tts(texts)

    # --------------------------------------------------
    # 內部 UI helper（V1 widget styling；V2 chip 走自有 _v2_apply_accent）
    # --------------------------------------------------

    @staticmethod
    def _apply_btn_style(btn, bg=None, fg=None, hover=None):
        """動態設定 QPushButton 內聯樣式；V2 chip 透過 _v2_apply_accent 接管。"""
        if hasattr(btn, "_v2_apply_accent"):
            btn._v2_apply_accent(bg)
            return

        _bg  = bg or AppTheme.BG_TERTIARY
        _fg  = fg or AppTheme.TEXT_PRIMARY
        _bdr = AppTheme.GOLD_MUTED
        style = (
            f"QPushButton {{"
            f" background-color:{_bg}; color:{_fg};"
            f" border:1px solid {_bdr}; border-radius:3px;"
            f" padding:0px 4px; font-size:10px; font-weight:bold; }}"
        )
        if hover:
            style += f" QPushButton:hover {{ background-color:{hover}; }}"
        btn.setStyleSheet(style)

    def _save_config(self):
        """保存全域設定（profile 狀態由 auto_save_current_profile 負責）"""
        self.config_manager.save()

    def _update_persistent_skill(self, skill_id, reposition: bool = True):
        """依目前的常駐 / 循環旗標建立或收掉待機小窗

        常駐與循環都要常駐顯示，因此只要其一為開就保留 0 待機小窗、兩者皆關才收掉。
        旗標直接讀 SkillService 的即時值，呼叫前請先完成狀態更新。

        Args:
            skill_id:   技能 ID
            reposition: 是否重排固定位置（批次呼叫時傳 False，最後統一重排一次）
        """
        wm = self.window_manager
        persistent = (self.skill_permanent.get(skill_id, False)
                      or self.skill_loop.get(skill_id, False))
        if persistent:
            if skill_id not in wm.active_windows:
                wm.create_permanent_window(skill_id)
        elif skill_id in wm.active_windows:
            wm.active_windows[skill_id].close()
        if reposition:
            self._refresh_window_slots()

    def _refresh_window_slots(self):
        """「有設定」的技能變動 → 小窗固定位置重排

        快捷鍵可能在 pynput 執行緒設定，有 after() 就排回主執行緒再動 UI。
        """
        wm = getattr(self, "window_manager", None)
        if wm is None:
            return
        after = getattr(self, "after", None)
        if callable(after):
            after(0, wm.reposition_all)
        else:
            wm.reposition_all()

    def _dialog_parent(self):
        """V1 App 為 QMainWindow 自身；V2AppContext 取當前 active window。"""
        if isinstance(self, QWidget):
            return self
        return QApplication.activeWindow()

    # --------------------------------------------------
    # 12 個共通 App 互動方法（V1 / V2 共用）
    # --------------------------------------------------

    def get_original_cooldown(self, skill_id):
        """獲取技能的原始冷卻秒數（委派到 SkillService）"""
        return self.skill_service.get_original_cooldown(skill_id)

    def get_alert_seconds(self, skill_id):
        """獲取技能的提前提示秒數（委派到 SkillService）"""
        return self.skill_service.get_alert_seconds(skill_id)

    def get_sound_for_skill(self, skill_id):
        """獲取技能的完成音效檔名（委派到 SkillService）"""
        return self.skill_service.get_sound(skill_id)

    def get_alert_sound_for_skill(self, skill_id):
        """獲取技能的提前提示音效檔名（委派到 SkillService）"""
        return self.skill_service.get_alert_sound(skill_id)

    def auto_save_current_profile(self):
        """自動保存當前配置到檔案（委派到 SkillService）"""
        current_settings = self.skill_service.serialize_to_dict()
        self.config_manager.save_profile(self.current_profile_name, current_settings)

    def update_hotkey_display(self, skill_id, key_str, has_hotkey):
        """更新快捷鍵按鈕顯示"""
        btn = self.hotkey_buttons.get(skill_id)
        if btn:
            btn.setText(key_str if has_hotkey else "未設定")
            self._apply_btn_style(
                btn,
                bg    = AppTheme.ACCENT_YELLOW       if has_hotkey else AppTheme.BG_TERTIARY,
                fg    = "#000000"                    if has_hotkey else AppTheme.TEXT_SECONDARY,
                hover = AppTheme.ACCENT_YELLOW_HOVER if has_hotkey else AppTheme.BG_SECONDARY,
            )
        # V2：通知 SkillPageV2 同步「已設按鍵 / 總數」chip、頁首橫軸、單卡背景
        page = getattr(self, "skill_page_v2", None)
        if page is not None:
            page.refresh_status_counts()
            page.refresh_card(skill_id)
        # 設定 / 清除快捷鍵會改變誰有固定位置
        self._refresh_window_slots()

    def update_skill_setting_exclusive(self, skill_id, setting_type, var):
        """更新技能設定（常駐 / 循環互斥，委派到 SkillService）"""
        new_value = var.isChecked()

        if setting_type == "permanent":
            result = self.skill_service.set_permanent(skill_id, new_value)
        elif setting_type == "loop":
            result = self.skill_service.set_loop(skill_id, new_value)
        else:
            return

        if not result["loop"] and skill_id in self.loop_vars:
            self.loop_vars[skill_id].setChecked(False)
        if not result["permanent"] and skill_id in self.permanent_vars:
            self.permanent_vars[skill_id].setChecked(False)

        # 常駐與循環都要常駐顯示：先收掉舊小窗，再依新旗標重建 0 待機小窗
        if new_value and skill_id in self.window_manager.active_windows:
            self.window_manager.active_windows[skill_id].close()
        self._update_persistent_skill(skill_id)

        self._save_config()
        self.auto_save_current_profile()

    def update_alert_setting(self, skill_id, var):
        """更新提前提示設定（委派到 SkillService）"""
        new_value = var.isChecked()
        self.skill_service.set_alert_enabled(skill_id, new_value)

        if skill_id in self.window_manager.active_windows:
            win = self.window_manager.active_windows[skill_id]
            win.alert_enabled        = new_value
            win.alert_before_seconds = self.get_alert_seconds(skill_id)

        self._save_config()
        self.auto_save_current_profile()

    def edit_alert_seconds(self, skill_id):
        """編輯技能的個別提前提示秒數"""
        self.hotkey_manager.enabled = False
        current = self.skill_service.get_alert_seconds(skill_id)

        new_val, ok = QInputDialog.getInt(
            self._dialog_parent(), "提前提示秒數",
            f"請輸入提前幾秒提示:\n"
            f"(全域預設: {self.alert_before_seconds}秒)\n"
            f"輸入 -1 恢復使用全域設定",
            current, -1, 999,
        )
        self.hotkey_manager.enabled = True

        if ok:
            if new_val == -1:
                self.skill_service.clear_alert_seconds_override(skill_id)
            else:
                self.skill_service.set_alert_seconds_override(skill_id, new_val)

            btn = self.alert_seconds_buttons.get(skill_id)
            if btn:
                if skill_id in self.skill_alert_seconds_overrides:
                    btn.setText(f"{self.skill_alert_seconds_overrides[skill_id]}s")
                    self._apply_btn_style(btn, bg=AppTheme.ACCENT_ORANGE)
                else:
                    btn.setText(f"{self.alert_before_seconds}s")
                    self._apply_btn_style(btn, bg=AppTheme.BG_TERTIARY)

            if skill_id in self.window_manager.active_windows:
                self.window_manager.active_windows[skill_id].alert_before_seconds = \
                    self.get_alert_seconds(skill_id)

            self.auto_save_current_profile()

    def toggle_all(self, setting_type):
        """切換所有技能的設定（全開或全關，委派到 SkillService）"""
        if setting_type == "permanent":
            results = self.skill_service.toggle_all_permanent()
            new_val = next(iter(results.values()), False)

            if new_val:
                for sid in results:
                    if sid in self.loop_vars:
                        self.loop_vars[sid].setChecked(False)
                    if sid in self.window_manager.active_windows:
                        self.window_manager.active_windows[sid].close()

            for sid, val in results.items():
                self._update_persistent_skill(sid, reposition=False)
                if sid in self.permanent_vars:
                    self.permanent_vars[sid].setChecked(val)

        elif setting_type == "loop":
            results = self.skill_service.toggle_all_loop()
            new_val = next(iter(results.values()), False)

            if new_val:
                for sid in results:
                    if sid in self.permanent_vars:
                        self.permanent_vars[sid].setChecked(False)
                    if sid in self.window_manager.active_windows:
                        self.window_manager.active_windows[sid].close()

            for sid, val in results.items():
                if sid in self.loop_vars:
                    self.loop_vars[sid].setChecked(val)
                self._update_persistent_skill(sid, reposition=False)

        elif setting_type == "alert":
            results = self.skill_service.toggle_all_alert()
            for sid, val in results.items():
                if sid in self.alert_enabled_vars:
                    self.alert_enabled_vars[sid].setChecked(val)

        # 批次切換時逐個技能不重排，最後統一重排一次固定位置
        self._refresh_window_slots()
        self._save_config()
        self.auto_save_current_profile()

    def edit_cooldown(self, skill_id):
        """編輯技能冷卻時間（委派到 SkillService）"""
        skill = self.skill_loader.get_skill(skill_id)
        if not skill:
            return

        self.hotkey_manager.enabled = False
        original = self.skill_service.get_original_cooldown(skill_id)

        new_cooldown, ok = QInputDialog.getInt(
            self._dialog_parent(), "修改冷卻時間",
            f"請輸入 {skill['name']} 的新冷卻時間（秒）:\n(原始值: {original}秒)",
            skill["cooldown"], 1, 999,
        )
        self.hotkey_manager.enabled = True

        if ok and new_cooldown != skill["cooldown"]:
            is_modified = self.skill_service.set_cooldown_override(skill_id, new_cooldown)

            btn = self.cooldown_buttons.get(skill_id)
            if btn:
                btn.setText(f"{new_cooldown}秒")
                self._apply_btn_style(
                    btn,
                    bg = AppTheme.ACCENT_BLUE if is_modified else AppTheme.BG_TERTIARY,
                    fg = AppTheme.TEXT_PRIMARY,
                )

            self.auto_save_current_profile()

    def reset_cooldown(self, skill_id):
        """重置技能冷卻時間為預設值（委派到 SkillService）"""
        original = self.skill_service.get_original_cooldown(skill_id)
        skill = self.skill_loader.get_skill(skill_id)
        if not skill or not original or skill["cooldown"] == original:
            return

        self.skill_service.clear_cooldown_override(skill_id)

        btn = self.cooldown_buttons.get(skill_id)
        if btn:
            btn.setText(f"{original}秒")
            self._apply_btn_style(btn, bg=AppTheme.BG_TERTIARY, fg=AppTheme.TEXT_PRIMARY)

        self.auto_save_current_profile()

    def reset_hotkey(self, skill_id):
        """重置技能快捷鍵（委派到 SkillService）"""
        skill = self.skill_loader.get_skill(skill_id)
        if not skill or not skill.get("hotkey"):
            return

        self.skill_service.clear_hotkey(skill_id)
        self.update_hotkey_display(skill_id, "", False)
        self.auto_save_current_profile()

    # --------------------------------------------------
    # Profile 切換（V2 dropdown 用；V1 走 ProfileManagerDialog）
    # --------------------------------------------------

    def apply_settings(self, result: dict) -> None:
        """套用 SettingsDialog 結果（V1 / V2 共用）

        result 必須含以下 key：
            x / y / enable_end_sound / enable_alert_sound / alert_before_seconds /
            window_size / global_sound / global_alert_sound / sound_volume
        選填（缺 key 沿用現值）：
            hotkey_app_filter_enabled / hotkey_app_target_exe / hotkey_app_target_label /
            countdown_urgent_color / skill_window_click_through
        """
        old_window_size = self.window_size
        old_xy          = (self.skill_start_x, self.skill_start_y)

        # 1. 寫回 self
        self.skill_start_x        = result["x"]
        self.skill_start_y        = result["y"]
        self.enable_end_sound     = result.get("enable_end_sound", True)
        self.enable_alert_sound   = result.get("enable_alert_sound", True)
        self.enable_sound         = self.enable_end_sound or self.enable_alert_sound
        self.alert_before_seconds = result["alert_before_seconds"]
        self.window_size          = result["window_size"]
        self.global_sound         = result.get("global_sound", "")
        self.global_alert_sound   = result.get("global_alert_sound", "")
        self.sound_volume         = result.get("sound_volume", 100)
        self.hotkey_app_filter_enabled = result.get(
            "hotkey_app_filter_enabled", self.hotkey_app_filter_enabled)
        self.hotkey_app_target_exe     = result.get(
            "hotkey_app_target_exe", self.hotkey_app_target_exe)
        self.hotkey_app_target_label   = result.get(
            "hotkey_app_target_label", self.hotkey_app_target_label)
        # 倒數小窗顯示設定（缺 key 沿用現值 —— 其他呼叫端不一定帶這兩個 key）
        self.countdown_urgent_color = bool(result.get(
            "countdown_urgent_color", self.countdown_urgent_color))
        self.skill_window_click_through = bool(result.get(
            "skill_window_click_through", self.skill_window_click_through))

        # 2. 音量同步
        self.sound_manager.set_volume(self.sound_volume / 100.0)

        # 3. 同步全域設定到 SkillService
        self.skill_service.alert_before_seconds = self.alert_before_seconds
        self.skill_service.global_sound         = self.global_sound
        self.skill_service.global_alert_sound   = self.global_alert_sound

        # 4. 持久化
        cm = self.config_manager
        cm.set_settings("skill_start_x",        self.skill_start_x)
        cm.set_settings("skill_start_y",        self.skill_start_y)
        cm.set_settings("enable_sound",         self.enable_sound)
        cm.set_settings("enable_end_sound",     self.enable_end_sound)
        cm.set_settings("enable_alert_sound",   self.enable_alert_sound)
        cm.set_settings("alert_before_seconds", self.alert_before_seconds)
        cm.set_settings("window_size",          self.window_size)
        cm.set_settings("global_sound",         self.global_sound)
        cm.set_settings("global_alert_sound",   self.global_alert_sound)
        cm.set_settings("sound_volume",         self.sound_volume)
        cm.set_settings("hotkey_app_filter_enabled", self.hotkey_app_filter_enabled)
        cm.set_settings("hotkey_app_target_exe",     self.hotkey_app_target_exe)
        cm.set_settings("hotkey_app_target_label",   self.hotkey_app_target_label)
        cm.set_settings("countdown_urgent_color",     self.countdown_urgent_color)
        cm.set_settings("skill_window_click_through", self.skill_window_click_through)
        cm.save()

        # 5. 更新使用全域預設的提前秒數按鈕（沒被個別 override 的）
        for sid, btn in self.alert_seconds_buttons.items():
            if sid not in self.skill_alert_seconds_overrides:
                btn.setText(f"{self.alert_before_seconds}s")

        # 6. window_manager 條件式同步
        if self.window_size != old_window_size:
            self.window_manager.close_all()
            self.window_manager.initialize_persistent_skills()
        else:
            for sid, win in self.window_manager.active_windows.items():
                win.enable_end_sound   = self.enable_end_sound
                win.enable_alert_sound = self.enable_alert_sound
                self.window_manager.refresh_window_sound_params(sid)
            if (self.skill_start_x, self.skill_start_y) != old_xy:
                self.window_manager.reposition_all()

        # 倒數小窗顯示設定：即時套用到存活小窗，不重建（重建會中斷進行中的倒數）
        for win in list(self.window_manager.active_windows.values()):
            win.urgent_color_enabled = self.countdown_urgent_color
        self.window_manager.set_click_through_enabled(self.skill_window_click_through)

        # 7. toast 回饋
        toast = getattr(self, "toast", None)
        if toast is not None:
            toast.show("設定已保存並套用", "success")

    # --------------------------------------------------
    # Profile CRUD（V1 ProfileManagerDialog / V2 ProfileManagerDialogV2 共用）
    # --------------------------------------------------

    def _refresh_skill_page_v2_profile_selector(self):
        """變更 profile 列表後通知 V2 skill page 重整 dropdown。"""
        page = getattr(self, "skill_page_v2", None)
        if page is not None and hasattr(page, "refresh_profile_selector"):
            page.refresh_profile_selector()

    def _toast_or_skip(self, msg: str, kind: str = "info"):
        toast = getattr(self, "toast", None)
        if toast is not None:
            toast.show(msg, kind)

    def _build_factory_default_profile_state(self) -> dict:
        """Factory default profile state（V2 新增 + 第一次啟動共用）。

        - 「提前提示」boss 類秒數長不需要提前 → False；其他（player / item）秒數短 → True
        - 其他全部初始為 False / 空
        """
        all_skills = self.skill_manager.get_all_skills()
        return {
            "hotkeys": {},
            "permanent":     {sid: False for sid in all_skills},
            "loop":          {sid: False for sid in all_skills},
            "alert_enabled": {
                sid: (meta.get("category") != "boss")
                for sid, meta in all_skills.items()
            },
            "cooldown_overrides": {},
            # 空 = 全部套預設折疊規則（玩家職業分組折疊、共通展開）
            "collapsed_groups": {},
            # 空 = 預設順序（職業順序 + config.json 順序）
            "group_order": {},
            "skill_order": {},
        }

    # --------------------------------------------------
    # 技能頁分組折疊
    # --------------------------------------------------

    def is_group_collapsed(self, category: str, subcategory: str) -> bool:
        """分組是否折疊：profile 明確值優先，缺鍵套 job_groups 預設規則"""
        ids = (self.skill_manager.get_categories(category) or {}).get(subcategory, [])
        has_state = any(
            (self.skill_manager.get_skill(sid) or {}).get("hotkey")
            or self.skill_permanent.get(sid, False)
            or self.skill_loop.get(sid, False)
            for sid in ids
        )
        return _resolve_group_collapsed(
            category, subcategory,
            self.skill_service.get_collapsed_groups(), has_state,
        )

    def set_group_collapsed(self, category: str, subcategory: str, collapsed: bool) -> None:
        """記錄分組折疊狀態並存回當前 profile"""
        self.skill_service.set_group_collapsed(
            collapse_key(category, subcategory), collapsed
        )
        self.auto_save_current_profile()

    # --------------------------------------------------
    # 技能頁拖曳排序（同時決定倒數小窗的排列順序）
    # --------------------------------------------------

    def get_skill_sections(self, category: str) -> list[tuple[str, list[str]]]:
        """某分類的分組與卡片順序 [(subcategory, [skill_id, ...])]

        預設＝職業順序 + config.json 順序，再套當前 profile 的拖曳排序。
        技能頁與 WindowManager 共用，確保兩邊順序一致。
        """
        categories = self.skill_manager.get_categories(category) or {}
        sections = sort_sections(category, [(sub, list(ids)) for sub, ids in categories.items()])
        return apply_custom_order(
            category, sections,
            self.skill_service.get_group_order(),
            self.skill_service.get_skill_order(),
        )

    def move_skill_group(self, category: str, subcategory: str,
                         before: str | None) -> None:
        """把分組拖到 before 分組前面（None = 最後），存回 profile 並重排小窗"""
        names = [sub for sub, _ in self.get_skill_sections(category)]
        new = move_before(names, subcategory, before)
        if new == names:
            return
        self.skill_service.set_group_order(category, new)
        self._after_order_changed()

    def move_skill_card(self, category: str, subcategory: str, skill_id: str,
                        before: str | None) -> None:
        """把卡片拖到同分組 before 卡片前面（None = 最後），存回 profile 並重排小窗"""
        ids = dict(self.get_skill_sections(category)).get(subcategory, [])
        new = move_before(ids, skill_id, before)
        if new == ids:
            return
        self.skill_service.set_skill_order(collapse_key(category, subcategory), new)
        self._after_order_changed()

    def _after_order_changed(self) -> None:
        self.auto_save_current_profile()
        self._refresh_window_slots()

    def _apply_job_template(self, state: dict, template: str) -> None:
        """把職業範本套到新 profile state（就地修改）

        展開範本分組、其餘玩家分組折疊；範本 buff 預設常駐 + 提前提示。
        config.json 不存在的 buff id 略過。

        Raises:
            KeyError: 範本名稱不存在
        """
        player_groups = list((self.skill_manager.get_categories("player") or {}).keys())
        overrides = build_template_overrides(template, player_groups)
        state["collapsed_groups"] = overrides["collapsed_groups"]
        all_skills = self.skill_manager.get_all_skills()
        for sid in overrides["permanent_on"]:
            if sid not in all_skills:
                continue
            state["permanent"][sid] = True
            state["loop"][sid] = False
            state["alert_enabled"][sid] = True

    def create_profile(self, name: str, template: str | None = None) -> bool:
        """新增 profile；name 重複 / 空字串 / 範本不存在會 toast error 並回 False。

        Args:
            name:     配置名稱
            template: 職業範本名稱（job_groups.JOB_TEMPLATES 的 key）；None = 不套範本
        """
        name = (name or "").strip()
        if not name:
            self._toast_or_skip("配置名稱不可為空", "error")
            return False
        if name in self.config_manager.list_profiles():
            self._toast_or_skip(f"配置 '{name}' 已存在！", "error")
            return False
        default_state = self._build_factory_default_profile_state()
        if template:
            try:
                self._apply_job_template(default_state, template)
            except KeyError:
                self._toast_or_skip(f"找不到職業範本「{template}」", "error")
                return False
        ok = self.config_manager.save_profile(name, default_state)
        if not ok:
            self._toast_or_skip("新增失敗", "error")
            return False
        suffix = f"（範本：{template}）" if template else ""
        self._toast_or_skip(f"已新增配置「{name}」{suffix}", "success")
        self._refresh_skill_page_v2_profile_selector()
        return True

    def duplicate_profile(self, source: str, new_name: str) -> bool:
        new_name = (new_name or "").strip()
        if not new_name:
            self._toast_or_skip("配置名稱不可為空", "error")
            return False
        if new_name in self.config_manager.list_profiles():
            self._toast_or_skip(f"配置 '{new_name}' 已存在！", "error")
            return False
        source_data = self.config_manager.load_profile(source)
        if source_data is None:
            self._toast_or_skip(f"無法載入來源配置 '{source}'", "error")
            return False
        ok = self.config_manager.save_profile(new_name, source_data)
        if not ok:
            self._toast_or_skip("複製失敗", "error")
            return False
        self._toast_or_skip(f"已複製配置「{source}」→「{new_name}」", "success")
        self._refresh_skill_page_v2_profile_selector()
        return True

    def rename_profile(self, old_name: str, new_name: str) -> bool:
        new_name = (new_name or "").strip()
        if not new_name:
            self._toast_or_skip("配置名稱不可為空", "error")
            return False
        if new_name in self.config_manager.list_profiles():
            self._toast_or_skip(f"配置 '{new_name}' 已存在！", "error")
            return False
        ok = self.config_manager.rename_profile(old_name, new_name)
        if not ok:
            self._toast_or_skip("重命名失敗", "error")
            return False
        if old_name == self.current_profile_name:
            self.current_profile_name = new_name
            self.config_manager.set_current_profile(new_name)
        self._toast_or_skip(f"已重命名「{old_name}」→「{new_name}」", "success")
        self._refresh_skill_page_v2_profile_selector()
        return True

    def delete_profile(self, name: str) -> bool:
        if name == self.current_profile_name:
            self._toast_or_skip("無法刪除當前正在使用的配置！", "error")
            return False
        ok = self.config_manager.delete_profile(name)
        if not ok:
            self._toast_or_skip("刪除失敗", "error")
            return False
        self._toast_or_skip(f"已刪除配置「{name}」", "success")
        self._refresh_skill_page_v2_profile_selector()
        return True

    def switch_profile(self, name: str):
        """切換到指定 profile，重載 SkillService、重建常駐視窗、請 V2 skill 頁 rebuild。

        no-op if name == current_profile_name。
        """
        if name == self.current_profile_name:
            return
        self.config_manager.set_current_profile(name)
        self.config_manager.save()
        self._load_profile_state(name)
        # 同步常駐視窗：關掉舊 profile 的所有視窗，依新 profile 重建常駐
        self.window_manager.close_all()
        self.window_manager.initialize_persistent_skills()
        page = getattr(self, "skill_page_v2", None)
        if page is not None:
            if hasattr(page, "rebuild"):
                page.rebuild()
            # 同步 dropdown currentText 到新 profile
            if hasattr(page, "refresh_profile_selector"):
                page.refresh_profile_selector()
        # 使用者回饋
        toast = getattr(self, "toast", None)
        if toast is not None:
            toast.show(f"已切換到「{name}」", "success")
