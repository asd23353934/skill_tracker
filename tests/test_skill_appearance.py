"""技能外觀（自訂名稱 / 圖示）的純邏輯測試

分兩塊：
- ConfigManager 的覆寫讀寫與「套到元資料上」
- skill_icon_store 的轉存 / 檔名去重 / 刪除

UI 與跨層同步（卡片、小窗、切配置仍生效）由 verify/verify_skill_appearance_v2.py
在真的 app 上驗。
"""

import json
import os

import pytest
from PIL import Image

from src.infrastructure import skill_icon_store
from src.infrastructure.config_manager import ConfigManager


def _write_config(tmp_path, settings=None):
    data = {
        "skills": [
            {"id": "s1", "name": "原名一", "icon": "s1.png",
             "cooldown": 30, "category": "player", "subcategory": "共通"},
            {"id": "s2", "name": "原名二", "icon": "s2.png",
             "cooldown": 60, "category": "player", "subcategory": "共通"},
        ],
        "items": [
            {"id": "i1", "name": "道具一", "icon": "i1.png",
             "cooldown": 10, "category": "item", "subcategory": "道具"},
        ],
        "settings": settings if settings is not None else {"current_profile": "預設配置"},
    }
    path = tmp_path / "config.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return str(path)


def _cm(tmp_path, settings=None):
    path = _write_config(tmp_path, settings)
    return ConfigManager(path, user_dir=os.path.dirname(path))


@pytest.fixture
def cm(tmp_path):
    return _cm(tmp_path)


# ── 名稱覆寫 ───────────────────────────────────────────────

def test_name_override_roundtrip(cm):
    cm.set_skill_name_override("s1", "新名字")
    assert cm.get_skill_name_overrides() == {"s1": "新名字"}


def test_name_override_strips_and_caps(cm):
    cm.set_skill_name_override("s1", "  前後空白  ")
    assert cm.get_skill_name_overrides()["s1"] == "前後空白"

    cm.set_skill_name_override("s2", "字" * (ConfigManager.SKILL_NAME_MAX_LEN + 5))
    assert len(cm.get_skill_name_overrides()["s2"]) == ConfigManager.SKILL_NAME_MAX_LEN


def test_empty_name_removes_override(cm):
    cm.set_skill_name_override("s1", "新名字")
    cm.set_skill_name_override("s1", "")
    assert "s1" not in cm.get_skill_name_overrides()


def test_name_override_persists(tmp_path):
    cm = _cm(tmp_path)
    cm.set_skill_name_override("s1", "存檔後")
    # 重開一份，驗真的落到 config_user.json（而非只在記憶體）
    again = _cm(tmp_path)
    assert again.get_skill_name_overrides() == {"s1": "存檔後"}
    assert again.initial_skills[0]["name"] == "存檔後"


@pytest.mark.parametrize("raw", [
    "not a dict", 123, None, ["s1", "x"],
])
def test_name_overrides_bad_container_ignored(cm, raw):
    cm.set_settings("skill_name_overrides", raw)
    assert cm.get_skill_name_overrides() == {}


def test_name_overrides_bad_entries_dropped(cm):
    cm.set_settings("skill_name_overrides", {
        "ok": "有效", "blank": "   ", "num": 5, 7: "key 不是字串", "": "空 key",
    })
    assert cm.get_skill_name_overrides() == {"ok": "有效"}


# ── 圖示覆寫 ───────────────────────────────────────────────

def test_icon_override_roundtrip(cm):
    cm.set_skill_icon_override("s1", "custom.png")
    assert cm.get_skill_icon_overrides() == {"s1": "custom.png"}


def test_empty_icon_removes_override(cm):
    cm.set_skill_icon_override("s1", "custom.png")
    cm.set_skill_icon_override("s1", "")
    assert "s1" not in cm.get_skill_icon_overrides()


