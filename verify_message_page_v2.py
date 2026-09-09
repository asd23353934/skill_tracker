"""
MessagePageV2（複製訊息頁）UI 行為驗證

驗證新增 / 複製 / 就地編輯 / 刪除四條路徑真的接到 ConfigManager 與剪貼簿，
以及卡片列表會跟著設定重建（空清單顯示提示、有資料時新的在最前面）。

CRUD 走真實 ConfigManager（tmp 目錄），確認資料真的落到 config_user.json；
刪除的確認對話框以 patch 直接回 Yes，不需人工點擊。

執行：`python verify_message_page_v2.py` —— 全部通過時 exit code = 0
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from unittest.mock import patch

try:                                    # Windows cp950 console 無法輸出中文以外符號
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtWidgets import QApplication, QLabel, QMessageBox  # noqa: E402

from src.infrastructure.config_manager import ConfigManager  # noqa: E402
from src.ui_v2.pages.message_page_v2 import MessagePageV2, _MessageCard  # noqa: E402


_failures: list[str] = []


def check(label: str, got, expected):
    if got == expected:
        print(f"  OK   {label}")
    else:
        print(f"  FAIL {label}: got {got!r}, expected {expected!r}")
        _failures.append(label)


class _StubApp:
    """MessagePageV2 需要的最小 app 介面：config_manager + toast"""

    def __init__(self, config_manager):
        self.config_manager = config_manager
        self.toasts: list[tuple[str, str]] = []
        self.toast = self

    def show(self, message: str, kind: str = "info"):
        self.toasts.append((message, kind))


def _make_page(tmp_dir: str) -> tuple[MessagePageV2, _StubApp]:
    path = os.path.join(tmp_dir, "config.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"skills": [], "items": [], "settings": {},
                   "monsters": [], "overlays": []}, f, ensure_ascii=False)
    app = _StubApp(ConfigManager(path, user_dir=tmp_dir))
    return MessagePageV2(None, app), app


def _empty_hint_visible(page: MessagePageV2) -> bool:
    """空清單提示是否還掛在列表上

    舊 widget 只呼叫 deleteLater 不會立刻消失（非同步），會殘留在畫面上和新卡片
    並存 —— 這個檢查就是在盯那件事。
    """
    holder = page._list_layout.parentWidget()
    return any(isinstance(w, QLabel) and w.parent() is holder
               for w in holder.findChildren(QLabel))


def _cards(page: MessagePageV2) -> list[_MessageCard]:
    out = []
    for i in range(page._list_layout.count()):
        w = page._list_layout.itemAt(i).widget()
        if isinstance(w, _MessageCard):
            out.append(w)
    return out


def main() -> int:
    qapp = QApplication.instance() or QApplication(sys.argv)
    tmp_dir = tempfile.mkdtemp(prefix="msgpage_")
    page, app = _make_page(tmp_dir)
    cm = app.config_manager

    print("[1] 空清單")
    check("沒有卡片", len(_cards(page)), 0)
    check("則數不顯示", page._count_label.text(), "")

    print("[2] 新增")
    page._input.setPlainText("  組隊求收\n附備註  ")
    page._on_add()
    check("寫進設定（前後空白已去掉）", cm.get_messages(), ["組隊求收\n附備註"])
    check("輸入框已清空", page._input.toPlainText(), "")
    check("卡片數", len(_cards(page)), 1)
    check("則數顯示", page._count_label.text(), "1 則")
    check("卡片內容", _cards(page)[0]._label.text(), "組隊求收\n附備註")
    check("空清單提示已移除", _empty_hint_visible(page), False)

    print("[3] 新的排在最前面")
    page._input.setPlainText("第二則")
    page._on_add()
    check("順序（新→舊）", [c._label.text() for c in _cards(page)],
          ["第二則", "組隊求收\n附備註"])

    print("[4] 重複內容不重覆存")
    before = cm.get_messages()
    app.toasts.clear()
    page._input.setPlainText("第二則")
    page._on_add()
    check("清單未變", cm.get_messages(), before)
    check("有提示重複", any("已經存過" in m for m, _ in app.toasts), True)
    check("輸入框保留內容（可改後再存）", page._input.toPlainText(), "第二則")

    print("[5] 空白內容擋下")
    app.toasts.clear()
    page._input.setPlainText("   \n  ")
    page._on_add()
    check("清單未變", cm.get_messages(), before)
    check("有提示", any("請先輸入" in m for m, _ in app.toasts), True)

    print("[6] 複製到剪貼簿")
    _cards(page)[0]._copy()
    check("剪貼簿內容", QApplication.clipboard().text(), "第二則")
    check("有複製提示", any("已複製" in m for m, _ in app.toasts), True)

    print("[7] 就地編輯")
    card = _cards(page)[0]
    card._enter_edit()
    check("編輯中顯示輸入框", card._editor is not None, True)
    card._editor.setPlainText("第二則（改過）")
    card._commit_edit()
    check("內容已更新且位置不變", cm.get_messages(),
          ["第二則（改過）", "組隊求收\n附備註"])

    print("[8] 編輯取消不改動")
    card = _cards(page)[0]
    card._enter_edit()
    card._editor.setPlainText("不該存進去")
    card._teardown_edit()
    check("清單未變", cm.get_messages(), ["第二則（改過）", "組隊求收\n附備註"])
    check("編輯元件已收掉", card._editor is None, True)

    print("[9] 刪除（確認 Yes）")
    with patch.object(QMessageBox, "question",
                      return_value=QMessageBox.StandardButton.Yes):
        _cards(page)[0]._delete()
    check("已刪除", cm.get_messages(), ["組隊求收\n附備註"])
    check("卡片數", len(_cards(page)), 1)

    print("[10] 刪除（確認 No）不動作")
    with patch.object(QMessageBox, "question",
                      return_value=QMessageBox.StandardButton.No):
        _cards(page)[0]._delete()
    check("清單未變", cm.get_messages(), ["組隊求收\n附備註"])

    print("[11] 資料落在 config_user.json")
    with open(os.path.join(tmp_dir, "config_user.json"), encoding="utf-8") as f:
        user = json.load(f)
    check("user 檔含 messages", user["settings"]["messages"], ["組隊求收\n附備註"])

    print("[12] 全部刪光回到空狀態提示")
    with patch.object(QMessageBox, "question",
                      return_value=QMessageBox.StandardButton.Yes):
        _cards(page)[0]._delete()
    check("沒有卡片", len(_cards(page)), 0)
    check("則數不顯示", page._count_label.text(), "")
    check("顯示空清單提示", _empty_hint_visible(page), True)

    print("[13] app=None 純預覽不炸")
    preview = MessagePageV2(None, None)
    preview._input.setPlainText("預覽")
    preview._on_add()          # config_manager 不存在 → 靜默略過
    check("沒有卡片", len(_cards(preview)), 0)

    qapp.processEvents()

    if _failures:
        print(f"\nFAILED: {len(_failures)} check(s)")
        for f in _failures:
            print(f"  - {f}")
        return 1
    print("\nAll checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
