"""
職業分組與職業範本（純 Python，零 Qt 依賴）

- PLAYER_GROUP_ORDER：玩家技能欄的分組（subcategory）顯示順序
- is_group_collapsed：分組折疊狀態解析（profile 明確值優先，缺鍵套預設規則）
- apply_custom_order / move_before：技能頁拖曳排序（profile 的 group_order / skill_order）
- JOB_TEMPLATES / build_template_overrides：新增配置時的職業範本

折疊狀態以 collapse_key(category, subcategory) = "<category>:<subcategory>"
為 key 存在 profile 的 collapsed_groups；分組內卡片自訂順序 skill_order 也用同一個 key
（見 docs/DATA_FORMAT.md）。
"""

from __future__ import annotations

# 玩家欄分組順序：冒險家（劍士 → 法師 → 弓箭手 → 盜賊 → 海盜）→ 皇家騎士團
PLAYER_GROUP_ORDER: list[str] = [
    "共通",
    "劍士共通", "英雄", "聖騎士", "黑騎士",
    "法師共通", "火毒", "冰雷", "主教",
    "弓箭手共通", "箭神", "神射手",
    "盜賊共通", "夜使者", "暗影神偷",
    "拳霸", "槍神",
    "皇家共通", "聖魂劍士", "烈焰巫師", "破風使者", "暗夜行者", "閃雷悍將",
]

# 預設永遠展開的玩家分組（缺鍵時）
_ALWAYS_EXPANDED_PLAYER_GROUPS = frozenset({"共通"})

# 職業範本：groups = 展開的分組；buffs = 預設常駐 + 提前提示的技能 id
JOB_TEMPLATES: dict[str, dict[str, list[str]]] = {
    "英雄": {
        "groups": ["共通", "劍士共通", "英雄"],
        "buffs": ["mapleWarrior", "rage", "英雄-鬥氣爆發"],
    },
    "聖騎士": {
        "groups": ["共通", "劍士共通", "聖騎士"],
        "buffs": ["mapleWarrior", "聖騎士-聖騎士防禦"],
    },
    "黑騎士": {
        "groups": ["共通", "劍士共通", "黑騎士"],
        "buffs": ["mapleWarrior", "holyFire"],
    },
    "大魔導士（火、毒）": {
        "groups": ["共通", "法師共通", "火毒"],
        "buffs": ["mapleWarrior", "精神強化", "魔力無限"],
    },
    "大魔導士（冰、雷）": {
        "groups": ["共通", "法師共通", "冰雷"],
        "buffs": ["mapleWarrior", "精神強化", "魔力無限"],
    },
    "主教": {
        "groups": ["共通", "法師共通", "主教"],
        "buffs": ["mapleWarrior", "holySymbol", "魔力無限"],
    },
    "箭神": {
        "groups": ["共通", "弓箭手共通", "箭神"],
        "buffs": ["mapleWarrior", "sharpEyes", "concentrate", "phoenix"],
    },
    "神射手": {
        "groups": ["共通", "弓箭手共通", "神射手"],
        "buffs": ["mapleWarrior", "sharpEyes", "silverHawk"],
    },
    "夜使者": {
        "groups": ["共通", "盜賊共通", "夜使者"],
        "buffs": ["mapleWarrior", "booster", "盜賊-忍影瞬殺"],
    },
    "暗影神偷": {
        "groups": ["共通", "盜賊共通", "暗影神偷"],
        "buffs": ["mapleWarrior", "booster", "盜賊-忍影瞬殺"],
    },
    "拳霸": {
        "groups": ["共通", "拳霸"],
        "buffs": ["mapleWarrior", "finalAttackS"],
    },
    "槍神": {
        "groups": ["共通", "槍神"],
        "buffs": ["mapleWarrior"],
    },
    "聖魂劍士": {
        "groups": ["共通", "皇家共通", "聖魂劍士"],
        "buffs": ["皇家-西格諾斯騎士", "聖魂劍士-快速之劍",
                  "聖魂劍士-靈魂鬥氣", "聖魂劍士-魂之劍"],
    },
    "烈焰巫師": {
        "groups": ["共通", "皇家共通", "烈焰巫師"],
        "buffs": ["皇家-西格諾斯騎士", "烈焰巫師-極速詠唱",
                  "烈焰巫師-自然力重置", "烈焰巫師-魔力激發"],
    },
    "破風使者": {
        "groups": ["共通", "皇家共通", "破風使者"],
        "buffs": ["皇家-西格諾斯騎士", "破風使者-快速之箭",
                  "破風使者-無形之箭", "破風使者-風之祈禱"],
    },
    "暗夜行者": {
        "groups": ["共通", "皇家共通", "暗夜行者"],
        "buffs": ["皇家-西格諾斯騎士", "暗夜行者-極速暗殺", "暗夜行者-速度激發"],
    },
    "閃雷悍將": {
        "groups": ["共通", "皇家共通", "閃雷悍將"],
        "buffs": ["皇家-西格諾斯騎士", "閃雷悍將-雷鳴", "閃雷悍將-閃光擊"],
    },
}


