"""複製訊息頁 — V2

把常用的一段話（組隊招募、規則說明、賣物文案…）存起來，之後一鍵複製貼回遊戲。
和「快速指令」頁的差別：指令是固定清單、內容由程式定義；這裡的內容整段由使用者
自己寫，長度不限、可換行。

版面：上方新增區（多行輸入 + 新增），下方卡片列表（新的在最前面）。每張卡片：
    - 完整顯示訊息（PlainText、自動換行 —— 存的是使用者輸入，不能當富文字解析）
    - 複製 → 整段進剪貼簿
    - ✎   → 就地編輯（Ctrl+Enter 儲存 / Esc 取消）
    - 🗑   → 跳確認後才真的刪

資料存在 settings.messages（跨配置共用），走 ConfigManager.get_messages /
add_message / update_message / remove_message；重複內容不重覆存，上限 100 則。

建構參數：
    MessagePageV2(parent=None, app=None)
        app 提供 config_manager（訊息 CRUD）/ toast（操作回饋）
        app=None 仍可渲染（純預覽；複製可用，CRUD 靜默略過）
"""

import logging

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QFrame, QLabel, QScrollArea,
    QPlainTextEdit, QPushButton, QApplication, QMessageBox,
)
from PySide6.QtCore import Qt

from src.ui_v2.theme_v2 import V2Theme as T
from src.ui_v2.components import (
    make_primary_button, IconBadge, icon_button, clear_layout_widgets, show_toast,
)

logger = logging.getLogger(__name__)

_INPUT_HEIGHT = 84          # 新增區輸入框高度（約 4 行）
_EDIT_MIN_HEIGHT = 72       # 卡片就地編輯時輸入框最小高度
_EMPTY_HINT = "還沒有訊息。在上面輸入一段話，按「新增」存起來。"

# ConfigManager.add_message 的拒絕原因 → 提示文案（{limit} 由呼叫端填上限）
_ADD_REJECT_HINT = {
    "blank":     "請先輸入內容",
    "duplicate": "這則訊息已經存過了",
    "full":      "最多只能存 {limit} 則，請先刪掉一些",
}


def _text_edit(placeholder: str = "") -> QPlainTextEdit:
    """多行輸入框（純文字）—— 訊息可能很長且含換行，用 QPlainTextEdit 而非 QLineEdit"""
    te = QPlainTextEdit()
    te.setPlaceholderText(placeholder)
    te.setStyleSheet(
        f"QPlainTextEdit {{ color: {T.TEXT_HI}; background: {T.BG_INPUT};"
        f" border: 1px solid {T.BORDER}; border-radius: {T.R_SM}px;"
        f" padding: 6px 8px; font-size: 12px; }}"
        f"QPlainTextEdit:focus {{ border-color: {T.ORANGE}; }}")
    return te


class _MessageEdit(QPlainTextEdit):
    """就地編輯用輸入框：Ctrl+Enter 儲存、Esc 取消（都透過 callback）"""

    def __init__(self, text: str, on_commit, on_cancel):
        super().__init__()
        self.setPlainText(text)
        self._on_commit = on_commit
        self._on_cancel = on_cancel

    def keyPressEvent(self, e):  # noqa: N802
        if e.key() == Qt.Key.Key_Escape:
            self._on_cancel()
            return
        if (e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
                and e.modifiers() & Qt.KeyboardModifier.ControlModifier):
            self._on_commit()
            return
        super().keyPressEvent(e)


