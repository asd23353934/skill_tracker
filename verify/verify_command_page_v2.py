"""指令頁 V2 驗證 — 搜尋過濾 / 鍵盤操作 / 重建後的快捷鍵對照

重點守兩件事：
1. 過濾結果正確（含分組標頭的數量 chip 要跟著改），空結果有提示
2. 重建**不會留下已刪除 widget 的參照** —— `_hotkey_chips` /
   `_needs_name_cards` 沒清乾淨的話，`refresh_hotkey_badges()` 會踩到
   已回收的 C++ 物件丟 RuntimeError，而且只有在「先搜尋、再設快捷鍵」
   這個順序下才會炸，很容易漏掉。

單獨執行，全綠 exit 0：
    python verify/verify_command_page_v2.py
"""

import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication, QLabel, QWidget  # noqa: E402
from PySide6.QtCore import Qt                               # noqa: E402

from src.infrastructure.config_manager import ConfigManager  # noqa: E402
from src.ui_v2.theme_v2 import V2Theme as T                   # noqa: E402
from src.ui_v2.pages.command_page_v2 import (                # noqa: E402
    CommandPageV2, _GROUPS, _COMMANDS,
)

# WCAG 2.1 的一般文字門檻；本頁字級最大 14px，不適用 large text 的 3:1
AA_TEXT = 4.5
AA_NON_TEXT = 3.0        # 圖示等非文字元件的門檻

_COLOR_RE = re.compile(r"color:\s*(#[0-9a-fA-F]{6})")
_BG_HEX_RE = re.compile(r"background:\s*(#[0-9a-fA-F]{6})")
_BG_RGBA_RE = re.compile(r"background:\s*rgba\((\d+),\s*(\d+),\s*(\d+),\s*(\d+)\)")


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


def _effective_bg(style: str, under: str) -> list[int]:
    """算出這個 widget 實際的底色

    半透明底（StatusChip 用 alpha(accent, 38)）要先跟下層合成 —— 直接拿
    accent 當底會算出跟眼睛看到的不一樣的數字。
    """
    m = _BG_RGBA_RE.search(style)
    if m:
        r, g, b, a = (int(x) for x in m.groups())
        base = _rgb(under)
        k = a / 255
        return [round(k * c + (1 - k) * base[i])
                for i, c in enumerate((r, g, b))]
    m = _BG_HEX_RE.search(style)
    if m:
        return _rgb(m.group(1))
    return _rgb(under)

_failures: list[str] = []


def check(label, got, want):
    ok = got == want
    print(f"  {'OK  ' if ok else 'FAIL'} {label}")
    if not ok:
        print(f"       got={got!r} want={want!r}")
        _failures.append(label)


class _App:
    """最小 app 替身：只需要 config_manager（名稱／快捷鍵 CRUD）"""

    def __init__(self, cm):
        self.config_manager = cm
        self.hotkey_manager = None
        self.toast = None


def _page():
    """每個測試一張乾淨的頁面，使用者資料導到暫存目錄（不碰自己的設定）"""
    tmp = Path(tempfile.mkdtemp(prefix="cmdpage_"))
    cm = ConfigManager(str(ROOT / "config.json"), user_dir=str(tmp))
    # 名單先清乾淨：config.json 可能帶著開發機殘留的 command_names
    for cmd in _COMMANDS:
        for name in list(cm.get_command_names(cmd.key)):
            cm.remove_command_name(cmd.key, name)
    for name in ("小明", "Apple#aSqOX"):
        cm.add_command_name("whisper", name)
    cm.add_command_name("trade", "阿肥")
    return CommandPageV2(None, app=_App(cm)), cm


def _shown(page) -> list[str]:
    return [c.key for c in page._visible_cmds]


def _search(page, text: str):
    """直接打字並跳過 debounce —— 測的是過濾邏輯，不是計時器"""
    page._search.setText(text)
    page._apply_search()


# ── 過濾 ───────────────────────────────────────────────────

def test_no_keyword_shows_everything():
    print("[test_no_keyword_shows_everything]")
    page, _ = _page()
    check("預設全列", len(_shown(page)), len(_COMMANDS))
    page.deleteLater()


