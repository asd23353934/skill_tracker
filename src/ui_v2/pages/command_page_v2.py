"""
指令快速複製頁 — V2

列出 Artale 遊戲內常用聊天指令（按使用情境分組、常用置頂），每個一鍵複製到系統剪貼簿
（玩家切回遊戲貼上即可送出）。

需玩家名稱的指令（標 needs_name 者，如 交換 / 密語 / 邀請 / 封鎖）以「名稱 chips」呈現：
- 點擊某個名稱 chip → 立即把「指令模板填入該名稱」複製到剪貼簿（cmd.template 的 {name}）。
- chip 上另有專屬快捷鍵小 chip（見下方「指令快捷鍵」）、✎ 就地改名、× 刪除。
- 下方「新增名稱」輸入送出 → 複製「指令＋名稱」並把名稱保存為新 chip；空送出 → 複製
  「關鍵字＋單一尾空格」且不新增。

名單為「每個指令各自一份」，存於 config_user.json 的 settings.command_names（以指令 key 分組），
讀寫委派給 ConfigManager.get/add/remove/rename_command_name；升級相容舊共用 command_recent_names。

指令按使用情境分組定義於 _GROUPS（再攤平為 _COMMANDS 供共用）；增刪指令或調整分組／順序只需改 _GROUPS。

## 搜尋

頁首搜尋框即時過濾（關鍵字比對指令關鍵字 / 用途說明 / 分組名 / 該指令已記住的名稱，
所以搜玩家名稱可以找出「對他用過哪些指令」）。開頭的 `/` 會被忽略，打「/邀請」或
「邀請」都找得到。Ctrl+F 聚焦、Esc 清空、Enter 直接複製第一筆（語意同該指令的快捷鍵，
needs_name 取最近使用的名稱）。

版面是**統一的兩欄網格**（`_build_group_body`）：所有卡片都兩兩並排，不因指令型別改變
排法。唯一的規則是不跨型別配對 —— 需名稱的卡片比 no-arg 卡片高一倍，湊成同一列會逼得
矮的那張拉長留白。順序完全照 `_GROUPS`，不重排。

過濾走 `_rebuild_list()` 整份重建而不是 show/hide：卡片兩兩併排，單獨隱藏其中
一張會在列裡留下洞。重建會回收所有卡片，所以 `_hotkey_chips` / `_needs_name_cards`
兩份對照務必一併清空，否則 `refresh_hotkey_badges()` 會踩到已刪除的 C++ 物件。

## 指令快捷鍵（獨立命名空間，僅供快速複製；分指令層級 / 名稱層級兩層）

每個指令卡右側都有快捷鍵 chip（指令層級）：點值鍵進入捕捉模式（沿用 HotkeyManager），
點 ↺ 清除。needs_name 指令的每個名稱 chip 另外還有自己專屬的快捷鍵 chip（名稱層級），
可以幫「123」「456」等不同名稱各自綁一把鍵，觸發時不看 MRU、固定複製那個名稱。

兩層綁定存於 config_user.json：
    settings.command_hotkeys      = {cmd_key: KEY}         指令層級（MRU 觸發）
    settings.command_name_hotkeys = {cmd_key: {name: KEY}} 名稱層級（固定名稱）
兩層共用同一份按鍵去重池（設定其中一筆會清掉另一層裡值相同的按鍵），確保同一實體按鍵
在指令命名空間裡只對應唯一觸發目標；改名會把該名稱的專屬快捷鍵一併遷移，刪除名稱會
連帶清除其快捷鍵，避免孤兒綁定。

指令命名空間與技能是各自獨立的 —— 同一按鍵可分別綁在技能與指令上，不互相清除；
實際觸發時 HotkeyManager 也不互斥：同一按鍵若兩邊都命中，技能與指令會一起觸發，
不會因為某個命名空間先命中就略過另一個。

按下快捷鍵＝觸發一次「複製」：no-name 指令複製固定文字；needs_name 指令層級快捷鍵
複製最近使用的名稱（無存過名稱則複製「關鍵字＋尾空格」）；名稱層級快捷鍵固定複製
綁定當下的那個名稱。皆與點擊卡片上的複製鈕 / 名稱 chip 行為一致。
快捷鍵觸發的複製額外彈出 `CommandCopyFlashV2`（螢幕最上層、綠底「已複製：<內容>」、
淡入淡出自動關閉）—— 觸發當下使用者通常切在遊戲視窗，看不到主視窗裡的 in-app toast。

頁首「編輯快捷鍵」勾選框控制快捷鍵設定鈕的顯示：關閉時（預設）只顯示**已綁定**的按鍵，
未綁定的 chip 整個藏起來、已綁定的也收起 ↺；勾選後全部現身。24 張卡各掛一組「未設 + ↺」
對多數使用者是純噪音，而且讓名稱 chip 旁邊多兩顆鈕容易點錯。這是暫時的模式、不持久化，
每次啟動都從關閉開始。

頁首「啟用快捷鍵觸發」勾選框（settings.command_hotkeys_enabled，預設開啟）是總開關：
關閉後 HotkeyManager 比對按鍵時整個跳過指令命名空間，任何指令快捷鍵按下都不會觸發
複製，但設定／清除快捷鍵本身不受影響，重新勾選立刻生效。

頁首「顯示快捷鍵小窗」勾選框可開關 `CommandHotkeyOverlayV2`：透明浮動小窗列出目前所有
「按鍵 → 指令」對照，供切回遊戲時參考；小窗自己的 X 關閉會回呼同步取消勾選。勾選狀態
存在 settings.command_hotkey_overlay_enabled，啟動時還原（勾選中則自動把小窗開回來）。

提示列右側「重置名稱」／「全部重置按鍵」為危險操作，點擊一律先跳 QMessageBox 確認，
按「是」才真的執行：
    重置名稱     → 清空所有指令記住的名稱（command_names），連帶清除其專屬快捷鍵
    全部重置按鍵 → 清空指令命名空間所有快捷鍵（指令層級 + 每個名稱的專屬快捷鍵）

名稱 chip 上的 × 同樣會先確認 —— 它刪的是單一名稱（連帶該名稱的專屬快捷鍵），
一樣沒有復原。chip 上的 ✎ / × 是 24×24（WCAG 2.5.8 AA 的最小點擊目標），
兩者中心距離 28px；原本 18×18、中心距離 22px，瞄改名按到刪除是真的會發生。
兩者互不影響對方（重置名稱不動指令層級快捷鍵；全部重置按鍵不動已記住的名稱清單）。

本頁面建構時會自我註冊到 `app.command_page`，供 HotkeyManager 捕捉完成後查表 / 觸發回呼。

建構參數：
    CommandPageV2(parent, app=None)
        app 提供 config_manager（名稱 / 快捷鍵 CRUD）/ hotkey_manager（捕捉快捷鍵）/
            toast（複製回饋）
        app=None 仍可渲染（純預覽；複製到剪貼簿可用，名稱 CRUD / 快捷鍵靜默略過）
"""

import logging
from dataclasses import dataclass

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QFrame, QLabel,
    QScrollArea, QApplication, QLineEdit, QPushButton, QCheckBox, QMessageBox,
)
from PySide6.QtCore import Qt, QSize, QTimer
from PySide6.QtGui import QKeySequence, QShortcut