@pytest.mark.parametrize("filename", [
    "../evil.png", "..\\evil.png", "sub/dir.png", "sub\\dir.png", "..", ".", "   ",
])
def test_icon_override_rejects_paths(cm, filename):
    """config_user.json 使用者改得到 —— 帶路徑成分的值一律丟棄"""
    cm.set_settings("skill_icon_overrides", {"s1": filename})
    assert cm.get_skill_icon_overrides() == {}


# ── 套到元資料上 ───────────────────────────────────────────

def test_overrides_applied_to_metadata(tmp_path):
    cm = _cm(tmp_path, settings={
        "current_profile": "預設配置",
        "skill_name_overrides": {"s1": "改過的名字", "i1": "改過的道具"},
        "skill_icon_overrides": {"s1": "mine.png"},
    })
    by_id = {e["id"]: e for e in cm.initial_skills + cm.initial_items}

    assert by_id["s1"]["name"] == "改過的名字"
    assert by_id["s1"]["icon"] == "mine.png"
    assert by_id["s1"]["icon_custom"] is True
    # 道具（items 區）同樣吃得到覆寫
    assert by_id["i1"]["name"] == "改過的道具"
    # 沒被覆寫的維持原樣，也不該多出 icon_custom
    assert by_id["s2"]["name"] == "原名二"
    assert "icon_custom" not in by_id["s2"]


def test_factory_appearance_survives_override(tmp_path):
    """覆寫是就地改寫元資料，出廠值得另外留一份（還原預設要用）"""
    cm = _cm(tmp_path, settings={
        "current_profile": "預設配置",
        "skill_name_overrides": {"s1": "改過的名字"},
        "skill_icon_overrides": {"s1": "mine.png"},
    })
    assert cm.get_factory_appearance("s1") == ("原名一", "s1.png")
    assert cm.get_factory_appearance("不存在") == ("", "")


# ── 各配置的音效覆寫跟著改名 ────────────────────────────────

def test_retarget_profile_sounds(cm):
    cm.save_profile("A", {"sound_overrides": {"s1": "tts_舊.wav"},
                          "alert_sound_overrides": {"s1": "tts_舊準備.wav"}})
    cm.save_profile("B", {"sound_overrides": {"s1": "別的音效.wav"}})
    cm.save_profile("略過", {"sound_overrides": {"s1": "tts_舊.wav"}})

    changed = cm.retarget_profile_sounds(
        {"tts_舊.wav": "tts_新.wav", "tts_舊準備.wav": "tts_新準備.wav"},
        skip="略過",
    )

    assert changed == 1          # 只有 A 真的有東西要換
    a = cm.load_profile("A")
    assert a["sound_overrides"]["s1"] == "tts_新.wav"
    assert a["alert_sound_overrides"]["s1"] == "tts_新準備.wav"
    assert cm.load_profile("B")["sound_overrides"]["s1"] == "別的音效.wav"
    assert cm.load_profile("略過")["sound_overrides"]["s1"] == "tts_舊.wav"


def test_retarget_profile_sounds_empty_mapping(cm):
    cm.save_profile("A", {"sound_overrides": {"s1": "tts_舊.wav"}})
    assert cm.retarget_profile_sounds({}) == 0


# ── skill_icon_store ──────────────────────────────────────

@pytest.fixture
def icon_dir(tmp_path, monkeypatch):
    """把 skill_icons/ 導到 tmp_path，回傳該目錄"""
    monkeypatch.setattr(
        skill_icon_store, "custom_icon_path",
        lambda name: str(tmp_path / "skill_icons" / name),
    )
    monkeypatch.setattr(
        skill_icon_store, "user_data_path",
        lambda rel="": str(tmp_path / rel),
    )
    return tmp_path / "skill_icons"


def _source(tmp_path, name="src.png", size=(300, 180)):
    path = tmp_path / name
    Image.new("RGBA", size, (10, 20, 30, 255)).save(path)
    return str(path)


