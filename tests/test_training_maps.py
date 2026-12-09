"""domain.training_maps 測試 — 公開 API 契約 + 產生資料的完整性

資料檔 src/domain/training_maps_data.py 由 scripts/gen_training_maps.py 產生，
這裡守的是「產生出來的東西 UI 真的用得動」：row 形狀、排序、分類、圖示檔真的存在。
"""

from pathlib import Path

import pytest

from src.domain import training_maps as tm
from src.domain import training_maps_data as data

ROOT = Path(__file__).resolve().parent.parent
ITEM_ICON_DIR = ROOT / "images" / "item_icons"
MOB_ICON_DIR = ROOT / "images" / "mob_icons"


# ── map_names / regions ─────────────────────────────────────

def test_map_names_defaults_to_featured():
    featured = tm.map_names()
    everything = tm.map_names(featured_only=False)
    assert featured, "featured 清單不該是空的"
    assert len(featured) < len(everything)
    assert all(data.MAPS[m]["featured"] for m in featured)


def test_map_names_sorted_by_level_then_name():
    names = tm.map_names()
    keys = [(tm.map_level(n), n) for n in names]
    assert keys == sorted(keys)


def test_map_names_min_level_and_region_filters():
    assert all(tm.map_level(n) >= 120 for n in tm.map_names(min_level=120))
    region = tm.regions()[0]
    picked = tm.map_names(region=region)
    assert picked
    assert all(tm.map_region(n) == region for n in picked)


def test_regions_are_subset_of_all_regions():
    assert set(tm.regions()) <= set(tm.regions(featured_only=False))


def test_unknown_map_is_empty_not_error():
    assert tm.map_level("不存在的圖") == 0
    assert tm.map_region("不存在的圖") == ""
    assert tm.drops_for("不存在的圖") == []
    assert tm.mobs_for("不存在的圖") == []
    assert tm.drops_for_mob("不存在的怪") == []


# ── drops_for ───────────────────────────────────────────────

@pytest.fixture(name="sample_map")
def _sample_map() -> str:
    """挑一張怪物數最多的 featured 圖，才測得到跨怪去重與來源標註"""
    return max(tm.map_names(), key=lambda m: len(data.MAPS[m]["mobs"]))


def test_drops_for_row_shape(sample_map):
    rows = tm.drops_for(sample_map)
    assert rows
    for row in rows:
        assert set(row) == {"name", "item_id", "category", "qty",
                            "stack_size", "unit_price", "mobs"}
        assert row["qty"] == 0
        assert row["category"] in tm.CATEGORY_ORDER
        assert row["mobs"], "每列都該記得是哪隻怪掉的"


def test_drops_for_deduplicates_across_mobs(sample_map):
    rows = tm.drops_for(sample_map)
    names = [r["name"] for r in rows]
    assert len(names) == len(set(names))
    # 多隻怪共掉的道具，mobs 要把來源都收齊
    shared = [r for r in rows if len(r["mobs"]) > 1]
    assert shared, f"{sample_map} 應該有跨怪共掉的道具"


def test_drops_for_sorted_by_category_order(sample_map):
    rows = tm.drops_for(sample_map)
    ranks = [tm.CATEGORY_ORDER.index(r["category"]) for r in rows]
    assert ranks == sorted(ranks)


def test_drops_for_mobs_are_actual_map_mobs(sample_map):
    allowed = set(data.MAPS[sample_map]["mobs"])
    for row in tm.drops_for(sample_map):
        assert set(row["mobs"]) <= allowed


def test_npc_price_applied_and_aligned():
    """每列的 unit_price = 該道具的 NPC 收購價，同道具跨圖必然同價"""
    for map_name in tm.map_names():
        for row in tm.drops_for(map_name):
            assert row["unit_price"] == tm.npc_price_of(row["name"])