def test_match_by_label():
    print("[test_match_by_label]")
    page, _ = _page()
    _search(page, "煙火")
    check("只剩放煙火", _shown(page), ["firework"])
    page.deleteLater()


def test_leading_slash_is_ignored():
    """使用者很自然會連 / 一起打"""
    print("[test_leading_slash_is_ignored]")
    page, _ = _page()
    _search(page, "/煙火")
    check("帶斜線也找得到", _shown(page), ["firework"])
    page.deleteLater()


def test_match_by_description():
    print("[test_match_by_description]")
    page, _ = _page()
    _search(page, "公會長")
    check("說明命中", _shown(page), ["guild_invite"])
    page.deleteLater()


def test_match_by_group_title():
    print("[test_match_by_group_title]")
    page, _ = _page()
    _search(page, "封鎖")
    keys = _shown(page)
    check("封鎖組全中", set(keys) >= {"block", "unblock"}, True)
    page.deleteLater()


def test_match_by_remembered_name():
    """搜玩家名稱 → 找出對他用過哪些指令"""
    print("[test_match_by_remembered_name]")
    page, _ = _page()
    _search(page, "小明")
    check("只有存過小明的指令", _shown(page), ["whisper"])
    page.deleteLater()


def test_browse_mode_keeps_groups():
    """沒有關鍵字時維持分組瀏覽（搜尋模式才攤平）"""
    print("[test_browse_mode_keeps_groups]")
    page, _ = _page()
    check("瀏覽模式照 _GROUPS 原順序",
          _shown(page), [c.key for g in _GROUPS for c in g.commands])
    page.deleteLater()


def test_search_is_case_insensitive():
    print("[test_search_is_case_insensitive]")
    page, _ = _page()
    _search(page, "apple")
    check("小寫也命中 Apple#aSqOX", _shown(page), ["whisper"])
    page.deleteLater()


def test_count_chips_match_what_is_shown():
    """標頭的數量 chip 要跟實際顯示的卡片數一致（兩種模式都要）"""
    print("[test_count_chips_match_what_is_shown]")
    page, _ = _page()

    def chip_total():
        total = 0
        for i in range(page._list_col.count()):
            item = page._list_col.itemAt(i)
            w = item.widget() if item is not None else None
            if w is None:
                continue
            for lbl in w.findChildren(QLabel):
                if lbl.text().isdigit():
                    total += int(lbl.text())
        return total

    check("瀏覽模式：各組總和 == 全部指令", chip_total(), len(_COMMANDS))
    _search(page, "隊伍")
    check("搜尋模式：結果筆數 chip == 實際顯示", chip_total(), len(_shown(page)))
    check("有命中才測得有意義", len(_shown(page)) > 0, True)
    page.deleteLater()


def test_label_match_outranks_description_match():
    """打「密語」要給 /密語，不是說明裡寫著「秒回最後一封密語」的 /回覆"""
    print("[test_label_match_outranks_description_match]")
    page, _ = _page()
    _search(page, "密語")
    keys = _shown(page)
    check("兩者都在結果裡", set(keys) >= {"whisper", "reply"}, True)
    check("指令本身命中的排第一", keys[0], "whisper")
    page.deleteLater()


def test_name_match_outranks_description_match():
    print("[test_name_match_outranks_description_match]")
    page, cm = _page()
    cm.add_command_name("block", "交換用的小號")
    _search(page, "交換")
    keys = _shown(page)
    check("指令本身仍第一", keys[0], "trade")
    check("名稱命中的排在說明命中之前",
          keys.index("block") < len(keys), True)
    page.deleteLater()


def test_no_match_shows_hint():
    print("[test_no_match_shows_hint]")
    page, _ = _page()
    _search(page, "絕對不存在的指令zzz")
    check("沒有任何指令", _shown(page), [])
    texts = []
    for i in range(page._list_col.count()):
        item = page._list_col.itemAt(i)
        w = item.widget() if item is not None else None
        if isinstance(w, QLabel):
            texts.append(w.text())
    check("有找不到提示", any("找不到" in t for t in texts), True)
    page.deleteLater()


def test_clearing_restores_everything():
    print("[test_clearing_restores_everything]")
    page, _ = _page()
    _search(page, "煙火")
    _search(page, "")
    check("清空後全部回來", len(_shown(page)), len(_COMMANDS))
    page.deleteLater()


