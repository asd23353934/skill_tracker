"""
藥水挑選器 — V2（圖示卡片網格 + CP 值排名）

取代原本每個分區各一個純文字下拉。每張卡片標圖示、售價、回復量，以及 CP 值
（每 1 元回復多少點），**預設依回復量由大到小排** —— 練功看的是「一瓶補多少」，
補得少的再便宜也不會用。

**傷害門檻**：CP 值單獨看會騙人 —— 蘋果 CP 很高，但回 30 點，Lv70 的怪一下
打掉好幾百，根本沒人會吃。所以預設只列用得上的：一瓶至少要補回一下的傷害。

傷害值哪裡來，有優先序：
1. 收入側已經選了練功地圖 → 用**那張圖怪物的實際傷害中位數**，最準。
2. 否則用等級中位數。這個值在高等會失真 —— Lv120~150 同時住著忘卻的守護隊長
   （645）和幽靈船／新加坡那票低傷害怪（85~220），中位數被拉到兩者之間，
   誰都不像。所以能用地圖就用地圖，等級只是沒地圖時的退路。

門檻可以整個關掉，等級也可以自己改（改了就不再跟著地圖走）。

刻意**不標示「CP 值最高」** —— 那個標籤會把蘋果這種便宜但沒用的東西推到台面上。
CP 仍然顯示在卡片上供參考，只是不下結論。

可複選：練功通常同時帶兩三種水，一次勾完比開三次對話框快。

百分比回復的藥水（超級藥水回 100%）沒有固定 CP —— 實際回多少看角色最大 HP，
卡片上標「依上限」而不是硬算一個會騙人的數字，排序時擺最前面（回滿勝過任何固定值）。

選定結果：dlg.exec() 回 Accepted 後讀 dlg.selected_names()。
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea,
    QFrame, QLineEdit, QCheckBox, QSpinBox,
)
from PySide6.QtCore import Qt, QRect, QRectF, QTimer
from PySide6.QtGui import QFont, QFontMetrics, QPainter, QColor, QPen

from src.domain import potions, training_maps
from src.ui_v2.theme_v2 import V2Theme as T
from src.ui_v2.components import ArrowComboBox
from src.ui_v2.dialogs.base_dialog_v2 import BaseDialogV2
from src.ui_v2.drop_icons import potion_icon
from src.ui_v2.flow_layout import FlowLayout

_CARD_W = 236
_CARD_H = 84
_ICON = 30

_ALL_KINDS = "全部分類"

# 排序方式：顯示名 → (排序鍵, 由大到小)
SORT_RECOVER = "回復量大→小"
SORT_CP = "CP 值高→低"
SORT_PRICE = "售價低→高"
_SORTS = (SORT_RECOVER, SORT_CP, SORT_PRICE)

DEFAULT_LEVEL = 70          # 沒有線索時的預設練功等級
MIN_LEVEL, MAX_LEVEL = 1, 200

_KIND_ACCENT = {
    potions.KIND_HP: T.RED,
    potions.KIND_MP: T.BLUE,
    potions.KIND_BOTH: T.PURPLE,
}




def _fmt(value: int) -> str:
    return f"{int(value):,}"


class _PotionCard(QFrame):
    """單張藥水卡：圖示 + 名稱 + 售價 + 回復量 + CP 值

    全自繪、不放子 widget，整張卡任意位置都可點（與地圖挑選器同作法）。
    """

    def __init__(self, name: str, data: dict, cp: float | None, on_toggle):
        super().__init__()
        self.potion_name = name
        self.data = data
        self.cp = cp
        self._on_toggle = on_toggle
        self._checked = False
        self.setFixedSize(_CARD_W, _CARD_H)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._accent = _KIND_ACCENT.get(data["kind"], T.TEXT)
        self._icon = potion_icon(data["id"], _ICON)

        fm = QFontMetrics(QFont(T.FONT_FAMILY, 11, QFont.Weight.Bold))
        self._title = fm.elidedText(name, Qt.TextElideMode.ElideRight,
                                    _CARD_W - _ICON - 30)
        self._price_text = _fmt(data["price"]) + " 元"
        self._recover_text = self._build_recover()
        # 增益的效果字串可以很長（物攻+20・魔攻+20・物防+20・20 分），
        # 不截的話會在卡片邊緣被切半個字。完整內容在 tooltip 裡。
        self._recover_line = QFontMetrics(QFont(T.FONT_FAMILY, 10)).elidedText(
            self._recover_text, Qt.TextElideMode.ElideRight,
            _CARD_W - _ICON - 30)
        # 估算售價算出來的 CP 標 ~，別讓它看起來跟查證過的一樣可信
        if cp is None:
            self._cp_text = "依上限" if potions.is_percent(name) else "售價未知"
        else:
            # 玩家市場價算出來的 CP 標 ~，它會隨行情過時
            prefix = "~" if data["market"] else ""
            self._cp_text = f"{prefix}{cp:.2f}/元"
        self.setToolTip(self._build_tooltip())

    def _build_recover(self) -> str:
        d = self.data
        parts = []
        if d["hp"]:
            parts.append(f"HP+{_fmt(d['hp'])}")
        if d["mp"]:
            parts.append(f"MP+{_fmt(d['mp'])}")
        if d["hp_pct"]:
            parts.append(f"HP+{d['hp_pct']}%")
        if d["mp_pct"]:
            parts.append(f"MP+{d['mp_pct']}%")
        return " ".join(parts) or "—"

    def _build_tooltip(self) -> str:
        d = self.data
        lines = [f"{self.potion_name}（{potions.KIND_LABELS.get(d['kind'], '')}）",
                 f"售價 {_fmt(d['price'])} 元｜{self._recover_text}"]
        if self.cp is not None:
            lines.append(f"CP 值 {self.cp:.3f}（每 1 元補的點數，越高越划算）")
        else:
            lines.append("百分比回復，實際回多少看角色最大值，無固定 CP 值")
        if d["market"]:
            lines.append("NPC 不販售，此價取自玩家市場，可能已過時")
        else:
            lines.append("藥水店售價（取最便宜那間店）")
        if d["note"]:
            lines.append(d["note"])
        return "\n".join(lines)

    def set_checked(self, value: bool):
        self._checked = value
        self.update()

    def is_checked(self) -> bool:
        return self._checked

    def mousePressEvent(self, e):  # noqa: N802
        self._checked = not self._checked
        self.update()
        self._on_toggle(self)

    def paintEvent(self, e):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)

        bg = T.alpha(self._accent, 0.14) if self._checked else T.BG_ELEVATED
        p.setBrush(QColor(bg))
        border = self._accent if self._checked else T.BORDER
        p.setPen(QPen(QColor(border), 2 if self._checked else 1))
        p.drawRoundedRect(rect, T.R_MD, T.R_MD)

        x = 10
        if self._icon is not None:
            p.drawPixmap(x, (_CARD_H - _ICON) // 2, self._icon)
        x += _ICON + 8

        # 名稱
        p.setPen(QColor(T.TEXT_HI))
        p.setFont(QFont(T.FONT_FAMILY, 11, QFont.Weight.Bold))
        p.drawText(QRect(x, 10, _CARD_W - x - 10, 18), 0, self._title)

        # 回復量
        p.setPen(QColor(T.TEXT))
        p.setFont(QFont(T.FONT_FAMILY, 10))
        p.drawText(QRect(x, 30, _CARD_W - x - 10, 16), 0, self._recover_line)

        # 售價 + CP
        p.setPen(QColor(T.TEXT_DIM))
        p.setFont(QFont(T.FONT_FAMILY, 10))
        p.drawText(QRect(x, 48, 90, 16), 0, self._price_text)
        p.setPen(QColor(self._accent))
        p.setFont(QFont(T.FONT_FAMILY, 10, QFont.Weight.Bold))
        p.drawText(QRect(x + 88, 48, _CARD_W - x - 98, 16), 0, self._cp_text)

        p.end()


class PotionPickerDialogV2(BaseDialogV2):
    """藥水挑選器（圖示卡片 + CP 值排名，可複選）"""

    def __init__(self, parent=None, kind: str | None = None,
                 prices: dict[str, int] | None = None,
                 level: int = DEFAULT_LEVEL, map_name: str = ""):
        """
        Args:
            parent: 父視窗
            kind: 預設分類（potions.KIND_HP / KIND_MP / KIND_BOTH），None = 全部
            prices: {藥水名: 使用者記住的售價}，覆蓋資料檔的預設價。
                    CP 值照這個算 —— 他自己填過的價比估算可靠。
            level: 練功等級，決定濾掉哪些回復量太小的藥水
            map_name: 收入側選定的練功地圖。有給就用該圖的實際怪物傷害當門檻，
                      比等級中位數準；使用者動了等級就改用等級
        """
        super().__init__(parent, title="選擇藥水", width=800, height=620)
        # 卡片要整片可點：半透明視窗在 alpha=0 區會發生點擊穿透
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.setStyleSheet(f"QDialog {{ background: {T.BG_SURFACE}; }}")

        self._cards: list[_PotionCard] = []
        self._picked: list[str] = []
        self._initial_kind = kind
        self._prices = dict(prices or {})
        self._map_name = map_name or ""
        self._map_damage = (training_maps.damage_at_map(self._map_name)
                            if self._map_name else 0)
        if self._map_damage:
            level = training_maps.map_level(self._map_name) or level
        self._level = max(MIN_LEVEL, min(MAX_LEVEL, int(level or DEFAULT_LEVEL)))

        self._filter_timer = QTimer(self)
        self._filter_timer.setSingleShot(True)
        self._filter_timer.setInterval(180)
        self._filter_timer.timeout.connect(self._reload)

        self._build_body()
        self._build_footer()
        self._reload()

    # ── 主內容 ──
    def _build_body(self):
        body = self.body_layout()

        bar = QHBoxLayout()
        bar.setSpacing(T.S_SM)

        self._search = QLineEdit()
        self._search.setPlaceholderText("搜尋藥水名…")
        self._search.setFixedHeight(28)
        self._search.setStyleSheet(
            f"QLineEdit {{ color: {T.TEXT_HI}; background: {T.BG_INPUT};"
            f" border: 1px solid {T.BORDER}; border-radius: {T.R_SM}px;"
            f" padding: 0 10px; font-size: 12px; }}"
            f"QLineEdit:focus {{ border-color: {T.ORANGE}; }}"
        )
        self._search.textChanged.connect(lambda _: self._filter_timer.start())
        bar.addWidget(self._search, 1)

        combo_qss = T.combo_qss(bg=T.BG_INPUT, border=T.BORDER, padding="0 8px")

        self._kind_combo = ArrowComboBox()
        self._kind_combo.setFixedHeight(28)
        self._kind_combo.setMinimumWidth(120)
        self._kind_combo.setStyleSheet(combo_qss)
        self._kind_combo.addItem(_ALL_KINDS, None)
        for k in potions.KIND_ORDER:
            self._kind_combo.addItem(potions.KIND_LABELS[k], k)
        if self._initial_kind in potions.KIND_ORDER:
            self._kind_combo.setCurrentIndex(
                potions.KIND_ORDER.index(self._initial_kind) + 1)
        self._kind_combo.currentIndexChanged.connect(lambda _: self._reload())
        bar.addWidget(self._kind_combo)

        self._sort_combo = ArrowComboBox()
        self._sort_combo.setFixedHeight(28)
        self._sort_combo.setMinimumWidth(130)
        self._sort_combo.setStyleSheet(combo_qss)
        for label in _SORTS:
            self._sort_combo.addItem(label, label)
        self._sort_combo.currentIndexChanged.connect(lambda _: self._reload())
        bar.addWidget(self._sort_combo)

        body.addLayout(bar)

        # 第二列：練功等級 + 只顯示用得上的
        gate = QHBoxLayout()
        gate.setSpacing(T.S_SM)
        gate.addWidget(T.make_label("練功等級", T.FONT_CAPTION))

        self._level_spin = QSpinBox()
        self._level_spin.setRange(MIN_LEVEL, MAX_LEVEL)
        self._level_spin.setValue(self._level)
        self._level_spin.setFixedHeight(26)
        self._level_spin.setFixedWidth(72)
        self._level_spin.setStyleSheet(
            f"QSpinBox {{ color: {T.TEXT_HI}; background: {T.BG_INPUT};"
            f" border: 1px solid {T.BORDER}; border-radius: {T.R_SM}px;"
            f" padding: 0 6px; font-size: 12px; }}"
            f"QSpinBox:focus {{ border-color: {T.ORANGE}; }}"
        )
        self._level_spin.valueChanged.connect(self._on_level_changed)
        gate.addWidget(self._level_spin)

        self._gate_cb = QCheckBox("只顯示這個等級用得上的")
        self._gate_cb.setChecked(True)
        self._gate_cb.setStyleSheet(
            f"QCheckBox {{ color: {T.TEXT}; font-size: 12px; }}")
        self._gate_cb.toggled.connect(lambda _: self._reload())
        gate.addWidget(self._gate_cb)

        self._gate_hint = QLabel("")
        self._gate_hint.setStyleSheet(f"color: {T.TEXT_DIM}; font-size: 11px;")
        gate.addWidget(self._gate_hint)
        gate.addStretch()
        body.addLayout(gate)

        self._hint = QLabel("")
        self._hint.setStyleSheet(f"color: {T.TEXT_DIM}; font-size: 11px;")
        body.addWidget(self._hint)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; }")
        self._grid_host = QWidget()
        self._grid_host.setStyleSheet("background: transparent;")
        self._grid = FlowLayout(self._grid_host, margin=0,
                                h_spacing=T.S_SM, v_spacing=T.S_SM)
        scroll.setWidget(self._grid_host)
        body.addWidget(scroll, 1)

    def _build_footer(self):
        footer = self.footer_layout()
        cancel = QPushButton("取消")
        cancel.setFixedHeight(30)
        cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel.setStyleSheet(
            f"QPushButton {{ background: transparent; color: {T.TEXT_DIM};"
            f" border: 1px solid {T.BORDER}; border-radius: {T.R_SM}px;"
            f" padding: 0 16px; font-size: 12px; }}"
            f"QPushButton:hover {{ color: {T.TEXT_HI}; }}"
        )
        cancel.clicked.connect(self.reject)
        footer.addStretch()
        footer.addWidget(cancel)

        self._confirm_btn = QPushButton("加入")
        self._confirm_btn.setFixedHeight(30)
        self._confirm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._confirm_btn.setEnabled(False)
        self._confirm_btn.setStyleSheet(
            T.primary_button_qss(padding="0 18px", weight=700)
            + f"QPushButton:disabled {{ background: {T.BG_ELEVATED};"
              f" color: {T.TEXT_DIM}; }}"
        )
        self._confirm_btn.clicked.connect(self._confirm)
        footer.addWidget(self._confirm_btn)

    # ── 篩選與排序 ──
    def _price(self, name: str) -> int:
        """該款的有效售價：使用者記住的優先，否則用資料檔的"""
        return self._prices.get(name) or potions.price_of(name)

    def _current_kind(self) -> str | None:
        return self._kind_combo.currentData()

    def _damage(self) -> int:
        """一下被打掉多少血；0 ＝ 無資料（就不過濾）

        有選定地圖就用那張圖的實際值；使用者自己動過等級就改用等級中位數。
        """
        if self._map_damage:
            return self._map_damage
        return training_maps.typical_damage_at(self._level)

    def _on_level_changed(self, value: int):
        # 手動改等級＝不再跟著地圖走
        self._level = value
        self._map_damage = 0
        self._map_name = ""
        self._reload()

    def _visible_names(self) -> list[str]:
        kind = self._current_kind()
        keyword = self._search.text().strip()
        picked = potions.names(kind=kind)
        if keyword:
            picked = [n for n in picked if keyword in n]
        if self._gate_cb.isChecked():
            damage = self._damage()
            picked = [n for n in picked if potions.usable_at(n, damage)]
        return picked

    def _sorted(self, names: list[str]) -> list[str]:
        mode = self._sort_combo.currentData() or SORT_RECOVER
        if mode == SORT_PRICE:
            return sorted(names, key=lambda n: self._price(n) or 10 ** 9)
        if mode == SORT_CP:
            # 算得出 CP 的在前（由高到低），百分比回復與無售價的排最後
            def cp_key(n):
                value = potions.cp_value(n, self._prices.get(n))
                return (0, -value) if value is not None else (1, 0)
            return sorted(names, key=cp_key)
        # 預設：回復量大→小（百分比回復擺最前，回滿勝過任何固定值）
        wanted = set(names)
        return [n for n in potions.by_recovery() if n in wanted]

    def _reload(self):
        """重畫卡片。選過的要保留勾選狀態 —— 換分類找下一瓶時不該被清掉。"""
        checked = {c.potion_name for c in self._cards if c.is_checked()}
        checked |= set(self._picked)
        while self._grid.count():
            item = self._grid.takeAt(0)
            w = item.widget() if item else None
            if w:
                w.setParent(None)
                w.deleteLater()
        self._cards.clear()

        names = self._sorted(self._visible_names())
        if not names:
            self._hint.setText("找不到符合的藥水")
            self._picked = sorted(checked)
            self._refresh_gate_hint()
            self._refresh_confirm()
            return

        scored = [n for n in names
                  if potions.cp_value(n, self._prices.get(n)) is not None]

        for name in names:
            data = potions.info(name)
            if not data:
                continue
            if name in self._prices:        # 使用者填過的價優先
                data = dict(data, price=self._prices[name], market=False)
            card = _PotionCard(name, data,
                               potions.cp_value(name, self._prices.get(name)),
                               self._on_card_toggled)
            card.set_checked(name in checked)
            self._grid.addWidget(card)
            self._cards.append(card)

        self._picked = sorted(checked)
        self._update_hint(len(names), len(scored))
        self._refresh_confirm()

    def _update_hint(self, shown: int, scored: int):
        parts = [f"共 {shown} 款", "CP 值＝每 1 元回復的點數（~ 為估算售價）"]
        if scored < shown:
            parts.append(f"{shown - scored} 款無固定 CP（百分比回復或售價未知）")
        self._hint.setText("　·　".join(parts))
        self._refresh_gate_hint()

    def _refresh_gate_hint(self):
        """說明這個等級的門檻是多少，不然使用者不知道東西被濾去哪了"""
        damage = self._damage()
        if not self._gate_cb.isChecked():
            self._gate_hint.setText("（未過濾，完整清單）")
        elif damage <= 0:
            self._gate_hint.setText("（查無這個等級的怪物傷害，未過濾）")
        elif self._map_name:
            self._gate_hint.setText(
                f"{self._map_name.rpartition('：')[2]} 的怪一下約 {damage:,} 傷害，"
                f"濾掉補不滿一下的")
        else:
            self._gate_hint.setText(
                f"Lv{self._level} 的怪一下約 {damage:,} 傷害，濾掉補不滿一下的")

    # ── 選取 ──
    def _on_card_toggled(self, card: _PotionCard):
        name = card.potion_name
        if card.is_checked():
            if name not in self._picked:
                self._picked.append(name)
        elif name in self._picked:
            self._picked.remove(name)
        self._refresh_confirm()

    def _refresh_confirm(self):
        n = len(self._picked)
        self._confirm_btn.setEnabled(n > 0)
        self._confirm_btn.setText(f"加入 {n} 款" if n else "加入")

    def _confirm(self):
        if self._picked:
            self.accept()

    def level(self) -> int:
        """使用者在這個對話框裡設定的練功等級（供呼叫端記住）"""
        return self._level

    def selected_names(self) -> list[str]:
        """勾選的藥水名（依資料檔順序）"""
        return sorted(self._picked, key=lambda n: potions.names().index(n)
                      if potions.exists(n) else 10 ** 9)
