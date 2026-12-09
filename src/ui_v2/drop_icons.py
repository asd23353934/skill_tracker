"""
掉落與藥水資料的圖示載入 — images/item_icons/、mob_icons/、potion_icons/

道具與怪物圖示由 scripts/gen_training_maps.py 從來源 repo 取出，藥水圖示由
scripts/gen_potions.py 從 maplestory.io 的 base64 取出（以 item_id 命名）：
- 道具：以 item_id 命名，`item_icon(item_id)` 直接組路徑
- 怪物：檔名由 `training_maps.mobs_for()` 的 `icon` 欄位給（上游對新怪常還沒補
  mob id，那些是中文名檔名），所以這裡收**檔名**而不是 id，呼叫端別自己組

載入結果（含「找不到」）都進快取：收支頁一次可能帶出 30 多列、挑選器一次畫上百張
卡片，重複 QPixmap 載入與縮放很傷。快取鍵含尺寸，不同尺寸各存一份。
"""

from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap

from src.infrastructure.helpers import resource_path

_ITEM_DIR = resource_path(os.path.join("images", "item_icons"))
_MOB_DIR = resource_path(os.path.join("images", "mob_icons"))
_POTION_DIR = resource_path(os.path.join("images", "potion_icons"))

# (種類, 鍵, 尺寸) → QPixmap；None 表示確定沒圖（也要快取，否則每次都重探檔案）
_cache: dict[tuple[str, str, int], QPixmap | None] = {}


def _load(kind: str, directory: str, filename: str, key: str,
          size: int) -> QPixmap | None:
    cache_key = (kind, key, size)
    if cache_key in _cache:
        return _cache[cache_key]
    path = os.path.join(directory, filename)
    pix = QPixmap(path) if os.path.exists(path) else QPixmap()
    if pix.isNull():
        _cache[cache_key] = None
        return None
    pix = pix.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                     Qt.TransformationMode.SmoothTransformation)
    _cache[cache_key] = pix
    return pix


def item_icon(item_id, size: int = 26) -> QPixmap | None:
    """道具圖示（images/item_icons/<item_id>.png）；無對應檔或 id 不合法回 None。"""
    try:
        item_id = int(item_id)
    except (TypeError, ValueError):
        return None
    if item_id <= 0:
        return None
    return _load("item", _ITEM_DIR, f"{item_id}.png", str(item_id), size)


def mob_icon(icon_name: str, size: int = 32) -> QPixmap | None:
    """怪物圖示；`icon_name` 取自 `training_maps.mobs_for()` 的 `icon` 欄位。

    空字串（來源無圖）或找不到檔案回 None，呼叫端自行退回 lucide 圖示。
    """
    if not icon_name or not isinstance(icon_name, str):
        return None
    # 只接受單純檔名：資料檔是產生出來的，但別讓它有機會指到 images/ 以外的路徑
    if os.path.basename(icon_name) != icon_name:
        return None
    return _load("mob", _MOB_DIR, icon_name, icon_name, size)


def potion_icon(item_id, size: int = 28) -> QPixmap | None:
    """藥水圖示（images/potion_icons/<item_id>.png）；無對應檔或 id 不合法回 None。"""
    try:
        item_id = int(item_id)
    except (TypeError, ValueError):
        return None
    if item_id <= 0:
        return None
    return _load("potion", _POTION_DIR, f"{item_id}.png", str(item_id), size)
