"""
服務層模組
集中業務邏輯，App 成為薄協調層。

此模組零 Qt 依賴，僅依賴 Repository 和 Domain Models。
"""

from __future__ import annotations

import re


# 每技能音效「靜音（不播放）」的 sentinel；與 ""（使用全域）明確區分。
# 不含副檔名，不會與真實音效檔名衝突。
MUTE_SENTINEL = "__mute__"


def tts_filename_for(text: str) -> str:
    """TTS WAV 檔名規則（與 SoundManager.tts_filename 對應）

    boss 類技能預設用此規則查找音效檔：
        sound       → tts_{name}.wav
        alert_sound → tts_{name}準備.wav
    """
    cleaned = re.sub(r'[\\/:\*\?"<>\|\r\n]', "", text or "").strip()
    return f"tts_{cleaned}.wav" if cleaned else ""


def tts_text_from_filename(filename: str) -> str:
    """tts_filename_for 的反向：tts_{文字}.wav → 文字；不是 TTS 檔回 ""（與 SoundManager 對應）"""
    if not filename or not filename.startswith("tts_") or not filename.endswith(".wav"):
        return ""
    return filename[len("tts_"):-len(".wav")].strip()


class SkillService:
    """技能業務邏輯服務 — 狀態查詢、互斥變更、覆寫管理、配置序列化

    Args:
        skill_repo:           SkillRepository 實例（唯讀元資料）
        skill_loader:         SkillLoader 實例（runtime 技能 dict）
        alert_before_seconds: 全域提前提示秒數
        global_sound:         全域提示音檔名
        global_alert_sound:   全域提前提示音檔名
    """

    def __init__(
        self,
        skill_repo: SkillRepository,
        skill_loader: SkillLoader,
        alert_before_seconds: int = 0,
        global_sound: str = "",
        global_alert_sound: str = "",
    ) -> None:
        self._skill_repo = skill_repo
        self._skill_loader = skill_loader

        # 全域設定（App 會同步更新）
        self.alert_before_seconds = alert_before_seconds
        self.global_sound = global_sound
        self.global_alert_sound = global_alert_sound
        # 技能自訂語音文字（全域、跨配置）：skill_id → 要念的文字。
        # 配置沒有該技能的音效覆寫時，預設念這段文字（取代念技能名稱）
        self.voice_texts: dict[str, str] = {}
        self.alert_voice_texts: dict[str, str] = {}

        # 狀態 dict（由 App._init_state 遷入，Service 持有）
        self._permanent: dict[str, bool] = {}
        self._loop: dict[str, bool] = {}
        self._alert_enabled: dict[str, bool] = {}
        self._cooldown_overrides: dict[str, int] = {}
        self._alert_seconds_overrides: dict[str, int] = {}
        self._sound_overrides: dict[str, str] = {}
        self._alert_sound_overrides: dict[str, str] = {}
        self._hotkeys: dict[str, str] = {}  # skill_id → hotkey
        # 技能頁分組折疊狀態："<category>:<subcategory>" → True(折疊)/False(展開)；
        # 缺鍵由 job_groups.is_group_collapsed 套預設規則
        self._collapsed_groups: dict[str, bool] = {}
        # 技能頁拖曳排序：category → [subcategory]、"<category>:<subcategory>" → [skill_id]；
        # 缺鍵沿用預設順序（見 job_groups.apply_custom_order）
        self._group_order: dict[str, list[str]] = {}
        self._skill_order: dict[str, list[str]] = {}

    # --------------------------------------------------
    # 狀態查詢 (Task 1.2)
    # --------------------------------------------------

    def is_permanent(self, skill_id: str) -> bool:
        """查詢技能是否為常駐"""
        return self._permanent.get(skill_id, False)

    def is_loop(self, skill_id: str) -> bool:
        """查詢技能是否為循環"""
        return self._loop.get(skill_id, False)

    def is_alert_enabled(self, skill_id: str) -> bool:
        """查詢技能是否啟用提前提示

        fallback 規則：dict 無此 key 時（既有 profile 沒 sync 到新加的 sid），
        道具類（category=item）預設 True，其他預設 False。
        因道具 buff cooldown 通常較短、玩家普遍需要提前提示，預設 enabled
        比預設 disabled 更貼近使用者預期。
        """
        if skill_id in self._alert_enabled:
            return self._alert_enabled[skill_id]
        skill = self._skill_loader.get_skill(skill_id) if self._skill_loader else None
        if skill and skill.get("category") == "item":
            return True
        return False

    def get_effective_cooldown(self, skill_id: str) -> int:
        """取得有效冷卻時間（覆寫值或原始值）"""
        if skill_id in self._cooldown_overrides:
            return self._cooldown_overrides[skill_id]
        meta = self._skill_repo.get(skill_id)
        return meta.cooldown if meta else 0

    def get_alert_seconds(self, skill_id: str) -> int:
        """取得提前提示秒數（覆寫值或全域預設）"""
        return self._alert_seconds_overrides.get(
            skill_id, self.alert_before_seconds
        )

    def get_sound(self, skill_id: str) -> str:
        """取得完成提示音檔名（覆寫 / 靜音 / 類別預設 / 全域）

        四態：sentinel → 靜音；非空覆寫檔名 → 該檔；空覆寫 → 類別預設（boss 走 TTS）→ 全域。
        全域開關是否關閉由播放端（SkillWindow.enable_end_sound）把關。
        """
        override = self._sound_overrides.get(skill_id)
        if override == MUTE_SENTINEL:
            return ""
        if override:
            return override
        return self._default_tts_sound(skill_id, alert=False) or self.global_sound

    def get_alert_sound(self, skill_id: str) -> str:
        """取得提前提示音檔名（覆寫 / 靜音 / 類別預設 / 全域）

        四態同 get_sound；全域開關由 SkillWindow.enable_alert_sound 把關。
        """
        override = self._alert_sound_overrides.get(skill_id)
        if override == MUTE_SENTINEL:
            return ""
        if override:
            return override
        return self._default_tts_sound(skill_id, alert=True) or self.global_alert_sound

    def _default_tts_sound(self, skill_id: str, *, alert: bool) -> str:
        """技能的預設音效：有全域自訂語音就念自訂文字，否則念技能名稱

        Args:
            alert: True 為提前提示音；False 為完成提示音
        """
        texts = self.alert_voice_texts if alert else self.voice_texts
        custom = texts.get(skill_id, "")
        if custom:
            return tts_filename_for(custom)
        return self.name_tts_sound(skill_id, alert=alert)

    def name_tts_sound(self, skill_id: str, *, alert: bool) -> str:
        """念出技能名稱的 TTS 檔名（提前提示音接「準備」後綴）"""
        if self._skill_repo is None:
            return ""
        meta = self._skill_repo.get(skill_id)
        if not meta or not meta.name:
            return ""
        text = f"{meta.name}準備" if alert else meta.name
        return tts_filename_for(text)

    def get_hotkey(self, skill_id: str) -> str:
        """取得技能快捷鍵"""
        return self._hotkeys.get(skill_id, "")

    def get_original_cooldown(self, skill_id: str) -> int | None:
        """取得技能原始冷卻時間"""
        meta = self._skill_repo.get(skill_id)
        return meta.cooldown if meta else None

    # --------------------------------------------------
    # 互斥狀態變更 (Task 1.3)
    # --------------------------------------------------

    def set_permanent(self, skill_id: str, value: bool) -> dict:
        """設定常駐狀態，啟用時自動關閉循環

        Returns:
            {"permanent": bool, "loop": bool}
        """
        if value:
            self._loop[skill_id] = False
        self._permanent[skill_id] = value
        return {
            "permanent": self._permanent[skill_id],
            "loop": self._loop.get(skill_id, False),
        }

    def set_loop(self, skill_id: str, value: bool) -> dict:
        """設定循環狀態，啟用時自動關閉常駐

        Returns:
            {"permanent": bool, "loop": bool}
        """
        if value:
            self._permanent[skill_id] = False
        self._loop[skill_id] = value
        return {
            "permanent": self._permanent.get(skill_id, False),
            "loop": self._loop[skill_id],
        }

    # --------------------------------------------------
    # 覆寫管理 (Task 1.4)
    # --------------------------------------------------

    def set_cooldown_override(self, skill_id: str, seconds: int) -> bool:
        """設定冷卻時間覆寫

        Returns:
            True 表示與原始值不同（已修改）
        """
        self._cooldown_overrides[skill_id] = seconds
        # 同步 skill_manager runtime dict
        skill = self._skill_loader.get_skill(skill_id)
        if skill:
            skill["cooldown"] = seconds
        original = self.get_original_cooldown(skill_id)
        return original is not None and seconds != original

    def clear_cooldown_override(self, skill_id: str) -> None:
        """清除冷卻時間覆寫，還原為原始值"""
        self._cooldown_overrides.pop(skill_id, None)
        original = self.get_original_cooldown(skill_id)
        if original is not None:
            skill = self._skill_loader.get_skill(skill_id)
            if skill:
                skill["cooldown"] = original

    def set_alert_seconds_override(self, skill_id: str, seconds: int) -> None:
        """設定提前提示秒數覆寫"""
        self._alert_seconds_overrides[skill_id] = seconds

    def clear_alert_seconds_override(self, skill_id: str) -> None:
        """清除提前提示秒數覆寫"""
        self._alert_seconds_overrides.pop(skill_id, None)

    def set_alert_enabled(self, skill_id: str, value: bool) -> None:
        """設定提前提示開關"""
        self._alert_enabled[skill_id] = value

    def set_sound_override(self, skill_id: str, filename: str) -> None:
        """設定提示音覆寫"""
        self._sound_overrides[skill_id] = filename

    def clear_sound_override(self, skill_id: str) -> None:
        """清除提示音覆寫"""
        self._sound_overrides.pop(skill_id, None)

    def set_alert_sound_override(self, skill_id: str, filename: str) -> None:
        """設定提前提示音覆寫"""
        self._alert_sound_overrides[skill_id] = filename

    def clear_alert_sound_override(self, skill_id: str) -> None:
        """清除提前提示音覆寫"""
        self._alert_sound_overrides.pop(skill_id, None)

    def adopt_profile_custom_voices(self) -> list[tuple[str, str, bool]]:
        """把配置裡的自訂語音覆寫收為全域自訂語音（v4.18.0 存在配置裡的舊資料）

        只收「全域還沒有該技能自訂文字」且「不是念技能名稱」的 tts 覆寫；
        收下後移除該配置的覆寫，讓它跟著全域走（目前播放結果不變）。

        Returns:
            新收下的 [(skill_id, 文字, 是否為提前提示音)]；呼叫端負責寫回設定與配置檔
        """
        adopted: list[tuple[str, str, bool]] = []
        for alert, overrides, texts in (
            (False, self._sound_overrides, self.voice_texts),
            (True, self._alert_sound_overrides, self.alert_voice_texts),
        ):
            for skill_id, filename in list(overrides.items()):
                text = tts_text_from_filename(filename)
                if not text or skill_id in texts:
                    continue
                name_file = self.name_tts_sound(skill_id, alert=alert)
                if not name_file or filename == name_file:
                    continue
                texts[skill_id] = text
                overrides.pop(skill_id)
                adopted.append((skill_id, text, alert))
        return adopted

    # --------------------------------------------------
    # 快捷鍵管理 (Task 1.5)
    # --------------------------------------------------

    def set_hotkey(self, skill_id: str, key_str: str) -> str | None:
        """設定技能快捷鍵（含衝突偵測）

        Returns:
            被替換的 skill_id，或 None 無衝突
        """
        displaced = None
        if key_str:
            existing = self.find_by_hotkey(key_str)
            if existing and existing != skill_id:
                displaced = existing
                self._hotkeys[existing] = ""
                # 同步 skill_manager runtime dict
                skill = self._skill_loader.get_skill(existing)
                if skill:
                    skill["hotkey"] = ""

        self._hotkeys[skill_id] = key_str
        skill = self._skill_loader.get_skill(skill_id)
        if skill:
            skill["hotkey"] = key_str

        return displaced

    def clear_hotkey(self, skill_id: str) -> None:
        """清除技能快捷鍵"""
        self._hotkeys[skill_id] = ""
        skill = self._skill_loader.get_skill(skill_id)
        if skill:
            skill["hotkey"] = ""

    def find_by_hotkey(self, key_str: str) -> str | None:
        """依快捷鍵查詢 skill_id（大小寫不敏感）

        注意：_hotkeys 僅在 load_from_profile / set_hotkey / clear_hotkey 時同步。
        hotkey_manager 目前直接寫 skill_manager dict，不經過此處。
        遷移 hotkey_manager 前，勿以此方法替代 skill_manager.get_skill_by_hotkey()。
        """
        if not key_str:
            return None
        key_upper = key_str.upper()
        for sid, hk in self._hotkeys.items():
            if hk.upper() == key_upper:
                return sid
        return None

    # --------------------------------------------------
    # 分組折疊狀態
    # --------------------------------------------------

    def get_collapsed_groups(self) -> dict[str, bool]:
        """取得分組折疊狀態（明確值；缺鍵代表沿用預設規則）"""
        return self._collapsed_groups.copy()

    def set_group_collapsed(self, key: str, collapsed: bool) -> None:
        """設定單一分組的折疊狀態

        Args:
            key:       job_groups.collapse_key(category, subcategory)
            collapsed: True = 折疊
        """
        self._collapsed_groups[key] = bool(collapsed)

    # --------------------------------------------------
    # 技能頁拖曳排序
    # --------------------------------------------------

    def get_group_order(self) -> dict[str, list[str]]:
        """分組自訂順序 {category: [subcategory, ...]}（複本）"""
        return {k: list(v) for k, v in self._group_order.items()}

    def get_skill_order(self) -> dict[str, list[str]]:
        """分組內卡片自訂順序 {"<category>:<subcategory>": [skill_id, ...]}（複本）"""
        return {k: list(v) for k, v in self._skill_order.items()}

    def set_group_order(self, category: str, subcategories: list[str]) -> None:
        """設定某分類的分組順序（完整清單）"""
        self._group_order[category] = [str(x) for x in subcategories]

    def set_skill_order(self, key: str, skill_ids: list[str]) -> None:
        """設定某分組的卡片順序（完整清單）

        Args:
            key:       job_groups.collapse_key(category, subcategory)
            skill_ids: 該分組全部技能 id，依新順序
        """
        self._skill_order[key] = [str(x) for x in skill_ids]

    @staticmethod
    def _sanitize_order_map(raw) -> dict[str, list[str]]:
        """profile 讀入的 group_order / skill_order 只保留 str → list[str]，其餘丟棄"""
        if not isinstance(raw, dict):
            return {}
        return {
            k: [x for x in v if isinstance(x, str)]
            for k, v in raw.items()
            if isinstance(k, str) and isinstance(v, list)
        }

    @staticmethod
    def _sanitize_collapsed_groups(raw) -> dict[str, bool]:
        """profile 讀入的 collapsed_groups 只保留 str → bool，其餘丟棄（手改壞檔不致誤判）"""
        if not isinstance(raw, dict):
            return {}
        return {k: v for k, v in raw.items()
                if isinstance(k, str) and isinstance(v, bool)}

    # --------------------------------------------------
    # 批次操作 (Task 1.6)
    # --------------------------------------------------

    def toggle_all_permanent(self) -> dict[str, bool]:
        """切換所有技能的常駐狀態

        Returns:
            {skill_id: new_value} 全部技能的新常駐值
        """
        all_ids = list(self._permanent.keys())
        all_on = all(self._permanent.get(sid, False) for sid in all_ids)
        new_val = not all_on

        if new_val:
            for sid in all_ids:
                self._loop[sid] = False
        for sid in all_ids:
            self._permanent[sid] = new_val

        return {sid: new_val for sid in all_ids}

    def toggle_all_loop(self) -> dict[str, bool]:
        """切換所有技能的循環狀態

        Returns:
            {skill_id: new_value} 全部技能的新循環值
        """
        all_ids = list(self._loop.keys())
        all_on = all(self._loop.get(sid, False) for sid in all_ids)
        new_val = not all_on

        if new_val:
            for sid in all_ids:
                self._permanent[sid] = False
        for sid in all_ids:
            self._loop[sid] = new_val

        return {sid: new_val for sid in all_ids}

    def toggle_all_alert(self) -> dict[str, bool]:
        """切換所有技能的提前提示狀態

        Returns:
            {skill_id: new_value} 全部技能的新提前提示值
        """
        all_ids = list(self._alert_enabled.keys())
        all_on = all(self._alert_enabled.get(sid, False) for sid in all_ids)
        new_val = not all_on

        for sid in all_ids:
            self._alert_enabled[sid] = new_val

        return {sid: new_val for sid in all_ids}

    # --------------------------------------------------
    # 配置序列化 (Task 1.7)
    # --------------------------------------------------

    def serialize_to_dict(self) -> dict:
        """將當前狀態序列化為 profile JSON 格式

        Returns:
            profile 資料字典
        """
        return {
            "hotkeys": {
                sid: skill.get("hotkey", "")
                for sid, skill in self._skill_loader.get_all_skills().items()
            },
            "permanent": self._permanent.copy(),
            "loop": self._loop.copy(),
            "alert_enabled": self._alert_enabled.copy(),
            "cooldown_overrides": self._cooldown_overrides.copy(),
            "alert_seconds_overrides": self._alert_seconds_overrides.copy(),
            "sound_overrides": self._sound_overrides.copy(),
            "alert_sound_overrides": self._alert_sound_overrides.copy(),
            "collapsed_groups": self._collapsed_groups.copy(),
            "group_order": self.get_group_order(),
            "skill_order": self.get_skill_order(),
        }

    def load_from_profile(self, profile_data: dict) -> None:
        """從 profile dict 載入狀態（替換所有狀態）"""
        self._permanent = profile_data.get("permanent", {}).copy()
        self._loop = profile_data.get("loop", {}).copy()
        self._alert_enabled = profile_data.get("alert_enabled", {}).copy()
        self._alert_seconds_overrides = profile_data.get(
            "alert_seconds_overrides", {}
        ).copy()
        self._sound_overrides = profile_data.get("sound_overrides", {}).copy()
        self._alert_sound_overrides = profile_data.get(
            "alert_sound_overrides", {}
        ).copy()
        self._collapsed_groups = self._sanitize_collapsed_groups(
            profile_data.get("collapsed_groups")
        )
        self._group_order = self._sanitize_order_map(profile_data.get("group_order"))
        self._skill_order = self._sanitize_order_map(profile_data.get("skill_order"))

        # 確保所有技能都有預設值
        for skill_id in self._skill_loader.get_all_skills():
            self._permanent.setdefault(skill_id, False)
            self._loop.setdefault(skill_id, False)
            self._alert_enabled.setdefault(skill_id, False)

        # 同步 hotkeys 到 skill_manager
        self._hotkeys.clear()
        hotkeys = profile_data.get("hotkeys", {})
        for skill_id, skill in self._skill_loader.get_all_skills().items():
            original = self.get_original_cooldown(skill_id)
            if original:
                skill["cooldown"] = original
            skill["hotkey"] = ""

        for skill_id, hotkey in hotkeys.items():
            skill = self._skill_loader.get_skill(skill_id)
            if skill:
                skill["hotkey"] = hotkey
                self._hotkeys[skill_id] = hotkey

        # 同步 cooldown_overrides 到 skill_manager 和 _cooldown_overrides
        self._cooldown_overrides.clear()
        cooldown_overrides = profile_data.get("cooldown_overrides", {})
        for skill_id, cooldown in cooldown_overrides.items():
            skill = self._skill_loader.get_skill(skill_id)
            if skill:
                skill["cooldown"] = cooldown
                self._cooldown_overrides[skill_id] = cooldown

    def reset_all_to_defaults(self) -> None:
        """重置所有狀態為預設值"""
        for skill_id in self._skill_loader.get_all_skills():
            self._permanent[skill_id] = False
            self._loop[skill_id] = False
            self._alert_enabled[skill_id] = False

        self._cooldown_overrides.clear()
        self._alert_seconds_overrides.clear()
        self._sound_overrides.clear()
        self._alert_sound_overrides.clear()
        self._collapsed_groups.clear()
        self._group_order.clear()
        self._skill_order.clear()
        self._hotkeys.clear()

        # 還原 skill_manager 的 runtime 值
        for skill_id, skill in self._skill_loader.get_all_skills().items():
            original = self.get_original_cooldown(skill_id)
            if original:
                skill["cooldown"] = original
            skill["hotkey"] = ""