def collapse_key(category: str, subcategory: str) -> str:
    """折疊狀態的 key：'<category>:<subcategory>'"""
    return f"{category}:{subcategory}"


def sort_sections(category: str,
                  sections: list[tuple[str, list[str]]]) -> list[tuple[str, list[str]]]:
    """依職業順序排序分組（僅 player；其他分類原樣回傳）

    未列在 PLAYER_GROUP_ORDER 的分組接在已知分組之後，維持原本（config.json 首次出現）順序；
    空分組不回傳。

    Args:
        category: 'player' / 'boss' / 'item'
        sections: [(subcategory, [skill_id, ...])]，config.json 首次出現順序

    Returns:
        排序後的新 list
    """
    non_empty = [(sub, ids) for sub, ids in sections if ids]
    if category != "player":
        return non_empty
    rank = {name: i for i, name in enumerate(PLAYER_GROUP_ORDER)}
    unknown_base = len(PLAYER_GROUP_ORDER)
    indexed = [
        (rank.get(sub, unknown_base + pos), sub, ids)
        for pos, (sub, ids) in enumerate(non_empty)
    ]
    indexed.sort(key=lambda t: t[0])
    return [(sub, ids) for _, sub, ids in indexed]


def _reorder(items: list[str], custom: list[str] | None) -> list[str]:
    """依自訂順序排列 items

    custom 內存在於 items 的依 custom 順序在前；不在 custom 的（例如新版新增的技能／分組）
    依原本順序接在後面；custom 內已不存在的 id 忽略。
    """
    if not custom:
        return list(items)
    present = set(items)
    head: list[str] = []
    seen: set[str] = set()
    for x in custom:
        if x in present and x not in seen:
            head.append(x)
            seen.add(x)
    return head + [x for x in items if x not in seen]


def apply_custom_order(category: str,
                       sections: list[tuple[str, list[str]]],
                       group_order: dict | None,
                       skill_order: dict | None) -> list[tuple[str, list[str]]]:
    """把使用者拖曳排序套到分組／卡片上

    Args:
        category:    分類 key
        sections:    sort_sections 排好的預設順序
        group_order: profile 的 group_order（{category: [subcategory, ...]}，可為 None）
        skill_order: profile 的 skill_order（{collapse_key: [skill_id, ...]}，可為 None）

    Returns:
        套用後的新 list（輸入不變）
    """
    group_order = group_order if isinstance(group_order, dict) else {}
    skill_order = skill_order if isinstance(skill_order, dict) else {}
    by_name = dict(sections)
    names = _reorder([sub for sub, _ in sections], group_order.get(category))
    return [
        (sub, _reorder(list(by_name[sub]), skill_order.get(collapse_key(category, sub))))
        for sub in names
    ]


def move_before(items: list[str], item: str, before: str | None) -> list[str]:
    """把 item 移到 before 前面（before=None → 移到最後）

    item 不在 items、或 before 就是 item 自己時原樣回傳；before 不在 items 時視同移到最後。
    """
    if item not in items or before == item:
        return list(items)
    rest = [x for x in items if x != item]
    if before is None or before not in rest:
        return rest + [item]
    i = rest.index(before)
    return rest[:i] + [item] + rest[i:]


def is_group_collapsed(category: str, subcategory: str,
                       collapsed_map: dict | None, group_has_state: bool) -> bool:
    """解析分組是否折疊

    profile 有明確值（且為 bool）時直接採用；否則套預設規則：
    非 player 展開、player「共通」展開、該分組有已設定技能（快捷鍵 / 常駐 / 循環）展開，
    其餘玩家分組折疊。

    Args:
        category:        分類 key
        subcategory:     分組名稱
        collapsed_map:   profile 的 collapsed_groups（可為 None）
        group_has_state: 該分組內是否有任一技能已設快捷鍵 / 常駐 / 循環

    Returns:
        True = 折疊
    """
    if isinstance(collapsed_map, dict):
        explicit = collapsed_map.get(collapse_key(category, subcategory))
        if isinstance(explicit, bool):
            return explicit
    if category != "player":
        return False
    if subcategory in _ALWAYS_EXPANDED_PLAYER_GROUPS:
        return False
    return not group_has_state


def build_template_overrides(template_name: str,
                             all_player_groups: list[str]) -> dict:
    """產生職業範本要寫進新 profile 的覆寫值

    Args:
        template_name:     JOB_TEMPLATES 的 key
        all_player_groups: 目前所有玩家分組名稱

    Returns:
        {"collapsed_groups": {key: bool}, "permanent_on": [skill_id, ...]}

    Raises:
        KeyError: 範本名稱不存在
    """
    template = JOB_TEMPLATES[template_name]
    expanded = set(template["groups"])
    collapsed = {
        collapse_key("player", sub): sub not in expanded
        for sub in all_player_groups
    }
    return {
        "collapsed_groups": collapsed,
        "permanent_on": list(template["buffs"]),
    }
