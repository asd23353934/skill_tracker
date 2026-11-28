"""job_groups：分組排序 / 預設折疊規則 / 職業範本"""

import json
from pathlib import Path

import pytest

from src.domain.job_groups import (
    JOB_TEMPLATES, PLAYER_GROUP_ORDER, build_template_overrides,
    is_group_collapsed, sort_sections,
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
