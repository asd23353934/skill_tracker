"""OverlayWindow 尺寸自癒 — 跨不同縮放螢幕拖曳後不得縮水

拖曳是自己用 move() 搬視窗，跨到 DPI 縮放不同的螢幕時 Qt 不會套用 Windows 建議的
新矩形，視窗保留舊的實體像素大小 → 邏輯尺寸縮水 → paintEvent 以 img_w / img_h 作
畫，超出的部分被裁掉（破版）。小窗以 setFixedSize 宣告尺寸，並在 resize / move /
DPR / 螢幕變更時用 _enforce_canvas_size 把顯示尺寸宣告回去。

與 SkillWindow 的差異：浮動圖片可由使用者自由縮放（右下角把手 / 方向鍵），期望
尺寸是會變的 img_w / img_h，自癒必須跟著最新值走、且不能擋掉使用者主動改尺寸。
"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PIL import Image  # noqa: E402
from PySide6.QtCore import QEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from src.ui.overlay_window import OverlayWindow  # noqa: E402

# QWIDGETSIZE_MAX — PySide6 未匯出，用 Qt 原始值解除尺寸上限
_SIZE_MAX = 16777215

# 建構時指定的顯示尺寸（不走自動縮放，讓期望值固定）
_INIT_W, _INIT_H = 160, 120


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(scope="module")
def image_path(tmp_path_factory):
    """一張實體 PNG —— OverlayWindow 建構時一定會讀檔"""
    path = tmp_path_factory.mktemp("overlay") / "dpi_test.png"
    Image.new("RGBA", (240, 180), (12, 34, 56, 255)).save(path)
    return str(path)


@pytest.fixture
def win(qapp, image_path):
    w = OverlayWindow(
        overlay_id="dpi_test",
        image_path=image_path,
        alpha=1.0,
        position=(100, 100),
        on_close=lambda _oid: None,
        on_position_change=lambda *_a: None,
        on_size_change=lambda *_a: None,
        width=_INIT_W,
        height=_INIT_H,
    )
    qapp.processEvents()
    yield w
    w.close()
    qapp.processEvents()


def _force_shrink(w):
    """繞過固定尺寸把 widget 改小 —— 驗本 class 有接上自癒

    小窗以 setFixedSize 固定尺寸，一般 resize() 會被 Qt 夾回去，所以先解掉上下限
    才縮。注意這**不等於**平台事件改動 crect 的情形：真正的 DPI 切換不會動到尺寸
    約束，而這裡把約束一起拆了 —— 該狀態下 setFixedSize 也救得回來，測不出
    `_enforce_canvas_size` 必須用 resize 的差別。那條由
    tests/test_window_geometry.py 的 test_platform_level_shrink_self_heals 負責。

    這裡釘的是接線：本 class 確實混入了 DpiSizeGuardMixin，且回報正確的目標尺寸。
    """
    w.setMinimumSize(0, 0)
    w.setMaximumSize(_SIZE_MAX, _SIZE_MAX)
    w.resize(int(w.img_w / 1.5), int(w.img_h / 1.5))


def _canvas(w):
    return (w.img_w, w.img_h)


def test_initial_size_matches_image(win):
    """建立當下邏輯尺寸就等於顯示尺寸"""
    assert _canvas(win) == (_INIT_W, _INIT_H)
    assert (win.width(), win.height()) == _canvas(win)


def test_size_is_fixed(win):
    """顯示尺寸宣告為固定值 —— 一般 resize 直接被 Qt 夾回去"""
    assert win.minimumSize() == win.maximumSize() == win.size()
    win.resize(20, 20)
    assert (win.width(), win.height()) == _canvas(win)


def test_forced_shrink_self_heals(win, qapp):
    """繞過固定尺寸縮小 → 立刻補回，事件跑完也不會留在縮水狀態"""
    _force_shrink(win)
    assert (win.width(), win.height()) == _canvas(win)
    qapp.processEvents()
    assert (win.width(), win.height()) == _canvas(win)


def test_move_after_shrink_keeps_canvas_size(win, qapp):
    """縮小後再走一次拖曳的移動路徑，尺寸依然正確"""
    _force_shrink(win)
    win.update_position(400, 400)
    qapp.processEvents()
    assert (win.width(), win.height()) == _canvas(win)


@pytest.mark.parametrize("event_type", [
    QEvent.Type.DevicePixelRatioChange,
    QEvent.Type.ScreenChangeInternal,
])
def test_screen_events_trigger_enforce(win, monkeypatch, event_type):
    """DPR / 螢幕變更會叫到尺寸檢查（跨螢幕時最早能反應的時機）"""
    calls = []
    monkeypatch.setattr(type(win), "_enforce_canvas_size",
                        lambda self: calls.append(True))
    QApplication.sendEvent(win, QEvent(event_type))
    assert calls == [True]


def test_move_event_triggers_enforce(win, qapp, monkeypatch):
    """moveEvent 也會叫到尺寸檢查"""
    calls = []
    monkeypatch.setattr(type(win), "_enforce_canvas_size",
                        lambda self: calls.append(True))
    win.move(300, 300)
    qapp.processEvents()
    assert calls


def test_resize_event_triggers_enforce(win, monkeypatch):
    """resizeEvent 是最後一道 —— 平台層改了尺寸就會走到這裡"""
    calls = []
    monkeypatch.setattr(type(win), "_enforce_canvas_size",
                        lambda self: calls.append(True))
    _force_shrink(win)
    assert calls


def test_no_work_when_size_already_correct(win, monkeypatch):
    """尺寸沒變就什麼都不做 —— 拖曳每個 mousemove 都會走到，不能有多餘動作"""
    calls = []
    monkeypatch.setattr(type(win), "resize", lambda self, *a: calls.append(a))
    win._enforce_canvas_size()
    assert calls == []


def test_closed_window_is_left_alone(win):
    """已標記關閉的視窗不再動它的尺寸"""
    win._closed = True
    _force_shrink(win)
    assert (win.width(), win.height()) != _canvas(win)
    win._closed = False


def test_class_defaults_guard_construction_time_events():
    """__init__ 跑完 _load_image 前收到事件 → 不會 AttributeError

    class 層預設讓 _target_size() 回 (0, 0)，DpiSizeGuardMixin 據此跳過 —— 這是
    建構期（QWidget 建構子就可能送事件進 event()）唯一的防線。
    """
    assert OverlayWindow.img_w == 0
    assert OverlayWindow.img_h == 0

    class _Bare(OverlayWindow):
        def __init__(self):          # 不跑 OverlayWindow.__init__（模擬建構到一半）
            pass

    bare = _Bare()
    assert bare._target_size() == (0, 0)
    bare._enforce_canvas_size()      # 未拋例外即通過（不會摸到 _closed / Qt 物件）


# --------------------------------------------------
# 使用者自由縮放 —— 自癒不能擋掉，且要跟著新尺寸走
# --------------------------------------------------

def test_handle_resize_is_not_reverted(win, qapp):
    """拉右下角把手改大小 → 新尺寸生效，不會被自癒改回舊值"""
    win._apply_resize(_INIT_W + 70, _INIT_H + 50)
    qapp.processEvents()
    assert _canvas(win) == (_INIT_W + 70, _INIT_H + 50)
    assert (win.width(), win.height()) == _canvas(win)


def test_arrow_key_resize_is_not_reverted(win, qapp):
    """方向鍵改大小 → 同樣不會被自癒改回舊值"""
    step = OverlayWindow._RESIZE_STEP
    win._resize_by(step, step)
    qapp.processEvents()
    assert _canvas(win) == (_INIT_W + step, _INIT_H + step)
    assert (win.width(), win.height()) == _canvas(win)


def test_resized_window_stays_fixed(win):
    """使用者改完尺寸後仍是固定尺寸 —— 固定值換成新的顯示尺寸"""
    win._apply_resize(_INIT_W + 30, _INIT_H + 20)
    assert win.minimumSize() == win.maximumSize() == win.size()
    win.resize(20, 20)
    assert (win.width(), win.height()) == _canvas(win)


def test_self_heal_follows_latest_user_size(win, qapp):
    """自癒比對的是最新的 img_w / img_h，不是建構時定死的值"""
    win._apply_resize(_INIT_W + 100, _INIT_H + 80)
    qapp.processEvents()
    _force_shrink(win)
    assert (win.width(), win.height()) == (_INIT_W + 100, _INIT_H + 80)
    qapp.processEvents()
    assert (win.width(), win.height()) == _canvas(win)


def test_user_resize_still_reaches_size_callback(qapp, image_path):
    """自癒不影響尺寸變更回調 —— 方向鍵改完仍會回報新尺寸"""
    seen = []
    w = OverlayWindow(
        overlay_id="cb_test",
        image_path=image_path,
        alpha=1.0,
        position=(100, 100),
        on_close=lambda _oid: None,
        on_position_change=lambda *_a: None,
        on_size_change=lambda oid, ww, hh: seen.append((oid, ww, hh)),
        width=_INIT_W,
        height=_INIT_H,
    )
    qapp.processEvents()
    try:
        step = OverlayWindow._RESIZE_STEP
        w._resize_by(step, 0)
        qapp.processEvents()
        assert seen == [("cb_test", _INIT_W + step, _INIT_H)]
        assert (w.width(), w.height()) == (_INIT_W + step, _INIT_H)
    finally:
        w.close()
        qapp.processEvents()
