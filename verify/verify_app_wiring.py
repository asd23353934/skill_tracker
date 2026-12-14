"""
整機接線驗證腳本 —— 真的把 app 組起來，確認各層之間接得上

執行：`python verify/verify_app_wiring.py` —— 全部通過時 exit code = 0

## 為什麼需要這支

`tests/` 與其他 `verify/` 腳本都用 fake / MagicMock 當 app 替身，各自測單一元件的
邏輯。替身是照「現在的介面」寫的，所以「某一層改了名字／搬了位置，另一層還在呼叫
舊的」這種跨層接線斷裂，全部測綠也抓不到 —— 只有真的執行 `python main.py` 才會炸。
這支腳本反過來：不用任何替身，建真正的 `V2AppContext` + 每一頁 + 側邊欄 + 主視窗，
只驗證「組得起來、該在的在、砍掉的沒復活」，不驗證任何 UI 細節（那是其他腳本的事）。

## 涵蓋

- `PAGE_REGISTRY` 每一頁都 build 得起來，且 `show()` 過（卡片是在 showEvent 才建的）
- 側邊欄導覽項與 `PAGE_REGISTRY` 同步（key 與順序一致）
- `V2AppContext` 的 manager / service 欄位齊全
- 已移除的功能（浮動圖片 / 怪物重生 / 資源中心）沒有從任何一層復活
- 快捷鍵「技能」「指令」兩個命名空間的入口仍在
- `PreviewWindow`（主視窗）build 得起來
- 首次安裝路徑：空白 user 目錄會自建 `config_user.json` 與預設配置
- 建好所有頁面後切換配置不炸（跨頁 refresh 的接線）

## 不涵蓋

點了才會呼叫的東西。頁面是把 `self.app.xxx()` 包在 lambda 裡等使用者點，build
當下不會解析，所以「`AppCoreMixin` 砍了某個方法、某顆按鈕還在叫它」這支抓不到 ——
那要靠各頁自己的 verify 腳本去點。這支守的是 import / 建構 / 欄位層級的接線。

## 使用者資料

可寫入的使用者資料一律導到暫存目錄（見 `_redirect_user_data`），跑這支腳本不會動到
開發機上真正的 `config_user.json` / `profiles/` / `potion_saves/`。
`sounds/` 刻意不導 —— TTS 是「缺檔才生」，導到空目錄會每次重新合成 BOSS 語音，慢得
沒必要；行為與平常 `python main.py` 相同。
"""

from __future__ import annotations

# 腳本位於 verify/，專案根目錄要自己補進 sys.path 才 import 得到 src/
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import shutil  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402
import traceback  # noqa: E402

# Windows 主控台預設 cp950，編不出本檔輸出用到的字元（≈ ✓ ⚠ emoji…）。
# 少了這段，腳本會在 print 當下 UnicodeEncodeError 掛掉 —— 即使它要驗的
# 東西早就跑完而且是對的，照樣 exit 1。
try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402


_failures: list[str] = []


def check(label: str, got, expected):
    if got == expected:
        print(f"  OK   {label}")
    else:
        print(f"  FAIL {label}: got {got!r}, expected {expected!r}")
        _failures.append(label)


def fail(label: str, exc: BaseException):
    """build 失敗 —— 印出完整 traceback，才看得出是哪一層斷掉"""
    print(f"  FAIL {label}: {type(exc).__name__}: {exc}")
    traceback.print_exc()
    _failures.append(label)


# ════════════════════════════════════════════════════════════
# 使用者資料隔離
# ════════════════════════════════════════════════════════════

