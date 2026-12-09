"""
練等地圖挑選器 — V2（怪物圖卡片網格）

取代原本 160 多項的純文字下拉。每張卡片用**該圖怪物的圖示**辨識地圖（地圖本身沒有
縮圖可用：來源資料只有地圖名、沒有 map id，所以拿不到小地圖圖），再標上等級、怪物數
與可計價掉落數。支援搜尋（地圖名／區域／怪物名）、區域篩選、顯示全部地圖。

點選 → 橘框高亮；雙擊或「確認」→ 選定。

選定結果：dlg.exec() 回 Accepted 後讀 dlg.selected_map()。
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea,
    QFrame, QLineEdit, QCheckBox,
)
from PySide6.QtCore import Qt, QRect, QRectF, QTimer
from PySide6.QtGui import QFont, QFontMetrics, QPainter, QColor, QPen

from src.domain import training_maps
from src.ui_v2.theme_v2 import V2Theme as T
from src.ui_v2.components import ArrowComboBox
from src.ui_v2.dialogs.base_dialog_v2 import BaseDialogV2
from src.ui_v2.drop_icons import mob_icon
from src.ui_v2.flow_layout import FlowLayout
from src.ui_v2.lucide import lucide_pixmap

_CARD_W = 228
_CARD_H = 92
_ICON = 34                    # 怪物圖示邊長
_MAX_ICONS = 3                # 一張卡最多畫幾隻怪
_RENDER_LIMIT = 150           # 一次最多畫幾張卡（全部地圖有 688 張，全畫會卡）
_ALL_REGIONS = "全部區域"


class _MapCard(QFrame):
    """單張地圖卡片：怪物圖示列 + 地圖名 + 等級 + 怪物／掉落數

    全自繪、不放子 widget，整張卡任意位置都可點（與 window_picker 的卡片同作法）。
    """

    def __init__(self, map_name: str, mobs: list[dict], drop_count: int,
                 on_select, on_confirm):
        super().__init__()
        self.map_name = map_name
        self._selected = False
        self._on_select = on_select
        self._on_confirm = on_confirm
        self.setFixedSize(_CARD_W, _CARD_H)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        # 怪物圖示：取等級最高的幾隻（最有代表性），沒圖的退回 lucide
        top_mobs = sorted(mobs, key=lambda m: -m["level"])[:_MAX_ICONS]
        self._pixmaps = []
        for mob in top_mobs:
            pix = mob_icon(mob["icon"], _ICON)
            self._pixmaps.append(pix if pix is not None
                                 else lucide_pixmap("skull", T.TEXT_MUTED, _ICON))

        level = training_maps.map_level(map_name)
        self._level_text = f"Lv{level}"
        self._meta_text = f"{len(mobs)} 隻怪 · {drop_count} 種掉落"

        # 地圖名可能是三段式（新葉城：馬萊尼西亞島：高地）。最上層區域本來就是這裡的
        # 篩選維度，留著只會把真正用來辨識的後兩段擠掉，所以三段以上只顯示後兩段；
        # 還是放不下就從左邊截（ElideLeft），保住最後一段的地圖名。
        parts = [p for p in map_name.split("：") if p]
        label = " · ".join(parts[-2:] if len(parts) > 2 else parts)
        fm = QFontMetrics(QFont(T.FONT_FAMILY, 11, QFont.Weight.Bold))
        self._title = fm.elidedText(label, Qt.TextElideMode.ElideLeft,
                                    _CARD_W - 20)
        self.setToolTip(
            f"{map_name}\n{self._level_text}｜"
            + "、".join(f"{m['name']}(Lv{m['level']})" for m in top_mobs)
        )

    def set_selected(self, value: bool):
        self._selected = value
        self.update()

    def paintEvent(self, e):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        p.setPen(QPen(QColor(T.ORANGE if self._selected else T.BORDER), 1))
        p.setBrush(QColor(T.BG_HOVER if self._selected else T.BG_ELEVATED))
        p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1),
                          T.R_MD, T.R_MD)

        # 怪物圖示列（左上）
        x = 10
        for pix in self._pixmaps:
            if pix is None or pix.isNull():
                continue
            ratio = pix.devicePixelRatio() or 1.0
            w, h = pix.width() / ratio, pix.height() / ratio
            p.drawPixmap(int(x + (_ICON - w) / 2), int(8 + (_ICON - h) / 2), pix)
            x += _ICON + 2

        # 等級（右上，橘字）
        p.setPen(QColor(T.ORANGE))
        p.setFont(QFont(T.FONT_FAMILY, 11, QFont.Weight.Bold))
        p.drawText(QRect(_CARD_W - 68, 8, 58, _ICON),
                   int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                   self._level_text)

        # 地圖名
        p.setPen(QColor(T.TEXT_HI))
        p.setFont(QFont(T.FONT_FAMILY, 11, QFont.Weight.Bold))
        p.drawText(QRect(10, 8 + _ICON + 2, _CARD_W - 20, 20),
                   int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                   self._title)

        # 怪物／掉落數
        p.setPen(QColor(T.TEXT_DIM))
        p.setFont(QFont(T.FONT_FAMILY, 9))
        p.drawText(QRect(10, 8 + _ICON + 22, _CARD_W - 20, 16),
                   int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                   self._meta_text)
        p.end()

    def mousePressEvent(self, e):  # noqa: N802
        self._on_select(self)
        super().mousePressEvent(e)

    def mouseDoubleClickEvent(self, e):  # noqa: N802
        self._on_select(self)
        self._on_confirm()


class MapPickerDialogV2(BaseDialogV2):
    """練等地圖挑選器（怪物圖卡片網格）"""

    def __init__(self, parent=None, initial_map: str = ""):
        super().__init__(parent, title="選擇練等地圖", width=780, height=620)
        # 卡片要整片可點：半透明視窗在 alpha=0 區會發生點擊穿透（見 window_picker）
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.setStyleSheet(f"QDialog {{ background: {T.BG_SURFACE}; }}")

        self._cards: list[_MapCard] = []
        self._selected_map: str = ""
        self._initial_map = initial_map or ""
        # 搜尋防抖：每個字都重建上百張卡片會頓
        self._filter_timer = QTimer(self)
        self._filter_timer.setSingleShot(True)
        self._filter_timer.setInterval(180)
        self._filter_timer.timeout.connect(self._reload)

        self._build_body()
        self._build_footer()
        # 已有選擇時，預設把「顯示全部」打開才找得到非 featured 的圖
        if self._initial_map and not self._is_featured(self._initial_map):
            self._all_cb.setChecked(True)
        self._reload()

    # ── 主內容 ──
    def _build_body(self):
        body = self.body_layout()

        # 篩選列：搜尋 + 區域 + 顯示全部
        bar = QHBoxLayout()
        bar.setSpacing(T.S_SM)

        self._search = QLineEdit()
        self._search.setPlaceholderText("搜尋地圖、區域或怪物名…")
        self._search.setFixedHeight(28)
        self._search.setStyleSheet(
            f"QLineEdit {{ color: {T.TEXT_HI}; background: {T.BG_INPUT};"
            f" border: 1px solid {T.BORDER}; border-radius: {T.R_SM}px;"
            f" padding: 0 10px; font-size: 12px; }}"
            f"QLineEdit:focus {{ border-color: {T.ORANGE}; }}"
        )
        self._search.textChanged.connect(lambda _: self._filter_timer.start())
        bar.addWidget(self._search, 1)

        self._region_combo = ArrowComboBox()
        self._region_combo.setFixedHeight(28)
        self._region_combo.setMinimumWidth(130)
        self._region_combo.setStyleSheet(
            T.combo_qss(bg=T.BG_INPUT, border=T.BORDER, padding="0 8px")
        )
        self._region_combo.currentIndexChanged.connect(lambda _: self._reload())
        bar.addWidget(self._region_combo)

        self._all_cb = QCheckBox("顯示全部地圖")
        self._all_cb.setCursor(Qt.CursorShape.PointingHandCursor)
        self._all_cb.setToolTip(
            "預設只列 Lv70 以上、非王圖／隱藏圖的練功圖；勾選後連低等圖一起列")
        self._all_cb.setStyleSheet(
            f"QCheckBox {{ color: {T.TEXT}; background: transparent;"
            f" font-size: 12px; spacing: 4px; }}"
        )
        self._all_cb.stateChanged.connect(lambda _: self._refill_regions_and_reload())
        bar.addWidget(self._all_cb)
        body.addLayout(bar)

        self._hint = QLabel("")
        self._hint.setStyleSheet(
            f"color: {T.TEXT_DIM}; background: transparent; font-size: 11px;")
        body.addWidget(self._hint)

        # 捲動區 + 卡片流式排列
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setStyleSheet(
            f"QScrollArea {{ background: {T.BG_INPUT}; border: 1px solid {T.BORDER};"
            f" border-radius: {T.R_SM}px; }}"
        )
        self._grid_host = QWidget()
        self._grid_host.setStyleSheet("background: transparent;")
        self._grid = FlowLayout(self._grid_host, margin=10, h_spacing=10, v_spacing=10)
        self._scroll.setWidget(self._grid_host)
        body.addWidget(self._scroll, 1)

        self._refill_regions()

    def _build_footer(self):
        footer = self.footer_layout()
        cancel = QPushButton("取消")
        cancel.setFixedHeight(30)
        cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel.setStyleSheet(
            f"QPushButton {{ background: transparent; color: {T.TEXT_DIM};"
            f" border: 1px solid {T.BORDER}; border-radius: {T.R_SM}px;"
            f" padding: 0 16px; font-size: 12px; }}"
            f"QPushButton:hover {{ color: {T.TEXT_HI}; border-color: {T.BORDER_HOVER}; }}"
        )
        cancel.clicked.connect(self.reject)

        self._confirm_btn = QPushButton("帶出掉落")
        self._confirm_btn.setFixedHeight(30)
        self._confirm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._confirm_btn.setEnabled(False)
        self._confirm_btn.setStyleSheet(
            T.primary_button_qss(padding="0 18px", weight=700)
            + f"QPushButton:disabled {{ background: {T.BG_ELEVATED}; color: {T.TEXT_DIM}; }}"
        )
        self._confirm_btn.clicked.connect(self._confirm)

        footer.addWidget(cancel)
        footer.addWidget(self._confirm_btn)

    # ── 篩選 ──
    @staticmethod
    def _is_featured(map_name: str) -> bool:
        return map_name in training_maps.map_names()

    def _featured_only(self) -> bool:
        return not self._all_cb.isChecked()

    def _refill_regions(self):
        """重填區域下拉（featured 與全部的區域集合不同）"""
        combo = self._region_combo
        previous = combo.currentData() if combo.count() else None
        combo.blockSignals(True)
        combo.clear()
        combo.addItem(_ALL_REGIONS, None)
        for region in training_maps.regions(featured_only=self._featured_only()):
            combo.addItem(region, region)
        if previous:
            idx = combo.findData(previous)
            combo.setCurrentIndex(idx if idx >= 0 else 0)
        combo.blockSignals(False)

    def _refill_regions_and_reload(self):
        self._refill_regions()
        self._reload()

    def _matches(self, map_name: str, mobs: list[dict], keyword: str) -> bool:
        if not keyword:
            return True
        if keyword in map_name.lower():
            return True
        return any(keyword in mob["name"].lower() for mob in mobs)

    def _reload(self):
        for card in self._cards:
            card.setParent(None)
            card.deleteLater()
        self._cards = []
        self._selected_map = ""
        self._confirm_btn.setEnabled(False)

        keyword = self._search.text().strip().lower()
        region = self._region_combo.currentData()
        names = training_maps.map_names(featured_only=self._featured_only(),
                                        region=region)

        matched: list[tuple[str, list[dict], int]] = []
        for name in names:
            mobs = training_maps.mobs_for(name)
            if self._matches(name, mobs, keyword):
                matched.append((name, mobs, len(training_maps.drops_for(name))))

        # 等級高的排前面（練功通常往上找），超過上限就截斷並提示
        matched.sort(key=lambda row: (-training_maps.map_level(row[0]), row[0]))
        shown = matched[:_RENDER_LIMIT]

        for name, mobs, drop_count in shown:
            card = _MapCard(name, mobs, drop_count,
                            self._select_card, self._confirm)
            self._grid.addWidget(card)
            self._cards.append(card)
            if name == self._initial_map:
                self._select_card(card)

        if not matched:
            self._hint.setText("找不到符合的地圖 —— 換個關鍵字，或勾「顯示全部地圖」")
        elif len(matched) > len(shown):
            self._hint.setText(
                f"符合 {len(matched)} 張，先顯示等級最高的 {len(shown)} 張"
                f"（用搜尋或區域縮小範圍）")
        else:
            self._hint.setText(f"共 {len(matched)} 張，依等級由高到低")

    def _select_card(self, card: _MapCard):
        for c in self._cards:
            c.set_selected(c is card)
        self._selected_map = card.map_name
        self._confirm_btn.setEnabled(True)

    def _confirm(self):
        if self._selected_map:
            self.accept()

    # ── 結果 ──
    def selected_map(self) -> str:
        return self._selected_map
