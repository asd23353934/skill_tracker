#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
發布單一入口 — 這是唯一一條打包路徑

    python release.py

從前置檢查一路跑到產出 ZIP，中間沒有需要人工介入的步驟，也沒有第二條路可走。
之所以做成單一入口，是因為 v4.10.2 的事故正是「流程分散成多個腳本、沒人說得清
該跑哪幾個、順序為何」造成的 —— 開發者在 dist/ 跑過 exe 驗證（正確的習慣），
生成的 config_user.json 就被打包進 ZIP，使用者一更新設定全被覆蓋成預設值。

流程：
    1. 前置檢查      打包環境乾淨、資源齊全、.ps1 帶 BOM、沒有殘留備份檔、ruff 慣例檢查
    2. strip config  config.json 的 user 可變區重設為出廠預設
    3. build         PyInstaller
    4. restore       還原 config.json（**保證執行**，build 失敗也會還原）
    5. zip           排除所有使用者資料，壓完回讀驗證

選項：
    --no-build       跳過 PyInstaller，直接用現有 dist/ 重新打包
                     （改了 zip 邏輯、或只想重壓一次時用）
"""

import argparse
import os
import re
import subprocess
import sys

try:            # 輸出被導向檔案 / pipe 時 Windows 會退回 cp950，編不出 emoji
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

# 子行程（PyInstaller / strip / zip）繼承這個設定，否則同樣會在 print 掛掉
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

from zip_release import is_user_data  # noqa: E402

REQUIREMENTS = ("requirements.txt", "requirements-dev.txt")
_DIST_NAME = re.compile(r"^[A-Za-z0-9._-]+")
# venv 本來就會有、不算「多裝的東西」
_ENV_BASELINE = frozenset({"pip", "setuptools", "wheel", "pkg-resources"})

STRIP_SCRIPT = os.path.join("scripts", "strip_config_for_release.py")
CONFIG_BACKUP = "config.json.dev_backup"
DIST_DIR = os.path.join("dist", "skill_tracker")


def _run(args: list[str], label: str) -> bool:
    """跑一個子命令，回傳是否成功（輸出直接透傳到終端）"""
    print(f"\n$ {' '.join(args)}")
    result = subprocess.run(args)
    if result.returncode != 0:
        print(f"\n❌ {label} 失敗（exit {result.returncode}）")
        return False
    return True


# ════════════════════════════════════════════════════════════
# 1. 前置檢查
# ════════════════════════════════════════════════════════════

def check_images() -> bool:
    """images/ 需有圖示（打包資源）"""
    if not os.path.isdir("images"):
        print("  ❌ images/ 不存在")
        return False
    count = len([f for f in os.listdir("images") if f.lower().endswith(".png")])
    if count == 0:
        print("  ❌ images/ 沒有任何 .png 圖示")
        return False
    print(f"  ✅ images/ 共 {count} 個圖示")
    return True


def check_icon() -> bool:
    """icon.ico 需存在（exe 圖示）"""
    if not os.path.exists("icon.ico"):
        print("  ❌ icon.ico 不存在")
        return False
    print(f"  ✅ icon.ico ({os.path.getsize('icon.ico')} bytes)")
    return True


def check_ps1_bom() -> bool:
    """所有 .ps1 都要帶 UTF-8 BOM

    PS 5.1 預設用系統 ANSI codepage 讀檔，含中文的 .ps1 缺 BOM 會 silent parse
    fail（整段 block 被跳過且不報錯）。實機升級必踩雷，編輯器偶爾會 strip 掉。
    """
    targets = []
    for sub in (".", "scripts"):
        if os.path.isdir(sub):
            for name in sorted(os.listdir(sub)):
                if name.endswith(".ps1"):
                    targets.append(name if sub == "." else os.path.join(sub, name))

    ok = True
    for path in targets:
        with open(path, "rb") as f:
            head = f.read(3)
        if head == b"\xef\xbb\xbf":
            print(f"  ✅ {path}")
        else:
            print(f"  ❌ {path} 缺 UTF-8 BOM（前 3 bytes: {head.hex()}）")
            ok = False
    return ok


def check_no_stale_backup() -> bool:
    """不可有殘留的 config.json.dev_backup

    存在代表上一次 release 沒跑完 restore，此時 config.json 內容是 stripped 版；
    直接往下跑會把出廠預設當成開發者的設定備份掉，覆水難收。
    """
    if os.path.exists(CONFIG_BACKUP):
        print(f"  ❌ 發現殘留備份 {CONFIG_BACKUP}")
        print("     代表上次發布沒有完成還原，config.json 可能是 stripped 狀態。")
        print(f"     請先確認 config.json 內容，再執行："
              f" python {STRIP_SCRIPT} --restore")
        return False
    print(f"  ✅ 沒有殘留的 {CONFIG_BACKUP}")
    return True


def check_dist_user_data() -> bool:
    """掃描 dist/ 內的使用者資料，僅提示不阻擋

    在 dist/ 跑過 exe 驗證是**應該做**的事，程式會就地生成這些檔。zip 階段會
    自動排除，這裡先講出來，讓人知道待會兒被排除的是什麼、而不是默默消失。
    """
    if not os.path.isdir(DIST_DIR):
        print("  ⏭️  dist/ 尚未建立，略過")
        return True

    # 重用 zip 階段的同一支判定，避免兩處規則漂移（手抄版本會漏掉 .bak 之類的規則）
    found = []
    for root, _dirs, files in os.walk(DIST_DIR):
        for name in files:
            rel = os.path.relpath(os.path.join(root, name), DIST_DIR)
            if is_user_data(rel):
                found.append(rel.replace("\\", "/"))

    if found:
        print(f"  ℹ️  dist/ 內有 {len(found)} 個使用者資料檔（打包時會自動排除）：")
        for rel in found[:10]:
            print(f"      - {rel}")
        if len(found) > 10:
            print(f"      … 其餘 {len(found) - 10} 個")
    else:
        print("  ✅ dist/ 內沒有使用者資料")
    return True


def _canon(name: str) -> str:
    """套件名正規化（PyPI 視大小寫與 _ / - 為同一個名字）"""
    return name.lower().replace("_", "-")


def _read_pins(path: str) -> tuple[dict[str, str], list[str]]:
    """讀 requirements 檔，回傳 ({套件: 鎖定版本}, 沒鎖死的行)"""
    pins: dict[str, str] = {}
    unpinned: list[str] = []
    with open(path, encoding="utf-8") as handle:
        for raw in handle:
            line = raw.split("#", 1)[0].strip()
            if not line:
                continue
            if "==" not in line:
                unpinned.append(line)
                continue
            name, _, wanted = line.partition("==")
            pins[_canon(name)] = wanted.strip()
    return pins, unpinned


def _declared_closure(roots: list[str]) -> set[str]:
    """roots 及其宣告的依賴（寬鬆取法：不評估 marker，寧可多算不可少算）"""
    from importlib.metadata import distributions

    by_name = {}
    for dist in distributions():
        name = dist.metadata["Name"]
        if name:
            by_name[_canon(name)] = dist

    closure: set[str] = set()
    stack = list(roots)
    while stack:
        key = _canon(stack.pop())
        if key in closure:
            continue
        closure.add(key)
        dist = by_name.get(key)
        if dist is None:
            continue
        for requirement in (dist.requires or []):
            match = _DIST_NAME.match(requirement)
            if match:
                stack.append(match.group(0))
    return closure


def check_build_env() -> bool:
    """打包必須在乾淨 venv 裡跑，且已裝版本與 requirements 鎖定值相符

    v4.20.1 的教訓：那次是從裝了 112 個套件的全域環境打包，PyInstaller 的
    PIL hook 把跟本專案毫無關係的 numpy（其他專案裝的）收進產物，解壓後佔
    25.8 MB。numpy 不在本專案任何依賴鏈上 —— 所以光把 requirements 改成
    == 擋不住這種夾帶，擋得住的只有「環境裡根本沒有那個套件」。
    """
    from importlib.metadata import PackageNotFoundError, version

    if sys.prefix == sys.base_prefix:
        print("  ❌ 不是在 venv 裡跑 —— 全域環境裝的套件會被 PyInstaller 夾帶進產物")
        print("     建立乾淨環境後再發布：")
        print("       python -m venv .venv")
        print("       .venv\\Scripts\\activate")
        print("       pip install -r requirements.txt -r requirements-dev.txt")
        return False

    pins: dict[str, str] = {}
    problems: list[str] = []
    for path in REQUIREMENTS:
        if not os.path.isfile(path):
            problems.append(f"找不到 {path}")
            continue
        found, unpinned = _read_pins(path)
        pins.update(found)
        for line in unpinned:
            problems.append(f"{path} 的「{line}」沒有用 == 鎖死")

    for name, wanted in sorted(pins.items()):
        try:
            actual = version(name)
        except PackageNotFoundError:
            problems.append(f"{name} 沒安裝（鎖定 {wanted}）")
            continue
        if actual != wanted:
            problems.append(f"{name} 裝的是 {actual}，鎖定 {wanted}")

    if problems:
        print("  ❌ 打包環境與 requirements 不符：")
        for problem in problems:
            print(f"      {problem}")
        print("     同步環境：pip install -r requirements.txt -r requirements-dev.txt")
        return False

    print(f"  ✅ venv 環境與 requirements 相符（{len(pins)} 個鎖定套件）")

    # 多裝的套件只警告不擋：可能是臨時除錯裝的，但它們會被 hook 夾帶進產物
    from importlib.metadata import distributions

    installed = {
        _canon(dist.metadata["Name"])
        for dist in distributions()
        if dist.metadata["Name"]
    }
    extras = sorted(installed - _declared_closure(list(pins)) - _ENV_BASELINE)
    if extras:
        print(f"  ⚠️  venv 裡有 {len(extras)} 個 requirements 沒宣告的套件，可能被夾帶進產物：")
        print(f"      {', '.join(extras)}")

    return True


def check_ruff() -> bool:
    """程式碼慣例檢查（規則在 pyproject.toml）

    沒裝 ruff 算失敗而不是略過：略過等於沒守門，違規會照樣被發出去。
    """
    version = subprocess.run(
        [sys.executable, "-m", "ruff", "--version"],
        capture_output=True, text=True,
    )
    if version.returncode != 0:
        print("  ❌ 沒有安裝 ruff，請先執行：pip install -r requirements-dev.txt")
        return False

    result = subprocess.run(
        [sys.executable, "-m", "ruff", "check", "--no-cache", "--output-format", "concise", "."],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if result.returncode != 0:
        print(f"  ❌ ruff 檢查有違規（{version.stdout.strip()}）：")
        for line in result.stdout.strip().splitlines():
            print(f"      {line}")
        return False
    print(f"  ✅ ruff 慣例檢查通過（{version.stdout.strip()}）")
    return True


def preflight() -> bool:
    """跑完所有前置檢查，回傳是否全部通過"""
    print("=" * 55)
    print("🔍 [1/5] 前置檢查")
    print("=" * 55)

    checks = {
        "打包環境":       check_build_env(),
        "images/":        check_images(),
        "icon.ico":       check_icon(),
        ".ps1 BOM":       check_ps1_bom(),
        "殘留備份":       check_no_stale_backup(),
        "dist/ 使用者資料": check_dist_user_data(),
        "ruff":           check_ruff(),
    }
    failed = [name for name, ok in checks.items() if not ok]
    if failed:
        print(f"\n❌ 前置檢查未通過：{', '.join(failed)}")
        return False
    print("\n✅ 前置檢查全數通過")
    return True


# ════════════════════════════════════════════════════════════
# Main
# ════════════════════════════════════════════════════════════

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--no-build", action="store_true",
                        help="跳過 PyInstaller，用現有 dist/ 直接重新打包")
    args = parser.parse_args()

    try:
        from version import get_version
        version = get_version()
    except Exception as e:
        print(f"❌ 無法讀取 version.py: {e}")
        return 1

    print()
    print("=" * 55)
    print(f"📦 技能追蹤器 — 發布 v{version}")
    print("=" * 55)

    if not preflight():
        return 1

    # ── strip：config.json 的 user 可變區重設為出廠預設 ──
    print()
    print("=" * 55)
    print("🧹 [2/5] strip config.json（user 可變區 → 出廠預設）")
    print("=" * 55)
    if not _run([sys.executable, STRIP_SCRIPT], "strip config"):
        return 1

    # strip 之後無論如何都要還原，否則 config.json 會留在 stripped 狀態被 commit
    try:
        if args.no_build:
            print()
            print("=" * 55)
            print("⏭️  [3/5] 跳過 PyInstaller（--no-build）")
            print("=" * 55)
            if not os.path.isdir(DIST_DIR):
                print(f"❌ {DIST_DIR} 不存在，--no-build 無檔可打包")
                return 1
        else:
            print()
            print("=" * 55)
            print("🔨 [3/5] PyInstaller build")
            print("=" * 55)
            # --noconfirm：dist/ 非空時不跳互動確認直接覆蓋。
            # 順帶清掉上次在 dist/ 跑 exe 驗證時生成的使用者資料，不留殘骸。
            if not _run([sys.executable, "-m", "PyInstaller", "--noconfirm",
                         "skill_tracker.spec"], "PyInstaller build"):
                return 1
    finally:
        print()
        print("=" * 55)
        print("♻️  [4/5] 還原 config.json")
        print("=" * 55)
        _run([sys.executable, STRIP_SCRIPT, "--restore"], "restore config")

    # ── zip：排除使用者資料 + 壓完回讀驗證 ──
    print()
    print("=" * 55)
    print("📦 [5/5] 壓縮發布 ZIP")
    print("=" * 55)
    if not _run([sys.executable, "zip_release.py"], "zip release"):
        return 1

    print()
    print("=" * 55)
    print(f"🎉 發布完成 — dist/skill_tracker_v{version}.zip")
    print("=" * 55)
    print("   下一步：上傳到 GitHub Release，tag 為 v" + version)
    return 0


if __name__ == "__main__":
    sys.exit(main())
