"""
PotionPageV2 單元驗證腳本（專案無 tests/，先以獨立腳本涵蓋 spec example）
執行：`python verify/verify_potion_page_v2.py` —— 全部通過時 exit code = 0
"""

from __future__ import annotations

# 腳本位於 verify/，專案根目錄要自己補進 sys.path 才 import 得到 src/
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))

import sys

from PySide6.QtWidgets import QApplication

from src.domain.potion_service import PotionService
from src.domain import potions, training_maps
from src.ui_v2.pages.potion_page_v2 import PotionPageV2


_failures: list[str] = []


def check(label: str, got, expected):
    if got == expected:
        print(f"  OK   {label}")
    else:
        print(f"  FAIL {label}: got {got!r}, expected {expected!r}")
        _failures.append(label)


class _FakeConfigManager:
    """最小化 config manager — 只覆蓋 V2 頁面會呼叫的 potion autosave 介面"""

    def __init__(self, autosave_data=None):
        self._autosave = autosave_data
        self._records: dict[str, dict] = {}
        self.save_calls: list[dict] = []
        self.item_prices: dict[int, int] = {}

    def load_potion_autosave(self):
        return self._autosave

    def save_potion_autosave(self, data):
        self.save_calls.append(data)
        return True

    def delete_potion_autosave(self):
        self._autosave = None
        return True

    def list_potion_saves(self):
        return list(self._records.keys())

    def save_potion_record(self, name, data):
        self._records[name] = data
        return True

    def load_potion_record(self, name):
        return self._records.get(name)

    # ── 單價記憶（收支頁選地圖帶出時回填）──
    def get_item_prices(self):
        return dict(self.item_prices)

    def set_item_price(self, item_id, price):
        if price > 0:
            self.item_prices[int(item_id)] = int(price)
        else:
            self.item_prices.pop(int(item_id), None)
        return True


class _FakeApp:
    def __init__(self, config_manager):
        self.config_manager = config_manager
        self.toast = None


def _new_page(app):
    return PotionPageV2(parent=None, app=app)


def test_free_text_row_survives_an_unknown_name():
    """使用者可以自己打名稱（整理表外的、或打錯字）—— 那一列只是名稱＋單價，
    查不到資料也不該壞掉。
    """
    print("[test_free_text_row_survives_an_unknown_name]")
    page = PotionPageV2(None, _FakeApp(_FakeConfigManager()))
    sec = page._potion_section
    name = "自己打的藥水"
    check("name really is outside the catalog", potions.exists(name), False)
    sec.add_row({"name": name, "price": 1234})
    data = sec._rows[-1].get_data()
    check("name kept", data["name"], name)
    check("price kept", data["price"], 1234)
    sec.refresh_subtotal()
    check("saved rows include it",
          name in [r["name"] for r in sec.get_rows_data()], True)
    page.deleteLater()


def test_satay_price_matches_the_game():
    """使用者回報沙嗲在遊戲裡是 2600 —— 帶進收支頁也要是 2600"""
    print("[test_satay_price_matches_the_game]")
    page = PotionPageV2(None, _FakeApp(_FakeConfigManager()))
    sec = page._potion_section
    sec.add_row({"name": "沙嗲", "price": potions.price_of("沙嗲")})
    check("satay price", sec._rows[-1].get_data()["price"], 2600)
    page.deleteLater()


def test_collect_form_shape():
    """PotionPageV2._collect_form() 輸出符合 PotionFormData schema"""
    print("[test_collect_form_shape]")
    cm = _FakeConfigManager(autosave_data=None)
    page = _new_page(_FakeApp(cm))

    form = page._collect_form()

    # 三個藥水 list + 物品取得 list
    for key in ("hp_potions", "mp_potions", "combined_potions", "item_rows"):
        check(f"{key} is list", isinstance(form.get(key), list), True)

    # 收支表單：藥水三區段 + 楓幣/商店 + 物品列（無經驗/時間）
    check("mesos/shop ints in form",
          all(isinstance(form.get(k), int) for k in
              ("mesos_start", "mesos_end", "shop_before", "shop_after")), True)
    check("no exp/duration in form",
          all(k not in form for k in ("exp_start", "duration_minutes")), True)

    # 初始狀態：藥水三區段與物品區皆為空
    check("hp_potions empty by default",
          len(form["hp_potions"]), 0)
    check("mp_potions empty by default",
          len(form["mp_potions"]), 0)
    check("combined_potions empty by default",
          len(form["combined_potions"]), 0)
    check("item_rows empty by default",
          len(form["item_rows"]), 0)
    # 摘要鍵 3 個（不含經驗、不含時間速率）
    check("summary keys are 3 (income/expense/net)",
          set(page._summary_labels),
          {"income", "expense", "net"})

    page.deleteLater()


