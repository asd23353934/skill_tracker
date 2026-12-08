"""技能小窗跨螢幕拖曳驗證 —— 尺寸不得縮水（縮水＝繪製被裁切／破版）

背景：小窗的拖曳是自己用 move() 搬視窗（不是系統原生拖曳）。拖進 DPI 縮放比例
不同的螢幕時 Windows 送 WM_DPICHANGED，Qt 對「setGeometry 引發的 DPI 變化」不會
套用系統建議的新矩形 → 視窗保留舊的實體像素大小 → 邏輯尺寸縮水 → paintEvent
仍以 _canvas_width / _total_height 作畫，超出部分被裁掉，關閉／重置鈕也點不到。

驗證項目：
1. 建立當下 邏輯尺寸 == 畫布尺寸
2. 逐格模擬整組拖曳掃過所有螢幕（含跨螢幕邊界），每一步尺寸都不得改變
3. 人工把尺寸弄縮（模擬 DPI 切換的後果）後，尺寸必須立刻被改回來

執行：
    python verify_skill_window_multiscreen.py

只有一台螢幕、或多台螢幕縮放比例相同時，第 2 項的跨 DPI 情境不會真的發生；
加 --emulate-dpi 可讓 Qt 把第二台螢幕當成 150% 縮放來跑（重新啟動自己）：
    python verify_skill_window_multiscreen.py --emulate-dpi
"""

import os
import subprocess
import sys

try:                                    # Windows cp950 console 無法輸出 ⚠️，轉 utf-8
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# QWIDGETSIZE_MAX — PySide6 未匯出，用 Qt 原始值解除尺寸上限
_SIZE_MAX = 16777215

_failures: list[str] = []


def check(label: str, got, expected):
    if got == expected:
        print(f"  OK   {label}")
    else:
        print(f"  FAIL {label}: got {got!r}, expected {expected!r}")
        _failures.append(label)


def _reexec_with_emulated_dpi() -> int:
    """把第二台螢幕當 150% 縮放重新跑一次自己（本機螢幕縮放相同時用）"""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    names = [s.name() for s in app.screens()]
    if len(names) < 2:
        print("⚠️  只有一台螢幕，無法模擬跨螢幕 DPI 切換")
        return 1
    factors = ";".join(
        f"{n}={1.5 if i else 1}" for i, n in enumerate(names)
    )
    print(f"重新啟動並套用 QT_SCREEN_SCALE_FACTORS={factors!r}\n")
    env = dict(os.environ, QT_SCREEN_SCALE_FACTORS=factors)
    argv = [a for a in sys.argv[1:] if a != "--emulate-dpi"]
    return subprocess.call([sys.executable, os.path.abspath(__file__), *argv], env=env)


class _StubApp:
    """WindowManager 群組拖曳所需的最小 app 介面"""

    def __init__(self, start_x: int, start_y: int, window_size: int):
        self.skill_start_x = start_x
        self.skill_start_y = start_y
        self.window_size = window_size


def main() -> int:
    if "--emulate-dpi" in sys.argv:
        return _reexec_with_emulated_dpi()

    from PySide6.QtWidgets import QApplication

    from src.ui.skill_window import SkillWindow
    from src.ui.window_manager import WindowManager

    app = QApplication.instance() or QApplication(sys.argv)

    here = os.path.dirname(os.path.abspath(__file__))
    icon = os.path.join(here, "icon.png")

    screens = app.screens()
    print("[0] 螢幕")
    for s in screens:
        g = s.geometry()
        print(f"     {s.name()!r} {g.width()}x{g.height()} @({g.x()},{g.y()}) "
              f"dpr={s.devicePixelRatio()}")
    dprs = {s.devicePixelRatio() for s in screens}
    if len(screens) < 2:
        print("     ⚠️  只有一台螢幕 —— 跨螢幕情境不會觸發，只跑自癒檢查")
    elif len(dprs) == 1:
        print("     ⚠️  所有螢幕縮放相同 —— 真正的 DPI 切換不會發生，"
              "可加 --emulate-dpi 模擬")

    window_size = 64
    start_x, start_y = 300, 300
    stub = _StubApp(start_x, start_y, window_size)
    wm = WindowManager(app=stub)

    win = SkillWindow(
        skill={"name": "跨螢幕測試", "cooldown": 300, "hotkey": "F1"},
        player="",
        position=(start_x, start_y),
        skill_image=None,
        on_close=lambda _w: None,
        enable_sound=False,
        skill_id="multiscreen_demo",
        window_size=window_size,
        skill_image_path=icon if os.path.exists(icon) else None,
        title="跨螢幕測試",
        on_drag_start=wm.on_drag_start,
        on_drag_motion=wm.on_drag_motion,
    )
    wm.active_windows["multiscreen_demo"] = win
    wm.window_order.append("multiscreen_demo")
    app.processEvents()

    canvas = (win._canvas_width, win._total_height)
    print(f"\n[1] 建立當下（畫布尺寸 {canvas[0]}x{canvas[1]}）")
    check("邏輯尺寸 == 畫布尺寸", (win.width(), win.height()), canvas)

    print("\n[2] 逐格拖曳掃過所有螢幕")
    # union 全螢幕範圍，每 40px 走一步（跨螢幕邊界一定會被踩到）
    union = None
    for s in screens:
        union = s.geometry() if union is None else union.united(s.geometry())
    wm.on_drag_start(start_x, start_y)

    bad_steps = []
    y = union.top() + union.height() // 2
    for x in range(union.left() + 60, union.right() - 60, 40):
        wm.on_drag_motion(x, y)
        app.processEvents()
        if (win.width(), win.height()) != canvas:
            scr = win.windowHandle().screen() if win.windowHandle() else None
            bad_steps.append((x, win.width(), win.height(),
                              scr.name() if scr else "?", win.devicePixelRatioF()))
    if bad_steps:
        print(f"     前 5 個異常步（共 {len(bad_steps)}）：")
        for step in bad_steps[:5]:
            print(f"       x={step[0]} size={step[1]}x{step[2]} "
                  f"screen={step[3]!r} dpr={step[4]}")
    check("拖曳全程尺寸不變", bad_steps, [])

    print("\n[3] 外力把尺寸改小 → 自癒")
    # 小窗以 setFixedSize 固定尺寸，一般 resize 會被 Qt 擋掉；先解掉上下限再縮，
    # 等同於平台層繞過 Qt 尺寸約束把視窗改小（DPI 切換實際造成的結果）
    win.setMinimumSize(0, 0)
    win.setMaximumSize(_SIZE_MAX, _SIZE_MAX)
    win.resize(int(canvas[0] / 1.5), int(canvas[1] / 1.5))
    check("縮小當下就被改回畫布尺寸", (win.width(), win.height()), canvas)
    app.processEvents()
    check("事件跑完仍是畫布尺寸", (win.width(), win.height()), canvas)
    win.update_position(start_x + 40, start_y + 40)
    app.processEvents()
    check("再移動一次仍是畫布尺寸", (win.width(), win.height()), canvas)

    win.close()
    app.processEvents()

    if _failures:
        print(f"\nFAILED: {len(_failures)} check(s)")
        for f in _failures:
            print(f"  - {f}")
        return 1
    print("\nAll checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
