"""
工具函數模組
提供通用的輔助函數
"""

import json
import os
import sys
import tempfile


# ── Windows 檔名安全（ConfigManager 的配置檔名 / skill_icon_store 的圖示檔名共用）──
# 放這裡是因為兩邊都要同一份清單，而這個模組是它們共同的最底層依賴。

# Windows 保留檔名（含副檔名也視為保留；含 COM0 / LPT0）
RESERVED_WINDOWS_NAMES = frozenset({
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(10)),
    *(f"LPT{i}" for i in range(10)),
})

# Windows 不允許作為檔名一部分的字元（/ \ 另行檢查，因為同時是 path traversal）
BAD_FILENAME_CHARS = frozenset('<>:"|?*')


def atomic_write_json(path: str, data) -> None:
    """原子寫 JSON：tempfile + os.replace，避免寫到一半留半截檔。

    失敗時 raise（含 tmp 已清理）；呼叫端負責 log 與回傳 bool。
    """
    parent = os.path.dirname(path) or "."
    fd, tmp = tempfile.mkstemp(prefix=".tmp_", suffix=".json", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def resource_path(relative_path):
    """獲取資源文件路徑（支援 PyInstaller 打包）"""
    try:
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)


def user_data_path(relative_path):
    """取得使用者可寫入的資料路徑（支援 PyInstaller 打包）

    打包模式使用 exe 所在目錄；開發模式使用專案根目錄。
    適用於執行時寫入的使用者資料（快取、配置等），不適用於打包資源。

    Args:
        relative_path: 相對路徑

    Returns:
        絕對路徑字串
    """
    if getattr(sys, "frozen", False):
        base = os.path.dirname(sys.executable)
    else:
        base = os.path.abspath(".")
    return os.path.join(base, relative_path)


# 使用者自訂技能圖示的目錄名（exe 同層；USER_DATA_DIRS 內同名）
CUSTOM_ICON_DIRNAME = "skill_icons"


def custom_icon_path(filename: str) -> str:
    """使用者自訂技能圖示的完整路徑（exe 同層的 skill_icons/）

    靜態圖示走 `resource_path("images/...")`（在 `_internal/`，更新時被 ZIP 覆寫），
    自訂圖示**必須**在 exe 同層才不會被更新洗掉 —— 與 profiles/ 同一個理由。

    Args:
        filename: 檔名（不含目錄；呼叫端負責確認無路徑分隔符）

    Returns:
        絕對路徑字串
    """
    return user_data_path(os.path.join(CUSTOM_ICON_DIRNAME, filename))


# ── 使用者可變資料清單（單一來源）──
# 定義在 user_data_path() 旁邊，因為這裡是產生這些路徑的唯一地方。
#
# 新增任何一種「程式執行時寫出、屬於使用者的」檔案時，**必須**同步加進來 ——
# 漏加的後果是該檔會被打包進 release ZIP，更新解壓時逐檔覆寫掉使用者本機的
# 同名檔（v4.10.2 就是 config_user.json 漏在外面，使用者設定全被打回預設）。
#
# zip_release.py import 這兩個集合來排除打包。
USER_DATA_FILES = frozenset({
    "config_user.json",             # ConfigManager：全域可變 settings
    "potion_autosave.json",         # ConfigManager：練功水錢自動保存
    "mapleworld_classify_cache.json",  # 資源中心（已移除）：舊版留下的分類快取
    "update_log.txt",               # update_launcher.ps1：更新記錄
    "update_failed.txt",            # update_launcher.ps1：失敗 marker
    "error.log",                    # window_manager：視窗建立失敗記錄
})

USER_DATA_DIRS = frozenset({
    "profiles",                     # ConfigManager：使用者配置檔
    "potion_saves",                 # ConfigManager：練功水錢存檔
    CUSTOM_ICON_DIRNAME,            # 使用者自訂技能圖示（skill_icon_store 寫入）
    "mapleworld",                   # 資源中心（已移除）：舊版掃描出的資源圖，
                                    #   開發機 images/mapleworld/ 可達數百 MB，
                                    #   規則**不可**跟著功能一起刪 —— 留著擋打包
})

# 注意：sounds/ 同樣是使用者可寫目錄（SoundManager.sounds_dir 走
# user_data_path），但**刻意不列入**—— 目前 release ZIP 需要靠它夾帶出廠預設
# 音效。代價是使用者自訂檔案若與開發機檔名相同，更新時會被覆蓋。要根治需把
# 出廠預設改放 `_internal/sounds_default/`、首次啟動缺檔才複製到使用者目錄。
