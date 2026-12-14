"""倒數小窗不能有 alpha=0 的區域 —— 那些地方點擊會穿透到遊戲

`WA_TranslucentBackground` 讓小窗成為分層視窗，Windows 對分層視窗是**逐像素用
alpha 做命中測試**：alpha=0 的像素被當成「不在視窗上」，點擊直接穿到背後的遊戲，
連本行程都收不到事件 —— 任何 mousePressEvent / event filter 都攔不到，所以這不是
widget 層級能補救的問題，只能確保真的畫出 alpha>0 的像素。

實測（window_size=64、小窗 68×100）補保底層之前：

- 計時文字區只畫數字，筆畫以外整片 alpha=0 → 該區 86.4% 穿透
- 圖示自己透明的部分也一樣（瀑布 68.7% 透明）
- 整個小窗閒置時 56.8% 點不到；就算換成完全不透明的圖示也還有 27.5%（全部來自文字區）

paintEvent 開頭鋪的 HIT_TEST_ALPHA 保底層就是為了這個。
"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PIL import Image, ImageChops  # noqa: E402
from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from src.ui.skill_window import SkillWindow  # noqa: E402

WS = 64


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _png(tmp_path, name, wh, alpha):
    p = tmp_path / name
    Image.new("RGBA", wh, (255, 0, 0, alpha)).save(p)
    return str(p)


def _render(qapp, image_path, progress):
    """把小窗畫到全透明的畫布上，回傳 PIL RGBA —— 沒畫到的地方會留 alpha=0

    刻意不用 numpy：它不在 requirements 裡，而且一旦進了打包用的 venv，
    PyInstaller 的 PIL hook 就會把它收進產物（v4.20.1 因此夾帶 25.8 MB，
    v4.20.2 才清掉）。Pillow 本來就是執行期依賴，夠用。
    """
    w = SkillWindow(
        skill={"name": "測試技能", "cooldown": 60},
        player="",
        position=(100, 100),
        skill_image=None,
        on_close=lambda _w: None,
        enable_sound=False,
        skill_id="hit_test",
        window_size=WS,
        start_at_zero=True,
        skill_image_path=image_path,
    )
    try:
        w._last_overlay_degree = -1
        w._update_overlay(progress)
        w.show()
        qapp.processEvents()
        img = QImage(w.size(), QImage.Format.Format_ARGB32)
        img.fill(0)
        w.render(img, QPoint(0, 0))
        # ARGB32 在小端序機器上的 byte 排列是 BGRA；bytesPerLine 當 stride，
        # 不假設它等於 width*4
        return Image.frombuffer(
            "RGBA", (img.width(), img.height()), bytes(img.constBits()),
            "raw", "BGRA", img.bytesPerLine(), 1,
        )
    finally:
        w.deleteLater()


def _hole_ratio(rgba):
    """alpha=0 的像素佔比（0.0 ~ 1.0）"""
    alpha = rgba.getchannel("A")
    return alpha.histogram()[0] / (rgba.width * rgba.height)


@pytest.mark.parametrize("src_alpha", [255, 128, 0])
@pytest.mark.parametrize("progress", [0.0, 0.5, 1.0])
def test_no_fully_transparent_pixels(qapp, tmp_path, src_alpha, progress):
    """不論圖示自己多透明、也不論冷卻到哪，整片都不該有 alpha=0"""
    path = _png(tmp_path, f"a{src_alpha}.png", (100, 40), src_alpha)
    holes = _hole_ratio(_render(qapp, path, progress))
    assert holes == 0.0, f"{holes * 100:.1f}% 的面積 alpha=0，那些地方會穿透"


def test_missing_image_also_covered(qapp, tmp_path):
    """缺圖走灰方塊 fallback，一樣不能有洞"""
    assert _hole_ratio(_render(qapp, str(tmp_path / "nope.png"), 0.0)) == 0.0


def test_timer_text_area_is_covered(qapp, tmp_path):
    """文字區是洞最大的一塊（補之前 86.4%），單獨守一條"""
    path = _png(tmp_path, "opaque.png", (64, 64), 255)
    rgba = _render(qapp, path, 0.0)
    band = rgba.crop((0, 0, rgba.width, WS // 3))
    assert _hole_ratio(band) == 0.0


def test_backing_layer_is_visually_negligible(qapp, tmp_path):
    """保底層壓在白底上也不該看得出來 —— 容許 3/255，實測最差 2.28"""
    path = _png(tmp_path, "opaque.png", (64, 64), 255)

    def composited(hit_alpha, bg):
        """疊到指定背景上 —— alpha=0 的像素 RGB 是未定義的，不合成就比會得到
        巨大但無意義的差值（實測直接比 RGB 得 170/255，合成後才是 2/255）"""
        original = SkillWindow.HIT_TEST_ALPHA
        SkillWindow.HIT_TEST_ALPHA = hit_alpha
        try:
            rgba = _render(qapp, path, 0.5)
        finally:
            SkillWindow.HIT_TEST_ALPHA = original
        base = Image.new("RGB", rgba.size, bg)
        base.paste(rgba, mask=rgba.getchannel("A"))
        return base

    for bg in ((0, 0, 0), (255, 255, 255), (200, 210, 225)):
        diff = ImageChops.difference(
            composited(SkillWindow.HIT_TEST_ALPHA, bg), composited(0, bg)
        )
        worst = max(hi for _lo, hi in diff.getextrema())
        assert worst <= 3, f"背景 {bg} 上差了 {worst}/255，看得出來了"
