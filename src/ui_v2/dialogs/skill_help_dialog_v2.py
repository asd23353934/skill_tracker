"""
V2 SkillHelpDialog — 技能倒數使用說明

技能頁頁首「!」鈕開啟（非 modal）。由上到下：
1. 三步驟開始：設按鍵 → 遊戲中按鍵 → 剩 N 秒提醒
2. 倒數小窗示意：一般 / 進入提前提示（變黃）/ 最後 3 秒（變紅）
3. 分組說明：卡片上的開關 / 頁面操作 / 進階設定

內容集中在模組層的 STEPS / HELP_SECTIONS，改文案不必動版面程式。
示意小窗的顏色直接取 SkillWindow 的色彩常數，小窗改色時說明跟著變。
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from src.ui.skill_window import SkillWindow
from src.ui_v2.components import IconBadge
from src.ui_v2.dialogs.base_dialog_v2 import BaseDialogV2
from src.ui_v2.theme_v2 import V2Theme as T


# ════════════════════════════════════════════════════════════
# 內容
# ════════════════════════════════════════════════════════════

@dataclass(frozen=True)
class HelpItem:
    icon: str                  # lucide icon 名稱
    title: str
    desc: str
    accent: str | None = None  # None = 中性灰；只給跟卡片上同色的開關用


STEPS: tuple[HelpItem, ...] = (
    HelpItem("keyboard", "設定快捷鍵",
             "點技能卡上的按鍵欄，再按下想用的鍵", T.BLUE),
    HelpItem("timer", "遊戲中按下",
             "倒數小窗出現在畫面上開始計時", T.CYAN),
    HelpItem("bell-ring", "快好時提醒",
             "剩幾秒時邊框閃爍並念出技能名稱", T.YELLOW),
)

HELP_SECTIONS: tuple[tuple[str, tuple[HelpItem, ...]], ...] = (
    ("技能卡上的設定", (
        HelpItem("pin", "常駐",
                 "倒數結束後小窗不關閉，按快捷鍵重新計時。和「循環」只能擇一。",
                 T.YELLOW),
        HelpItem("repeat", "循環",
                 "倒數歸零自動重新開始，適合固定週期的 buff；小窗同樣常駐。",
                 T.GREEN),
        HelpItem("bell", "提前提示",
                 "剩右側秒數時邊框閃爍並提醒；點秒數可改這個技能的提前秒數。",
                 T.ORANGE),
        HelpItem("clock", "冷卻秒數",
                 "點秒數可自訂冷卻時間，旁邊的按鈕還原成預設值。"),
        HelpItem("volume-x", "靜音 / 詳細設定",
                 "喇叭圖示可單獨關掉完成音或提前音；齒輪開詳細設定，改語音或音效。"),
    )),
    ("頁面操作", (
        HelpItem("play", "試一次倒數",
                 "點技能卡左側的圖示直接開始倒數，不用進遊戲就能試小窗和語音；"
                 "倒數中再點會關閉。"),
        HelpItem("chevrons-up-down", "分組展開 / 收合",
                 "點分組標題切換；欄位右上角可一次全部展開或收合，狀態記在目前配置。"),
        HelpItem("search", "搜尋與篩選",
                 "搜尋框依技能名稱即時篩選；「只看已設定」只留下有按鍵、常駐或循環的技能。"),
        HelpItem("keyboard", "按鍵橫軸",
                 "頁首右側列出已設的按鍵，點一下跳到對應的技能卡。"),
        HelpItem("zap", "快速切換",
                 "一次切換全部技能（含 BOSS、道具）的常駐／循環／提醒，執行前會先確認。"),
        HelpItem("user", "配置",
                 "左上下拉選單切換不同角色的設定；旁邊的齒輪可新增、複製、改名或刪除配置。"),
    )),
    ("進階設定（側邊欄齒輪）", (
        HelpItem("gamepad-2", "只在遊戲視窗觸發",
                 "指定遊戲視窗後，只有它在前景時快捷鍵才會觸發，在其他地方打字不會誤觸。"),
        HelpItem("square", "滑鼠穿透",
                 "小窗不擋遊戲點擊；同時按住 Ctrl+Shift 可暫時拖曳、重置、關閉。"),
        HelpItem("volume-2", "聲音",
                 "調整音量、分別開關完成音與提前提示音，以及全域提前秒數。"),
    )),
)

# 示意小窗：(數字, 文字色, 邊框色, 說明)
_MOCK_STATES: tuple[tuple[str, str, str, str], ...] = (
    ("45", SkillWindow.COLOR_TEXT, T.ORANGE, "倒數中"),
    ("8", SkillWindow.COLOR_URGENT, SkillWindow.COLOR_FLASH,
     "進入提前提示秒數\n邊框閃爍、文字變黃"),
    ("2", SkillWindow.COLOR_URGENT_FINAL, SkillWindow.COLOR_FLASH,
     f"最後 {SkillWindow.URGENT_FINAL_SECONDS} 秒\n文字變紅"),
)


# ════════════════════════════════════════════════════════════
# UI 元件（子元件一律建立時給 parent，避免被當頂層視窗開出來）
# ════════════════════════════════════════════════════════════

def _label(text: str, spec: tuple, color: str | None = None,
           parent: QWidget | None = None, wrap: bool = False) -> QLabel:
    lbl = QLabel(text, parent)
    T.apply_font(lbl, spec, color)
    lbl.setTextFormat(Qt.TextFormat.PlainText)
    lbl.setWordWrap(wrap)
    return lbl


class _StepCard(QFrame):
    """三步驟之一：IconBadge + 「步驟 N」+ 標題 + 說明"""

    def __init__(self, index: int, item: HelpItem, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("help_step")
        self.setStyleSheet(
            f"QFrame#help_step {{ background: {T.BG_ELEVATED};"
            f" border-radius: {T.R_MD}px; }}"
        )
        lay = QVBoxLayout(self)
        lay.setContentsMargins(T.S_MD, T.S_MD, T.S_MD, T.S_MD)
        lay.setSpacing(T.S_XS)
        head = QHBoxLayout()
        head.setSpacing(T.S_SM)
        head.addWidget(IconBadge(item.icon, item.accent, 28, self))
        head.addWidget(_label(f"步驟 {index}", T.FONT_LABEL, item.accent, self))
        head.addStretch()
        lay.addLayout(head)
        lay.addSpacing(T.S_XS)
        lay.addWidget(_label(item.title, T.FONT_CARD_TITLE, parent=self))
        lay.addWidget(_label(item.desc, T.FONT_CAPTION, T.TEXT, self, wrap=True))
        lay.addStretch()


class _CountdownMock(QWidget):
    """倒數小窗示意：方框 + 大數字，下方說明"""

    BOX = 64

    def __init__(self, number: str, text_color: str, border_color: str,
                 caption: str, parent: QWidget):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(T.S_SM)

        box = QFrame(self)
        box.setObjectName("mock_box")
        box.setFixedSize(self.BOX, self.BOX)
        box.setStyleSheet(
            f"QFrame#mock_box {{ background: {T.BG_INPUT};"
            f" border: 2px solid {border_color}; border-radius: {T.R_MD}px; }}"
        )
        bl = QVBoxLayout(box)
        bl.setContentsMargins(0, 0, 0, 0)
        num = _label(number, T.FONT_METRIC, text_color, box)
        num.setAlignment(Qt.AlignmentFlag.AlignCenter)
        bl.addWidget(num)
        lay.addWidget(box, 0, Qt.AlignmentFlag.AlignHCenter)

        cap = _label(caption, T.FONT_CAPTION, T.TEXT, self, wrap=True)
        cap.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        lay.addWidget(cap)


class _HelpRow(QWidget):
    """說明列：IconBadge + 標題 / 說明（垂直）"""

    def __init__(self, item: HelpItem, parent: QWidget):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(T.S_MD)
        h.addWidget(IconBadge(item.icon, item.accent or T.TEXT_DIM, 28, self),
                    0, Qt.AlignmentFlag.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(_label(item.title, T.FONT_CARD_TITLE, parent=self))
        col.addWidget(_label(item.desc, T.FONT_CAPTION, T.TEXT, self, wrap=True))
        h.addLayout(col, 1)


# ════════════════════════════════════════════════════════════
# 對話框
# ════════════════════════════════════════════════════════════

class SkillHelpDialogV2(BaseDialogV2):
    """技能倒數使用說明（非 modal，用 .show() 開）"""

    def __init__(self, parent=None):
        super().__init__(parent, title="技能倒數 — 使用說明", width=600, height=680)
        self._build_body()
        self._build_footer()

    def _build_body(self):
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("background: transparent;")

        host = QWidget(scroll)
        col = QVBoxLayout(host)
        col.setContentsMargins(0, 0, T.S_SM, 0)
        col.setSpacing(T.S_LG)

        col.addWidget(self._section_title("三步驟開始", host))
        steps = QHBoxLayout()
        steps.setSpacing(T.S_SM)
        for i, item in enumerate(STEPS, start=1):
            steps.addWidget(_StepCard(i, item, host), 1)
        col.addLayout(steps)

        col.addWidget(self._section_title("倒數小窗會怎麼變", host))
        col.addWidget(self._build_mock_strip(host))

        for title, items in HELP_SECTIONS:
            col.addWidget(self._section_title(title, host))
            for item in items:
                col.addWidget(_HelpRow(item, host))
        col.addStretch()

        scroll.setWidget(host)
        self.body_layout().addWidget(scroll, 1)

    @staticmethod
    def _section_title(text: str, parent: QWidget) -> QLabel:
        lbl = _label(text, T.FONT_LABEL, parent=parent)
        lbl.setContentsMargins(0, T.S_XS, 0, 0)
        return lbl

    @staticmethod
    def _build_mock_strip(parent: QWidget) -> QFrame:
        """三個示意小窗 + 箭頭，底下註明可關閉"""
        strip = QFrame(parent)
        strip.setObjectName("mock_strip")
        strip.setStyleSheet(
            f"QFrame#mock_strip {{ background: {T.BG_ELEVATED};"
            f" border-radius: {T.R_MD}px; }}"
        )
        v = QVBoxLayout(strip)
        v.setContentsMargins(T.S_LG, T.S_LG, T.S_LG, T.S_MD)
        v.setSpacing(T.S_MD)
        row = QHBoxLayout()
        row.setSpacing(T.S_SM)
        for i, (num, text_c, border_c, caption) in enumerate(_MOCK_STATES):
            if i:
                arrow = _label("→", T.FONT_SECTION, T.TEXT_MUTED, strip)
                arrow.setAlignment(Qt.AlignmentFlag.AlignHCenter)
                row.addWidget(arrow, 0, Qt.AlignmentFlag.AlignTop)
            row.addWidget(_CountdownMock(num, text_c, border_c, caption, strip), 1)
        v.addLayout(row)
        v.addWidget(_label(
            "提前秒數依各技能的設定；文字變色可在設定裡關閉。",
            T.FONT_CAPTION, parent=strip, wrap=True))
        return strip

    def _build_footer(self):
        ok = QPushButton("我知道了", self)
        ok.setProperty("kind", "primary")
        ok.setCursor(Qt.CursorShape.PointingHandCursor)
        ok.setFixedHeight(T.BTN_H)
        ok.clicked.connect(self.accept)
        self.footer_layout().addWidget(ok)
