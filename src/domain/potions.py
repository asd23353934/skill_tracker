"""藥水／食物查詢與 CP 值計算（練功收支頁的支出側用）。零 Qt 依賴。

══════════════════════════════════════════════════════════════
資料來源與性質
══════════════════════════════════════════════════════════════
- 名稱／回復量／價格／圖示一律來自 `potions_data.py`，由 `scripts/gen_potions.py`
  產生。要更新就重跑那支腳本，不要手改資料檔。
- 圖示：`images/potion_icons/<id>.png`。
- `price` 是**藥水店實際售價**，抄自巴哈 Artale 板的價格整理表（`GUIDE_URL`）。
  同一款在不同店價格不同，記的是最便宜那間（防衛本部／玩具城那幾間便宜約 5%）。
  `market=True` 表 NPC 不賣、價格取自玩家市場，會過時（只有超級／特殊藥水）。
- `wz_price` 是遊戲資料的基準價，只留著當對照 —— **不要拿它推算售價**，
  會失準（鹽味拉麵 WZ 225，店裡賣 550）。
- 分類 `kind`：`hp`（只補 HP）／`mp`（只補 MP）／`both`（兩者都補）。

══════════════════════════════════════════════════════════════
CP 值
══════════════════════════════════════════════════════════════
CP 值 ＝ **每 1 元回復多少點**（回復量 ÷ 售價），越高越划算。

複合藥水取 HP＋MP 的總回復量 —— 兩種資源對玩家的價值不同（MP 通常比較不缺），
所以複合跟純 HP／純 MP 擺在一起比並不公平，`ranked()` 預設分開排。

**百分比回復**（hp_pct / mp_pct，例如超級藥水回 100%）沒有固定 CP 值：
實際回多少看角色最大 HP/MP。這類 `cp_value()` 回 None，排名時排除，
不要給它們硬算一個會騙人的數字。

價格可以被使用者改（收支頁改完會記住），所以 CP 一律現算，不存進資料檔；
`prices` 參數可帶使用者的實際價覆蓋資料檔的預設值。

**CP 值不給結論**：這裡只算數字，不挑「最划算的是哪瓶」。蘋果每元回復的點數
很漂亮，但回 30 點，在 Lv70 的圖一下被打掉好幾百 —— CP 高跟用得上是兩回事。
要篩掉用不上的請用 `usable_at()`，要排序請用 `by_recovery()`（練功看的是
一瓶補多少），CP 只當卡片上的參考欄位。

售價來自巴哈 Artale 板的藥水店價格整理表（`GUIDE_URL`），是遊戲裡抄下來的
定價，不會過時；取的是最便宜那間店的價。例外只有超級／特殊藥水：NPC 不賣，
價格只能看玩家市場，`is_estimated()` 為 True。

**只收補血補魔的補品** —— 整理表的原則就是如此。增益食物（章魚燒加物攻）、
治療藥（解毒劑）、變身祕藥都不在表上，所以不收。
"""

from __future__ import annotations

from src.domain.potions_data import (
    GUIDE_URL, KIND_BOTH, KIND_HP, KIND_MP, POTIONS,
)

__all__ = [
    "GUIDE_URL", "KIND_HP", "KIND_MP", "KIND_BOTH",
    "KIND_ORDER", "KIND_LABELS",
    "names", "info", "exists", "price_of", "recovery_of", "total_recovery",
    "is_percent", "is_estimated", "cp_value", "ranked",
    "usable_at", "by_recovery", "note_of",
]

KIND_ORDER: tuple[str, ...] = (KIND_HP, KIND_MP, KIND_BOTH)
KIND_LABELS: dict[str, str] = {
    KIND_HP: "HP 藥水",
    KIND_MP: "MP 藥水",
    KIND_BOTH: "複合藥水",
}

# 資料檔已照 kind → id 排好，拿索引當穩定排序鍵
_ORDER: dict[str, int] = {name: i for i, name in enumerate(POTIONS)}


def names(*, kind: str | None = None) -> list[str]:
    """藥水名清單

    Args:
        kind: 只要某一分類（KIND_HP / KIND_MP / KIND_BOTH）；None = 全部

    Returns:
        依分類、id 排好的藥水名
    """
    picked = [n for n, p in POTIONS.items()
              if kind is None or p["kind"] == kind]
    return sorted(picked, key=lambda n: _ORDER[n])


def info(name: str) -> dict | None:
    """單一藥水的完整資料；查無回 None"""
    entry = POTIONS.get(name)
    return dict(entry) if entry else None


def exists(name: str) -> bool:
    return name in POTIONS


def price_of(name: str) -> int:
    """資料檔裡的商店售價；查無回 0"""
    entry = POTIONS.get(name)
    return entry["price"] if entry else 0