def test_autosave_restore_from_v1_dict():
    """V1 autosave 字典可被 V2 `_try_load_autosave` 還原（反向相容）"""
    print("[test_autosave_restore_from_v1_dict]")

    # 模擬 V1 autosave 輸出（saved_at + summary 為 V1 PotionService.serialize 產物）
    v1_autosave = {
        "saved_at": "2026-04-22T12:00:00",
        "duration_minutes": 45,
        "hp_potions": [
            {"name": "馴鹿奶", "price": 5600, "before": 200, "after": 150,
             "consumed": 50, "cost": 280000},
        ],
        "mp_potions": [],
        "combined_potions": [
            {"name": "超級藥水", "price": 35000, "before": 10, "after": 5,
             "consumed": 5, "cost": 175000},
        ],
        "mesos_start": 10000, "mesos_end": 50000,
        "shop_before": 0, "shop_after": 20000,
        "exp_start": 1000, "exp_end": 4000,
        "_timer_elapsed": 123,
    }

    cm = _FakeConfigManager(autosave_data=v1_autosave)
    page = _new_page(_FakeApp(cm))

    form = page._collect_form()
    check("hp_potions restored count", len(form["hp_potions"]), 1)
    check("hp_potions[0].name restored", form["hp_potions"][0]["name"], "馴鹿奶")
    check("hp_potions[0].price restored", form["hp_potions"][0]["price"], 5600)
    check("hp_potions[0].before restored", form["hp_potions"][0]["before"], 200)
    check("hp_potions[0].after restored", form["hp_potions"][0]["after"], 150)
    check("mp_potions cleared to 0", len(form["mp_potions"]), 0)
    check("combined_potions restored count", len(form["combined_potions"]), 1)
    # mesos/shop 還原；legacy exp 被忽略；無 item_rows → 補空
    check("mesos_start restored", form["mesos_start"], 10000)
    check("shop_after restored", form["shop_after"], 20000)
    check("legacy exp ignored",
          "exp_start" not in form and "exp_end" not in form, True)
    check("item_rows defaulted empty", len(form["item_rows"]), 0)

    page.deleteLater()


def test_recalc_all_matches_service_summary():
    """_recalc_all 後，summary label 值符合 PotionService.calc_summary"""
    print("[test_recalc_all_matches_service_summary]")
    cm = _FakeConfigManager(autosave_data=None)
    page = _new_page(_FakeApp(cm))

    # 清空預設列、填入已知輸入
    page._loading = True
    try:
        page._potion_section.clear()
        page._potion_section.add_row(
            {"name": "test", "price": 1000, "before": 10, "after": 5}
        )
        page._item_section.add_row({"name": "緞帶", "qty": 4, "unit_price": 250})
    finally:
        page._loading = False

    page._recalc_all()
    expected = PotionService.calc_summary(page._collect_form())

    # income 呈現為 "+1,580,000" 風格
    check("income label starts with +",
          page._summary_labels["income"].text().startswith("+"), True)
    check("expense label starts with -",
          page._summary_labels["expense"].text().startswith("-"), True)
    check("net label uses signed format",
          page._summary_labels["net"].text(), f"{expected['net']:+,}")

    page.deleteLater()


def test_item_section_and_map_preset():
    """物品取得：手動新增、地圖帶出、收入計入 summary"""
    print("[test_item_section_and_map_preset]")
    cm = _FakeConfigManager(autosave_data=None)
    page = _new_page(_FakeApp(cm))

    sec = page._item_section
    check("item section empty initially", len(sec._rows), 0)

    # 手動新增一列 → 計入收入
    sec.add_row({"name": "綠水靈的水滴", "qty": 3, "unit_price": 1000})
    page._recalc_all()
    check("manual item row added", len(sec._rows), 1)
    check("income includes item value",
          page._summary_labels["income"].text(), "+3,000")

    # 選地圖帶出多列（可編輯）
    before = len(sec._rows)
    map_name = training_maps.map_names()[0]
    sec.load_map(map_name)
    check("map preset added rows", len(sec._rows) > before, True)
    check("map button shows picked map",
          map_name.rpartition("：")[2] in sec._map_btn.text(), True)
    # 頁面沒有真的 show()，isVisible() 一律 False；isHidden() 才反映自身的顯示設定
    check("mob bar shown after picking map", sec._mob_bar.isHidden(), False)

    # 手動列不會被地圖帶出掃掉
    check("manual row survives map load",
          any(r.source == "manual" for r in sec._rows), True)

    # 清除全部
    sec.clear()
    check("clear empties item section", len(sec._rows), 0)
    check("clear resets map state", sec._map_name, "")
    check("mob bar hidden after clear", sec._mob_bar.isHidden(), True)

    page.deleteLater()


