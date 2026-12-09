"""
PotionPickerDialogV2 驗證腳本 — 分類篩選、CP 排序、複選、極值標籤
執行：`python verify/verify_potion_picker_dialog_v2.py` —— 全部通過時 exit code = 0
"""

from __future__ import annotations

# 腳本位於 verify/，專案根目錄要自己補進 sys.path 才 import 得到 src/
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))

import sys

from PySide6.QtWidgets import QApplication, QDialog

from src.domain import potions, training_maps
from src.ui_v2.dialogs.potion_picker_dialog_v2 import (
    PotionPickerDialogV2, _ALL_KINDS, DEFAULT_LEVEL,
    SORT_CP, SORT_PRICE, SORT_RECOVER,
)

_failures: list[str] = []


def check(label: str, got, expected):
    if got == expected:
        print(f"  OK   {label}")
    else:
        print(f"  FAIL {label}: got {got!r}, expected {expected!r}")
        _failures.append(label)


def _dlg(**kwargs) -> PotionPickerDialogV2:
    return PotionPickerDialogV2(None, **kwargs)


def test_default_listing():
    print("[test_default_listing]")
    dlg = _dlg()
    check("nothing selected initially", dlg.selected_names(), [])
    check("confirm disabled initially", dlg._confirm_btn.isEnabled(), False)

    # 預設有等級門檻，所以不是全部 —— 關掉才會列完整清單
    dlg._gate_cb.setChecked(False)
    check("lists every potion once ungated", len(dlg._cards),
          len(potions.names()))
    dlg.deleteLater()


def test_cp_sort_order():
    """切到 CP 排序時：算得出 CP 的在前且遞減，算不出的排最後"""
    print("[test_cp_sort_order]")
    dlg = _dlg()
    dlg._sort_combo.setCurrentIndex(_sort_index(dlg, SORT_CP))
    values = [c.cp for c in dlg._cards]
    scored = [v for v in values if v is not None]
    check("scored cards come first", values[:len(scored)], scored)
    check("scored cards descend by cp", scored, sorted(scored, reverse=True))
    check("unscored cards are all at the tail",
          all(v is None for v in values[len(scored):]), True)
    dlg.deleteLater()


def test_no_cp_badges():
    """刻意不標「CP 值最高」—— 那個標籤會把蘋果這種便宜但沒用的推上台面"""
    print("[test_no_cp_badges]")
    dlg = _dlg()
    card = dlg._cards[0]
    check("cards carry no badge attribute", hasattr(card, "_badge"), False)
    check("cp still available on the card", card.cp is None or card.cp > 0,
          True)
    dlg.deleteLater()


def test_kind_filter():
    print("[test_kind_filter]")
    dlg = _dlg()
    check("first kind entry is the all-kinds placeholder",
          dlg._kind_combo.itemText(0), _ALL_KINDS)

    for index, kind in enumerate(potions.KIND_ORDER, start=1):
        dlg._kind_combo.setCurrentIndex(index)
        names = [c.potion_name for c in dlg._cards]
        check(f"only {kind} potions shown",
              set(names) <= set(potions.names(kind=kind)), True)
        check(f"{kind} listing non-empty", len(names) > 0, True)

    dlg.deleteLater()


def test_initial_kind_preselected():
    print("[test_initial_kind_preselected]")
    dlg = _dlg(kind=potions.KIND_MP)
    check("kind combo preset", dlg._kind_combo.currentData(), potions.KIND_MP)
    check("only mp potions listed",
          all(potions.info(c.potion_name)["kind"] == potions.KIND_MP
              for c in dlg._cards), True)
    dlg.deleteLater()


def test_sort_modes():
    print("[test_sort_modes]")
    dlg = _dlg()

    dlg._sort_combo.setCurrentIndex(_sort_index(dlg, SORT_PRICE))
    prices = [potions.price_of(c.potion_name) or 10 ** 9 for c in dlg._cards]
    check("price sort ascends", prices, sorted(prices))

    dlg._sort_combo.setCurrentIndex(_sort_index(dlg, SORT_RECOVER))
    fixed = [sum(potions.recovery_of(c.potion_name)) for c in dlg._cards
             if not potions.is_percent(c.potion_name)]
    check("recovery sort descends", fixed, sorted(fixed, reverse=True))
    pct_last = max((i for i, c in enumerate(dlg._cards)
                    if potions.is_percent(c.potion_name)), default=-1)
    fixed_first = min((i for i, c in enumerate(dlg._cards)
                       if not potions.is_percent(c.potion_name)),
                      default=10 ** 9)
    check("percent potions lead the recovery sort", pct_last < fixed_first,
          True)

    dlg._sort_combo.setCurrentIndex(_sort_index(dlg, SORT_CP))
    top = dlg._cards[0]
    best_cp = max(c.cp for c in dlg._cards if c.cp is not None)
    check("cp sort puts the highest cp first", top.cp, best_cp)
    dlg.deleteLater()


