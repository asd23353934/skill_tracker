"""產生 src/domain/potions_data.py + images/potion_icons/

    python scripts/gen_potions.py            # 產生資料檔與圖示
    python scripts/gen_potions.py --dry-run  # 只印摘要

══════════════════════════════════════════════════════════════
資料從哪裡來
══════════════════════════════════════════════════════════════
**名稱、補量、售價一律以 `CATALOG_*` 為準** —— 那是巴哈 Artale 板的藥水店
價格整理表（見 GUIDE_URL），作者逐間店抄下來的遊戲實際售價。這份表是權威，
不要再從遊戲資料推算價格。

曾經用過「WZ 價 × 2」推售價，多數品項成立但不是全部 —— 鹽味拉麵 WZ 225，
推出來 450，店裡實際賣 550。差這一截足以讓 CP 值排名失真，所以推算法廢掉了。

同一款在不同店價格不同（防衛本部／玩具城那幾間便宜約 5%），`CATALOG_*`
記的是**最便宜的那個價**，也就是整理表每一款的第一列。

maplestory.io 只用來拿兩樣東西：
- 圖示（`metaInfo.iconRaw` 是 base64，不必另外發請求）
- 補量對照 —— 跟表上對不上就印警告，讓人回去檢查是抄錯還是對錯 id

名稱也以整理表為準。artale-drop 對古代神社那幾款的中文翻譯跟遊戲內不一樣
（把「鹽味拉麵」叫成「海鮮粥」、「拉麵」叫成「排骨麵」、「糰子」叫成
「花枝丸」），拿英文名一對就知道是同一個東西，所以用整理表的名字。

══════════════════════════════════════════════════════════════
只收補血補魔的
══════════════════════════════════════════════════════════════
整理表的原則是「僅收錄補血補魔用的補品」，這裡照辦。增益食物（章魚燒加物攻）、
治療藥（解毒劑）、變身祕藥都不收 —— 它們不在表上。

唯二的例外是特殊藥水與超級藥水：NPC 不賣，價格只能看玩家市場，所以不在
整理表裡，但它們是實際會用的回復藥，留著並標 `market=True` 表示價格會過時。

══════════════════════════════════════════════════════════════
CP 值
══════════════════════════════════════════════════════════════
補量 ÷ 售價（每 1 元回多少點），在 `src/domain/potions.py` 現算，不存進
資料檔：售價會被使用者改，CP 得跟著動。百分比回復（hp_pct/mp_pct）看角色
最大值，沒有固定 CP。
"""

from __future__ import annotations

import argparse
import base64
import json
import sys
import time
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_PY = ROOT / "src" / "domain" / "potions_data.py"
ICON_DIR = ROOT / "images" / "potion_icons"

REGION, VERSION = "GMS", "83"
ITEM_API = f"https://maplestory.io/api/{REGION}/{VERSION}/item/{{item_id}}"
USER_AGENT = "skill-tracker-gen"
DELAY = 0.04

GUIDE_URL = "https://forum.gamer.com.tw/C.php?bsn=79354&snA=1254"

KIND_HP, KIND_MP, KIND_BOTH = "hp", "mp", "both"

# ── 權威資料表 ─────────────────────────────────────────────
#
# (名稱, item_id, HP 補量, MP 補量, 售價)
#
# 售價取整理表每一款的最低價。補量欄與遊戲資料對照過，對不上會在產生時印警告。
#
# 古代神社那幾款的 id 是靠英文名對出來的，不是靠中文名：
#   鹽味拉麵 2022020 = "Kinoko Ramen(salt)"（artale-drop 叫它海鮮粥）
#   拉麵     2022017 = "Ramen"（artale-drop 叫它排骨麵）
#   糰子     2022014 = "Dango"（artale-drop 叫它花枝丸）
#   三色糰子 2022023 / 魚板(串) 2022021 / 魚板(盤) 2022022

