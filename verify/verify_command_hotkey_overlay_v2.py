"""
指令快捷鍵小窗刷新驗證 — CommandHotkeyOverlayV2.set_bindings

回歸重點：改綁按鍵時 `_refresh_hotkey_overlay()` 會就地呼叫 set_bindings 重建清單。
清單列若以裸 QHBoxLayout 加入（addLayout），清空迴圈的 `takeAt(0).widget()` 會取到
None，其中的 QLabel 仍掛在卡片上、脫離 layout 後留在原位繼續顯示 —— 畫面上就會
看到舊按鍵沒被清掉、與新按鍵並存（且每次刷新持續累積）。

另涵蓋「顯示快捷鍵小窗」勾選狀態的持久化：勾選後關掉整個程式再開，小窗要自己
開回來（settings.command_hotkey_overlay_enabled），不能每次啟動都被打回未勾選。

執行：python verify/verify_command_hotkey_overlay_v2.py
"""

import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication, QLabel

from src.infrastructure.config_manager import ConfigManager
from src.ui_v2.pages.command_hotkey_overlay_v2 import CommandHotkeyOverlayV2
from src.ui_v2.pages.command_page_v2 import CommandPageV2

_failures: list[str] = []


def check(label: str, got, expected):
    if got == expected:
        print(f"  OK   {label}")
    else:
        print(f"  FAIL {label}: got {got!r}, expected {expected!r}")
        _failures.append(label)


def visible_texts(app, overlay):
    """卡片上實際還活著的 QLabel 文字（排除標題）"""
    app.processEvents()
    return sorted(
        lb.text() for lb in overlay._card.findChildren(QLabel)
        if lb.text() and lb.text() != "指令快捷鍵"
    )


def check_overlay_persistence(app):
    """勾選狀態要跨「重開程式」保留（每次重建 ConfigManager ＝ 重新讀檔）"""
    tmp_dir = tempfile.mkdtemp(prefix="cmd_overlay_")
    path = os.path.join(tmp_dir, "config.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"skills": [], "items": [], "settings": {},
                   "monsters": [], "overlays": []}, f, ensure_ascii=False)

    def relaunch():
        cm = ConfigManager(path, user_dir=tmp_dir)
        stub = type("App", (), {"config_manager": cm, "toast": None})()
        page = CommandPageV2(None, stub)
        app.processEvents()
        return page, cm

    print("[5] 首次啟動預設不顯示小窗")
    page, cm = relaunch()
    check("勾選框未勾", page._overlay_cb.isChecked(), False)
    check("小窗未開", page._hotkey_overlay is not None, False)

    print("[6] 勾選 → 寫進設定並開窗")
    page._overlay_cb.setChecked(True)
    app.processEvents()
    check("設定已寫入", cm.get_command_hotkey_overlay_enabled(), True)
    check("小窗已開", page._hotkey_overlay is not None, True)

    print("[7] 關掉整個程式再開 → 小窗自動回來")
    QApplication.closeAllWindows()       # 關程式走的是 C++ close，不觸發勾選框同步
    app.processEvents()
    page.deleteLater()
    app.processEvents()
    page, cm = relaunch()
    check("設定仍為開", cm.get_command_hotkey_overlay_enabled(), True)
    check("勾選框已還原", page._overlay_cb.isChecked(), True)
    check("小窗自動開回", page._hotkey_overlay is not None, True)

    print("[8] 取消勾選 → 重開也維持關閉")
    page._overlay_cb.setChecked(False)
    app.processEvents()
    check("設定已寫回關", cm.get_command_hotkey_overlay_enabled(), False)
    page.deleteLater()
    app.processEvents()
    page, cm = relaunch()
    check("重開仍未勾", page._overlay_cb.isChecked(), False)
    check("小窗未開", page._hotkey_overlay is not None, False)

    print("[9] 小窗自己的 X 關閉 → 同步寫回關")
    page._overlay_cb.setChecked(True)
    app.processEvents()
    page._on_overlay_closed()            # 小窗 close() 會回呼的那條路徑
    check("勾選框已取消", page._overlay_cb.isChecked(), False)
    check("設定已寫回關", cm.get_command_hotkey_overlay_enabled(), False)

    page.deleteLater()
    app.processEvents()


def main():
    app = QApplication.instance() or QApplication(sys.argv)

    overlay = CommandHotkeyOverlayV2([("1", "/邀請組隊 1234")], on_close=None)

    print("[1] 初始一筆綁定")
    check("顯示內容", visible_texts(app, overlay), ["/邀請組隊 1234", "1"])
    h1 = overlay.height()

    print("[2] 改綁按鍵 1 → 2")
    overlay.set_bindings([("2", "/邀請組隊 1234")])
    texts = visible_texts(app, overlay)
    check("舊按鍵已消失", "1" not in texts, True)
    check("只剩一筆", texts, ["/邀請組隊 1234", "2"])
    check("高度未增長", overlay.height() <= h1, True)

    print("[3] 加到三筆再刪回一筆")
    overlay.set_bindings([("2", "/A"), ("3", "/B"), ("4", "/C")])
    check("三筆都在", len(visible_texts(app, overlay)), 6)
    h3 = overlay.height()
    overlay.set_bindings([("9", "/Z")])
    check("縮回一筆", visible_texts(app, overlay), ["/Z", "9"])
    check("高度有縮回", overlay.height() < h3, True)

    print("[4] 清空為零筆")
    overlay.set_bindings([])
    check("顯示空狀態", visible_texts(app, overlay), ["尚未設定任何指令快捷鍵"])

    overlay.close()
    app.processEvents()

    check_overlay_persistence(app)

    if _failures:
        print(f"\nFAILED: {len(_failures)} check(s)")
        for f in _failures:
            print(f"  - {f}")
        return 1
    print("\nAll checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