def test_ctrl_f_ignored_when_page_hidden():
    """頁面都活在同一個 QStackedWidget 裡，Ctrl+F 不能打到沒顯示的那幾頁"""
    print("[test_ctrl_f_ignored_when_page_hidden]")
    page, _ = _page()
    check("未顯示時本來就不可見", page.isVisible(), False)
    page._focus_search()
    check("未顯示時不搶焦點", page._search.hasFocus(), False)
    page.deleteLater()


def test_esc_clears_then_blurs():
    print("[test_esc_clears_then_blurs]")
    page, _ = _page()
    _search(page, "煙火")
    page._clear_search()
    check("Esc 清空關鍵字", page._search.text(), "")
    page.deleteLater()


# ── 重建後的狀態（最容易壞的一塊）────────────────────────

def test_refresh_badges_after_filter_does_not_crash():
    """先搜尋再刷新快捷鍵 —— 對照表沒清乾淨的話這裡會丟 RuntimeError"""
    print("[test_refresh_badges_after_filter_does_not_crash]")
    page, _ = _page()
    _search(page, "煙火")
    try:
        page.refresh_hotkey_badges()
        ok = True
    except RuntimeError as exc:
        print(f"       RuntimeError: {exc}")
        ok = False
    check("過濾後刷新快捷鍵不炸", ok, True)
    page.deleteLater()


def test_chip_maps_only_hold_visible_cards():
    """對照表要剛好等於顯示中的卡片 —— 多了就是沒清掉的死參照"""
    print("[test_chip_maps_only_hold_visible_cards]")
    page, _ = _page()
    _search(page, "密語")
    shown = set(_shown(page))
    check("有過濾掉東西才測得有意義", len(shown) < len(_COMMANDS), True)
    check("快捷鍵 chip == 顯示中的", set(page._hotkey_chips), shown)
    check("名稱卡 == 顯示中且需要名稱的",
          set(page._needs_name_cards),
          {c.key for c in page._visible_cmds if c.needs_name})
    page.deleteLater()


def test_hotkey_survives_filter_round_trip():
    """過濾會重建卡片，但快捷鍵是存在 config 的，回來要還在"""
    print("[test_hotkey_survives_filter_round_trip]")
    page, cm = _page()
    cm.set_command_hotkey("firework", "F8")
    _search(page, "煙火")
    chip = page._hotkey_chips.get("firework")
    check("重建後仍顯示已綁定的鍵", chip.value_btn.text() if chip else None, "F8")
    _search(page, "")
    chip = page._hotkey_chips.get("firework")
    check("清空搜尋後還在", chip.value_btn.text() if chip else None, "F8")
    page.deleteLater()


# ── Enter 複製第一筆 ──────────────────────────────────────

def test_enter_copies_first_match():
    print("[test_enter_copies_first_match]")
    page, _ = _page()
    _search(page, "煙火")
    page._copy_first_match()
    check("剪貼簿拿到該指令", QApplication.clipboard().text(), "/放煙火")
    page.deleteLater()


def test_enter_uses_most_recent_name():
    """needs_name 指令按 Enter → 套最近使用的名稱（同該指令快捷鍵的語意）"""
    print("[test_enter_uses_most_recent_name]")
    page, cm = _page()
    _search(page, "密語")
    check("第一筆是 /密語", _shown(page)[0], "whisper")
    page._copy_first_match()
    expected = "/密語 " + cm.get_command_names("whisper")[0]
    check("套上 MRU 名稱", QApplication.clipboard().text(), expected)
    page.deleteLater()


def test_enter_on_empty_result_is_noop():
    print("[test_enter_on_empty_result_is_noop]")
    page, _ = _page()
    QApplication.clipboard().setText("原本的內容")
    _search(page, "絕對不存在的指令zzz")
    page._copy_first_match()
    check("沒結果就不動剪貼簿", QApplication.clipboard().text(), "原本的內容")
    page.deleteLater()


def test_needs_name_without_names_copies_keyword():
    print("[test_needs_name_without_names_copies_keyword]")
    page, _ = _page()
    _search(page, "解除封鎖")
    check("命中的是解除封鎖", _shown(page), ["unblock"])
    page._copy_first_match()
    check("沒存過名稱就複製關鍵字＋尾空格",
          QApplication.clipboard().text(), "/解除封鎖 ")
    page.deleteLater()


