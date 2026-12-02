"""倒數小窗體驗改善 — 最後階段文字警示色 / hover 資訊 / 多排行距 / 滑鼠穿透

數值對照 openspec change countdown-window-ux 的 spec 範例表。
"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from src.ui import window_manager as wm_mod  # noqa: E402
from src.ui.skill_window import SkillWindow  # noqa: E402
from src.ui.window_manager import WindowManager  # noqa: E402
from src.ui_v2.theme_v2 import V2Theme  # noqa: E402

TEXT = V2Theme.TEXT_HI
YELLOW = V2Theme.YELLOW
RED = V2Theme.RED


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _make(qapp, **kwargs) -> SkillWindow:
    """建立待機中的小窗（start_at_zero → 不自動開始計時，測試自行驅動）"""
    params = dict(
        skill={"name": "測試技能", "cooldown": 60},
        player="",
        position=(100, 100),
        skill_image=None,
        on_close=lambda _w: None,
        enable_sound=False,
        skill_id="ux_test",
        window_size=64,
        start_at_zero=True,
        alert_before_seconds=10,
    )
    params.update(kwargs)
    return SkillWindow(**params)


@pytest.fixture
def win(qapp):
    w = _make(qapp)
    yield w
    w.close()


# ── 最後階段文字警示色 ─────────────────────────────────────

@pytest.mark.parametrize("time_left, expected", [
    (15.0, TEXT),     # 高於門檻
    (10.0, YELLOW),   # 等於門檻
    (4.2, YELLOW),    # 高於最後秒數
    (3.0, RED),       # 最後秒數
    (0.4, RED),       # 快秒顯示
])
def test_urgent_color_threshold_10(win, time_left, expected):
    win.running = True
    assert win._text_color_for(time_left) == expected


@pytest.mark.parametrize("threshold, time_left, expected", [
    (2, 2.5, TEXT),
    (2, 1.8, RED),
    (0, 1.0, TEXT),
])
def test_urgent_color_threshold_below_final_seconds(win, threshold, time_left, expected):
    win.running = True
    win.alert_before_seconds = threshold
    assert win._text_color_for(time_left) == expected


def test_urgent_color_requires_running(win):
    """待機 / 已停止的小窗不變色"""
    win.running = False
    assert win._text_color_for(2.0) == TEXT


def test_urgent_color_global_switch_off(win):
    win.running = True
    win.urgent_color_enabled = False
    assert win._text_color_for(2.0) == TEXT


def test_urgent_color_ignores_alert_enabled(win):
    """變色只看門檻秒數，不看提前提示開關"""
    win.running = True
    win.alert_enabled = False
    assert win._text_color_for(5.0) == YELLOW


def test_count_up_monster_uses_time_to_target(qapp):
    """怪物正數 total=60、門檻 10、已過 52 秒 → 距離目標 8 秒 → 黃"""
    w = _make(qapp, skill={"name": "怪", "respawn_time": 60}, count_up=True,
              idle_start=True, start_at_zero=False)
    try:
        w.running = True
        w._tick_count_up(52.0)
        assert w._timer_text_color == YELLOW
    finally:
        w.close()


def test_count_down_tick_updates_color(win):
    win.start_countdown()
    win._tick_count_down(55.5)       # 剩 4.5 秒
    assert win._timer_text_color == YELLOW
    win._tick_count_down(58.0)       # 剩 2 秒
    assert win._timer_text_color == RED


def test_color_resets_on_reset_to_zero(win):
    win.start_countdown()
    win._tick_count_down(58.0)
    assert win._timer_text_color == RED
    win.reset_to_zero()
    assert win._timer_text_color == TEXT


def test_color_resets_on_finish(qapp):
    w = _make(qapp, is_permanent=True)
    try:
        w.start_countdown()
        w._tick_count_down(58.0)
        assert w._timer_text_color == RED
        w._tick_count_down(61.0)     # 結束 → 常駐回待機
        assert w._timer_text_color == TEXT
    finally:
        w.close()


def test_loop_next_cycle_starts_normal_color(qapp):
    w = _make(qapp, is_loop=True)
    try:
        w.start_countdown()
        w._tick_count_down(58.0)
        assert w._timer_text_color == RED
        w._on_finish()               # 循環：直接跑下一輪
        assert w.running
        assert w._timer_text_color == TEXT
    finally:
        w.close()


# ── Hover 資訊 tooltip ─────────────────────────────────────

@pytest.mark.parametrize("seconds, text", [
    (45, "45秒"),
    (60, "1:00"),
    (125, "2:05"),
    (0, "0秒"),
])
def test_fmt_duration(seconds, text):
    assert SkillWindow._fmt_duration(seconds) == text


def test_info_tooltip_loop_skill(qapp):
    w = _make(qapp, skill={"name": "楓葉祝福", "cooldown": 270, "hotkey": "F1"},
              is_loop=True)
    try:
        w.remaining = 125
        assert w._info_tooltip_text().split("<br>") == [
            "楓葉祝福", "剩餘 2:05 / 共 4:30", "循環", "快捷鍵 F1",
        ]
    finally:
        w.close()


@pytest.mark.parametrize("kwargs, label", [
    ({}, "一般"),
    ({"is_permanent": True}, "常駐"),
    ({"is_loop": True}, "循環"),
    ({"count_up": True, "idle_start": True}, "怪物"),
    ({"count_up": True, "idle_start": True, "is_loop": True}, "怪物・循環"),
])
def test_mode_label(qapp, kwargs, label):
    w = _make(qapp, **kwargs)
    try:
        assert w._mode_label() == label
    finally:
        w.close()


def test_info_tooltip_escapes_name(qapp):
    w = _make(qapp, skill={"name": "<b>王</b>", "respawn_time": 60},
              count_up=True, idle_start=True)
    try:
        first = w._info_tooltip_text().split("<br>")[0]
        assert first == "&lt;b&gt;王&lt;/b&gt;"
    finally:
        w.close()


def test_tooltip_switches_between_body_and_button(win):
    """本體 → 資訊；移到關閉鈕 → 「關閉」"""
    assert win._desired_tooltip() == win._info_tooltip_text()
    win._close_hovered = True
    assert win._desired_tooltip() == SkillWindow.CLOSE_TOOLTIP


def test_no_info_tooltip_while_dragging(win):
    win._self_dragging = True
    assert win._desired_tooltip() is None


# ── 多排行距 ──────────────────────────────────────────────

@pytest.mark.parametrize("ws, height", [(48, 91), (96, 174)])
def test_layout_height(ws, height):
    assert SkillWindow.layout_height(ws) == height


def test_layout_height_matches_real_window(qapp):
    """layout_height 與有按鍵字幕的實際小窗高度一致（公式不漂移）"""
    w = _make(qapp, skill={"name": "x", "cooldown": 60, "hotkey": "F1"}, window_size=96)
    try:
        assert w._total_height == SkillWindow.layout_height(96)
    finally:
        w.close()


class _LayoutApp:
    skill_start_x = 2000
    skill_start_y = 1000
    window_size = 96


def test_eleventh_window_does_not_overlap_first_row():
    wm = WindowManager(app=_LayoutApp())
    wm.window_order = [f"s{i}" for i in range(11)]
    # 只有顯示中的小窗會佔位置 → 以假物件登記
    wm.active_windows = {wid: object() for wid in wm.window_order}
    _, y_first = wm._calculate_position("s0")
    _, y_11th = wm._calculate_position("s10")
    bottom_11th = y_11th + SkillWindow.layout_height(96)
    assert y_first - bottom_11th >= wm.V_GAP


# ── 滑鼠穿透 ──────────────────────────────────────────────

def test_set_click_through_toggles_flag(win):
    win.set_click_through(True)
    assert win.is_click_through()
    assert bool(win.windowHandle().flags() & Qt.WindowType.WindowTransparentForInput)
    assert win.isVisible()
    win.set_click_through(False)
    assert not win.is_click_through()


def test_click_through_clears_hover(win):
    win._close_hovered = True
    win._tooltip_text = "關閉"
    win.set_click_through(True)
    assert not win._close_hovered
    assert win._tooltip_text is None


class _FakeWindow:
    """記錄 set_click_through 呼叫的小窗替身"""

    def __init__(self):
        self.state: bool | None = None

    def set_click_through(self, enabled: bool):
        self.state = enabled


@pytest.fixture
def manager(qapp):
    m = WindowManager(app=object())
    yield m
    m.set_click_through_enabled(False)


def _hold(monkeypatch, held: bool):
    monkeypatch.setattr(wm_mod, "is_ctrl_shift_held", lambda: held)


def test_enable_applies_to_all_windows(manager):
    wins = [_FakeWindow() for _ in range(3)]
    for i, w in enumerate(wins):
        manager.active_windows[f"s{i}"] = w
    manager.set_click_through_enabled(True)
    assert [w.state for w in wins] == [True, True, True]
    assert manager._click_through_timer is not None
    manager.set_click_through_enabled(False)
    assert [w.state for w in wins] == [False, False, False]
    assert manager._click_through_timer is None


def test_new_window_inherits_click_through(manager):
    manager.set_click_through_enabled(True)
    w = _FakeWindow()
    manager._register_window("s1", w)
    assert w.state is True


def test_poll_only_while_enabled_with_windows(manager):
    manager.set_click_through_enabled(True)
    assert manager._click_through_timer is None      # 沒有小窗不輪詢
    manager._register_window("s1", _FakeWindow())
    assert manager._click_through_timer is not None
    # 以 _on_window_close 模擬最後一個小窗被關掉
    win = manager.active_windows["s1"]
    manager.window_order.append("s1")
    manager._on_window_close(win, "s1")
    assert manager._click_through_timer is None


def test_ctrl_shift_unlocks_and_release_restores(manager, monkeypatch):
    w = _FakeWindow()
    manager.set_click_through_enabled(True)
    manager._register_window("s1", w)

    _hold(monkeypatch, True)
    manager._click_through_tick()
    assert w.state is False

    _hold(monkeypatch, False)
    manager._click_through_tick()
    assert w.state is True


def test_release_during_drag_waits_for_drag_end(manager, monkeypatch):
    w = _FakeWindow()
    manager.set_click_through_enabled(True)
    manager._register_window("s1", w)

    _hold(monkeypatch, True)
    manager._click_through_tick()
    manager.drag_data["dragging"] = True

    _hold(monkeypatch, False)
    manager._click_through_tick()
    assert w.state is False          # 拖曳中仍可互動

    manager.drag_data["dragging"] = False
    manager._click_through_tick()
    assert w.state is True           # 拖曳結束後下一次輪詢恢復穿透


def test_tick_noop_when_disabled(manager, monkeypatch):
    w = _FakeWindow()
    manager.active_windows["s1"] = w
    _hold(monkeypatch, True)
    manager._click_through_tick()
    assert w.state is None