def test_recovery_is_the_default_sort():
    """預設排序＝回復量大→小。練功看的是「一瓶補多少」，不是每元幾點"""
    print("[test_recovery_is_the_default_sort]")
    dlg = _dlg()
    check("default sort label", dlg._sort_combo.currentData(), SORT_RECOVER)
    fixed = [sum(potions.recovery_of(c.potion_name)) for c in dlg._cards
             if not potions.is_percent(c.potion_name)]
    check("cards already in recovery order", fixed, sorted(fixed,
                                                           reverse=True))
    dlg.deleteLater()


def test_level_gate_hides_unusable_potions():
    """蘋果回 30 點，Lv70 的怪一下打掉好幾百 —— 不該出現在清單裡"""
    print("[test_level_gate_hides_unusable_potions]")
    dlg = _dlg(level=70)
    damage = dlg._damage()
    check("level 70 damage is known", damage > 0, True)
    names = [c.potion_name for c in dlg._cards]
    check("gate is on by default", dlg._gate_cb.isChecked(), True)
    check("apple is filtered out", "蘋果" in names, False)
    check("every card covers one hit",
          all(potions.usable_at(n, damage) for n in names), True)
    check("gate hint mentions the damage", f"{damage:,}" in
          dlg._gate_hint.text(), True)
    dlg.deleteLater()


def test_gate_can_be_turned_off():
    """門檻是輔助不是牢籠 —— 關掉就看得到完整清單"""
    print("[test_gate_can_be_turned_off]")
    dlg = _dlg(level=70)
    gated = len(dlg._cards)
    dlg._gate_cb.setChecked(False)
    full = [c.potion_name for c in dlg._cards]
    check("more cards once the gate is off", len(full) > gated, True)
    check("apple comes back", "蘋果" in full, True)
    check("hint says unfiltered", "未過濾" in dlg._gate_hint.text(), True)
    dlg.deleteLater()


def test_map_damage_beats_level_median():
    """有選地圖就用那張圖的實際傷害；使用者自己改等級才換回等級中位數"""
    print("[test_map_damage_beats_level_median]")
    name = "童話村：深山凶宅"
    dlg = _dlg(map_name=name)
    check("uses the map damage", dlg._damage(),
          training_maps.damage_at_map(name))
    check("level seeded from the map", dlg._level_spin.value(),
          training_maps.map_level(name))
    check("hint names the map", "深山凶宅" in dlg._gate_hint.text(), True)

    dlg._level_spin.setValue(30)
    check("manual level drops the map link", dlg._map_name, "")
    check("falls back to the level median", dlg._damage(),
          training_maps.typical_damage_at(30))
    dlg.deleteLater()


def test_level_round_trip():
    print("[test_level_round_trip]")
    dlg = _dlg(level=88)
    check("level honoured", dlg.level(), 88)
    dlg._level_spin.setValue(123)
    check("level() follows the spin", dlg.level(), 123)
    check("default level constant is sane",
          1 <= DEFAULT_LEVEL <= 200, True)
    dlg.deleteLater()


def test_only_recovery_categories_listed():
    """整理表只收補血補魔的，分類下拉就該只有這三類 + 全部"""
    print("[test_only_recovery_categories_listed]")
    dlg = _dlg()
    labels = [dlg._kind_combo.itemText(i)
              for i in range(dlg._kind_combo.count())]
    expected = ["全部分類"] + [potions.KIND_LABELS[k]
                               for k in potions.KIND_ORDER]
    check("exactly the three recovery kinds", labels, expected)
    dlg.deleteLater()


def test_market_potion_price_is_marked_stale():
    """超級藥水的價是玩家行情，會過時 —— CP 要標 ~，tooltip 要講清楚"""
    print("[test_market_potion_price_is_marked_stale]")
    dlg = _dlg()
    dlg._gate_cb.setChecked(False)
    dlg._search.setText("超級藥水")
    dlg._reload()
    card = dlg._cards[0]
    check("card is the super potion", card.potion_name, "超級藥水")
    check("percent recovery has no fixed cp", card.cp, None)
    check("cp slot says it depends on the cap", card._cp_text, "依上限")
    check("recovery shown as a percentage", "%" in card._recover_text, True)
    check("tooltip warns the price may be stale",
          "玩家市場" in card.toolTip(), True)
    dlg.deleteLater()