def test_item_rows_grouped_by_category():
    """帶出的列依類別分進各分區，分區小計加總等於全區合計"""
    print("[test_item_rows_grouped_by_category]")
    cm = _FakeConfigManager(autosave_data=None)
    page = _new_page(_FakeApp(cm))
    sec = page._item_section

    # 挑一張掉落種類最多的圖，才蓋得到多個類別
    map_name = max(training_maps.map_names(),
                   key=lambda m: len(training_maps.drops_for(m)))
    sec.load_map(map_name)

    # 每一列都在自己類別的分區底下
    misplaced = [
        r.item_name for r in sec._rows
        if r.parent() is not sec._groups[r.category].rows_host
    ]
    check("every row sits in its category group", misplaced, [])

    # 有列的分區顯示、沒列的隱藏
    used = {r.category for r in sec._rows}
    check("non-empty groups visible",
          all(not sec._groups[c].isHidden() for c in used), True)
    check("empty groups hidden",
          all(g.isHidden() for c, g in sec._groups.items() if c not in used),
          True)

    # 給每列填數量/單價，分區小計加總應等於全區合計
    for idx, row in enumerate(sec._rows):
        row.qty_input.set_qty(idx + 1, 9900)
        row.price_edit.setText("100")
    page._recalc_all()
    total = PotionService.calc_items_total(sec.get_rows_data())
    group_sum = sum(
        PotionService.calc_items_total(
            [r.get_data() for r in sec._rows if r.category == c])
        for c in sec._groups
    )
    check("group subtotals add up to section total", group_sum, total)

    # 折疊：點標題收起列容器，數字仍在（只是看不到）
    group = sec._groups[next(iter(used))]
    before = PotionService.calc_items_total(sec.get_rows_data())
    group._toggle_collapsed()
    check("header click collapses the group", group.is_collapsed(), True)
    check("collapsed group hides its rows", group.rows_host.isHidden(), True)
    check("collapsing does not change the total",
          PotionService.calc_items_total(sec.get_rows_data()), before)
    group._toggle_collapsed()
    check("header click expands again", group.rows_host.isHidden(), False)

    page.deleteLater()


def test_mob_filter_and_price_memory():
    """怪物勾選縮減列數（保留已輸入值）；單價改過會記住並在下次帶出時回填"""
    print("[test_mob_filter_and_price_memory]")
    cm = _FakeConfigManager(autosave_data=None)
    page = _new_page(_FakeApp(cm))
    sec = page._item_section

    # 挑一張有多隻怪的圖
    map_name = max(training_maps.map_names(),
                   key=lambda m: len(training_maps.mobs_for(m)))
    sec.load_map(map_name)
    full = len(sec._rows)
    check("all mobs checked by default",
          all(c.isChecked() for c in sec._chips), True)

    # 在第一列填值，然後取消勾選最後一隻怪
    first = sec._rows[0]
    first.qty_input.set_qty(7, 9900)
    first.price_edit.setText("1234")
    kept_name = first.item_name

    sec._chips[-1].setChecked(False)
    check("unchecking a mob reduces rows", len(sec._rows) < full, True)

    survivor = next((r for r in sec._rows if r.item_name == kept_name), None)
    if survivor is None:
        check("filled row survived the rebuild", "missing", "present")
    else:
        data = survivor.get_data()
        check("qty preserved across rebuild", data["qty"], 7)
        check("unit price preserved across rebuild", data["unit_price"], 1234)

    # 全選／全不選：沒全選時先補成全選，再按一次才全不選
    sec.add_row({"name": "手打的東西", "qty": 1, "unit_price": 5})
    sec._on_toggle_all_mobs()
    check("toggle-all selects all when partial",
          all(c.isChecked() for c in sec._chips), True)
    check("toggle-all restores full row set",
          len([r for r in sec._rows if r.source == "map"]), full)

    sec._on_toggle_all_mobs()
    check("toggle-all again clears map rows",
          [r for r in sec._rows if r.source == "map"], [])
    check("manual row untouched by toggle-all",
          len([r for r in sec._rows if r.source == "manual"]), 1)

    # 改名的列收歸 manual，重建不會再把它換掉
    sec.load_map(map_name)
    # _rows 是插入順序，前面那筆手動列也在裡面，要挑真正由地圖帶出的
    renamed = next(r for r in sec._rows if r.source == "map")
    renamed.name_edit.setText("程式帶入不算改名")
    check("programmatic setText keeps map source", renamed.source, "map")
    renamed.name_edit.textEdited.emit("我自己改的名字")
    check("user edit demotes row to manual", renamed.source, "manual")
    sec._chips[-1].setChecked(False)
    check("renamed row survives rebuild",
          any(r is renamed for r in sec._rows), True)

    # 單價記憶：寫入後重新帶出同一張圖應回填
    priced = next(r for r in training_maps.drops_for(map_name) if r["item_id"] > 0)
    cm.set_item_price(priced["item_id"], 4321)
    sec.clear()
    sec.load_map(map_name)
    restored = next((r for r in sec._rows
                     if r.get_data()["item_id"] == priced["item_id"]), None)
    check("remembered price applied on reload",
          restored.get_data()["unit_price"] if restored else None, 4321)

    page.deleteLater()