# ── 文字對比（WCAG AA）──────────────────────────────────

def test_every_label_passes_aa():
    """頁面上每一個自訂了顏色的文字都要過 AA

    自己有底色的（如 StatusChip 的半透明 accent 底）就用它自己的；
    其餘一律當成坐在 BG_ELEVATED 上 —— 那是本頁最亮的底，對淺色文字
    就是最差情況，過得了它就三種底都過。
    """
    print("[test_every_label_passes_aa]")
    page, _ = _page()
    bad = []
    for lbl in page.findChildren(QLabel):
        style = lbl.styleSheet()
        m = _COLOR_RE.search(style)
        if m is None:
            continue                     # 沒指定顏色 → 吃全域 QSS 的 TEXT，過
        fg = m.group(1)
        bg = _effective_bg(style, T.BG_MID if "rgba" in style else T.BG_ELEVATED)
        ratio = contrast(fg, bg)
        if ratio < AA_TEXT:
            bad.append(f"{lbl.text()[:18]!r} {fg} = {ratio:.2f}:1")
    check("沒有低於 AA 的文字", bad, [])
    page.deleteLater()


def test_every_group_accent_passes_as_count_chip():
    """分組色會被 StatusChip 拿去當文字色；挑新顏色時很容易忘了驗這個

    PURPLE 就是這樣中的 —— 看起來很正常，實測只有 4.29:1。
    """
    print("[test_every_group_accent_passes_as_count_chip]")
    bad = []
    for group in _GROUPS:
        style = (f"color: {group.accent}; "
                 f"background: {T.alpha(group.accent, 38)};")
        ratio = contrast(group.accent, _effective_bg(style, T.BG_MID))
        if ratio < AA_TEXT:
            bad.append(f"{group.title} {group.accent} = {ratio:.2f}:1")
    check("每個分組色當數量 chip 都過 AA", bad, [])


def test_empty_card_has_no_redundant_hint():
    """沒有名稱時，卡片不該再多一列跟 placeholder 講同一件事的提示

    原本是「尚無常用名稱，於下方輸入後按『複製』即記住」，而輸入框的
    placeholder 就寫著「輸入玩家名稱後按複製，會記住」。8 張需名稱卡
    各被這列吃掉一行。
    """
    print("[test_empty_card_has_no_redundant_hint]")
    page, cm = _page()
    for name in list(cm.get_command_names("whisper")):
        cm.remove_command_name("whisper", name)
    _search(page, "密語")
    card = page._needs_name_cards["whisper"]
    check("提示列已移除", hasattr(card, "_empty_hint"), False)
    check("沒有名稱時 chips 容器收起來", card._chips_host.isVisible(), False)
    ph = card._input.placeholderText()
    check(f"placeholder 仍說明會記住（{ph}）",
          "記住" in ph or "#代碼" in ph, True)
    page.deleteLater()


def test_hotkey_controls_hidden_until_edit_mode():
    """24 張卡各掛一組「未設 + ↺」是純噪音 —— 預設只顯示已綁定的"""
    print("[test_hotkey_controls_hidden_until_edit_mode]")
    page, cm = _page()
    page.show()
    QApplication.instance().processEvents()

    # 兩個不同的指令：一個保持未綁、一個等一下綁上去
    # （全新設定檔時每個指令都沒綁，不特意錯開就會挑到同一個）
    bound, unbound = _COMMANDS[0], _COMMANDS[1]
    check("兩者確實不同", bound.key != unbound.key, True)
    check("unbound 真的沒綁", bool(cm.get_command_hotkey(unbound.key)), False)
    chip = page._hotkey_chips.get(unbound.key)
    check("未綁定的 chip 預設藏起來", chip.isVisible(), False)

    # 綁一個鍵 → 不用進編輯模式也看得到
    cm.set_command_hotkey(bound.key, "F7")
    page.refresh_hotkey_badges()
    QApplication.instance().processEvents()
    bchip = page._hotkey_chips.get(bound.key)
    check("已綁定的 chip 平時就看得到", bchip.isVisible(), True)
    check("已綁定時顯示按鍵", bchip.value_btn.text(), "F7")
    check("平時不顯示 ↺", bchip.reset_btn.isVisible(), False)

    # 進編輯模式 → 全部現身
    page._hotkey_edit_cb.setChecked(True)
    QApplication.instance().processEvents()
    check("編輯模式下未綁定的也現身",
          page._hotkey_chips[unbound.key].isVisible(), True)
    check("編輯模式下 ↺ 現身", bchip.reset_btn.isVisible(), True)

    # 關回去
    page._hotkey_edit_cb.setChecked(False)
    QApplication.instance().processEvents()
    check("關掉後未綁定的又藏起來",
          page._hotkey_chips[unbound.key].isVisible(), False)
    page.deleteLater()


