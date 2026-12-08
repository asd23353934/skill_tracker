"""
SkillPageV2 / SkillCardV2 單元驗證腳本

執行：`python verify/verify_skill_page_v2.py` —— 全部通過時 exit code = 0

涵蓋（代表性，非窮舉 94 卡）：
- 三欄分類正確（player / boss / item）
- SkillCardV2 顯示 cooldown / hotkey / checkbox / alert_seconds 初始值符合 fixture
- 點擊 cooldown chip / reset 觸發對應 App 方法
- card.refresh() 同步顯示且不再觸發 stateChanged
- SkillPageV2 rebuild 後 app.cooldown_buttons[id] 指向新卡片
- 頁首三顆 chip 確認後觸發 app.toggle_all(key)；取消不觸發
- 使用說明對話框（內容完整、建立時不誤開頂層視窗）
- 分組折疊 / 全部展開收合 / 搜尋 / 只看已設定 / 按鍵橫軸跳轉 / 點圖示試倒數 / checkbox tooltip
"""

from __future__ import annotations

# 腳本位於 verify/，專案根目錄要自己補進 sys.path 才 import 得到 src/
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))

import sys
from unittest.mock import MagicMock, patch

from PySide6.QtWidgets import QApplication, QMessageBox

from src.ui_v2.pages.skill_page_v2 import SkillPageV2
from src.ui_v2.pages.skill_card_v2 import SkillCardV2


_failures: list[str] = []


def check(label: str, got, expected):
    if got == expected:
        print(f"  OK   {label}")
    else:
        print(f"  FAIL {label}: got {got!r}, expected {expected!r}")
        _failures.append(label)


# ════════════════════════════════════════════════════════════
# Fixtures
# ════════════════════════════════════════════════════════════

_FIXTURE_SKILLS = {
    # id: (name, cooldown, category, subcategory, hotkey)
    "bishop_heal":  ("治癒",      2,    "player", "主教",     ""),
    "bishop_bless": ("祝福",      120,  "player", "主教",     "F1"),
    "archer_shot":  ("箭雨",      30,   "player", "弓箭手",   ""),
    "zakum_arm":    ("扎昆手臂",  45,   "boss",   "扎昆",     ""),
    "horntail_atk": ("龍王攻擊",  60,   "boss",   "龍王",     ""),
    "elixir":       ("萬靈藥",    600,  "item",   "回復",     ""),
}


def _build_fixture_app():
    """建立最小化 fake app，覆蓋 SkillPageV2 / SkillCardV2 依賴介面"""
    sm = MagicMock()
    # 元資料複本（被 mutation 時不要污染 fixture）
    skills_dict = {
        sid: {"id": sid, "name": name, "cooldown": cd,
              "category": cat, "subcategory": sub, "hotkey": hk,
              "icon": f"{sid}.png"}
        for sid, (name, cd, cat, sub, hk) in _FIXTURE_SKILLS.items()
    }
    sm.qpixmaps_card = {}
    sm.get_skill.side_effect = lambda sid: skills_dict.get(sid)
    sm.get_all_skills.return_value = skills_dict

    # 按 category → subcategory → [sid] 分組（保留 fixture 插入順序）
    def _get_categories(category_type):
        result: dict[str, list[str]] = {}
        for sid, meta in skills_dict.items():
            if meta["category"] != category_type:
                continue
            result.setdefault(meta["subcategory"], []).append(sid)
        return result
    sm.get_categories.side_effect = _get_categories

    app = MagicMock()
    app.skill_manager = sm
    # 分組 / 卡片順序（AppCore.get_skill_sections 的無拖曳排序版本）
    from src.domain.job_groups import sort_sections
    app.get_skill_sections.side_effect = lambda cat: sort_sections(
        cat, list(_get_categories(cat).items()))
    # ProfileSelector 需要 config_manager 提供 list_profiles + get_current_profile
    app.config_manager.list_profiles.return_value = ["預設配置"]
    app.config_manager.get_current_profile.return_value = "預設配置"

    app.skill_hotkeys = {sid: meta["hotkey"]
                        for sid, meta in skills_dict.items()}
    app.skill_permanent = {}
    app.skill_loop = {}
    app.skill_alert_enabled = {}
    app.skill_cooldown_overrides = {}
    app.skill_alert_seconds_overrides = {}
    app.skill_sound_overrides = {}
    app.skill_alert_sound_overrides = {}

    app.alert_before_seconds = 3

    # V1 widget 登錄 dict
    app.cooldown_buttons = {}
    app.hotkey_buttons = {}
    app.alert_seconds_buttons = {}
    app.permanent_vars = {}
    app.loop_vars = {}
    app.alert_enabled_vars = {}
    app.skill_card_widgets = {}

    # App API（MagicMock 默認會記錄 call；side_effect 給合理回傳值）
    app.get_original_cooldown.side_effect = lambda sid: (
        skills_dict[sid]["cooldown"] if sid in skills_dict else None
    )

    return app, skills_dict


