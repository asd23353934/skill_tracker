"""出廠音效清單測試 — zip_release 決定 sounds/ 帶哪些檔進 ZIP

sounds/tts_*.wav 是執行期按技能名稱生成的，開發機跑過哪些技能就留下哪些檔。
以前 zip_release 是整個 copytree，所以 ZIP 帶什麼 TTS 取決於打包那台機器的
使用痕跡 —— v4.20.3 夾帶了自訂語音與已改名技能的殘留 16 個，同時少掉前一版
帶過的 4 個，沒有人決定過這些差異，而且每次都不一樣。

這幾條守的是「清單由 config.json 決定」這件事：同一份 config.json，不論在哪
台機器打包，帶出去的 TTS 都該一模一樣。
"""

import json
import shutil

import pytest

from zip_release import (
    factory_tts_filenames,
    is_foreign_sound,
    release_sound_filenames,
)


def _write_config(tmp_path, skills, items=()):
    p = tmp_path / "config.json"
    p.write_text(
        json.dumps({"skills": list(skills), "items": list(items)}, ensure_ascii=False),
        encoding="utf-8",
    )
    return str(p)


def test_each_name_yields_plain_and_alert(tmp_path):
    """每個名稱出兩個檔：本名與「準備」"""
    cfg = _write_config(tmp_path, [{"name": "楓葉祝福"}])
    assert factory_tts_filenames(cfg) == {
        "tts_楓葉祝福.wav",
        "tts_楓葉祝福準備.wav",
    }


def test_items_are_included(tmp_path):
    """道具也要有語音 —— 它們同樣會倒數、同樣會播提示音"""
    cfg = _write_config(tmp_path, [{"name": "技"}], [{"name": "藥"}])
    assert factory_tts_filenames(cfg) == {
        "tts_技.wav", "tts_技準備.wav",
        "tts_藥.wav", "tts_藥準備.wav",
    }


def test_duplicate_names_collapse(tmp_path):
    """同名技能（例如普通／困難版共用名稱）只算一份，不重複列"""
    cfg = _write_config(tmp_path, [{"name": "黑水"}, {"name": "黑水"}])
    assert len(factory_tts_filenames(cfg)) == 2


def test_blank_names_are_dropped(tmp_path):
    """沒有名稱就生不出檔名，不該混進清單（否則會變成 tts_.wav）"""
    cfg = _write_config(tmp_path, [{"name": ""}, {"id": "no_name"}, {"name": "正常"}])
    assert factory_tts_filenames(cfg) == {"tts_正常.wav", "tts_正常準備.wav"}


def test_illegal_filename_chars_are_stripped(tmp_path):
    """名稱含路徑分隔符時要照 tts_filename_for 清掉，不能生出帶目錄的檔名"""
    got = factory_tts_filenames(_write_config(tmp_path, [{"name": "A/B:C"}]))
    assert got == {"tts_ABC.wav", "tts_ABC準備.wav"}
    assert not any("/" in n or "\\" in n for n in got)


def test_real_config_is_fully_covered():
    """專案實際的 config.json 推得出清單，且數量 = 不重複名稱 x 2"""
    wanted = factory_tts_filenames()
    with open("config.json", encoding="utf-8") as f:
        cfg = json.load(f)
    names = {s["name"] for s in cfg["skills"]} | {i["name"] for i in cfg["items"]}
    assert len(wanted) == len(names) * 2
    assert all(n.startswith("tts_") and n.endswith(".wav") for n in wanted)


# ── 打包時的篩選（copytree 的 ignore）──

def _ignore(wanted):
    """與 zip_release 內 copytree 用的 ignore 同一支判斷"""
    return lambda _dirpath, names: {n for n in names if is_foreign_sound(n, wanted)}


@pytest.fixture
def sounds_dir(tmp_path):
    d = tmp_path / "sounds"
    d.mkdir()
    for name in (
        "tts_技.wav",            # 出廠
        "tts_技準備.wav",         # 出廠
        "tts_自訂語音.wav",       # 使用者自訂 → 不該帶
        "tts_已改名的舊技能.wav",  # 改名後的殘留 → 不該帶
        "ding.wav",              # 內建音效 → 一定要帶
        "烏薩齊.mp3",            # 使用者匯入的音效 → 不該帶
        ".builtin_version",      # 非音效的標記檔 → 原樣帶過
    ):
        (d / name).write_bytes(b"x" * 4096)
    return d


KEEP = {"tts_技.wav", "tts_技準備.wav", "ding.wav"}


def test_copy_keeps_only_factory_sounds(tmp_path, sounds_dir):
    """自訂語音、改名殘留、使用者匯入的音效都不帶"""
    dest = tmp_path / "out"
    shutil.copytree(sounds_dir, dest, ignore=_ignore(KEEP))
    assert {p.name for p in dest.iterdir()} == KEEP | {".builtin_version"}


def test_non_audio_files_pass_through(tmp_path, sounds_dir):
    """只篩 .wav / .mp3 —— .builtin_version 不是音效，不該被誤判"""
    assert not is_foreign_sound(".builtin_version", KEEP)
    assert not is_foreign_sound("readme.txt", KEEP)


def test_suffix_match_is_case_insensitive():
    """使用者匯入的檔可能是 .MP3 / .WAV，大小寫不該讓它溜過去"""
    assert is_foreign_sound("某個音效.MP3", KEEP)
    assert is_foreign_sound("某個音效.WAV", KEEP)


def test_copy_is_machine_independent(tmp_path, sounds_dir):
    """另一台機器多生／多匯入了別的音效，帶出去的結果仍相同 —— 修正的重點"""
    dest_a = tmp_path / "a"
    shutil.copytree(sounds_dir, dest_a, ignore=_ignore(KEEP))

    # 模擬另一台開發機：多跑過幾個技能、又匯入了自己的音效
    for extra in ("tts_別人的.wav", "tts_別人的準備.wav", "我的鈴聲.mp3"):
        (sounds_dir / extra).write_bytes(b"x" * 4096)
    dest_b = tmp_path / "b"
    shutil.copytree(sounds_dir, dest_b, ignore=_ignore(KEEP))

    assert {p.name for p in dest_a.iterdir()} == {p.name for p in dest_b.iterdir()}


def test_release_set_is_builtin_plus_tts():
    """出廠清單 = 內建音效 + 出廠 TTS，兩邊都不可少"""
    from src.infrastructure.sound_manager import BUILTIN_SOUNDS

    wanted = release_sound_filenames()
    assert set(BUILTIN_SOUNDS) <= wanted
    assert factory_tts_filenames() <= wanted
    assert len(wanted) == len(BUILTIN_SOUNDS) + len(factory_tts_filenames())