class MonsterService:
    """怪物業務邏輯服務 — 狀態查詢、重生時間管理、快捷鍵管理

    Args:
        config_manager: ConfigManager 實例
    """

    def __init__(self, config_manager: ConfigManager) -> None:
        self._cm = config_manager
        # 建立 monster_id → dict 的快取索引
        self._index: dict[str, dict] = {
            m["id"]: m
            for m in self._cm.config.get("monsters", [])
        }

    # --------------------------------------------------
    # 查詢方法 (Task 1.10)
    # --------------------------------------------------

    def get(self, monster_id: str) -> dict | None:
        """取得怪物資料 dict"""
        return self._index.get(monster_id)

    def get_by_hotkey(self, key_str: str) -> dict | None:
        """依快捷鍵查詢怪物（大小寫不敏感）"""
        if not key_str:
            return None
        key_upper = key_str.upper()
        for m in self._index.values():
            if m.get("hotkey", "").upper() == key_upper:
                return m
        return None

    def get_all(self) -> list[dict]:
        """取得所有怪物資料"""
        return self._cm.config.get("monsters", [])

    def get_original_respawn_time(self, monster_id: str) -> int | None:
        """取得怪物原始重生時間"""
        return self._cm.get_original_respawn_time(monster_id)

    # --------------------------------------------------
    # 重生時間管理 (Task 1.11)
    # --------------------------------------------------

    def set_respawn_time(self, monster_id: str, seconds: int) -> bool:
        """設定怪物重生時間

        Returns:
            True 表示與原始值不同（已修改）
        """
        monster = self._index.get(monster_id)
        if not monster:
            return False
        monster["respawn_time"] = seconds
        original = self.get_original_respawn_time(monster_id)
        return original is not None and seconds != original

    def reset_respawn_time(self, monster_id: str) -> int | None:
        """重置怪物重生時間為原始值

        Returns:
            原始重生時間，或 None（找不到怪物或已是原始值）
        """
        monster = self._index.get(monster_id)
        if not monster:
            return None
        original = self.get_original_respawn_time(monster_id)
        if not original or monster.get("respawn_time") == original:
            return None
        monster["respawn_time"] = original
        return original

    # --------------------------------------------------
    # 快捷鍵管理 (Task 1.12)
    # --------------------------------------------------

    def set_hotkey(self, monster_id: str, key_str: str) -> str | None:
        """設定怪物快捷鍵（含衝突偵測）

        Returns:
            被替換的 monster_id，或 None 無衝突
        """
        displaced = None
        if key_str:
            existing = self.get_by_hotkey(key_str)
            if existing and existing["id"] != monster_id:
                displaced = existing["id"]
                existing["hotkey"] = ""

        monster = self._index.get(monster_id)
        if monster:
            monster["hotkey"] = key_str
        return displaced

    def clear_hotkey(self, monster_id: str) -> None:
        """清除怪物快捷鍵"""
        monster = self._index.get(monster_id)
        if monster:
            monster["hotkey"] = ""

    # --------------------------------------------------
    # 狀態管理 (Task 1.13)
    # --------------------------------------------------

    def set_loop(self, monster_id: str, value: bool) -> None:
        """設定怪物循環狀態"""
        monster = self._index.get(monster_id)
        if monster:
            monster["loop"] = value

    def set_permanent(self, monster_id: str, value: bool) -> None:
        """設定怪物常駐狀態"""
        monster = self._index.get(monster_id)
        if monster:
            monster["permanent"] = value

    def set_alert_before(self, monster_id: str, seconds: int) -> None:
        """設定怪物提前提示秒數"""
        monster = self._index.get(monster_id)
        if monster:
            monster["alert_before"] = seconds

    def set_sound(self, monster_id: str, filename: str) -> None:
        """設定怪物結束提示音"""
        monster = self._index.get(monster_id)
        if monster:
            monster["sound"] = filename

    def set_alert_sound(self, monster_id: str, filename: str) -> None:
        """設定怪物提前提示音"""
        monster = self._index.get(monster_id)
        if monster:
            monster["alert_sound"] = filename

    # --------------------------------------------------
    # 持久化 (Task 1.14)
    # --------------------------------------------------

    def save(self) -> bool:
        """持久化怪物資料到 config.json"""
        return self._cm.save()
