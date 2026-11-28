"""
技能倒數頁面 — V2

三欄：玩家 | BOSS | 道具
依 docs/DESIGN_V2.md

綁定契約
═══════════════════════════════════════════════════════════
建構參數：SkillPageV2(parent, app)

讀取：
- 元資料（唯讀，來自 config.json）：app.skill_manager.get_skills() / get_items()
- 狀態（當前 profile）：app.skill_permanent / skill_loop / skill_alert_enabled /
  skill_alert_seconds_overrides
- 冷卻 / 熱鍵：app.skill_manager.get_skill(id) 的 'cooldown' / 'hotkey'
- 圖片：app.skill_manager.qpixmaps_card.get(skill_id)

操作（於 SkillCardV2 內綁定 App 方法）：
- 冷卻 chip  → app.edit_cooldown / reset_cooldown
- 熱鍵 chip  → app.hotkey_manager.begin_capture / app.reset_hotkey
- 常 / 循    → app.update_skill_setting_exclusive
- 提        → app.update_alert_setting
- 提秒 pill  → app.edit_alert_seconds
- ⋮        → V2 SkillDetailDialogV2

頁首 chip（快速切換）→ 確認對話框 → app.toggle_all('permanent'|'loop'|'alert')
頁首搜尋框 / 「只看已設定」→ 各欄 SkillColumnV2.apply_filter(predicate)（不改持久折疊）
頁首按鍵橫軸 chip → 對應欄 reveal_card（暫時展開 + 捲動 + 高亮）

刷新時機：
- showEvent: 首次 rebuild 全頁
- profile 切換: profile_changed handler → 全頁 rebuild
- 單張卡片狀態變更: 只呼叫 refresh_card(skill_id)

執行緒安全：
- hotkey 觸發在 daemon thread；App / hotkey_manager 會透過 app.after(0, ...)
  排回主執行緒，V2 Card.refresh() 不應直接從 daemon thread 呼叫。
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QFrame, QLabel, QScrollArea,
    QLineEdit, QMessageBox,
)
from PySide6.QtCore import Qt, Signal

from src.ui_v2.theme_v2 import V2Theme as T
from src.ui_v2.components import (
    ArrowComboBox, clear_layout_widgets, icon_button, show_toast,
)
from src.ui_v2.pages.skill_column_v2 import SkillColumnV2
from src.ui_v2.pages.skill_card_v2 import SkillCardV2
from src.domain.job_groups import sort_sections


# 快速切換：key → (動作名稱, 開啟時是否會顯示倒數小窗)
_TOGGLE_LABELS = {
    "permanent": ("常駐", True),
    "loop":      ("循環", True),
    "alert":     ("提前提示", False),
}


class _HotkeyChip(QFrame):
    """按鍵橫軸上的可點擊 chip"""

    clicked = Signal()

    def mousePressEvent(self, e):  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
            e.accept()
            return
        super().mousePressEvent(e)


_CATEGORY_DEFS = [
    ("player", "玩家技能", "swords",        T.BLUE),
    ("boss",   "BOSS 技能", "skull",         T.RED),
    ("item",   "道具",     "flask-conical", T.GREEN),
]


class SkillPageV2(QWidget):
    def __init__(self, parent=None, app=None):
        super().__init__(parent)
        self.app = app
        self._columns: list[SkillColumnV2] = []
        self._registered_ids: set[str] = set()
        self._content_layout: QHBoxLayout | None = None
        self._built = False
        # 自註冊：AppCoreMixin.switch_profile 走 app.skill_page_v2.rebuild()
        if app is not None:
            app.skill_page_v2 = self
        self._build_shell()

    # --------------------------------------------------
    # 頁面骨架（只建一次；資料區隨 rebuild 重填）
    # --------------------------------------------------
    def _build_shell(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(T.S_2XL, T.S_SM, T.S_2XL, T.S_2XL)
        root.setSpacing(T.S_LG)

        bar = QHBoxLayout()
        bar.setSpacing(T.S_SM)
        bar.addWidget(T.make_label("技能倒數", T.FONT_SECTION))
        bar.addWidget(self._build_help_btn())
        bar.addSpacing(T.S_MD)
        bar.addWidget(self._build_profile_selector())
        bar.addSpacing(T.S_MD)
        bar.addWidget(self._build_search_box())
        bar.addWidget(self._build_only_configured_chip())
        bar.addStretch()
        bar.addWidget(self._build_hotkey_bar(), 0)
        bar.addSpacing(T.S_SM)
        bar.addWidget(T.make_label("快速切換", T.FONT_LABEL))
        for label, color, key in (
            ("常駐", T.YELLOW, "permanent"),
            ("循環", T.GREEN,  "loop"),
            ("提醒", T.ORANGE, "alert"),
        ):
            chip = self._toggle_chip(label, color)
            chip.clicked.connect(lambda _=False, k=key: self._on_toggle_all(k))
            bar.addWidget(chip)
        root.addLayout(bar)

        self._content_layout = QHBoxLayout()
        self._content_layout.setSpacing(T.S_MD)
        root.addLayout(self._content_layout, 1)

    # --------------------------------------------------
    # 搜尋 / 只看已設定
    # --------------------------------------------------
    def _build_search_box(self) -> QWidget:
        """搜尋框（依技能名稱即時篩選三欄）+ 清除鈕"""
        from src.ui_v2.lucide import lucide_pixmap
        wrap = QFrame()
        wrap.setObjectName("skill_search")
        wrap.setFixedHeight(30)
        wrap.setFixedWidth(180)
        wrap.setStyleSheet(
            f"QFrame#skill_search {{ background: {T.BG_INPUT};"
            f" border: 1px solid {T.BORDER}; border-radius: {T.R_SM}px; }}"
        )
        h = QHBoxLayout(wrap)
        h.setContentsMargins(8, 0, 4, 0)
        h.setSpacing(4)
        icon = QLabel()
        icon.setPixmap(lucide_pixmap("search", T.TEXT_DIM, 13, stroke=1.8))
        icon.setStyleSheet("background: transparent; border: none;")
        h.addWidget(icon)
        self._search = QLineEdit()
        self._search.setPlaceholderText("搜尋技能")
        self._search.setStyleSheet(
            f"QLineEdit {{ color: {T.TEXT_HI}; background: transparent;"
            f" border: none; font-size: 12px; }}"
        )
        self._search.textChanged.connect(lambda _t: self._apply_filters())
        h.addWidget(self._search, 1)
        self._search_clear = icon_button("x", "清除搜尋", size=20, icon_size=12)
        self._search_clear.clicked.connect(self._search.clear)
        self._search_clear.setVisible(False)
        h.addWidget(self._search_clear)
        return wrap

    def _build_only_configured_chip(self) -> QPushButton:
        """「只看已設定」切換 chip：只顯示有快捷鍵 / 常駐 / 循環的技能"""
        btn = QPushButton("只看已設定")
        btn.setCheckable(True)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFixedHeight(T.CHIP_H + 4)
        btn.setToolTip("只顯示已設快捷鍵、常駐或循環的技能")
        c = T.CYAN
        btn.setStyleSheet(
            f"QPushButton {{ color: {T.TEXT_DIM}; background: transparent;"
            f" border: 1px solid {T.BORDER_SOFT}; border-radius: {T.R_SM}px;"
            f" padding: 0 10px; font-size: 11px; font-weight: 700; }}"
            f"QPushButton:hover {{ border-color: {T.BORDER_HOVER}; color: {T.TEXT}; }}"
            f"QPushButton:checked {{ color: {c}; background: {T.alpha(c, 38)};"
            f" border-color: {T.alpha(c, 120)}; }}"
        )
        btn.toggled.connect(lambda _on: self._apply_filters())
        self._only_configured = btn
        return btn

    def _is_configured(self, sid: str) -> bool:
        """技能是否已設快捷鍵 / 常駐 / 循環（當前 profile）"""
        meta = self.app.skill_manager.get_skill(sid) or {}
        return bool(meta.get("hotkey")
                    or self.app.skill_permanent.get(sid, False)
                    or self.app.skill_loop.get(sid, False))

    def _current_predicate(self) -> Callable[[str], bool] | None:
        """依搜尋字串與「只看已設定」組合 predicate（AND）；都沒設回 None"""
        search = getattr(self, "_search", None)
        only = getattr(self, "_only_configured", None)
        query = search.text().strip().lower() if search is not None else ""
        only_on = bool(only is not None and only.isChecked())
        if not query and not only_on:
            return None
        sm = self.app.skill_manager

        def _pred(sid: str) -> bool:
            if query:
                name = ((sm.get_skill(sid) or {}).get("name") or "").lower()
                if query not in name:
                    return False
            return not only_on or self._is_configured(sid)
        return _pred

    def _apply_filters(self):
        """把目前的搜尋 / 篩選套到三欄"""
        search = getattr(self, "_search", None)
        if search is not None:
            self._search_clear.setVisible(bool(search.text()))
        if self.app is None or getattr(self.app, "skill_manager", None) is None:
            return
        pred = self._current_predicate()
        for col in self._columns:
            col.apply_filter(pred)

    def _clear_filters(self):
        """清掉搜尋與「只看已設定」（只重算一次）"""
        for w in (self._search, self._only_configured):
            w.blockSignals(True)
        self._search.clear()
        self._only_configured.setChecked(False)
        for w in (self._search, self._only_configured):
            w.blockSignals(False)
        self._apply_filters()

    def jump_to_skill(self, sid: str):
        """按鍵橫軸 chip 點擊：必要時清除篩選，再請所屬欄位暫時展開 + 捲動 + 高亮"""
        pred = self._current_predicate()
        if pred is not None and not pred(sid):
            self._clear_filters()
            name = (self.app.skill_manager.get_skill(sid) or {}).get("name", sid)
            show_toast(self.app, f"已清除篩選以顯示「{name}」", "info")
        for col in self._columns:
            if col.has_card(sid):
                col.reveal_card(sid)
                return

    def _build_profile_selector(self) -> QWidget:
        """ProfileSelector — combo + 管理小按鈕，水平包裝為一個 QWidget"""
        combo = ArrowComboBox()
        combo.setFixedHeight(30)
        combo.setMinimumWidth(140)
        combo.setStyleSheet(T.combo_qss())
        self._profile_combo = combo
        if self.app is not None and hasattr(self.app, "config_manager"):
            cm = self.app.config_manager
            combo.blockSignals(True)
            combo.addItems(cm.list_profiles())
            current = cm.get_current_profile()
            if current:
                combo.setCurrentText(current)
            combo.blockSignals(False)
            combo.currentTextChanged.connect(
                lambda name: self.app.switch_profile(name)
            )

        # ── 管理按鈕（齒輪 icon → ProfileManagerDialogV2） ──
        from src.ui_v2.lucide import lucide_pixmap
        from PySide6.QtGui import QIcon
        from PySide6.QtCore import QSize as _QSize
        manage_btn = QPushButton()
        manage_btn.setIcon(QIcon(lucide_pixmap("settings", T.TEXT_DIM, 14, stroke=1.6)))
        manage_btn.setIconSize(_QSize(14, 14))
        manage_btn.setFixedSize(28, 28)
        manage_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        manage_btn.setToolTip("配置管理")
        manage_btn.setStyleSheet(
            f"QPushButton {{ background: transparent;"
            f" border: 1px solid {T.BORDER_SOFT};"
            f" border-radius: {T.R_SM}px; padding: 0; }}"
            f"QPushButton:hover {{ background: {T.BG_HOVER};"
            f" border-color: {T.BORDER_HOVER}; }}"
        )
        manage_btn.clicked.connect(self._open_profile_manager)

        wrap = QWidget()
        h = QHBoxLayout(wrap)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(T.S_XS)
        h.addWidget(combo)
        h.addWidget(manage_btn)
        return wrap

    # --------------------------------------------------
    # 頁首「!」使用說明
    # --------------------------------------------------
    def _build_help_btn(self) -> QPushButton:
        """頁首 info 鈕 → 開「技能倒數使用說明」"""
        from src.ui_v2.lucide import lucide_icon
        from PySide6.QtCore import QSize
        btn = QPushButton()
        btn.setIcon(lucide_icon("info", T.ORANGE, 16, stroke=1.8))
        btn.setIconSize(QSize(16, 16))
        btn.setFixedSize(26, 26)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setToolTip("技能倒數說明")
        btn.setStyleSheet(
            "QPushButton { background: transparent; border: none; padding: 0; }"
            f"QPushButton:hover {{ background: {T.BG_HOVER}; border-radius: {T.R_SM}px; }}"
        )
        btn.clicked.connect(self._show_help)
        return btn

    def _show_help(self):
        """開技能倒數使用說明（非 modal）"""
        from src.ui_v2.dialogs.base_dialog_v2 import BaseDialogV2
        dlg = BaseDialogV2(self.window(), title="技能倒數 — 使用說明",
                           width=480, height=460)
        body = dlg.body_layout()
        items = [
            ("點卡片上的技能圖示", "直接開始一次倒數（等同按快捷鍵），不用進遊戲也能試小窗與語音；倒數中再點可關閉（常駐／循環則改為重新計時）。"),
            ("分組", "點分組標題可展開／收合，狀態會記在目前配置。"),
            ("搜尋／只看已設定", "頁首搜尋框依技能名稱篩選；「只看已設定」只顯示已設快捷鍵、常駐或循環的技能。"),
            ("按鍵橫軸", "頁首右側列出已設的快捷鍵，點一下會跳到該技能卡片。"),
            ("快速切換", "一次切換「全部技能」（含 BOSS、道具）的常駐／循環／提醒，執行前會先確認。"),
            ("常駐", "技能視窗固定顯示不關閉，按快捷鍵重新計時。"),
            ("循環", "倒數歸零後自動重新開始倒數。"),
            ("提前提示", "剩 N 秒時邊框閃爍並語音／音效提醒（秒數在技能詳細設定調整）。"),
            ("快捷鍵", "在技能詳細設定按一個鍵，遊戲中按該鍵即觸發倒數。"),
            ("語音", "每個技能完成／提前提示會念出名稱；可在詳細設定改回音效或靜音。"),
            ("快捷鍵限定", "設定中可指定「只在某遊戲視窗為前景時」快捷鍵才會觸發。"),
        ]
        for title, desc in items:
            row = QLabel(f"{title}　{desc}")
            row.setWordWrap(True)
            row.setTextFormat(Qt.TextFormat.PlainText)
            row.setStyleSheet(
                f"color: {T.TEXT}; background: transparent; font-size: 12px;")
            body.addWidget(row)
        body.addStretch()
        close_btn = QPushButton("我知道了")
        close_btn.setProperty("kind", "primary")
        close_btn.setFixedHeight(T.BTN_H)
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(dlg.accept)
        dlg.footer_layout().addWidget(close_btn)
        dlg.show()

    def refresh_profile_selector(self):
        """CRUD 後重整 dropdown（不觸發 switch_profile）"""
        combo = getattr(self, "_profile_combo", None)
        if combo is None or self.app is None or not hasattr(self.app, "config_manager"):
            return
        cm = self.app.config_manager
        combo.blockSignals(True)
        combo.clear()
        combo.addItems(cm.list_profiles())
        current = cm.get_current_profile()
        if current:
            combo.setCurrentText(current)
        combo.blockSignals(False)

    def _open_profile_manager(self):
        if self.app is None:
            return
        from src.ui_v2.dialogs import ProfileManagerDialogV2
        ProfileManagerDialogV2(self.window(), self.app).show()  # 非 modal

    def _toggle_chip(self, label: str, color: str) -> QPushButton:
        btn = QPushButton(label)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFixedHeight(T.CHIP_H + 4)
        btn.setStyleSheet(
            f"QPushButton {{ color: {color};"
            f" background: {T.alpha(color, 38)};"
            f" border: none; border-radius: {T.R_SM}px;"
            f" padding: 0 12px; font-size: 11px; font-weight: 700; }}"
            f"QPushButton:hover {{ background: {T.alpha(color, 70)}; }}"
        )
        return btn

    # --------------------------------------------------
    # 頁首右側：當前已設按鍵 橫軸
    # --------------------------------------------------
    def _build_hotkey_bar(self) -> QWidget:
        """頁首右側「當前已設按鍵」橫軸容器（QScrollArea + chip flow）"""
        wrap = QFrame()
        wrap.setObjectName("hk_bar")
        wrap.setStyleSheet(
            f"QFrame#hk_bar {{ background: {T.BG_SURFACE};"
            f" border: 1px solid {T.BORDER_SOFT};"
            f" border-radius: {T.R_SM}px; }}"
        )
        wrap.setFixedHeight(30)
        wrap.setMaximumWidth(480)

        outer = QHBoxLayout(wrap)
        outer.setContentsMargins(6, 0, 6, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("background: transparent;")

        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        self._hotkey_bar_layout = QHBoxLayout(inner)
        self._hotkey_bar_layout.setContentsMargins(0, 0, 0, 0)
        self._hotkey_bar_layout.setSpacing(T.S_XS)
        self._hotkey_bar_layout.addWidget(self._hotkey_bar_placeholder())
        self._hotkey_bar_layout.addStretch()

        scroll.setWidget(inner)
        outer.addWidget(scroll)
        return wrap

    def _hotkey_bar_placeholder(self) -> QLabel:
        lbl = T.make_label("尚無設置按鍵", T.FONT_CAPTION)
        lbl.setContentsMargins(8, 0, 8, 0)
        return lbl

    def _make_hotkey_chip(self, sid: str, name: str, key: str,
                          accent: str) -> QFrame:
        """單一 chip：[技能 icon] [key]，accent 染色，技能名給 tooltip；點擊跳到該卡片"""
        chip = _HotkeyChip()
        chip.setCursor(Qt.CursorShape.PointingHandCursor)
        chip.clicked.connect(lambda s=sid: self.jump_to_skill(s))
        chip.setStyleSheet(
            f"QFrame {{ background: {T.alpha(accent, 50)};"
            f" border-radius: {T.CHIP_H // 2}px; }}"
        )
        chip.setFixedHeight(22)
        chip.setToolTip(f"{name} · {key}（點擊跳到卡片）")

        h = QHBoxLayout(chip)
        h.setContentsMargins(4, 0, 8, 0)
        h.setSpacing(4)

        icon_lbl = QLabel()
        icon_lbl.setFixedSize(16, 16)
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_lbl.setStyleSheet("background: transparent;")
        sm = self.app.skill_manager
        cache = (getattr(sm, "qpixmaps_card", None)
                 or getattr(sm, "qpixmaps_medium", None))
        pixmap = cache.get(sid) if cache else None
        if pixmap is not None and not pixmap.isNull():
            icon_lbl.setPixmap(pixmap.scaled(
                16, 16,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            ))
        h.addWidget(icon_lbl)

        key_lbl = QLabel(key)
        key_lbl.setStyleSheet(
            f"color: {accent}; background: transparent;"
            f" font-size: 11px; font-weight: 700;"
        )
        h.addWidget(key_lbl)
        return chip

    def _iter_set_hotkeys(self):
        """yield (sid, name, hotkey, accent)，依三欄與子分類序"""
        sm = self.app.skill_manager
        for category_key, _, _, accent in _CATEGORY_DEFS:
            for ids in (sm.get_categories(category_key) or {}).values():
                for sid in ids:
                    meta = sm.get_skill(sid)
                    if not meta:
                        continue
                    hotkey = meta.get("hotkey", "") or ""
                    if not hotkey:
                        continue
                    yield sid, meta.get("name", sid), hotkey, accent

    def _refresh_hotkey_bar(self):
        """重建頁首橫軸所有 chip"""
        layout = getattr(self, "_hotkey_bar_layout", None)
        if layout is None or self.app is None:
            return
        if getattr(self.app, "skill_manager", None) is None:
            return

        clear_layout_widgets(layout)
        has_any = False
        for sid, name, hotkey, accent in self._iter_set_hotkeys():
            layout.addWidget(self._make_hotkey_chip(sid, name, hotkey, accent))
            has_any = True
        if not has_any:
            layout.addWidget(self._hotkey_bar_placeholder())
        layout.addStretch()

    # --------------------------------------------------
    # rebuild / clear
    # --------------------------------------------------
    def rebuild(self):
        """rebuild 三欄內容。safe to call 多次。"""
        if self.app is None or not hasattr(self.app, "skill_manager"):
            return
        self._clear_layout()
        self._populate_layout()
        self._refresh_hotkey_bar()
        self._apply_filters()            # rebuild 後重新套用目前搜尋 / 篩選
        self._built = True

    def refresh_status_counts(self):
        """重算所有欄位的「已設按鍵 / 總數」chip 文字 + 頁首橫軸（hotkey 變動後呼叫）"""
        for col in self._columns:
            col.refresh_status()
        self._refresh_hotkey_bar()

    def _clear_layout(self):
        # 清除 App dict 內的殘留 widget 註冊
        for sid in list(self._registered_ids):
            SkillCardV2.unregister_from_app(self.app, sid)
        self._registered_ids.clear()
        clear_layout_widgets(self._content_layout)
        self._columns.clear()

    def _populate_layout(self):
        for category_key, title, glyph, accent in _CATEGORY_DEFS:
            sections = self._collect_sections(category_key)
            col = SkillColumnV2(self, self.app, title, glyph, accent, sections,
                               category=category_key)
            self._content_layout.addWidget(col, 1)
            self._columns.append(col)
            self._registered_ids.update(col.cards.keys())

    def _collect_sections(self, category_key: str) -> list[tuple[str, list[str]]]:
        """回傳 [(subcategory, [skill_id, ...])]

        玩家欄依 job_groups.PLAYER_GROUP_ORDER 職業順序；其他欄依 config.json 首次出現順序。
        """
        categories = self.app.skill_manager.get_categories(category_key) or {}
        # dict 在 Python 3.7+ 保留插入順序；SkillLoader 按 config.json 順序建立
        return sort_sections(category_key,
                             [(sub, list(ids)) for sub, ids in categories.items()])

    # --------------------------------------------------
    # 局部 refresh
    # --------------------------------------------------
    def refresh_card(self, skill_id: str):
        """單卡 refresh，不 rebuild。"""
        cards = getattr(self.app, "skill_card_widgets", None)
        if not isinstance(cards, dict):
            return
        card = cards.get(skill_id)
        if card is not None:
            card.refresh()

    # --------------------------------------------------
    # 事件
    # --------------------------------------------------
    def showEvent(self, e):  # noqa: N802
        super().showEvent(e)
        if not self._built:
            self.rebuild()

    def _confirm_toggle_all(self, key: str) -> bool:
        """快速切換前確認：寫出動作與影響技能數（避免一鍵誤觸改動全部技能）"""
        label, opens_windows = _TOGGLE_LABELS.get(key, (key, False))
        state = {
            "permanent": self.app.skill_permanent,
            "loop":      self.app.skill_loop,
            "alert":     self.app.skill_alert_enabled,
        }.get(key, {})
        all_ids = list((self.app.skill_manager.get_all_skills() or {}).keys())
        n = len(all_ids)
        turning_on = not all(state.get(sid, False) for sid in all_ids)
        if turning_on:
            msg = f"將為全部 {n} 個技能（含 BOSS、道具）開啟「{label}」。"
            if opens_windows:
                msg += f"\n會同時顯示 {n} 個倒數小窗。"
        else:
            msg = f"將關閉全部 {n} 個技能的「{label}」。"
        return QMessageBox.question(
            self, f"快速切換：{label}", msg + "\n\n確定要繼續嗎？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) == QMessageBox.StandardButton.Yes

    def _on_toggle_all(self, key: str):
        if self.app is None or not hasattr(self.app, "toggle_all"):
            return
        if not self._confirm_toggle_all(key):
            return
        self.app.toggle_all(key)
        self._apply_filters()
