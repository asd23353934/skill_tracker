"""domain.potions 測試 — 查詢 API、CP 值計算、產生資料的完整性

資料檔 src/domain/potions_data.py 由 scripts/gen_potions.py 產生，名稱／補量／
售價一律抄自巴哈 Artale 板的藥水店價格整理表。這裡守兩件事：

1. 資料檔跟整理表對得上（抽查使用者實際回報過的那幾筆價）
2. 排序與 CP 值不騙人 —— 百分比回復不得混進 CP 排名，補不滿一下傷害的要濾掉
"""

from pathlib import Path

import pytest

from src.domain import potions
from src.domain import potions_data as data

ROOT = Path(__file__).resolve().parent.parent
ICON_DIR = ROOT / "images" / "potion_icons"


# ── 資料完整性 ─────────────────────────────────────────────

def test_catalog_size_matches_the_guide():
    """整理表 45 款 + NPC 不賣的超級／特殊藥水 2 款"""
    assert len(data.POTIONS) == 47


def test_every_entry_has_expected_shape():
    required = {"id", "price", "wz_price", "market", "trade_block",
                "hp", "mp", "hp_pct", "mp_pct", "note", "kind"}
    for name, entry in data.POTIONS.items():
        assert set(entry) == required, name
        assert entry["kind"] in potions.KIND_ORDER, name
        assert entry["id"] > 0, name
        assert entry["price"] > 0, name


def test_every_entry_recovers_something():
    """整理表只收補血補魔的 —— 不補任何東西的不該在這裡"""
    for name, e in data.POTIONS.items():
        assert e["hp"] or e["mp"] or e["hp_pct"] or e["mp_pct"], name


def test_kind_matches_recovery():
    for name, e in data.POTIONS.items():
        has_hp = bool(e["hp"] or e["hp_pct"])
        has_mp = bool(e["mp"] or e["mp_pct"])
        if e["kind"] == potions.KIND_BOTH:
            assert has_hp and has_mp, name
        elif e["kind"] == potions.KIND_HP:
            assert has_hp and not has_mp, name
        else:
            assert has_mp and not has_hp, name


def test_kind_counts():
    counts = {k: len(potions.names(kind=k)) for k in potions.KIND_ORDER}
    assert counts == {potions.KIND_HP: 24, potions.KIND_MP: 15,
                      potions.KIND_BOTH: 8}


def test_no_duplicate_item_ids():
    ids = [e["id"] for e in data.POTIONS.values()]
    assert len(ids) == len(set(ids))


def test_every_potion_has_an_icon():
    for name, e in data.POTIONS.items():
        assert (ICON_DIR / f"{e['id']}.png").exists(), name


def test_no_orphan_icons():
    """清單外的圖示要清掉 —— 留著會打包進 ZIP 而且使用者端永遠刪不掉
    （update_launcher.ps1 只覆寫不刪檔，見 docs/RELEASE.md）
    """
    keep = {f"{e['id']}.png" for e in data.POTIONS.values()}
    extra = {p.name for p in ICON_DIR.glob("*.png")} - keep
    assert not extra, f"多出來的圖示: {sorted(extra)[:10]}"


def test_guide_url_recorded():
    """價格哪裡來的要留在資料檔裡，之後才查得回去"""
    assert "forum.gamer.com.tw" in data.GUIDE_URL


# ── 售價對得上整理表 ───────────────────────────────────────

def test_known_prices_from_the_guide():
    """使用者點名過的那幾筆 —— 沙嗲 2600 是他直接回報的"""
    known = {
        "沙嗲": 2600, "乳酪": 4500, "中華拉麵": 1600, "櫻桃派": 3000,
        "白色藥水": 304, "活力藥水": 589, "馴鹿奶": 5600, "西瓜": 3034,
        "黃昏之露": 9690, "清晨之露": 7695, "蘋果": 28, "棒冰棒": 2185,
        "巧克力": 2850, "蛋糕": 304, "礦泉水": 1567, "烤鰻魚": 1045,
        "熱狗堡": 503,
    }
    for name, price in known.items():
        assert data.POTIONS[name]["price"] == price, name