CATALOG_HP: list[tuple[str, int, int, int, int]] = [
    ("蘋果",       2010000,   30, 0,    28),
    ("紅色藥水",   2000000,   50, 0,    47),
    ("雞蛋",       2010002,   50, 0,    47),
    ("烤肉",       2010001,  100, 0,   106),
    ("橘色藥水",   2000001,  150, 0,   152),
    ("炸雞",       2020001,  200, 0,   209),
    ("白色藥水",   2000002,  300, 0,   304),
    ("大熱狗",     2020005,  300, 0,   304),
    ("披薩",       2020003,  400, 0,   427),
    ("漢堡",       2020004,  400, 0,   427),
    ("熱狗堡",     2020006,  500, 0,   503),
    ("鹽味拉麵",   2022020,  500, 0,   550),
    ("喇沙",       2022203,  800, 0,   800),
    ("豚骨拉麵",   2022019,  800, 0,   850),
    ("烤鰻魚",     2022003, 1000, 0,  1045),
    ("拉麵",       2022017, 1000, 0,  1100),
    ("檳城蝦麵",   2022204, 1200, 0,  1200),
    ("中華拉麵",   2022018, 1500, 0,  1600),
    ("胡蘿蔔蛋糕", 2022205, 1800, 0,  1800),
    ("棒冰棒",     2001001, 2000, 0,  2185),
    ("雞腿飯",     2022206, 2200, 0,  2200),
    ("沙嗲",       2022207, 2600, 0,  2600),
    ("乳酪",       2020012, 4000, 0,  4500),
    ("馴鹿奶",     2020013, 5000, 0,  5600),
]

CATALOG_MP: list[tuple[str, int, int, int, int]] = [
    ("柳橙",       2010003, 0,   50,    95),
    ("藍色藥水",   2000003, 0,  100,   190),
    ("檸檬",       2010004, 0,  150,   294),
    ("沙拉",       2020000, 0,  200,   420),
    ("魚板(串)",   2022021, 0,  250,   550),
    ("活力藥水",   2000006, 0,  300,   589),
    ("芭樂",       2022208, 0,  500,  1000),
    ("魚板(盤)",   2022022, 0,  500,  1300),
    ("礦泉水",     2022000, 0,  800,  1567),
    ("紅毛丹",     2022209, 0,  800,  1600),
    ("火龍果",     2022210, 0, 1600,  3200),
    ("紅豆刨冰",   2001002, 0, 2000,  3800),
    ("榴槤",       2022211, 0, 3200,  6400),
    ("清晨之露",   2020014, 0, 4000,  7695),
    ("黃昏之露",   2020015, 0, 5000,  9690),
]

CATALOG_BOTH: list[tuple[str, int, int, int, int]] = [
    ("蛋糕",       2020002,  100,  100,   304),
    ("糰子",       2022014,  200,  200,   650),
    ("三色糰子",   2022023,  400,  400,  1350),
    ("巧克力",     2020028, 1000, 1000,  2850),
    ("西瓜",       2001000, 1000, 1000,  3034),
    ("櫻桃派",     2022190, 2000, 2000,  3000),
]

# NPC 不賣、只能看玩家市場的回復藥。不在整理表上，但實際會用，所以留著
# 並標 market=True —— 它們的價格會隨行情過時。
# (名稱, item_id, HP%, MP%, 市場參考價)
MARKET_POTIONS: list[tuple[str, int, int, int, int]] = [
    ("特殊藥水", 2000004,  50,  50, 24000),
    ("超級藥水", 2000005, 100, 100, 35000),
]

# 櫻桃派除了補血還附帶 8 分鐘 +2 攻，整理表有特別註明。記在備註裡就好 ——
# 它仍然是補品，不是增益食物。
NOTES: dict[str, str] = {
    "櫻桃派": "附帶 8 分鐘內 +2 攻",
}


