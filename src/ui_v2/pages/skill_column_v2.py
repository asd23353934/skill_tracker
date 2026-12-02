"""
技能欄位 — V2

一個分類（玩家 / BOSS / 道具）的容器：標題 + 可折疊的子分類分組 + 卡片滾動。
由 SkillPageV2 從 app.skill_manager 讀取資料後建立。

分組折疊：
- 初始狀態讀 app.is_group_collapsed(category, subcategory)
- 點分組標題切換，寫回 app.set_group_collapsed（持久化到當前 profile）
- 欄位標題列「全部展開 / 全部收合」（分組 ≥ 2 才顯示；篩選中停用）同樣持久化
- 折疊只隱藏卡片；卡片照常建立並註冊到 app.skill_card_widgets，
  快捷鍵觸發與 refresh_card 不受影響

篩選（搜尋 / 只看已設定，由 SkillPageV2 傳入 predicate）：
- 有命中的分組暫時以展開顯示、只顯示命中卡片；無命中分組整組隱藏
- 暫時展開不寫回 profile；清除篩選後回到持久折疊狀態
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QWidget, QFrame, QHBoxLayout, QVBoxLayout, QLabel, QScrollArea,
)
from collections.abc import Callable

from PySide6.QtCore import Qt, Signal, QTimer
from PySide6.QtGui import QIcon

from src.ui_v2.theme_v2 import V2Theme as T
from src.ui_v2.components import Card, IconBadge, StatusChip, icon_button
from src.ui_v2.lucide import lucide_pixmap
from src.ui_v2.pages.skill_card_v2 import CARD_MIN_W, SkillCardV2


class _GroupHeader(QWidget):
    """可點擊的子分類標題：chevron + 名稱 + 數量 + 橫線"""

    toggled = Signal()

    CHEVRON_SIZE = 12

    def __init__(self, name: str, count: int, collapsed: bool, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("點擊展開 / 收合")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setObjectName("group_header")
        self.setStyleSheet(
            f"QWidget#group_header {{ background: transparent;"
            f" border-radius: {T.R_SM}px; }}"
            f"QWidget#group_header:hover {{ background: {T.BG_HOVER}; }}"
        )
        h = QHBoxLayout(self)
        h.setContentsMargins(T.S_XS, T.S_XS, T.S_XS, T.S_XS)
        h.setSpacing(T.S_SM)

        self._chevron = QLabel()
        self._chevron.setFixedSize(self.CHEVRON_SIZE, self.CHEVRON_SIZE)
        self._chevron.setStyleSheet("background: transparent;")
        h.addWidget(self._chevron)

        h.addWidget(T.make_label(name, T.FONT_LABEL))
        cnt = QLabel(str(count))
        cnt.setStyleSheet(
            f"color: {T.TEXT_MUTED}; font-size: 10px; background: transparent;"
        )
        h.addWidget(cnt)

        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background: {T.BORDER_SOFT}; border: none;")
        h.addWidget(line, 1)

        self.set_collapsed(collapsed)

    def set_collapsed(self, collapsed: bool):
        """更新 chevron 圖示（不發訊號）"""
        icon = "chevron-right" if collapsed else "chevron-down"
        self._chevron.setPixmap(
            lucide_pixmap(icon, T.TEXT_DIM, self.CHEVRON_SIZE, stroke=2.0)
        )

    def mousePressEvent(self, e):  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            self.toggled.emit()
            e.accept()
            return
        super().mousePressEvent(e)


class _Group:
    """單一分組的 UI 狀態

    collapsed: 持久化的折疊狀態（profile）
    shown_collapsed: 目前畫面上的折疊狀態（篩選 / 跳轉時可暫時與 collapsed 不同）
    """

    __slots__ = ("name", "header", "cards", "collapsed", "shown_collapsed")

    def __init__(self, name: str, header: _GroupHeader,
                 cards: list[SkillCardV2], collapsed: bool):
        self.name = name
        self.header = header
        self.cards = cards
        self.collapsed = collapsed
        self.shown_collapsed = collapsed


class SkillColumnV2(Card):
    """sections: list[tuple[str, list[str]]]
    每項為 `(subcategory_name, [skill_id, ...])`，順序由 SkillPageV2 決定。
    category: 分類 key（'player' / 'boss' / 'item'），折疊狀態以此為命名空間。
    """

    def __init__(self, parent, app, title: str, glyph: str, accent: str,
                 sections: list[tuple[str, list[str]]], category: str = ""):
        super().__init__(parent)
        self.app   = app
        self.category = category
        self.cards: dict[str, SkillCardV2] = {}
        self._groups: list[_Group] = []
        self._filter: Callable[[str], bool] | None = None

        L = self.layout()
        L.setSpacing(T.S_MD)

        total = sum(len(ids) for _, ids in sections)
        self._all_ids = [sid for _, ids in sections for sid in ids]
        self._total = total
        self._accent = accent
        hk_total = self._count_hotkeys_set(self._all_ids)

        # 欄位標題（chip 顯示「已設按鍵 / 總數」）
        head = QHBoxLayout()
        head.setSpacing(T.S_SM)
        head.addWidget(IconBadge(glyph, accent, 28))
        head.addWidget(T.make_label(title, T.FONT_CARD_TITLE))
        head.addStretch()
        # 全部展開 / 全部收合（只有 ≥ 2 個分組才有意義）
        self._bulk_buttons: list = []
        if len(sections) >= 2:
            for icon, tip, collapsed in (
                ("chevrons-up-down", "全部展開", False),
                ("chevrons-down-up", "全部收合", True),
            ):
                btn = icon_button(icon, tip, size=22)
                # 停用（篩選中）時圖示轉淡，否則看不出無法點
                qicon = btn.icon()
                qicon.addPixmap(
                    lucide_pixmap(icon, T.TEXT_MUTED,btn.iconSize().width(), stroke=1.8),
                    QIcon.Mode.Disabled,
                )
                btn.setIcon(qicon)
                btn.setProperty("base_tip", tip)
                btn.clicked.connect(
                    lambda _c=False, v=collapsed: self.set_all_collapsed(v))
                head.addWidget(btn)
                self._bulk_buttons.append(btn)
        self._status_chip = StatusChip(f"{hk_total}/{total}", accent)
        self._status_chip.setToolTip("已設快捷鍵 / 技能總數")
        head.addWidget(self._status_chip)
        L.addLayout(head)

        # 滾動內容（永遠關閉橫向捲軸；只允許垂直捲動）
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setStyleSheet("background: transparent;")
        # 橫向捲軸關閉時 QScrollArea 不會把內層最小寬度往上傳，視窗拉窄就會裁掉
        # 卡片右側控制項；這裡明確設下限，讓主視窗的最小寬度跟著算進來。
        scroll.setMinimumWidth(
            CARD_MIN_W + T.S_XS + scroll.verticalScrollBar().sizeHint().width()
        )
        self._scroll = scroll

        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(0, 0, T.S_XS, 0)
        v.setSpacing(T.S_SM)

        for sub_name, skill_ids in sections:
            collapsed = self._initial_collapsed(sub_name)
            header = _GroupHeader(sub_name, len(skill_ids), collapsed, inner)
            v.addWidget(header)
            group_cards: list[SkillCardV2] = []
            for sid in skill_ids:
                meta = self.app.skill_manager.get_skill(sid)
                if not meta:
                    continue
                card = SkillCardV2(inner, self.app, sid, meta, accent)
                card.setVisible(not collapsed)
                v.addWidget(card)
                self.cards[sid] = card
                group_cards.append(card)
            group = _Group(sub_name, header, group_cards, collapsed)
            header.toggled.connect(lambda g=group: self._on_header_toggled(g))
            self._groups.append(group)
        # 篩選後整欄沒有命中時的提示（平常隱藏）
        self._empty_hint = T.make_label("沒有符合的技能", T.FONT_CAPTION)
        self._empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_hint.setContentsMargins(0, T.S_LG, 0, 0)
        self._empty_hint.setVisible(False)
        v.addWidget(self._empty_hint)
        v.addStretch()

        scroll.setWidget(inner)
        L.addWidget(scroll, 1)

    # --------------------------------------------------
    # 折疊
    # --------------------------------------------------
    def _initial_collapsed(self, sub_name: str) -> bool:
        fn = getattr(self.app, "is_group_collapsed", None)
        if not callable(fn):
            return False
        try:
            return bool(fn(self.category, sub_name))
        except Exception:
            return False

    def _render_group(self, group: _Group):
        """依 shown_collapsed + 目前篩選，套用標題 / 卡片可見性（不持久化）"""
        pred = self._filter
        matches = group.cards if pred is None else [
            c for c in group.cards if pred(c.skill_id)]
        group.header.setVisible(pred is None or bool(matches))
        group.header.set_collapsed(group.shown_collapsed)
        visible = set() if group.shown_collapsed else {id(c) for c in matches}
        for card in group.cards:
            card.setVisible(id(card) in visible)

    def _on_header_toggled(self, group: _Group):
        """點標題：翻轉「畫面上看到的」狀態並寫回 profile"""
        group.collapsed = not group.shown_collapsed
        group.shown_collapsed = group.collapsed
        self._render_group(group)
        fn = getattr(self.app, "set_group_collapsed", None)
        if callable(fn):
            fn(self.category, group.name, group.collapsed)

    def set_all_collapsed(self, collapsed: bool):
        """整欄分組全部展開 / 收合並寫回 profile（篩選中不動作）

        只對狀態有變的分組呼叫 set_group_collapsed，避免無謂的 profile 存檔。
        """
        if self._filter is not None:
            return
        fn = getattr(self.app, "set_group_collapsed", None)
        for g in self._groups:
            changed = g.collapsed != collapsed
            g.collapsed = g.shown_collapsed = collapsed
            self._render_group(g)
            if changed and callable(fn):
                fn(self.category, g.name, collapsed)

    # --------------------------------------------------
    # 篩選 / 跳轉
    # --------------------------------------------------
    def apply_filter(self, predicate: Callable[[str], bool] | None):
        """套用卡片篩選；None = 清除篩選並還原持久折疊狀態

        有命中的分組暫時展開，不呼叫 set_group_collapsed。
        """
        self._filter = predicate
        for g in self._groups:
            g.shown_collapsed = g.collapsed if predicate is None else False
            self._render_group(g)
        # 篩選中畫面是暫時展開，批次收合會與持久狀態對不上 → 先停用
        for btn in self._bulk_buttons:
            btn.setEnabled(predicate is None)
            tip = btn.property("base_tip")
            btn.setToolTip(tip if predicate is None else f"{tip}（篩選中無法使用）")
        any_match = predicate is None or any(
            predicate(sid) for sid in self.cards)
        self._empty_hint.setVisible(not any_match)

    def has_card(self, skill_id: str) -> bool:
        return skill_id in self.cards

    def reveal_card(self, skill_id: str) -> bool:
        """暫時展開卡片所屬分組、捲動到卡片並短暫高亮（不持久化）

        Returns:
            找到卡片回 True
        """
        card = self.cards.get(skill_id)
        if card is None:
            return False
        for g in self._groups:
            if card in g.cards:
                g.shown_collapsed = False
                self._render_group(g)
                g.header.setVisible(True)
                card.setVisible(True)
                break
        # 等 layout 依新可見性重算後再捲動，否則座標還是舊的
        QTimer.singleShot(0, lambda: self._scroll_to(card))
        flash = getattr(card, "flash_highlight", None)
        if callable(flash):
            flash()
        return True

    def _scroll_to(self, card: SkillCardV2):
        """捲動到卡片；rebuild 已把欄位 / 卡片刪掉時（C++ 物件已釋放）直接略過"""
        try:
            self._scroll.ensureWidgetVisible(card, 0, 40)
        except RuntimeError:
            pass

    def is_collapsed(self, sub_name: str) -> bool | None:
        """目前分組折疊狀態（找不到分組回 None；供驗證 / 頁面查詢）"""
        for g in self._groups:
            if g.name == sub_name:
                return g.collapsed
        return None

    # --------------------------------------------------
    # 狀態 chip
    # --------------------------------------------------
    def refresh_status(self):
        """重算 hk_count 並更新 chip 文字（被 SkillPageV2.refresh_status_counts 呼叫）"""
        chip = getattr(self, "_status_chip", None)
        if chip is None:
            return
        hk_total = self._count_hotkeys_set(self._all_ids)
        chip.setText(f"{hk_total}/{self._total}")

    def _count_hotkeys_set(self, skill_ids) -> int:
        """計算 skill_ids 內已設熱鍵的數量（不算空字串）

        讀真正 source-of-truth：skill_manager.get_skill(sid)["hotkey"]。
        SkillService._hotkeys 在 hotkey_manager 綁定後不會同步（見
        src/domain/services.py:219 註解），所以不能讀 svc.get_hotkey。
        """
        sm = getattr(self.app, "skill_manager", None)
        if sm is None:
            return 0
        n = 0
        for sid in skill_ids:
            meta = sm.get_skill(sid)
            if meta and meta.get("hotkey"):
                n += 1
        return n