def _redirect_user_data(tmp_dir: str) -> None:
    """把會寫入的使用者資料導到 tmp_dir

    開發模式的 `helpers.user_data_path()` 解析的是 process CWD（＝專案根目錄），
    所以直接跑會讀寫開發者自己的設定。各模組都是 `from ... import user_data_path`，
    名字綁在 module global、呼叫時才查找 —— 因此改綁 module 上的名字即可生效，
    只要在建 `ConfigManager` 之前做。

    `ConfigManager` 一處就涵蓋 config_user.json / profiles/ / potion_saves/ /
    potion_autosave.json（全部走它的 `_user_path`）。自訂技能圖示（skill_icons/）
    不走 ConfigManager，而是 `helpers.custom_icon_path()` —— 那支在 helpers 內部
    呼叫 `user_data_path`，所以要改綁 helpers 上的名字。
    """
    import src.infrastructure.config_manager as config_manager_mod
    import src.infrastructure.helpers as helpers_mod

    redirect = lambda rel="": os.path.join(tmp_dir, rel)  # noqa: E731
    config_manager_mod.user_data_path = redirect
    helpers_mod.user_data_path = redirect

    # 開發模式下 config.json 與開發者自己的 user 資料同層，`ConfigManager` 會把那裡
    # 當「舊位置」整包複製到 user_dir（打包版升級用的 legacy 遷移，見 v4.10.2 事故）。
    # 複製不會動到原檔，但會讓這支腳本跟著開發者的個人設定跑，在別台機器上結果就不同。
    # 這裡關掉遷移，固定從出廠預設起跑；遷移本身由 verify_config_migration.py 覆蓋。
    config_manager_mod.ConfigManager._migrate_legacy_user_dir = (
        lambda self, legacy_dir: None
    )


# ════════════════════════════════════════════════════════════
# 檢查項
# ════════════════════════════════════════════════════════════

def test_page_registry_shape(registry):
    """註冊表本身：key 不重複、欄位齊全、砍掉的頁沒回來"""
    keys = [spec.key for spec in registry]
    print(f"  ..   頁面：{keys}")

    check("key 不重複", len(set(keys)), len(keys))
    check("浮動圖片頁已移除", "overlay" in keys, False)
    check("怪物重生頁已移除", "monster" in keys, False)
    check("資源中心頁已移除", "mapleworld" in keys, False)

    incomplete = [
        spec.key for spec in registry
        if not (spec.title and spec.icon and spec.tooltip and callable(spec.factory))
    ]
    check("每頁都有標題／圖示／tooltip／factory", incomplete, [])

    missing_icons = [
        spec.key for spec in registry
        if not os.path.isfile(os.path.join("src", "ui_v2", "icons", f"{spec.icon}.svg"))
    ]
    check("每頁的 lucide icon 檔都存在", missing_icons, [])


def test_context_backing(ctx):
    """V2AppContext 的 manager / service 欄位齊全"""
    for attr in (
        "config_manager", "skill_loader", "skill_manager", "skill_repo",
        "sound_manager", "skill_service", "hotkey_manager", "window_manager",
        "toast", "header",
    ):
        check(f"ctx.{attr} 存在", hasattr(ctx, attr), True)

    check("ctx.after 可呼叫", callable(getattr(ctx, "after", None)), True)


def test_removed_features_stay_removed(ctx):
    """浮動圖片 / 怪物重生 / 資源中心：各層都不該再有殘留"""
    check("ctx 無 overlay_manager", hasattr(ctx, "overlay_manager"), False)
    check("ctx 無 overlay_page", hasattr(ctx, "overlay_page"), False)
    check("ctx 無 monster_service", hasattr(ctx, "monster_service"), False)
    check("ctx 無 monster_page", hasattr(ctx, "monster_page"), False)
    check(
        "window_manager 無 trigger_monster",
        hasattr(ctx.window_manager, "trigger_monster"), False,
    )
    check(
        "hotkey_manager 無 _monster_card",
        hasattr(ctx.hotkey_manager, "_monster_card"), False,
    )
    # 資源中心連 import 都不該再成功（模組已刪）
    for mod in ("src.ui_v2.pages.mapleworld_page_v2",
                "src.ui_v2.pages.mapleworld_widgets_v2",
                "src.infrastructure.mapleworld_scanner"):
        try:
            __import__(mod)
            gone = False
        except ImportError:
            gone = True
        check(f"{mod} 已不存在", gone, True)


def test_hotkey_and_window_entry_points(ctx):
    """快捷鍵兩個命名空間 + 小窗排位的入口仍可用"""
    check(
        "hotkey_manager.begin_capture 可呼叫",
        callable(getattr(ctx.hotkey_manager, "begin_capture", None)), True,
    )
    check(
        "window_manager.trigger_skill 可呼叫",
        callable(getattr(ctx.window_manager, "trigger_skill", None)), True,
    )
    check(
        "指令快捷鍵查詢可用",
        callable(getattr(ctx.config_manager, "get_command_hotkey_target", None)), True,
    )
    try:
        check("_slot_ids() 回傳 list", isinstance(ctx.window_manager._slot_ids(), list), True)
    except Exception as e:  # noqa: BLE001
        fail("_slot_ids() 可跑", e)