# ════════════════════════════════════════════════════════════
# Tests
# ════════════════════════════════════════════════════════════

def test_three_columns_split():
    print("[test_three_columns_split]")
    app, _ = _build_fixture_app()
    page = SkillPageV2(parent=None, app=app)
    page.rebuild()

    check("columns count == 3", len(page._columns), 3)
    player_cards = page._columns[0].cards
    boss_cards   = page._columns[1].cards
    item_cards   = page._columns[2].cards
    check("player column has 3 skills", len(player_cards), 3)
    check("boss column has 2 skills",   len(boss_cards),   2)
    check("item column has 1 skill",    len(item_cards),   1)

    # 子分類順序來自 config.json 插入順序（player 先「主教」後「弓箭手」）
    player_col = page._columns[0]
    check("player first subcategory has bishop_heal",
          "bishop_heal" in player_col.cards, True)
    check("player subcategory archer has archer_shot",
          "archer_shot" in player_col.cards, True)

    page.deleteLater()


def test_card_initial_values():
    print("[test_card_initial_values]")
    app, skills = _build_fixture_app()

    # bishop_bless：120s + hotkey F1 + 無 override
    card = SkillCardV2(None, app, "bishop_bless",
                       skills["bishop_bless"], "#6CC7FF")
    check("cooldown chip shows '120秒'",
          card._cd_chip.value_btn.text(), "120秒")
    check("hotkey chip shows 'F1'",
          card._hk_chip.value_btn.text(), "F1")
    check("permanent cb unchecked", card._cb_perm.isChecked(), False)
    check("loop cb unchecked",      card._cb_loop.isChecked(), False)
    check("alert cb unchecked",     card._cb_alert.isChecked(), False)
    check("alert pill default seconds",
          card._alert_pill.text(), "3s")

    # bishop_heal：無 hotkey → 「未設」
    card2 = SkillCardV2(None, app, "bishop_heal",
                        skills["bishop_heal"], "#6CC7FF")
    check("missing hotkey shows '未設'",
          card2._hk_chip.value_btn.text(), "未設")

    card.deleteLater()
    card2.deleteLater()


def test_card_override_initial_state():
    """冷卻 override / alert 秒數 override 以修改態色呈現"""
    print("[test_card_override_initial_state]")
    app, skills = _build_fixture_app()
    # 模擬 SkillService 套過 profile — skill dict 已被 mutation 成 override 後的值
    app.skill_manager.get_skill.side_effect = lambda sid: (
        {**skills[sid], "cooldown": 90} if sid == "bishop_bless" else skills.get(sid)
    )
    # 提前秒數 override
    app.skill_alert_seconds_overrides["bishop_bless"] = 10

    card = SkillCardV2(None, app, "bishop_bless",
                       skills["bishop_bless"], "#6CC7FF")
    check("cooldown chip shows override '90秒'",
          card._cd_chip.value_btn.text(), "90秒")
    check("cooldown chip has modified accent",
          card._cd_chip.value_btn._accent is not None, True)
    check("alert pill shows override '10s'",
          card._alert_pill.text(), "10s")
    check("alert pill has override accent",
          card._alert_pill._accent is not None, True)

    card.deleteLater()


