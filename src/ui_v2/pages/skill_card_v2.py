"""
技能卡片 — V2

單張技能的容器：左=技能圖示+名稱、中=三列控件、右=詳細設定。

與 V1 App 的互動：
- 冷卻 / 熱鍵 / 提前秒數 chip 透過 V2PillButton 提供 `_v2_apply_accent` 入口，
  讓 V1 App._apply_btn_style 經由映射套用 V2 accent，而非覆寫 stylesheet。
- 三 checkbox 直接註冊到 V1 App 的 permanent_vars / loop_vars / alert_enabled_vars。
- Card 實例透過 `app.skill_card_widgets[skill_id]` 登錄，供 refresh_card() 使用。
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QApplication, QWidget, QFrame, QHBoxLayout, QVBoxLayout, QLabel, QPushButton, QCheckBox,
)
from PySide6.QtCore import Qt, QPoint, QTimer, Signal
from PySide6.QtGui import QPainter, QColor, QPen, QPolygon

from src.ui_v2.theme_v2 import V2Theme as T
from src.ui_v2.lucide import lucide_pixmap
from src.ui_v2.dialogs.skill_appearance_dialog_v2 import SkillAppearanceDialogV2
from src.ui_v2.dialogs.skill_detail_dialog_v2 import SkillDetailDialogV2
from src.domain.services import MUTE_SENTINEL


# ════════════════════════════════════════════════════════════
# 自繪小按鈕
# ════════════════════════════════════════════════════════════

class _PaintedBtn(QPushButton):
    """自繪圖示按鈕基底"""
    def __init__(self, w: int, h: int, tooltip: str, hover_color: str = None):
        super().__init__()
        self._hover = False
        self._hover_color = hover_color or T.ORANGE
        self.setFixedSize(w, h)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tooltip)
        self.setStyleSheet(self._default_stylesheet())

    def _default_stylesheet(self) -> str:
        """常態透明底 + hover 淺灰底；子類別需要「還原成常態外觀」時直接重用這份"""
        return (
            f"QPushButton {{ background: transparent; border: none;"
            f" border-radius: {T.R_SM}px; }}"
            f"QPushButton:hover {{ background: {T.BG_INPUT}; }}"
        )

    def _draw_centered_icon(self, icon: str, color: str, size: int, stroke: float = 1.6):
        """在按鈕正中央畫一個 lucide icon；paintEvent 覆寫時呼叫（需先呼叫 super().paintEvent）"""
        pix = lucide_pixmap(icon, color, size, stroke=stroke)
        p = QPainter(self)
        x = (self.width() - size) // 2
        y = (self.height() - size) // 2
        p.drawPixmap(x, y, pix)
        p.end()

    def enterEvent(self, e):  # noqa: N802
        self._hover = True; self.update(); super().enterEvent(e)
    def leaveEvent(self, e):  # noqa: N802
        self._hover = False; self.update(); super().leaveEvent(e)


class MoreBtn(_PaintedBtn):
    """詳細設定 — Lucide settings

    尺寸刻意與 MuteToggleBtn 一致：三顆圖示鈕在卡片同一列並排，
    外框或圖示大小不同就會看起來沒對齊。
    """
    ICON_SIZE = 14

    def __init__(self, tooltip: str = "詳細設定"):
        super().__init__(22, 22, tooltip)

    def paintEvent(self, e):  # noqa: N802
        super().paintEvent(e)
        col = T.ORANGE if self._hover else T.TEXT_DIM
        self._draw_centered_icon("settings", col, self.ICON_SIZE, stroke=1.8)


class EditAppearanceBtn(_PaintedBtn):
    """浮動鉛筆鈕 — 滑過圖示或名稱才出現，點了開外觀設定（改名稱 / 換圖片）

    不進 layout，由 `SkillCardV2` 直接擺位（`move()`）浮在左欄旁邊，所以卡片的
    最小寬度不受影響 —— 擠進第 4 列或左欄都得把 `CARD_MIN_W` 撐寬。

    自帶不透明底色與外框：它浮在技能圖示上，透明底會和圖混在一起看不出是顆鈕。
    """
    ICON = "pencil"
    SIZE = 13
    W = H = 22

    def __init__(self, parent=None, tooltip: str = "修改名稱與圖片（所有配置共用）"):
        super().__init__(self.W, self.H, tooltip)
        if parent is not None:
            self.setParent(parent)
        self.setStyleSheet(
            f"QPushButton {{ background: {T.BG_ELEVATED};"
            f" border: 1px solid {T.BORDER_HOVER}; border-radius: {T.R_SM}px; }}"
            f"QPushButton:hover {{ background: {T.BG_HOVER};"
            f" border-color: {T.ORANGE}; }}"
        )
        self.hide()

    def paintEvent(self, e):  # noqa: N802
        super().paintEvent(e)
        self._draw_centered_icon(
            self.ICON, T.ORANGE if self._hover else T.TEXT_HI, self.SIZE)


class MuteToggleBtn(_PaintedBtn):
    """單一技能的完成／提前提示音靜音切換鈕 — 圖示 + 底色雙重顯示目前狀態

    未靜音：淡灰圖示、透明底。已靜音：紅色圖示 + 紅色淡底，一眼可辨。
    """
    ICON_SIZE = 14

    def __init__(self, icon_on: str, icon_off: str, label: str):
        super().__init__(22, 22, f"{label}：點擊靜音")
        self._icon_on = icon_on    # 有聲音時的圖示
        self._icon_off = icon_off  # 靜音時的圖示
        self._label = label
        self._muted = False

    def set_muted(self, muted: bool):
        if self._muted == muted:
            return
        self._muted = muted
        self.setToolTip(f"{self._label}（已靜音，點擊取消）" if muted
                         else f"{self._label}：點擊靜音")
        if muted:
            self.setStyleSheet(
                f"QPushButton {{ background: {T.alpha(T.RED, 30)}; border: none;"
                f" border-radius: {T.R_SM}px; }}"
                f"QPushButton:hover {{ background: {T.alpha(T.RED, 48)}; }}"
            )
        else:
            self.setStyleSheet(self._default_stylesheet())
        self.update()

    def paintEvent(self, e):  # noqa: N802
        super().paintEvent(e)
        icon = self._icon_off if self._muted else self._icon_on
        col = T.RED if self._muted else (T.ORANGE if self._hover else T.TEXT_DIM)
        self._draw_centered_icon(icon, col, self.ICON_SIZE, stroke=1.8)


# ════════════════════════════════════════════════════════════
# V2PillButton — chip 樣式按鈕；支援 V1 `_apply_btn_style` 路徑
# ════════════════════════════════════════════════════════════

class V2PillButton(QPushButton):
    """V2 圓角 chip 按鈕，管理自身 accent 樣式。

    V1 App._apply_btn_style 會對按鈕直接覆寫 stylesheet；為了保留 V2 視覺，
    本類別提供 `_v2_apply_accent(v1_bg)`：把 V1 AppTheme 色映射成 V2 accent 後
    重新套用 V2 樣式。App._apply_btn_style 偵測到此方法後會走這條路徑，不再
    直接覆寫 stylesheet。
    """

    _V1_TO_V2: dict[str, str] | None = None

    def __init__(self, text: str = "", w: int = 46, h: int = 22,
                 font_size: int = 11, parent=None):
        super().__init__(text, parent)
        self._accent: str | None = None
        self._font_size = font_size
        self.setFixedSize(w, h)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._apply_style()

    def set_accent(self, accent_v2: str | None):
        """以 V2 色直接設定 accent，None 為中性樣式。"""
        self._accent = accent_v2
        self._apply_style()

    def _v2_apply_accent(self, v1_bg_hex: str | None):
        """V1 App._apply_btn_style 的入口：把 V1 bg hex 映射成 V2 accent。"""
        if V2PillButton._V1_TO_V2 is None:
            from src.ui.theme import AppTheme
            V2PillButton._V1_TO_V2 = {
                AppTheme.ACCENT_BLUE.lower():   T.CYAN,
                AppTheme.ACCENT_GREEN.lower():  T.GREEN,
                AppTheme.ACCENT_YELLOW.lower(): T.YELLOW,
                AppTheme.ACCENT_ORANGE.lower(): T.ORANGE,
            }
        accent_v2 = V2PillButton._V1_TO_V2.get((v1_bg_hex or "").lower())
        self.set_accent(accent_v2)

    def _apply_style(self):
        if self._accent:
            bg       = T.alpha(self._accent, 38)
            bg_hover = T.alpha(self._accent, 70)
            fg       = self._accent
            super().setStyleSheet(
                f"QPushButton {{ color: {fg}; background: {bg};"
                f" border: none; border-radius: {T.R_SM}px; padding: 0;"
                f" font-size: {self._font_size}px; font-weight: 700; }}"
                f"QPushButton:hover {{ background: {bg_hover}; }}"
            )
        else:
            super().setStyleSheet(
                f"QPushButton {{ color: {T.TEXT_DIM};"
                f" background: {T.BG_INPUT}; padding: 0;"
                f" border: 1px solid {T.BORDER};"
                f" border-radius: {T.R_SM}px;"
                f" font-size: {self._font_size}px; font-weight: 600; }}"
                f"QPushButton:hover {{ color: {T.TEXT_HI};"
                f" border-color: {T.BORDER_HOVER}; }}"
            )


# ════════════════════════════════════════════════════════════
# InputChip — V2PillButton + 獨立圓角的 ↺ 按鈕
# ════════════════════════════════════════════════════════════

class InputChip(QFrame):
    """值 chip + 重置 chip 的組合。"""

    GAP = 6

    def __init__(self, text: str, accent: str | None = None,
                 reset_tooltip: str = "重置",
                 value_w: int = 46, h: int = 22):
        super().__init__()
        self.setFixedHeight(h)
        self.setStyleSheet("background: transparent;")

        self.value_btn = V2PillButton(text, w=value_w, h=h)
        self.value_btn.set_accent(accent)

        self.reset_btn = _ChipResetBtn(reset_tooltip, h)
        self.reset_btn.sync_accent(accent)

        L = QHBoxLayout(self)
        L.setContentsMargins(0, 0, 0, 0)
        L.setSpacing(self.GAP)
        L.addWidget(self.value_btn)
        L.addWidget(self.reset_btn)

    def set_accent(self, accent: str | None):
        self.value_btn.set_accent(accent)
        self.reset_btn.sync_accent(accent)


class _ChipResetBtn(QPushButton):
    """獨立圓角的 ↺ 重置按鈕"""
    def __init__(self, tooltip: str, h: int):
        super().__init__()
        self._accent: str | None = None
        self._hover = False
        self.setFixedSize(h, h)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tooltip)
        self._apply_bg()

    def sync_accent(self, accent: str | None):
        self._accent = accent
        self._apply_bg()
        self.update()

    def _apply_bg(self):
        if self._accent:
            bg       = T.alpha(self._accent, 38)
            bg_hover = T.alpha(self._accent, 70)
            border   = "border: none;"
        else:
            bg       = T.BG_INPUT
            bg_hover = T.BG_HOVER
            border   = f"border: 1px solid {T.BORDER};"
        self.setStyleSheet(
            f"QPushButton {{ background: {bg}; {border}"
            f" border-radius: {T.R_SM}px; padding: 0; }}"
            f"QPushButton:hover {{ background: {bg_hover}; }}"
        )

    def enterEvent(self, e):  # noqa: N802
        self._hover = True; self.update(); super().enterEvent(e)
    def leaveEvent(self, e):  # noqa: N802
        self._hover = False; self.update(); super().leaveEvent(e)

    def paintEvent(self, e):  # noqa: N802
        super().paintEvent(e)
        col = T.RED if self._hover else (self._accent or T.TEXT_DIM)
        # 22x22 鈕內留 3px：12px 時 ↺ 箭頭的轉角會和圓弧糊成一塊（兩條線距離 < 1px）
        icon_sz = 16
        pix = lucide_pixmap("rotate-ccw", col, icon_sz, stroke=2.0)
        p = QPainter(self)
        x = (self.width() - icon_sz) // 2
        y = (self.height() - icon_sz) // 2
        p.drawPixmap(x, y, pix)
        p.end()


def _pill_btn(text: str, accent: str | None = None, w: int = 40, h: int = 22,
              font_size: int = 11) -> "V2PillButton":
    """相容舊 API：回傳已套用 accent 的 V2PillButton"""
    btn = V2PillButton(text, w=w, h=h, font_size=font_size)
    btn.set_accent(accent)
    return btn


def _accent_check(label: str, color: str, tooltip: str = "") -> QCheckBox:
    cb = QCheckBox(label)
    cb.setCursor(Qt.CursorShape.PointingHandCursor)
    if tooltip:
        cb.setToolTip(tooltip)
    cb.setStyleSheet(
        f"QCheckBox {{ color: {T.TEXT}; spacing: 3px;"
        f" background: transparent; font-size: 11px; }}"
        f"QCheckBox::indicator {{ width: 12px; height: 12px;"
        f" border-radius: 3px; border: 1px solid {T.BORDER_HOVER};"
        f" background: {T.BG_INPUT}; }}"
        f"QCheckBox::indicator:hover {{ border-color: {color}; }}"
        f"QCheckBox::indicator:checked {{ background: {color};"
        f" border-color: {color}; }}"
    )
    return cb


class _SkillNameLabel(QLabel):
    """技能名稱 — 點一下開啟外觀設定（hover 轉橘提示可點）

    用 QLabel 而非 QPushButton：名稱要 wordWrap 成兩行，按鈕的 padding / 對齊
    規則會把 60px 寬的兩行字擠掉。
    """
    def __init__(self, text: str, on_click, parent=None):
        super().__init__(text, parent)
        self._on_click = on_click
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("點擊修改名稱與圖片（所有配置共用）")
        self.set_highlighted(False)

    def set_highlighted(self, on: bool):
        """hover 期間轉橘，提示「這裡可以點」；由卡片跟浮動鉛筆鈕一起切換"""
        T.apply_font(self, T.FONT_BODY, T.ORANGE if on else T.TEXT_HI)

    def mousePressEvent(self, e):  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            self._on_click()
            e.accept()
            return
        super().mousePressEvent(e)


# ════════════════════════════════════════════════════════════
# SkillIconBadge — 顯示技能 QPixmap 的 accent 徽章
# ════════════════════════════════════════════════════════════

class SkillIconBadge(QFrame):
    """accent 色塊 + 中央技能圖片（QPixmap）

    on_click 給定時可點擊（手指游標），左鍵呼叫 on_click()。
    """
    def __init__(self, pixmap, accent: str, size: int = 44, parent=None,
                 on_click=None, tooltip: str = ""):
        super().__init__(parent)
        self._on_click = on_click
        if on_click is not None:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        if tooltip:
            self.setToolTip(tooltip)
        self._size = size
        self.setFixedSize(size, size)
        self.setStyleSheet(
            f"QFrame {{ background: {T.alpha(accent, 38)};"
            f" border-radius: {T.R_MD}px; }}"
        )
        self._lbl = QLabel(self)
        self._lbl.setGeometry(0, 0, size, size)
        self._lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._lbl.setStyleSheet("background: transparent; border: none;")
        self.set_pixmap(pixmap)

    def set_pixmap(self, pixmap):
        """換圖（使用者改了自訂圖示後由卡片呼叫）；None / 空圖＝清空"""
        if pixmap is None or pixmap.isNull():
            self._lbl.clear()
            return
        # 上限取「原圖最長邊」而非 width()：快取回傳的是等比縮放結果，
        # 直立的圖示（如 24×34 的遊戲幣）width() 是短邊，拿它當上限會
        # 把圖示縮得比該有的小。
        native = max(pixmap.width(), pixmap.height())
        icon = min(self._size - 8, native)
        self._lbl.setPixmap(pixmap.scaled(
            icon, icon,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        ))


    def mousePressEvent(self, e):  # noqa: N802
        if self._on_click is not None and e.button() == Qt.MouseButton.LeftButton:
            self._on_click()
            e.accept()
            return
        super().mousePressEvent(e)


# ════════════════════════════════════════════════════════════
# DragHandle — 拖曳把手（技能卡 / 分組標題共用）
# ════════════════════════════════════════════════════════════

class DragHandle(QLabel):
    """六點把手：按住移動超過系統拖曳距離就呼叫 on_drag()（由呼叫端啟動 QDrag）"""

    WIDTH = 14
    ICON = 14

    def __init__(self, on_drag, tooltip: str = "按住拖曳調整順序", parent=None):
        super().__init__(parent)
        self._on_drag = on_drag
        self._press_pos: QPoint | None = None
        self.setFixedWidth(self.WIDTH)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setToolTip(tooltip)
        self.setStyleSheet("background: transparent; border: none;")
        self._paint(T.TEXT_MUTED)

    def _paint(self, color: str):
        self.setPixmap(lucide_pixmap("grip-vertical", color, self.ICON, stroke=2.2))

    def enterEvent(self, e):  # noqa: N802
        self._paint(T.TEXT); super().enterEvent(e)

    def leaveEvent(self, e):  # noqa: N802
        self._paint(T.TEXT_MUTED); super().leaveEvent(e)

    def mousePressEvent(self, e):  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            self._press_pos = e.position().toPoint()
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):  # noqa: N802
        if (self._press_pos is not None
                and e.buttons() & Qt.MouseButton.LeftButton
                and (e.position().toPoint() - self._press_pos).manhattanLength()
                >= QApplication.startDragDistance()):
            self._press_pos = None
            self._on_drag()
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):  # noqa: N802
        self._press_pos = None
        super().mouseReleaseEvent(e)


# ════════════════════════════════════════════════════════════
# SkillCardV2 — 單張技能卡
# ════════════════════════════════════════════════════════════

# ── 卡片尺寸 ───────────────────────────────────────────────
ICON_SIZE = 56
NAME_W    = 60
LEFT_W    = ICON_SIZE + T.S_SM + NAME_W          # 左欄：圖示 + 名稱
_ROW_CTRL_W = 28 * 3 + 6 * 2 + 4 + 30            # 第 3 列：常 循 提 + 秒數 pill
_CARD_PAD_L = 2                                   # 左外距（把手已提供視覺留白）
CARD_MIN_W = (_CARD_PAD_L + T.S_SM) + DragHandle.WIDTH + 2 * T.S_MD + LEFT_W + _ROW_CTRL_W
"""卡片硬性最小寬度：外距 + 左右間距 + 左欄 + 最寬的控制列。

