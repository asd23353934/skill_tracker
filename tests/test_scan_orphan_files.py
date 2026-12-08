"""孤兒檔掃描測試 — scripts/scan_orphan_files.py

掃描本身不會擋下發布，所以它**壞掉也不會有人發現** —— 只會在某次發布時悄悄
少報一批留在使用者機器上的檔案。這幾條就是補那個缺口。
"""

import json
import zipfile

import pytest

from scripts.scan_orphan_files import (
    load_manifest,
    read_zip_entries,
    record,
    scan,
)


def _make_zip(path, files: dict[str, int]):
    """建一個模擬發布 ZIP（entry 一律帶 skill_tracker/ 前綴，同 zip_release）"""
    with zipfile.ZipFile(path, "w") as zf:
        for rel, size in files.items():
            zf.writestr(f"skill_tracker/{rel}", b"x" * size)
    return str(path)


# ════════════════════════════════════════════════════════════
# 讀 ZIP
# ════════════════════════════════════════════════════════════

def test_read_zip_strips_arcname_prefix(tmp_path):
    """manifest 裡要是「安裝目錄下的相對路徑」，不帶 skill_tracker/ 前綴"""
    z = _make_zip(tmp_path / "a.zip", {"_internal/images/x.png": 100,
                                       "skill_tracker.exe": 200})
    entries = read_zip_entries(z)
    assert entries == {"_internal/images/x.png": 100, "skill_tracker.exe": 200}


def test_read_zip_skips_directory_entries(tmp_path):
    """目錄 entry 不該被當成檔案列進清單"""
    p = tmp_path / "d.zip"
    with zipfile.ZipFile(p, "w") as zf:
        zf.writestr("skill_tracker/_internal/", b"")        # 目錄
        zf.writestr("skill_tracker/_internal/a.png", b"xx")
    assert read_zip_entries(str(p)) == {"_internal/a.png": 2}


# ════════════════════════════════════════════════════════════
# 比對
# ════════════════════════════════════════════════════════════

def test_detects_files_that_vanished(tmp_path, capsys):
    """上一版有、這一版沒有 → 列為孤兒"""
    mani = tmp_path / "m.json"
    old = _make_zip(tmp_path / "v1.zip",
                    {"a.png": 10, "b.png": 20, "keep.dll": 30})
    record(old, "1.0.0", str(mani))

    new = _make_zip(tmp_path / "v2.zip", {"keep.dll": 30, "c.png": 40})
    orphans = scan(new, str(mani))

    # 新增的 c.png 不是孤兒，只有消失的才算
    assert orphans == ["a.png", "b.png"]
    out = capsys.readouterr().out
    assert "a.png" in out and "b.png" in out


def test_no_orphans_when_nothing_removed(tmp_path):
    """只新增不刪除 → 沒有孤兒"""
    mani = tmp_path / "m.json"
    old = _make_zip(tmp_path / "v1.zip", {"a.png": 10})
    record(old, "1.0.0", str(mani))
    new = _make_zip(tmp_path / "v2.zip", {"a.png": 10, "b.png": 20})
    assert scan(new, str(mani)) == []


def test_content_change_is_not_an_orphan(tmp_path):
    """同路徑換內容是「覆寫」，不是孤兒 —— 只看路徑，不看大小"""
    mani = tmp_path / "m.json"
    old = _make_zip(tmp_path / "v1.zip", {"a.png": 10})
    record(old, "1.0.0", str(mani))
    new = _make_zip(tmp_path / "v2.zip", {"a.png": 999})
    assert scan(new, str(mani)) == []


# ════════════════════════════════════════════════════════════
# 基準（manifest）
# ════════════════════════════════════════════════════════════

def test_first_run_without_manifest_only_bootstraps(tmp_path, capsys):
    """還沒有基準時不該報任何孤兒（否則第一次發布會噴一整頁假警報）"""
    z = _make_zip(tmp_path / "v1.zip", {"a.png": 10})
    assert scan(z, str(tmp_path / "missing.json")) == []
    assert "只建立基準" in capsys.readouterr().out


@pytest.mark.parametrize("bad", ['{"files": "not a dict"}', "{}", "not json at all"])
def test_corrupt_manifest_degrades_to_no_baseline(tmp_path, bad, capsys):
    """壞掉的 manifest 視同沒有基準，不可 raise 而中斷發布"""
    mani = tmp_path / "m.json"
    mani.write_text(bad, encoding="utf-8")
    z = _make_zip(tmp_path / "v1.zip", {"a.png": 10})
    assert scan(z, str(mani)) == []


def test_record_writes_sorted_utf8_manifest(tmp_path):
    """manifest 要能被人讀、能被 git diff —— 排序 + UTF-8 不轉義"""
    mani = tmp_path / "m.json"
    z = _make_zip(tmp_path / "v.zip",
                  {"z.png": 1, "a.png": 2, "_internal/images/技能.png": 3})
    record(z, "4.18.3", str(mani))

    raw = mani.read_text(encoding="utf-8")
    assert "技能.png" in raw, "中文路徑不該被 \\uXXXX 轉義，否則 diff 看不懂"

    data = json.loads(raw)
    assert data["version"] == "4.18.3"
    assert list(data["files"]) == sorted(data["files"])
    assert data["files"]["_internal/images/技能.png"] == 3


def test_record_then_load_roundtrip(tmp_path):
    mani = tmp_path / "m.json"
    z = _make_zip(tmp_path / "v.zip", {"a.png": 7})
    record(z, "2.0.0", str(mani))
    loaded = load_manifest(str(mani))
    assert loaded["version"] == "2.0.0"
    assert loaded["files"] == {"a.png": 7}