def test_card_click_triggers_app_methods():
    print("[test_card_click_triggers_app_methods]")
    app, skills = _build_fixture_app()
    card = SkillCardV2(None, app, "bishop_bless",
                       skills["bishop_bless"], "#6CC7FF")

    card._cd_chip.value_btn.click()
    check("edit_cooldown called once",
          app.edit_cooldown.call_count, 1)
    check("edit_cooldown called with skill_id",
          app.edit_cooldown.call_args.args, ("bishop_bless",))

    card._cd_chip.reset_btn.click()
    check("reset_cooldown called once",
          app.reset_cooldown.call_count, 1)

    card._hk_chip.reset_btn.click()
    check("reset_hotkey called once",
          app.reset_hotkey.call_count, 1)

    card._hk_chip.value_btn.click()
    check("begin_capture called once",
          app.hotkey_manager.begin_capture.call_count, 1)

    card._alert_pill.click()
    check("edit_alert_seconds called once",
          app.edit_alert_seconds.call_count, 1)

    # checkbox 綁 update_skill_setting_exclusive / update_alert_setting
    card._cb_perm.setChecked(True)
    check("update_skill_setting_exclusive called for permanent",
          app.update_skill_setting_exclusive.call_count, 1)

    card._cb_alert.setChecked(True)
    check("update_alert_setting called",
          app.update_alert_setting.call_count, 1)

    card.deleteLater()


def test_card_refresh_silences_state_changed():
    print("[test_card_refresh_silences_state_changed]")
    app, skills = _build_fixture_app()
    card = SkillCardV2(None, app, "bishop_bless",
                       skills["bishop_bless"], "#6CC7FF")

    baseline = app.update_skill_setting_exclusive.call_count
    baseline_alert = app.update_alert_setting.call_count

    # 讓 refresh 看到新狀態
    app.skill_permanent["bishop_bless"] = True
    app.skill_alert_enabled["bishop_bless"] = True
    card.refresh()

    check("permanent cb reflects new state",
          card._cb_perm.isChecked(), True)
    check("alert cb reflects new state",
          card._cb_alert.isChecked(), True)
    check("refresh did not trigger update_skill_setting_exclusive",
          app.update_skill_setting_exclusive.call_count, baseline)
    check("refresh did not trigger update_alert_setting",
          app.update_alert_setting.call_count, baseline_alert)

    card.deleteLater()


def test_rebuild_reregisters_widgets():
    print("[test_rebuild_reregisters_widgets]")
    app, _ = _build_fixture_app()
    page = SkillPageV2(parent=None, app=app)
    page.rebuild()

    first = app.cooldown_buttons.get("bishop_bless")
    check("bishop_bless cooldown button registered",
          first is not None, True)
    check("bishop_bless card widget registered",
          app.skill_card_widgets.get("bishop_bless") is not None, True)

    page.rebuild()
    second = app.cooldown_buttons.get("bishop_bless")
    check("cooldown button reference refreshed",
          second is not first, True)
    check("no leftover stale id in registered set",
          "zzz_not_exist" not in page._registered_ids, True)

    page.deleteLater()


def test_header_chips_call_toggle_all():
    print("[test_header_chips_call_toggle_all]")
    app, _ = _build_fixture_app()
    page = SkillPageV2(parent=None, app=app)

    # 取消 → 不呼叫
    with patch.object(QMessageBox, "question",
                      return_value=QMessageBox.StandardButton.No) as q:
        page._on_toggle_all("permanent")
    check("cancel: toggle_all NOT called", app.toggle_all.call_count, 0)
    msg = q.call_args.args[2]
    check("confirm text mentions skill count", "6 個技能" in msg, True)
    check("confirm text warns windows for 常駐", "倒數小窗" in msg, True)

    # 三顆 chip 確認後分別對應 permanent / loop / alert
    with patch.object(QMessageBox, "question",
                      return_value=QMessageBox.StandardButton.Yes):
        page._on_toggle_all("permanent")
        page._on_toggle_all("loop")
        page._on_toggle_all("alert")

    check("toggle_all called 3 times",
          app.toggle_all.call_count, 3)
    args = [c.args for c in app.toggle_all.call_args_list]
    check("toggle_all keys order",
          args, [("permanent",), ("loop",), ("alert",)])

    page.deleteLater()


