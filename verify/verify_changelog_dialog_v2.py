"""
ChangelogDialogV2 驗證腳本

執行：`python verify/verify_changelog_dialog_v2.py` —— 全部通過時 exit code = 0

涵蓋：
- CHANGELOG 解析：emoji → 分類、子項 / 換行續寫、舊版無 emoji 行推斷分類
- 開發者向內容過濾（✅ 測試行、🔧 / ♻️ / 📝、含檔案路徑的子項）
- versions_to_announce：全新安裝 / 無紀錄 / 跨版本 / 同版本 / 降版
- 對話框兩種模式：完整日記（最新展開、其餘收合、點標題切換）與「這次更新」
- 真實 version.py 內容能完整解析、畫面上不殘留 emoji
"""

from __future__ import annotations

# 腳本位於 verify/，專案根目錄要自己補進 sys.path 才 import 得到 src/
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))

import sys

# Windows 主控台預設 cp950，編不出本檔輸出用到的字元（≈ ✓ ⚠ emoji…）。
# 少了這段，腳本會在 print 當下 UnicodeEncodeError 掛掉 —— 即使它要驗的
# 東西早就跑完而且是對的，照樣 exit 1。
try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import QApplication, QLabel, QWidget

import version
from src.ui_v2.dialogs.changelog_dialog_v2 import (
    ChangelogDialogV2, parse_changelog, parse_items, versions_to_announce,
)


_failures: list[str] = []


def check(label: str, got, expected):
    if got == expected:
        print(f"  OK   {label}")
    else:
        print(f"  FAIL {label}: got {got!r}, expected {expected!r}")
        _failures.append(label)


_SAMPLE = """
v2.1.0 (2026-02-01)
-------------------
✨ 新功能 A
  - 子項一
  - 子項二很長，
    換行續寫
🐛 修好 B
🔧 發布流程調整
  - 這行也要隱藏
♻️ 共用元件收斂
✅ 300 pytest 全綠 ＋ verify 通過
✨ 功能 C
  - 新增 src/foo.py（實作細節）
    續寫也一起隱藏
  - 使用者看得到的子項

v2.0.0 (2026-01-01)
-------------------
- 修正某某問題
- 新增某某功能
- ✅ 基本技能追蹤功能
- 其他說明

v1.0.0 (2025-12-01)
-------------------
📝 只有文件
"""


def test_parse_items():
    print("[test_parse_items]")
    entries = parse_changelog(_SAMPLE)
    check("3 versions", [e.version for e in entries], ["2.1.0", "2.0.0", "1.0.0"])
    check("date parsed", entries[0].date, "2026-02-01")

    items = entries[0].items
    check("dev items hidden", [it.text for it in items], ["新功能 A", "修好 B", "功能 C"])
    check("categories", [it.category for it in items], ["feature", "fix", "feature"])
    check("details + continuation", items[0].details, ["子項一", "子項二很長，換行續寫"])
    check("dev detail + its continuation hidden", items[2].details, ["使用者看得到的子項"])
    check("counts", entries[0].counts(), {"feature": 2, "fix": 1})

    old = entries[1].items
    check("old format inferred",
          [it.category for it in old], ["fix", "feature", "feature", "other"])
    check("old format text stripped", old[0].text, "修正某某問題")
    check("all-dev version has no items", entries[2].items, [])
    check("no header → single block", len(parse_items("✨ 只有一行")), 1)


def test_versions_to_announce():
    print("[test_versions_to_announce]")
    entries = parse_changelog(_SAMPLE)

    def vers(last, cur):
        return [e.version for e in versions_to_announce(last, cur, entries)]

    check("fresh install → none", vers("", "2.1.0"), [])
    check("same version → none", vers("2.1.0", "2.1.0"), [])
    check("no record → current only", vers(None, "2.1.0"), ["2.1.0"])
    check("skipped versions all shown", vers("1.0.0", "2.1.0"), ["2.1.0", "2.0.0"])
    check("downgrade → none", vers("3.0.0", "2.1.0"), [])
    check("garbage last_seen → current only", vers("abc", "2.1.0"), ["2.1.0"])
    check("current missing from changelog → none", vers("2.1.0", "9.9.9"), [])


class _WindowShowSpy(QObject):
    """記錄期間被 show 出來的頂層視窗（建立後馬上被 reparent 的也抓得到）"""

    def __init__(self):
        super().__init__()
        self.shown: list[str] = []

    def eventFilter(self, obj, event):  # noqa: N802
        if (event.type() == QEvent.Type.Show and isinstance(obj, QWidget)
                and obj.isWindow()):
            self.shown.append(type(obj).__name__)
        return False


def test_full_dialog():
    print("[test_full_dialog]")
    spy = _WindowShowSpy()
    QApplication.instance().installEventFilter(spy)
    dlg = ChangelogDialogV2(None)
    QApplication.instance().removeEventFilter(spy)
    # 建立過程不可把子元件當頂層視窗開出來（曾造成開啟慢數秒 + 閃爍）
    check("full: no stray top-level window while building", spy.shown, [])
    cards = dlg.cards
    check("full: one card per version", len(cards), len(parse_changelog(version.get_changelog())))
    check("full: latest expanded", cards[0].expanded, True)
    check("full: others collapsed", any(c.expanded for c in cards[1:]), False)
    check("full: collapsed card body not built", cards[1]._body is None, True)
    cards[1].header.toggled.emit()
    check("full: click expands", cards[1].expanded, True)
    check("full: body built on expand", cards[1]._body is not None, True)
    cards[1].header.toggled.emit()
    check("full: click collapses", cards[1].expanded, False)
    # 全部展開後畫面不殘留 emoji
    for c in cards:
        c.set_expanded(True)
    texts = " ".join(lbl.text() for lbl in dlg.findChildren(QLabel))
    leftover = [ch for ch in ("✨", "🐛", "🎯", "🎨", "✅", "🔧", "🎉") if ch in texts]
    check("full: no emoji rendered", leftover, [])
    check("full: dev lines hidden", "pytest" in texts, False)
    dlg.deleteLater()


def test_whats_new_dialog():
    print("[test_whats_new_dialog]")
    entries = parse_changelog(_SAMPLE)[:2]
    called = []
    dlg = ChangelogDialogV2(None, entries=entries, on_view_all=lambda: called.append(1))
    check("whats-new: cards = given entries", len(dlg.cards), 2)
    check("whats-new: all expanded", all(c.expanded for c in dlg.cards), True)
    texts = [lbl.text() for lbl in dlg.findChildren(QLabel)]
    check("whats-new: hero title", "已更新到 v2.1.0" in texts, True)
    dlg._view_all()
    check("whats-new: view-all callback fired", called, [1])
    dlg.deleteLater()


def main():
    app = QApplication.instance() or QApplication(sys.argv)  # noqa: F841

    test_parse_items()
    test_versions_to_announce()
    test_full_dialog()
    test_whats_new_dialog()

    print()
    if _failures:
        print(f"FAILURES: {len(_failures)}")
        for f in _failures:
            print(f"  - {f}")
        sys.exit(1)
    print("All checks passed.")
    sys.exit(0)


if __name__ == "__main__":
    main()