class _MessageCard(QFrame):
    """單一訊息卡片：顯示內容 + 複製 / 編輯 / 刪除

    編輯與刪除都委派回 page（on_edit(old, new) / on_delete(text)），由 page 寫入
    設定後重建整份清單 —— 本 widget 會在重建時被回收，不自行更新狀態。
    """

    def __init__(self, text: str, on_copy, on_edit, on_delete):
        super().__init__()
        self._text = text
        self._on_copy = on_copy
        self._on_edit = on_edit
        self._on_delete = on_delete
        self._editor: _MessageEdit | None = None
        self._edit_row: QWidget | None = None

        self.setObjectName("msg_card")
        self.setStyleSheet(
            f"QFrame#msg_card {{ background: {T.BG_SURFACE};"
            f" border: 1px solid {T.BORDER}; border-radius: {T.R_MD}px; }}"
            f"QFrame#msg_card:hover {{ border-color: {T.BORDER_HOVER}; }}")

        self._root = QVBoxLayout(self)
        self._root.setContentsMargins(T.S_MD, T.S_SM, T.S_MD, T.S_SM)
        self._root.setSpacing(T.S_SM)

        body = QHBoxLayout()
        body.setSpacing(T.S_MD)

        self._label = QLabel(text)
        self._label.setTextFormat(Qt.TextFormat.PlainText)   # 使用者輸入，不當富文字解析
        self._label.setWordWrap(True)
        self._label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._label.setStyleSheet(
            f"color: {T.TEXT_HI}; background: transparent; font-size: 12px;")
        body.addWidget(self._label, 1)

        btns = QHBoxLayout()
        btns.setSpacing(T.S_XS)
        btns.setAlignment(Qt.AlignmentFlag.AlignTop)
        for icon, tip, slot, danger in (
            ("copy", "複製這段訊息", self._copy, False),
            ("pencil", "編輯", self._enter_edit, False),
            ("trash-2", "刪除", self._delete, True),
        ):
            btn = icon_button(icon, tip, size=24, icon_size=14, hover_red=danger)
            btn.clicked.connect(slot)
            btns.addWidget(btn)
        body.addLayout(btns)

        self._body_wrap = QWidget()
        self._body_wrap.setLayout(body)
        self._root.addWidget(self._body_wrap)

    # ── 按鈕 ──
    def _small_btn(self, text: str, slot, accent: bool = False) -> QPushButton:
        b = QPushButton(text)
        b.setFixedHeight(24)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        color = T.ORANGE if accent else T.TEXT_DIM
        b.setStyleSheet(
            f"QPushButton {{ color: {color}; background: transparent;"
            f" border: 1px solid {T.BORDER}; border-radius: {T.R_SM}px;"
            f" padding: 0 10px; font-size: 12px; }}"
            f"QPushButton:hover {{ background: {T.BG_HOVER}; }}")
        b.clicked.connect(slot)
        return b

    # ── 互動 ──
    def _copy(self):
        self._on_copy(self._text)

    def _delete(self):
        self._on_delete(self._text)

    def _enter_edit(self):
        """切到就地編輯：內容換成輸入框，按鈕列換成 儲存 / 取消"""
        if self._editor is not None:
            return
        self._body_wrap.hide()

        self._editor = _MessageEdit(self._text, self._commit_edit, self._teardown_edit)
        self._editor.setMinimumHeight(_EDIT_MIN_HEIGHT)
        self._editor.setStyleSheet(
            f"QPlainTextEdit {{ color: {T.TEXT_HI}; background: {T.BG_INPUT};"
            f" border: 1px solid {T.ORANGE}; border-radius: {T.R_SM}px;"
            f" padding: 6px 8px; font-size: 12px; }}")
        self._root.addWidget(self._editor)

        row = QHBoxLayout()
        row.setSpacing(T.S_SM)
        tip = QLabel("Ctrl+Enter 儲存 · Esc 取消")
        tip.setStyleSheet(f"color: {T.TEXT_DIM}; background: transparent; font-size: 11px;")
        row.addWidget(tip)
        row.addStretch()
        row.addWidget(self._small_btn("取消", self._teardown_edit))
        row.addWidget(self._small_btn("儲存", self._commit_edit, accent=True))
        self._edit_row = QWidget()
        self._edit_row.setLayout(row)
        self._root.addWidget(self._edit_row)

        self._editor.setFocus()

    def _teardown_edit(self):
        """收掉編輯用元件，回到唯讀顯示（取消鈕與 Esc 也走這裡）"""
        if self._editor is None:
            return
        # setParent(None) 先脫離父層：deleteLater 是非同步的，只呼叫它的話輸入框
        # 會留在原位繼續顯示，和還原出來的唯讀內容疊在一起
        for w in (self._editor, self._edit_row):
            w.setParent(None)
            w.deleteLater()
        self._editor = None
        self._edit_row = None
        self._body_wrap.show()

    def _commit_edit(self):
        if self._editor is None:
            return
        new_text = self._editor.toPlainText().strip()
        self._teardown_edit()
        self._on_edit(self._text, new_text)


