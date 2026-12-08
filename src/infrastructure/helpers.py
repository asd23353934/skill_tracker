"""
工具函數模組
提供通用的輔助函數
"""

import json
import os
import sys
import tempfile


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
    "mapleworld",                   # 資源中心（已移除）：舊版掃描出的資源圖，
                                    #   開發機 images/mapleworld/ 可達數百 MB，
                                    #   規則**不可**跟著功能一起刪 —— 留著擋打包
})

# 注意：sounds/ 同樣是使用者可寫目錄（SoundManager.sounds_dir 走
# user_data_path），但**刻意不列入**—— 目前 release ZIP 需要靠它夾帶出廠預設
# 音效。代價是使用者自訂檔案若與開發機檔名相同，更新時會被覆蓋。要根治需把
# 出廠預設改放 `_internal/sounds_default/`、首次啟動缺檔才複製到使用者目錄。