def test_singapore_potions_are_priced_one_to_one():
    """新加坡-艾爾文那批轉換率剛好 1（補量 = 價格），整理表標成紅字"""
    for name in ("喇沙", "檳城蝦麵", "胡蘿蔔蛋糕", "雞腿飯", "沙嗲"):
        e = data.POTIONS[name]
        assert e["hp"] == e["price"], name


def test_cherry_pie_is_the_best_conversion():
    """整理表把櫻桃派標成 CP 值最高（比值 2，是巧克力的兩倍）"""
    assert potions.ranked()[0][0] == "櫻桃派"


def test_only_market_potions_are_flagged_estimated():
    """會過時的只有 NPC 不賣的那兩款，其餘都是藥水店定價"""
    flagged = {n for n in potions.names() if potions.is_estimated(n)}
    assert flagged == {"超級藥水", "特殊藥水"}


def test_market_potions_recover_by_percentage():
    for name in ("超級藥水", "特殊藥水"):
        assert potions.is_percent(name), name


def test_wz_price_kept_for_reference_only():
    """wz_price 留著當對照，但不該被拿來推算售價 —— 推算會失準"""
    salt_ramen = data.POTIONS["鹽味拉麵"]
    assert salt_ramen["wz_price"] == 225
    assert salt_ramen["price"] == 550          # 不是 225×2＝450


def test_cherry_pie_note_recorded():
    assert potions.note_of("櫻桃派") == "附帶 8 分鐘內 +2 攻"


def test_note_is_empty_for_most():
    assert potions.note_of("白色藥水") == ""
    assert potions.note_of("不存在的藥水") == ""


# ── 查詢 API ───────────────────────────────────────────────

def test_names_all_and_by_kind():
    all_names = potions.names()
    assert len(all_names) == len(data.POTIONS)
    by_kind = sum(len(potions.names(kind=k)) for k in potions.KIND_ORDER)
    assert by_kind == len(all_names), "分類應該是不重疊的完整切分"


def test_names_kind_filter_is_correct():
    for kind in potions.KIND_ORDER:
        assert all(data.POTIONS[n]["kind"] == kind
                   for n in potions.names(kind=kind))


def test_info_returns_copy():
    name = potions.names()[0]
    got = potions.info(name)
    got["price"] = -999
    assert potions.info(name)["price"] != -999, "info 不該讓外面改到資料檔"


def test_info_and_lookups_on_unknown_name():
    assert potions.info("不存在的藥水") is None
    assert potions.exists("不存在的藥水") is False
    assert potions.price_of("不存在的藥水") == 0
    assert potions.recovery_of("不存在的藥水") == (0, 0)
    assert potions.is_percent("不存在的藥水") is False
    assert potions.is_estimated("不存在的藥水") is False


def test_exists_and_price_and_recovery():
    assert potions.exists("沙嗲") is True
    assert potions.price_of("沙嗲") == 2600
    assert potions.recovery_of("沙嗲") == (2600, 0)


def test_total_recovery_sums_hp_and_mp():
    hp, mp = potions.recovery_of("櫻桃派")
    assert potions.total_recovery("櫻桃派") == hp + mp == 4000


def test_kind_labels_cover_every_kind():
    assert set(potions.KIND_LABELS) == set(potions.KIND_ORDER)


# ── CP 值 ──────────────────────────────────────────────────

def test_cp_value_is_recovery_per_mesos():
    hp, mp = potions.recovery_of("白色藥水")
    price = potions.price_of("白色藥水")
    assert potions.cp_value("白色藥水") == pytest.approx((hp + mp) / price)


