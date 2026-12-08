#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
孤兒檔掃描 — 找出「上一版有、這一版沒有」的檔案

## 為什麼需要這支

`update_launcher.ps1` 的兩條解壓路徑都只做**覆寫**，不做刪除：

- `Expand-ZipFast` → `ZipFileExtensions::ExtractToFile(entry, target, $true)`
- fallback 的 `Expand-Archive -Force`

兩者都只處理 ZIP 裡有的 entry，解壓前也沒有清空 `_internal/` 的步驟。所以**任何
從 ZIP 裡消失的檔案，都會永久留在靠自動更新升上來的使用者機器上**（乾淨安裝
不受影響）。

實測（舊安裝目錄有 a.png + config.json，新 ZIP 只含 config.json）：

    config.json      NEW   ← 覆寫了
    a.png            OLD   ← 還在

Python 原始碼不受影響（全部編進 exe 內的單一 PYZ，整塊換新），會留下來的是
spec `datas` 收的散檔（`images/`、`src/ui_v2/icons/`）、`sounds/`，以及
PySide6 / Python runtime 的 DLL —— 升級 PySide6 版本時那批的進出量最大。

這支不會擋下發布：刪檔多半是故意的。它只保證你**看得見**自己這次留下了什麼。

## 基準從哪來

`release_manifest.json`（專案根目錄，入版控）。每次發布成功後由 `record()`
覆寫成當次 ZIP 的內容，下一次發布就拿它當上一版的清單。

不抓 GitHub 上的舊 ZIP：發布前置檢查不該依賴網路，而且那是 70MB。
也不找 `dist/` 裡的舊 ZIP：dist/ 會被 PyInstaller 清掉，靠不住。

第一次跑（還沒有 manifest）只會建立基準、不比對。

## 單獨執行

    python scripts/scan_orphan_files.py dist/skill_tracker_v4.18.3.zip

只掃描印報告，不寫入 manifest（寫入由 `zip_release.py` 在驗證通過後才做）。
"""

from __future__ import annotations

import json
import os
import sys
import zipfile

# Windows 主控台預設 cp950，編不出本檔大量使用的 emoji。release.py 會先設好
# PYTHONIOENCODING 再叫子行程，但 RELEASE.md 也教人單獨跑這支除錯 —— 那條路
# 以前會在第一個 print 就 UnicodeEncodeError 掛掉，所以這裡自己補一次。
try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

# ZIP 內的 entry 都帶這層前綴（arcname 相對於 dist/），比對時先脫掉，
# 讓 manifest 裡的路徑就是「使用者安裝目錄底下的相對路徑」。
_ARCNAME_PREFIX = "skill_tracker/"

MANIFEST_PATH = "release_manifest.json"

# 報告最多逐一列出幾個，其餘折疊成一行
_MAX_LISTED = 25


def _strip_prefix(name: str) -> str:
    """ZIP entry 名稱 → 安裝目錄下的相對路徑"""
    name = name.replace("\\", "/")
    if name.startswith(_ARCNAME_PREFIX):
        name = name[len(_ARCNAME_PREFIX):]
    return name


def read_zip_entries(zip_path: str) -> dict[str, int]:
    """讀 ZIP 內所有檔案 entry → {相對路徑: 未壓縮大小}

    Args:
        zip_path: 發布 ZIP 的路徑

    Returns:
        路徑 → bytes（目錄 entry 會被略過）
    """
    entries: dict[str, int] = {}
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            entries[_strip_prefix(info.filename)] = info.file_size
    return entries


def load_manifest(path: str = MANIFEST_PATH) -> dict | None:
    """讀上一版的 manifest；不存在或壞掉回 None（視同沒有基準）

    Args:
        path: manifest 路徑

    Returns:
        manifest dict，或 None
    """
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        print(f"  ⚠️  {path} 讀取失敗（{e}），這次當作沒有基準")
        return None
    if not isinstance(data, dict) or not isinstance(data.get("files"), dict):
        print(f"  ⚠️  {path} 格式不符，這次當作沒有基準")
        return None
    return data


def record(zip_path: str, version: str, path: str = MANIFEST_PATH) -> None:
    """把這次 ZIP 的內容寫成新的基準

    **只在 ZIP 通過所有驗證後才呼叫** —— 中途失敗的發布不該污染基準，
    否則下一次比對會拿一個根本沒發出去的清單當上一版。

    Args:
        zip_path: 發布 ZIP 的路徑
        version:  這次的版本號
        path:     manifest 輸出路徑
    """
    entries = read_zip_entries(zip_path)
    data = {
        "_comment": "發布產物清單；由 scripts/scan_orphan_files.py 維護，"
                    "供下次發布比對出「會留在使用者機器上的孤兒檔」。請勿手改。",
        "version": version,
        "files": dict(sorted(entries.items())),
    }
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"  📄 已更新 {path}（v{version}，{len(entries)} 個檔案）")


def _fmt_size(n: int) -> str:
    """bytes → 人看得懂的大小"""
    if n >= 1024 * 1024:
        return f"{n / 1024 / 1024:.1f} MB"
    if n >= 1024:
        return f"{n / 1024:.0f} KB"
    return f"{n} B"


def scan(zip_path: str, manifest_path: str = MANIFEST_PATH) -> list[str]:
    """比對 ZIP 與上一版 manifest，印出報告

    Args:
        zip_path:      這次發布的 ZIP
        manifest_path: 上一版的 manifest

    Returns:
        孤兒檔路徑（已排序）；沒有基準或沒有孤兒時為空 list
    """
    new = read_zip_entries(zip_path)
    old_data = load_manifest(manifest_path)

    if old_data is None:
        print("  ℹ️  沒有上一版清單，這次只建立基準、不比對")
        print(f"     （下次發布起才會報孤兒檔；本次 ZIP 共 {len(new)} 個檔案）")
        return []

    old = old_data["files"]
    old_version = old_data.get("version", "?")
    orphans = sorted(set(old) - set(new))
    added = sorted(set(new) - set(old))

    print(f"  🔎 與上一版 v{old_version} 比對："
          f"新增 {len(added)} 個、消失 {len(orphans)} 個")

    if not orphans:
        print("  ✅ 沒有孤兒檔 —— 這次沒有任何檔案從 ZIP 裡消失")
        return []

    waste = sum(old[f] for f in orphans)
    print()
    print(f"  ⚠️  有 {len(orphans)} 個檔案從 ZIP 裡消失，共約 {_fmt_size(waste)}。")
    print("     解壓只覆寫、不刪檔，所以這些會**永久留在**用自動更新升上來的")
    print("     使用者機器上（乾淨安裝不受影響）：")
    print()
    for rel in orphans[:_MAX_LISTED]:
        print(f"       - {rel}  ({_fmt_size(old[rel])})")
    if len(orphans) > _MAX_LISTED:
        print(f"       … 其餘 {len(orphans) - _MAX_LISTED} 個")
    print()
    print("     刪檔是故意的就不用理會（純粹佔空間，不會被讀到）。")
    print("     量大到想清乾淨，就請使用者重新下載完整 ZIP 解到新資料夾。")
    return orphans


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        print("用法: python scripts/scan_orphan_files.py <發布ZIP路徑>")
        return 2
    zip_path = sys.argv[1]
    if not os.path.exists(zip_path):
        print(f"❌ 找不到 {zip_path}")
        return 1
    scan(zip_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