def test_potion_rows_use_catalog_and_remember_price():
    """支出側的藥水列：吃 domain.potions 的售價、改價會記住、帶真圖示"""
    print("[test_potion_rows_use_catalog_and_remember_price]")
    cm = _FakeConfigManager()
    page = PotionPageV2(None, _FakeApp(cm))
    sec = page._potion_section

    name = "白色藥水"
    sec.add_row({"name": name, "price": potions.price_of(name)})
    row = sec._rows[0]
    check("row price comes from the catalog",
          row.price_edit.text(), str(potions.price_of(name)))
    check("row knows its potion id", row.potion_id, potions.info(name)["id"])
    check("price tooltip explains the source",
          bool(row.price_edit.toolTip()), True)

    # 改價 → 寫進記憶（與掉落道具同一份 item_prices）
    row.price_edit.setText("777")
    row._remember_price()
    check("edited price remembered",
          cm.get_item_prices().get(potions.info(name)["id"]), 777)
    check("remembered price surfaces by name",
          sec._remembered_prices().get(name), 777)

    # 記不住的情況：不在目錄裡的手打名稱不該亂寫
    sec.add_row({"name": "自己寫的水", "price": 10})
    manual = sec._rows[1]
    check("unknown potion has no id", manual.potion_id, 0)
    before = dict(cm.get_item_prices())
    manual.price_edit.setText("999")
    manual._remember_price()
    check("unknown potion not written to memory", cm.get_item_prices(), before)

    page.deleteLater()


def test_one_card_holds_every_kind():
    """支出側只有一張藥水卡，三種分類的藥水都加在同一張上"""
    print("[test_one_card_holds_every_kind]")
    page = PotionPageV2(None, _FakeApp(_FakeConfigManager()))
    check("只有一個藥水區塊", hasattr(page, "_potion_section"), True)
    check("舊的三分區欄位已移除", hasattr(page, "_sections"), False)
    for name in ("白色藥水", "藍色藥水", "蛋糕"):
        page._potion_section.add_row(
            {"name": name, "price": potions.price_of(name)})
    check("三款都在同一張卡上", len(page._potion_section._rows), 3)
    page.deleteLater()


def test_save_format_still_splits_by_kind():
    """合併成一張卡，但存檔仍是 hp / mp / combined 三份 —— 舊存檔要讀得回來"""
    print("[test_save_format_still_splits_by_kind]")
    page = PotionPageV2(None, _FakeApp(_FakeConfigManager()))
    page._loading = True
    try:
        for name in ("白色藥水", "藍色藥水", "蛋糕"):
            page._potion_section.add_row(
                {"name": name, "price": potions.price_of(name)})
    finally:
        page._loading = False
    form = page._collect_form()
    check("HP 款進 hp_potions",
          [r["name"] for r in form["hp_potions"]], ["白色藥水"])
    check("MP 款進 mp_potions",
          [r["name"] for r in form["mp_potions"]], ["藍色藥水"])
    check("複合款進 combined_potions",
          [r["name"] for r in form["combined_potions"]], ["蛋糕"])
    page.deleteLater()


