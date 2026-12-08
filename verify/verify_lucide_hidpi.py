"""
lucide 圖示的 high-DPI 驗證腳本

執行：`python verify/verify_lucide_hidpi.py` —— 全部通過時 exit code = 0

## 為什麼需要這支

`lucide_pixmap` 必須同時做兩件事，缺一個都會有人看到糊掉的圖示：

- 以 **size × dpr 實體像素**建立 pixmap 並 `setDevicePixelRatio(dpr)` ——
  否則 125% / 150% / 200% 縮放的螢幕上，Qt 只能把 dpr=1 的點陣圖放大，邊緣糊掉
- 實體像素數再乘 `_OVERSAMPLE` 渲染後平滑縮回 ——
  否則小尺寸 icon 的對角線會因抗鋸齒落在奇偶像素格而視覺歪斜

這兩件事曾經各被實作過一次，但在 2026-04-27 的 merge（21b0e5f）裡 dpr 那半被
超採樣那半覆蓋掉，而當時守著它的驗證腳本也在 v4.3.0 被一起刪除，所以沒有任何
測試會紅 —— CHANGELOG 甚至還寫著「HiDPI 螢幕不再模糊」。這支就是補回那張網。

開發機多半是 100% 縮放，dpr 永遠是 1.0，光靠眼睛看不出退化，所以這裡 patch
`_device_pixel_ratio` 來模擬各種縮放比例。

## 涵蓋

- dpr 1.0 / 1.25 / 1.5 / 2.0：實體尺寸 = round(size × dpr)，dpr 有設上去
- **邏輯尺寸恆等於 size** —— 版面不會因為螢幕縮放而跑掉（最關鍵的不變量）
- cache key 含 dpr：不同縮放比例不會互相撞到對方的圖
- 超採樣還在：不是把低解析度圖放大充數
- 下游置中：縮圖卡片用邏輯尺寸算，dpr≠1 時圖示不會被推出框外
"""

from __future__ import annotations

# 腳本位於 verify/，專案根目錄要自己補進 sys.path 才 import 得到 src/
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import sys  # noqa: E402
from unittest.mock import patch  # noqa: E402

from PySide6.QtWidgets import QApplication  # noqa: E402

_app = QApplication.instance() or QApplication(sys.argv)

from src.ui_v2 import lucide  # noqa: E402


_failures: list[str] = []


def check(label: str, got, expected):
    if got == expected:
        print(f"  OK   {label}")
    else:
        print(f"  FAIL {label}: got {got!r}, expected {expected!r}")
        _failures.append(label)


def _pixmap_at(dpr: float, name: str = "settings", size: int = 16):
    """在指定 dpr 下取一張全新的 pixmap（清掉 cache 避免拿到別的 dpr 的）"""
    lucide._cache.clear()
    with patch.object(lucide, "_device_pixel_ratio", return_value=dpr):
        return lucide.lucide_pixmap(name, color="#ffffff", size=size)


# ════════════════════════════════════════════════════════════
# 各縮放比例下的實體尺寸與 dpr
# ════════════════════════════════════════════════════════════

def test_physical_size_and_dpr():
    """實體像素 = round(size × dpr)，且 dpr 真的設在 pixmap 上"""
    for dpr, size, expect_phys in (
        (1.0,  16, 16),
        (1.25, 16, 20),
        (1.5,  16, 24),
        (2.0,  16, 32),
        # 下面兩筆是 .5 的邊界：Python 的 round() 是 banker's rounding（往偶數靠），
        # 16.5 → 16、22.5 → 22。釘住它，改用 math.ceil / floor 時這裡會紅。
        # （尺寸本身不綁任何 UI，純粹挑能踩到 .5 的組合）
        (1.5,  11, 16),   # 11 × 1.5 = 16.5
        (1.25, 18, 22),   # 18 × 1.25 = 22.5
    ):
        pix = _pixmap_at(dpr, size=size)
        check(f"dpr {dpr} size {size} → 實體寬 {expect_phys}", pix.width(), expect_phys)
        check(f"dpr {dpr} size {size} → 實體高 {expect_phys}", pix.height(), expect_phys)
        check(f"dpr {dpr} size {size} → pixmap 帶著 dpr",
              round(pix.devicePixelRatio(), 6), dpr)