def test_npc_price_coverage_is_high():
    """絕大多數道具查得到價；查不到的留 0（GMS v83 沒有的任務用雜物）"""
    priced = [n for n in data.ITEMS if tm.npc_price_of(n)]
    assert len(priced) / len(data.ITEMS) > 0.9, "有價比例掉太低，產生器可能漏抓"


def test_every_scroll_is_one_mesos():
    """卷軸 NPC 一律收 1 元 —— 想賣高價得靠玩家市場，不是這裡的價"""
    scrolls = [n for n, e in data.ITEMS.items() if e[1] == "卷軸"]
    assert scrolls
    assert all(tm.npc_price_of(n) == 1 for n in scrolls)


def test_npc_price_never_negative():
    assert all(e[2] >= 0 for e in data.ITEMS.values())


def test_items_entries_are_three_tuples():
    """資料檔格式：(item_id, 類別, NPC 收購價)"""
    for name, entry in data.ITEMS.items():
        assert len(entry) == 3, name
        assert isinstance(entry[0], int) and isinstance(entry[2], int)
        assert entry[1] in tm.CATEGORY_ORDER


# ── mobs_for / drops_for_mob ────────────────────────────────

def test_mobs_for_shape_and_sorted(sample_map):
    mobs = tm.mobs_for(sample_map)
    assert mobs
    for mob in mobs:
        assert set(mob) == {"name", "level", "exp", "icon"}
        assert mob["level"] > 0
    assert [m["level"] for m in mobs] == sorted(m["level"] for m in mobs)


def test_map_level_is_max_mob_level(sample_map):
    assert tm.map_level(sample_map) == max(
        m["level"] for m in tm.mobs_for(sample_map))


def test_drops_for_mob_is_subset_of_map_drops(sample_map):
    map_items = {r["name"] for r in tm.drops_for(sample_map)}
    for mob in tm.mobs_for(sample_map):
        rows = tm.drops_for_mob(mob["name"])
        assert rows
        assert {r["name"] for r in rows} <= map_items
        assert all(r["mobs"] == [mob["name"]] for r in rows)


# ── 查詢 helper ─────────────────────────────────────────────

def test_item_id_and_category_lookup(sample_map):
    row = tm.drops_for(sample_map)[0]
    assert tm.item_id_of(row["name"]) == row["item_id"]
    assert tm.category_of(row["name"]) == row["category"]


def test_lookup_of_unknown_item_falls_back():
    assert tm.item_id_of("不存在的道具") == 0
    assert tm.category_of("不存在的道具") in tm.CATEGORY_ORDER


# ── 產生資料的完整性 ────────────────────────────────────────

def test_every_map_mob_exists():
    for name, entry in data.MAPS.items():
        assert entry["mobs"], f"{name} 沒有怪"
        for mob in entry["mobs"]:
            assert mob in data.MOBS, f"{name} 指到不存在的怪 {mob}"


def test_every_drop_exists_in_items():
    for name, entry in data.MOBS.items():
        assert entry["drops"], f"{name} 沒有掉落"
        for item in entry["drops"]:
            assert item in data.ITEMS, f"{name} 指到不存在的道具 {item}"


def test_every_item_has_known_category():
    for name, (_item_id, category, _price) in data.ITEMS.items():
        assert category in data.CATEGORY_ORDER, f"{name} 類別不明：{category}"


def test_no_orphan_items_or_mobs():
    """資料檔不該留下沒有任何地圖/怪用到的項目"""
    used_mobs = {m for e in data.MAPS.values() for m in e["mobs"]}
    assert set(data.MOBS) == used_mobs
    used_items = {d for e in data.MOBS.values() for d in e["drops"]}
    assert set(data.ITEMS) == used_items


def test_mob_icon_files_exist():
    """icon 欄位指的檔案要真的在 images/mob_icons/ 下（產生器與資產沒對上就會紅）"""
    missing = [f"{name} → {entry['icon']}"
               for name, entry in data.MOBS.items()
               if entry["icon"] and not (MOB_ICON_DIR / entry["icon"]).exists()]
    assert not missing, f"缺少怪物圖示：{missing[:5]}"


