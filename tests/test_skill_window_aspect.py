"""倒數小窗的技能圖：等比縮放 + 貼在 ws×ws 透明畫布上

兩件事綁在一起：

1. 非方形圖示不該被壓成正方形。images/ 下有 41 張非方形圖示（最極端的「黑字」
   是 100×40），小窗原本用 `resize((ws, ws))` 硬壓，那些圖在小窗裡全是變形的，
   而同一張圖在 V2 卡片上是等比的 —— 同一個技能兩邊長得不一樣。
2. 冷卻遮罩要滿版。圖等比縮完比 ws×ws 小，遮罩若畫在圖自己的尺寸上，扁圖的
   遮罩就只蓋到小窗中間那一條；圖示去白底之後大半透明，遮罩又只作用在圖自己
   的範圍內，淡到幾乎看不出來。所以圖先貼到 ws×ws 的**透明**畫布正中央，
   base 恆為正方形，遮罩自然滿版，短邊留白仍透出底下的畫面。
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


@pytest.mark.parametrize("src_wh, expect_bbox", [
    # bbox = 不透明內容在 ws×ws 畫布上的範圍（left, upper, right, lower）
    ((100, 40), (0, 19, 64, 45)),   # 扁圖 → 64×26，垂直置中
    ((24, 34),  (9, 0, 54, 64)),    # 直立圖 → 45×64，水平置中
    ((50, 50),  (0, 0, 64, 64)),    # 方形圖 → 填滿，不留白
])
def test_image_keeps_aspect_and_centers(qapp, tmp_path, src_wh, expect_bbox):
    w = _make(qapp, _png(tmp_path, "icon.png", src_wh))
    try:
        base = w._base_pil_image
        # 畫布恆為正方形（遮罩靠它滿版）
        assert base.size == (WS, WS)
        # 圖本身等比且置中：量不透明內容的外框
        assert base.getbbox() == expect_bbox
        content_w = expect_bbox[2] - expect_bbox[0]
        content_h = expect_bbox[3] - expect_bbox[1]
        assert max(content_w, content_h) == WS
        # 長寬比和來源一致（容許縮放取整的 1px 誤差）
        assert abs(content_w / content_h - src_wh[0] / src_wh[1]) < 0.05
    finally:
        w.deleteLater()


def test_padding_stays_transparent(qapp, tmp_path):
    """短邊留白不補底色 —— 補了就會在小窗上多一塊方底"""
    w = _make(qapp, _png(tmp_path, "wide.png", (100, 40)))
    try:
        assert w._base_pil_image.getpixel((0, 0))[3] == 0
    finally:
        w.deleteLater()


def test_missing_image_falls_back_to_square_block(qapp, tmp_path):
    """缺圖仍是 ws×ws 灰方塊"""
    w = _make(qapp, str(tmp_path / "does_not_exist.png"))
    try:
        assert w._base_pil_image.size == (WS, WS)
    finally:
        w.deleteLater()


def test_overlay_mask_spans_window_box_not_image(qapp, tmp_path):
    """冷卻遮罩畫在 ws×ws 的圖框上，不是圖自己的尺寸

    扁圖最能看出差別：遮罩若只有 64×26，小窗上下兩段就完全沒有被蓋到。
    """
    w = _make(qapp, _png(tmp_path, "wide.png", (100, 40)))
    try:
        pix = w._create_overlay_pixmap(1.0)        # 全遮
        assert (pix.width(), pix.height()) == (WS, WS)
    finally:
        w.deleteLater()


def test_overlay_covers_transparent_padding(qapp, tmp_path):
    """遮罩要蓋到圖以外的留白區 —— 去白底的圖示大半透明，只蓋圖等於看不見"""
    w = _make(qapp, _png(tmp_path, "wide.png", (100, 40)))
    try:
        img = w._create_overlay_pixmap(1.0).toImage()
        # 扁圖的 y=5 那列全是留白（圖從 y=19 才開始），全遮時仍該被蓋上
        assert img.pixelColor(WS // 2, 5).alpha() > 0
    finally:
        w.deleteLater()


def test_overlay_rounds_corners(qapp, tmp_path):
    """滿版遮罩的四角要裁圓，否則會戳出小窗外框的圓弧之外"""
    w = _make(qapp, _png(tmp_path, "wide.png", (100, 40)))
    try:
        img = w._create_overlay_pixmap(1.0).toImage()
        assert img.pixelColor(0, 0).alpha() == 0          # 角落被裁掉
        assert img.pixelColor(WS // 2, 0).alpha() > 0     # 同一列的中間仍有遮罩
    finally:
        w.deleteLater()


def test_partial_progress_fills_from_bottom(qapp, tmp_path):
    """遮罩由下往上長：半滿時下半被蓋、上半沒有"""
    w = _make(qapp, _png(tmp_path, "sq.png", (50, 50)))
    try:
        img = w._create_overlay_pixmap(0.5).toImage()
        assert img.pixelColor(WS // 2, WS - 5).alpha() > 0    # 下半：有遮罩
        base_top = w._base_pil_image.getpixel((WS // 2, 5))
        top = img.pixelColor(WS // 2, 5)
        assert (top.red(), top.green(), top.blue()) == base_top[:3]   # 上半：原色
    finally:
        w.deleteLater()