def test_import_icon_normalizes(tmp_path, icon_dir):
    filename = skill_icon_store.import_icon("s1", _source(tmp_path))
    assert filename == "s1.png"

    with Image.open(icon_dir / filename) as img:
        assert max(img.size) == skill_icon_store.MAX_EDGE
        assert img.size == (128, 77)        # 300×180 等比縮放，不壓成正方形
        assert img.mode == "RGBA"


def test_import_icon_keeps_small_image_as_is(tmp_path, icon_dir):
    skill_icon_store.import_icon("s1", _source(tmp_path, size=(40, 40)))
    with Image.open(icon_dir / "s1.png") as img:
        assert img.size == (40, 40)         # 比上限小就不放大


def test_import_icon_rejects_non_image(tmp_path, icon_dir):
    bogus = tmp_path / "fake.png"
    bogus.write_text("這不是圖片", encoding="utf-8")
    assert skill_icon_store.import_icon("s1", str(bogus)) is None


@pytest.mark.parametrize("name", ["note.txt", "clip.mp4", "no_extension"])
def test_import_icon_rejects_unsupported_suffix(tmp_path, icon_dir, name):
    assert skill_icon_store.import_icon("s1", str(tmp_path / name)) is None
    assert not skill_icon_store.is_supported(name)


def test_import_icon_sanitizes_skill_id(tmp_path, icon_dir):
    """id 帶 Windows 不合法字元 → 剔除後當檔名（中文保留，images/ 本來就有中文檔名）"""
    assert skill_icon_store.import_icon("法師:封印?", _source(tmp_path)) == "法師封印.png"
    assert skill_icon_store.import_icon("共通-淨化", _source(tmp_path)) == "共通-淨化.png"


def test_import_icon_avoids_reserved_name(tmp_path, icon_dir):
    """`AUX.png` 在 Windows 仍是保留名，帶副檔名也不行"""
    assert skill_icon_store.import_icon("aux", _source(tmp_path)) == "aux_.png"


def test_import_icon_dedupes_across_skills(tmp_path, icon_dir):
    """兩個 id 清理後撞成同一個主幹 —— 後者不能蓋掉前者的檔案"""
    first = skill_icon_store.import_icon("a:b", _source(tmp_path), {})
    second = skill_icon_store.import_icon("a?b", _source(tmp_path), {"a:b": first})
    assert first == "ab.png"
    assert second == "ab_2.png"
    assert (icon_dir / first).is_file() and (icon_dir / second).is_file()


def test_import_icon_reuses_own_filename(tmp_path, icon_dir):
    """同一個技能換圖 → 沿用自己的檔名（不留孤兒檔）"""
    first = skill_icon_store.import_icon("s1", _source(tmp_path), {})
    second = skill_icon_store.import_icon("s1", _source(tmp_path), {"s1": first})
    assert first == second
    assert len(list(icon_dir.iterdir())) == 1


def test_remove_icon(tmp_path, icon_dir):
    filename = skill_icon_store.import_icon("s1", _source(tmp_path))
    skill_icon_store.remove_icon(filename)
    assert not (icon_dir / filename).exists()


def test_remove_icon_keeps_file_still_claimed(tmp_path, icon_dir):
    """還有別的技能指向同一個檔名就不刪（手改過 config_user.json 才會發生）"""
    filename = skill_icon_store.import_icon("s1", _source(tmp_path))
    skill_icon_store.remove_icon(filename, {"s2": filename})
    assert (icon_dir / filename).is_file()


@pytest.mark.parametrize("filename", ["", "../evil.png", "sub/dir.png"])
def test_remove_icon_ignores_paths(tmp_path, icon_dir, filename):
    skill_icon_store.remove_icon(filename)      # 不拋例外、不碰目錄外的檔


def test_remove_icon_missing_file_is_quiet(icon_dir):
    skill_icon_store.remove_icon("never_existed.png")