低於這個寬度 Qt 會把右側控制項裁掉，所以 SkillColumnV2 用它設捲動區下限。
"""

_REGISTRY_KEYS = (
    "cooldown_buttons", "hotkey_buttons", "alert_seconds_buttons",
    "permanent_vars", "loop_vars", "alert_enabled_vars",
)


class SkillCardV2(QFrame):
    # 左側把手開始拖曳（skill_id）；SkillColumnV2 接手啟動 QDrag
    drag_requested = Signal(str)

    # 84 + 靜音切換獨立一列（28px）：放同一列會跟常/循/提前 checkbox 搶橫向空間，
    # 窄欄位（預設視窗寬）會被裁掉看不到，得拉寬視窗才看得到 —— 改放新一列，
    # 高度換取寬度不足的問題，任何視窗寬度下都不會被裁切。
    HEIGHT = 112

    def __init__(self, parent, app, skill_id: str, skill_meta: dict,
                 accent: str):
        super().__init__(parent)
        self.app        = app
        self.skill_id   = skill_id
        self._meta      = skill_meta
        self._accent    = accent

        self.setObjectName("skill_card")
        self.setFixedHeight(self.HEIGHT)
        self._bg_has_hotkey: bool | None = None
        self._build()
        self._register_widgets()
        self.refresh()

    # --------------------------------------------------
    # 建構
    # --------------------------------------------------
    def _build(self):
        outer = QHBoxLayout(self)
        outer.setContentsMargins(_CARD_PAD_L, T.S_SM, T.S_SM, T.S_SM)
        outer.setSpacing(T.S_MD)

        # 最左：拖曳把手（同分組內調整順序；順序同時決定倒數小窗的排列）
        self.drag_handle = DragHandle(
            lambda: self.drag_requested.emit(self.skill_id),
            "按住拖曳，調整這個技能在分組內的順序（倒數小窗也照這個順序排）",
        )
        outer.addWidget(self.drag_handle)
        # 明確下限，讓欄位／視窗的最小寬度能一路往上傳遞（否則視窗拉窄時右側會被裁掉）
        self.setMinimumWidth(CARD_MIN_W)

        # 左：icon + 名稱
        pixmap = None
        sm = getattr(self.app, "skill_manager", None)
        if sm is not None:
            # 優先取 64×64 medium 給 V2 大圖；後備 36×36 card cache
            cache = getattr(sm, "qpixmaps_medium", None) or getattr(sm, "qpixmaps_card", None)
            if cache is not None:
                pixmap = cache.get(self.skill_id)

        left = QHBoxLayout()
        left.setSpacing(T.S_SM)
        left.setContentsMargins(0, 0, 0, 0)
        self._icon_badge = SkillIconBadge(
            pixmap, self._accent, ICON_SIZE,
            on_click=self._on_trigger,
            tooltip="點擊開始倒數（同按快捷鍵；倒數中再點會關閉，常駐／循環則重新計時）",
        )
        left.addWidget(self._icon_badge)
        # 名稱可點擊 → 外觀設定（圖示本身的點擊已經是「開始倒數」，不能挪用）
        self._name_lbl = _SkillNameLabel(
            self._meta.get("name", ""), self._on_open_appearance
        )
        self._name_lbl.setFixedWidth(NAME_W)
        self._name_lbl.setWordWrap(True)
        left.addWidget(self._name_lbl)

        left_wrap = QWidget()
        left_wrap.setFixedWidth(LEFT_W)
        lv = QVBoxLayout(left_wrap)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.addStretch()
        lv.addLayout(left)
        lv.addStretch()
        outer.addWidget(left_wrap)

        # 中：3 列
        center = QVBoxLayout()
        center.setSpacing(8)
        center.setContentsMargins(0, 0, 0, 0)
        center.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        # row 1：冷卻秒數 chip
        r1 = QHBoxLayout()
        r1.setSpacing(0); r1.setContentsMargins(0, 0, 0, 0)
        self._cd_chip = InputChip("", reset_tooltip="重置秒數", value_w=64)
        self._cd_chip.value_btn.clicked.connect(self._on_edit_cooldown)
        self._cd_chip.reset_btn.clicked.connect(self._on_reset_cooldown)
        r1.addWidget(self._cd_chip)
        r1.addStretch()
        center.addLayout(r1)

        # row 2：熱鍵 chip
        r2 = QHBoxLayout()
        r2.setSpacing(0); r2.setContentsMargins(0, 0, 0, 0)
        self._hk_chip = InputChip("", reset_tooltip="清除按鍵", value_w=64)
        self._hk_chip.value_btn.clicked.connect(self._on_begin_hotkey)
        self._hk_chip.reset_btn.clicked.connect(self._on_reset_hotkey)
        r2.addWidget(self._hk_chip)
        r2.addStretch()
        center.addLayout(r2)

        # row 3：常 循 提 + 提前秒數
        r3 = QHBoxLayout()
        r3.setSpacing(6); r3.setContentsMargins(0, 0, 0, 0)
        self._cb_perm  = _accent_check(
            "常", T.YELLOW, "常駐：倒數小窗固定顯示不關閉，按快捷鍵重新計時")
        self._cb_loop  = _accent_check(
            "循", T.GREEN, "循環：倒數歸零後自動重新開始倒數（小窗同樣常駐顯示）")
        self._cb_alert = _accent_check(
            "提", T.ORANGE, "提前提示：剩右側秒數時邊框閃爍並播放提示音")
        self._cb_perm.stateChanged.connect(
            lambda: self.app.update_skill_setting_exclusive(
                self.skill_id, "permanent", self._cb_perm))
        self._cb_loop.stateChanged.connect(
            lambda: self.app.update_skill_setting_exclusive(
                self.skill_id, "loop", self._cb_loop))
        self._cb_alert.stateChanged.connect(
            lambda: self.app.update_alert_setting(self.skill_id, self._cb_alert))

        self._alert_pill = V2PillButton("", w=30, h=20, font_size=10)
        self._alert_pill.clicked.connect(self._on_edit_alert_seconds)

        r3.addWidget(self._cb_perm)
        r3.addWidget(self._cb_loop)
        alert_group = QHBoxLayout()
        alert_group.setSpacing(4)
        alert_group.setContentsMargins(0, 0, 0, 0)
        alert_group.addWidget(self._cb_alert)
        alert_group.addWidget(self._alert_pill)
        r3.addLayout(alert_group)
        r3.addStretch()
        center.addLayout(r3)

        # row 4：靜音切換（完成提示音 / 提前提示音）— 獨立一列，不跟 row3 搶寬度
        r4 = QHBoxLayout()
        r4.setSpacing(6); r4.setContentsMargins(0, 0, 0, 0)
        r4.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        self._mute_end_btn = MuteToggleBtn("volume-2", "volume-x", "完成提示音")
        self._mute_end_btn.clicked.connect(self._on_toggle_mute_end)
        self._mute_alert_btn = MuteToggleBtn("bell-ring", "bell-off", "提前提示音")
        self._mute_alert_btn.clicked.connect(self._on_toggle_mute_alert)
        r4.addWidget(self._mute_end_btn)
        r4.addWidget(self._mute_alert_btn)
        # 設定齒輪：與喇叭／鈴鐺並排成一組圖示；這列原本很空，不佔額外寬度
        self._more_btn = MoreBtn()
        self._more_btn.clicked.connect(self._on_open_detail)
        r4.addWidget(self._more_btn)
        r4.addStretch()
        center.addLayout(r4)

        outer.addLayout(center, 1)

        # 浮動鉛筆鈕：不進 layout，滑過圖示或名稱才浮出來（見 _sync_edit_btn）
        self._edit_btn = EditAppearanceBtn(self)
        self._edit_btn.clicked.connect(self._on_open_appearance)
        for w in (self._icon_badge, self._name_lbl, self._edit_btn):
            w.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
            w.installEventFilter(self)

    # --------------------------------------------------
    # 浮動鉛筆鈕（外觀入口）
    # --------------------------------------------------
    def eventFilter(self, obj, event):  # noqa: N802
        """圖示 / 名稱 / 鉛筆鈕任一進出滑鼠，就重算鉛筆鈕該不該出現

        三個 widget 彼此相鄰，滑鼠從其中一個移到另一個會先收到 Leave 再收到
        Enter。直接在 Leave 隱藏會閃一下，所以延後到事件處理完再統一依
        `underMouse()` 判斷 —— 誰都沒被滑過才收起來。
        """
        if event.type() in (event.Type.Enter, event.Type.Leave):
            QTimer.singleShot(0, self._sync_edit_btn)
        return super().eventFilter(obj, event)

    def _edit_hot_widgets(self):
        return (self._icon_badge, self._name_lbl, self._edit_btn)

    def _sync_edit_btn(self):
        """依滑鼠是否在熱區內顯示 / 收起浮動鉛筆鈕（名稱同步轉色）"""
        try:
            hot = any(w.underMouse() for w in self._edit_hot_widgets())
        except RuntimeError:      # 卡片正在被銷毀（rebuild 時的延遲回呼）
            return
        self._name_lbl.set_highlighted(hot)
        if not hot:
            self._edit_btn.hide()
            return
        self._place_edit_btn()
        self._edit_btn.show()
        self._edit_btn.raise_()

    def _place_edit_btn(self):
        """擺在圖示右上角、壓著圖示與名稱之間的縫

        刻意不放名稱右側：那裡再過去就是中欄的冷卻 / 熱鍵 chip，浮出來會蓋住它們。
        """
        badge = self._icon_badge.geometry()
        top_left = self._icon_badge.parentWidget().mapTo(self, badge.topLeft())
        btn = self._edit_btn
        # 往左壓住圖示 2/3 顆鈕寬，剩下 1/3 剛好落在圖示與名稱之間的 8px 縫裡，
        # 名稱的第一個字不會被蓋到（整顆都擺進縫裡放不下 —— 縫只有 8px）
        x = top_left.x() + badge.width() - btn.width() * 2 // 3
        y = top_left.y() - btn.height() // 3
        btn.move(max(0, x), max(0, y))

    # --------------------------------------------------
    # 註冊 / 清理
    # --------------------------------------------------
    def _register_widgets(self):
        app = self.app
        sid = self.skill_id
        for key in _REGISTRY_KEYS:
            d = getattr(app, key, None)
            if d is None:
                return
        app.cooldown_buttons[sid]      = self._cd_chip.value_btn
        app.hotkey_buttons[sid]        = self._hk_chip.value_btn
        app.alert_seconds_buttons[sid] = self._alert_pill
        app.permanent_vars[sid]        = self._cb_perm
        app.loop_vars[sid]             = self._cb_loop
        app.alert_enabled_vars[sid]    = self._cb_alert

        cards = getattr(app, "skill_card_widgets", None)
        if cards is None:
            app.skill_card_widgets = {}
            cards = app.skill_card_widgets
        cards[sid] = self

    @classmethod
    def unregister_from_app(cls, app, skill_id: str):
        """rebuild 前呼叫：清除指定 skill_id 在 App dict 內的殘留引用。"""
        for key in _REGISTRY_KEYS:
            d = getattr(app, key, None)
            if isinstance(d, dict):
                d.pop(skill_id, None)
        cards = getattr(app, "skill_card_widgets", None)
        if isinstance(cards, dict):
            cards.pop(skill_id, None)

    # --------------------------------------------------
    # 狀態讀取 + refresh
    # --------------------------------------------------
    def refresh(self):
        """重讀 App state 並更新控件文字 / 樣式。"""
        app = self.app
        sid = self.skill_id

        # 冷卻 chip
        meta = app.skill_manager.get_skill(sid) or self._meta
        cooldown = meta.get("cooldown", 0)
        original = app.get_original_cooldown(sid)
        is_cd_modified = bool(original and cooldown != original)
        self._cd_chip.value_btn.setText(f"{cooldown}秒")
        self._cd_chip.set_accent(T.CYAN if is_cd_modified else None)

        # 熱鍵 chip
        hotkey = meta.get("hotkey", "") or ""
        has_hotkey = bool(hotkey)
        self._hk_chip.value_btn.setText(hotkey if has_hotkey else "未設")
        self._hk_chip.set_accent(T.YELLOW if has_hotkey else None)
        self._apply_card_bg(has_hotkey)

        # 三 checkbox
        self._set_checked_silent(self._cb_perm,
                                 bool(app.skill_permanent.get(sid, False)))
        self._set_checked_silent(self._cb_loop,
                                 bool(app.skill_loop.get(sid, False)))
        self._set_checked_silent(self._cb_alert,
                                 bool(app.skill_alert_enabled.get(sid, False)))

        # 提前秒數 pill
        override = app.skill_alert_seconds_overrides.get(sid)
        if override is not None:
            self._alert_pill.setText(f"{override}s")
            self._alert_pill.set_accent(T.ORANGE)
        else:
            self._alert_pill.setText(f"{app.alert_before_seconds}s")
            self._alert_pill.set_accent(None)

        # 靜音按鈕
        self._mute_end_btn.set_muted(app.skill_sound_overrides.get(sid) == MUTE_SENTINEL)
        self._mute_alert_btn.set_muted(
            app.skill_alert_sound_overrides.get(sid) == MUTE_SENTINEL)

    @staticmethod
    def _set_checked_silent(cb: QCheckBox, value: bool):
        cb.blockSignals(True)
        try:
            cb.setChecked(value)
        finally:
            cb.blockSignals(False)

    HIGHLIGHT_MS = 1500

    def flash_highlight(self):
        """短暫以 accent 外框高亮卡片（按鍵橫軸跳轉用），HIGHLIGHT_MS 後還原"""
        self.setStyleSheet(
            f"QFrame#skill_card {{ background: {T.mix_hex(T.BG_ELEVATED, self._accent, 0.22)};"
            f" border: 2px solid {self._accent}; border-radius: {T.R_MD}px; }}"
        )
        QTimer.singleShot(self.HIGHLIGHT_MS, self._clear_highlight)

    def _clear_highlight(self):
        try:
            self._bg_has_hotkey = None          # 讓 _apply_card_bg 不被 short-circuit
            meta = self.app.skill_manager.get_skill(self.skill_id) or self._meta
            self._apply_card_bg(bool(meta.get("hotkey")))
        except RuntimeError:
            pass                                # 卡片已在 rebuild 中刪除

    def _apply_card_bg(self, has_hotkey: bool):
        """依「是否已設熱鍵」切換卡片背景：已設用 accent 微染、未設保持原樣

        Qt setStyleSheet 會觸發 polish/style recompute，refresh() 每次冷卻 tick
        都會跑，因此用 _bg_has_hotkey 做 short-circuit。
        """
        if self._bg_has_hotkey == has_hotkey:
            return
        self._bg_has_hotkey = has_hotkey
        if has_hotkey:
            bg       = T.mix_hex(T.BG_ELEVATED, self._accent, 0.10)
            bg_hover = T.mix_hex(T.BG_ELEVATED, self._accent, 0.18)
        else:
            bg       = T.BG_ELEVATED
            bg_hover = T.BG_HOVER
        self.setStyleSheet(
            f"QFrame#skill_card {{ background: {bg};"
            f" border: none; border-radius: {T.R_MD}px; }}"
            f"QFrame#skill_card:hover {{ background: {bg_hover}; }}"
        )

    # --------------------------------------------------
    # Callbacks（全部委派 App 方法）
    # --------------------------------------------------
    def _on_trigger(self):
        """點技能圖示：開始一次倒數（與按快捷鍵相同，走 window_manager 既有 API）"""
        wm = getattr(self.app, "window_manager", None)
        if wm is not None:
            wm.trigger_skill(self.skill_id)

    def _on_edit_cooldown(self):
        self.app.edit_cooldown(self.skill_id)

    def _on_reset_cooldown(self):
        self.app.reset_cooldown(self.skill_id)

    def _on_begin_hotkey(self):
        name = self._meta.get("name", self.skill_id)
        self.app.hotkey_manager.begin_capture(self.skill_id, name)

    def _on_reset_hotkey(self):
        self.app.reset_hotkey(self.skill_id)

    def _on_edit_alert_seconds(self):
        self.app.edit_alert_seconds(self.skill_id)

    def _on_toggle_mute_end(self):
        self._toggle_mute(self.app.skill_sound_overrides, self._mute_end_btn)

    def _on_toggle_mute_alert(self):
        self._toggle_mute(self.app.skill_alert_sound_overrides, self._mute_alert_btn)

    def _toggle_mute(self, overrides: dict, btn: "MuteToggleBtn"):
        """切換靜音：已靜音→移除 override 回復預設；否則寫入 MUTE_SENTINEL

        僅切換靜音狀態，不動既有的自訂音效檔覆寫值以外的設定；若技能原本有
        指定音效檔，取消靜音後會回到「念名稱」預設（非還原原本選的檔），
        細緻選擇仍需開詳細設定對話框。
        """
        sid = self.skill_id
        if overrides.get(sid) == MUTE_SENTINEL:
            overrides.pop(sid, None)
        else:
            overrides[sid] = MUTE_SENTINEL
        if hasattr(self.app, "auto_save_current_profile"):
            self.app.auto_save_current_profile()
        wm = getattr(self.app, "window_manager", None)
        if wm is not None and hasattr(wm, "refresh_window_sound_params"):
            wm.refresh_window_sound_params(sid)
        btn.set_muted(overrides.get(sid) == MUTE_SENTINEL)

    def _on_open_detail(self):
        # V1 show_skill_detail 會開 V1 dialog；V2 卡片直接使用 V2 dialog。
        # 非 modal：開著仍可操作主視窗 / 遊戲（WA_DeleteOnClose 關閉即清理）
        SkillDetailDialogV2(self.window(), self.app, self.skill_id).show()

    def _on_open_appearance(self):
        """開啟外觀設定（名稱 / 圖片；全域，所有配置共用）

        modal：外觀一改，卡片與小窗都要跟著重繪，開著主視窗讓使用者同時去改
        別的技能只是徒增同步時機。
        """
        SkillAppearanceDialogV2(
            self.window(), self.app, self.skill_id, accent=self._accent
        ).exec()

    # --------------------------------------------------
    # 外觀同步
    # --------------------------------------------------
    def refresh_appearance(self):
        """重讀名稱與圖示並就地更新（外觀改完由 SkillPageV2 呼叫）

        不整頁 rebuild —— 那會把捲動位置彈回頂端，使用者剛改完的那張卡反而跑掉。
        """
        sm = getattr(self.app, "skill_manager", None)
        if sm is None:
            return
        meta = sm.get_skill(self.skill_id)
        if meta is not None:
            self._meta = meta
        self._name_lbl.setText(self._meta.get("name", ""))
        cache = (getattr(sm, "qpixmaps_medium", None)
                 or getattr(sm, "qpixmaps_card", None))
        if cache is not None:
            self._icon_badge.set_pixmap(cache.get(self.skill_id))
