"""練等地圖 → 怪物 → 掉落道具（收入側「物品取得」用）。零 Qt 依賴。

用途：練功收支頁的「物品取得」收入區提供「選擇練等地圖」下拉，選取即把該圖的掉落道具
帶成多列，省去逐項手打；帶出後每列（名稱／數量／單價）皆可編輯。每列並顯示道具圖示。

══════════════════════════════════════════════════════════════
資料來源與性質
══════════════════════════════════════════════════════════════
- 地圖／怪物／掉落／道具 id 一律來自 `training_maps_data.py`，由
  `scripts/gen_training_maps.py` 從 Artale 掉落查詢工具
  a2983456456/artale-drop 產生。要更新資料就重跑那支腳本，不要手改資料檔。
- 道具圖示：`images/item_icons/<item_id>.png`（item_id 為 0 表來源無對應，無圖示）。
  怪物圖示：`images/mob_icons/` 底下，檔名直接由 `mobs_for()` 的 `icon` 給 ——
  上游對新怪常還沒補 mob id，所以那些是以中文名當檔名，UI 不要自己用 id 組路徑。
- `map_names()` 預設只回 featured 地圖（Lv70+ 且非王圖／隱藏圖），避免下拉塞進
  數百張低等圖；要完整清單傳 `featured_only=False`。
- 單價：每筆帶 **NPC 收購價**（遊戲資料內建定值，隨道具表一起產生），選地圖時
  自動帶入，同一道具跨地圖自然同價。查不到價的留 0（GMS v83 沒有的任務用雜物）。
- 已濾除（在產生階段）：裝備、藥水／食物、箭矢／子彈／投擲星、技能書、催化劑、
  楓幣（楓幣由頁面的「撿取楓幣」欄位處理）。
- 組大小：卷軸（消耗品）一組 3000，其餘 ETC 類一組 9900，見 stack_size_of()。
- 排序：雜物 → 材料 → 母礦 → 卷軸，同類別再照 item_id
  （來源無掉落率，類別順序當常見→稀有的代理）。

> 這裡的單價是 **NPC 收購價**，不是玩家市場行情。兩者差很多：卷軸一律 1 元，
> 但玩家市場能賣到幾十萬。Artale 拍賣關閉後市場價已無可程式化來源，想記市場價
> 要靠使用者自己改單價 —— 改過就會寫進 config_user.json 的 `item_prices`，
> 之後一律優先於這裡的 NPC 價（見 ConfigManager.get_item_prices）。
"""

from __future__ import annotations

from src.domain.training_maps_data import CATEGORY_ORDER, ITEMS, MAPS, MOBS

__all__ = [
    "CATEGORY_ORDER",
    "map_names", "map_level", "map_region", "regions",
    "mobs_for", "drops_for", "drops_for_mob",
    "item_id_of", "category_of", "stack_size_of", "npc_price_of",
    "typical_damage_at", "damage_at_map",
]

# 堆疊上限：消耗品一組 3000，其餘（ETC：雜物／材料／母礦）一組 9900。
# 這份資料裡留下來的消耗品只有卷軸（其他 2xxxxxx 在產生階段就濾掉了），
# 所以對照表只需要列卷軸；drops_for() 會把它填進每列的 stack_size，
# 使用者仍可在該列的下拉自行改掉（改過的值在重建時保留）。
_STACK_SIZE_BY_CATEGORY: dict[str, int] = {"卷軸": 3000}
DEFAULT_STACK_SIZE = 9900


def typical_damage_at(level: int, *, window: int = 5) -> int:
    """該等級附近的怪物，一下打掉多少血（物理攻擊力中位數）

    藥水挑選器拿這個判斷「哪些藥水在這個等級根本用不上」—— 蘋果回 30 點，
    Lv70 的怪一下就打掉好幾百，CP 值再高也沒人會吃。

    取中位數而非平均：同等級帶裡偶爾混到王或特殊怪，平均會被拉歪。
    等級帶內樣本不足就逐步放寬，真的湊不到（資料缺損）回 0 ＝ 無法判斷，
    呼叫端應視為「不過濾」而不是「全部濾掉」。

    Args:
        level: 練功等級
        window: 等級帶半徑，樣本不足時會自動放寬

    Returns:
        一擊傷害中位數；無資料回 0
    """
    if level <= 0:
        return 0
    samples: list[int] = []
    span = max(1, window)
    while span <= 30:
        samples = [e["damage"] for e in MOBS.values()
                   if e.get("damage") and abs(e["level"] - level) <= span]
        if len(samples) >= 3:
            break
        span += 5
    if not samples:
        return 0
    samples.sort()
    mid = len(samples) // 2
    if len(samples) % 2:
        return samples[mid]
    return (samples[mid - 1] + samples[mid]) // 2


def damage_at_map(map_name: str) -> int:
    """這張圖的怪一下打掉多少血（該圖怪物攻擊力中位數）；無資料回 0"""
    entry = MAPS.get(map_name)
    if not entry:
        return 0
    values = sorted(MOBS[m]["damage"] for m in entry["mobs"]
                    if m in MOBS and MOBS[m].get("damage"))
    if not values:
        return 0
    mid = len(values) // 2
    if len(values) % 2:
        return values[mid]
    return (values[mid - 1] + values[mid]) // 2


