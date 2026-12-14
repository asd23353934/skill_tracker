"""
自訂技能圖示檔案管理

把使用者挑的圖片轉存成 `skill_icons/`（exe 同層）內的 PNG，並負責刪除。
純檔案 I/O + Pillow，不依賴 Qt。

為什麼要轉存而不是直接記住來源路徑：
    - 來源可能在隨身碟 / 下載資料夾，使用者搬走或清掉圖就沒了
    - 轉存時順便解碼一次，等於驗證「這真的是圖片」（不是改了副檔名的別的東西）
    - 順便縮到最長邊 128px —— 與 images/ 內的出廠圖示同一個規格；
      使用者隨手丟一張 4000px 的截圖進來不該讓每次開 app 都多解碼好幾 MB
"""

from __future__ import annotations

import logging
import os

from PIL import Image

from src.infrastructure.helpers import (
    BAD_FILENAME_CHARS, CUSTOM_ICON_DIRNAME, RESERVED_WINDOWS_NAMES,
    custom_icon_path, user_data_path,
)

logger = logging.getLogger(__name__)

# 與 images/ 內出廠圖示同規格（見 commit「技能圖示縮到最長邊 128px 並重新壓縮」）
MAX_EDGE = 128

# 檔案對話框的篩選字串與實際接受的副檔名要一致，所以放同一處
ALLOWED_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif")
FILE_DIALOG_FILTER = (
    "圖片檔案 (*.png *.jpg *.jpeg *.webp *.bmp *.gif);;"
    "PNG (*.png);;JPEG (*.jpg *.jpeg);;WebP (*.webp)"
)

# 由 skill_id 推出的檔名主幹上限（純粹為了目錄好讀，與 NTFS 上限無關）
_MAX_STEM_LEN = 48


def _safe_stem(skill_id: str) -> str:
    """skill_id → 可當檔名的主幹

    id 來自 config.json，有中文也有 `法師-魔法封印` 這種帶連字號的；中文在 NTFS
    合法（images/ 下本來就有 `速度藥丸.png`），所以只剔除真正不能用的字元。
    """
    cleaned = "".join(
        c for c in skill_id
        if c not in BAD_FILENAME_CHARS and ord(c) >= 0x20
        and c not in ("/", "\\")
    ).strip(" .")
    cleaned = cleaned[:_MAX_STEM_LEN].strip(" .")
    if not cleaned:
        return "icon"
    # `AUX.png` 在 Windows 仍是保留名 —— 帶副檔名也不行
    if cleaned.upper() in RESERVED_WINDOWS_NAMES:
        return f"{cleaned}_"
    return cleaned


def _unique_filename(skill_id: str, claimed: dict[str, str]) -> str:
    """為 skill_id 取一個沒被別的技能佔用的檔名

    兩個不同的 id 清理後可能撞成同一個主幹（例如 `a:b` 與 `a?b`）。撞到就加
    `_2` / `_3` —— 不處理的話後設定的那個會蓋掉前者的檔案，而前者的覆寫仍指向
    同一個檔名，於是靜默顯示成別人的圖。

    Args:
        skill_id: 目標技能
        claimed:  目前的 { skill_id: 檔名 } 覆寫表

    Returns:
        `skill_icons/` 內的檔名（含 .png）
    """
    taken = {name for sid, name in claimed.items() if sid != skill_id}
    stem = _safe_stem(skill_id)
    candidate = f"{stem}.png"
    counter = 2
    while candidate in taken:
        candidate = f"{stem}_{counter}.png"
        counter += 1
    return candidate


def is_supported(source_path: str) -> bool:
    """副檔名是否在支援清單內（真正能不能解碼由 import_icon 決定）"""
    return bool(source_path) and source_path.lower().endswith(ALLOWED_SUFFIXES)


def import_icon(skill_id: str, source_path: str,
                claimed: dict[str, str] | None = None) -> str | None:
    """把外部圖片轉存成該技能的自訂圖示

    Args:
        skill_id:    目標技能 ID
        source_path: 來源圖片路徑
        claimed:     目前的 { skill_id: 檔名 } 覆寫表，用來避開別的技能已佔用的檔名

    Returns:
        存檔後的檔名（`skill_icons/` 內，不含目錄）；來源不是圖片或寫檔失敗回 None
    """
    if not skill_id or not is_supported(source_path):
        return None

    filename = _unique_filename(skill_id, claimed or {})
    dest = custom_icon_path(filename)

    try:
        with Image.open(source_path) as src:
            img = src.convert("RGBA")
        w, h = img.size
        if w <= 0 or h <= 0:
            return None
        if max(w, h) > MAX_EDGE:
            scale = MAX_EDGE / max(w, h)
            img = img.resize(
                (max(1, round(w * scale)), max(1, round(h * scale))),
                Image.Resampling.LANCZOS,
            )
        os.makedirs(user_data_path(CUSTOM_ICON_DIRNAME), exist_ok=True)
        img.save(dest, format="PNG")
    except Exception:
        logger.exception("自訂圖示轉存失敗 sid=%r src=%r", skill_id, source_path)
        return None
    return filename


def remove_icon(filename: str, claimed: dict[str, str] | None = None) -> None:
    """刪掉 `skill_icons/` 內的圖示檔

    `claimed` 內還有技能指向同一個檔名時不刪（理論上不會發生 —— `_unique_filename`
    就是在防這件事 —— 但使用者手改過 config_user.json 就有可能，刪錯會連累別人）。

    失敗只記 log：檔案刪不掉頂多留個孤兒檔，不值得讓呼叫端的流程中斷。
    """
    if not filename or os.path.basename(filename) != filename:
        return
    if any(name == filename for name in (claimed or {}).values()):
        return
    try:
        os.remove(custom_icon_path(filename))
    except FileNotFoundError:
        pass
    except OSError:
        logger.exception("自訂圖示刪除失敗 file=%r", filename)