def _fetch(url: str, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _meta(item_id: int, name: str, warnings: list[str]) -> dict | None:
    """取 maplestory.io 的 metaInfo；取不到不是致命錯（只影響圖示與對照）"""
    try:
        data = json.loads(
            _fetch(ITEM_API.format(item_id=item_id)).decode("utf-8"))
        return data.get("metaInfo") or {}
    except Exception:
        warnings.append(f"{name}({item_id}) 查不到遊戲資料，略過圖示與補量對照")
        return None
    finally:
        time.sleep(DELAY)


def _collect_icon(meta: dict | None, item_id: int, icons: dict[int, bytes]):
    raw = (meta or {}).get("iconRaw")
    if not raw:
        return
    try:
        icons[item_id] = base64.b64decode(raw)
    except Exception:
        pass


def build() -> tuple[dict[str, dict], dict[int, bytes], list[str]]:
    """把整理表組成資料，順便向 maplestory.io 要圖示並對照補量

    Returns:
        (藥水資料, {item_id: PNG bytes}, 要人回頭檢查的警告)
    """
    potions: dict[str, dict] = {}
    icons: dict[int, bytes] = {}
    warnings: list[str] = []

    rows = ([(r, KIND_HP) for r in CATALOG_HP]
            + [(r, KIND_MP) for r in CATALOG_MP]
            + [(r, KIND_BOTH) for r in CATALOG_BOTH])
    total = len(rows) + len(MARKET_POTIONS)
    print(f"整理表共 {total} 款，逐筆取圖示並對照補量")

    for n, ((name, item_id, hp, mp, price), kind) in enumerate(rows, 1):
        meta = _meta(item_id, name, warnings)
        if meta is not None:
            spec = meta.get("consumeSpec") or {}
            got = (int(spec.get("hp") or 0), int(spec.get("mp") or 0))
            if got != (hp, mp):
                warnings.append(
                    f"{name}({item_id}) 補量對不上："
                    f"表上 HP{hp}/MP{mp}，遊戲資料 HP{got[0]}/MP{got[1]}")
        potions[name] = {
            "id": item_id,
            "price": price,
            "wz_price": int((meta or {}).get("price") or 0),
            "market": False,
            "trade_block": bool((meta or {}).get("tradeBlock")),
            "hp": hp, "mp": mp, "hp_pct": 0, "mp_pct": 0,
            "note": NOTES.get(name, ""),
            "kind": kind,
        }
        _collect_icon(meta, item_id, icons)
        if n % 15 == 0:
            print(f"  {n}/{total}")

    for name, item_id, hp_pct, mp_pct, price in MARKET_POTIONS:
        meta = _meta(item_id, name, warnings)
        potions[name] = {
            "id": item_id,
            "price": price,
            "wz_price": int((meta or {}).get("price") or 0),
            "market": True,
            "trade_block": bool((meta or {}).get("tradeBlock")),
            "hp": 0, "mp": 0, "hp_pct": hp_pct, "mp_pct": mp_pct,
            "note": NOTES.get(name, ""),
            "kind": (KIND_BOTH if hp_pct and mp_pct
                     else KIND_HP if hp_pct else KIND_MP),
        }
        _collect_icon(meta, item_id, icons)

    return potions, icons, warnings


def write_icons(icons: dict[int, bytes], force: bool = False) -> tuple[int, int]:
    """寫出圖示；已存在的預設跳過"""
    ICON_DIR.mkdir(parents=True, exist_ok=True)
    written = skipped = 0
    for item_id, blob in icons.items():
        path = ICON_DIR / f"{item_id}.png"
        if path.exists() and not force:
            skipped += 1
            continue
        path.write_bytes(blob)
        written += 1
    return written, skipped


def prune_icons(potions: dict[str, dict]) -> int:
    """刪掉不在清單內的舊圖示

    留著不只是佔空間 —— 它們會跟著打包進 ZIP，而且靠自動更新升級的使用者
    永遠清不掉（update_launcher.ps1 只覆寫不刪檔，見 docs/RELEASE.md）。
    """
    if not ICON_DIR.exists():
        return 0
    keep = {f"{p['id']}.png" for p in potions.values()}
    removed = 0
    for path in ICON_DIR.glob("*.png"):
        if path.name not in keep:
            path.unlink()
            removed += 1
    return removed


_HEADER = '''"""藥水／食物資料 —— 由 scripts/gen_potions.py 產生，請勿手改。

名稱／補量／售價來自巴哈 Artale 板的藥水店價格整理表：
{guide}
圖示與補量對照取自 maplestory.io {region} v{version}。
產生日期：{today}

收錄 {n} 款（HP {n_hp}／MP {n_mp}／複合 {n_both}），**只收補血補魔的補品**
—— 增益食物、治療藥、變身祕藥都不在整理表上，所以不收。

price 是**藥水店實際售價**，取整理表裡最便宜那間店的價（防衛本部／玩具城
那幾間比其餘地圖便宜約 5%）。wz_price 是遊戲資料的基準價，只留著當對照，
**不要拿它推算售價** —— 推算會失準（鹽味拉麵 WZ 225，店裡賣 550）。
market=True 表 NPC 不賣、價格取自玩家市場（會過時），trade_block=True 表不可交易。
hp/mp 為固定補量，hp_pct/mp_pct 為百分比回復（看角色最大值，無固定 CP）。
圖示在 images/potion_icons/<id>.png。
"""

GUIDE_URL = {guide!r}

KIND_HP = "hp"
KIND_MP = "mp"
KIND_BOTH = "both"

# 道具名 → 資料
POTIONS: dict[str, dict] = {{
'''


def render(potions: dict[str, dict]) -> str:
    kinds = (KIND_HP, KIND_MP, KIND_BOTH)
    counts = {k: sum(1 for p in potions.values() if p["kind"] == k)
              for k in kinds}
    out = [_HEADER.format(
        guide=GUIDE_URL, region=REGION, version=VERSION,
        today=date.today().isoformat(), n=len(potions),
        n_hp=counts[KIND_HP], n_mp=counts[KIND_MP], n_both=counts[KIND_BOTH])]

    def sort_key(name: str) -> tuple:
        p = potions[name]
        # 同分類內照補量由小到大 —— 整理表就是這個順序，對照起來方便
        return (kinds.index(p["kind"]), p["hp"] + p["mp"],
                p["hp_pct"] + p["mp_pct"], p["id"])

    for name in sorted(potions, key=sort_key):
        p = potions[name]
        out.append(
            f"    {name!r}: {{'id': {p['id']}, 'price': {p['price']},"
            f" 'wz_price': {p['wz_price']}, 'market': {p['market']},"
            f" 'trade_block': {p['trade_block']},"
            f" 'hp': {p['hp']}, 'mp': {p['mp']},"
            f" 'hp_pct': {p['hp_pct']}, 'mp_pct': {p['mp_pct']},"
            f" 'note': {p['note']!r}, 'kind': {p['kind']!r}}},\n")
    out.append("}\n")
    return "".join(out)


def summarize(potions: dict[str, dict]):
    kinds = (KIND_HP, KIND_MP, KIND_BOTH)
    counts = {k: sum(1 for p in potions.values() if p["kind"] == k)
              for k in kinds}
    print(f"  HP {counts[KIND_HP]}／MP {counts[KIND_MP]}"
          f"／複合 {counts[KIND_BOTH]}　共 {len(potions)} 款")

    flat = [(n, p) for n, p in potions.items()
            if p["price"] > 0 and (p["hp"] or p["mp"]) and not p["market"]]
    if not flat:
        return

    def cp(item):
        _, p = item
        return (p["hp"] + p["mp"]) / p["price"]

    flat.sort(key=cp, reverse=True)
    print("  CP 最高：" + "、".join(f"{n}({cp((n, p)):.3f})"
                                  for n, p in flat[:5]))
    print("  CP 最低：" + "、".join(f"{n}({cp((n, p)):.3f})"
                                  for n, p in flat[-5:]))


def parse_args():
    parser = argparse.ArgumentParser(description="產生藥水資料與圖示")
    parser.add_argument("--dry-run", action="store_true", help="只印摘要，不寫檔")
    parser.add_argument("--force-icons", action="store_true",
                        help="已存在的圖示也重新寫一次")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    potions, icons, warnings = build()
    summarize(potions)

    if warnings:
        print(f"\n[要注意] {len(warnings)} 筆：")
        for line in warnings:
            print(f"  {line}")

    if args.dry_run:
        print("\n--dry-run：不寫檔")
        return 0

    OUT_PY.write_text(render(potions), encoding="utf-8")
    print(f"\n寫出 {OUT_PY.relative_to(ROOT)}"
          f"（{OUT_PY.stat().st_size // 1024} KB）")

    written, skipped = write_icons(icons, force=args.force_icons)
    removed = prune_icons(potions)
    print(f"圖示：新增 {written}、已存在跳過 {skipped}、"
          f"清掉不在清單內的 {removed}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
