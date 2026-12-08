"""倒數小窗的技能圖等比縮放 — 非方形圖示不該被壓成正方形

images/ 下有 41 張非方形圖示（最極端的「黑字」是 100×40）。小窗原本用
`resize((ws, ws))` 強制壓成正方形，那些圖在小窗裡全是變形的，而同一張圖
在 V2 卡片上是等比的 —— 同一個技能兩邊長得不一樣。
"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PIL import Image  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from src.ui.skill_window import SkillWindow  # noqa: E402

WS = 64


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _make(qapp, image_path) -> SkillWindow:
    return SkillWindow(
        skill={"name": "測試技能", "cooldown": 60},
        player="",
        position=(100, 100),
        skill_image=None,
        on_close=lambda _w: None,
        enable_sound=False,
        skill_id="aspect_test",
        window_size=WS,
        start_at_zero=True,
        skill_image_path=image_path,
    )


def _png(tmp_path, name, wh):
    p = tmp_path / name
    Image.new("RGBA", wh, (255, 0, 0, 255)).save(p)
    return str(p)


@pytest.mark.parametrize("src_wh, expect_wh, expect_offset", [
    ((100, 40), (64, 26), (0, 19)),   # 扁圖：垂直置中
    ((24, 34),  (45, 64), (9, 0)),    # 直立圖：水平置中
    ((50, 50),  (64, 64), (0, 0)),    # 方形圖：維持原行為、不偏移
])
def test_image_keeps_aspect_and_centers(qapp, tmp_path, src_wh, expect_wh, expect_offset):
    w = _make(qapp, _png(tmp_path, "icon.png", src_wh))
    try:
        base = w._base_pil_image
        assert (base.width, base.height) == expect_wh
        assert max(base.width, base.height) == WS
        assert (w._img_dx, w._img_dy) == expect_offset
    finally:
        w.deleteLater()


def test_missing_image_falls_back_to_square_block(qapp, tmp_path):
    """缺圖仍是 ws×ws 灰方塊，偏移為 0（維持原行為）"""
    w = _make(qapp, str(tmp_path / "does_not_exist.png"))
    try:
        assert w._base_pil_image.size == (WS, WS)
        assert (w._img_dx, w._img_dy) == (0, 0)
    finally:
        w.deleteLater()


def test_overlay_mask_spans_image_not_window_box(qapp, tmp_path):
    """冷卻遮罩畫在圖片自己的高度上，不是 ws —— 否則扁圖的遮罩會對不上"""
    w = _make(qapp, _png(tmp_path, "wide.png", (100, 40)))
    try:
        pix = w._create_overlay_pixmap(1.0)        # 全遮
        assert (pix.width(), pix.height()) == (64, 26)
    finally:
        w.deleteLater()