def test_group_collapse():
    print("[test_group_collapse]")
    app, _ = _build_fixture_app()
    # 主教折疊、其餘展開
    app.is_group_collapsed.side_effect = lambda cat, sub: (cat, sub) == ("player", "主教")
    page = SkillPageV2(parent=None, app=app)
    page.rebuild()
    col = page._columns[0]
    card = col.cards["bishop_heal"]

    check("collapse: column knows category", col.category, "player")
    check("collapse: 主教 initially collapsed", col.is_collapsed("主教"), True)
    check("collapse: 弓箭手 initially expanded", col.is_collapsed("弓箭手"), False)
    check("collapse: collapsed card hidden", card.isHidden(), True)
    check("collapse: archer card not hidden", col.cards["archer_shot"].isHidden(), False)
    check("collapse: collapsed card still registered",
          app.skill_card_widgets.get("bishop_heal") is card, True)

    group = next(g for g in col._groups if g.name == "主教")
    group.header.toggled.emit()          # 等同點擊標題
    check("collapse: toggle expands", col.is_collapsed("主教"), False)
    check("collapse: card shown after expand", card.isHidden(), False)
    check("collapse: set_group_collapsed(player, 主教, False)",
          app.set_group_collapsed.call_args_list[-1].args, ("player", "主教", False))
    group.header.toggled.emit()
    check("collapse: toggle collapses again", card.isHidden(), True)
    check("collapse: set_group_collapsed called twice",
          app.set_group_collapsed.call_count, 2)

    page.deleteLater()


def test_bulk_collapse_buttons():
    print("[test_bulk_collapse_buttons]")
    app, _ = _build_fixture_app()
    app.is_group_collapsed.side_effect = lambda cat, sub: (cat, sub) == ("player", "主教")
    page = SkillPageV2(parent=None, app=app)
    page.rebuild()
    player, boss, item = page._columns

    check("bulk: player has 2 buttons", len(player._bulk_buttons), 2)
    check("bulk: boss has 2 buttons", len(boss._bulk_buttons), 2)
    check("bulk: item (1 group) has none", len(item._bulk_buttons), 0)
    expand_btn, collapse_btn = player._bulk_buttons
    check("bulk: tooltips", (expand_btn.toolTip(), collapse_btn.toolTip()),
          ("全部展開", "全部收合"))

    # 全部收合：只有狀態變動的弓箭手寫回
    collapse_btn.click()
    check("bulk collapse: all player cards hidden", _visible_ids(player), [])
    check("bulk collapse: only changed group persisted",
          [c.args for c in app.set_group_collapsed.call_args_list],
          [("player", "弓箭手", True)])

    app.set_group_collapsed.reset_mock()
    expand_btn.click()
    check("bulk expand: all player cards shown", _visible_ids(player),
          ["archer_shot", "bishop_bless", "bishop_heal"])
    check("bulk expand: both groups persisted",
          sorted(c.args for c in app.set_group_collapsed.call_args_list),
          [("player", "主教", False), ("player", "弓箭手", False)])
    grp = {g.name: g for g in player._groups}
    check("bulk expand: chevron state in sync", grp["主教"].shown_collapsed, False)

    # 篩選中停用，清除後恢復
    app.set_group_collapsed.reset_mock()
    page._search.setText("祝")
    check("bulk: disabled while filtering", expand_btn.isEnabled(), False)
    player.set_all_collapsed(True)            # 直接呼叫也不動作
    check("bulk: no-op while filtering", app.set_group_collapsed.call_count, 0)
    page._search.setText("")
    check("bulk: re-enabled after clear", collapse_btn.isEnabled(), True)
    page.deleteLater()


def _visible_ids(col):
    return sorted(sid for sid, c in col.cards.items() if not c.isHidden())


