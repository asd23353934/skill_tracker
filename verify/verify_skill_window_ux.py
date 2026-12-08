"""
倒數小窗體驗改善驗證（countdown-window-ux）

以真實視窗（非 offscreen）走 WindowManager 的建立路徑，驗證：

1. 多排排列：11 個小窗兩排不重疊；關閉一個後其餘自動補位
2. 滑鼠穿透：開啟後每個 hwnd 帶 WS_EX_TRANSPARENT、保留 WS_EX_NOACTIVATE、
   hwnd 不變、仍可見；WindowFromPoint 打不到小窗（點擊會落到底下）；
   新建小窗直接穿透；模擬 Ctrl+Shift 按住 / 放開 / 拖曳中放開；關閉設定後恢復
3. 最後階段文字警示色：實際跑計時，文字色由黃轉紅，且畫面上真的畫出該顏色
4. Hover 資訊 tooltip：送出滑鼠移動事件後 QToolTip 顯示技能資訊

執行：python verify/verify_skill_window_ux.py（Windows；全綠 exit 0）
"""

import ctypes
import os
import sys
import time
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QToolTip  # noqa: E402

from src.ui import window_manager as wm_mod  # noqa: E402
from src.ui.skill_window import SkillWindow  # noqa: E402
from src.ui.window_manager import WindowManager  # noqa: E402
from src.ui_v2.theme_v2 import V2Theme  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ICON = os.path.join(HERE, "icon.png")

GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x20
WS_EX_NOACTIVATE = 0x08000000

_user32 = ctypes.windll.user32
_user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
_user32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
_user32.WindowFromPoint.restype = ctypes.c_void_p
_user32.GetAncestor.restype = ctypes.c_void_p
_user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]

_failures: list[str] = []


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


def check(label: str, got, expected):
    """比對實際值與期待值並記錄失敗項"""
    if got == expected:
        print(f"  OK   {label}")
    else:
        print(f"  FAIL {label}: got {got!r}, expected {expected!r}")
        _failures.append(label)


def check_true(label: str, cond):
    """斷言條件為真"""
    check(label, bool(cond), True)


def pump(seconds: float):
    """跑事件迴圈一段時間（讓 QTimer 計時 / 重繪）"""
    end = time.perf_counter() + seconds
    app = QApplication.instance()
    while time.perf_counter() < end:
        app.processEvents()
        time.sleep(0.01)


def exstyle(win) -> int:
    return _user32.GetWindowLongPtrW(int(win.winId()), GWL_EXSTYLE)


def hit_window(win) -> bool:
    """小窗中心點的 WindowFromPoint 是否就是小窗本身（False = 點擊會穿透）"""
    g = win.frameGeometry()
    ratio = win.devicePixelRatio()
    center = g.center()
    pt = _POINT(int(center.x() * ratio), int(center.y() * ratio))
    hwnd = _user32.WindowFromPoint(pt)
    root = _user32.GetAncestor(hwnd, 2) if hwnd else 0   # GA_ROOT
    return root == int(win.winId())


def make_stub_app(skills: dict) -> SimpleNamespace:
    """WindowManager.trigger_skill 需要的最小 app 介面"""
    skill_mgr = SimpleNamespace(
        get_skill=lambda sid: skills.get(sid),
        skill_image_paths={sid: ICON for sid in skills} if os.path.exists(ICON) else {},
    )
    return SimpleNamespace(
        skill_manager=skill_mgr,
        player_name="",
        skill_permanent={}, skill_loop={}, skill_alert_enabled={},
        enable_sound=False, enable_end_sound=False, enable_alert_sound=False,
        window_alpha=0.95, window_size=64,
        skill_start_x=1200, skill_start_y=500,
        sound_manager=None,
        get_alert_seconds=lambda sid: 10,
        get_sound_for_skill=lambda sid: "",
        get_alert_sound_for_skill=lambda sid: "",
        countdown_urgent_color=True,
        skill_window_click_through=False,
    )


def rects_overlap(a, b) -> bool:
    return a.intersects(b)


