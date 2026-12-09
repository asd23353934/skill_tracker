"""
產生練等地圖掉落資料 — src/domain/training_maps_data.py

資料來源：Artale 掉落查詢工具 a2983456456/artale-drop（GitHub，MIT 以外無授權標示，
使用時請保留出處）。一次下載整包 zipball（約 4.7 MB、單一請求），就地取出：

    map.json            怪物名 → 出沒地圖
    mob.json            怪物名 → [等級, HP, MP, 經驗, 物防, 魔防, 命中, 說明, "<id>.img.xml"]
    drop_data.json      怪物名 → 掉落物名
    item.json           item_id → 道具名
    map_exception.json  地圖／區域名校正表（INVALID = 未開放，其餘為正名）
    image/<中文名>.png  道具與怪物圖示

地圖／區域校正完全照上游 main.js 的規則實作（見 _normalize_maps），所以產出的地圖名
與線上查詢工具一致，使用者可以直接對照。

執行：
    python scripts/gen_training_maps.py              # 抓最新 + 寫資料 + 補圖示
    python scripts/gen_training_maps.py --no-icons    # 只更新資料，不動圖示
    python scripts/gen_training_maps.py --force-icons # 既有圖示也覆蓋
    python scripts/gen_training_maps.py --dry-run     # 只印摘要，不寫檔

產出的 .py 會被編進 exe 的 PYZ（不是 _internal/ 散檔），所以刪減資料不會在使用者
機器上留下孤兒檔；圖示是散檔，會留下（見 docs/RELEASE.md）。

本腳本只寫 training_maps_data.py。市場參考賣價 DEFAULT_UNIT_PRICES 是人工維護的，
放在 src/domain/training_maps.py，不會被覆蓋。
"""

from __future__ import annotations

import argparse
import io
import json
import re
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_PY = ROOT / "src" / "domain" / "training_maps_data.py"
ITEM_ICON_DIR = ROOT / "images" / "item_icons"
MOB_ICON_DIR = ROOT / "images" / "mob_icons"

REPO = "a2983456456/artale-drop"
BRANCH = "main"
ZIP_URL = f"https://codeload.github.com/{REPO}/zip/refs/heads/{BRANCH}"
API_COMMIT = f"https://api.github.com/repos/{REPO}/commits/{BRANCH}"

DATA_FILES = ("map.json", "mob.json", "drop_data.json", "item.json",
              "map_exception.json", "version.js")

# 收錄門檻：featured（預設下拉清單）只收這個等級以上、且有掉落資料的地圖
FEATURED_MIN_LEVEL = 70
# featured 排除的區域（王圖與隱藏圖不是練功收支的場景）
FEATURED_SKIP_REGIONS = ("野王BOSS", "隱藏地圖")

# ════════════════════════════════════════════════════════════
# 道具分類 — 依 item_id 前綴
# ════════════════════════════════════════════════════════════
# 保留的類別（可計價、數得出數量的掉落物）。分類順序即 UI 分區順序。
CATEGORY_ORDER = ("雜物", "材料", "母礦", "卷軸")

# id 前綴 → 類別；比對時取 7 位零填後的前 3/4 碼
_KEEP_PREFIXES: dict[str, str] = {
    "204": "卷軸",
    "4000": "雜物", "4001": "雜物",
    "4003": "材料", "4005": "材料", "4006": "材料", "4011": "材料",
    "4021": "材料", "4030": "材料", "4031": "材料", "4131": "材料",
    "4161": "材料",
    "4004": "母礦", "4010": "母礦", "4020": "母礦",
}
# 明確排除（與 training_maps 既有規則一致）：
#   1xxxxxx 裝備（數值浮動，不是 qty × unit_price）
#   200/201/202/205 藥水食物、206/207/233 箭矢投擲子彈
#   228/229 技能書、4130 催化劑、4032 楓幣（頁面另有撿取楓幣欄位）
_DROP_PREFIXES = ("1", "200", "201", "202", "205", "206", "207",
                  "228", "229", "233", "4032", "4130")

# 無對應 item_id 的掉落物（錢袋等）歸這類，item_id 記 0
NO_ID_CATEGORY = "雜物"
# 沒有 id、但名稱看得出屬於排除類別的掉落物
_NO_ID_EXCLUDE_SUFFIXES = ("催化劑",)
# 名稱尾端的數量後綴：「X2」「X0～4」「X2~4」
_QTY_SUFFIX = re.compile(r"\s*[Xx×]\s*\d+\s*(?:[~～]\s*\d+\s*)?$")


