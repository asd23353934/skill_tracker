"""
MapPickerDialogV2 驗證腳本 — 篩選（搜尋／區域／全部）、選取、渲染上限
執行：`python verify/verify_map_picker_dialog_v2.py` —— 全部通過時 exit code = 0
"""

from __future__ import annotations

# 腳本位於 verify/，專案根目錄要自己補進 sys.path 才 import 得到 src/
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))

import sys

from PySide6.QtWidgets import QApplication, QDialog

from src.domain import training_maps
from src.ui_v2.dialogs.map_picker_dialog_v2 import (
    MapPickerDialogV2, _RENDER_LIMIT, _ALL_REGIONS,
)

_failures: list[str] = []


def check(label: str, got, expected):
    if got == expected:
        print(f"  OK   {label}")
    else:
        print(f"  FAIL {label}: got {got!r}, expected {expected!r}")
        _failures.append(label)


def _dlg(**kwargs) -> MapPickerDialogV2:
    """建對話框但不 exec（exec 會阻塞）"""
    return MapPickerDialogV2(None, **kwargs)


def test_default_listing():
    """預設只列 featured，依等級由高到低，受渲染上限約束"""
    print("[test_default_listing]")
    dlg = _dlg()

    featured = training_maps.map_names()
    check("cards capped by render limit",
          len(dlg._cards) <= _RENDER_LIMIT, True)
    check("cards count matches featured (under limit)",
          len(dlg._cards), min(len(featured), _RENDER_LIMIT))

    levels = [training_maps.map_level(c.map_name) for c in dlg._cards]
    check("sorted by level desc", levels, sorted(levels, reverse=True))
    check("all cards are featured maps",
          all(c.map_name in featured for c in dlg._cards), True)
    check("nothing selected initially", dlg.selected_map(), "")
    check("confirm disabled initially", dlg._confirm_btn.isEnabled(), False)

    dlg.deleteLater()


def test_show_all_includes_low_level():
    """勾「顯示全部地圖」後，非 featured 的低等圖也進得來"""
    print("[test_show_all_includes_low_level]")
    dlg = _dlg()
    featured_regions = dlg._region_combo.count()

    dlg._all_cb.setChecked(True)
    check("region list grew with all maps",
          dlg._region_combo.count() >= featured_regions, True)

    all_maps = training_maps.map_names(featured_only=False)
    check("more maps available than featured",
          len(all_maps) > len(training_maps.map_names()), True)
    # 全部地圖遠超上限，所以卡片數應該剛好等於上限
    check("render limit applied with all maps",
          len(dlg._cards), _RENDER_LIMIT)
    dlg.deleteLater()


def test_search_matches_map_and_mob():
    """搜尋同時比對地圖名與怪物名"""
    print("[test_search_matches_map_and_mob]")
    dlg = _dlg()

    # 用地圖名的一段關鍵字
    target = training_maps.map_names()[-1]      # 等級最高的那張
    keyword = target.rpartition("：")[2][:2]
    dlg._search.setText(keyword)
    dlg._reload()                               # 繞過防抖 timer
    check("map-name search finds the map",
          any(c.map_name == target for c in dlg._cards), True)
    check("map-name search narrows results",
          all(keyword in c.map_name or
              any(keyword in m["name"]
                  for m in training_maps.mobs_for(c.map_name))
              for c in dlg._cards), True)

    # 用怪物名搜尋
    mob_name = training_maps.mobs_for(target)[0]["name"]
    dlg._search.setText(mob_name)
    dlg._reload()
    check("mob-name search finds maps with that mob",
          all(any(m["name"] == mob_name
                  for m in training_maps.mobs_for(c.map_name))
              for c in dlg._cards), True)
    check("mob-name search is non-empty", len(dlg._cards) > 0, True)

    # 查不到的關鍵字
    dlg._search.setText("絕對不存在的怪物名稱zzz")
    dlg._reload()
    check("no match clears cards", len(dlg._cards), 0)
    check("no match shows hint", "找不到" in dlg._hint.text(), True)

    dlg.deleteLater()


def test_region_filter():
    """區域下拉只留該區域的地圖"""
    print("[test_region_filter]")
    dlg = _dlg()

    check("first region entry is the all-regions placeholder",
          dlg._region_combo.itemText(0), _ALL_REGIONS)
    region = dlg._region_combo.itemData(1)
    dlg._region_combo.setCurrentIndex(1)
    check("region filter applied",
          all(training_maps.map_region(c.map_name) == region
              for c in dlg._cards), True)
    check("region filter non-empty", len(dlg._cards) > 0, True)

    dlg.deleteLater()


def test_selection_and_result():
    """點選卡片 → 高亮 + 啟用確認；確認 → Accepted + 回傳地圖名"""
    print("[test_selection_and_result]")
    dlg = _dlg()

    card = dlg._cards[0]
    dlg._select_card(card)
    check("selected map recorded", dlg.selected_map(), card.map_name)
    check("confirm enabled after select", dlg._confirm_btn.isEnabled(), True)
    check("only one card selected",
          [c._selected for c in dlg._cards].count(True), 1)

    other = dlg._cards[1]
    dlg._select_card(other)
    check("selection moves to the new card", dlg.selected_map(), other.map_name)
    check("still only one selected",
          [c._selected for c in dlg._cards].count(True), 1)

    dlg._confirm()
    check("confirm accepts dialog", dlg.result(), int(QDialog.DialogCode.Accepted))
    dlg.deleteLater()


def test_initial_map_preselected():
    """帶 initial_map 進來時預選該張卡片"""
    print("[test_initial_map_preselected]")
    initial = training_maps.map_names()[-1]
    dlg = _dlg(initial_map=initial)
    check("initial map preselected", dlg.selected_map(), initial)
    check("confirm enabled for preselection", dlg._confirm_btn.isEnabled(), True)
    dlg.deleteLater()


def test_non_featured_initial_map_opens_all():
    """initial_map 不在 featured 清單時，自動勾「顯示全部」才找得到"""
    print("[test_non_featured_initial_map_opens_all]")
    featured = set(training_maps.map_names())
    low = next((m for m in training_maps.map_names(featured_only=False)
                if m not in featured), None)
    if low is None:
        check("no non-featured map to test", "skip", "skip")
        return
    dlg = _dlg(initial_map=low)
    check("show-all auto-checked", dlg._all_cb.isChecked(), True)
    dlg.deleteLater()


def main():
    app = QApplication.instance() or QApplication(sys.argv)

    test_default_listing()
    test_show_all_includes_low_level()
    test_search_matches_map_and_mob()
    test_region_filter()
    test_selection_and_result()
    test_initial_map_preselected()
    test_non_featured_initial_map_opens_all()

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