def main():
    app = QApplication.instance() or QApplication(sys.argv)

    skills = {f"s{i}": {"name": f"技能{i}", "cooldown": 60, "hotkey": f"F{i + 1}"}
              for i in range(12)}
    skills["fast"] = {"name": "快好了", "cooldown": 5, "hotkey": "Q"}
    stub = make_stub_app(skills)
    wm = WindowManager(app=stub)

    # ── 1. 多排排列 ──
    print("[1] 多排排列（11 個小窗）")
    for i in range(11):
        wm.trigger_skill(f"s{i}")
    pump(0.3)
    wins = [wm.active_windows[f"s{i}"] for i in range(11)]
    geos = [w.frameGeometry() for w in wins]
    overlaps = [(i, j) for i in range(11) for j in range(i + 1, 11)
                if rects_overlap(geos[i], geos[j])]
    check("任兩個小窗都不重疊", overlaps, [])
    check_true("第 11 個在第一排上方", geos[10].bottom() < geos[0].top())

    slot_of_s0 = wins[0].pos()
    slot_of_s1 = wins[1].pos()
    wins[0].close()
    pump(0.1)
    check("關閉第 1 個後第 2 個補到原位", wm.active_windows["s1"].pos(), slot_of_s0)
    check_true("第 2 個確實移動了", wm.active_windows["s1"].pos() != slot_of_s1)

    # ── 2. 滑鼠穿透 ──
    print("\n[2] 滑鼠穿透")
    live = list(wm.active_windows.values())
    hwnds_before = [int(w.winId()) for w in live]
    check_true("開啟前：中心點打得到小窗", hit_window(live[0]))

    wm.set_click_through_enabled(True)
    pump(0.1)
    check_true("所有小窗帶 WS_EX_TRANSPARENT",
               all(exstyle(w) & WS_EX_TRANSPARENT for w in live))
    check_true("所有小窗保留 WS_EX_NOACTIVATE（不搶焦點）",
               all(exstyle(w) & WS_EX_NOACTIVATE for w in live))
    check("hwnd 沒有重建", [int(w.winId()) for w in live], hwnds_before)
    check_true("小窗仍可見", all(w.isVisible() for w in live))
    check_true("開啟後：中心點打不到小窗（點擊穿透）", not hit_window(live[0]))
    check_true("Ctrl+Shift 輪詢已啟動", wm._click_through_timer is not None)

    wm.trigger_skill("s11")
    pump(0.1)
    check_true("穿透中新建的小窗直接穿透",
               exstyle(wm.active_windows["s11"]) & WS_EX_TRANSPARENT)

    held = {"v": True}
    orig_held = wm_mod.is_ctrl_shift_held
    wm_mod.is_ctrl_shift_held = lambda: held["v"]
    try:
        # 讓 100ms 輪詢自己跑；Windows 對 layered window 的點擊判定在樣式改變後
        # 約 0.2～0.5 秒才更新（樣式本身是立即的），故 hit test 前多等一些
        pump(0.6)
        check_true("按住 Ctrl+Shift：暫時可互動", hit_window(live[0]))
        check_true("按住 Ctrl+Shift：WS_EX_TRANSPARENT 已清除",
                   not (exstyle(live[0]) & WS_EX_TRANSPARENT))

        wm.drag_data["dragging"] = True
        held["v"] = False
        pump(0.6)
        check_true("拖曳中放開：維持可互動", hit_window(live[0]))
        wm.drag_data["dragging"] = False
        pump(0.6)
        check_true("拖曳結束後：恢復穿透", not hit_window(live[0]))
    finally:
        wm_mod.is_ctrl_shift_held = orig_held

    wm.set_click_through_enabled(False)
    pump(0.6)
    check_true("關閉設定：全部恢復可互動",
               not any(exstyle(w) & WS_EX_TRANSPARENT for w in wm.active_windows.values()))
    check_true("關閉設定：輪詢停止", wm._click_through_timer is None)
    check_true("關閉設定：中心點打得到小窗", hit_window(live[0]))

    # ── 3. 最後階段文字警示色 ──
    print("\n[3] 最後階段文字警示色（5 秒冷卻、門檻 10 秒）")
    wm.trigger_skill("fast")
    fast = wm.active_windows["fast"]
    pump(0.4)
    check("剩約 4.6 秒：黃色", fast._timer_text_color, V2Theme.YELLOW)
    img = fast.grab().toImage()
    text_h = fast._text_height
    yellow = QColor(V2Theme.YELLOW).rgb()
    found_yellow = any(img.pixel(x, y) == yellow
                       for y in range(0, text_h) for x in range(img.width()))
    check_true("畫面上真的畫出黃色文字", found_yellow)
    pump(2.0)
    check("剩約 2.6 秒：紅色", fast._timer_text_color, V2Theme.RED)
    pump(3.0)
    check("結束後回到常態色", fast._timer_text_color, V2Theme.TEXT_HI)

    stub.countdown_urgent_color = False
    wm.trigger_skill("s11")      # 一般技能再按一次 → 關閉
    wm.trigger_skill("s11")      # 再按 → 以新設定重建
    s11 = wm.active_windows["s11"]
    check("全域關閉後新小窗不啟用變色", s11.urgent_color_enabled, False)

    # ── 4. Hover 資訊 tooltip ──
    print("\n[4] Hover 資訊 tooltip")
    target = wm.active_windows["s2"]
    pos = QPoint(target.width() // 2, target._img_y1 - 6)
    ev = QMouseEvent(QEvent.Type.MouseMove, QPointF(pos), QPointF(target.mapToGlobal(pos)),
                     Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
                     Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(target, ev)
    pump(0.3)
    check_true("tooltip 顯示中", QToolTip.isVisible())
    lines = QToolTip.text().split("<br>")
    # 第 2 行剩餘秒數會隨計時變動，只比對格式
    check("tooltip 名稱 / 模式 / 快捷鍵", [lines[0], lines[2], lines[3]],
          ["技能2", "一般", "快捷鍵 F3"])
    check_true("tooltip 剩餘 / 總時間格式",
               lines[1].startswith("剩餘 ") and lines[1].endswith(" / 共 1:00"))

    btn = target._close_rect.center()
    ev2 = QMouseEvent(QEvent.Type.MouseMove, QPointF(btn), QPointF(target.mapToGlobal(btn)),
                      Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
                      Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(target, ev2)
    pump(0.3)
    check("移到關閉鈕：tooltip 換成「關閉」", QToolTip.text(), SkillWindow.CLOSE_TOOLTIP)

    wm.close_all()
    pump(0.1)

    if _failures:
        print(f"\nFAILED: {len(_failures)} check(s)")
        for f in _failures:
            print(f"  - {f}")
        sys.exit(1)
    print("\nAll checks passed.")


if __name__ == "__main__":
    main()