from src.ui_v2.theme_v2 import V2Theme as T
from src.ui_v2.lucide import lucide_icon
from src.ui_v2.components import (
    make_primary_button, IconBadge, StatusChip, icon_button,
    clear_layout_widgets,
)
from src.ui_v2.flow_layout import FlowLayout
from src.ui_v2.pages.skill_card_v2 import InputChip
from src.ui_v2.pages.command_hotkey_overlay_v2 import (
    CommandHotkeyOverlayV2, CommandCopyFlashV2,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Command:
    """單一指令定義（資料驅動：增刪指令只動 _GROUPS）"""
    key: str            # 唯一識別
    label: str          # 卡片顯示的指令關鍵字（需參數者不含 {name}）
    template: str       # 複製用模板；需參數者含 {name} 佔位
    description: str    # 用途說明
    needs_name: bool    # 是否需要玩家名稱參數
    name_hint: str = ""  # 名稱輸入框 placeholder；空字串 fallback 到 _NAME_PLACEHOLDER_GENERIC


@dataclass(frozen=True)
class _Group:
    """單一分組定義：標題 + 分組標頭 icon/色彩 + 指令清單"""
    title: str
    glyph: str    # lucide icon 檔名（src/ui_v2/icons/{glyph}.svg）
    accent: str   # V2Theme 色票
    commands: list[_Command]


# ── 指令目錄（按使用情境分組；分組順序＝頁面呈現順序，常用置頂）──
# 增刪指令或調整分組／順序，只動這份 _GROUPS；分組標頭 icon/色彩與標題同放一處，
# 不需要另外維護一份用標題字串對照的表。
_GROUPS: list[_Group] = [
    _Group("常用", "star", T.YELLOW, [
        _Command("party_invite", "/邀請組隊", "/邀請組隊 {name}", "邀請指定玩家加入隊伍（限隊長使用）", True),
        _Command("party_kick", "/踢出隊伍", "/踢出隊伍 {name}", "將指定玩家從隊伍中踢出（限隊長使用）", True),
        _Command("marker", "/箭頭", "/箭頭", "頭頂顯示箭頭標記，Boss 戰找自己很好用", False),
        _Command("hidefx", "/關閉", "/關閉", "關閉其他玩家的攻擊特效與音效，畫面清爽", False),
        _Command("reply", "/回覆", "/回覆", "秒回最後一封密語（也可打 /r）", False),
        _Command("firework", "/放煙火", "/放煙火", "放煙火慶祝（強化成功必備）", False),
    ]),
    _Group("交易 / 私訊", "coins", T.BLUE, [
        _Command("trade", "/交換", "/交換 {name}", "遠距交易指定玩家（免擠自由市場）", True),
        _Command("whisper", "/密語", "/密語 {name}", "私訊指定玩家（名稱需含 #代碼，如 Apple#aSqOX）", True,
                 name_hint="輸入玩家名稱（含 #代碼）後按複製"),
        _Command("find", "/搜尋", "/搜尋 {name}", "尋找同頻道的指定玩家", True),
    ]),
    _Group("聊天頻道", "globe", T.CYAN, [
        _Command("all_chat", "/全體", "/全體", "切換為全體聊天（向頻道內所有玩家發送）", False),
        _Command("area_chat", "/地區", "/地區", "切換為地區聊天（向同張地圖內的玩家發送）", False),
        _Command("party_chat", "/隊伍", "/隊伍", "切換為隊伍聊天（發送給隊員）", False),
        _Command("guild_chat", "/公會", "/公會", "切換為公會聊天（發送給公會成員）", False),
    ]),
    _Group("隊伍 / 公會", "user", T.GREEN, [
        _Command("party_create", "/建立隊伍", "/建立隊伍", "建立一個隊伍", False),
        _Command("party_leave", "/退出隊伍", "/退出隊伍", "離開目前的隊伍", False),
        _Command("guild_invite", "/邀請進入公會", "/邀請進入公會 {name}", "邀請指定玩家加入公會（限公會長可用）", True),
    ]),
    _Group("封鎖", "eye-off", T.RED, [
        _Command("block", "/封鎖", "/封鎖 {name}", "封鎖指定玩家的聊天內容", True),
        _Command("unblock", "/解除封鎖", "/解除封鎖 {name}", "解除對指定玩家的聊天封鎖", True),
    ]),
    # PURPLE 當分組色時，數量 chip 的對比只有 4.29:1 —— chip 的底是
    # alpha(accent,38) 疊在頁面底上，算出來就是這個數，過不了 WCAG AA。
    # PINK 在同樣算法下是 5.18:1，語意上「特殊／稀有」也還算貼近雜項組。
    _Group("其他", "settings", T.PINK, [
        _Command("location", "/位置", "/位置", "確認目前地圖的位置情況", False),
        _Command("leave_raid", "/離開突擊", "/離開突擊", "離開突擊地圖（限突擊中使用）", False),
        _Command("leave_practice_raid", "/離開練習突擊", "/離開練習突擊", "離開突擊練習地圖（僅限突擊練習中使用）", False),
        _Command("clear_chat", "/刪除聊天", "/刪除聊天", "刪除所有聊天紀錄", False),
        _Command("desummon", "/刪除召喚獸", "/刪除召喚獸", "刪除召喚獸（僅限三眼章魚）", False),
        _Command("help", "/幫助", "/幫助", "查看聊天指令清單", False),
    ]),
]

# 攤平為單一指令清單（共用；保留向後相容）
_COMMANDS: list[_Command] = [cmd for g in _GROUPS for cmd in g.commands]

_NAME_PLACEHOLDER_GENERIC = "輸入玩家名稱後按複製，會記住"


# ════════════════════════════════════════════════════════════
# _NameChip — 單一名稱 chip（點本體複製 / ✎ 改名 / × 刪除）
# ════════════════════════════════════════════════════════════

class _ChipLineEdit(QLineEdit):
    """chip 就地編輯用輸入框：Esc 取消編輯（透過 callback）"""

    def __init__(self, text: str, on_cancel):
        super().__init__(text)
        self._on_cancel = on_cancel

    def keyPressEvent(self, e):  # noqa: N802
        if e.key() == Qt.Key.Key_Escape:
            self._on_cancel()
            return
        super().keyPressEvent(e)


class _NameChip(QFrame):
    """名稱 chip：點本體 → 複製；快捷鍵 chip → 此名稱專屬按鍵；✎ → 就地改名；× → 刪除。

    複製／改名／刪除委派給 callback（由 _NeedsNameCard 提供）：
        on_copy(name) / on_delete(name) / on_rename(old, new)
    改名／刪除後由上層重建 chips，本 widget 會被回收。

    快捷鍵委派給 page（cmd_key + name 是此 chip 在指令快捷鍵命名空間裡的唯一識別）：
        page.get_name_hotkey / begin_name_hotkey_capture / reset_name_hotkey。
        HotkeyManager 捕捉完成後透過 _NeedsNameCard.refresh_all_hotkeys()（走自己
        持有的 _chips_flow）反查到這個 chip 刷新，本身不需要向 page 額外註冊。
    """

    def __init__(self, name: str, cmd_key: str, page: "CommandPageV2",
                 on_copy, on_delete, on_rename):
        super().__init__()
        self._name = name
        self._cmd_key = cmd_key
        self._page = page
        self._on_copy = on_copy
        self._on_delete = on_delete
        self._on_rename = on_rename
        self._editing = False
        self._committed = False

        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(
            f"QFrame {{ background: {T.BG_INPUT}; border: 1px solid {T.BORDER};"
            f" border-radius: {T.R_SM}px; }}"
            f"QFrame:hover {{ border-color: {T.ORANGE}; }}"
        )

        lay = QHBoxLayout(self)
        lay.setContentsMargins(T.S_SM, 2, 4, 2)
        lay.setSpacing(4)

        self._label = QLabel(name)
        self._label.setTextFormat(Qt.TextFormat.PlainText)
        self._label.setToolTip("點擊複製此名稱的指令")
        self._label.setStyleSheet(
            f"color: {T.TEXT_HI}; background: transparent; font-size: 12px;"
            f" font-weight: 600;")
        lay.addWidget(self._label)

        self._edit = _ChipLineEdit(name, self._cancel_edit)
        self._edit.setFixedHeight(20)
        self._edit.setMinimumWidth(120)
        self._edit.setStyleSheet(
            f"QLineEdit {{ color: {T.TEXT_HI}; background: {T.BG_SURFACE};"
            f" border: 1px solid {T.ORANGE}; border-radius: {T.R_SM}px;"
            f" padding: 0 4px; font-size: 12px; }}")
        self._edit.returnPressed.connect(self._commit_edit)
        self._edit.editingFinished.connect(self._on_edit_finished)
        self._edit.hide()
        lay.addWidget(self._edit)

        self._hk_chip = InputChip("", reset_tooltip="清除此名稱的快捷鍵", value_w=40, h=18)
        self._hk_chip.value_btn.setToolTip("設定此名稱專屬的快捷鍵")
        self._hk_chip.value_btn.clicked.connect(self._on_begin_hotkey)
        self._hk_chip.reset_btn.clicked.connect(self._on_reset_hotkey)
        lay.addWidget(self._hk_chip)
        self.refresh_hotkey()

        self._edit_btn = self._mini_btn("pencil", "改名", T.TEXT_DIM, self._enter_edit)
        lay.addWidget(self._edit_btn)
        self._del_btn = self._mini_btn("x", "刪除", T.TEXT_DIM, self._on_delete_clicked,
                                       hover_red=True)
        lay.addWidget(self._del_btn)

    # ── 此名稱專屬快捷鍵 ──
    def refresh_hotkey(self):
        hk = self._page.get_name_hotkey(self._cmd_key, self._name)
        self._hk_chip.value_btn.setText(hk if hk else "設鍵")
        self._hk_chip.set_accent(T.YELLOW if hk else None)
        edit = self._page.hotkey_edit_mode()
        self._hk_chip.setVisible(edit or bool(hk))
        self._hk_chip.reset_btn.setVisible(edit)

    def _on_begin_hotkey(self):
        self._page.begin_name_hotkey_capture(self._cmd_key, self._name)

    def _on_reset_hotkey(self):
        self._page.reset_name_hotkey(self._cmd_key, self._name)
        self.refresh_hotkey()

    # WCAG 2.5.8 (AA) 的最小點擊目標是 24×24。原本是 18×18、彼此只隔 4px，
    # 中心距離 22px —— 連「間距例外」（未達 24 的目標彼此中心需 ≥24）都不過。
    # ✎ 和 × 緊鄰，瞄改名卻按到刪除是真的會發生，而刪除沒有復原。
    MINI_BTN = 24

    def _mini_btn(self, icon: str, tip: str, color: str, slot, hover_red: bool = False):
        """chip 上的無框迷你圖示鈕（樣式實作在 components.icon_button）"""
        b = icon_button(icon, tip, size=self.MINI_BTN, icon_size=13, color=color,
                        hover_red=hover_red)
        b.clicked.connect(slot)
        return b

    # ── 互動 ──
    def mousePressEvent(self, e):  # noqa: N802
        # 編輯中或點到子按鈕時不觸發複製（按鈕會自行消化點擊）
        if not self._editing and e.button() == Qt.MouseButton.LeftButton:
            self._on_copy(self._name)
        super().mousePressEvent(e)

    def _on_delete_clicked(self):
        """刪除前先確認 —— 這個動作沒有復原，而且會連帶清掉該名稱的專屬快捷鍵

        與本頁「重置名稱」「全部重置按鍵」同樣用 QMessageBox，行為一致。
        """
        reply = QMessageBox.question(
            self, "確認刪除",
            f"確定要刪除「{self._name}」嗎？\n"
            "（若有設定此名稱專屬的快捷鍵，會一併清除）",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._on_delete(self._name)

    def _enter_edit(self):
        self._editing = True
        self._label.hide()
        self._edit_btn.hide()
        self._del_btn.hide()
        self._edit.setText(self._name)
        self._edit.show()
        self._edit.setFocus()
        self._edit.selectAll()

    def _cancel_edit(self):
        """Esc：放棄編輯，還原顯示（不改名）"""
        if not self._editing:
            return
        self._editing = False
        self._edit.hide()
        self._label.show()
        self._edit_btn.show()
        self._del_btn.show()

    def _on_edit_finished(self):
        # 失焦：視為取消（只有 Enter 才提交），避免誤改
        if self._editing:
            self._cancel_edit()

    def _commit_edit(self):
        if self._committed:
            return
        self._committed = True
        self._editing = False
        new = self._edit.text().strip()
        # 交給上層處理改名＋重建（本 widget 即將被回收）
        self._on_rename(self._name, new)


# ════════════════════════════════════════════════════════════
# _NeedsNameCard — 需玩家名稱指令卡（名稱 chips ＋ 新增輸入）
# ════════════════════════════════════════════════════════════

class _NeedsNameCard(QFrame):
    """需玩家名稱指令的卡片：上方關鍵字＋說明、中段名稱 chips、下方新增輸入。"""

    def __init__(self, cmd: _Command, page: "CommandPageV2"):
        super().__init__()
        self._cmd = cmd
        self._page = page
        self.setStyleSheet(
            f"QFrame {{ background: {T.BG_ELEVATED}; border: 1px solid {T.BORDER};"
            f" border-radius: {T.R_SM}px; }}")

        root = QVBoxLayout(self)
        root.setContentsMargins(T.S_MD, T.S_SM, T.S_MD, T.S_SM)
        root.setSpacing(T.S_XS)

        # 上：關鍵字 + 說明（左）／快捷鍵 chip（右）
        head_row = QHBoxLayout()
        head_row.setSpacing(T.S_SM)
        head = QVBoxLayout()
        head.setSpacing(1)
        cmd_lbl = QLabel(cmd.label)
        cmd_lbl.setTextFormat(Qt.TextFormat.PlainText)
        cmd_lbl.setStyleSheet(
            f"color: {T.TEXT_HI}; background: transparent; font-size: 13px; font-weight: 700;")
        head.addWidget(cmd_lbl)
        desc = QLabel(cmd.description)
        desc.setTextFormat(Qt.TextFormat.PlainText)
        desc.setWordWrap(True)
        desc.setStyleSheet(f"color: {T.TEXT}; background: transparent; font-size: 11px;")
        head.addWidget(desc)
        head_row.addLayout(head, 1)
        head_row.addWidget(page._make_hotkey_chip(cmd))
        root.addLayout(head_row)

        # 同一列的兩張卡會被拉成一樣高（其中一張有名稱 chips、另一張沒有就會
        # 差一截）。沒有這個 stretch 的話，多出來的高度會平均分給每個子元件 ——
        # 標題與說明之間被撐開一道縫，看起來像壞掉。
        # 放在這裡讓「標題列貼上緣、chips 與輸入列貼下緣」，兩張卡的標題對齊、
        # 輸入框也對齊。
        root.addStretch()

        # 中：名稱 chips（FlowLayout 自動換行）
        self._chips_host = QWidget()
        self._chips_host.setStyleSheet("background: transparent;")
        self._chips_flow = FlowLayout(self._chips_host, margin=0, h_spacing=6, v_spacing=6)
        root.addWidget(self._chips_host)

        # 下：新增名稱輸入 + 新增並複製鈕
        add_row = QHBoxLayout()
        add_row.setSpacing(T.S_SM)
        self._input = QLineEdit()
        self._input.setFixedHeight(32)
        self._input.setStyleSheet(
            f"QLineEdit {{ color: {T.TEXT_HI}; background: {T.BG_INPUT};"
            f" border: 1px solid {T.BORDER}; border-radius: {T.R_SM}px;"
            f" padding: 0 8px; font-size: 13px; }}"
            f"QLineEdit:focus {{ border-color: {T.ORANGE}; }}")
        self._input.setPlaceholderText(cmd.name_hint or _NAME_PLACEHOLDER_GENERIC)
        # 原本上面還有一列「尚無常用名稱，於下方輸入後按『複製』即記住」，
        # 跟這個 placeholder 講的是同一件事，8 張需名稱卡各佔掉一列。
        self._input.setToolTip("輸入後按「新增並複製」，這個名稱會記下來，下次直接點即可")
        self._input.returnPressed.connect(self._on_add_submit)
        add_row.addWidget(self._input, 1)

        copy_btn = make_primary_button("新增並複製", padding="0 16px", weight=700, height=32)
        copy_btn.setIcon(lucide_icon("copy", "#ffffff", 14, stroke=2.0))
        copy_btn.setIconSize(QSize(14, 14))
        copy_btn.clicked.connect(self._on_add_submit)
        add_row.addWidget(copy_btn)
        root.addLayout(add_row)

        page._needs_name_cards[cmd.key] = self
        self.reload_chips()

    # ── chips ──
    def reload_chips(self):
        """清空並依目前名單重建 chips"""
        while self._chips_flow.count():
            item = self._chips_flow.takeAt(0)
            w = item.widget() if item is not None else None
            if w is not None:
                w.setParent(None)   # 立即脫離父層（deleteLater 為非同步，避免殘留 chip）
                w.deleteLater()
        names = self._page.names_for(self._cmd.key)
        for name in names:
            self._chips_flow.addWidget(
                _NameChip(name, self._cmd.key, self._page,
                          self._on_chip_copy, self._on_chip_delete, self._on_chip_rename)
            )
        self._chips_host.setVisible(bool(names))
        self._chips_host.setVisible(bool(names))

    def refresh_all_hotkeys(self):
        """HotkeyManager 捕捉指令快捷鍵完成後呼叫：重整這張卡片目前所有名稱 chip 的按鍵顯示

        直接走自己持有的 _chips_flow（reload_chips 建立的存活 widget），
        不需要另外向 page 註冊一份 (cmd_key, name) → chip 的對照表。
        """
        for i in range(self._chips_flow.count()):
            item = self._chips_flow.itemAt(i)
            w = item.widget() if item is not None else None
            if w is not None:
                w.refresh_hotkey()

    def _on_chip_copy(self, name: str):
        self._page.copy_with_name(self._cmd, name)
        self.reload_chips()   # 使用後 MRU 置前，重排 chips

    def _on_chip_delete(self, name: str):
        self._page.delete_name(self._cmd.key, name)
        self.reload_chips()

    def _on_chip_rename(self, old: str, new: str):
        self._page.rename_name(self._cmd.key, old, new)
        self.reload_chips()

    def _on_add_submit(self):
        name = self._input.text().strip()
        self._page.copy_and_remember(self._cmd, name)
        self._input.clear()
        self.reload_chips()


class CommandPageV2(QWidget):
    """指令快速複製頁 — V2"""

    def __init__(self, parent, app=None):
        super().__init__(parent)
        self.app = app
        self._hotkey_chips: dict[str, InputChip] = {}
        self._needs_name_cards: dict[str, "_NeedsNameCard"] = {}
        self._hotkey_overlay: CommandHotkeyOverlayV2 | None = None
        self._copy_flash: CommandCopyFlashV2 | None = None
        # 搜尋狀態：_rebuild_list() 會用到，必須在 _build() 之前就位
        self._keyword = ""
        # 快捷鍵編輯模式：關閉時只顯示「已綁定」的 chip，未綁定的整個藏起來。
        # 24 張卡各掛一組「未設 + ↺」，但多數使用者只綁幾個鍵或完全不綁 ——
        # 平時那是純噪音，還讓名稱 chip 旁邊多兩顆鈕容易點錯。
        # 刻意不持久化：這是個暫時的模式，不是偏好設定。
        self._hotkey_edit = False
        self._visible_cmds: list[_Command] = []
        self._build()
        if app is not None:
            # 自我註冊：HotkeyManager 捕捉指令快捷鍵完成後走 app.command_page 查表 / 觸發
            app.command_page = self
        if self._overlay_cb.isChecked():
            # 啟動時還原小窗：頁面是在主視窗 show 之前建的，延到事件迴圈起來再開
            QTimer.singleShot(0, self, self._open_hotkey_overlay)

    # ── UI ──
    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(T.S_2XL, T.S_SM, T.S_2XL, T.S_2XL)
        root.setSpacing(T.S_LG)

        title_row = QHBoxLayout()
        title_row.setSpacing(T.S_SM)
        title_row.addWidget(T.make_label("指令", T.FONT_SECTION))

        # 搜尋：24 個指令分散在 6 組，沒有它就得先想起指令在哪一組再捲過去
        self._search = _ChipLineEdit("", self._clear_search)   # Esc → 清空
        self._search.setPlaceholderText("搜尋指令、說明或已記住的名稱…（Ctrl+F）")
        self._search.setFixedHeight(26)
        self._search.setFixedWidth(300)
        self._search.setClearButtonEnabled(True)
        self._search.setToolTip(
            "輸入關鍵字即時過濾；Enter 直接複製第一筆、Esc 清空")
        self._search.setStyleSheet(
            f"QLineEdit {{ color: {T.TEXT_HI}; background: {T.BG_INPUT};"
            f" border: 1px solid {T.BORDER}; border-radius: {T.R_SM}px;"
            f" padding: 0 10px; font-size: 12px; }}"
            f"QLineEdit:focus {{ border-color: {T.ORANGE}; }}")
        self._search.textChanged.connect(lambda _: self._filter_timer.start())
        self._search.returnPressed.connect(self._copy_first_match)
        title_row.addSpacing(T.S_MD)
        title_row.addWidget(self._search)

        # 打字過程（尤其中文 IME 組字）不要每個字都重建整份清單
        self._filter_timer = QTimer(self)
        self._filter_timer.setSingleShot(True)
        self._filter_timer.setInterval(150)
        self._filter_timer.timeout.connect(self._apply_search)

        # 預設的 WindowShortcut 代表在任何一頁按 Ctrl+F 都會打到這裡
        # （頁面都活在同一個 QStackedWidget 裡，只是沒顯示）—— 所以
        # _focus_search 自己再確認一次目前是不是這一頁。
        QShortcut(QKeySequence.StandardKey.Find, self, self._focus_search)

        title_row.addStretch()

        self._hotkey_edit_cb = QCheckBox("編輯快捷鍵")
        self._hotkey_edit_cb.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hotkey_edit_cb.setToolTip(
            "顯示每個指令／名稱的快捷鍵設定鈕；平時只顯示已綁定的按鍵")
        self._hotkey_edit_cb.setStyleSheet(
            f"QCheckBox {{ color: {T.TEXT}; background: transparent;"
            f" font-size: 12px; spacing: 4px; }}"
        )
        self._hotkey_edit_cb.toggled.connect(self._on_toggle_hotkey_edit)
        title_row.addWidget(self._hotkey_edit_cb)

        self._enabled_cb = QCheckBox("啟用快捷鍵觸發")
        self._enabled_cb.setCursor(Qt.CursorShape.PointingHandCursor)
        self._enabled_cb.setToolTip("關閉後，任何指令快捷鍵按下都不會觸發複製；仍可正常設定／清除快捷鍵，重新啟用立刻生效")
        self._enabled_cb.setStyleSheet(
            f"QCheckBox {{ color: {T.TEXT}; background: transparent;"
            f" font-size: 12px; spacing: 4px; }}"
        )
        cm = self._cm()
        self._enabled_cb.setChecked(cm.get_command_hotkeys_enabled() if cm is not None else True)
        self._enabled_cb.toggled.connect(self._on_toggle_hotkeys_enabled)
        title_row.addWidget(self._enabled_cb)

        self._overlay_cb = QCheckBox("顯示快捷鍵小窗")
        self._overlay_cb.setCursor(Qt.CursorShape.PointingHandCursor)
        self._overlay_cb.setToolTip("開啟一個透明浮動小窗，列出目前設定了哪些「按鍵→指令」，切回遊戲時可對照")
        self._overlay_cb.setStyleSheet(
            f"QCheckBox {{ color: {T.TEXT}; background: transparent;"
            f" font-size: 12px; spacing: 4px; }}"
        )
        # 還原上次的勾選狀態：先設外觀、再接訊號 —— 這時還沒人在聽 toggled，
        # 不會誤觸開窗（小窗本體留到 __init__ 收尾後再開，避免主視窗還沒 show
        # 就先冒出一個置頂小窗）。同 _enabled_cb 的寫法。
        self._overlay_cb.setChecked(
            cm.get_command_hotkey_overlay_enabled() if cm is not None else False)
        self._overlay_cb.toggled.connect(self._on_toggle_hotkey_overlay)
        title_row.addWidget(self._overlay_cb)
        root.addLayout(title_row)

        hint_row = QHBoxLayout()
        hint_row.setSpacing(T.S_SM)
        hint = QLabel("點「複製」或名稱小塊把指令複製到剪貼簿，切回遊戲貼上即可送出。")
        hint.setTextFormat(Qt.TextFormat.PlainText)
        hint.setStyleSheet(f"color: {T.TEXT}; background: transparent; font-size: 12px;")
        hint_row.addWidget(hint)
        hint_row.addStretch()
        hint_row.addWidget(self._make_danger_btn("重置名稱", "確定要清除所有指令記住的名稱嗎？\n"
                                                  "（含每個名稱的專屬快捷鍵，此動作無法復原）",
                                                  self._on_reset_all_names))
        hint_row.addWidget(self._make_danger_btn("全部重置按鍵", "確定要清除所有指令快捷鍵嗎？\n"
                                                  "（指令層級與每個名稱的專屬快捷鍵都會清空，此動作無法復原）",
                                                  self._on_reset_all_hotkeys))
        root.addLayout(hint_row)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        host = QWidget()
        self._list_col = QVBoxLayout(host)
        self._list_col.setContentsMargins(0, 0, 0, 0)
        self._list_col.setSpacing(T.S_XS)
        self._rebuild_list()
        scroll.setWidget(host)
        root.addWidget(scroll, 1)

    # ── 搜尋 ──
    def _focus_search(self):
        """Ctrl+F：聚焦搜尋框。只在這一頁顯示中時才動作（見 _build 的註解）"""
        if not self.isVisible():
            return
        self._search.setFocus()
        self._search.selectAll()

    def _clear_search(self):
        """Esc：清空關鍵字並放掉焦點（清空本身會觸發重建）"""
        if self._search.text():
            self._search.clear()
        else:
            self._search.clearFocus()

    def _apply_search(self):
        """關鍵字真的變了才重建 —— 重建會回收 _NeedsNameCard，
        連帶清掉使用者可能正在那些輸入框裡打到一半的名稱。
        """
        keyword = self._search.text().strip().lstrip("/").lower()
        if keyword == self._keyword:
            return
        self._keyword = keyword
        self._rebuild_list()

    def _rank(self, cmd: _Command, group: _Group) -> int | None:
        """關鍵字命中哪個欄位；回 None ＝ 不命中。數字小的排前面

        分級的理由：打「密語」時想要的是 `/密語`，不是說明裡寫著
        「秒回最後一封密語」的 `/回覆`。不分級就會被說明命中的洗到前面，
        Enter 直接複製的那一筆也會抓錯。
        """
        kw = self._keyword
        if not kw:
            return 0
        if kw in cmd.label.lower():
            return 0                                    # 指令本身
        if cmd.needs_name and any(kw in n.lower() for n in self.names_for(cmd.key)):
            return 1                                    # 記住的名稱
        if kw in group.title.lower():
            return 2                                    # 分組名
        if kw in cmd.description.lower():
            return 3                                    # 用途說明
        return None

    def _ranked_hits(self) -> list[_Command]:
        """搜尋模式用的扁平結果：依命中層級排序，同級維持 _GROUPS 原順序"""
        scored: list[tuple[int, int, _Command]] = []
        seq = 0
        for group in _GROUPS:
            for cmd in group.commands:
                rank = self._rank(cmd, group)
                if rank is not None:
                    scored.append((rank, seq, cmd))
                seq += 1
        scored.sort(key=lambda t: (t[0], t[1]))
        return [cmd for _, _, cmd in scored]

    def _rebuild_list(self):
        """依目前關鍵字重建整份清單（空組不顯示；全無命中顯示提示）

        重建而非 show/hide：no-arg 卡片是兩兩併排的，單獨隱藏其中一張會
        在列裡留下一個洞，還得自己重排配對 —— 直接重建反而單純。
        24 個指令的量級，重建成本可以忽略。
        """
        clear_layout_widgets(self._list_col)
        # 這兩份對照持有的是剛被回收的 widget，不清掉之後 refresh 會踩到
        # 已刪除的 C++ 物件（RuntimeError）
        self._hotkey_chips.clear()
        self._needs_name_cards.clear()
        self._visible_cmds = []

        if self._keyword:
            # 搜尋模式：攤平成一份依相關度排序的清單。
            # 維持分組會讓「最相關的那筆」不一定在最上面，Enter 要複製哪一筆
            # 也就說不清楚 —— 搜尋時相關度比分類重要。
            hits = self._ranked_hits()
            self._visible_cmds = hits
            if hits:
                self._list_col.addWidget(self._build_search_header(len(hits)))
                self._list_col.addWidget(self._build_group_body(hits))
        else:
            first = True
            for group in _GROUPS:
                self._list_col.addWidget(
                    self._build_group_header(group, len(group.commands), first=first))
                self._list_col.addWidget(self._build_group_body(group.commands))
                self._visible_cmds.extend(group.commands)
                first = False

        if not self._visible_cmds:
            empty = QLabel(f"找不到符合「{self._search.text().strip()}」的指令")
            empty.setTextFormat(Qt.TextFormat.PlainText)
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet(
                f"color: {T.TEXT}; background: transparent; font-size: 13px;"
                f" padding: 40px 0;")
            self._list_col.addWidget(empty)

        self._list_col.addStretch()

    def _copy_first_match(self):
        """搜尋框按 Enter：直接複製第一筆結果，不必再動滑鼠

        語意與按下該指令的快捷鍵一致（needs_name 取最近使用的名稱），
        只是不彈螢幕級 flash —— 此時使用者就在 app 裡，in-app toast 看得到。
        """
        if not self._visible_cmds:
            return
        cmd = self._visible_cmds[0]
        if cmd.needs_name:
            names = self.names_for(cmd.key)
            if names:
                self.copy_with_name(cmd, names[0])
                card = self._needs_name_cards.get(cmd.key)
                if card is not None:
                    card.reload_chips()
            else:
                self._copy(cmd.template.format(name=""))
        else:
            self._copy(cmd.template)

    def _build_search_header(self, count: int) -> QWidget:
        """搜尋模式的標頭：沿用分組標頭的視覺語言，但標的是結果筆數"""
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(T.S_XS, 0, 0, 1)
        h.setSpacing(T.S_SM)
        h.addWidget(IconBadge("search", T.TEXT, 22))
        h.addWidget(T.make_label("搜尋結果", T.FONT_LABEL, T.TEXT))
        h.addWidget(StatusChip(str(count), T.TEXT))
        h.addWidget(T.make_label("Enter 複製第一筆", T.FONT_CAPTION, T.TEXT))
        h.addStretch()
        return row

    def _build_group_header(self, group: _Group, count: int,
                            first: bool = False) -> QWidget:
        """分組標頭：IconBadge + 標題 + 數量 chip（比照 skill_column_v2 的欄位標頭語言）

        count 是**目前顯示**的筆數（搜尋過濾後），不是分組的總數 ——
        過濾完還標原本的總數會對不上下面看到的卡片。
        非首組上方留白以區隔分組。
        """
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(T.S_XS, 0 if first else T.S_SM, 0, 1)
        h.setSpacing(T.S_SM)
        h.addWidget(IconBadge(group.glyph, group.accent, 22))
        h.addWidget(T.make_label(group.title, T.FONT_LABEL, T.TEXT))
        h.addWidget(StatusChip(str(count), group.accent))
        h.addStretch()
        return row

    def _build_group_body(self, cmds: list[_Command]) -> QWidget:
        """一組指令：一律兩欄網格（保留 _GROUPS 順序）

        以前 needs_name 卡片獨佔整列、no-arg 卡片兩兩並排 —— 決定排法的是
        「這個指令需不需要名稱」，那是實作細節而不是設計意圖，使用者看到的
        只有忽長忽短的節奏（實測間距 93 / 89 / **48** / 89 / 92）。現在全部
        進同一個兩欄網格。

        唯一的例外是**不跨型別配對**：兩種卡片高度差一倍，湊成同一列會逼得
        矮的那張拉長留白。換型別時先出清，順序完全不動 —— 現有六個分組裡
        沒有任何一組會因此產生落單卡片，但規則擺著，之後新增指令也不會壞。
        """
        host = QWidget()
        v = QVBoxLayout(host)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(T.S_XS)

        pending: list[_Command] = []

        def flush_pair():
            if not pending:
                return
            v.addWidget(self._build_pair_row(list(pending)))
            pending.clear()

        for cmd in cmds:
            if pending and pending[-1].needs_name != cmd.needs_name:
                flush_pair()
            pending.append(cmd)
            if len(pending) == 2:
                flush_pair()
        flush_pair()
        return host

    def _build_card(self, cmd: _Command) -> QFrame:
        """依指令型別建對應卡片"""
        return (_NeedsNameCard(cmd, self) if cmd.needs_name
                else self._build_simple_card(cmd))

    def _build_pair_row(self, cmds: list[_Command]) -> QWidget:
        """把 1–2 張同型別卡片排成一列（不足兩張則左半佔位）"""
        row = QWidget()
        # 分組標頭也是 QHBoxLayout，光看 layout 型別分不出來；給個名字讓
        # verify 認得出哪些才是卡片列
        row.setObjectName("cmd_pair_row")
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(T.S_SM)
        for cmd in cmds:
            h.addWidget(self._build_card(cmd), 1)
        if len(cmds) == 1:
            h.addStretch(1)
        return row

    def _build_simple_card(self, cmd: _Command) -> QFrame:
        """no-argument 指令卡片：關鍵字 + 說明 + 複製鈕"""
        card = QFrame()
        card.setStyleSheet(
            f"QFrame {{ background: {T.BG_ELEVATED}; border: 1px solid {T.BORDER};"
            f" border-radius: {T.R_SM}px; }}")
        lay = QHBoxLayout(card)
        lay.setContentsMargins(T.S_MD, T.S_XS, T.S_MD, T.S_XS)
        lay.setSpacing(T.S_SM)

        left = QVBoxLayout()
        left.setSpacing(1)
        cmd_lbl = QLabel(cmd.label)
        cmd_lbl.setTextFormat(Qt.TextFormat.PlainText)
        cmd_lbl.setStyleSheet(
            f"color: {T.TEXT_HI}; background: transparent; font-size: 13px; font-weight: 700;")
        left.addWidget(cmd_lbl)
        desc = QLabel(cmd.description)
        desc.setTextFormat(Qt.TextFormat.PlainText)
        desc.setWordWrap(True)
        desc.setStyleSheet(f"color: {T.TEXT}; background: transparent; font-size: 11px;")
        left.addWidget(desc)
        lay.addLayout(left, 1)

        lay.addWidget(self._make_hotkey_chip(cmd))

        copy_btn = make_primary_button("複製", padding="0 16px", weight=700, height=26)
        copy_btn.setIcon(lucide_icon("copy", "#ffffff", 14, stroke=2.0))
        copy_btn.setIconSize(QSize(14, 14))
        copy_btn.clicked.connect(lambda _=False, c=cmd: self._copy(c.template))
        lay.addWidget(copy_btn)
        return card

    # ── 快捷鍵（獨立命名空間；委派 ConfigManager + HotkeyManager）──
    #
    # waiting_id 編碼規則（HotkeyManager.begin_capture 的第一個參數）：
    #   純 cmd_key            → 指令層級（MRU 觸發）
    #   "{cmd_key}::{name}"   → 該指令下特定名稱專屬
    # parse_hotkey_target 負責解析，HotkeyManager 捕捉完成後依此分派到
    # set_command_hotkey / set_command_name_hotkey。

    def find_command(self, key: str) -> _Command | None:
        """依 key 查指令定義"""
        for cmd in _COMMANDS:
            if cmd.key == key:
                return cmd
        return None

    def parse_hotkey_target(self, waiting_id: str) -> tuple[_Command, str] | None:
        """解析 HotkeyManager 捕捉模式的 waiting_id，回傳 (cmd, name)；

        name 為空字串表示指令層級；查無對應指令回 None。
        """
        if "::" in waiting_id:
            cmd_key, name = waiting_id.split("::", 1)
            cmd = self.find_command(cmd_key)
            if cmd is not None and name:
                return cmd, name
            return None
        cmd = self.find_command(waiting_id)
        return (cmd, "") if cmd is not None else None

    def _make_hotkey_chip(self, cmd: _Command) -> InputChip:
        """建立單一指令的快捷鍵 chip（指令層級）：值鍵進入捕捉、↺ 清除；顯示是否已綁定一目了然"""
        chip = InputChip("", reset_tooltip="清除快捷鍵", value_w=56, h=22)
        chip.value_btn.setToolTip("點擊設定快捷鍵")
        chip.value_btn.clicked.connect(lambda: self._begin_hotkey_capture(cmd))
        chip.reset_btn.clicked.connect(lambda: self._on_reset_hotkey(cmd))
        self._hotkey_chips[cmd.key] = chip
        self._refresh_one_hotkey_chip(cmd.key)
        return chip

    def _refresh_one_hotkey_chip(self, cmd_key: str):
        chip = self._hotkey_chips.get(cmd_key)
        if chip is None:
            return
        cm = self._cm()
        hotkey = cm.get_command_hotkey(cmd_key) if cm is not None else ""
        chip.value_btn.setText(hotkey if hotkey else "未設")
        chip.set_accent(T.YELLOW if hotkey else None)
        # 非編輯模式：沒綁的整個藏起來，綁了的只顯示按鍵（↺ 收起來）
        chip.setVisible(self._hotkey_edit or bool(hotkey))
        chip.reset_btn.setVisible(self._hotkey_edit)

    def refresh_hotkey_badges(self):
        """HotkeyManager 捕捉指令快捷鍵完成後呼叫：重整所有指令層級 + 名稱層級的快捷鍵 chip

        用一次性全量重整而非只更新剛設定的那個，是因為新按鍵可能頂替了
        「另一個指令／名稱」原本的綁定（同命名空間內去重），對方的 chip 也要跟著清空。
        順便同步小窗內容（若目前有開啟）。
        """
        for cmd_key in list(self._hotkey_chips.keys()):
            self._refresh_one_hotkey_chip(cmd_key)
        for card in self._needs_name_cards.values():
            card.refresh_all_hotkeys()
        self._refresh_hotkey_overlay()

    def hotkey_edit_mode(self) -> bool:
        """目前是否在快捷鍵編輯模式（_NameChip 建構時要問）"""
        return self._hotkey_edit

    def _on_toggle_hotkey_edit(self, on: bool):
        """切換編輯模式：重整所有 chip 的顯示（含名稱層級與小窗）"""
        self._hotkey_edit = bool(on)
        self.refresh_hotkey_badges()

    def _begin_hotkey_capture(self, cmd: _Command):
        hm = getattr(self.app, "hotkey_manager", None)
        if hm is None:
            return
        hm.begin_capture(cmd.key, cmd.label)

    def _on_reset_hotkey(self, cmd: _Command):
        cm = self._cm()
        if cm is None:
            return
        try:
            cm.set_command_hotkey(cmd.key, "")
        except Exception:
            logger.exception("清除指令快捷鍵失敗：%s", cmd.key)
        self._refresh_one_hotkey_chip(cmd.key)
        self._refresh_hotkey_overlay()

    # ── 名稱層級專屬快捷鍵（_NameChip 用）──
    def get_name_hotkey(self, cmd_key: str, name: str) -> str:
        cm = self._cm()
        return cm.get_command_name_hotkey(cmd_key, name) if cm is not None else ""

    def begin_name_hotkey_capture(self, cmd_key: str, name: str):
        cmd = self.find_command(cmd_key)
        hm = getattr(self.app, "hotkey_manager", None)
        if hm is None or cmd is None:
            return
        hm.begin_capture(f"{cmd_key}::{name}", f"{cmd.label} {name}")

    def reset_name_hotkey(self, cmd_key: str, name: str):
        cm = self._cm()
        if cm is None:
            return
        try:
            cm.set_command_name_hotkey(cmd_key, name, "")
        except Exception:
            logger.exception("清除指令名稱快捷鍵失敗：%s / %s", cmd_key, name)
        self._refresh_hotkey_overlay()

    def _on_toggle_hotkeys_enabled(self, checked: bool):
        """總開關：只影響觸發（HotkeyManager 按鍵比對階段整個跳過指令命名空間），
        不影響設定／清除快捷鍵本身。"""
        cm = self._cm()
        if cm is None:
            return
        try:
            cm.set_command_hotkeys_enabled(checked)
        except Exception:
            logger.exception("設定指令快捷鍵總開關失敗")

    # ── 全部重置（危險操作；點擊一律先跳確認對話框，按「是」才真的執行）──
    def _make_danger_btn(self, text: str, confirm_message: str, on_confirmed) -> QPushButton:
        btn = QPushButton(text)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFixedHeight(26)
        btn.setStyleSheet(
            f"QPushButton {{ color: {T.RED}; background: transparent;"
            f" border: 1px solid {T.alpha(T.RED, 110)};"
            f" border-radius: {T.R_SM}px; padding: 0 12px;"
            f" font-size: 11px; font-weight: 600; }}"
            f"QPushButton:hover {{ background: {T.alpha(T.RED, 38)}; }}"
        )

        def _handler():
            reply = QMessageBox.question(
                self, "確認重置", confirm_message,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply == QMessageBox.StandardButton.Yes:
                on_confirmed()

        btn.clicked.connect(_handler)
        return btn

    def _on_reset_all_hotkeys(self):
        """清空指令命名空間所有快捷鍵（指令層級 + 每個名稱的專屬快捷鍵）"""
        cm = self._cm()
        if cm is None:
            return
        try:
            cm.reset_all_command_hotkeys()
        except Exception:
            logger.exception("重置所有指令快捷鍵失敗")
        self.refresh_hotkey_badges()

    def _on_reset_all_names(self):
        """清空所有指令記住的名稱（連帶清除其專屬快捷鍵，避免孤兒綁定）"""
        cm = self._cm()
        if cm is None:
            return
        try:
            cm.reset_all_command_names()
        except Exception:
            logger.exception("重置所有指令名稱失敗")
        for card in self._needs_name_cards.values():
            card.reload_chips()
        self._refresh_hotkey_overlay()

    # ── 快捷鍵小窗（透明浮動小窗，列出已綁定的按鍵→指令）──
    def _collect_hotkey_bindings(self) -> list[tuple[str, str]]:
        """依 _COMMANDS 順序收集目前已綁定的（按鍵, 指令關鍵字／指令＋名稱），未綁定的略過"""
        cm = self._cm()
        if cm is None:
            return []
        bindings = []
        for cmd in _COMMANDS:
            hotkey = cm.get_command_hotkey(cmd.key)
            if hotkey:
                bindings.append((hotkey, cmd.label))
            for name, name_hotkey in cm.get_command_name_hotkeys(cmd.key).items():
                bindings.append((name_hotkey, f"{cmd.label} {name}"))
        return bindings

    def _on_toggle_hotkey_overlay(self, checked: bool):
        if checked:
            self._open_hotkey_overlay()
        else:
            self._close_hotkey_overlay()
        self._save_overlay_enabled(checked)

    def _save_overlay_enabled(self, enabled: bool):
        """記住「顯示快捷鍵小窗」的勾選狀態，下次啟動照舊還原

        值沒變就不寫 —— 取消勾選時 _close_hotkey_overlay 會經由小窗的 on_close
        回呼先存一次 False，回到 _on_toggle_hotkey_overlay 又會再存一次；
        set_command_hotkey_overlay_enabled 內含 save()（整份 user 設定原子寫檔），
        不擋掉就是每次取消勾選都多寫一次磁碟。
        """
        cm = self._cm()
        if cm is None:
            return
        try:
            if cm.get_command_hotkey_overlay_enabled() == enabled:
                return
            cm.set_command_hotkey_overlay_enabled(enabled)
        except Exception:
            logger.exception("儲存快捷鍵小窗開關失敗：%s", enabled)

    def _open_hotkey_overlay(self):
        if self._hotkey_overlay is not None:
            return
        self._hotkey_overlay = CommandHotkeyOverlayV2(
            self._collect_hotkey_bindings(), on_close=self._on_overlay_closed
        )

    def _close_hotkey_overlay(self):
        if self._hotkey_overlay is None:
            return
        overlay = self._hotkey_overlay
        self._hotkey_overlay = None
        overlay.close()

    def _on_overlay_closed(self):
        """小窗自己被關閉（點小窗的 X）：清引用、取消勾選並記住這個關閉狀態"""
        self._hotkey_overlay = None
        self._overlay_cb.blockSignals(True)
        self._overlay_cb.setChecked(False)
        self._overlay_cb.blockSignals(False)
        self._save_overlay_enabled(False)

    def _refresh_hotkey_overlay(self):
        if self._hotkey_overlay is not None:
            self._hotkey_overlay.set_bindings(self._collect_hotkey_bindings())

    def trigger_hotkey(self, cmd_key: str, name: str = ""):
        """全域快捷鍵觸發：等同點擊「複製」

        Args:
            cmd_key: 指令 key
            name:    非空 → 該指令下特定名稱專屬快捷鍵，一律用這個名稱（不看 MRU）；
                     空字串 → 指令層級：needs_name 指令複製最近使用的名稱
                     （無存過名稱則複製「關鍵字＋尾空格」）

        needs_name 指令複製後讓對應的名稱 chips 卡片重排（MRU 置前），
        與滑鼠點擊行為一致。
        """
        cmd = self.find_command(cmd_key)
        if cmd is None:
            return
        if cmd.needs_name:
            if name:
                self.copy_with_name(cmd, name, floating=True)
            else:
                names = self.names_for(cmd.key)
                if names:
                    self.copy_with_name(cmd, names[0], floating=True)
                else:
                    self._copy(cmd.template.format(name=""), floating=True)
            card = self._needs_name_cards.get(cmd.key)
            if card is not None:
                card.reload_chips()
        else:
            self._copy(cmd.template, floating=True)

    # ── 名稱 CRUD（委派 ConfigManager；app / config_manager 缺席則安全略過）──
    def _cm(self):
        return getattr(self.app, "config_manager", None)

    def names_for(self, key: str) -> list[str]:
        cm = self._cm()
        if cm is None:
            return []
        try:
            return cm.get_command_names(key)
        except Exception:
            logger.exception("讀取指令名稱失敗：%s", key)
            return []

    def delete_name(self, key: str, name: str):
        cm = self._cm()
        if cm is None:
            return
        try:
            cm.remove_command_name(key, name)
        except Exception:
            logger.exception("刪除指令名稱失敗：%s / %s", key, name)

    def rename_name(self, key: str, old: str, new: str):
        cm = self._cm()
        if cm is None:
            return
        try:
            cm.rename_command_name(key, old, new)
        except Exception:
            logger.exception("改名指令名稱失敗：%s / %s → %s", key, old, new)

    def _remember(self, key: str, name: str):
        cm = self._cm()
        if cm is None:
            return
        try:
            cm.add_command_name(key, name)
        except Exception:
            logger.exception("記錄指令名稱失敗：%s / %s", key, name)

    # ── 複製 ──
    def copy_with_name(self, cmd: _Command, name: str, *, floating: bool = False):
        """以指定名稱複製指令（點 chip 用）；非空名稱使用後 MRU 置前"""
        self._copy(cmd.template.format(name=name), floating=floating)
        if name:
            self._remember(cmd.key, name)

    def copy_and_remember(self, cmd: _Command, name: str):
        """新增輸入送出：非空 → 複製並記住（MRU 置前）；空 → 複製關鍵字＋單一尾空格不新增"""
        if name:
            self.copy_with_name(cmd, name)
        else:
            self._copy(cmd.template.format(name=""))

    def _copy(self, text: str, *, floating: bool = False):
        QApplication.clipboard().setText(text)
        self._toast(f"已複製：{text}")
        if floating:
            self._show_copy_flash(text)

    def _show_copy_flash(self, text: str):
        """快捷鍵觸發複製時額外彈出的螢幕級回饋（in-app toast 在遊戲視窗前景時看不到）"""
        if self._copy_flash is not None:
            try:
                self._copy_flash.close()
            except RuntimeError:
                pass  # 前一個已自動淡出關閉、C++ 物件已刪除
            self._copy_flash = None
        self._copy_flash = CommandCopyFlashV2(text, on_close=self._on_copy_flash_closed)

    def _on_copy_flash_closed(self):
        self._copy_flash = None

    def _toast(self, msg: str):
        toast = getattr(self.app, "toast", None)
        if toast is None:
            return
        try:
            toast.show(msg, "success")
        except Exception:
            logger.exception("顯示 toast 失敗")