def test_search_and_only_configured():
    print("[test_search_and_only_configured]")
    app, _ = _build_fixture_app()
    app.is_group_collapsed.side_effect = lambda cat, sub: cat == "player"   # 玩家全折疊
    page = SkillPageV2(parent=None, app=app)
    page.rebuild()
    player, boss = page._columns[0], page._columns[1]
    check("search: initially player cards hidden", _visible_ids(player), [])

    page._search.setText("祝")
    check("search: only 祝福 visible", _visible_ids(player), ["bishop_bless"])
    check("search: boss column all hidden", _visible_ids(boss), [])
    check("search: boss empty hint shown", boss._empty_hint.isHidden(), False)
    check("search: player empty hint hidden", player._empty_hint.isHidden(), True)
    grp = {g.name: g for g in player._groups}
    check("search: 弓箭手 header hidden", grp["弓箭手"].header.isHidden(), True)
    check("search: 主教 header shown", grp["主教"].header.isHidden(), False)
    check("search: persisted collapse untouched", grp["主教"].collapsed, True)
    check("search: set_group_collapsed not called", app.set_group_collapsed.call_count, 0)

    page._search.setText("")
    check("search cleared: back to collapsed", _visible_ids(player), [])
    check("search cleared: boss visible again", _visible_ids(boss), ["horntail_atk", "zakum_arm"])

    # 只看已設定：bishop_bless 有 F1；elixir 設常駐
    app.skill_permanent["elixir"] = True
    page._only_configured.setChecked(True)
    visible = _visible_ids(player) + _visible_ids(boss) + _visible_ids(page._columns[2])
    check("only configured: bless + elixir", sorted(visible), ["bishop_bless", "elixir"])
    # 與搜尋 AND
    page._search.setText("萬靈")
    visible = _visible_ids(player) + _visible_ids(page._columns[2])
    check("only configured AND search", visible, ["elixir"])
    page.deleteLater()


def test_hotkey_bar_jump():
    print("[test_hotkey_bar_jump]")
    app, _ = _build_fixture_app()
    app.is_group_collapsed.side_effect = lambda cat, sub: cat == "player"
    page = SkillPageV2(parent=None, app=app)
    page.rebuild()
    player = page._columns[0]
    # 搜尋擋住目標 → 跳轉時清掉篩選並 toast
    page._search.setText("箭雨")
    page.jump_to_skill("bishop_bless")
    check("jump: search cleared", page._search.text(), "")
    check("jump: toast shown", app.toast.show.call_count, 1)
    check("jump: target visible", player.cards["bishop_bless"].isHidden(), False)
    check("jump: persisted state unchanged", player.is_collapsed("主教"), True)
    check("jump: set_group_collapsed not called", app.set_group_collapsed.call_count, 0)

    # 橫軸 chip 點擊走 jump_to_skill
    from src.ui_v2.pages.skill_page_v2 import _HotkeyChip
    chips = page.findChildren(_HotkeyChip)
    check("hotkey bar has 1 chip (F1)", len(chips), 1)
    page.deleteLater()


def test_icon_click_and_tooltips():
    print("[test_icon_click_and_tooltips]")
    app, skills = _build_fixture_app()
    card = SkillCardV2(None, app, "bishop_bless", skills["bishop_bless"], "#6CC7FF")
    from src.ui_v2.pages.skill_card_v2 import SkillIconBadge
    badge = card.findChildren(SkillIconBadge)[0]
    check("icon has pointing cursor",
          badge.cursor().shape(), __import__("PySide6.QtCore", fromlist=["Qt"]).Qt.CursorShape.PointingHandCursor)
    badge._on_click()
    check("icon click -> trigger_skill", app.window_manager.trigger_skill.call_args.args, ("bishop_bless",))
    check("常 tooltip explains", "按快捷鍵重新計時" in card._cb_perm.toolTip(), True)
    check("循 tooltip explains", "自動重新" in card._cb_loop.toolTip(), True)
    card.deleteLater()


def test_help_dialog():
    print("[test_help_dialog]")
    from PySide6.QtCore import QEvent, QObject
    from PySide6.QtWidgets import QWidget
    from src.ui_v2.dialogs.skill_help_dialog_v2 import (
        HELP_SECTIONS, STEPS, SkillHelpDialogV2, _HelpRow, _StepCard,
    )

    class _Spy(QObject):
        """建立期間被 show 出來的頂層視窗（無 parent 子元件誤開會被抓到）"""
        def __init__(self):
            super().__init__()
            self.shown = []

        def eventFilter(self, obj, event):  # noqa: N802
            if (event.type() == QEvent.Type.Show and isinstance(obj, QWidget)
                    and obj.isWindow()):
                self.shown.append(type(obj).__name__)
            return False

    app, _ = _build_fixture_app()
    page = SkillPageV2(parent=None, app=app)
    spy = _Spy()
    QApplication.instance().installEventFilter(spy)
    dlg = page._show_help()
    QApplication.instance().removeEventFilter(spy)
    check("help: opens SkillHelpDialogV2", isinstance(dlg, SkillHelpDialogV2), True)
    check("help: only the dialog itself shown", spy.shown, ["SkillHelpDialogV2"])
    check("help: step cards", len(dlg.findChildren(_StepCard)), len(STEPS))
    check("help: rows = all items",
          len(dlg.findChildren(_HelpRow)), sum(len(items) for _, items in HELP_SECTIONS))
    check("help: non-modal", dlg.isModal(), False)
    dlg.close()
    page.deleteLater()