def recovery_of(name: str) -> tuple[int, int]:
    """固定回復量 (HP, MP)；百分比回復的部分不算在內"""
    entry = POTIONS.get(name)
    if not entry:
        return (0, 0)
    return (entry["hp"], entry["mp"])


def is_percent(name: str) -> bool:
    """是否為百分比回復（這類沒有固定 CP 值）"""
    entry = POTIONS.get(name)
    return bool(entry and (entry["hp_pct"] or entry["mp_pct"]))


def note_of(name: str) -> str:
    """整理表上的備註，例如櫻桃派的「附帶 8 分鐘內 +2 攻」；沒有回空字串"""
    entry = POTIONS.get(name)
    return (entry or {}).get("note", "")


def total_recovery(name: str) -> int:
    """固定回復量合計（HP＋MP）；百分比回復的部分不算在內"""
    hp, mp = recovery_of(name)
    return hp + mp


def usable_at(name: str, damage: int) -> bool:
    """這款在「一下被打掉 damage 點」的場合用不用得上

    玩家不會因為蘋果便宜就吃蘋果 —— 回 30 點而一下被打掉 300 點的東西，
    CP 值再漂亮也只是在浪費按鍵。判準很簡單：**一瓶至少要補回一下的傷害**。

    百分比回復（超級藥水回 100%）永遠算可用，它的實際點數跟著角色上限走。
    damage ≤ 0 表示沒有傷害資料可判斷，這時一律回 True —— 寧可不過濾，
    也不要因為資料缺損把整個清單清空。

    Args:
        name: 藥水名
        damage: 該場合的一擊傷害（training_maps.typical_damage_at 等給）

    Returns:
        用不用得上
    """
    entry = POTIONS.get(name)
    if entry is None:
        return False
    if damage <= 0 or entry["hp_pct"] or entry["mp_pct"]:
        return True
    return max(entry["hp"], entry["mp"]) >= damage


def by_recovery(kind: str | None = None, *, damage: int = 0) -> list[str]:
    """依固定回復量由大到小排；百分比回復的排最前（實際點數通常最高）

    Args:
        kind: 只要某一分類
        damage: >0 時順便濾掉該場合用不上的（見 usable_at）

    Returns:
        藥水名
    """
    picked = [n for n in names(kind=kind)
              if damage <= 0 or usable_at(n, damage)]

    def key(name: str) -> tuple:
        # 百分比回復沒有固定點數，擺在最前面（回 60% 的血量遠大於任何固定值），
        # 組內再依百分比大小排 —— 超級藥水回 100% 該贏特殊藥水的 50%。
        entry = POTIONS[name]
        if is_percent(name):
            return (0, -max(entry["hp_pct"], entry["mp_pct"]), _ORDER[name])
        return (1, -total_recovery(name), _ORDER[name])

    return sorted(picked, key=key)


def is_estimated(name: str) -> bool:
    """售價會不會過時

    True 只出現在超級／特殊藥水 —— NPC 不賣，價格只能看玩家市場。
    其餘都是整理表抄來的藥水店定價，不會過時。
    """
    entry = POTIONS.get(name)
    return bool(entry and entry["market"])


def cp_value(name: str, price: int | None = None) -> float | None:
    """CP 值 ＝ 每 1 元回復的點數

    Args:
        name: 藥水名
        price: 實際售價；None 則用資料檔的預設售價。使用者在收支頁改過價時
               要把改過的值傳進來，否則排名會以過時的價去算。

    Returns:
        每元回復點數；百分比回復、查無資料、價格 ≤ 0 時回 None
    """
    entry = POTIONS.get(name)
    if entry is None or is_percent(name):
        return None
    effective = entry["price"] if price is None else price
    if effective <= 0:
        return None
    total = entry["hp"] + entry["mp"]
    if total <= 0:
        return None
    return total / effective


def ranked(kind: str | None = None, *,
           prices: dict[str, int] | None = None) -> list[tuple[str, float]]:
    """依 CP 值由高到低排名

    這是「照這個數字排會長怎樣」，不是推薦。真正該買哪瓶請看回復量與等級門檻
    （見模組 docstring）。

    Args:
        kind: 只排某一分類；None = 全部混排（複合與純 HP/MP 比較基準不同，
              要公平比較請指定分類）
        prices: {藥水名: 實際售價} 覆蓋資料檔預設價

    Returns:
        [(藥水名, CP 值)]，已排除百分比回復、不回復與無價的品項
    """
    prices = prices or {}
    rows = []
    for name in names(kind=kind):
        value = cp_value(name, prices.get(name))
        if value is not None:
            rows.append((name, value))
    rows.sort(key=lambda row: (-row[1], _ORDER[row[0]]))
    return rows
