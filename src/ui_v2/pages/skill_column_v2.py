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

拖曳排序（順序同時決定倒數小窗的排列，見 app.get_skill_sections）：
- 卡片左側把手：只能在同一分組內移動
- 分組標題：按住拖曳移動整個分組（點一下仍是展開 / 收合）
- 只在顯示中的項目之間比對插入點；篩選隱藏的項目維持原本相對位置
- 放下後呼叫 app.move_skill_card / move_skill_group 存回 profile，欄位就地重排（不 rebuild）
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QApplication, QWidget, QFrame, QHBoxLayout, QVBoxLayout, QLabel, QScrollArea,
)
from collections.abc import Callable

from PySide6.QtCore import Qt, Signal, QTimer, QMimeData, QPoint
from PySide6.QtGui import QCursor, QDrag, QIcon, QPainter, QPixmap

from src.ui_v2.theme_v2 import V2Theme as T
from src.ui_v2.components import Card, IconBadge, StatusChip, icon_button
from src.ui_v2.lucide import lucide_pixmap
from src.ui_v2.pages.skill_card_v2 import CARD_MIN_W, DragHandle, SkillCardV2

# 拖曳資料格式：payload = "<category>\n<subcategory>[\n<skill_id>]"
MIME_CARD  = "application/x-skilltracker-card"
MIME_GROUP = "application/x-skilltracker-group"

_AUTO_SCROLL_EDGE = 36     # 距捲動區上下緣多近開始自動捲動（px）
_AUTO_SCROLL_STEP = 14     # 每次自動捲動距離（px）


class _GroupHeader(QWidget):
    """可點擊 / 可拖曳的子分類標題：chevron + 名稱 + 數量 + 橫線 + 把手

    點一下（放開時沒移動）＝展開 / 收合；按住移動超過系統拖曳距離＝拖曳分組。
    """

    toggled = Signal()
    drag_requested = Signal()

    CHEVRON_SIZE = 12

    def __init__(self, name: str, count: int, collapsed: bool, parent=None):
        super().__init__(parent)
        self._press_pos: QPoint | None = None
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("點擊展開 / 收合；按住拖曳可調整分組順序")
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

        # 視覺提示可拖曳；整條標題都能拖，把手本身也行
        h.addWidget(DragHandle(self.drag_requested.emit,
                               "按住拖曳，調整分組順序（倒數小窗也照這個順序排）"))

        self.set_collapsed(collapsed)

    def set_collapsed(self, collapsed: bool):
        """更新 chevron 圖示（不發訊號）"""
        icon = "chevron-right" if collapsed else "chevron-down"
        self._chevron.setPixmap(
            lucide_pixmap(icon, T.TEXT_DIM, self.CHEVRON_SIZE, stroke=2.0)
        )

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
            self.drag_requested.emit()
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):  # noqa: N802
        pressed = self._press_pos is not None
        self._press_pos = None
        if (pressed and e.button() == Qt.MouseButton.LeftButton
                and self.rect().contains(e.position().toPoint())):
            self.toggled.emit()
            e.accept()
            return
        super().mouseReleaseEvent(e)


