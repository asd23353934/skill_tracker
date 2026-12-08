"""
ConfigManager 分檔載入 / migration 單元驗證

執行：`python verify/verify_config_migration.py` —— 全部通過 exit code = 0
"""

from __future__ import annotations

# 腳本位於 verify/，專案根目錄要自己補進 sys.path 才 import 得到 src/
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))

import json
import os
import sys
import tempfile

from src.infrastructure.config_manager import ConfigManager


def _cm(config_path: str) -> ConfigManager:
    """建 ConfigManager，user 可變區指向 config.json 同層（驗證用 tmp 目錄）

    正式預設是 `user_data_path("")`（exe 同層 / 專案根），此處必須明確指定，
    否則會寫進真實專案目錄。
    """
    return ConfigManager(config_path, user_dir=os.path.dirname(config_path))


_failures: list[str] = []


def check(label: str, got, expected):
    if got == expected:
        print(f"  OK   {label}")
    else:
        print(f"  FAIL {label}: got {got!r}, expected {expected!r}")
        _failures.append(label)


def _write(path: str, data: dict):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _read(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _stripped_config():
    """模擬 release ZIP 內 config.json（user 可變區已被 strip）"""
    return {
        "skills":   [{"id": "s1", "name": "技能 A"}],
        "items":    [],
        "settings": {"sound_volume": 100, "player_name": "玩家1"},
        "_user_data_stripped": True,
    }


def _pre_split_config():
    """模擬 pre-split 版本 user 本機 config.json（含個人 user data）"""
    return {
        "skills":   [{"id": "s1", "name": "技能 A"}],
        "items":    [],
        "settings": {"sound_volume": 50, "player_name": "Alice"},
    }


# ════════════════════════════════════════════════════════════
# Tests
# ════════════════════════════════════════════════════════════

def test_fresh_install_creates_user_file():
    print("[test_fresh_install_creates_user_file]")
    with tempfile.TemporaryDirectory() as d:
        cfg_path = os.path.join(d, "config.json")
        user_path = os.path.join(d, "config_user.json")
        _write(cfg_path, _stripped_config())

        _cm(cfg_path)
        check("config_user.json created", os.path.exists(user_path), True)

        user = _read(user_path)
        check("settings is default sound_volume",
              user["settings"].get("sound_volume"), 100)
        check("legacy monsters not written back", "monsters" in user, False)
        check("legacy overlays not written back", "overlays" in user, False)


def test_migration_from_pre_split():
    print("[test_migration_from_pre_split]")
    with tempfile.TemporaryDirectory() as d:
        cfg_path = os.path.join(d, "config.json")
        user_path = os.path.join(d, "config_user.json")
        _write(cfg_path, _pre_split_config())

        _cm(cfg_path)
        check("config_user.json created", os.path.exists(user_path), True)

        user = _read(user_path)
        check("migrated sound_volume", user["settings"].get("sound_volume"), 50)
        check("migrated player_name",
              user["settings"].get("player_name"), "Alice")
        check("legacy keys dropped on migrate", "monsters" in user, False)


def test_existing_user_file_wins():
    print("[test_existing_user_file_wins]")
    with tempfile.TemporaryDirectory() as d:
        cfg_path = os.path.join(d, "config.json")
        user_path = os.path.join(d, "config_user.json")
        _write(cfg_path, _stripped_config())  # config has sound_volume=100
        _write(user_path, {
            "settings": {"sound_volume": 50},
        })

        cm = _cm(cfg_path)
        check("user file wins", cm.get_settings("sound_volume"), 50)


def test_save_writes_only_user_file():
    print("[test_save_writes_only_user_file]")
    with tempfile.TemporaryDirectory() as d:
        cfg_path = os.path.join(d, "config.json")
        user_path = os.path.join(d, "config_user.json")
        _write(cfg_path, _stripped_config())

        cm = _cm(cfg_path)
        # 記下 config.json 的 byte 內容
        with open(cfg_path, "rb") as f:
            cfg_before = f.read()

        cm.set_settings("sound_volume", 75)
        cm.save()

        with open(cfg_path, "rb") as f:
            cfg_after = f.read()
        check("config.json byte-for-byte unchanged", cfg_after, cfg_before)

        user = _read(user_path)
        check("user file got new sound_volume",
              user["settings"].get("sound_volume"), 75)


def test_static_zone_refreshed_from_bundled():
    print("[test_static_zone_refreshed_from_bundled]")
    with tempfile.TemporaryDirectory() as d:
        cfg_path = os.path.join(d, "config.json")
        user_path = os.path.join(d, "config_user.json")
        _write(cfg_path, _stripped_config())  # has 1 skill
        _cm(cfg_path)  # creates user file

        # 模擬升級：bundled config.json 加入新技能
        new_cfg = _stripped_config()
        new_cfg["skills"].append({"id": "s2", "name": "新技能 B"})
        _write(cfg_path, new_cfg)

        # 同時 user 檔已有自訂值
        # 舊版 user 檔仍帶已移除功能的欄位（怪物重生 / 浮動圖片）
        _write(user_path, {
            "settings": {"sound_volume": 30},
            "monsters": [{"id": "boss"}],
            "overlays": [],
        })

        cm = _cm(cfg_path)
        skills_ids = [s["id"] for s in cm.config.get("skills", [])]
        check("bundled new skill picked up", "s2" in skills_ids, True)
        check("user sound_volume preserved",
              cm.get_settings("sound_volume"), 30)
        check("legacy monsters ignored", "monsters" in cm.config, False)
        cm.save()
        check("legacy keys gone after save", "monsters" in _read(user_path), False)


# ════════════════════════════════════════════════════════════
# Main
# ════════════════════════════════════════════════════════════

def main():
    test_fresh_install_creates_user_file()
    test_migration_from_pre_split()
    test_existing_user_file_wins()
    test_save_writes_only_user_file()
    test_static_zone_refreshed_from_bundled()
    if _failures:
        print(f"\nFAILED: {len(_failures)} check(s)")
        for f in _failures:
            print(f"  - {f}")
        sys.exit(1)
    print("\nAll checks passed.")


if __name__ == "__main__":
    main()
