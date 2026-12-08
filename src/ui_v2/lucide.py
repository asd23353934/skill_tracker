"""
Lucide SVG 圖示載入器
讀取 src/ui_v2/icons/*.svg，替換 currentColor → 實際色，回傳 QPixmap / QIcon
"""

import os
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtGui import QPixmap, QPainter, QIcon, QGuiApplication
from PySide6.QtCore import Qt, QByteArray

ICON_DIR = os.path.join(os.path.dirname(__file__), "icons")
_cache: dict = {}


_OVERSAMPLE = 4   # 實體像素數再乘此倍率渲染 SVG，再平滑縮回


def _device_pixel_ratio() -> float:
    """目前主螢幕的 device pixel ratio（取不到時回 1.0）"""
    if QGuiApplication.instance() is None:
        return 1.0
    screen = QGuiApplication.primaryScreen()
    return float(screen.devicePixelRatio()) if screen is not None else 1.0


def lucide_pixmap(name: str, color: str = "#ffffff",
                  size: int = 16, stroke: float = 2.0) -> QPixmap:
    """載入 Lucide SVG 並回傳 QPixmap（繪製時佔 size × size **邏輯**像素）。

    兩層處理各解一個問題，缺一不可：

    - **devicePixelRatio**：以 size×dpr 實體像素建立 pixmap 並 setDevicePixelRatio，
      125% / 150% / 200% 縮放的螢幕上才不會被 Qt 點陣放大成糊邊。
    - **超採樣**：實體像素數再乘 _OVERSAMPLE 渲染後平滑縮回，避免小尺寸 icon
      的對角線因抗鋸齒落在奇偶像素格而視覺歪斜。

    > ⚠️ 回傳的 pixmap，width() / height() 是**實體**像素（= round(size × dpr)），
    > 不等於 size。要算版面請直接用 size，或 `pix.width() / pix.devicePixelRatio()`。
    > `painter.drawPixmap(x, y, pix)` 本身會依 dpr 換算，畫出來一律是 size 邏輯像素，
    > 所以以 size 為準置中的呼叫端不需要改。

    已知限制：dpr 取**主螢幕**。多螢幕各自縮放比例不同時，副螢幕上的視窗仍沿用
    主螢幕的 dpr；且 cache 命中後不會因視窗被拖到別的螢幕而重算。

    Args:
        name:   icon 檔名（不含 .svg）
        color:  線條顏色（替換 SVG 內的 currentColor）
        size:   邏輯邊長（像素）
        stroke: 線寬；lucide 原生為 2.0，傳其他值才會改寫

    Returns:
        已設好 devicePixelRatio 的 QPixmap
    """
    dpr = _device_pixel_ratio()
    key = (name, color, size, stroke, dpr)
    if key in _cache:
        return _cache[key]

    path = os.path.join(ICON_DIR, f"{name}.svg")
    with open(path, "r", encoding="utf-8") as f:
        svg = f.read()
    svg = svg.replace("currentColor", color)
    if stroke != 2.0:
        svg = svg.replace('stroke-width="2"', f'stroke-width="{stroke}"')

    phys = max(1, int(round(size * dpr)))
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    hi = max(1, phys * _OVERSAMPLE)
    hi_pix = QPixmap(hi, hi)
    hi_pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(hi_pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(p)
    p.end()

    pix = hi_pix.scaled(
        phys, phys,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    pix.setDevicePixelRatio(dpr)
    _cache[key] = pix
    return pix


def lucide_icon(name: str, color: str = "#ffffff",
                size: int = 16, stroke: float = 2.0) -> QIcon:
    return QIcon(lucide_pixmap(name, color, size, stroke))