def test_guide_note_reaches_the_tooltip():
    """櫻桃派附帶 +2 攻，整理表有註明，卡片 tooltip 要帶到"""
    print("[test_guide_note_reaches_the_tooltip]")
    dlg = _dlg()
    dlg._gate_cb.setChecked(False)
    dlg._search.setText("櫻桃派")
    dlg._reload()
    card = dlg._cards[0]
    check("card is the cherry pie", card.potion_name, "櫻桃派")
    check("note carried into the tooltip",
          potions.note_of("櫻桃派") in card.toolTip(), True)
    check("shop price tooltip, not a market one",
          "藥水店售價" in card.toolTip(), True)
    dlg.deleteLater()


def test_prices_come_from_the_guide():
    """價格一律照攻略表 —— 沙嗲 2600 是使用者直接回報的那一筆"""
    print("[test_prices_come_from_the_guide]")
    dlg = _dlg()
    dlg._gate_cb.setChecked(False)
    for name, price, recover in (
            ("沙嗲", "2,600 元", "HP+2,600"),
            ("馴鹿奶", "5,600 元", "HP+5,000"),
            ("西瓜", "3,034 元", "HP+1,000 MP+1,000"),
            ("鹽味拉麵", "550 元", "HP+500"),      # WZ 225，×2 推不出來
    ):
        dlg._search.setText(name)
        dlg._reload()
        card = dlg._cards[0]
        check(f"{name} price", card._price_text, price)
        check(f"{name} recovery", card._recover_text, recover)
    dlg.deleteLater()


def _sort_index(dlg, label: str) -> int:
    for i in range(dlg._sort_combo.count()):
        if dlg._sort_combo.itemData(i) == label:
            return i
    raise AssertionError(f"找不到排序選項 {label}")


def test_search():
    print("[test_search]")
    dlg = _dlg()
    dlg._gate_cb.setChecked(False)      # 搜尋測的是比對，不是門檻
    name = potions.names()[0]
    keyword = name[:2]
    dlg._search.setText(keyword)
    dlg._reload()
    check("search narrows to matching names",
          all(keyword in c.potion_name for c in dlg._cards), True)
    check("search finds the seed potion",
          any(c.potion_name == name for c in dlg._cards), True)

    dlg._search.setText("絕對不存在的藥水zzz")
    dlg._reload()
    check("no match clears cards", len(dlg._cards), 0)
    check("no match shows hint", "找不到" in dlg._hint.text(), True)
    check("confirm stays disabled with no match",
          dlg._confirm_btn.isEnabled(), False)
    dlg.deleteLater()


def test_multi_select_and_result():
    print("[test_multi_select_and_result]")
    dlg = _dlg()
    first, second = dlg._cards[0], dlg._cards[1]

    first.set_checked(True)
    dlg._on_card_toggled(first)
    check("one picked", dlg.selected_names(), [first.potion_name])
    check("confirm enabled", dlg._confirm_btn.isEnabled(), True)
    check("confirm label counts picks", dlg._confirm_btn.text(), "加入 1 款")

    second.set_checked(True)
    dlg._on_card_toggled(second)
    check("two picked", len(dlg.selected_names()), 2)

    first.set_checked(False)
    dlg._on_card_toggled(first)
    check("unchecking removes it", dlg.selected_names(), [second.potion_name])

    dlg._confirm()
    check("confirm accepts", dlg.result(), int(QDialog.DialogCode.Accepted))
    dlg.deleteLater()


def test_selection_survives_filter_change():
    """換分類去找下一瓶水時，已經勾好的不該被清掉"""
    print("[test_selection_survives_filter_change]")
    dlg = _dlg(kind=potions.KIND_HP)
    card = dlg._cards[0]
    picked = card.potion_name
    card.set_checked(True)
    dlg._on_card_toggled(card)

    dlg._kind_combo.setCurrentIndex(2)          # 換到 MP
    check("pick kept after switching kind", picked in dlg.selected_names(), True)
    check("picked card not rendered in the other kind",
          any(c.potion_name == picked for c in dlg._cards), False)

    dlg._kind_combo.setCurrentIndex(1)          # 換回 HP
    back = [c for c in dlg._cards if c.potion_name == picked]
    check("card comes back still checked",
          bool(back) and back[0].is_checked(), True)
    dlg.deleteLater()


def main():
    app = QApplication.instance() or QApplication(sys.argv)

    test_default_listing()
    test_cp_sort_order()
    test_no_cp_badges()
    test_recovery_is_the_default_sort()
    test_level_gate_hides_unusable_potions()
    test_gate_can_be_turned_off()
    test_map_damage_beats_level_median()
    test_level_round_trip()
    test_only_recovery_categories_listed()
    test_market_potion_price_is_marked_stale()
    test_guide_note_reaches_the_tooltip()
    test_prices_come_from_the_guide()
    test_kind_filter()
    test_initial_kind_preselected()
    test_sort_modes()
    test_search()
    test_multi_select_and_result()
    test_selection_survives_filter_change()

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
