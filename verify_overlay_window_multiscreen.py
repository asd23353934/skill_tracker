"""浮動圖片小窗跨螢幕拖曳驗證 —— 尺寸不得縮水（縮水＝繪製被裁切／破版）

背景：小窗的拖曳是自己用 move() 搬視窗（不是系統原生拖曳）。拖進 DPI 縮放比例
不同的螢幕時 Windows 送 WM_DPICHANGED，Qt 對「setGeometry 引發的 DPI 變化」不會
套用系統建議的新矩形 → 視窗保留舊的實體像素大小 → 邏輯尺寸縮水 → paintEvent
仍以 img_w / img_h 作畫，超出部分被裁掉，關閉鈕與右下角縮放把手也點不到。

與技能小窗的差異：浮動圖片可由使用者自由縮放（右下角把手 / 方向鍵），期望尺寸是
會變的 img_w / img_h，所以除了自癒本身，還要確認自癒沒有擋掉使用者改尺寸。

驗證項目：
1. 建立當下 邏輯尺寸 == 顯示尺寸
2. 逐格模擬整組拖曳掃過所有螢幕（含跨螢幕邊界），每一步尺寸都不得改變
3. 人工把尺寸弄縮（模擬 DPI 切換的後果）後，尺寸必須立刻被改回來
4. 使用者主動改尺寸（把手 / 方向鍵）不被自癒擋掉，之後自癒跟著新尺寸走

執行：
    python verify_overlay_window_multiscreen.py

只有一台螢幕、或多台螢幕縮放比例相同時，第 2 項的跨 DPI 情境不會真的發生；
加 --emulate-dpi 可讓 Qt 把第二台螢幕當成 150% 縮放來跑（重新啟動自己）：
    python verify_overlay_window_multiscreen.py --emulate-dpi
"""

import os
import subprocess
import sys
import tempfile

try:                                    # Windows cp950 console 無法輸出 ⚠️，轉 utf-8
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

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


def _image_path() -> str:
    """取一張實體圖片 —— 優先用專案 icon.png，沒有就臨時畫一張"""
    here = os.path.dirname(os.path.abspath(__file__))
    icon = os.path.join(here, "icon.png")
    if os.path.exists(icon):
        return icon
    from PIL import Image
    tmp = os.path.join(tempfile.gettempdir(), "overlay_multiscreen_demo.png")
    Image.new("RGBA", (240, 180), (12, 34, 56, 255)).save(tmp)
    return tmp


def main() -> int:
    if "--emulate-dpi" in sys.argv:
        return _reexec_with_emulated_dpi()

    from PySide6.QtWidgets import QApplication

    from src.ui.overlay_window import OverlayWindow

    app = QApplication.instance() or QApplication(sys.argv)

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

    start_x, start_y = 300, 300
    init_w, init_h = 200, 150

    win = OverlayWindow(
        overlay_id="multiscreen_demo",
        image_path=_image_path(),
        alpha=1.0,
        position=(start_x, start_y),
        on_close=lambda _oid: None,
        on_position_change=lambda *_a: None,
        on_size_change=lambda *_a: None,
        width=init_w,
        height=init_h,
    )
    app.processEvents()

    canvas = (win.img_w, win.img_h)
    print(f"\n[1] 建立當下（顯示尺寸 {canvas[0]}x{canvas[1]}）")
    check("邏輯尺寸 == 顯示尺寸", (win.width(), win.height()), canvas)

    print("\n[2] 逐格拖曳掃過所有螢幕")
    # union 全螢幕範圍，每 40px 走一步（跨螢幕邊界一定會被踩到）
    # update_position 就是 mouseMoveEvent 拖曳走的那條 move() 路徑
    union = None
    for s in screens:
        union = s.geometry() if union is None else union.united(s.geometry())

    bad_steps = []
    y = union.top() + union.height() // 2
    for x in range(union.left() + 60, union.right() - 60, 40):
        win.update_position(x, y)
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
    check("縮小當下就被改回顯示尺寸", (win.width(), win.height()), canvas)
    app.processEvents()
    check("事件跑完仍是顯示尺寸", (win.width(), win.height()), canvas)
    win.update_position(start_x + 40, start_y + 40)
    app.processEvents()
    check("再移動一次仍是顯示尺寸", (win.width(), win.height()), canvas)

    print("\n[4] 使用者主動改尺寸（自癒不得擋掉，且要跟著新值走）")
    grown = (canvas[0] + 60, canvas[1] + 45)
    win._apply_resize(*grown)           # 右下角把手拖曳走的路徑
    app.processEvents()
    check("把手放大後 img_w/img_h 更新", (win.img_w, win.img_h), grown)
    check("把手放大後邏輯尺寸跟上", (win.width(), win.height()), grown)

    step = OverlayWindow._RESIZE_STEP
    win._resize_by(step, step)          # 方向鍵走的路徑
    app.processEvents()
    keyed = (grown[0] + step, grown[1] + step)
    check("方向鍵放大後邏輯尺寸跟上", (win.width(), win.height()), keyed)

    win.setMinimumSize(0, 0)
    win.setMaximumSize(_SIZE_MAX, _SIZE_MAX)
    win.resize(int(keyed[0] / 1.5), int(keyed[1] / 1.5))
    check("改尺寸後再被外力縮小 → 補回的是新尺寸",
          (win.width(), win.height()), keyed)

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
