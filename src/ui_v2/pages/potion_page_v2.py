"""
練功收支頁面 — V2（已接線，透過 PotionService）
左：支出（藥水，前/後以組數輸入器填）｜右：收入（物品取得）｜下方：本次收支總結（淨收益＝收入−支出）
數量輸入器 _StackQty：組數 × 組大小(3000/9900) + 餘數；楓幣等收入由使用者以項目列自行加入
依 docs/DESIGN_V2.md

══════════════════════════════════════════════════════════════
綁定契約
══════════════════════════════════════════════════════════════
建構參數：
    PotionPageV2(parent, app)

讀取：
    藥水目錄:       src.domain.potions（資料由 scripts/gen_potions.py 產生，47 款）
    地圖/怪物/掉落: src.domain.training_maps（資料由 scripts/gen_training_maps.py 產生）
    單價記憶:       app.config_manager.get_item_prices()
    autosave:      app.config_manager.load_potion_autosave()（由 PotionService 轉發）
    紀錄列表:       app.config_manager.list_potion_saves()
    單筆紀錄:       app.config_manager.load_potion_record(name)

操作：
    [新增藥水/清除全部]   → 更新本地 state，觸發重算 + autosave
    [輸入欄變更]          → 即時重算右側摘要 + autosave (debounce 500ms)
    [選擇藥水]            → PotionPickerDialogV2（不預篩分類，對話框自己有三分類
                              篩選）→ 可複選，每款加一列，售價帶 potions 的資料
    [選擇練等地圖]        → MapPickerDialogV2 → load_map(name)：建怪物勾選列並帶出掉落
    [怪物 chip 勾選]      → 只帶勾選怪物的掉落；已輸入的數量/單價依道具名保留
    [分類標題]            → 折疊/展開該類別（雜物 → 材料 → 母礦 → 卷軸）
    [清除]                → 清空所有輸入，保留 autosave
    [全部重置]            → 清空所有輸入 + 計時 + 刪除 autosave
    [載入紀錄]            → PotionLoadDialogV2 → load_potion_record
    [儲存]                → PotionSaveDialogV2 → save_potion_record(name, data)
    [手動/計時器]         → toggle 練功時間來源；計時器模式下 QTimer 1s tick

寫回：
    所有變更寫入 autosave（potion_autosave.json，與 V1 共用，最後寫入者勝）；
    具名儲存才寫紀錄檔；
    單價改完（editingFinished）寫 config_user.json 的 item_prices（全域、跨配置）

已知限制：
    選到哪張地圖、勾了哪些怪不進 autosave（PotionFormData 沒有這兩個欄位）。
    還原時列會回來並照類別分區，但怪物勾選列是空的，要重選地圖才會出現。
"""

import logging

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QFrame, QLabel, QPushButton,
    QScrollArea, QLineEdit, QMessageBox, QDialog, QComboBox,
)
from PySide6.QtCore import Qt, QSize, QTimer
from PySide6.QtGui import QIcon

from src.domain.potion_service import PotionService
from src.domain import potions, training_maps
from src.ui_v2.theme_v2 import V2Theme as T
from src.ui_v2.components import IconBadge, icon_button, clear_layout_widgets
from src.ui_v2.drop_icons import item_icon, mob_icon, potion_icon
from src.ui_v2.flow_layout import FlowLayout
from src.ui_v2.lucide import lucide_icon, lucide_pixmap
from src.ui_v2.dialogs import (
    PotionSaveDialogV2, PotionLoadDialogV2, MapPickerDialogV2,
    PotionPickerDialogV2,
)
from src.ui_v2.dialogs.potion_picker_dialog_v2 import DEFAULT_LEVEL

logger = logging.getLogger(__name__)


# ════════════════════════════════════════════════════════════
# 格式化 helpers
# ════════════════════════════════════════════════════════════

def _parse_int(text: str) -> int:
    """安全解析整數字串；空白、非法、負值一律回 0"""
    try:
        return max(0, int((text or "").strip().replace(",", "")))
    except (ValueError, AttributeError):
        return 0


def _as_int(value) -> int:
    """把存檔可能來的 int / float / str / None 安全轉成非負整數；非法一律回 0。

    存檔（potion_autosave）若被手改或寫入中斷而含非數值欄位，載入時不應讓整頁崩潰。
    字串走 _parse_int（吃逗號、空白）；數值直接夾為非負；其餘（None…）回 0。
    """
    if isinstance(value, str):
        return _parse_int(value)
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


def _fmt(value: int) -> str:
    return f"{value:,}"


def _fmt_signed(value: int) -> str:
    return f"{value:+,}"


# ════════════════════════════════════════════════════════════
# 共用 widget helpers（純視覺，維持 V2 設計規範）
# ════════════════════════════════════════════════════════════

def _input(text: str, w: int = 80, align_right: bool = True,
           color: str = None) -> QLineEdit:
    le = QLineEdit(text)
    le.setFixedHeight(26)
    le.setFixedWidth(w)
    if align_right:
        le.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    le.setStyleSheet(
        f"QLineEdit {{ color: {color or T.TEXT_HI}; background: {T.BG_INPUT};"
        f" border: 1px solid {T.BORDER}; border-radius: {T.R_SM}px;"
        f" padding: 0 8px; font-size: 11px; }}"
        f"QLineEdit:focus {{ border-color: {T.ORANGE}; }}"
    )
    return le


def _icon_btn(icon: str, tooltip: str, color: str = None,
              size: int = 30, hover_red: bool = False) -> QPushButton:
    """本頁的帶框圖示鈕（樣式實作在 components.icon_button）"""
    return icon_button(icon, tooltip, size=size, icon_size=18, color=color,
                       bordered=True, hover_red=hover_red)


def _text_btn(text: str, icon: str = None,
              kind: str = "ghost") -> QPushButton:
    """文字按鈕（kind: primary / ghost / danger）"""
    btn = QPushButton(f"  {text}" if icon else text)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    btn.setFixedHeight(T.BTN_H)
    if icon:
        if kind == "primary":
            ic_color = "#ffffff"
        elif kind == "danger":
            ic_color = T.RED
        else:
            ic_color = T.TEXT_DIM
        btn.setIcon(lucide_icon(icon, ic_color, 14, stroke=2.0))
        btn.setIconSize(QSize(14, 14))

    if kind == "primary":
        btn.setStyleSheet(T.primary_button_qss())
    elif kind == "danger":
        btn.setStyleSheet(
            f"QPushButton {{ color: {T.RED}; background: transparent;"
            f" border: 1px solid {T.alpha(T.RED, 110)};"
            f" border-radius: {T.R_SM}px;"
            f" padding: 0 12px; font-size: 11px; font-weight: 600; }}"
            f"QPushButton:hover {{ background: {T.alpha(T.RED, 38)}; }}"
        )
    else:
        btn.setStyleSheet(
            f"QPushButton {{ color: {T.TEXT}; background: transparent;"
            f" border: 1px solid {T.BORDER};"
            f" border-radius: {T.R_SM}px;"
            f" padding: 0 12px; font-size: 11px; font-weight: 600; }}"
            f"QPushButton:hover {{ background: {T.BG_HOVER};"
            f" color: {T.TEXT_HI}; border-color: {T.BORDER_HOVER}; }}"
        )
    return btn


def _readonly_metric(value: str, color: str = None,
                     w: int = None) -> QLabel:
    color = color or T.TEXT_HI
    lbl = QLabel(value)
    lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    if w:
        lbl.setFixedWidth(w)
    lbl.setStyleSheet(
        f"color: {color}; background: {T.BG_INPUT};"
        f" border: 1px dashed {T.BORDER};"
        f" border-radius: {T.R_SM}px;"
        f" padding: 4px 8px; font-size: 11px; font-weight: 700;"
    )
    return lbl


# ════════════════════════════════════════════════════════════
# _StackQty — 數量輸入器：組數 × 組大小(下拉) + 餘數 → 數量
# ════════════════════════════════════════════════════════════

