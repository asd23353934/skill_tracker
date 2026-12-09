"""全 app 文字對比驗證 — WCAG 2.1 AA

為什麼要有這支：指令頁改版時實測發現 `TEXT_DIM`（當時 #6e7079）在**每一種**
背景上都不到 4.5:1，而 `FONT_CAPTION` / `FONT_LABEL` 都內建它 —— 等於全 app
的副標、說明文字都偏暗。`TEXT_MUTED`（當時 #454650）更只有 1.46:1，連圖示的
3:1 門檻都過不了。色票是單一來源，所以守在色票這一層最划算。

檢查三層：
1. **色票**：文字用色票在所有背景上 ≥ 4.5:1；`TEXT_MUTED` 是圖示／disabled
   專用，門檻 3:1
2. **用法**：`TEXT_MUTED` 不得拿來當文字色（它只過 3:1，當文字是違規的）
3. **實際頁面**：建真正的 V2AppContext + 每一頁，走訪每個 QLabel 讀它實際的
   顏色與（合成後的）底色現算 —— 半透明底的 chip 只有這樣才量得準

對話框沒有逐一建（需要各自的 parent 與參數），但它們一樣走色票，所以第 1、2
層就涵蓋到了；真正會漏的只有「在 QSS 裡寫死 16 進位顏色」這種寫法。

單獨執行，全綠 exit 0：
    python verify/verify_contrast_aa.py
"""

import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication, QLabel, QWidget   # noqa: E402

from src.ui_v2.theme_v2 import V2Theme as T                   # noqa: E402

AA_TEXT = 4.5        # WCAG 1.4.3 一般文字
AA_NON_TEXT = 3.0    # WCAG 1.4.11 非文字元件（圖示）

_COLOR_RE = re.compile(r"color:\s*(#[0-9a-fA-F]{6})")
_BG_HEX_RE = re.compile(r"background:\s*(#[0-9a-fA-F]{6})")
_BG_RGBA_RE = re.compile(r"background:\s*rgba\((\d+),\s*(\d+),\s*(\d+),\s*(\d+)\)")

_failures: list[str] = []


def check(label, got, want):
    ok = got == want
    print(f"  {'OK  ' if ok else 'FAIL'} {label}")
    if not ok:
        print(f"       got={got!r} want={want!r}")
        _failures.append(label)


# ── 對比計算 ───────────────────────────────────────────────

def _rgb(hex_color: str) -> list[int]:
    h = hex_color.lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)]


def _luminance(rgb: list[int]) -> float:
    chans = [c / 255 for c in rgb]
    chans = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
             for c in chans]
    return 0.2126 * chans[0] + 0.7152 * chans[1] + 0.0722 * chans[2]


def contrast(fg, bg) -> float:
    f = _rgb(fg) if isinstance(fg, str) else fg
    b = _rgb(bg) if isinstance(bg, str) else bg
    a, d = _luminance(f), _luminance(b)
    return (max(a, d) + 0.05) / (min(a, d) + 0.05)


def _own_bg(style: str):
    """這個 widget 自己宣告的底色；沒宣告或透明回 None

    回傳 (rgb, alpha)；半透明的要跟下層合成才是真正的背景。
    """
    m = _BG_RGBA_RE.search(style)
    if m:
        r, g, b, a = (int(x) for x in m.groups())
        return [r, g, b], a / 255
    m = _BG_HEX_RE.search(style)
    if m:
        return _rgb(m.group(1)), 1.0
    return None


def resolve_bg(widget, fallback: str) -> list[int]:
    """沿 parent 往上找出這個 widget 實際坐在什麼顏色上

    一律用最亮的背景當 fallback 會太悲觀 —— 卡片上的紫色數字其實坐在
    BG_SURFACE，拿 BG_HOVER 去算會報出根本不存在的失敗。
    半透明層由內往外逐層合成。
    """
    layers = []                      # 由內而外
    w = widget
    while w is not None:
        got = _own_bg(w.styleSheet())
        if got is not None:
            rgb, alpha = got
            layers.append((rgb, alpha))
            if alpha >= 1.0:
                break                # 不透明，下面的看不到了
        w = w.parentWidget()

    base = _rgb(fallback)
    for rgb, alpha in reversed(layers):
        base = [round(alpha * c + (1 - alpha) * base[i])
                for i, c in enumerate(rgb)]
    return base


def _backgrounds() -> list[tuple[str, str]]:
    return [(n, getattr(T, n)) for n in dir(T)
            if n.startswith("BG_") and isinstance(getattr(T, n), str)
            and getattr(T, n).startswith("#")]


