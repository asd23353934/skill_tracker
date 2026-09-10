"""
浮動視窗的跨螢幕幾何處理 —— 位置 clamp 與 DPI 切換後的尺寸自癒。

clamp_pos / clamp_to_screen：把視窗位置限制在可見螢幕範圍內。涵蓋多螢幕拔除後
座標仍在已不存在的副螢幕、拖曳超出邊界、解析度變更後 saved 座標看不見等情境。
clamp_pos 為純函式版本接受 screen_rect 參數方便單元測試；clamp_to_screen 為便利
包裝，用 QApplication 當前所有螢幕的 union geometry。

DpiSizeGuardMixin：拖進 DPI 縮放比例不同的螢幕後，把縮水的邏輯尺寸補回來。
SkillWindow 與 OverlayWindow 共用。
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QRect
from PySide6.QtWidgets import QApplication


def clamp_pos(x: int, y: int, w: int, h: int,
              screen_rect: QRect, margin: int = 20) -> tuple[int, int]:
    """把 (x, y) 視窗左上角座標 clamp 到 screen_rect 範圍內。

    Args:
        x, y:        原始座標
        w, h:        視窗寬高（確保視窗右下角也在範圍內）
        screen_rect: 可用螢幕範圍（多螢幕的 union 或單螢幕的 availableGeometry）
        margin:      留白邊界（px），避免視窗緊貼螢幕邊緣

    Returns:
        (new_x, new_y)
    """
    min_x = screen_rect.left() + margin
    min_y = screen_rect.top() + margin
    max_x = screen_rect.right() - w - margin
    max_y = screen_rect.bottom() - h - margin
    if max_x < min_x:
        max_x = min_x
    if max_y < min_y:
        max_y = min_y
    return (
        max(min_x, min(x, max_x)),
        max(min_y, min(y, max_y)),
    )


def clamp_to_screen(x: int, y: int, w: int, h: int,
                    margin: int = 20) -> tuple[int, int]:
    """便利包裝 — 用 QApplication 當前所有螢幕的 union geometry 做 clamp。

    若 QApplication 尚未建立或無 screen，原樣返回 (x, y)。
    """
    app = QApplication.instance()
    if app is None:
        return x, y

    available = None
    for s in app.screens():
        g = s.availableGeometry()
        available = g if available is None else available.united(g)

    if available is None:
        return x, y

    return clamp_pos(x, y, w, h, available, margin)


class DpiSizeGuardMixin:
    """跨不同縮放螢幕拖曳後，把被 DPI 切換縮掉的邏輯尺寸補回來

    適用對象：frameless + Tool、**自己用 move() 拖曳**、paintEvent 依一組固定尺寸
    作畫的浮動視窗（SkillWindow / OverlayWindow）。

    成因：這類小窗的拖曳不是系統原生拖曳，而是程式自己呼叫 move()。拖進 DPI 縮放
    比例不同的螢幕時 Windows 送 WM_DPICHANGED，而 Qt 對「由 setGeometry 引發的
    DPI 變化」不會套用系統建議的新矩形 —— 視窗保留舊的**實體**像素大小，換算回
    邏輯像素就縮水了。paintEvent 仍以原本的尺寸作畫，超出的部分被 backing store
    裁掉（破版），按鈕的判定矩形也會掉到可點範圍外。

    使用方式：繼承本 mixin（放在 QWidget 之前），並實作 `_target_size()` 回報
    「現在的合法邏輯尺寸」。尺寸**會變**的視窗（例如可縮放的浮動圖片）必須在真正
    改視窗之前先更新回報值，否則使用者主動改的尺寸會被自癒當成「被平台改壞」
    而立刻彈回去。

    `_target_size()` 回 (0, 0) 代表尺寸還沒算出來（建構期就可能收到事件），
    此時不動作。
    """

    # 會讓 widget 邏輯尺寸失準的事件（跨螢幕 / DPI 切換）。小窗多半開了 mouse
    # tracking，event() 是所有 Qt 事件的必經之路，比對集合只算一次。
    _SIZE_SENSITIVE_EVENTS = frozenset({
        QEvent.Type.DevicePixelRatioChange,
        QEvent.Type.ScreenChangeInternal,
    })

    # 子類別在 __init__ 設 False；宣告在這裡是為了涵蓋「__init__ 還沒跑到那行就
    # 收到事件」的空窗期
    _closed = False

    def _target_size(self) -> tuple[int, int]:
        """回報目前的合法邏輯尺寸 (width, height)；尚未算出時回 (0, 0)"""
        raise NotImplementedError

    def _enforce_canvas_size(self):
        """尺寸和 _target_size() 不符就改回去

        用 resize 而非 setFixedSize：固定尺寸已由子類別宣告過，min == max 時再
        呼叫一次 setFixedSize 會被 Qt 視為沒變動而整個跳過，救不回被平台事件改掉
        的 crect；resize 則會實際重跑幾何流程（且被固定尺寸夾回同一個值）。

        尺寸相同就直接返回，正常拖曳（每個 mousemove 都會走到）不做任何多餘動作。
        """
        w, h = self._target_size()
        if not w or not h:
            return          # 尺寸還沒算出來（建構期）
        if self._closed:
            return
        if self.width() == w and self.height() == h:
            return
        try:
            self.resize(w, h)
            self.update()
        except RuntimeError:
            pass            # widget 已銷毀

    def resizeEvent(self, event):  # noqa: N802
        """尺寸被改掉就立刻改回來

        程式內合法的改尺寸來源都會先更新 _target_size() 的回報值；會走到這裡而且
        值不對的，只有平台層（DPI 切換、延遲送達的 WM_SIZE）自己改的那一種 ——
        也就是破版的成因。改回去後會再進來一次，那次比對相等直接返回，不會遞迴。
        """
        super().resizeEvent(event)
        self._enforce_canvas_size()

    def moveEvent(self, event):  # noqa: N802
        """視窗移動後確認一次尺寸（拖曳路徑上的自癒點）"""
        super().moveEvent(event)
        self._enforce_canvas_size()

    def event(self, e):
        """攔截 DPR / 螢幕變更，補回被 DPI 切換縮掉的邏輯尺寸

        跨螢幕拖曳時 DevicePixelRatioChange / ScreenChangeInternal 都早於 moveEvent
        送達，這裡是最早能反應的時機。
        """
        if e.type() in self._SIZE_SENSITIVE_EVENTS:
            self._enforce_canvas_size()
        return super().event(e)