class _StackQty(QWidget):
    """以「整組」方式輸入大數量：[組數] × [組大小▼] + [餘數]。

    遊戲內道具以固定上限堆疊（藥水 3000、一般物品 9900、卷軸 3000…），
    使用者通常知道「幾組 + 餘幾個」而非確切總數。
    qty() = 組數 × 組大小 + 餘數；set_qty(total, stack) 由總數還原為 組/餘。
    """

    STACK_SIZES = (3000, 9900)

    def __init__(self, parent_page, default_stack: int = 3000):
        super().__init__()
        self._page = parent_page
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(3)

        self.groups_edit = _input("", w=40)
        h.addWidget(self.groups_edit)
        h.addWidget(self._sym("×"))

        self.stack_combo = QComboBox()
        self.stack_combo.setFixedSize(74, 26)   # 固定寬，避免下拉膨脹吃掉整列、害前後不對齊
        self.stack_combo.setStyleSheet(
            T.combo_qss(bg=T.BG_SURFACE, border=T.BORDER, padding="0 6px")
        )
        for s in self.STACK_SIZES:
            self.stack_combo.addItem(f"{s:,}", s)
        self._select_stack(default_stack)
        h.addWidget(self.stack_combo)

        h.addWidget(self._sym("＋"))
        self.remainder_edit = _input("", w=56)
        h.addWidget(self.remainder_edit)
        h.addStretch()   # 餘數後吸收剩餘空間，組件靠左不被拉開

        self.groups_edit.textChanged.connect(self._page._on_input_changed)
        self.remainder_edit.textChanged.connect(self._page._on_input_changed)
        self.stack_combo.currentIndexChanged.connect(
            lambda *_: self._page._on_input_changed())

    def _sym(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(
            f"color: {T.TEXT_DIM}; font-size: 11px; background: transparent;")
        return lbl

    def _select_stack(self, stack):
        idx = self.stack_combo.findData(_as_int(stack) or self.STACK_SIZES[0])
        self.stack_combo.setCurrentIndex(idx if idx >= 0 else 0)

    def stack_size(self) -> int:
        d = self.stack_combo.currentData()
        return int(d) if d else self.STACK_SIZES[0]

    def qty(self) -> int:
        return (_parse_int(self.groups_edit.text()) * self.stack_size()
                + _parse_int(self.remainder_edit.text()))

    def set_qty(self, total, stack=None):
        """由總數還原為 組數/餘數（不觸發 _on_input_changed）"""
        widgets = (self.groups_edit, self.remainder_edit, self.stack_combo)
        for w in widgets:
            w.blockSignals(True)
        try:
            if stack:
                self._select_stack(stack)
            total = _as_int(total)
            size = self.stack_size()
            g, r = divmod(total, size) if size else (0, total)
            self.groups_edit.setText(str(g) if g else "")
            self.remainder_edit.setText(str(r) if r else "")
        finally:
            for w in widgets:
                w.blockSignals(False)


# ════════════════════════════════════════════════════════════
# _PotionRowV2 — 單筆藥水（垂直：上排名稱/單價/水錢；前、後各一列）
# ════════════════════════════════════════════════════════════

class _PotionRowV2(QFrame):
    """單列藥水：上排 名稱 / 單價 / 水錢 / 刪除；前、後 各一列以組數輸入器填寫。

    消耗 = max(0, 前 − 後)；水錢 = 消耗 × 單價。
    透過 `parent_page._on_input_changed` 接收任一輸入變動；刪除呼叫 `parent_section.remove_row(self)`。
    """

    def __init__(self, parent_section, parent_page, accent: str, data: dict):
        super().__init__()
        self._section = parent_section
        self._page = parent_page
        # 左緣的分類色條：HP / MP / 複合三張卡合併後，這是列上唯一還看得出
        # 分類的地方（accent 原本只餵給「沒有圖示時的備用水滴」，目錄裡的
        # 藥水都有真圖，等於永遠不會顯示）。
        #
        # 色條**必須**用 objectName 限定。沒有限定的 `QFrame` 選擇器會一路
        # 套到所有子 QFrame 上 —— 單價框、前/後框、消耗標籤全都會長出一條
        # 彩色左邊條。底下那條通用規則維持不限定，子框仍靠它拿到底色與邊框。
        self.setObjectName("potion_row")
        self.setStyleSheet(
            f"QFrame {{ background: {T.BG_INPUT};"
            f" border: 1px solid {T.BORDER};"
            f" border-radius: {T.R_MD}px; }}"
            f"QFrame#potion_row {{ border-left: 3px solid {accent}; }}"
        )

        # 外層：內容欄（VBox）＋ 刪除鈕（右側、整列垂直置中）
        root = QHBoxLayout(self)
        root.setContentsMargins(T.S_SM, 6, T.S_SM, 6)
        root.setSpacing(T.S_SM)
        body = QVBoxLayout()
        body.setSpacing(4)

        # 上排：名稱 / 單價 / 水錢
        top = QHBoxLayout()
        top.setSpacing(T.S_XS)
        # 有真的藥水圖就用，沒有才退回水滴圖示
        info = potions.info(str(data.get("name", "")))
        self.potion_id = info["id"] if info else 0
        pix = potion_icon(self.potion_id, 24) if self.potion_id else None
        if pix is not None:
            badge = QLabel()
            badge.setFixedSize(26, 26)
            badge.setPixmap(pix)
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge.setStyleSheet("background: transparent; border: none;")
            top.addWidget(badge)
        else:
            top.addWidget(IconBadge("droplet", accent, 26))
        self.name_edit = _input(str(data.get("name", "")), w=120,
                                align_right=False, color=T.TEXT_HI)
        self.name_edit.setReadOnly(True)
        self.name_edit.setMinimumWidth(100)
        self.name_edit.setMaximumWidth(16777215)   # 名稱欄隨欄寬伸展
        self.name_edit.setStyleSheet(self.name_edit.styleSheet() +
            " QLineEdit { background: transparent; border: none; }")
        top.addWidget(self.name_edit, 1)
        top.addWidget(self._caption("單價"))
        self.price_edit = _input(self._init_int(data.get("price")), w=80)
        top.addWidget(self.price_edit)
        self._cost_metric = _readonly_metric("0", color=T.RED, w=96)
        top.addWidget(self._cost_metric)
        body.addLayout(top)

        # 前 / 後（各一列，組數輸入器）
        self.before_qty = _StackQty(parent_page, default_stack=data.get("before_stack", 3000))
        self.before_qty.set_qty(data.get("before", 0), data.get("before_stack", 3000))
        self.after_qty = _StackQty(parent_page, default_stack=data.get("after_stack", 3000))
        self.after_qty.set_qty(data.get("after", 0), data.get("after_stack", 3000))

        before_row = QHBoxLayout()
        before_row.setSpacing(T.S_XS)
        before_row.addSpacing(26 + T.S_XS)         # 對齊上排名稱
        before_row.addWidget(self._caption("前"))
        before_row.addWidget(self.before_qty)
        before_row.addStretch()
        body.addLayout(before_row)

        after_row = QHBoxLayout()
        after_row.setSpacing(T.S_XS)
        after_row.addSpacing(26 + T.S_XS)          # 對齊上排名稱
        after_row.addWidget(self._caption("後"))
        after_row.addWidget(self.after_qty)
        self._consumed_lbl = QLabel("消耗 0")
        self._consumed_lbl.setStyleSheet(
            f"color: {T.TEXT_DIM}; font-size: 11px; background: transparent;")
        after_row.addWidget(self._consumed_lbl)
        after_row.addStretch()
        body.addLayout(after_row)

        root.addLayout(body, 1)
        del_btn = _icon_btn("x", "刪除此列", T.TEXT_DIM, hover_red=True)
        del_btn.clicked.connect(lambda: self._section.remove_row(self))
        root.addWidget(del_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        self.name_edit.textChanged.connect(self._page._on_input_changed)
        self.price_edit.textChanged.connect(self._page._on_input_changed)
        # 售價來自遊戲資料（WZ 價 ×2），但使用者改完一樣記住 ——
        # 跟掉落道具共用 config_user.json 的 item_prices
        self.price_edit.editingFinished.connect(self._remember_price)
        self._apply_price_tooltip()
        self.refresh_derived()

    def _remember_price(self):
        """把使用者改過的售價寫回記憶（與掉落道具同一份 item_prices）"""
        if not self.potion_id:
            return
        cm = getattr(getattr(self._page, "app", None), "config_manager", None)
        setter = getattr(cm, "set_item_price", None)
        if setter is None:
            return
        try:
            setter(self.potion_id, _parse_int(self.price_edit.text()))
        except Exception:
            logger.exception("記住藥水售價失敗: id=%s", self.potion_id)

    def _apply_price_tooltip(self):
        """說明這個售價哪裡來的，對不上時使用者才知道要不要改"""
        name = self.name_edit.text().strip()
        if not potions.exists(name):
            return
        info = potions.info(name)
        if info["market"]:
            hint = "NPC 不販售，此價取自玩家市場，可能已過時"
        else:
            hint = ("藥水店售價（取最便宜那間店）"
                    "\n遊戲裡看到的若不同就改掉，之後會自動帶入")
        if info["note"]:
            hint += "\n" + info["note"]
        self.price_edit.setToolTip(hint)

    def _caption(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(
            f"color: {T.TEXT_DIM}; font-size: 10px; background: transparent;"
        )
        return lbl

    @staticmethod
    def _init_int(value) -> str:
        """初始化整數輸入框：0/None/空值顯示為空字串"""
        try:
            v = int(value) if value not in (None, "") else 0
        except (TypeError, ValueError):
            v = 0
        return str(v) if v > 0 else ""

    def get_data(self) -> dict:
        price  = _parse_int(self.price_edit.text())
        before = self.before_qty.qty()
        after  = self.after_qty.qty()
        consumed = max(0, before - after)
        cost = PotionService.calc_row_cost(
            {"price": price, "before": before, "after": after}
        )
        return {
            "name":        self.name_edit.text().strip(),
            "price":       price,
            "before":      before,
            "after":       after,
            "before_stack": self.before_qty.stack_size(),
            "after_stack":  self.after_qty.stack_size(),
            "consumed":    consumed,
            "cost":        cost,
        }

    def refresh_derived(self):
        """更新消耗與水錢顯示（由 section 在重算時呼叫）"""
        data = self.get_data()
        self._consumed_lbl.setText(f"消耗 {data['consumed']:,}")
        self._cost_metric.setText(_fmt(data["cost"]))


# ════════════════════════════════════════════════════════════
# _PotionSectionV2 — 藥水支出區塊
# ════════════════════════════════════════════════════════════

# 每款藥水依分類給色（列上的小圓點 / 數量底色）
_ROW_ACCENT = {
    potions.KIND_HP:   T.RED,
    potions.KIND_MP:   T.CYAN,
    potions.KIND_BOTH: T.PURPLE,
}


def _accent_for(name: str) -> str:
    """這款藥水該用哪個強調色（查不到就用中性色）"""
    info = potions.info(name)
    return _ROW_ACCENT.get((info or {}).get("kind"), T.TEXT)


class _PotionSectionV2(QFrame):
    """藥水支出區塊：標題 + 合計 + 操作列 + 列容器

    原本 HP / MP / 複合 各一張卡，但三張卡的內容只有標題不同 ——
    每張就一個「選擇藥水 + 清除全部」，六顆鈕做同一件事，而且
    **藥水挑選器本身就有三分類篩選**，卡片是在複製對話框已經處理掉的區分。
    合併成一張後每列自己用分類色標示，分類資訊沒有遺失。

    存檔格式仍是 hp_potions / mp_potions / combined_potions 三份清單
    （舊檔要讀得進來），由頁面在 `_collect_form` 依每列藥水的分類分流、
    `_restore_form` 串回一份。這一層只管「全部的列」。

    提供 add_row / remove_row / clear / get_rows_data 四個介面給頁面使用。
    所有 row 操作結束後都會觸發 `parent_page._on_input_changed`。
    """

    def __init__(self, parent_page):
        super().__init__()
        self._page = parent_page
        self._accent = T.RED          # 支出側主色（與「支出」欄標題一致）
        self._rows: list[_PotionRowV2] = []

        self._total_label = QLabel("0")

        self.setObjectName("sec_card")
        self.setStyleSheet(
            f"QFrame#sec_card {{ background: {T.BG_SURFACE};"
            f" border: 1px solid {T.BORDER};"
            f" border-radius: {T.R_LG}px; }}"
        )
        outer = QVBoxLayout(self)
        outer.setContentsMargins(T.S_LG, T.S_MD, T.S_LG, T.S_MD)
        outer.setSpacing(T.S_SM)

        head = QHBoxLayout()
        head.setSpacing(T.S_SM)
        head.addWidget(IconBadge("flask-conical", self._accent, 28))
        head.addWidget(T.make_label("藥水", T.FONT_CARD_TITLE))
        head.addStretch()
        cap = QLabel("合計")
        cap.setStyleSheet(
            f"color: {T.TEXT_DIM}; font-size: 11px; background: transparent;"
        )
        head.addWidget(cap)
        self._total_label.setStyleSheet(
            f"color: {T.on_tint(self._accent)};"
            f" background: {T.alpha(self._accent, 38)};"
            f" border-radius: {T.R_SM}px;"
            f" padding: 2px 10px; font-size: 12px; font-weight: 700;"
        )
        head.addWidget(self._total_label)
        outer.addLayout(head)

        # 操作列：開藥水挑選器 + 清除全部
        ops = QHBoxLayout()
        ops.setSpacing(T.S_SM)
        pick_btn = _text_btn("選擇藥水", "flask-conical", "primary")
        pick_btn.clicked.connect(self._on_open_picker)
        ops.addWidget(pick_btn)
        clear_btn = _text_btn("清除全部", "trash-2", "danger")
        clear_btn.clicked.connect(self.clear)
        ops.addWidget(clear_btn)
        ops.addStretch()
        outer.addLayout(ops)

        # Row 容器
        self._rows_container = QWidget()
        self._rows_container.setStyleSheet("background: transparent;")
        self._rows_layout = QVBoxLayout(self._rows_container)
        self._rows_layout.setContentsMargins(0, 0, 0, 0)
        self._rows_layout.setSpacing(T.S_XS)
        outer.addWidget(self._rows_container)

    def _on_open_picker(self):
        """開藥水挑選器（不預先篩分類），把勾選的都加成列

        售價優先用使用者記住的 —— 資料檔的多半是估算值，他自己填過的才是真的。
        同時把收入側選的地圖／記住的等級帶進去，挑選器才知道該濾掉哪些
        回復量太小、在那個場合根本用不上的藥水。
        """
        remembered = self._remembered_prices()
        dlg = PotionPickerDialogV2(
            self._page, kind=None,
            prices=remembered, level=self._gate_level(),
            map_name=self._gate_map())
        accepted = dlg.exec() == QDialog.DialogCode.Accepted
        self._remember_level(dlg.level())
        if not accepted:
            return
        for name in dlg.selected_names():
            price = remembered.get(name) or potions.price_of(name)
            self.add_row({"name": name, "price": price})

    def _gate_map(self) -> str:
        """收入側選定的練功地圖；沒選回空字串"""
        section = getattr(self._page, "_item_section", None)
        return getattr(section, "_map_name", "") or ""

    def _gate_level(self) -> int:
        """記住的練功等級；沒記過回挑選器的預設值"""
        cm = getattr(getattr(self._page, "app", None), "config_manager", None)
        getter = getattr(cm, "get_training_level", None)
        if getter is None:
            return DEFAULT_LEVEL
        try:
            return getter() or DEFAULT_LEVEL
        except Exception:
            logger.exception("讀取練功等級失敗")
            return DEFAULT_LEVEL

    def _remember_level(self, level: int):
        """記住使用者在挑選器裡設的等級（下次開就是這個）"""
        cm = getattr(getattr(self._page, "app", None), "config_manager", None)
        setter = getattr(cm, "set_training_level", None)
        if setter is None:
            return
        try:
            setter(level)
        except Exception:
            logger.exception("寫入練功等級失敗")

    def _remembered_prices(self) -> dict[str, int]:
        """{藥水名: 使用者記住的售價}；取不到就空的"""
        cm = getattr(getattr(self._page, "app", None), "config_manager", None)
        getter = getattr(cm, "get_item_prices", None)
        if getter is None:
            return {}
        try:
            by_id = getter() or {}
        except Exception:
            logger.exception("讀取藥水售價記憶失敗")
            return {}
        out = {}
        for name in potions.names():
            info = potions.info(name)
            price = by_id.get(info["id"]) if info else None
            if price:
                out[name] = price
        return out

    # ── 對外 API ──
    def add_row(self, data: dict):
        data = data or {}
        row = _PotionRowV2(self, self._page,
                           _accent_for(data.get("name", "")), data)
        self._rows_layout.addWidget(row)
        self._rows.append(row)
        self._page._on_input_changed()

    def remove_row(self, row: _PotionRowV2):
        if row in self._rows:
            self._rows.remove(row)
            self._rows_layout.removeWidget(row)
            row.deleteLater()
            self._page._on_input_changed()

    def clear(self):
        for row in list(self._rows):
            self._rows_layout.removeWidget(row)
            row.deleteLater()
        self._rows.clear()
        self._page._on_input_changed()

    def get_rows_data(self) -> list:
        return [r.get_data() for r in self._rows]

    def refresh_subtotal(self):
        """重算合計並同步每列的 consumed/cost 顯示"""
        rows_data = self.get_rows_data()
        self._total_label.setText(_fmt(
            PotionService.calc_section_subtotal(rows_data)
        ))
        for row in self._rows:
            row.refresh_derived()


# ════════════════════════════════════════════════════════════
# _ItemRowV2 / _ItemSectionV2 — 物品取得（收入側）
# ════════════════════════════════════════════════════════════

class _MobChip(QPushButton):
    """怪物勾選 chip：圖示 + 名稱 + 等級。

    取消勾選就不帶這隻的掉落 —— 一張圖常有 30 多種掉落，但實際只撿幾隻怪的東西，
    用這排 chip 把列數壓到真正會用到的範圍。
    """

    def __init__(self, mob: dict, on_toggle):
        super().__init__()
        self.mob_name = mob["name"]
        self.setCheckable(True)
        self.setChecked(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(30)
        self.setText(f"{mob['name']}  Lv{mob['level']}")
        self.setToolTip(
            f"{mob['name']}｜Lv{mob['level']}｜每隻 {mob['exp']:,} 經驗\n"
            f"取消勾選就不帶這隻的掉落"
        )
        pix = mob_icon(mob["icon"], 22)
        self.setIcon(QIcon(pix) if pix is not None
                     else lucide_icon("skull", T.TEXT_DIM, 16))
        self.setIconSize(QSize(22, 22))
        self.setStyleSheet(
            f"QPushButton {{ background: {T.BG_INPUT}; color: {T.TEXT_DIM};"
            f" border: 1px solid {T.BORDER}; border-radius: {T.R_SM}px;"
            f" padding: 0 10px 0 6px; font-size: 11px; text-align: left; }}"
            f"QPushButton:hover {{ border-color: {T.BORDER_HOVER}; }}"
            f"QPushButton:checked {{ color: {T.TEXT_HI};"
            f" background: {T.alpha(T.ORANGE, 30)}; border-color: {T.ORANGE}; }}"
        )
        self.toggled.connect(lambda _checked: on_toggle())


class _ItemRowV2(QFrame):
    """單列物品取得：上排 名稱 / 單價 / 收入 / 刪除；下排 數量（組數輸入器）。

    收入 ＝ 數量 × 單價。組大小由道具類別決定（卷軸 3000、其餘 9900，
    見 training_maps.stack_size_of）；手動新增的列預設 9900。兩者都可下拉改，
    改過的值在切換怪物勾選重建時會保留。
    透過 `parent_page._on_input_changed` 接收輸入變動；刪除呼叫 `parent_section.remove_row(self)`。

    `source` 區分這列的來源：
      "map"    由選地圖帶出 —— 切換怪物勾選時會被重建
      "manual" 使用者自己加的 / 從 autosave 還原的 —— 永不被重建掃掉
    """

    def __init__(self, parent_section, parent_page, data: dict):
        super().__init__()
        self._section = parent_section
        self._page = parent_page
        self._item_id = data.get("item_id", 0)
        self.source = data.get("source", "manual")
        self.item_name = str(data.get("name", ""))
        self.category = data.get("category") or training_maps.category_of(self.item_name)
        self.mobs: list[str] = list(data.get("mobs") or [])
        self.setStyleSheet(
            f"QFrame {{ background: {T.BG_INPUT};"
            f" border: 1px solid {T.BORDER};"
            f" border-radius: {T.R_MD}px; }}"
        )

        # 外層：內容欄（VBox）＋ 刪除鈕（右側、整列垂直置中）
        root = QHBoxLayout(self)
        root.setContentsMargins(T.S_SM, 6, T.S_SM, 6)
        root.setSpacing(T.S_SM)
        body = QVBoxLayout()
        body.setSpacing(4)

        # 上排：道具圖示 / 名稱（伸展填滿）/ 單價 / 收入
        top = QHBoxLayout()
        top.setSpacing(T.S_XS)
        self._icon_widget = self._make_icon(self._item_id)
        top.addWidget(self._icon_widget)
        self.name_edit = _input(self.item_name, w=150,
                                align_right=False, color=T.TEXT_HI)
        self.name_edit.setMinimumWidth(140)
        self.name_edit.setMaximumWidth(16777215)   # 解除固定寬，讓名稱欄隨欄寬伸展
        top.addWidget(self.name_edit, 1)
        top.addWidget(self._caption("單價"))
        self.price_edit = _input(self._init_int(data.get("unit_price")), w=80)
        self.price_edit.setToolTip(
            "改過的單價會記住（全域、跨配置），下次選到同一樣道具自動帶入")
        top.addWidget(self.price_edit)
        self._value_metric = _readonly_metric("0", color=T.GREEN, w=96)
        top.addWidget(self._value_metric)
        body.addLayout(top)

        # 下排：數量（組數輸入器，預設組大小 9900）— 與名稱欄左緣對齊
        self.qty_input = _StackQty(parent_page, default_stack=data.get("stack_size", 9900))
        self.qty_input.set_qty(data.get("qty", 0), data.get("stack_size", 9900))
        qty_row = QHBoxLayout()
        qty_row.setSpacing(T.S_XS)
        qty_row.addSpacing(26 + T.S_XS)            # 對齊上排名稱（讓出 icon 寬）
        qty_row.addWidget(self._caption("數量"))
        qty_row.addWidget(self.qty_input)
        qty_row.addStretch()
        body.addLayout(qty_row)

        root.addLayout(body, 1)
        del_btn = _icon_btn("x", "刪除此列", T.TEXT_DIM, hover_red=True)
        del_btn.clicked.connect(lambda: self._section.remove_row(self))
        root.addWidget(del_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        self._apply_source_tooltip()
        # 改過名字就不再算「地圖帶出的列」—— 重建是以道具名為鍵配對的，名字一改就
        # 對不回來，會在下次切換怪物勾選時被靜默換掉。改名＝使用者要自己的內容，
        # 收歸 manual 讓重建完全不碰它。textEdited 只在使用者實際輸入時發，
        # 程式用 setText 帶入初值不會誤觸。
        self.name_edit.textEdited.connect(self._on_name_edited)
        self.name_edit.textChanged.connect(self._page._on_input_changed)
        self.price_edit.textChanged.connect(self._page._on_input_changed)
        # 記憶單價在「輸入結束」才寫（每個字都寫檔太吵）
        self.price_edit.editingFinished.connect(
            lambda: self._section.remember_price(self))
        self.refresh_derived()

    def _on_name_edited(self, text: str):
        self.source = "manual"
        self.item_name = text.strip()

    def _apply_source_tooltip(self):
        """把「哪隻怪掉的」掛在圖示與名稱上，單價來源掛在單價欄

        列已經很滿，不再多塞一行文字。單價那欄尤其需要說明：卷軸的 NPC 收購價
        一律是 1，不講的話看起來像壞掉。
        """
        if self.mobs:
            text = "掉落來源：" + "、".join(self.mobs)
            self._icon_widget.setToolTip(text)
            self.name_edit.setToolTip(text)

        if self.source != "map" or not self.item_name:
            return
        npc = training_maps.npc_price_of(self.item_name)
        if npc:
            hint = f"NPC 收購價 {npc:,}（遊戲定值）"
            if npc == 1:
                hint += "\nNPC 幾乎不收，實際價值看玩家市場"
        else:
            hint = "查無 NPC 收購價"
        self.price_edit.setToolTip(
            hint + "\n改成你自己的價，下次會自動帶入")

    def _caption(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(
            f"color: {T.TEXT_DIM}; font-size: 10px; background: transparent;"
        )
        return lbl

    @staticmethod
    def _make_icon(item_id) -> QWidget:
        """道具圖示：有對應 PNG 則顯示，否則 fallback 綠色 package 徽章"""
        pix = item_icon(item_id, 26)
        if pix is None:
            return IconBadge("package", T.GREEN, 28)
        lbl = QLabel()
        lbl.setFixedSize(28, 28)
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setPixmap(pix)
        lbl.setStyleSheet("background: transparent;")
        return lbl

    @staticmethod
    def _init_int(value) -> str:
        """初始化整數輸入框：0/None/空值顯示為空字串"""
        try:
            v = int(value) if value not in (None, "") else 0
        except (TypeError, ValueError):
            v = 0
        return str(v) if v > 0 else ""

    def get_data(self) -> dict:
        qty   = self.qty_input.qty()
        price = _parse_int(self.price_edit.text())
        return {
            "name":       self.name_edit.text().strip(),
            "item_id":    self._item_id,
            "qty":        qty,
            "stack_size": self.qty_input.stack_size(),
            "unit_price": price,
            "value":      qty * price,
        }

    def refresh_derived(self, data: dict = None):
        """更新該列收入顯示（由 section 在重算時呼叫）

        Args:
            data: 已經算好的 get_data() 結果。重算會跑在每一次按鍵上，section
                  那邊本來就要收集一次全部列的資料，傳進來可省掉逐列再算一次。
        """
        value = (data if data is not None else self.get_data())["value"]
        self._value_metric.setText(_fmt(value))


class _ClickableFrame(QFrame):
    """整片可點的 QFrame（分類分區的折疊標題列用）"""

    def __init__(self, on_click):
        super().__init__()
        self._on_click = on_click

    def mousePressEvent(self, e):  # noqa: N802
        self._on_click()
        super().mousePressEvent(e)


class _CategoryGroupV2(QFrame):
    """道具分類分區：可折疊標題（類別 + 件數 + 小計）+ 列容器

    來源資料沒有掉落率，分類順序（雜物 → 材料 → 母礦 → 卷軸）就是常見→稀有的代理，
    折疊起來能把一張圖 30 多列收成幾行標題。
    """

    def __init__(self, category: str, accent: str, on_toggle):
        super().__init__()
        self.category = category
        self._accent = accent
        self._collapsed = False
        self._on_toggle = on_toggle
        self.setStyleSheet("QFrame { background: transparent; border: none; }")

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(T.S_XS)

        self._header = _ClickableFrame(self._toggle_collapsed)
        self._header.setCursor(Qt.CursorShape.PointingHandCursor)
        self._header.setFixedHeight(26)
        self._header.setStyleSheet(
            f"QFrame {{ background: {T.BG_ELEVATED}; border: none;"
            f" border-radius: {T.R_SM}px; }}"
            f"QFrame:hover {{ background: {T.BG_HOVER}; }}"
        )
        head = QHBoxLayout(self._header)
        head.setContentsMargins(T.S_SM, 0, T.S_SM, 0)
        head.setSpacing(T.S_XS)

        self._arrow = QLabel()
        self._arrow.setFixedSize(12, 12)
        self._arrow.setStyleSheet("background: transparent;")
        head.addWidget(self._arrow)

        title = QLabel(category)
        title.setStyleSheet(
            f"color: {accent}; background: transparent;"
            f" font-size: 11px; font-weight: 700;"
        )
        head.addWidget(title)

        self._count_label = QLabel("")
        self._count_label.setStyleSheet(
            f"color: {T.TEXT_DIM}; background: transparent; font-size: 10px;")
        head.addWidget(self._count_label)
        head.addStretch()

        self._subtotal_label = QLabel("0")
        self._subtotal_label.setStyleSheet(
            f"color: {T.GREEN}; background: transparent;"
            f" font-size: 11px; font-weight: 700;"
        )
        head.addWidget(self._subtotal_label)
        root.addWidget(self._header)

        self.rows_host = QWidget()
        self.rows_host.setStyleSheet("background: transparent;")
        self.rows_layout = QVBoxLayout(self.rows_host)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.setSpacing(T.S_XS)
        root.addWidget(self.rows_host)

        self._refresh_arrow()

    def _toggle_collapsed(self):
        self._collapsed = not self._collapsed
        self.rows_host.setVisible(not self._collapsed)
        self._refresh_arrow()
        if self._on_toggle is not None:
            self._on_toggle()

    def is_collapsed(self) -> bool:
        return self._collapsed

    def _refresh_arrow(self):
        icon = "chevron-right" if self._collapsed else "chevron-down"
        self._arrow.setPixmap(lucide_pixmap(icon, T.TEXT_DIM, 12))

    def set_summary(self, count: int, subtotal: int):
        self._count_label.setText(f"{count} 項")
        self._subtotal_label.setText(_fmt(subtotal))


class _ItemSectionV2(QFrame):
    """物品取得收入區：標題 + 合計 + 操作列（選地圖 / 新增道具 / 清除全部）
    + 怪物勾選列 + 依類別分區的列容器

    對外 API（add_row / remove_row / clear / get_rows_data / refresh_subtotal）與
    `_PotionSectionV2` 同形，供頁面資料流統一處理。
    """

    # 類別 → 強調色（與 V2 配色語意對齊：母礦偏強度、卷軸是主色）
    _CATEGORY_ACCENT = {
        "雜物": T.BLUE,
        "材料": T.CYAN,
        "母礦": T.PURPLE,
        "卷軸": T.ORANGE,
    }

    def __init__(self, parent_page):
        super().__init__()
        self._page = parent_page
        self._rows: list[_ItemRowV2] = []
        self._total_label = QLabel("0")
        self._map_name: str = ""
        self._mob_states: dict[str, bool] = {}
        self._groups: dict[str, _CategoryGroupV2] = {}
        self._chips: list[_MobChip] = []
        self._suspend_rebuild = False

        self.setObjectName("sec_card")
        self.setStyleSheet(
            f"QFrame#sec_card {{ background: {T.BG_SURFACE};"
            f" border: 1px solid {T.BORDER};"
            f" border-radius: {T.R_LG}px; }}"
        )
        outer = QVBoxLayout(self)
        outer.setContentsMargins(T.S_LG, T.S_MD, T.S_LG, T.S_MD)
        outer.setSpacing(T.S_SM)

        head = QHBoxLayout()
        head.setSpacing(T.S_SM)
        head.addWidget(IconBadge("package", T.GREEN, 28))
        head.addWidget(T.make_label("物品取得", T.FONT_CARD_TITLE))
        head.addStretch()
        cap = QLabel("合計")
        cap.setStyleSheet(
            f"color: {T.TEXT_DIM}; font-size: 11px; background: transparent;"
        )
        head.addWidget(cap)
        self._total_label.setStyleSheet(
            f"color: {T.on_tint(T.GREEN)}; background: {T.alpha(T.GREEN, 38)};"
            f" border-radius: {T.R_SM}px; padding: 2px 10px;"
            f" font-size: 12px; font-weight: 700;"
        )
        head.addWidget(self._total_label)
        outer.addLayout(head)

        # 操作列：選練等地圖（開挑選器）+ 新增道具 + 清除全部
        ops = QHBoxLayout()
        ops.setSpacing(T.S_SM)
        self._map_btn = _text_btn("選擇練等地圖", "globe", "primary")
        self._map_btn.setToolTip("用怪物圖挑地圖，選定後帶出該圖的可計價掉落")
        self._map_btn.clicked.connect(self._on_open_picker)
        ops.addWidget(self._map_btn)
        add_btn = _text_btn("新增道具", "plus", "ghost")
        add_btn.clicked.connect(lambda: self.add_row({}))
        ops.addWidget(add_btn)
        clear_btn = _text_btn("清除全部", "trash-2", "danger")
        clear_btn.clicked.connect(self._on_clear_all)
        ops.addWidget(clear_btn)
        ops.addStretch()
        outer.addLayout(ops)

        # 怪物勾選列（選定地圖後才出現）
        self._mob_bar = QWidget()
        self._mob_bar.setStyleSheet("background: transparent;")
        self._mob_bar_layout = FlowLayout(self._mob_bar, margin=0,
                                          h_spacing=T.S_XS, v_spacing=T.S_XS)
        self._mob_bar.setVisible(False)
        outer.addWidget(self._mob_bar)

        # 分類分區容器（固定依 CATEGORY_ORDER 排，空的分區隱藏）
        self._groups_host = QWidget()
        self._groups_host.setStyleSheet("background: transparent;")
        self._groups_layout = QVBoxLayout(self._groups_host)
        self._groups_layout.setContentsMargins(0, 0, 0, 0)
        self._groups_layout.setSpacing(T.S_SM)
        for category in training_maps.CATEGORY_ORDER:
            group = _CategoryGroupV2(
                category,
                self._CATEGORY_ACCENT.get(category, T.TEXT),
                self._page._on_input_changed,
            )
            group.setVisible(False)
            self._groups[category] = group
            self._groups_layout.addWidget(group)
        outer.addWidget(self._groups_host)

    # ── 地圖挑選 ────────────────────────────────────────────
    def _on_open_picker(self):
        dlg = MapPickerDialogV2(self._page, initial_map=self._map_name)
        if dlg.exec() != QDialog.DialogCode.Accepted or not dlg.selected_map():
            return
        self.load_map(dlg.selected_map())

    def load_map(self, map_name: str):
        """選定地圖：重建怪物勾選列（全部預設勾選）並帶出掉落"""
        if not training_maps.map_level(map_name):
            return
        self._map_name = map_name
        mobs = training_maps.mobs_for(map_name)
        self._mob_states = {mob["name"]: True for mob in mobs}
        self._rebuild_mob_bar(mobs)
        self._refresh_map_button()
        self._rebuild_map_rows()

    def _refresh_map_button(self):
        if self._map_name:
            level = training_maps.map_level(self._map_name)
            short = self._map_name.rpartition("：")[2] or self._map_name
            self._map_btn.setText(f"Lv{level}　{short}")
            self._map_btn.setToolTip(f"{self._map_name}（點擊換圖）")
        else:
            self._map_btn.setText("選擇練等地圖")
            self._map_btn.setToolTip("用怪物圖挑地圖，選定後帶出該圖的可計價掉落")

    def _rebuild_mob_bar(self, mobs: list[dict]):
        clear_layout_widgets(self._mob_bar_layout)
        self._chips = []
        if not mobs:
            self._mob_bar.setVisible(False)
            return
        hint = QLabel("帶出：")
        hint.setStyleSheet(
            f"color: {T.TEXT_DIM}; background: transparent; font-size: 11px;")
        self._mob_bar_layout.addWidget(hint)
        for mob in mobs:
            chip = _MobChip(mob, self._on_mob_toggled)
            self._mob_bar_layout.addWidget(chip)
            self._chips.append(chip)
        toggle_all = _text_btn("全選／全不選", "repeat", "ghost")
        toggle_all.setToolTip("一次切換所有怪物")
        toggle_all.clicked.connect(self._on_toggle_all_mobs)
        self._mob_bar_layout.addWidget(toggle_all)
        self._mob_bar.setVisible(True)

    def _on_mob_toggled(self):
        if self._suspend_rebuild:
            return
        self._mob_states = {c.mob_name: c.isChecked() for c in self._chips}
        self._rebuild_map_rows()

    def _on_toggle_all_mobs(self):
        target = not all(c.isChecked() for c in self._chips)
        self._suspend_rebuild = True
        try:
            for chip in self._chips:
                chip.setChecked(target)
        finally:
            self._suspend_rebuild = False
        self._on_mob_toggled()

    def _rebuild_map_rows(self):
        """依目前勾選的怪物重建「由地圖帶出」的列

        使用者已經輸入的數量／單價以道具名為鍵保留 —— 勾掉一隻怪不該害旁邊幾列
        打好的數字跟著消失。手動新增與 autosave 還原的列（source="manual"）完全不動。
        """
        if not self._map_name:
            return
        kept: dict[str, dict] = {}
        for row in list(self._rows):
            if row.source == "map":
                kept[row.item_name] = row.get_data()
                self._detach_row(row)

        prices = self._remembered_prices()
        wanted = [
            row for row in training_maps.drops_for(self._map_name)
            if any(self._mob_states.get(mob, False) for mob in row["mobs"])
        ]
        for row_data in wanted:
            row_data = dict(row_data, source="map")
            remembered = prices.get(row_data["item_id"])
            if remembered:
                row_data["unit_price"] = remembered
            previous = kept.get(row_data["name"])
            if previous:
                row_data["qty"] = previous["qty"]
                row_data["stack_size"] = previous["stack_size"]
                if previous["unit_price"]:
                    row_data["unit_price"] = previous["unit_price"]
            self._attach_row(row_data)

        self._page._on_input_changed()

    # ── 單價記憶 ────────────────────────────────────────────
    def _config_manager(self):
        return getattr(getattr(self._page, "app", None), "config_manager", None)

    def _remembered_prices(self) -> dict[int, int]:
        cm = self._config_manager()
        getter = getattr(cm, "get_item_prices", None)
        if getter is None:
            return {}
        try:
            return getter() or {}
        except Exception:                           # noqa: BLE001
            logger.exception("讀取單價記憶失敗")
            return {}

    def remember_price(self, row: _ItemRowV2):
        """把這列的單價記成全域預設（item_id 為 0 的手打道具無法記）"""
        cm = self._config_manager()
        setter = getattr(cm, "set_item_price", None)
        if setter is None:
            return
        data = row.get_data()
        if data["item_id"] <= 0:
            return
        try:
            setter(data["item_id"], data["unit_price"])
        except Exception:                           # noqa: BLE001
            logger.exception("寫入單價記憶失敗")

    # ── 對外 API（與 _PotionSectionV2 同形）──
    def add_row(self, data: dict):
        self._attach_row(data or {})
        self._page._on_input_changed()

    def _attach_row(self, data: dict):
        """建立一列並掛進對應分類分區（不觸發重算，供批次帶出使用）"""
        row = _ItemRowV2(self, self._page, data or {})
        group = self._groups.get(row.category) or self._groups[
            training_maps.CATEGORY_ORDER[0]]
        group.rows_layout.addWidget(row)
        self._rows.append(row)
        group.setVisible(True)

    def _detach_row(self, row: _ItemRowV2):
        """移除一列（不觸發重算）"""
        if row not in self._rows:
            return
        self._rows.remove(row)
        group = self._groups.get(row.category)
        if group is not None:
            group.rows_layout.removeWidget(row)
        row.setParent(None)            # deleteLater 是非同步的，先脫離父層
        row.deleteLater()
        self._refresh_group_visibility()

    def remove_row(self, row: _ItemRowV2):
        self._detach_row(row)
        self._page._on_input_changed()

    def clear(self):
        """清空所有列（含地圖與怪物勾選狀態）"""
        for row in list(self._rows):
            self._detach_row(row)
        self._rows.clear()
        self._map_name = ""
        self._mob_states = {}
        self._rebuild_mob_bar([])
        self._refresh_map_button()
        self._page._on_input_changed()

    def _on_clear_all(self):
        self.clear()

    def _refresh_group_visibility(self):
        for group in self._groups.values():
            group.setVisible(group.rows_layout.count() > 0)

    def get_rows_data(self) -> list:
        return [r.get_data() for r in self._rows]

    def refresh_subtotal(self):
        """重算合計、每個分類小計，並同步每列收入顯示

        每列只取一次 get_data()：這支跑在每一次按鍵上，逐列重算三遍（合計、列顯示、
        分類小計）在一張圖帶出 30 多列時是看得出來的浪費。
        """
        rows_data: list[dict] = []
        by_category: dict[str, list[dict]] = {}
        for row in self._rows:
            data = row.get_data()
            rows_data.append(data)
            by_category.setdefault(row.category, []).append(data)
            row.refresh_derived(data)

        self._total_label.setText(_fmt(PotionService.calc_items_total(rows_data)))
        for category, group in self._groups.items():
            rows = by_category.get(category, [])
            group.set_summary(len(rows),
                              PotionService.calc_items_total(rows))
        self._refresh_group_visibility()


# ════════════════════════════════════════════════════════════
# PotionPageV2
# ════════════════════════════════════════════════════════════

class PotionPageV2(QWidget):
    """V2 練功水錢頁 — 透過 PotionService 完成資料計算、autosave、紀錄序列化。"""

    # 摘要面板的數值鍵（對應 PotionService.calc_summary 回傳；收支，不含經驗/速率）
    _SUMMARY_KEYS = ("income", "expense", "net")

    def __init__(self, parent=None, app=None):
        super().__init__(parent)
        self.app = app
        self._service = (
            PotionService(app.config_manager) if app is not None else None
        )

        self._loading: bool = False

        # 防抖 autosave
        self._autosave_timer = QTimer(self)
        self._autosave_timer.setSingleShot(True)
        self._autosave_timer.setInterval(500)
        self._autosave_timer.timeout.connect(self._do_autosave)

        # 延後綁定的 widget refs（由 _build 填入）
        self._potion_section = None        # _PotionSectionV2（支出：藥水）
        self._item_section = None          # _ItemSectionV2（收入：物品取得）
        self._summary_labels: dict[str, QLabel] = {}
        self._diff_labels: list[tuple[QLineEdit, QLineEdit, QLabel]] = []

        self._build()
        self._try_load_autosave()

    # ════════════════════════════════════════════════════════
    # UI
    # ════════════════════════════════════════════════════════
    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(T.S_2XL, T.S_SM, T.S_2XL, T.S_2XL)
        root.setSpacing(T.S_LG)

        # ── 工具列 ──
        bar = QHBoxLayout()
        bar.setSpacing(T.S_SM)
        bar.addWidget(T.make_label("練功收支", T.FONT_SECTION))
        bar.addStretch()
        for label, icon, kind, slot in [
            ("清除",     "trash-2",     "ghost",  self._on_clear),
            ("全部重置", "rotate-ccw",  "danger", self._on_reset_all),
            ("載入紀錄", "folder-open", "ghost",  self._on_load),
            ("儲存",     "save",        "primary", self._on_save),
        ]:
            btn = _text_btn(label, icon, kind)
            btn.clicked.connect(slot)
            bar.addWidget(btn)
        root.addLayout(bar)

        # ── 主體：左支出 / 右收入（各自捲動）──
        mid = QHBoxLayout()
        mid.setSpacing(T.S_LG)
        mid.addWidget(self._build_expense_column(), 1)
        mid.addWidget(self._build_income_column(), 1)
        root.addLayout(mid, 1)

        # ── 下方：本次收支總結（總支出 / 總收入 / 淨收益）──
        root.addWidget(self._build_summary_card())

        # UI 全部綁定完畢，觸發首次重算（初始為空狀態）
        self._recalc_all()

    def _build_column(self, title: str, icon: str, accent: str,
                      sections: list) -> QWidget:
        """左/右欄共用：標頭（icon + 標題）＋ 捲動區（內含若干 section）"""
        col = QWidget()
        col.setStyleSheet("background: transparent;")
        cv = QVBoxLayout(col)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(T.S_SM)

        head = QHBoxLayout()
        head.setSpacing(T.S_SM)
        head.addWidget(IconBadge(icon, accent, 24))
        head.addWidget(T.make_label(title, T.FONT_CARD_TITLE))
        head.addStretch()
        cv.addLayout(head)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        # 半寬欄較窄，列若超寬則顯示橫向捲動（避免欄位被裁切隱藏）
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setStyleSheet("background: transparent;")
        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        iv = QVBoxLayout(inner)
        iv.setContentsMargins(0, 0, T.S_XS, 0)
        iv.setSpacing(T.S_MD)
        iv.setAlignment(Qt.AlignmentFlag.AlignTop)
        for w in sections:
            iv.addWidget(w)
        iv.addStretch()
        scroll.setWidget(inner)
        cv.addWidget(scroll, 1)
        return col

    def _build_expense_column(self) -> QWidget:
        """左欄：支出（單一藥水卡，初始為空）"""
        self._potion_section = _PotionSectionV2(self)
        return self._build_column("支出", "trending-down", T.RED,
                                  [self._potion_section])

    def _build_income_column(self) -> QWidget:
        """右欄：收入（撿取楓幣 / 商店收益 / 物品取得）"""
        self._item_section = _ItemSectionV2(self)
        return self._build_column(
            "收入", "trending-up", T.GREEN,
            [self._build_meso_shop_card(), self._item_section])

    def _build_meso_shop_card(self) -> QFrame:
        """收入：撿取楓幣（前/後）＋ 商店收益（前/後），差值＝收入貢獻"""
        card = QFrame()
        card.setObjectName("sec_card")
        card.setStyleSheet(
            f"QFrame#sec_card {{ background: {T.BG_SURFACE};"
            f" border: 1px solid {T.BORDER};"
            f" border-radius: {T.R_LG}px; }}"
        )
        L = QVBoxLayout(card)
        L.setContentsMargins(T.S_LG, T.S_MD, T.S_LG, T.S_MD)
        L.setSpacing(T.S_SM)

        head = QHBoxLayout()
        head.setSpacing(T.S_SM)
        head.addWidget(IconBadge("coins", T.YELLOW, 28))
        head.addWidget(T.make_label("楓幣 ・ 商店", T.FONT_CARD_TITLE))
        head.addStretch()
        L.addLayout(head)

        self._mesos_start_input = _input("", w=96)
        self._mesos_end_input   = _input("", w=96)
        L.addWidget(self._build_trio_row(
            "撿取楓幣", self._mesos_start_input, self._mesos_end_input, T.YELLOW))

        self._shop_before_input = _input("", w=96)
        self._shop_after_input  = _input("", w=96)
        L.addWidget(self._build_trio_row(
            "商店收益", self._shop_before_input, self._shop_after_input, T.GREEN))

        self._mesos_end_input.textChanged.connect(self._sync_shop_before)
        return card

    def _build_trio_row(self, label_text: str,
                        before_edit: QLineEdit, after_edit: QLineEdit,
                        accent: str) -> QFrame:
        """前 / 後 / =收入 一列；收入貢獻＝max(0, 後−前)，不顯示負值"""
        wrap = QFrame()
        wrap.setStyleSheet(
            f"QFrame {{ background: {T.BG_INPUT};"
            f" border: 1px solid {T.BORDER};"
            f" border-radius: {T.R_MD}px; }}"
        )
        h = QHBoxLayout(wrap)
        h.setContentsMargins(T.S_SM, 6, T.S_SM, 6)
        h.setSpacing(T.S_XS)

        lbl = QLabel(label_text)
        lbl.setFixedWidth(72)
        lbl.setStyleSheet(
            f"color: {T.TEXT_DIM}; font-size: 11px; font-weight: 600;"
            f" background: transparent;"
        )
        h.addWidget(lbl)

        b_lbl = QLabel("前")
        b_lbl.setStyleSheet(f"color: {T.TEXT_DIM}; font-size: 10px; background: transparent;")
        h.addWidget(b_lbl)
        before_edit.textChanged.connect(self._on_input_changed)
        h.addWidget(before_edit)

        a_lbl = QLabel("後")
        a_lbl.setStyleSheet(f"color: {T.TEXT_DIM}; font-size: 10px; background: transparent;")
        h.addWidget(a_lbl)
        after_edit.textChanged.connect(self._on_input_changed)
        h.addWidget(after_edit)

        h.addStretch()
        eq = QLabel("=")
        eq.setStyleSheet(f"color: {T.TEXT_DIM}; background: transparent;")
        h.addWidget(eq)

        diff_lbl = _readonly_metric("0", accent, w=100)
        h.addWidget(diff_lbl)
        self._diff_labels.append((before_edit, after_edit, diff_lbl))
        return wrap

    def _sync_shop_before(self, text: str):
        """鏡射撿取楓幣「後」→ 商店收益「前」（拾完錢進商店，初始金額通常相同）"""
        if self._loading or self._shop_before_input.text() == text:
            return
        self._shop_before_input.setText(text)

    def _build_summary_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("sec_card")
        card.setStyleSheet(
            f"QFrame#sec_card {{ background: {T.BG_SURFACE};"
            f" border: 1px solid {T.BORDER};"
            f" border-radius: {T.R_LG}px; }}"
        )
        L = QVBoxLayout(card)
        L.setContentsMargins(T.S_LG, T.S_MD, T.S_LG, T.S_MD)
        L.setSpacing(T.S_SM)

        head = QHBoxLayout()
        head.setSpacing(T.S_SM)
        head.addWidget(IconBadge("trending-up", T.GREEN, 28))
        head.addWidget(T.make_label("本次收支總結", T.FONT_CARD_TITLE))
        head.addStretch()
        L.addLayout(head)

        # 指標橫排：總支出 | 總收入 | 淨收益
        metrics = QHBoxLayout()
        metrics.setSpacing(T.S_2XL)

        def add_metric(label: str, key: str, color: str):
            cell = QVBoxLayout()
            cell.setSpacing(2)
            lbl = QLabel(label)
            lbl.setStyleSheet(
                f"color: {T.TEXT_DIM}; font-size: 11px; background: transparent;"
            )
            cell.addWidget(lbl)
            val = QLabel("0")
            val.setStyleSheet(
                f"color: {color}; font-size: 18px; font-weight: 700;"
                f" background: transparent;"
            )
            cell.addWidget(val)
            wrap = QWidget()
            wrap.setLayout(cell)
            metrics.addWidget(wrap)
            self._summary_labels[key] = val

        add_metric("總支出", "expense", T.RED)
        add_metric("總收入", "income",  T.GREEN)
        add_metric("淨收益", "net",     T.YELLOW)
        metrics.addStretch()
        L.addLayout(metrics)

        return card

    # ════════════════════════════════════════════════════════
    # 資料流
    # ════════════════════════════════════════════════════════
    def _collect_form(self) -> dict:
        """UI → PotionFormData（供 Service 計算與序列化）"""
        by_kind = self._potions_by_kind()
        return {
            "hp_potions":       by_kind[potions.KIND_HP],
            "mp_potions":       by_kind[potions.KIND_MP],
            "combined_potions": by_kind[potions.KIND_BOTH],
            "mesos_start": _parse_int(self._mesos_start_input.text()),
            "mesos_end":   _parse_int(self._mesos_end_input.text()),
            "shop_before": _parse_int(self._shop_before_input.text()),
            "shop_after":  _parse_int(self._shop_after_input.text()),
            "item_rows":        self._item_section.get_rows_data(),
        }

    def _potions_by_kind(self) -> dict:
        """把單一藥水卡上的列，依每款藥水的分類分流成三份

        存檔格式從三張卡的時代就是 hp / mp / combined 三份清單，合併成一張卡
        之後仍照原樣存 —— 舊存檔才讀得回來，`PotionService` 也不用動。
        查不到分類的（使用者手改過名稱、或資料檔刪過的品項）歸到 HP，
        寧可分錯也不要在存檔時整列消失。
        """
        out = {potions.KIND_HP: [], potions.KIND_MP: [], potions.KIND_BOTH: []}
        for row in self._potion_section.get_rows_data():
            info = potions.info(row.get("name", ""))
            kind = (info or {}).get("kind")
            out.get(kind, out[potions.KIND_HP]).append(row)
        return out

    def _on_input_changed(self, *_):
        """所有輸入變更的單一匯流入口"""
        if self._loading:
            return
        self._recalc_all()
        self._schedule_autosave()

    def _recalc_all(self):
        """重算摘要、各區塊小計與每列衍生值"""
        form = self._collect_form()
        summary = PotionService.calc_summary(form)

        # 摘要面板
        for key in self._SUMMARY_KEYS:
            lbl = self._summary_labels.get(key)
            if lbl is None:
                continue
            value = summary.get(key, 0)
            if key == "income":
                lbl.setText(f"+{_fmt(value)}" if value else "+0")
            elif key == "expense":
                lbl.setText(f"-{_fmt(value)}" if value else "-0")
            else:
                lbl.setText(_fmt_signed(value))

        # 各區塊合計 + 每列衍生值（藥水支出 + 物品收入）
        self._potion_section.refresh_subtotal()
        self._item_section.refresh_subtotal()

        # 楓幣 / 商店 前後差（收入貢獻＝max(0, 後−前)，不顯示負值）
        for before_edit, after_edit, diff_lbl in self._diff_labels:
            gain = max(0, _parse_int(after_edit.text()) - _parse_int(before_edit.text()))
            diff_lbl.setText(f"+{_fmt(gain)}" if gain else "+0")

    # ════════════════════════════════════════════════════════
    # autosave
    # ════════════════════════════════════════════════════════
    def _schedule_autosave(self):
        if self._loading or self._service is None:
            return
        self._autosave_timer.start()

    def _do_autosave(self):
        if self._loading or self._service is None:
            return
        self._service.save_autosave(self._collect_form())

    def _try_load_autosave(self):
        """啟動時還原 autosave；無檔案則保留預設目錄畫面"""
        if self._service is None:
            return
        record = self._service.load_autosave()
        if not record:
            return

        self._loading = True
        try:
            self._restore_form(record)
        finally:
            self._loading = False

        self._recalc_all()
        toast = getattr(self.app, "toast", None)
        if toast is not None:
            toast.show("已還原上次編輯內容", "info")

    def _restore_form(self, data: dict):
        """把 dict（autosave 原檔或 deserialize 結果）逐欄填入 UI"""
        self._potion_section.clear()
        for potion_type in ("hp", "mp", "combined"):
            for row_data in (data.get(f"{potion_type}_potions") or []):
                self._potion_section.add_row(row_data)

        def _set(edit: QLineEdit, value):
            edit.setText("" if value in (None, 0, "", "0") else str(value))

        _set(self._mesos_start_input, data.get("mesos_start"))
        _set(self._mesos_end_input,   data.get("mesos_end"))
        _set(self._shop_before_input, data.get("shop_before"))
        _set(self._shop_after_input,  data.get("shop_after"))

        self._item_section.clear()
        for row_data in (data.get("item_rows") or []):
            self._item_section.add_row(row_data)

    # ════════════════════════════════════════════════════════
    # 紀錄 save/load
    # ════════════════════════════════════════════════════════
    def _on_save(self):
        dlg = PotionSaveDialogV2(self)
        if dlg.exec() != QDialog.DialogCode.Accepted or not dlg.name:
            return
        payload = PotionService.serialize(self._collect_form())
        ok = self.app.config_manager.save_potion_record(dlg.name, payload)
        toast = getattr(self.app, "toast", None)
        if toast is not None:
            toast.show(f"已儲存紀錄：{dlg.name}" if ok else "儲存失敗",
                       "info" if ok else "warn")

    def _on_load(self):
        dlg = PotionLoadDialogV2(self, self.app)
        if dlg.exec() != QDialog.DialogCode.Accepted or not dlg.selected_name:
            return
        record = self.app.config_manager.load_potion_record(dlg.selected_name)
        if not record:
            toast = getattr(self.app, "toast", None)
            if toast is not None:
                toast.show("載入失敗", "warn")
            return
        restored = PotionService.deserialize(record)
        self._loading = True
        try:
            self._restore_form(restored)
        finally:
            self._loading = False
        self._recalc_all()
        self._schedule_autosave()

    # ════════════════════════════════════════════════════════
    # 清除 / 重置
    # ════════════════════════════════════════════════════════
    def _on_clear(self):
        reply = QMessageBox.question(
            self, "確認清除",
            "確定要清空所有輸入嗎？\n（autosave 將在下次變動後覆寫）",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        self._loading = True
        try:
            self._clear_all_inputs()
        finally:
            self._loading = False
        self._recalc_all()
        self._schedule_autosave()

    def _on_reset_all(self):
        reply = QMessageBox.question(
            self, "確認全部重置",
            "確定要重置所有資料嗎？\n（autosave 也會一併刪除，且無法復原）",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        self._loading = True
        try:
            self._clear_all_inputs()
        finally:
            self._loading = False
        self._autosave_timer.stop()
        if self._service is not None:
            self._service.clear_autosave()
        self._recalc_all()

    def _clear_all_inputs(self):
        self._potion_section.clear()
        self._item_section.clear()
        for edit in (self._mesos_start_input, self._mesos_end_input,
                     self._shop_before_input, self._shop_after_input):
            edit.clear()