def _worst_bg() -> tuple[str, str]:
    """最亮的背景 ＝ 對淺色文字最差的情況（色票層檢查用）

    含 BG_HOVER —— 卡片 hover 時它的子 label 真的坐在那個顏色上，
    所以色票本身必須連這個都撐得住。
    """
    return max(_backgrounds(), key=lambda kv: _luminance(_rgb(kv[1])))


def _page_bg() -> tuple[str, str]:
    """頁面自己的底色（實際頁面檢查的 fallback）

    不能拿 BG_HOVER 當 fallback —— 它是 hover 狀態色，只有被 hover 的那個
    widget 會把它畫在自己的 stylesheet 上（那時 resolve_bg 就讀得到）。
    沒有任何祖先宣告背景的 label，坐的是主視窗的漸層，取其最亮處。
    """
    grad = [(n, getattr(T, n)) for n in ("BG_TOP", "BG_MID", "BG_BOTTOM")]
    return max(grad, key=lambda kv: _luminance(_rgb(kv[1])))


# ── 1. 色票 ────────────────────────────────────────────────

def test_text_tokens_pass_aa():
    print("[test_text_tokens_pass_aa]")
    bad = []
    for token in ("TEXT_HI", "TEXT", "TEXT_DIM"):
        fg = getattr(T, token)
        for name, bg in _backgrounds():
            r = contrast(fg, bg)
            if r < AA_TEXT:
                bad.append(f"{token}({fg}) on {name}({bg}) = {r:.2f}:1")
    check("所有文字色票在所有背景上都過 AA", bad, [])


def test_muted_token_passes_non_text():
    """TEXT_MUTED 定位是圖示／disabled，門檻 3:1 —— 但不能連這個都不過"""
    print("[test_muted_token_passes_non_text]")
    bad = []
    for name, bg in _backgrounds():
        r = contrast(T.TEXT_MUTED, bg)
        if r < AA_NON_TEXT:
            bad.append(f"TEXT_MUTED on {name}({bg}) = {r:.2f}:1")
    check("TEXT_MUTED 在所有背景上都過 3:1", bad, [])


def test_token_hierarchy_is_still_visible():
    """拉高對比不能把四階灰壓成同一個顏色，否則層次就沒了"""
    print("[test_token_hierarchy_is_still_visible]")
    lums = [(n, _luminance(_rgb(getattr(T, n))))
            for n in ("TEXT_MUTED", "TEXT_DIM", "TEXT", "TEXT_HI")]
    ordered = [n for n, _ in lums] == [n for n, _ in sorted(lums, key=lambda x: x[1])]
    check("由暗到亮的順序正確", ordered, True)
    gaps = [round(lums[i + 1][1] - lums[i][1], 3) for i in range(len(lums) - 1)]
    check(f"每一階都拉得開（亮度差 {gaps}）", all(g >= 0.05 for g in gaps), True)


def _accents() -> list[tuple[str, str]]:
    names = ("ORANGE", "BLUE", "CYAN", "GREEN", "PINK", "RED", "PURPLE", "YELLOW")
    return [(n, getattr(T, n)) for n in names if hasattr(T, n)]


def test_accent_on_its_own_tint_passes_aa():
    """chip 慣用「強調色當文字 + alpha(同色, 38) 當底」

    同色相的半透明底會把背景往文字的顏色拉，對比天生有上限 —— 所以文字
    要走 `T.on_tint()`。這項守的是：每個強調色經 on_tint 後，在任何背景上
    都撐得住 AA。新增強調色若太暗會在這裡被擋下來。
    """
    print("[test_accent_on_its_own_tint_passes_aa]")
    bad = []
    for name, accent in _accents():
        fg = T.on_tint(accent)
        for bgname, bg in _backgrounds():
            chip_bg = [round(38 / 255 * c + (1 - 38 / 255) * _rgb(bg)[i])
                       for i, c in enumerate(_rgb(accent))]
            r = contrast(fg, chip_bg)
            if r < AA_TEXT:
                bad.append(f"{name} chip on {bgname} = {r:.2f}:1")
    check("每個強調色當 chip 文字都過 AA", bad, [])


def test_raw_accent_as_text_passes_aa():
    """強調色直接當文字（數字、分類標籤）也要過 —— 這是 PURPLE 之前踩的"""
    print("[test_raw_accent_as_text_passes_aa]")
    base = _page_bg()[1]
    bad = []
    for name, accent in _accents():
        for bgname, bg in (("頁面漸層", base), ("BG_ELEVATED", T.BG_ELEVATED),
                           ("BG_SURFACE", T.BG_SURFACE)):
            r = contrast(accent, bg)
            if r < AA_TEXT:
                bad.append(f"{name}({accent}) on {bgname} = {r:.2f}:1")
    check("每個強調色直接當文字都過 AA", bad, [])