def npc_price_of(item_name: str) -> int:
    """該道具的 NPC 收購價；查不到或來源無價回 0

    Args:
        item_name: 道具名

    Returns:
        NPC 收購價（遊戲資料定值，非市場行情）
    """
    return ITEMS.get(item_name, (0, "", 0))[2]


def stack_size_of(category: str) -> int:
    """該類別道具的單組堆疊上限

    Args:
        category: CATEGORY_ORDER 其中之一

    Returns:
        組大小（卷軸 3000，其餘 9900）
    """
    return _STACK_SIZE_BY_CATEGORY.get(category, DEFAULT_STACK_SIZE)


# 道具在資料檔裡的順序已經是「類別 → item_id」，直接拿索引當排序鍵
_ITEM_ORDER: dict[str, int] = {name: i for i, name in enumerate(ITEMS)}


def _row(item_name: str, mobs: list[str] | None = None) -> dict:
    """單一掉落道具列（item row 形狀）

    Args:
        item_name: 道具名
        mobs: 這張圖裡會掉這樣東西的怪物名（供 UI 顯示「哪隻怪掉的」）

    Returns:
        name / item_id / category / qty / stack_size / unit_price / mobs
    """
    item_id, category, npc_price = ITEMS.get(
        item_name, (0, CATEGORY_ORDER[0], 0))
    return {
        "name": item_name,
        "item_id": item_id,
        "category": category,
        "qty": 0,
        "stack_size": stack_size_of(category),
        "unit_price": npc_price,
        "mobs": mobs or [],
    }


def map_names(*, featured_only: bool = True, min_level: int = 0,
              region: str | None = None) -> list[str]:
    """地圖名清單，依等級（再依名稱）排序，供下拉填充。

    Args:
        featured_only: 只回預設清單（Lv70+ 且非王圖／隱藏圖）。完整清單傳 False
        min_level: 只回代表等級 >= 此值的地圖
        region: 只回該區域的地圖（區域名見 regions()）
    """
    picked = [
        name for name, entry in MAPS.items()
        if (entry["featured"] or not featured_only)
        and entry["level"] >= min_level
        and (region is None or entry["region"] == region)
    ]
    return sorted(picked, key=lambda m: (MAPS[m]["level"], m))


def regions(*, featured_only: bool = True) -> list[str]:
    """所有區域名，依名稱排序（供區域篩選）。"""
    return sorted({entry["region"] for entry in MAPS.values()
                   if entry["featured"] or not featured_only})


def map_level(name: str) -> int:
    """該地圖的代表等級（最高怪等）；地圖不存在回 0。"""
    entry = MAPS.get(name)
    return int(entry["level"]) if entry else 0


def map_region(name: str) -> str:
    """該地圖所屬區域；地圖不存在回空字串。"""
    entry = MAPS.get(name)
    return entry["region"] if entry else ""


def mobs_for(map_name: str) -> list[dict]:
    """指定地圖的出沒怪物，依等級排序；地圖不存在回空 list。

    Returns:
        [{name, level, exp, icon}, ...]。icon 是 images/mob_icons/ 底下的檔名，
        UI 直接接上去載圖；空字串表來源無圖，需顯示為無圖示
    """
    entry = MAPS.get(map_name)
    if not entry:
        return []
    out = []
    for mob_name in entry["mobs"]:
        mob = MOBS.get(mob_name)
        if not mob:
            continue
        out.append({"name": mob_name, "level": mob["level"],
                    "exp": mob["exp"], "icon": mob["icon"]})
    return sorted(out, key=lambda m: (m["level"], m["name"]))


def drops_for(map_name: str) -> list[dict]:
    """指定地圖所有怪的掉落道具列（去重、依類別→item_id 排序）。

    地圖不存在回空 list。每列的 `mobs` 記這張圖裡哪些怪會掉，供 UI 顯示來源。
    """
    entry = MAPS.get(map_name)
    if not entry:
        return []
    sources: dict[str, list[str]] = {}
    for mob_name in entry["mobs"]:
        mob = MOBS.get(mob_name)
        if not mob:
            continue
        for item_name in mob["drops"]:
            sources.setdefault(item_name, []).append(mob_name)
    ordered = sorted(sources, key=lambda n: _ITEM_ORDER.get(n, len(_ITEM_ORDER)))
    return [_row(name, sources[name]) for name in ordered]


def drops_for_mob(mob_name: str) -> list[dict]:
    """單一怪物的掉落道具列（依類別→item_id 排序）；怪物不存在回空 list。"""
    mob = MOBS.get(mob_name)
    if not mob:
        return []
    ordered = sorted(mob["drops"],
                     key=lambda n: _ITEM_ORDER.get(n, len(_ITEM_ORDER)))
    return [_row(name, [mob_name]) for name in ordered]


def item_id_of(item_name: str) -> int:
    """道具名 → item_id；查不到回 0（UI 以此判定有無圖示）。"""
    return ITEMS.get(item_name, (0, "", 0))[0]


def category_of(item_name: str) -> str:
    """道具名 → 類別（CATEGORY_ORDER 之一）；查不到回第一個類別。"""
    return ITEMS.get(item_name, (0, CATEGORY_ORDER[0], 0))[1]