def test_unknown_name_is_not_dropped_on_save():
    """查不到分類的列（手改過名稱）寧可分錯，也不能在存檔時整列消失"""
    print("[test_unknown_name_is_not_dropped_on_save]")
    page = PotionPageV2(None, _FakeApp(_FakeConfigManager()))
    name = "自己打的藥水"
    check("真的不在目錄裡", potions.exists(name), False)
    page._loading = True
    try:
        page._potion_section.add_row({"name": name, "price": 10})
    finally:
        page._loading = False
    form = page._collect_form()
    everything = (form["hp_potions"] + form["mp_potions"]
                  + form["combined_potions"])
    check("還在存檔裡", [r["name"] for r in everything], [name])
    page.deleteLater()


def test_old_three_bucket_record_loads_onto_one_card():
    """三分區時代存的檔，載進來要全部落在同一張卡上"""
    print("[test_old_three_bucket_record_loads_onto_one_card]")
    page = PotionPageV2(None, _FakeApp(_FakeConfigManager()))
    page._loading = True
    try:
        page._restore_form({
            "hp_potions":       [{"name": "白色藥水", "price": 304}],
            "mp_potions":       [{"name": "藍色藥水", "price": 190}],
            "combined_potions": [{"name": "蛋糕", "price": 304}],
        })
    finally:
        page._loading = False
    names = [r["name"] for r in page._potion_section.get_rows_data()]
    check("三份清單串成一張卡", names, ["白色藥水", "藍色藥水", "蛋糕"])
    page.deleteLater()


def test_row_shows_its_kind_with_a_colour_stripe():
    """合併後，列左緣的色條是唯一還看得出分類的地方

    而且色條**必須**用 objectName 限定 —— 不限定的 `QFrame` 選擇器會一路套到
    子 QFrame（單價框、前/後框、消耗標籤）上，整列長出一排彩色左邊條。
    """
    print("[test_row_shows_its_kind_with_a_colour_stripe]")
    from src.ui_v2.pages.potion_page_v2 import _ROW_ACCENT

    page = PotionPageV2(None, _FakeApp(_FakeConfigManager()))
    page._loading = True
    try:
        for name in ("白色藥水", "藍色藥水", "蛋糕"):
            page._potion_section.add_row({"name": name, "price": 1})
    finally:
        page._loading = False

    for row, name in zip(page._potion_section._rows,
                         ("白色藥水", "藍色藥水", "蛋糕")):
        kind = potions.info(name)["kind"]
        want = _ROW_ACCENT[kind]
        qss = row.styleSheet()
        check(f"{name}（{kind}）色條用 {want}",
              f"border-left: 3px solid {want};" in qss, True)
        check(f"{name} 色條限定在 potion_row",
              "QFrame#potion_row {" in qss, True)
    page.deleteLater()


def test_picker_opens_without_a_kind_filter():
    """挑選器自己就有三分類篩選，卡片不該再預先篩掉任何一類"""
    print("[test_picker_opens_without_a_kind_filter]")
    import src.ui_v2.pages.potion_page_v2 as mod

    page = PotionPageV2(None, _FakeApp(_FakeConfigManager()))
    seen = {}

    class _StubDialog:
        def __init__(self, parent, kind=None, prices=None, level=0,
                     map_name=""):
            seen["kind"] = kind
            seen["called"] = True

        def exec(self):
            return 0                       # Rejected：不加任何列

        def level(self):
            return 0

    original = mod.PotionPickerDialogV2
    mod.PotionPickerDialogV2 = _StubDialog
    try:
        page._potion_section._on_open_picker()
    finally:
        mod.PotionPickerDialogV2 = original
    check("有開挑選器", seen.get("called"), True)
    check("沒有預先篩分類", seen.get("kind"), None)
    page.deleteLater()


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    test_free_text_row_survives_an_unknown_name()
    test_satay_price_matches_the_game()
    test_collect_form_shape()
    test_autosave_restore_from_v1_dict()
    test_recalc_all_matches_service_summary()
    test_item_section_and_map_preset()
    test_item_rows_grouped_by_category()
    test_mob_filter_and_price_memory()
    test_potion_rows_use_catalog_and_remember_price()
    test_one_card_holds_every_kind()
    test_save_format_still_splits_by_kind()
    test_unknown_name_is_not_dropped_on_save()
    test_old_three_bucket_record_loads_onto_one_card()
    test_row_shows_its_kind_with_a_colour_stripe()
    test_picker_opens_without_a_kind_filter()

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