def test_first_install_creates_user_data(ctx, tmp_dir):
    """空白 user 目錄 → 自建 config_user.json 與出廠預設配置"""
    check(
        "自建 config_user.json",
        os.path.isfile(os.path.join(tmp_dir, "config_user.json")), True,
    )
    profiles = ctx.config_manager.list_profiles()
    # 剛好一個 ⇒ 確實是出廠預設，沒有從開發機帶進任何個人資料
    check("只有出廠預設一個配置", len(profiles), 1)
    check(
        "current_profile 指向存在的配置",
        ctx.config_manager.get_current_profile() in profiles, True,
    )
    check(
        "沒有帶進開發機的練功紀錄",
        os.path.exists(os.path.join(tmp_dir, "potion_autosave.json")), False,
    )


def test_every_page_builds(registry, ctx, parent) -> dict:
    """每一頁都 build + show（showEvent 才真正建卡片）"""
    pages: dict = {}
    qapp = QApplication.instance()
    for spec in registry:
        try:
            page = spec.factory(parent, ctx)
            page.show()
            qapp.processEvents()
            pages[spec.key] = page
            check(f"頁面 build：{spec.key}（{spec.title}）", isinstance(page, QWidget), True)
        except Exception as e:  # noqa: BLE001
            fail(f"頁面 build：{spec.key}（{spec.title}）", e)
    return pages


def test_sidebar_matches_registry(registry, parent):
    """側邊欄導覽項與註冊表同步"""
    try:
        from src.ui_v2.sidebar_v2 import SidebarV2

        sidebar = SidebarV2(parent, on_change=lambda *_: None)
        check(
            "側邊欄導覽項 key 與順序同註冊表",
            list(sidebar._items.keys()), [spec.key for spec in registry],
        )
    except Exception as e:  # noqa: BLE001
        fail("側邊欄 build", e)


def test_switch_profile_after_pages_built(ctx, pages):
    """建好所有頁面後切換配置 —— 跨頁 refresh 的接線不得斷"""
    if not pages:
        return
    try:
        ctx.switch_profile(ctx.config_manager.get_current_profile())
        QApplication.instance().processEvents()
        check("切換配置後各頁仍在", len(pages) > 0, True)
    except Exception as e:  # noqa: BLE001
        fail("切換配置", e)


def test_main_window_builds():
    """PreviewWindow 自己會建一份 V2AppContext —— 整支 main_v2 的組裝路徑"""
    try:
        import main_v2

        window = main_v2.PreviewWindow()
        QApplication.instance().processEvents()
        check("主視窗 build", isinstance(window, QWidget), True)
        window.close()
    except Exception as e:  # noqa: BLE001
        fail("主視窗 build", e)


# ════════════════════════════════════════════════════════════

def main():
    tmp_dir = tempfile.mkdtemp(prefix="skill_tracker_wiring_")
    qapp = QApplication.instance() or QApplication(sys.argv)
    try:
        _redirect_user_data(tmp_dir)

        from src.ui_v2.page_registry import PAGE_REGISTRY

        print("── 頁面註冊表 ──")
        test_page_registry_shape(PAGE_REGISTRY)

        print("── V2AppContext ──")
        try:
            import main_v2

            ctx = main_v2.V2AppContext()
        except Exception as e:  # noqa: BLE001
            fail("V2AppContext build", e)
            print("\nV2AppContext 建不起來，後續檢查無法進行。")
            sys.exit(1)
        check("V2AppContext build", True, True)

        test_context_backing(ctx)

        print("── 已移除的功能 ──")
        test_removed_features_stay_removed(ctx)

        print("── 快捷鍵 / 小窗入口 ──")
        test_hotkey_and_window_entry_points(ctx)

        print("── 首次安裝 ──")
        test_first_install_creates_user_data(ctx, tmp_dir)

        print("── 每一頁 build ──")
        parent = QWidget()
        pages = test_every_page_builds(PAGE_REGISTRY, ctx, parent)

        print("── 側邊欄 ──")
        test_sidebar_matches_registry(PAGE_REGISTRY, parent)

        print("── 切換配置 ──")
        test_switch_profile_after_pages_built(ctx, pages)

        print("── 主視窗 ──")
        test_main_window_builds()

        print()
        if _failures:
            print(f"FAILURES: {len(_failures)}")
            for f in _failures:
                print(f"  - {f}")
            sys.exit(1)
        print("All checks passed.")
        sys.exit(0)
    finally:
        del qapp
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