class MessagePageV2(QWidget):
    """複製訊息頁 — V2"""

    def __init__(self, parent=None, app=None):
        super().__init__(parent)
        self.app = app
        self._build()
        self._reload()

    # ════════════════════════════════════════════════════════
    # UI
    # ════════════════════════════════════════════════════════
    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(T.S_2XL, T.S_SM, T.S_2XL, T.S_2XL)
        root.setSpacing(T.S_LG)

        title_row = QHBoxLayout()
        title_row.setSpacing(T.S_SM)
        title_row.addWidget(T.make_label("複製訊息", T.FONT_SECTION))
        title_row.addStretch()
        self._count_label = QLabel("")
        self._count_label.setStyleSheet(
            f"color: {T.TEXT_DIM}; background: transparent; font-size: 12px;")
        title_row.addWidget(self._count_label)
        root.addLayout(title_row)

        hint = QLabel("把常用的一段話存起來，點卡片上的複製鈕就能貼回遊戲。")
        hint.setTextFormat(Qt.TextFormat.PlainText)
        hint.setStyleSheet(f"color: {T.TEXT_DIM}; background: transparent; font-size: 12px;")
        root.addWidget(hint)

        root.addWidget(self._build_add_card())
        root.addWidget(self._build_list(), 1)

    def _build_add_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("add_card")
        card.setStyleSheet(
            f"QFrame#add_card {{ background: {T.BG_SURFACE};"
            f" border: 1px solid {T.BORDER}; border-radius: {T.R_LG}px; }}")
        L = QVBoxLayout(card)
        L.setContentsMargins(T.S_LG, T.S_MD, T.S_LG, T.S_MD)
        L.setSpacing(T.S_SM)

        head = QHBoxLayout()
        head.setSpacing(T.S_SM)
        head.addWidget(IconBadge("message-square", T.ORANGE, 28))
        head.addWidget(T.make_label("新增訊息", T.FONT_CARD_TITLE))
        head.addStretch()
        L.addLayout(head)

        self._input = _text_edit("在這裡輸入要存起來的一段話…")
        self._input.setFixedHeight(_INPUT_HEIGHT)
        L.addWidget(self._input)

        row = QHBoxLayout()
        row.setSpacing(T.S_SM)
        row.addStretch()
        add_btn = make_primary_button("新增")
        add_btn.setFixedHeight(28)
        add_btn.clicked.connect(self._on_add)
        row.addWidget(add_btn)
        L.addLayout(row)
        return card

    def _build_list(self) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; }")

        holder = QWidget()
        holder.setStyleSheet("background: transparent;")
        self._list_layout = QVBoxLayout(holder)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(T.S_SM)
        self._list_layout.addStretch()

        scroll.setWidget(holder)
        return scroll

    # ════════════════════════════════════════════════════════
    # 清單
    # ════════════════════════════════════════════════════════
    def _reload(self):
        """依設定重建整份卡片列表（任何異動後都走這裡，不做局部更新）"""
        clear_layout_widgets(self._list_layout)

        messages = self._messages()
        for text in messages:
            self._list_layout.addWidget(
                _MessageCard(text, self._copy, self._on_edit, self._on_delete))

        if not messages:
            empty = QLabel(_EMPTY_HINT)
            empty.setTextFormat(Qt.TextFormat.PlainText)
            empty.setStyleSheet(
                f"color: {T.TEXT_MUTED}; background: transparent; font-size: 12px;")
            self._list_layout.addWidget(empty)

        self._list_layout.addStretch()
        self._count_label.setText(f"{len(messages)} 則" if messages else "")

    # ════════════════════════════════════════════════════════
    # 動作
    # ════════════════════════════════════════════════════════
    def _on_add(self):
        text = self._input.toPlainText().strip()
        if not text:
            self._toast("請先輸入內容", "warning")
            return
        cm = self._cm()
        if cm is None:
            return
        try:
            result = cm.add_message(text)
        except Exception:
            logger.exception("新增訊息失敗")
            self._toast("新增失敗", "error")
            return
        if result != "ok":
            self._toast(_ADD_REJECT_HINT.get(result, "新增失敗").format(
                limit=cm.MESSAGES_LIMIT), "warning")
            return
        self._input.clear()
        self._reload()
        self._toast("已新增", "success")

    def _on_edit(self, old: str, new: str):
        if not new:
            self._toast("內容不能空白", "warning")
            return
        if new == old:
            return
        cm = self._cm()
        if cm is None:
            return
        try:
            changed = cm.update_message(old, new)
        except Exception:
            logger.exception("編輯訊息失敗")
            self._toast("編輯失敗", "error")
            return
        if not changed:
            self._toast("已經有一則一樣的訊息了", "warning")
            return
        self._reload()
        self._toast("已更新", "success")

    def _on_delete(self, text: str):
        if not self._confirm("確定要刪除這則訊息嗎？\n（此動作無法復原）"):
            return
        cm = self._cm()
        if cm is None:
            return
        try:
            cm.remove_message(text)
        except Exception:
            logger.exception("刪除訊息失敗")
            self._toast("刪除失敗", "error")
            return
        self._reload()
        self._toast("已刪除", "success")

    def _copy(self, text: str):
        QApplication.clipboard().setText(text)
        self._toast("已複製到剪貼簿", "success")

    # ════════════════════════════════════════════════════════
    # helper
    # ════════════════════════════════════════════════════════
    def _cm(self):
        return getattr(self.app, "config_manager", None)

    def _messages(self) -> list[str]:
        cm = self._cm()
        if cm is None:
            return []
        try:
            return cm.get_messages()
        except Exception:
            logger.exception("讀取訊息清單失敗")
            return []

    def _confirm(self, question: str) -> bool:
        return QMessageBox.question(
            self, "確認", question,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        ) == QMessageBox.StandardButton.Yes

    def _toast(self, msg: str, kind: str = "info"):
        show_toast(self.app, msg, kind)