def test_cp_value_uses_supplied_price():
    """使用者改過價，CP 要跟著改 —— 否則排名是照過時的價算的"""
    base = potions.cp_value("白色藥水")
    cheaper = potions.cp_value("白色藥水", potions.price_of("白色藥水") // 2)
    assert cheaper == pytest.approx(base * 2, rel=0.02)


def test_cp_value_is_none_for_percent_potions():
    """百分比回復實際回多少看角色上限，硬算一個數字會騙人"""
    assert potions.cp_value("超級藥水") is None


def test_cp_value_rejects_non_positive_price():
    assert potions.cp_value("白色藥水", 0) is None
    assert potions.cp_value("白色藥水", -5) is None


def test_cp_value_unknown_name():
    assert potions.cp_value("不存在的藥水") is None


def test_ranked_is_descending_and_excludes_percent():
    rows = potions.ranked()
    values = [v for _, v in rows]
    assert values == sorted(values, reverse=True)
    assert not any(potions.is_percent(n) for n, _ in rows)


def test_ranked_respects_kind():
    assert {n for n, _ in potions.ranked(potions.KIND_MP)} <= set(
        potions.names(kind=potions.KIND_MP))


def test_ranked_respects_supplied_prices():
    name = potions.ranked()[-1][0]
    boosted = dict(potions.ranked(prices={name: 1}))
    assert boosted[name] > dict(potions.ranked())[name]


def test_ranked_on_empty_selection():
    assert potions.ranked("沒這個分類") == []


# ── 等級門檻（usable_at）──────────────────────────────────
#
# CP 值高不等於用得上：蘋果每元回 1.07 點是全場第二高，但只補 30 點，
# Lv70 的怪一下打掉好幾百 —— 使用者說的「根本沒人會吃他」。

def test_usable_at_keeps_potion_that_covers_one_hit():
    assert potions.usable_at("白色藥水", 100) is True


def test_usable_at_drops_potion_smaller_than_one_hit():
    assert potions.usable_at("蘋果", 300) is False


def test_usable_at_boundary_is_inclusive():
    hp, _ = potions.recovery_of("白色藥水")
    assert potions.usable_at("白色藥水", hp) is True
    assert potions.usable_at("白色藥水", hp + 1) is False


def test_usable_at_without_damage_data_filters_nothing():
    """damage <= 0 ＝ 查不到傷害，寧可不過濾也不要把清單清空"""
    assert all(potions.usable_at(n, 0) for n in potions.names())
    assert all(potions.usable_at(n, -5) for n in potions.names())


def test_percent_recovery_always_usable():
    """百分比回復的實際點數跟著角色上限走，不該被固定門檻濾掉"""
    for name in ("超級藥水", "特殊藥水"):
        assert potions.usable_at(name, 99999) is True, name


def test_usable_at_unknown_name_is_false():
    assert potions.usable_at("不存在的藥水", 100) is False


# ── 回復量排序（by_recovery）──────────────────────────────

def test_by_recovery_is_descending():
    ordered = [n for n in potions.by_recovery() if not potions.is_percent(n)]
    values = [potions.total_recovery(n) for n in ordered]
    assert values == sorted(values, reverse=True)


def test_by_recovery_puts_percent_potions_first():
    ordered = potions.by_recovery()
    pct = [i for i, n in enumerate(ordered) if potions.is_percent(n)]
    fixed = [i for i, n in enumerate(ordered) if not potions.is_percent(n)]
    assert max(pct) < min(fixed)


def test_percent_group_sorted_by_percentage():
    """超級藥水回 100% 該贏特殊藥水的 50%"""
    ordered = [n for n in potions.by_recovery() if potions.is_percent(n)]
    assert ordered.index("超級藥水") < ordered.index("特殊藥水")


def test_by_recovery_with_damage_applies_the_gate():
    gated = potions.by_recovery(damage=300)
    assert "蘋果" not in gated
    assert set(gated) <= set(potions.by_recovery())


def test_by_recovery_respects_kind():
    assert set(potions.by_recovery(kind=potions.KIND_MP)) == set(
        potions.names(kind=potions.KIND_MP))


def test_by_recovery_covers_everything():
    assert set(potions.by_recovery()) == set(potions.names())


def test_singapore_foods_rank_high_by_recovery():
    """新加坡那批補量大、售價也高（CP 值不突出）—— 依 CP 排會被埋在底下，
    依補量排才看得到。使用者說「還是少新加坡的」講的就是這件事。
    """
    top = potions.by_recovery(kind=potions.KIND_HP)[:8]
    assert any(n in top for n in ("沙嗲", "雞腿飯", "檳城蝦麵"))