def test_logical_size_is_stable():
    """邏輯尺寸恆等於 size —— 呼叫端以 size 置中才不會因螢幕縮放跑版

    這是整支腳本最重要的一條：實體像素可以變，版面不能跟著變。
    """
    for dpr in (1.0, 1.25, 1.5, 2.0):
        for size in (11, 12, 14, 16, 18, 20, 40):
            pix = _pixmap_at(dpr, size=size)
            logical = round(pix.width() / pix.devicePixelRatio())
            check(f"dpr {dpr} size {size} → 邏輯寬仍是 {size}", logical, size)


# ════════════════════════════════════════════════════════════
# cache
# ════════════════════════════════════════════════════════════

def test_cache_key_includes_dpr():
    """cache key 不含 dpr 的話，換螢幕後會拿到前一個 dpr 的圖"""
    lucide._cache.clear()
    with patch.object(lucide, "_device_pixel_ratio", return_value=1.0):
        small = lucide.lucide_pixmap("settings", color="#ffffff", size=16)
    with patch.object(lucide, "_device_pixel_ratio", return_value=2.0):
        large = lucide.lucide_pixmap("settings", color="#ffffff", size=16)
    check("dpr 1.0 拿到 16px", small.width(), 16)
    check("dpr 2.0 沒撞到 cache，拿到 32px", large.width(), 32)
    check("兩種 dpr 各存一筆 cache", len(lucide._cache), 2)


def test_cache_hit_returns_same_object():
    """同參數第二次呼叫走 cache（不重新渲染 SVG）"""
    lucide._cache.clear()
    with patch.object(lucide, "_device_pixel_ratio", return_value=1.5):
        first = lucide.lucide_pixmap("search", color="#ffffff", size=13)
        second = lucide.lucide_pixmap("search", color="#ffffff", size=13)
    check("第二次命中 cache", second is first, True)
    check("cache 只有一筆", len(lucide._cache), 1)


# ════════════════════════════════════════════════════════════
# 超採樣沒有被犧牲掉
# ════════════════════════════════════════════════════════════

def test_oversample_still_applied():
    """超採樣倍率仍在，且是乘在實體像素數上（不是乘在邏輯尺寸上）

    只驗設定值與縮放來源尺寸 —— 真正的「線條有沒有歪」要靠眼睛，
    見 verify 產出的對照圖。這裡擋的是「有人為了省效能把它關掉」。
    """
    check("_OVERSAMPLE 仍 >= 2", lucide._OVERSAMPLE >= 2, True)

    # 無法直接觀測中間那張超採樣 pixmap，改以結果反推：
    # dpr=2 的 32px 圖，必須不等於「dpr=1 的 16px 圖再放大到 32px」——
    # 若 dpr 那半被拿掉，兩者就會一模一樣。
    real = _pixmap_at(2.0, size=16)
    naive = _pixmap_at(1.0, size=16).scaled(32, 32)
    check("dpr 2.0 的圖不是 dpr 1.0 放大充數的",
          real.toImage() == naive.toImage(), False)


# ════════════════════════════════════════════════════════════
# 下游版面：拿 width() 置中的地方要用邏輯尺寸
# ════════════════════════════════════════════════════════════

def test_window_picker_centers_with_logical_size():
    """縮圖卡片退回 lucide 圖示時，dpr≠1 也要置中而不是被推出框外"""
    from src.ui_v2.dialogs import window_picker_dialog_v2 as wp

    thumb_w, thumb_h = wp._THUMB_W, wp._THUMB_H
    for dpr in (1.0, 1.5, 2.0):
        pix = _pixmap_at(dpr, name="image", size=40)
        ratio = pix.devicePixelRatio() or 1.0
        px = 8 + (thumb_w - pix.width() / ratio) / 2
        py = 8 + (thumb_h - pix.height() / ratio) / 2
        # 邏輯寬固定 40 → 置中座標與 dpr 無關
        check(f"dpr {dpr} 縮圖置中 x", int(px), 8 + (thumb_w - 40) // 2)
        check(f"dpr {dpr} 縮圖置中 y", int(py), 8 + (thumb_h - 40) // 2)


def main():
    print("── 實體尺寸與 dpr ──")
    test_physical_size_and_dpr()
    print("── 邏輯尺寸穩定（版面不跑掉）──")
    test_logical_size_is_stable()
    print("── cache ──")
    test_cache_key_includes_dpr()
    test_cache_hit_returns_same_object()
    print("── 超採樣 ──")
    test_oversample_still_applied()
    print("── 下游置中 ──")
    test_window_picker_centers_with_logical_size()

    lucide._cache.clear()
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