def test_item_icon_files_mostly_exist():
    """道具圖示以 item_id 命名；來源本身就缺幾張，所以只守住大部分都在"""
    with_id = [i for i, _c, _p in data.ITEMS.values() if i > 0]
    present = [i for i in with_id if (ITEM_ICON_DIR / f"{i}.png").exists()]
    assert len(present) >= len(with_id) - 5, (
        f"道具圖示缺太多：{len(with_id) - len(present)} / {len(with_id)}")


# ── 組大小（卷軸 3000 / 其餘 9900）────────────────────────

def test_stack_size_of_scroll_is_3000():
    assert tm.stack_size_of("卷軸") == 3000


@pytest.mark.parametrize("category", ["雜物", "材料", "母礦"])
def test_stack_size_of_etc_is_9900(category):
    assert tm.stack_size_of(category) == 9900


def test_stack_size_of_unknown_category_falls_back():
    """沒見過的類別退回一般 ETC 的 9900，不該炸也不該回 0"""
    assert tm.stack_size_of("沒這個類別") == tm.DEFAULT_STACK_SIZE
    assert tm.DEFAULT_STACK_SIZE == 9900


def test_every_drop_row_carries_stack_size():
    """每一列都要帶 stack_size，且與自身類別一致（UI 直接吃這個欄位）"""
    for map_name in tm.map_names():
        for row in tm.drops_for(map_name):
            assert row["stack_size"] == tm.stack_size_of(row["category"])
            assert row["stack_size"] in (3000, 9900)


def test_scroll_rows_exist_and_are_3000():
    """資料裡確實有卷軸，否則上面那條測試會空轉"""
    scrolls = [r for m in tm.map_names()
               for r in tm.drops_for(m) if r["category"] == "卷軸"]
    assert scrolls, "資料集裡找不到任何卷軸掉落"
    assert all(r["stack_size"] == 3000 for r in scrolls)


# ── 怪物傷害（typical_damage_at / damage_at_map）──────────
#
# 藥水挑選器用這個決定門檻：一瓶至少要補回一下的傷害。

def test_mobs_carry_damage_field():
    assert all("damage" in e for e in tm.MOBS.values())


def test_most_mobs_have_damage_data():
    known = [e for e in tm.MOBS.values() if e["damage"]]
    assert len(known) > len(tm.MOBS) * 0.85


def test_typical_damage_rises_with_level_in_the_low_range():
    # 低等到中等這段沒有混到幽靈船那種低傷害主題怪，應該單調上升
    assert (tm.typical_damage_at(10) < tm.typical_damage_at(40)
            < tm.typical_damage_at(70))


def test_typical_damage_at_invalid_level_is_zero():
    assert tm.typical_damage_at(0) == 0
    assert tm.typical_damage_at(-3) == 0


def test_typical_damage_widens_window_when_samples_are_thin():
    # 冷門等級帶也要給得出值（會自動放寬等級半徑），不能回 0 害整個清單被清空
    assert tm.typical_damage_at(97) > 0


def test_damage_at_map_matches_its_own_mobs():
    name = "童話村：深山凶宅"
    values = [tm.MOBS[m]["damage"] for m in tm.MAPS[name]["mobs"]
              if tm.MOBS.get(m, {}).get("damage")]
    assert values
    assert min(values) <= tm.damage_at_map(name) <= max(values)


def test_damage_at_unknown_map_is_zero():
    assert tm.damage_at_map("不存在的地圖") == 0


def test_map_damage_is_more_specific_than_level_median():
    """同一等級帶裡傷害差很多 —— Lv120~150 同時住著忘卻的守護隊長（645）
    和幽靈船那票（85~220），所以能用地圖就該用地圖。
    """
    high = [e["damage"] for e in tm.MOBS.values()
            if 120 <= e["level"] <= 150 and e["damage"]]
    assert max(high) > min(high) * 3