def test_unregister_cleans_dicts():
    print("[test_unregister_cleans_dicts]")
    app, skills = _build_fixture_app()
    card = SkillCardV2(None, app, "bishop_bless",
                       skills["bishop_bless"], "#6CC7FF")
    check("before unregister: cooldown_buttons has entry",
          "bishop_bless" in app.cooldown_buttons, True)

    SkillCardV2.unregister_from_app(app, "bishop_bless")
    for key in ("cooldown_buttons", "hotkey_buttons", "alert_seconds_buttons",
                "permanent_vars", "loop_vars", "alert_enabled_vars",
                "skill_card_widgets"):
        check(f"after unregister: {key} cleaned",
              "bishop_bless" in getattr(app, key), False)

    card.deleteLater()


def test_skill_page_self_registers():
    print("[test_skill_page_self_registers]")
    app_ctx, _ = _build_fixture_app()
    page = SkillPageV2(None, app_ctx)
    check("app.skill_page_v2 is page", app_ctx.skill_page_v2 is page, True)


def test_profile_selector():
    print("[test_profile_selector]")
    app_ctx, _ = _build_fixture_app()
    app_ctx.config_manager.list_profiles.return_value = ["A", "B"]
    app_ctx.config_manager.get_current_profile.return_value = "B"
    app_ctx.switch_profile = MagicMock()

    page = SkillPageV2(None, app_ctx)

    from src.ui_v2.components import ArrowComboBox
    combos = page.findChildren(ArrowComboBox)
    check("at least one ArrowComboBox", len(combos) >= 1, True)
    profile_combo = combos[0]
    check("populated A", profile_combo.itemText(0), "A")
    check("populated B", profile_combo.itemText(1), "B")
    check("current is B", profile_combo.currentText(), "B")
    check("init does not call switch_profile", app_ctx.switch_profile.call_count, 0)

    profile_combo.setCurrentText("A")
    check("user pick fires switch", app_ctx.switch_profile.call_count, 1)
    check("called with A", app_ctx.switch_profile.call_args[0][0], "A")


def test_drag_reorder():
    """拖曳排序：插入點計算 + 存回 app + 欄位就地重排（不重建卡片）"""
    print("[test_drag_reorder]")
    from src.domain.job_groups import apply_custom_order, collapse_key, move_before
    from src.ui_v2.pages.skill_column_v2 import MIME_CARD, MIME_GROUP
    from PySide6.QtCore import QMimeData

    app, _ = _build_fixture_app()
    app.is_group_collapsed.side_effect = lambda cat, sub: False
    group_order: dict = {}
    skill_order: dict = {}
    default_sections = app.get_skill_sections.side_effect
    app.get_skill_sections.side_effect = lambda cat: apply_custom_order(
        cat, default_sections(cat), group_order, skill_order)

    def _move_card(cat, sub, sid, before):
        ids = dict(app.get_skill_sections(cat))[sub]
        skill_order[collapse_key(cat, sub)] = move_before(ids, sid, before)

    def _move_group(cat, sub, before):
        names = [s for s, _ in app.get_skill_sections(cat)]
        group_order[cat] = move_before(names, sub, before)

    app.move_skill_card.side_effect = _move_card
    app.move_skill_group.side_effect = _move_group

    page = SkillPageV2(parent=None, app=app)
    page.rebuild()
    page.resize(1200, 900)
    page.show()
    QApplication.processEvents()
    col = page._columns[0]
    heal, bless = col.cards["bishop_heal"], col.cards["bishop_bless"]
    v = col._inner_layout

    check("drag: 預設順序 治癒 → 祝福",
          [c.skill_id for c in col._groups[0].cards], ["bishop_heal", "bishop_bless"])
    target = col._drop_target(MIME_CARD, ["player", "主教", "bishop_bless"],
                              heal.geometry().top() + 2)
    check("drag: 游標在治癒上半 → 插到治癒前", target[0], "bishop_heal")
    target = col._drop_target(MIME_CARD, ["player", "主教", "bishop_heal"],
                              bless.geometry().bottom() + 3)
    check("drag: 游標在最後一張下方 → 插到最後", target[0], None)

    app.move_skill_card("player", "主教", "bishop_bless", "bishop_heal")
    col.relayout_from_app()
    check("drag: 重排後分組內順序", [c.skill_id for c in col._groups[0].cards],
          ["bishop_bless", "bishop_heal"])
    check("drag: layout 也跟著換位", v.indexOf(bless) < v.indexOf(heal), True)
    check("drag: 卡片沒有被重建", col.cards["bishop_bless"] is bless, True)

    archer_hdr = col._groups[1].header
    target = col._drop_target(MIME_GROUP, ["player", "弓箭手"],
                              col._groups[0].header.geometry().top() + 1)
    check("drag: 分組拖到主教標題上 → 插到主教前", target[0], "主教")
    app.move_skill_group("player", "弓箭手", "主教")
    col.relayout_from_app()
    check("drag: 分組重排", [g.name for g in col._groups], ["弓箭手", "主教"])
    check("drag: 分組標題 layout 換位",
          v.indexOf(archer_hdr) < v.indexOf(col._groups[1].header), True)
    check("drag: 分組卡片跟著分組走",
          v.indexOf(col.cards["archer_shot"]) < v.indexOf(bless), True)

    other = QMimeData()
    other.setData(MIME_CARD, "boss\n扎昆\nzakum_arm".encode("utf-8"))
    check("drag: 別欄的拖曳不接受", col._parse_drag(other), None)
    mine = QMimeData()
    mine.setData(MIME_CARD, "player\n主教\nbishop_heal".encode("utf-8"))
    check("drag: 本欄的拖曳可解析", col._parse_drag(mine),
          (MIME_CARD, ["player", "主教", "bishop_heal"]))

    page.close()
    page.deleteLater()


