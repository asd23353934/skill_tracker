"""
V2 ChangelogDialog — 更新日記 / 這次更新

同一個對話框兩種模式：
- 完整更新日記（entries=None）：側邊欄版本號點擊開啟。版本卡片由新到舊，
  最新一版展開、其餘收合（點卡片標題切換；收合的卡片第一次展開才建內容）
- 這次更新（entries=[...]）：更新後第一次啟動由 main_v2 自動開一次，
  頂部摘要 + 只列新版本，底部「查看完整更新日記」

資料來源是 version.get_changelog() 的純文字，本模組負責轉成畫面用的結構：
- 依 `vX.Y.Z (日期)` 標頭切版本（parse_changelog）
- 每行開頭 emoji 轉成分類（新功能 / 技能資料 / 介面 / 修正…），畫面改用
  lucide 圖示（DESIGN_V2 §5.1 禁 emoji）
- 濾掉開發者向內容（測試結果、重構、發布流程、檔案路徑）；version.py 原文不動
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from src.ui_v2.components import IconBadge, StatusChip
from src.ui_v2.dialogs.base_dialog_v2 import BaseDialogV2
from src.ui_v2.lucide import lucide_pixmap
from src.ui_v2.theme_v2 import V2Theme as T

import version


# ════════════════════════════════════════════════════════════
# 分類定義
# ════════════════════════════════════════════════════════════

@dataclass(frozen=True)
class _Category:
    label: str
    icon: str      # lucide icon 名稱
    color: str


# 顯示順序即 dict 順序
CATEGORIES: dict[str, _Category] = {
    "feature":   _Category("新功能",   "plus",   T.GREEN),
    "skill":     _Category("技能資料", "timer",  T.CYAN),
    "ui":        _Category("介面",     "pencil", T.PURPLE),
    "fix":       _Category("修正",     "wrench", T.BLUE),
    "notice":    _Category("注意",     "info",   T.YELLOW),
    "milestone": _Category("里程碑",   "star",   T.PINK),
    "other":     _Category("其他",     "circle", T.TEXT),
}

# 行首 emoji → 分類（RELEASE.md：🎉 新版 / ✨ 功能 / 🐛 修復 / ✅ 任務；其餘為實際出現過的）
_EMOJI_CATEGORY: dict[str, str] = {
    "✨": "feature", "✅": "feature",
    "🎯": "skill",
    "🎨": "ui",
    "🐛": "fix", "🔒": "fix", "🛡": "fix",
    "⚠": "notice",
    "🎉": "milestone",
}
# 舊版沒標 emoji 的行：依開頭字推斷
_TEXT_PREFIX_CATEGORY: tuple[tuple[str, str], ...] = (
    ("修正", "fix"), ("修復", "fix"), ("新增", "feature"),
)
# 整條隱藏的開發者向分類：🔧 流程/工具、♻️ 重構、📝 文件
_DEV_EMOJI = frozenset({"🔧", "♻", "📝"})
# ✅ 行含這些字＝測試 / 文件同步紀錄，隱藏
_DEV_CHECK_KEYWORDS = ("pytest", "verify", "測試", "tests/", "文件同步", "openspec")
# 子項含這些字＝實作細節（檔案路徑等），隱藏
_DEV_DETAIL_MARKERS = ("src/", "tests/", ".py", "pytest")

_VERSION_HEADER_RE = re.compile(
    r"^v(?P<version>\S+)\s*\((?P<date>[^)]*)\)\s*$", re.MULTILINE
)
_SEPARATOR_LINE_RE = re.compile(r"^-+$")


# ════════════════════════════════════════════════════════════
# 資料結構 + 解析（純邏輯，無 Qt 依賴）
# ════════════════════════════════════════════════════════════

@dataclass
class ChangeItem:
    """一條變更：分類 + 主文字 + 子項"""
    category: str
    text: str
    details: list[str] = field(default_factory=list)


@dataclass
class VersionEntry:
    """一個版本的變更內容"""
    version: str
    date: str
    items: list[ChangeItem]

    def counts(self) -> dict[str, int]:
        """各分類條數（依 CATEGORIES 順序，只含 > 0 者）"""
        result: dict[str, int] = {}
        for key in CATEGORIES:
            n = sum(1 for it in self.items if it.category == key)
            if n:
                result[key] = n
        return result

    def grouped(self) -> list[tuple[str, list[ChangeItem]]]:
        """依分類分組（CATEGORIES 順序，同分類內維持原順序）"""
        return [
            (key, [it for it in self.items if it.category == key])
            for key in CATEGORIES
            if any(it.category == key for it in self.items)
        ]


def _contains_any(text: str, words: tuple[str, ...]) -> bool:
    return any(w in text for w in words)


def _split_marker(line: str) -> tuple[str | None, str]:
    """拆出行首 emoji（含 U+FE0F 變體選擇符）

    Returns:
        (emoji 或 None, 去掉 emoji 後的文字)
    """
    if not line:
        return None, line
    head, rest = line[0], line[1:]
    if head not in _EMOJI_CATEGORY and head not in _DEV_EMOJI:
        return None, line
    if rest.startswith("️"):
        rest = rest[1:]
    return head, rest.strip()


def _categorize(emoji: str | None, text: str) -> str:
    """emoji 優先；舊版沒標 emoji 的行依開頭字推斷，推不出來歸「其他」"""
    if emoji is not None:
        return _EMOJI_CATEGORY.get(emoji, "other")
    for prefix, key in _TEXT_PREFIX_CATEGORY:
        if text.startswith(prefix):
            return key
    return "other"


def parse_items(body: str) -> list[ChangeItem]:
    """把單一版本的內文轉成 ChangeItem 清單（已濾掉開發者向內容）

    格式慣例：
    - 不縮排的行 = 一條變更（可帶 "- " 前綴、行首 emoji 決定分類）
    - 縮排 + "- " = 該條的子項
    - 縮排但無 "- " = 上一行（子項或主文字）的換行續寫
    """
    items: list[ChangeItem] = []
    current: ChangeItem | None = None
    skip_item = False      # 整條（含其子項）隱藏中
    skip_detail = False    # 目前子項（含其續寫）隱藏中

    for raw in body.split("\n"):
        if not raw.strip():
            continue
        line = raw.strip()
        if not raw[0].isspace():
            if line.startswith("- "):
                line = line[2:].strip()
            emoji, text = _split_marker(line)
            if emoji in _DEV_EMOJI or (
                    emoji == "✅" and _contains_any(text, _DEV_CHECK_KEYWORDS)):
                skip_item, current = True, None
                continue
            skip_item = skip_detail = False
            current = ChangeItem(_categorize(emoji, text), text)
            items.append(current)
            continue

        if skip_item or current is None:
            continue
        if line.startswith(("- ", "· ")):
            text = line[2:].strip()
            skip_detail = _contains_any(text, _DEV_DETAIL_MARKERS)
            if not skip_detail:
                current.details.append(text)
        elif not skip_detail:
            # 換行續寫：中文直接接上
            if current.details:
                current.details[-1] += line
            else:
                current.text += line
    return items


def _strip_leading_separator(body: str) -> str:
    """body 第一行若是純 '-' 組成的分隔線則丟棄該行"""
    lines = body.split("\n", 1)
    if lines and _SEPARATOR_LINE_RE.match(lines[0].strip()):
        return lines[1] if len(lines) > 1 else ""
    return body


def parse_changelog(text: str) -> list[VersionEntry]:
    """CHANGELOG 原始字串 → VersionEntry 清單（保留原始順序：新到舊）

    找不到任何 vX.Y.Z (日期) 標頭時，整段當成目前版本的單一區塊，不拋例外。
    """
    matches = list(_VERSION_HEADER_RE.finditer(text))
    if not matches:
        return [VersionEntry(version.get_version(), "", parse_items(text))]

    entries: list[VersionEntry] = []
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = _strip_leading_separator(text[m.end():end].strip("\n"))
        entries.append(VersionEntry(m.group("version"), m.group("date"),
                                    parse_items(body)))
    return entries


def _version_key(ver: str) -> tuple[int, ...] | None:
    """'4.14.1' → (4, 14, 1)；含非數字段回 None"""
    try:
        return tuple(int(p) for p in ver.split("."))
    except ValueError:
        return None


def versions_to_announce(last_seen: str | None, current: str,
                         entries: list[VersionEntry]) -> list[VersionEntry]:
    """決定「這次更新」要列哪些版本

    Args:
        last_seen: 上次看過的版本；"" = 全新安裝（不跳）；
                   None = 設定檔沒有紀錄（從加入此功能前的版本升上來，只列目前版本）
        current:   目前版本
        entries:   parse_changelog 結果

    Returns:
        last_seen < 版本 ≤ current 的 entries（新到舊）；不需要跳時回 []
    """
    if last_seen == "" or last_seen == current:
        return []
    cur_key = _version_key(current)
    last_key = _version_key(last_seen) if last_seen else None
    if last_key is None or cur_key is None:
        return [e for e in entries if e.version == current]
    result = []
    for e in entries:
        key = _version_key(e.version)
        if key is not None and last_key < key <= cur_key:
            result.append(e)
    return result


# ════════════════════════════════════════════════════════════
# UI 元件
# ════════════════════════════════════════════════════════════

def _wrap_label(text: str, spec: tuple, color: str | None = None) -> QLabel:
    lbl = T.make_label(text, spec, color)
    lbl.setTextFormat(Qt.TextFormat.PlainText)
    lbl.setWordWrap(True)
    return lbl


class _CountPill(QLabel):
    """分類計數小膠囊：「● 新功能 3」（色點 + 數字，tooltip 寫完整）"""

    def __init__(self, key: str, count: int, show_label: bool = False, parent=None):
        cat = CATEGORIES[key]
        text = f"● {cat.label} {count}" if show_label else f"● {count}"
        super().__init__(text, parent)
        self.setToolTip(f"{cat.label} {count} 項")
        self.setStyleSheet(
            f"QLabel {{ color: {T.on_tint(cat.color)};"
            f" background: {T.alpha(cat.color, 28)};"
            f" border-radius: {T.CHIP_H // 2}px; padding: 0 {T.S_SM}px;"
            f" font-size: 11px; font-weight: 700;"
            f" min-height: {T.CHIP_H}px; max-height: {T.CHIP_H}px; }}"
        )


class _CategorySection(QWidget):
    """單一分類區塊：IconBadge + 分類名，下方條列變更（與分類名左緣對齊）"""

    BADGE = 24

    def __init__(self, key: str, items: list[ChangeItem], parent=None):
        super().__init__(parent)
        cat = CATEGORIES[key]
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(T.S_XS)

        head = QHBoxLayout()
        head.setSpacing(T.S_SM)
        head.addWidget(IconBadge(cat.icon, cat.color, self.BADGE))
        head.addWidget(T.make_label(cat.label, T.FONT_LABEL, cat.color))
        head.addStretch()
        lay.addLayout(head)

        indent = self.BADGE + T.S_SM
        for it in items:
            row = QHBoxLayout()
            row.setContentsMargins(indent, 0, 0, 0)
            row.setSpacing(T.S_SM)
            dot = T.make_label("•", T.FONT_BODY, T.TEXT_DIM)
            dot.setAlignment(Qt.AlignmentFlag.AlignTop)
            row.addWidget(dot)
            col = QVBoxLayout()
            col.setSpacing(2)
            col.addWidget(_wrap_label(it.text, T.FONT_BODY, T.TEXT_HI))
            for d in it.details:
                col.addWidget(_wrap_label(f"·  {d}", T.FONT_CAPTION, T.TEXT))
            row.addLayout(col, 1)
            lay.addLayout(row)


class _VersionHeader(QWidget):
    """版本卡標題列：chevron + 版本號 +（最新）+ 日期 …… 分類計數"""

    toggled = Signal()

    CHEVRON = 14

    def __init__(self, entry: VersionEntry, latest: bool, collapsible: bool,
                 parent=None):
        super().__init__(parent)
        self._collapsible = collapsible
        self.setObjectName("ver_head")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        if collapsible:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setToolTip("點擊展開 / 收合")
            self.setStyleSheet(
                f"QWidget#ver_head {{ background: transparent; border-radius: {T.R_SM}px; }}"
                f"QWidget#ver_head:hover {{ background: {T.BG_HOVER}; }}"
            )
        h = QHBoxLayout(self)
        h.setContentsMargins(T.S_XS, T.S_XS, T.S_XS, T.S_XS)
        h.setSpacing(T.S_SM)

        # 一定要建立時就給 parent：無 parent 的 QLabel 一旦 setVisible(True)
        # 會被當成頂層視窗真的開在螢幕上（每張卡閃一下 + 數十 ms）
        self._chevron = QLabel(self)
        self._chevron.setFixedSize(self.CHEVRON, self.CHEVRON)
        h.addWidget(self._chevron)
        if not collapsible:
            self._chevron.hide()

        h.addWidget(T.make_label(f"v{entry.version}", T.FONT_CARD_TITLE))
        if latest:
            h.addWidget(StatusChip("最新", T.ORANGE))
        if entry.date:
            h.addWidget(T.make_label(entry.date, T.FONT_CAPTION))
        h.addStretch()
        for key, n in entry.counts().items():
            h.addWidget(_CountPill(key, n))

    def set_expanded(self, expanded: bool):
        if self._collapsible:
            icon = "chevron-down" if expanded else "chevron-right"
            self._chevron.setPixmap(
                lucide_pixmap(icon, T.TEXT_DIM, self.CHEVRON, stroke=2.0))

    def mousePressEvent(self, e):  # noqa: N802
        if self._collapsible and e.button() == Qt.MouseButton.LeftButton:
            self.toggled.emit()
            e.accept()
            return
        super().mousePressEvent(e)


class _VersionCard(QFrame):
    """一個版本的卡片；最新版左側橘色 active 邊條（DESIGN_V2 §7）

    收合狀態下不建內容，第一次展開才建（完整日記有數十個版本）。
    """

    def __init__(self, entry: VersionEntry, latest: bool, expanded: bool,
                 collapsible: bool, parent=None):
        super().__init__(parent)
        self._entry = entry
        self._expanded = False
        self._body: QWidget | None = None
        self.setObjectName("ver_card")
        bar = f" border-left: 3px solid {T.ORANGE};" if latest else ""
        self.setStyleSheet(
            f"QFrame#ver_card {{ background: {T.BG_ELEVATED};"
            f" border-radius: {T.R_MD}px;{bar} }}"
        )
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(T.S_MD, T.S_SM, T.S_MD, T.S_SM)
        self._lay.setSpacing(T.S_SM)

        self.header = _VersionHeader(entry, latest, collapsible, self)
        self.header.toggled.connect(lambda: self.set_expanded(not self._expanded))
        self._lay.addWidget(self.header)
        self.set_expanded(expanded)

    @property
    def expanded(self) -> bool:
        return self._expanded

    def set_expanded(self, expanded: bool):
        self._expanded = expanded
        self.header.set_expanded(expanded)
        if expanded and self._body is None:
            self._body = self._build_body()
            self._lay.addWidget(self._body)
        if self._body is not None:
            self._body.setVisible(expanded)

    def _build_body(self) -> QWidget:
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(T.S_XS, T.S_XS, 0, T.S_XS)
        lay.setSpacing(T.S_MD)
        groups = self._entry.grouped()
        if not groups:
            lay.addWidget(_wrap_label(
                "這一版只有內部調整，沒有使用上看得到的變化。", T.FONT_CAPTION))
        for key, items in groups:
            lay.addWidget(_CategorySection(key, items))
        return body


# ════════════════════════════════════════════════════════════
# 對話框
# ════════════════════════════════════════════════════════════

class ChangelogDialogV2(BaseDialogV2):
    """更新日記 / 這次更新

    Args:
        parent:      父視窗
        entries:     None = 完整更新日記；給清單 = 「這次更新」模式，只列這些版本
        on_view_all: 「這次更新」底部「查看完整更新日記」的 callback
    """

    def __init__(self, parent=None, entries: list[VersionEntry] | None = None,
                 on_view_all: Callable[[], None] | None = None):
        self._whats_new = entries is not None
        self._on_view_all = on_view_all
        if self._whats_new:
            super().__init__(parent, title="這次更新", width=520, height=600)
            self._entries = list(entries)
        else:
            super().__init__(parent, title="更新日記", width=560, height=640)
            self._entries = parse_changelog(version.get_changelog())
        self.cards: list[_VersionCard] = []
        self._build_body()
        if self._whats_new:
            self._build_footer()

    # --------------------------------------------------
    def _build_body(self):
        body = self.body_layout()
        if self._whats_new:
            body.addWidget(self._build_hero())
        else:
            body.addWidget(T.make_label(
                f"共 {len(self._entries)} 個版本，點版本標題展開內容",
                T.FONT_CAPTION))

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("background: transparent;")

        host = QWidget()
        col = QVBoxLayout(host)
        col.setContentsMargins(0, 0, T.S_XS, 0)
        col.setSpacing(T.S_SM)
        newest = self._entries[0].version if self._entries else None
        for i, entry in enumerate(self._entries):
            card = _VersionCard(
                entry,
                latest=(entry.version == newest and not self._whats_new),
                expanded=self._whats_new or i == 0,
                collapsible=not self._whats_new,
            )
            col.addWidget(card)
            self.cards.append(card)
        col.addStretch()
        scroll.setWidget(host)
        body.addWidget(scroll, 1)

    def _build_hero(self) -> QFrame:
        """「這次更新」頂部摘要：已更新到 vX + 本次各分類數量"""
        hero = QFrame()
        hero.setObjectName("whats_new_hero")
        hero.setStyleSheet(
            f"QFrame#whats_new_hero {{ background: {T.alpha(T.GREEN, 20)};"
            f" border: 1px solid {T.alpha(T.GREEN, 60)}; border-radius: {T.R_LG}px; }}"
        )
        h = QHBoxLayout(hero)
        h.setContentsMargins(T.S_LG, T.S_LG, T.S_LG, T.S_LG)
        h.setSpacing(T.S_MD)
        h.addWidget(IconBadge("arrow-up-circle", T.GREEN), 0, Qt.AlignmentFlag.AlignTop)

        col = QVBoxLayout()
        col.setSpacing(T.S_XS)
        current = self._entries[0] if self._entries else None
        title = f"已更新到 v{current.version}" if current else "已更新到最新版"
        col.addWidget(T.make_label(title, T.FONT_SECTION))
        sub = (f"{current.date}　·　" if current and current.date else "")
        if len(self._entries) > 1:
            sub += f"這次一共跨了 {len(self._entries)} 個版本"
        else:
            sub += "以下是這一版的新內容"
        col.addWidget(T.make_label(sub, T.FONT_CAPTION))

        totals: dict[str, int] = {}
        for e in self._entries:
            for key, n in e.counts().items():
                totals[key] = totals.get(key, 0) + n
        if totals:
            pills = QHBoxLayout()
            pills.setSpacing(T.S_XS)
            for key in CATEGORIES:
                if key in totals:
                    pills.addWidget(_CountPill(key, totals[key], show_label=True))
            pills.addStretch()
            col.addSpacing(T.S_XS)
            col.addLayout(pills)
        h.addLayout(col, 1)
        return hero

    def _build_footer(self):
        F = self.footer_layout()
        view_all = QPushButton("查看完整更新日記")
        view_all.setProperty("kind", "ghost")
        view_all.setCursor(Qt.CursorShape.PointingHandCursor)
        view_all.setFixedHeight(T.BTN_H)
        view_all.clicked.connect(self._view_all)
        view_all.setVisible(self._on_view_all is not None)
        F.addWidget(view_all)
        ok = QPushButton("開始使用")
        ok.setProperty("kind", "primary")
        ok.setCursor(Qt.CursorShape.PointingHandCursor)
        ok.setFixedHeight(T.BTN_H)
        ok.clicked.connect(self.accept)
        F.addWidget(ok)

    def _view_all(self):
        callback = self._on_view_all
        self.accept()
        if callback is not None:
            callback()
