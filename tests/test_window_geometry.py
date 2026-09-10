"""ui.window_geometry — clamp_pos 純邏輯測試（B3）+ DpiSizeGuardMixin 尺寸自癒

clamp_pos 不依賴 QApplication，只用 QRect 純資料類別，可直接 unit-test。
DpiSizeGuardMixin 是 SkillWindow / OverlayWindow 共用的自癒行為，需要 QWidget，
以最小 harness 直接測 mixin 本身（兩種小窗各自的測試檔只驗自己的接線）。
"""

import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt, QRect, QSize  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from src.ui.window_geometry import DpiSizeGuardMixin, clamp_pos  # noqa: E402


# 模擬 1920x1080 主螢幕（左上 0,0）
SCREEN = QRect(0, 0, 1920, 1080)


# ── 在範圍內：原樣返回 ─────────────────────────────────────

def test_pos_inside_screen_unchanged():
    assert clamp_pos(100, 100, 200, 200, SCREEN, margin=20) == (100, 100)


def test_pos_at_safe_top_left_unchanged():
    """剛好在 margin 邊界內。"""
    assert clamp_pos(20, 20, 200, 200, SCREEN, margin=20) == (20, 20)


# ── 超出邊界：被 clamp 回 ─────────────────────────────────

def test_pos_negative_clamped_to_left_top():
    """B3 主場景：multi-screen 拔除後座標 -9999 → clamp 回主螢幕。"""
    x, y = clamp_pos(-9999, -9999, 200, 200, SCREEN, margin=20)
    assert x == 20
    assert y == 20


def test_pos_far_right_clamped():
    """超出右邊界 → clamp 到 max_x。"""
    x, _ = clamp_pos(99999, 100, 200, 200, SCREEN, margin=20)
    # max_x = right(1919) - 200 - 20 = 1699（QRect.right 是 inclusive）
    assert x == 1699


def test_pos_far_bottom_clamped():
    _, y = clamp_pos(100, 99999, 200, 200, SCREEN, margin=20)
    # max_y = bottom(1079) - 200 - 20 = 859
    assert y == 859


def test_pos_off_screen_corner_clamped_diagonally():
    x, y = clamp_pos(5000, 5000, 200, 200, SCREEN, margin=20)
    assert x == 1699
    assert y == 859


# ── 視窗比螢幕大 ──────────────────────────────────────────

def test_window_larger_than_screen_falls_back_to_top_left():
    """視窗寬高比螢幕大 → max < min，退回左上對齊（不 crash）。"""
    huge_w, huge_h = 3000, 2000
    x, y = clamp_pos(500, 500, huge_w, huge_h, SCREEN, margin=20)
    assert x == 20
    assert y == 20


# ── 副螢幕情境：union geometry 行為 ────────────────────────

def test_secondary_screen_position_preserved():
    """副螢幕 (1920,0) 上的視窗座標 (2500, 100) 應在 union geometry 內被保留。"""
    main = QRect(0, 0, 1920, 1080)
    side = QRect(1920, 0, 1920, 1080)
    union = main.united(side)
    # union 應該是 (0, 0, 3840, 1080)
    assert union.right() == 3839
    # 副螢幕內座標應保留
    x, y = clamp_pos(2500, 100, 200, 200, union, margin=20)
    assert x == 2500
    assert y == 100


def test_secondary_screen_disconnected_position_clamped():
    """副螢幕拔除後 union 只剩主螢幕，原 (2500, 100) 該被拉回主螢幕內。"""
    main_only = QRect(0, 0, 1920, 1080)
    x, y = clamp_pos(2500, 100, 200, 200, main_only, margin=20)
    # max_x = right(1919) - 200 - 20 = 1699
    assert x == 1699
    assert y == 100


# ── margin 行為 ──────────────────────────────────────────

def test_zero_margin():
    """margin=0 時邊界貼緊螢幕。"""
    x, y = clamp_pos(0, 0, 100, 100, SCREEN, margin=0)
    assert x == 0
    assert y == 0


# ── DpiSizeGuardMixin：跨不同縮放螢幕拖曳後的尺寸自癒 ──────

# 自癒對象的固定尺寸；縮到 1.5 分之一模擬 100% → 150% 螢幕的縮水幅度
_TARGET = QSize(200, 150)
_SHRUNK = QSize(int(_TARGET.width() / 1.5), int(_TARGET.height() / 1.5))


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


class _GuardedWindow(DpiSizeGuardMixin, QWidget):
    """套用 mixin 的最小視窗 —— mixin 的契約只有 _target_size()

    另記錄每次 resizeEvent 收到的尺寸：測試要能證明「平台層的縮水真的送達了」，
    否則視窗根本沒縮也會讓自癒斷言假性通過。
    """

    def __init__(self):
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool,
        )
        self.observed: list[QSize] = []
        self.setFixedSize(_TARGET)

    def _target_size(self) -> tuple[int, int]:
        return (_TARGET.width(), _TARGET.height())

    def resizeEvent(self, event):  # noqa: N802
        """先記下平台送來的值，再交給 mixin 自癒（自癒會再進來一次）"""
        self.observed.append(event.size())
        super().resizeEvent(event)


def _shrink_from_platform(w) -> None:
    """從平台視窗那層把 widget 改小 —— 重現 DPI 切換造成的狀態

    QWindow::resize 繞過 QWidget 的 min/max 約束，能造出「crect 縮水但尺寸約束
    原封不動」的情形，正是 WM_DPICHANGED 之後的真實狀態。

    別改用「先解掉 min/max 再 resize 縮小」：那會把約束一起改掉，測不出
    `setFixedSize` 救不回來、只有 resize 救得回來的差別。

    改動是排隊送達的（不像 QWidget.resize 同步派送 resizeEvent），呼叫後要
    pump 過事件迴圈才看得到結果。
    """
    handle = w.windowHandle()
    assert handle is not None, "視窗尚未建立平台視窗，無法模擬平台層改動"
    handle.resize(_SHRUNK)


def test_platform_level_shrink_self_heals(qapp):
    """平台層把尺寸改小 → 補回來；釘住 _enforce_canvas_size 必須用 resize

    此時 min == max == 目標尺寸，`setFixedSize` 的 early-return 只看 min/max、
    不看實際 crect，會判定「沒變動」整個跳過；只有 resize 會實際重跑幾何流程。
    把 mixin 裡的 resize 換成 setFixedSize，這條就會 fail。
    """
    w = _GuardedWindow()
    try:
        w.show()
        qapp.processEvents()
        _shrink_from_platform(w)
        qapp.processEvents()

        # 平台的縮水真的送達了 —— 少了這條，視窗若根本沒縮，下面兩條會假性通過
        assert _SHRUNK in w.observed
        # 補回目標尺寸，而且不是靠拆掉尺寸約束換來的
        assert w.size() == _TARGET
        assert w.minimumSize() == w.maximumSize() == _TARGET
    finally:
        w.close()
        qapp.processEvents()