def test_group_header_click_vs_drag():
    """分組標題：放開時沒移動＝展開/收合；移動超過拖曳距離＝拖曳（不觸發收合）"""
    print("[test_group_header_click_vs_drag]")
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from src.ui_v2.pages.skill_column_v2 import _GroupHeader

    hdr = _GroupHeader("主教", 2, False)
    hdr.resize(300, 28)
    toggles, drags = [], []
    hdr.toggled.connect(lambda: toggles.append(1))
    hdr.drag_requested.connect(lambda: drags.append(1))
    left = Qt.MouseButton.LeftButton

    def send(kind, x, buttons):
        ev = QMouseEvent(kind, QPointF(x, 10), QPointF(x, 10), left, buttons,
                         Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(hdr, ev)

    send(QEvent.Type.MouseButtonPress, 20, left)
    send(QEvent.Type.MouseButtonRelease, 20, Qt.MouseButton.NoButton)
    check("header: 點一下 → 收合切換", (len(toggles), len(drags)), (1, 0))

    far = 20 + QApplication.startDragDistance() + 5
    send(QEvent.Type.MouseButtonPress, 20, left)
    send(QEvent.Type.MouseMove, far, left)
    send(QEvent.Type.MouseButtonRelease, far, Qt.MouseButton.NoButton)
    check("header: 按住移動 → 拖曳、不切換收合", (len(toggles), len(drags)), (1, 1))
    hdr.deleteLater()


def main():
    app = QApplication.instance() or QApplication(sys.argv)

    test_three_columns_split()
    test_card_initial_values()
    test_card_override_initial_state()
    test_card_click_triggers_app_methods()
    test_card_refresh_silences_state_changed()
    test_rebuild_reregisters_widgets()
    test_header_chips_call_toggle_all()
    test_group_collapse()
    test_bulk_collapse_buttons()
    test_search_and_only_configured()
    test_hotkey_bar_jump()
    test_icon_click_and_tooltips()
    test_help_dialog()
    test_unregister_cleans_dicts()
    test_drag_reorder()
    test_group_header_click_vs_drag()
    test_skill_page_self_registers()
    test_profile_selector()

    print()
    if _failures:
        print(f"FAILURES: {len(_failures)}")
        for f in _failures:
            print(f"  - {f}")
        sys.exit(1)
    print("All checks passed.")
    sys.exit(0)


if __name__ == "__main__":
    main()