class _DropArea(QWidget):
    """欄位捲動內容：接收拖放事件並轉給 SkillColumnV2 處理"""

    def __init__(self, column: SkillColumnV2):
        super().__init__()
        self._column = column
        self.setAcceptDrops(True)

    def dragEnterEvent(self, e):  # noqa: N802
        self._column._on_drag_move(e)

    def dragMoveEvent(self, e):  # noqa: N802
        self._column._on_drag_move(e)

    def dragLeaveEvent(self, e):  # noqa: N802
        self._column._end_drag_feedback()

    def dropEvent(self, e):  # noqa: N802
        self._column._on_drop(e)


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

        inner = _DropArea(self)
        self._inner = inner
        v = QVBoxLayout(inner)
        self._inner_layout = v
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
                card.drag_requested.connect(self._start_card_drag)
                v.addWidget(card)
                self.cards[sid] = card
                group_cards.append(card)
            group = _Group(sub_name, header, group_cards, collapsed)
            header.toggled.connect(lambda g=group: self._on_header_toggled(g))
            header.drag_requested.connect(lambda g=group: self._start_group_drag(g))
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

        # 拖曳插入位置提示線（不在 layout 內，絕對定位）
        self._drop_line = QFrame(inner)
        self._drop_line.setFixedHeight(2)
        self._drop_line.setStyleSheet(f"background: {accent}; border: none;")
        self._drop_line.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._drop_line.hide()
        self._auto_scroll_dir = 0
        self._auto_scroll_timer = QTimer(self)
        self._auto_scroll_timer.setInterval(30)
        self._auto_scroll_timer.timeout.connect(self._auto_scroll_tick)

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
    # 拖曳排序
    # --------------------------------------------------
    def _group_of(self, skill_id: str) -> _Group | None:
        card = self.cards.get(skill_id)
        for g in self._groups:
            if card in g.cards:
                return g
        return None

    @staticmethod
    def _drag_pixmap(widget: QWidget) -> QPixmap:
        """拖曳中跟著游標的半透明縮圖"""
        src = widget.grab()
        pix = QPixmap(src.size())
        pix.setDevicePixelRatio(src.devicePixelRatio())
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setOpacity(0.75)
        p.drawPixmap(0, 0, src)
        p.end()
        return pix

    def _exec_drag(self, mime_type: str, payload: str, widget: QWidget):
        """啟動 QDrag（阻塞到放下 / 取消為止）"""
        mime = QMimeData()
        mime.setData(mime_type, payload.encode("utf-8"))
        drag = QDrag(widget)
        drag.setMimeData(mime)
        drag.setPixmap(self._drag_pixmap(widget))
        drag.setHotSpot(widget.mapFromGlobal(QCursor.pos()))
        try:
            drag.exec(Qt.DropAction.MoveAction)
        finally:
            self._end_drag_feedback()

    def _start_card_drag(self, skill_id: str):
        group = self._group_of(skill_id)
        if group is None:
            return
        self._exec_drag(MIME_CARD, f"{self.category}\n{group.name}\n{skill_id}",
                        self.cards[skill_id])

    def _start_group_drag(self, group: _Group):
        self._exec_drag(MIME_GROUP, f"{self.category}\n{group.name}", group.header)

    def _parse_drag(self, mime: QMimeData) -> tuple[str, list[str]] | None:
        """回傳 (mime 類型, payload 欄位)；不是本欄可接受的拖曳回 None"""
        for kind in (MIME_CARD, MIME_GROUP):
            if mime.hasFormat(kind):
                parts = bytes(mime.data(kind).data()).decode("utf-8").split("\n")
                if parts and parts[0] == self.category:
                    return kind, parts
        return None

    def _drop_target(self, kind: str, parts: list[str], y: int
                     ) -> tuple[str | None, int] | None:
        """依游標 y（_inner 座標）算插入點

        Returns:
            (before, line_y)：before = 插在哪個項目前（None = 最後）、line_y = 提示線位置；
            無法放置時回 None
        """
        gap = self._inner_layout.spacing()
        if kind == MIME_CARD:
            group = next((g for g in self._groups if g.name == parts[1]), None)
            if group is None or len(parts) < 3:
                return None
            visible = [c for c in group.cards if c.isVisible()]
            if not visible:
                return None
            for c in visible:
                geo = c.geometry()
                if y < geo.center().y():
                    return c.skill_id, geo.top() - gap // 2 - 1
            # 放在最後一張顯示中卡片之後 → 插到它在完整清單裡的下一張前面
            last = visible[-1]
            idx = group.cards.index(last)
            nxt = group.cards[idx + 1].skill_id if idx + 1 < len(group.cards) else None
            return nxt, last.geometry().bottom() + gap // 2
        # 分組：以標題中線判斷；落在某分組的卡片區 → 插到下一個分組前
        shown = [g for g in self._groups if g.header.isVisible()]
        if not shown:
            return None
        for g in shown:
            geo = g.header.geometry()
            if y < geo.center().y():
                return g.name, geo.top() - gap // 2 - 1
        last = shown[-1]
        bottom = last.header.geometry().bottom()
        for c in last.cards:
            if c.isVisible():
                bottom = max(bottom, c.geometry().bottom())
        idx = self._groups.index(last)
        nxt = self._groups[idx + 1].name if idx + 1 < len(self._groups) else None
        return nxt, bottom + gap // 2

    def _on_drag_move(self, e):
        parsed = self._parse_drag(e.mimeData())
        if parsed is None:
            e.ignore()
            self._end_drag_feedback()
            return
        y = int(e.position().y())
        target = self._drop_target(*parsed, y)
        if target is None:
            e.ignore()
            self._drop_line.hide()
            return
        e.setDropAction(Qt.DropAction.MoveAction)
        e.accept()
        # 插在第一個項目前時線會落到負座標（看不見）→ 夾在內容頂端
        line_y = max(0, target[1])
        self._drop_line.setGeometry(0, line_y, self._inner.width() - T.S_XS, 2)
        self._drop_line.show()
        self._drop_line.raise_()
        self._update_auto_scroll(y)

    def _on_drop(self, e):
        parsed = self._parse_drag(e.mimeData())
        target = None if parsed is None else self._drop_target(
            *parsed, int(e.position().y()))
        self._end_drag_feedback()
        if parsed is None or target is None:
            e.ignore()
            return
        kind, parts = parsed
        before, _ = target
        e.setDropAction(Qt.DropAction.MoveAction)
        e.accept()
        if kind == MIME_CARD:
            fn = getattr(self.app, "move_skill_card", None)
            if callable(fn):
                fn(self.category, parts[1], parts[2], before)
        else:
            fn = getattr(self.app, "move_skill_group", None)
            if callable(fn):
                fn(self.category, parts[1], before)
        self.relayout_from_app()

    def _end_drag_feedback(self):
        self._drop_line.hide()
        self._auto_scroll_dir = 0
        self._auto_scroll_timer.stop()

    def _update_auto_scroll(self, y: int):
        """游標靠近捲動區上下緣時持續捲動（拖曳中游標停住也會繼續）"""
        vp = self._scroll.viewport()
        vy = self._inner.mapTo(vp, QPoint(0, y)).y()
        if vy < _AUTO_SCROLL_EDGE:
            self._auto_scroll_dir = -1
        elif vy > vp.height() - _AUTO_SCROLL_EDGE:
            self._auto_scroll_dir = 1
        else:
            self._auto_scroll_dir = 0
        if self._auto_scroll_dir and not self._auto_scroll_timer.isActive():
            self._auto_scroll_timer.start()
        elif not self._auto_scroll_dir:
            self._auto_scroll_timer.stop()

    def _auto_scroll_tick(self):
        if not self._auto_scroll_dir:
            self._auto_scroll_timer.stop()
            return
        bar = self._scroll.verticalScrollBar()
        bar.setValue(bar.value() + self._auto_scroll_dir * _AUTO_SCROLL_STEP)

    def relayout_from_app(self):
        """依 app.get_skill_sections 的最新順序就地重排分組 / 卡片（不重建 widget）"""
        fn = getattr(self.app, "get_skill_sections", None)
        if not callable(fn):
            return
        sections = fn(self.category)
        by_name = {g.name: g for g in self._groups}
        names = [sub for sub, _ in sections if sub in by_name]
        listed = set(names)
        groups = [by_name[n] for n in names] + [
            g for g in self._groups if g.name not in listed]
        ids_by_group = dict(sections)
        for g in groups:
            order = {sid: i for i, sid in enumerate(ids_by_group.get(g.name, []))}
            g.cards.sort(key=lambda c, o=order: o.get(c.skill_id, len(o)))
        self._groups = groups
        v = self._inner_layout
        widgets = [w for g in groups for w in (g.header, *g.cards)]
        for w in widgets:
            v.removeWidget(w)
        for i, w in enumerate(widgets):
            v.insertWidget(i, w)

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
