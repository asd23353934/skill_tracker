"""job_groups：分組排序 / 預設折疊規則 / 職業範本 / 拖曳排序"""

import json
from pathlib import Path

import pytest

from src.domain.job_groups import (
    JOB_TEMPLATES, PLAYER_GROUP_ORDER, apply_custom_order, build_template_overrides,
    is_group_collapsed, move_before, sort_sections,
)


@pytest.mark.parametrize("category, sub, cmap, has_state, expected", [
    ("player", "主教", {}, False, True),
    ("player", "主教", {}, True, False),
    ("player", "共通", {}, False, False),
    ("boss", "拉圖斯", {}, False, False),
    ("player", "主教", {"player:主教": False}, False, False),
    ("player", "共通", {"player:共通": True}, False, True),
])
def test_default_rule(category, sub, cmap, has_state, expected):
    assert is_group_collapsed(category, sub, cmap, has_state) is expected


def test_non_bool_explicit_value_falls_back_to_default():
    """profile 被手改成非 bool 時不應被當成 truthy 值採用"""
    assert is_group_collapsed("player", "共通", {"player:共通": "yes"}, False) is False
    assert is_group_collapsed("player", "主教", None, False) is True


def test_bishop_template():
    out = build_template_overrides("主教", ["共通", "法師共通", "主教", "英雄"])
    assert out["collapsed_groups"] == {
        "player:共通": False, "player:法師共通": False,
        "player:主教": False, "player:英雄": True,
    }
    assert "holySymbol" in out["permanent_on"]
    assert "mapleWarrior" in out["permanent_on"]


def test_unknown_template():
    with pytest.raises(KeyError):
        build_template_overrides("不存在", ["共通"])


def test_sort_sections_player_order_and_unknown_appended():
    sections = [("槍神", ["a"]), ("共通", ["b"]), ("主教", ["c"]), ("自訂", ["d"])]
    assert [s for s, _ in sort_sections("player", sections)] == ["共通", "主教", "槍神", "自訂"]


def test_sort_sections_non_player_keeps_order_and_drops_empty():
    sections = [("B", ["x"]), ("A", []), ("C", ["y"])]
    assert [s for s, _ in sort_sections("boss", sections)] == ["B", "C"]


def test_templates_reference_existing_groups_and_skills():
    """範本的分組都在 PLAYER_GROUP_ORDER、buff 都是 config.json 裡的 player 技能"""
    cfg = json.loads((Path(__file__).resolve().parent.parent / "config.json")
                     .read_text(encoding="utf-8"))
    player = {s["id"]: s for s in cfg["skills"] if s["category"] == "player"}
    for name, tpl in JOB_TEMPLATES.items():
        for g in tpl["groups"]:
            assert g in PLAYER_GROUP_ORDER, (name, g)
        for sid in tpl["buffs"]:
            assert sid in player, (name, sid)
            assert player[sid]["subcategory"] in tpl["groups"], (name, sid)


# ── 拖曳排序 ─────────────────────────────────────────────

_SECTIONS = [("共通", ["maple", "hs"]), ("主教", ["heal", "bless", "door"])]


def test_apply_custom_order_without_custom_keeps_default():
    assert apply_custom_order("player", _SECTIONS, None, None) == _SECTIONS
    assert apply_custom_order("player", _SECTIONS, {}, {}) == _SECTIONS


def test_apply_custom_order_groups_and_cards():
    out = apply_custom_order(
        "player", _SECTIONS,
        {"player": ["主教", "共通"]},
        {"player:主教": ["door", "heal", "bless"]},
    )
    assert out == [("主教", ["door", "heal", "bless"]), ("共通", ["maple", "hs"])]


def test_apply_custom_order_new_and_stale_ids():
    """自訂清單沒有的（新版新增）接在後面；已不存在的忽略；其他分類的設定不影響"""
    out = apply_custom_order(
        "player", _SECTIONS,
        {"player": ["主教", "已移除分組"], "boss": ["共通"]},
        {"player:主教": ["bless", "gone"]},
    )
    assert out == [("主教", ["bless", "heal", "door"]), ("共通", ["maple", "hs"])]


def test_apply_custom_order_does_not_mutate_input():
    sections = [(sub, list(ids)) for sub, ids in _SECTIONS]
    apply_custom_order("player", sections, {"player": ["主教"]},
                       {"player:主教": ["door"]})
    assert sections == _SECTIONS


@pytest.mark.parametrize("item, before, expected", [
    ("c", "a", ["c", "a", "b"]),       # 往前
    ("a", "c", ["b", "a", "c"]),       # 往後
    ("a", None, ["b", "c", "a"]),      # 移到最後
    ("a", "a", ["a", "b", "c"]),       # 放回自己 → 不變
    ("a", "b", ["a", "b", "c"]),       # 放在原本下一個前面 → 不變
    ("x", "a", ["a", "b", "c"]),       # 不存在的 item → 不變
    ("a", "zz", ["b", "c", "a"]),      # before 不存在 → 最後
])
def test_move_before(item, before, expected):
    assert move_before(["a", "b", "c"], item, before) == expected