def _fetch(url: str, *, timeout: int = 60) -> bytes:
    req = urllib.request.Request(
        url, headers={"User-Agent": "skill-tracker-gen", "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _source_stamp() -> dict:
    """取上游最新 commit 的 sha / 日期，寫進產出檔頭供追溯；失敗時回空值。"""
    try:
        data = json.loads(_fetch(API_COMMIT, timeout=20).decode("utf-8"))
        return {"sha": (data.get("sha") or "")[:10],
                "date": (data.get("commit", {}).get("committer", {})
                         .get("date") or "")[:10]}
    except Exception as exc:                       # noqa: BLE001 — 離線也要能跑
        print(f"  ! 取 commit 資訊失敗（不影響資料）：{exc}")
        return {"sha": "", "date": ""}


def _download() -> tuple[dict, zipfile.ZipFile, str]:
    """下載 zipball，回傳 (資料 dict, 開著的 ZipFile, 內部根目錄前綴)"""
    print(f"下載 {ZIP_URL} …")
    raw = _fetch(ZIP_URL)
    print(f"  {len(raw) / 1024 / 1024:.2f} MB")
    zf = zipfile.ZipFile(io.BytesIO(raw))
    root = zf.namelist()[0].split("/")[0] + "/"
    data: dict = {}
    for name in DATA_FILES:
        blob = zf.read(root + name).decode("utf-8")
        data[name] = blob if name.endswith(".js") else json.loads(blob)
    return data, zf, root


# ════════════════════════════════════════════════════════════
# 地圖／區域校正（照上游 main.js）
# ════════════════════════════════════════════════════════════

def _normalize_maps(map_json: dict, exc: dict) -> dict[str, list[str]]:
    """套用 map_exception 後，回傳 地圖名 → 怪物名清單

    上游規則（main.js）：
      1. 整個地圖名在 exception 裡 → 值非 INVALID 就改名為該值，是 INVALID 就丟棄
      2. 否則取「：」前的區域名：區域是 INVALID 就丟棄，否則區域名換成校正值

    與上游唯一的差異：區域名會 strip()。來源有「隱藏地圖　」（尾端全形空白）這種
    髒鍵，上游會把它當成另一個區域，這裡併回「隱藏地圖」。
    """
    by_map: dict[str, list[str]] = {}
    for mob_name, maps in map_json.items():
        if not isinstance(maps, dict):
            continue
        for raw_name in maps:
            fixed = _fix_map_name(raw_name, exc)
            if fixed:
                by_map.setdefault(fixed, []).append(mob_name)
    return by_map


def _fix_map_name(raw_name: str, exc: dict) -> str | None:
    """單一地圖名的校正；未開放回 None"""
    if raw_name in exc:
        value = exc[raw_name]
        return None if value == "INVALID" else value
    region, sep, rest = raw_name.partition("：")
    region = region.strip()
    if exc.get(region) == "INVALID":
        return None
    region = exc.get(region) or region
    return f"{region}{sep}{rest}" if sep else region


def _region_of(map_name: str) -> str:
    """地圖名的區域（第一個「：」之前）；新葉城底下是三段式，仍取第一段"""
    return map_name.partition("：")[0].strip()


# ════════════════════════════════════════════════════════════
# 怪物數值
# ════════════════════════════════════════════════════════════

def _as_int(value) -> int:
    """mob.json 的數值欄位可能是 int、"130萬"、"30/500"、"600 / 500" 等字串。

    取第一個區段、支援「萬」單位；解不出來回 0。
    """
    if isinstance(value, int):
        return max(0, value)
    if not isinstance(value, str):
        return 0
    text = value.split("/")[0].strip().replace(",", "")
    multiplier = 1
    if text.endswith("萬"):
        text, multiplier = text[:-1].strip(), 10000
    if text.endswith("億"):
        text, multiplier = text[:-1].strip(), 100000000
    try:
        return max(0, int(float(text) * multiplier))
    except ValueError:
        return 0


def _mob_icon_name(mob_name: str, mob_id: int, images: set[str]) -> str:
    """怪物圖示要存成的檔名（images/mob_icons/ 底下）；來源沒圖回空字串。

    mob.json 有 img.xml 時用 id 當檔名（穩定、無 CJK）。但上游對**新怪**往往還沒
    補上 img.xml（Lv150+ 的新葉城怪都是），圖卻已經有了 —— 這種就退回用中文名當
    檔名，不然最新內容反而沒圖示。images/ 底下本來就有中文檔名，不是新問題。
    """
    if mob_name not in images:
        return ""
    return f"{mob_id}.png" if mob_id > 0 else f"{mob_name}.png"


def _mob_id(row: list) -> int:
    """mob.json 第 9 欄 "0100100.img.xml" → 100100；取不到回 0"""
    if not (isinstance(row, list) and len(row) >= 9):
        return 0
    token = row[8]
    if not isinstance(token, str) or not token.endswith(".img.xml"):
        return 0
    try:
        return int(token.split(".")[0])
    except ValueError:
        return 0


# ════════════════════════════════════════════════════════════
# 道具分類
# ════════════════════════════════════════════════════════════

def _category(item_id: int) -> str | None:
    """item_id → 保留的類別；該排除的、認不出來的回 None"""
    if item_id <= 0:
        return None
    key = str(item_id).zfill(7)
    if key.startswith(_DROP_PREFIXES):
        return None
    return _KEEP_PREFIXES.get(key[:4]) or _KEEP_PREFIXES.get(key[:3])


def _resolve_item(name: str, name_to_id: dict[str, int]) -> tuple[int, str] | None:
    """掉落物名 → (item_id, 類別)；該排除的回 None

    來源有少數名稱查不到 id：帶數量後綴的（「時間碎片X0～4」）、錢袋、部分製造方法。
    帶後綴的先去掉後綴再查一次 —— 查到就沿用本體的 id 與類別，連圖示一起對上。
    真的沒有 id 的留下來當雜物（item_id 0、無圖示），但名稱看得出是排除類別的
    （催化劑）仍然濾掉，否則它們會因為沒有 id 而繞過 _category 的規則。
    """
    item_id = name_to_id.get(name, 0)
    if item_id <= 0:
        stripped = _QTY_SUFFIX.sub("", name)
        if stripped != name:
            item_id = name_to_id.get(stripped, 0)
    if item_id > 0:
        category = _category(item_id)
        return (item_id, category) if category else None
    if name.endswith(_NO_ID_EXCLUDE_SUFFIXES):
        return None
    return (0, NO_ID_CATEGORY)


def _build_item_index(item_json: dict) -> dict[str, int]:
    """道具名 → item_id。同名多 id 時取後出現者（與上游 nameToIdMap 同行為）"""
    index: dict[str, int] = {}
    for raw_id, name in item_json.items():
        try:
            index[name] = int(raw_id)
        except (TypeError, ValueError):
            continue
    return index


# ════════════════════════════════════════════════════════════
# 組裝
# ════════════════════════════════════════════════════════════

# ── NPC 收購價 ─────────────────────────────────────────────

PRICE_API = "https://maplestory.io/api/GMS/83/item/{item_id}"
PRICE_DELAY = 0.04          # 禮貌性節流；700 筆約 3 分鐘
SCROLL_NPC_PRICE = 1        # 卷軸一律 1 元（實測取得的 210 筆無一例外）


def fetch_npc_prices(items: dict, cache: dict[int, int] | None = None,
                     ) -> tuple[dict[int, int], list[int]]:
    """逐筆取得道具的 NPC 收購價（maplestory.io GMS/83 的 metaInfo.price）

    這是**遊戲資料裡的定值**，不是玩家市場行情 —— 不會過時，抓一次就能長期沿用。
    沒有批次端點（清單端點不含 metaInfo），只能逐筆打，所以預設不抓，要 --prices。

    GMS v83 沒有的道具會 404：其中卷軸一律補 SCROLL_NPC_PRICE，其餘（多是任務用
    雜物）留空，由使用者在收支頁自填。

    Args:
        items: build() 產出的 {道具名: (item_id, category)}
        cache: 既有的 {item_id: 價格}，已有的不重打

    Returns:
        (價格表, 仍然查不到價的 item_id 清單)
    """
    import time

    cache = dict(cache or {})
    ids = sorted({iid for iid, _ in items.values() if iid})
    by_id = {iid: cat for iid, cat in items.values()}
    todo = [i for i in ids if i not in cache]
    print(f"NPC 收購價：共 {len(ids)} 筆，需連線 {len(todo)} 筆")

    missing: list[int] = []
    for n, item_id in enumerate(todo, 1):
        try:
            meta = json.loads(_fetch(PRICE_API.format(item_id=item_id))
                              .decode("utf-8")).get("metaInfo") or {}
            price = meta.get("price")
            if price:
                cache[item_id] = int(price)
            else:
                missing.append(item_id)
        except Exception:               # 404／連線問題一律視為「這筆沒價」
            missing.append(item_id)
        if n % 100 == 0:
            print(f"  {n}/{len(todo)}")
        time.sleep(PRICE_DELAY)

    still: list[int] = []
    for item_id in missing:
        if by_id.get(item_id) == "卷軸":
            cache[item_id] = SCROLL_NPC_PRICE
        else:
            still.append(item_id)
    print(f"  有價 {len(cache)}／卷軸補值 {len(missing) - len(still)}／仍無價 {len(still)}")
    return cache, still


# ── 怪物傷害 ───────────────────────────────────────────────

MOB_API = "https://maplestory.io/api/GMS/83/mob/{mob_id}"


def fetch_mob_damage(mobs: dict, cache: dict[int, int] | None = None,
                     ) -> tuple[dict[int, int], list[str]]:
    """取得每隻怪的物理攻擊力（maplestory.io 的 meta.physicalDamage）

    用途是回答「在這個等級練功，一下被打掉多少血」—— 藥水挑選器拿它判斷哪些
    藥水回復量小到根本用不上（蘋果回 30，Lv70 的怪一下打掉好幾百）。

    上游對新怪常還沒補 mob id（icon 退回中文名的那些）抓不到，回在第二個值裡；
    它們不影響同等級其他怪的中位數。

    Args:
        mobs: build() 產出的怪物表
        cache: 既有的 {mob_id: 攻擊力}

    Returns:
        (攻擊力表, 沒有 mob_id 或查不到的怪物名)
    """
    import time

    cache = dict(cache or {})
    todo, no_id = [], []
    for name, entry in mobs.items():
        mob_id = entry.get("mob_id") or 0
        if not mob_id:
            no_id.append(name)
        elif mob_id not in cache:
            todo.append((name, mob_id))
    print(f"怪物傷害：共 {len(mobs)} 隻，需連線 {len(todo)} 隻"
          f"（無 mob_id {len(no_id)} 隻）")

    failed = []
    for n, (name, mob_id) in enumerate(todo, 1):
        try:
            meta = json.loads(_fetch(MOB_API.format(mob_id=mob_id))
                              .decode("utf-8")).get("meta") or {}
            value = int(meta.get("physicalDamage") or 0)
            if value > 0:
                cache[mob_id] = value
            else:
                failed.append(name)
        except Exception:
            failed.append(name)
        if n % 100 == 0:
            print(f"  {n}/{len(todo)}")
        time.sleep(PRICE_DELAY)
    print(f"  取得 {len(cache)} 隻／查不到 {len(failed)} 隻")
    return cache, no_id + failed


def build(data: dict, images: set[str]) -> dict:
    """把上游 JSON 組成產出用的結構

    Args:
        data: 上游 JSON
        images: 來源 image/ 底下可用的圖檔基本名（不含 .png），用來決定怪物圖示檔名
    """
    map_json = data["map.json"]
    mob_json = data["mob.json"]
    drop_json = data["drop_data.json"]
    exc = data["map_exception.json"]

    name_to_id = _build_item_index(data["item.json"])
    by_map = _normalize_maps(map_json, exc)

    # 道具表：只留保留類別，順序照 CATEGORY_ORDER 再照 id
    items: dict[str, tuple[int, str]] = {}
    for drops in drop_json.values():
        if not isinstance(drops, list):
            continue
        for drop_name in drops:
            if not isinstance(drop_name, str) or drop_name in items:
                continue
            resolved = _resolve_item(drop_name, name_to_id)
            if resolved:
                items[drop_name] = resolved

    def _sort_key(drop_name: str) -> tuple:
        item_id, category = items[drop_name]
        return (CATEGORY_ORDER.index(category), item_id, drop_name)

    # 怪物表：只留有掉落資料、且掉落裡至少一樣是保留類別的怪
    mobs: dict[str, dict] = {}
    for mob_name, drops in drop_json.items():
        if not isinstance(drops, list):
            continue
        kept = sorted({d for d in drops if d in items}, key=_sort_key)
        if not kept:
            continue
        row = mob_json.get(mob_name)
        mob_id = _mob_id(row) if isinstance(row, list) else 0
        mobs[mob_name] = {
            "level": _as_int(row[0]) if isinstance(row, list) and row else 0,
            "exp": _as_int(row[3]) if isinstance(row, list) and len(row) > 3 else 0,
            "mob_id": mob_id,
            "icon": _mob_icon_name(mob_name, mob_id, images),
            "drops": kept,
        }

    # 地圖表：只留有掉落資料的怪；等級取該圖最高怪等
    maps: dict[str, dict] = {}
    for map_name, mob_names in by_map.items():
        kept_mobs = sorted({m for m in mob_names if m in mobs},
                           key=lambda m: (mobs[m]["level"], m))
        if not kept_mobs:
            continue
        region = _region_of(map_name)
        level = max(mobs[m]["level"] for m in kept_mobs)
        maps[map_name] = {
            "level": level,
            "region": region,
            "mobs": kept_mobs,
            "featured": (level >= FEATURED_MIN_LEVEL
                         and region not in FEATURED_SKIP_REGIONS),
        }

    # 只留真的被某張地圖用到的怪，再只留那些怪真的會掉的道具
    used_mobs = {m for entry in maps.values() for m in entry["mobs"]}
    mobs = {k: v for k, v in mobs.items() if k in used_mobs}
    used_items = {d for entry in mobs.values() for d in entry["drops"]}
    items = {k: v for k, v in items.items() if k in used_items}

    return {"maps": maps, "mobs": mobs, "items": items}


# ════════════════════════════════════════════════════════════
# 輸出
# ════════════════════════════════════════════════════════════

_HEADER = '''"""練等地圖 → 怪物 → 掉落道具（本檔由腳本產生，請勿手改）。零 Qt 依賴。

產生指令：python scripts/gen_training_maps.py
資料來源：https://github.com/{repo}（commit {sha}, {date}）
上游資料版本：{version}

地圖名、區域名與排除規則皆照上游 main.js 校正，可直接對照線上查詢工具。
收錄 {n_maps} 張地圖（featured {n_featured} 張 = Lv{min_level}+ 且非王圖／隱藏圖）、
{n_mobs} 隻怪、{n_items} 種掉落道具。

已濾除：裝備、藥水／食物、箭矢／子彈／投擲星、技能書、催化劑、楓幣
（楓幣由頁面的「撿取楓幣」欄位處理）。

存取請走 src/domain/training_maps.py 的函式，不要直接讀這裡的字典。
"""

from __future__ import annotations

# 類別顯示順序（UI 分區順序）
CATEGORY_ORDER: tuple[str, ...] = {category_order!r}

# 道具名 → (item_id, 類別, NPC 收購價)
#   item_id = 0 表來源無對應 id（錢袋等），無圖示
#   NPC 收購價 = 遊戲資料內建定值（maplestory.io GMS/83 metaInfo.price），
#   不是玩家市場行情；0 表這筆查不到（GMS v83 沒有的任務用雜物），由使用者自填
ITEMS: dict[str, tuple[int, str, int]] = {{
'''


def render(dataset: dict, stamp: dict, version: str) -> str:
    """把資料結構寫成 .py 原始碼（每筆一行，方便 git diff）"""
    maps, mobs, items = dataset["maps"], dataset["mobs"], dataset["items"]
    out = [_HEADER.format(
        repo=REPO, sha=stamp.get("sha") or "unknown",
        date=stamp.get("date") or "unknown", version=version,
        n_maps=len(maps), n_featured=sum(1 for m in maps.values() if m["featured"]),
        n_mobs=len(mobs), n_items=len(items),
        min_level=FEATURED_MIN_LEVEL, category_order=CATEGORY_ORDER)]

    prices = dataset.get("prices") or {}
    for name in sorted(items, key=lambda n: (CATEGORY_ORDER.index(items[n][1]),
                                             items[n][0], n)):
        item_id, category = items[name]
        out.append(f"    {name!r}: ({item_id}, {category!r}, {prices.get(item_id, 0)}),\n")
    out.append("}\n\n\n")

    out.append("# 怪物名 → 等級 / 每隻經驗 / mob_id / damage（物理攻擊力，0 = 查不到）\n"
               "#   icon（images/mob_icons/ 下的檔名，空字串表來源無圖）\n"
               "#   drops（這隻怪會掉的道具名）\n")
    dmg = dataset.get("damage") or {}
    out.append("MOBS: dict[str, dict] = {\n")
    for name in sorted(mobs, key=lambda n: (mobs[n]["level"], n)):
        entry = mobs[name]
        out.append(
            f"    {name!r}: {{'level': {entry['level']}, 'exp': {entry['exp']},"
            f" 'mob_id': {entry['mob_id']}, 'icon': {entry['icon']!r},"
            f" 'damage': {dmg.get(entry['mob_id'], 0)},"
            f" 'drops': {entry['drops']!r}}},\n")
    out.append("}\n\n\n")

    out.append("# 地圖名 → 代表等級（最高怪等）/ 區域 / 出沒怪物 / 是否列入預設清單\n")
    out.append("MAPS: dict[str, dict] = {\n")
    for name in sorted(maps, key=lambda n: (maps[n]["level"], n)):
        entry = maps[name]
        out.append(
            f"    {name!r}: {{'level': {entry['level']},"
            f" 'region': {entry['region']!r}, 'mobs': {entry['mobs']!r},"
            f" 'featured': {entry['featured']}}},\n")
    out.append("}\n")
    return "".join(out)


def extract_icons(dataset: dict, zf: zipfile.ZipFile, root: str,
                  *, force: bool = False) -> tuple[int, int, list[str]]:
    """從 zipball 取出需要的圖示

    道具存 images/item_icons/<item_id>.png、怪物存 images/mob_icons/<mob_id>.png
    （來源 PNG 以中文名命名，這裡改存 id 檔名以免 bundle 出現 CJK 檔名）。

    Returns:
        (寫出數, 跳過數, 來源缺圖的名稱清單)
    """
    ITEM_ICON_DIR.mkdir(parents=True, exist_ok=True)
    MOB_ICON_DIR.mkdir(parents=True, exist_ok=True)

    # 同一個 id 可能對到多個來源名稱（「時間碎片」與「時間碎片X0～4」共用 id），
    # 所以先收成 目標檔 → 候選來源名，再挑第一個來源真的有圖的，避免誤報缺圖
    candidates: dict[Path, list[str]] = {}
    for name, (item_id, _cat) in dataset["items"].items():
        if item_id > 0:
            candidates.setdefault(ITEM_ICON_DIR / f"{item_id}.png", []).append(name)
    for name, entry in dataset["mobs"].items():
        if entry["icon"]:
            candidates.setdefault(MOB_ICON_DIR / entry["icon"], []).append(name)

    available = set(zf.namelist())
    written = skipped = 0
    missing: list[str] = []
    for target, names in candidates.items():
        if target.exists() and not force:
            skipped += 1
            continue
        member = next(
            (m for m in (f"{root}image/{n}.png" for n in names) if m in available),
            None)
        if member is None:
            missing.append(names[0])
            continue
        target.write_bytes(zf.read(member))
        written += 1
    return written, skipped, missing


def summarize(dataset: dict) -> None:
    maps, mobs, items = dataset["maps"], dataset["mobs"], dataset["items"]
    featured = [n for n, e in maps.items() if e["featured"]]
    print(f"  地圖 {len(maps)}（featured {len(featured)}）"
          f"／怪物 {len(mobs)}／道具 {len(items)}")
    by_cat: dict[str, int] = {}
    for _id, category in items.values():
        by_cat[category] = by_cat.get(category, 0) + 1
    print("  道具分類：" + "、".join(
        f"{c} {by_cat.get(c, 0)}" for c in CATEGORY_ORDER))
    no_icon = [n for n, e in mobs.items() if not e["icon"]]
    no_id = [n for n, (i, _c) in items.items() if i <= 0]
    print(f"  無圖示：怪物 {len(no_icon)}／道具（來源無 id）{len(no_id)}")
    if no_icon:
        print("    " + "、".join(no_icon[:8]) + ("…" if len(no_icon) > 8 else ""))
    if featured:
        top = sorted(featured, key=lambda n: -maps[n]["level"])[:5]
        print("  最高等 featured：" + "、".join(
            f"Lv{maps[n]['level']} {n}" for n in top))


def _existing_damage() -> dict[int, int]:
    """讀現有 training_maps_data.py 裡已經有的怪物攻擊力（理由同 _existing_prices）"""
    try:
        sys.path.insert(0, str(ROOT))
        from src.domain import training_maps_data as existing
        return {e["mob_id"]: e["damage"] for e in existing.MOBS.values()
                if e.get("mob_id") and e.get("damage")}
    except Exception:
        return {}


def _existing_prices() -> dict[int, int]:
    """讀現有 training_maps_data.py 裡已經有的 NPC 收購價

    重跑產生器時不該把價格洗掉，也不該為了拿回同一份資料再打 700 次 API。
    檔案還不存在（第一次產生）或格式是舊的兩元素 tuple 時回空 dict。
    """
    try:
        sys.path.insert(0, str(ROOT))
        from src.domain import training_maps_data as existing
        return {entry[0]: entry[2]
                for entry in existing.ITEMS.values()
                if len(entry) > 2 and entry[0] and entry[2]}
    except Exception:
        return {}


def main() -> int:
    # Windows 預設 console 是 cp950，中文摘要會變亂碼
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass

    parser = argparse.ArgumentParser(description="產生練等地圖掉落資料")
    parser.add_argument("--no-icons", action="store_true", help="不處理圖示")
    parser.add_argument("--force-icons", action="store_true", help="覆蓋既有圖示")
    parser.add_argument("--prices", action="store_true",
                        help="重抓 NPC 收購價（逐筆打 API，約 3 分鐘）；"
                             "不加則沿用現有資料檔裡的價格")
    parser.add_argument("--damage", action="store_true",
                        help="重抓怪物物理攻擊力（逐隻打 API，約 2 分鐘）；"
                             "不加則沿用現有資料檔裡的值")
    parser.add_argument("--dry-run", action="store_true", help="只印摘要，不寫檔")
    args = parser.parse_args()

    data, zf, root = _download()
    version = (data["version.js"].partition('"')[2].partition('"')[0]
               or "unknown")
    print(f"上游資料版本 {version}")

    images = {name[len(root) + len("image/"):-len(".png")]
              for name in zf.namelist()
              if name.startswith(root + "image/") and name.endswith(".png")}
    dataset = build(data, images)

    # NPC 收購價：預設沿用現有資料檔（避免每次重跑都打 700 次 API），
    # --prices 才連線補抓沒有的部分。
    cache = _existing_prices()
    if args.prices:
        cache, still = fetch_npc_prices(dataset["items"], cache)
        if still:
            print(f"  仍無價 {len(still)} 筆（多為任務用雜物，收支頁顯示 0）")
    else:
        print(f"沿用現有 NPC 收購價 {len(cache)} 筆（要重抓加 --prices）")
    dataset["prices"] = cache

    # 怪物傷害：同樣預設沿用現有資料檔
    dmg_cache = _existing_damage()
    if args.damage:
        dmg_cache, missing = fetch_mob_damage(dataset["mobs"], dmg_cache)
        if missing:
            print(f"  無傷害資料 {len(missing)} 隻："
                  + "、".join(missing[:6]) + ("…" if len(missing) > 6 else ""))
    else:
        print(f"沿用現有怪物傷害 {len(dmg_cache)} 隻（要重抓加 --damage）")
    dataset["damage"] = dmg_cache

    summarize(dataset)

    if args.dry_run:
        print("dry-run：未寫檔")
        return 0

    stamp = _source_stamp()
    OUT_PY.write_text(render(dataset, stamp, version), encoding="utf-8")
    size_kb = OUT_PY.stat().st_size / 1024
    print(f"寫出 {OUT_PY.relative_to(ROOT)}（{size_kb:.0f} KB）")

    if args.no_icons:
        print("--no-icons：略過圖示")
        return 0

    written, skipped, missing = extract_icons(
        dataset, zf, root, force=args.force_icons)
    print(f"圖示：新增 {written}、已存在跳過 {skipped}、來源缺圖 {len(missing)}")
    if missing:
        print("  缺圖（會顯示為無圖示）：" + "、".join(missing[:10])
              + ("…" if len(missing) > 10 else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