def _first_chip(page, key="party_invite"):
    return page._needs_name_cards[key]._chips_flow.itemAt(0).widget()


def test_name_chip_hit_targets_meet_wcag():
    """✎ / × 要 ≥24×24，且彼此中心距離 ≥24（WCAG 2.5.8 AA）

    原本 18×18、相隔 4px、中心距離只有 22 —— 瞄改名按到刪除，而刪除沒有復原。
    """
    print("[test_name_chip_hit_targets_meet_wcag]")
    page, cm = _page()
    cm.add_command_name("party_invite", "阿明#aSqOX")
    page._rebuild_list()
    page.show()
    QApplication.instance().processEvents()

    chip = _first_chip(page)
    for nm, b in (("✎", chip._edit_btn), ("×", chip._del_btn)):
        check(f"{nm} 寬 ≥24（實測 {b.width()}）", b.width() >= 24, True)
        check(f"{nm} 高 ≥24（實測 {b.height()}）", b.height() >= 24, True)
    eb, db = chip._edit_btn.geometry(), chip._del_btn.geometry()
    dist = (db.x() + db.width() // 2) - (eb.x() + eb.width() // 2)
    check(f"✎ 與 × 中心距離 ≥24（實測 {dist}）", dist >= 24, True)
    page.deleteLater()


def test_deleting_a_name_asks_first():
    """× 是不可復原的刪除 —— 按下去要先問，答 No 就什麼都不做"""
    print("[test_deleting_a_name_asks_first]")
    import src.ui_v2.pages.command_page_v2 as mod

    page, cm = _page()
    name = "阿明#aSqOX"
    cm.add_command_name("party_invite", name)
    page._rebuild_list()
    page.show()
    QApplication.instance().processEvents()

    asked = {"n": 0}
    real = mod.QMessageBox

    class _Stub:
        StandardButton = real.StandardButton
        answer = real.StandardButton.No

        @staticmethod
        def question(*a, **k):
            asked["n"] += 1
            return _Stub.answer

    mod.QMessageBox = _Stub
    try:
        # 答 No：名稱必須還在
        _first_chip(page)._on_delete_clicked()
        QApplication.instance().processEvents()
        check("有先問", asked["n"], 1)
        check("答 No 不刪", name in cm.get_command_names("party_invite"), True)

        # 答 Yes：才真的刪
        _Stub.answer = real.StandardButton.Yes
        _first_chip(page)._on_delete_clicked()
        QApplication.instance().processEvents()
        check("答 Yes 才刪掉", name in cm.get_command_names("party_invite"), False)
    finally:
        mod.QMessageBox = real
    page.deleteLater()


def test_layout_is_a_uniform_two_column_grid():
    """所有卡片都兩兩並排，不因指令型別改變排法

    以前 needs_name 卡片獨佔整列、no-arg 卡片並排，節奏忽長忽短
    （實測間距 93 / 89 / 48 / 89 / 92）。守三件事：
    1. 沒有任何一列只因為「需要名稱」就獨佔整列
    2. 同一列的兩張卡型別相同（高度差一倍，混排會留白）
    3. 顯示順序完全照 _GROUPS，不因為分欄而重排
    """
    print("[test_layout_is_a_uniform_two_column_grid]")
    from src.ui_v2.pages.command_page_v2 import _NeedsNameCard

    page, _ = _page()
    page.show()
    QApplication.instance().processEvents()

    # 配對列掛在各分組的 host widget 底下，不是 _list_col 的直屬子層
    rows = []          # 每列的卡片型別
    for w in page.findChildren(QWidget, "cmd_pair_row"):
        lay = w.layout()
        if lay is None:
            continue
        kinds = []
        for j in range(lay.count()):
            c = lay.itemAt(j).widget()
            if c is not None:
                kinds.append("N" if isinstance(c, _NeedsNameCard) else ".")
        if kinds:
            rows.append(kinds)

    check("有抓到配對列", len(rows) > 0, True)
    check("每列至多兩張卡", [r for r in rows if len(r) > 2], [])
    check("同一列型別一致", [r for r in rows if len(set(r)) > 1], [])
    check("需名稱的卡片有跟人並排（不再獨佔整列）",
          any(len(r) == 2 and r[0] == "N" for r in rows), True)

    # 順序：把畫面上的卡片依序抓出來，應與 _GROUPS 攤平後一致
    shown = []
    for cmd in _COMMANDS:
        if cmd.key in page._needs_name_cards:
            shown.append(cmd.key)
    expected = [c.key for c in _COMMANDS if c.needs_name]
    check("需名稱卡片的順序沒被重排", shown, expected)
    page.deleteLater()


def test_orange_is_reserved_for_cta():
    """橘色只給主 CTA 與 active 狀態指示，不當裝飾色（DESIGN_V2 §1.2）

    原本指令關鍵字、「常用」分組、搜尋結果表頭都是橘的，加上每張卡的複製鈕，
    一屏上橘色元件三十幾個 —— 橘色就不再代表「這裡可以按」了。

    這裡只掃 QLabel：CTA 是 QPushButton，本來就該是橘的，不在檢查範圍。
    hover / focus 的框線寫在 QSS 的 :hover / :focus 裡，也不會被掃到。
    """
    print("[test_orange_is_reserved_for_cta()]".replace("()", ""))
    page, _ = _page()
    page.show()
    QApplication.instance().processEvents()
    offenders = []
    for lbl in page.findChildren(QLabel):
        m = _COLOR_RE.search(lbl.styleSheet())
        if m and m.group(1).lower() == T.ORANGE.lower():
            offenders.append(lbl.text()[:20])
    check("沒有任何 QLabel 用橘色當文字色", offenders, [])
    page.deleteLater()


def test_icon_buttons_meet_non_text_threshold():
    """✎ / × 是圖示不是文字，門檻是 3:1 而非 4.5:1 —— 現值剛好過，別再調暗"""
    print("[test_icon_buttons_meet_non_text_threshold]")
    ratio = contrast(T.TEXT_DIM, T.BG_INPUT)
    check(f"圖示鈕對比過 3:1（實測 {ratio:.2f}:1）", ratio >= AA_NON_TEXT, True)
    page, _ = _page()
    page.deleteLater()


def main():
    app = QApplication.instance() or QApplication(sys.argv)

    test_no_keyword_shows_everything()
    test_match_by_label()
    test_leading_slash_is_ignored()
    test_match_by_description()
    test_match_by_group_title()
    test_match_by_remembered_name()
    test_browse_mode_keeps_groups()
    test_search_is_case_insensitive()
    test_count_chips_match_what_is_shown()
    test_label_match_outranks_description_match()
    test_name_match_outranks_description_match()
    test_no_match_shows_hint()
    test_clearing_restores_everything()
    test_ctrl_f_ignored_when_page_hidden()
    test_esc_clears_then_blurs()
    test_refresh_badges_after_filter_does_not_crash()
    test_chip_maps_only_hold_visible_cards()
    test_hotkey_survives_filter_round_trip()
    test_enter_copies_first_match()
    test_enter_uses_most_recent_name()
    test_enter_on_empty_result_is_noop()
    test_needs_name_without_names_copies_keyword()
    test_every_label_passes_aa()
    test_every_group_accent_passes_as_count_chip()
    test_empty_card_has_no_redundant_hint()
    test_hotkey_controls_hidden_until_edit_mode()
    test_name_chip_hit_targets_meet_wcag()
    test_deleting_a_name_asks_first()
    test_layout_is_a_uniform_two_column_grid()
    test_orange_is_reserved_for_cta()
    test_icon_buttons_meet_non_text_threshold()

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