def test_font_specs_use_compliant_colors():
    """FONT_CAPTION / FONT_LABEL 內建的色票必須是過 AA 的那幾個"""
    print("[test_font_specs_use_compliant_colors]")
    bad = []
    for name in dir(T):
        if not name.startswith("FONT_"):
            continue
        spec = getattr(T, name)
        if not (isinstance(spec, tuple) and len(spec) >= 3):
            continue
        token = spec[2]
        if not isinstance(token, str) or not hasattr(T, token):
            continue
        r = contrast(getattr(T, token), _worst_bg()[1])
        if r < AA_TEXT:
            bad.append(f"{name} 用 {token} = {r:.2f}:1")
    check("每個字級規格的預設色都過 AA", bad, [])


# ── 2. 用法 ────────────────────────────────────────────────

def test_muted_is_never_used_as_text_color():
    """TEXT_MUTED 只過 3:1，拿來當文字色就是違規

    圖示用法（lucide_icon / lucide_pixmap / _paint）不在此限。
    """
    print("[test_muted_is_never_used_as_text_color]")
    bad = []
    for path in (ROOT / "src").rglob("*.py"):
        if path.name == "theme_v2.py":
            continue
        for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if "TEXT_MUTED" not in line or line.lstrip().startswith("#"):
                continue
            if "color:" in line or "color_override" in line:
                bad.append(f"{path.relative_to(ROOT)}:{i}")
    check("沒有人拿 TEXT_MUTED 當文字色", bad, [])


# ── 3. 實際頁面 ────────────────────────────────────────────

def _redirect_user_data(tmp_dir: str) -> None:
    """同 verify_app_wiring：把使用者資料導到暫存目錄，不碰開發者自己的設定"""
    import src.infrastructure.config_manager as config_manager_mod

    config_manager_mod.user_data_path = lambda rel="": os.path.join(tmp_dir, rel)
    config_manager_mod.ConfigManager._migrate_legacy_user_dir = (
        lambda self, legacy_dir: None
    )


def test_every_page_label_passes_aa(pages):
    """走訪每一頁實際建出來的 QLabel

    色票層過了不代表頁面過 —— 還是有人會在 QSS 裡寫死顏色。
    """
    print("[test_every_page_label_passes_aa]")
    base_name, base_bg = _page_bg()
    print(f"       （沒宣告背景的 label 以頁面漸層最亮處 {base_name} {base_bg} 計）")
    bad = []
    for key, page in pages.items():
        for lbl in page.findChildren(QLabel):
            style = lbl.styleSheet()
            m = _COLOR_RE.search(style)
            if m is None:
                continue          # 沒指定顏色 → 吃全域 QSS 的 TEXT，過
            fg = m.group(1)
            bg = resolve_bg(lbl, base_bg)
            r = contrast(fg, bg)
            if r < AA_TEXT:
                hexbg = "#%02x%02x%02x" % tuple(bg)
                bad.append(f"[{key}] {lbl.text()[:16]!r} {fg} on {hexbg}"
                           f" = {r:.2f}:1")
    check("每一頁的文字都過 AA", bad, [])


def main():
    tmp_dir = tempfile.mkdtemp(prefix="skill_tracker_contrast_")
    QApplication.instance() or QApplication(sys.argv)

    print("── 色票 ──")
    test_text_tokens_pass_aa()
    test_muted_token_passes_non_text()
    test_token_hierarchy_is_still_visible()
    test_font_specs_use_compliant_colors()

    print("── 強調色 ──")
    test_accent_on_its_own_tint_passes_aa()
    test_raw_accent_as_text_passes_aa()

    print("── 用法 ──")
    test_muted_is_never_used_as_text_color()

    print("── 實際頁面 ──")
    _redirect_user_data(tmp_dir)
    import main_v2
    from src.ui_v2.page_registry import PAGE_REGISTRY

    qapp = QApplication.instance()
    ctx = main_v2.V2AppContext()
    parent = QWidget()
    pages = {}
    for spec in PAGE_REGISTRY:
        try:
            page = spec.factory(parent, ctx)
            page.show()          # showEvent 才真正建卡片，不 show 會漏掉一堆 label
            qapp.processEvents()
            pages[spec.key] = page
        except Exception as exc:                      # noqa: BLE001
            print(f"  FAIL 建不起來的頁面 {spec.key}: {exc}")
            _failures.append(f"page {spec.key}")
    print(f"       （建起 {len(pages)} 頁）")
    test_every_page_label_passes_aa(pages)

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
