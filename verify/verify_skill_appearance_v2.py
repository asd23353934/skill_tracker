"""
技能外觀（自訂名稱 / 圖片）驗證腳本

執行：`python verify/verify_skill_appearance_v2.py` —— 全部通過時 exit code = 0

## 守什麼

重點是**「改完所有配置都會一併更新」**：名稱與圖示存在 config_user.json 的 settings
（全域），不是 profiles/（每配置）。所以這支腳本在真的 `V2AppContext` 上改外觀、
切配置、再確認改動還在 —— 用替身測不到這件事，因為替身不會真的換配置檔。

一併覆蓋每一層的同步（任何一層漏接，畫面上就會出現「卡片改了、小窗沒改」這種半套）：

- 持久化：config_user.json 的 skill_name_overrides / skill_icon_overrides
- `SkillLoader.skills`（倒數小窗持有的同一個 dict）
- `SkillRepository`（「念名稱」TTS 的名稱來源）
- `SkillPixmapCache.skill_image_paths`（圖示落在 skill_icons/ 而非 images/）
- 各配置內指向「舊名稱語音檔」的音效覆寫會跟著改名
- 還原預設會回到 config.json 的出廠值並刪掉轉存的圖檔
- 三個入口（卡片鉛筆鈕 / 卡片名稱 / 詳細設定）都接得到同一個對話框

## 使用者資料

全部導到暫存目錄，不會動到開發機上的 config_user.json / profiles/ / skill_icons/。
"""

from __future__ import annotations

# 腳本位於 verify/，專案根目錄要自己補進 sys.path 才 import 得到 src/
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import json  # noqa: E402
import shutil  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402
import traceback  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

from PIL import Image  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402


_failures: list[str] = []


def check(label: str, got, expected):
    if got == expected:
        print(f"  OK   {label}")
    else:
        print(f"  FAIL {label}: got {got!r}, expected {expected!r}")
        _failures.append(label)


def fail(label: str, exc: BaseException):
    print(f"  FAIL {label}: {type(exc).__name__}: {exc}")
    traceback.print_exc()
    _failures.append(label)


def _redirect_user_data(tmp_dir: str) -> None:
    """使用者資料導到 tmp_dir（同 verify_app_wiring 的做法）"""
    import src.infrastructure.config_manager as config_manager_mod
    import src.infrastructure.helpers as helpers_mod

    redirect = lambda rel="": os.path.join(tmp_dir, rel)  # noqa: E731
    config_manager_mod.user_data_path = redirect
    helpers_mod.user_data_path = redirect
    config_manager_mod.ConfigManager._migrate_legacy_user_dir = (
        lambda self, legacy_dir: None
    )


def _make_source_image(path: str, size=(300, 180)) -> str:
    """產一張來源圖片（刻意非方形且大於 MAX_EDGE，順便驗縮放與長寬比）"""
    Image.new("RGBA", size, (200, 40, 90, 255)).save(path)
    return path


def _read_user_settings(tmp_dir: str) -> dict:
    with open(os.path.join(tmp_dir, "config_user.json"), encoding="utf-8") as f:
        return json.load(f).get("settings", {})


# ════════════════════════════════════════════════════════════
# 檢查項
# ════════════════════════════════════════════════════════════

def test_name_override_all_layers(ctx, sid: str, factory_name: str):
    """改名 → 元資料 / repo / 設定檔三邊一致"""
    ctx.set_skill_appearance(sid, name="測試名稱")

    check("loader 名稱已更新",
          ctx.skill_loader.get_skill(sid)["name"], "測試名稱")
    check("repo 名稱已更新（念名稱 TTS 的來源）",
          ctx.skill_repo.get(sid).name, "測試名稱")
    check("SkillService 念名稱的檔名跟著改",
          ctx.skill_service.name_tts_sound(sid, alert=False), "tts_測試名稱.wav")
    check("覆寫寫進 settings",
          ctx.config_manager.get_skill_name_overrides().get(sid), "測試名稱")
    check("出廠名稱仍查得到（還原預設要用）",
          ctx.config_manager.get_factory_appearance(sid)[0], factory_name)


def test_name_override_is_global(ctx, sid: str, tmp_dir: str):
    """換配置後名稱不變 —— 這就是「所有配置一併更新」的本體"""
    cm = ctx.config_manager
    ok = ctx.create_profile("外觀測試配置")
    check("建立第二個配置", ok, True)
    ctx.switch_profile("外觀測試配置")
    check("已切到第二個配置", cm.get_current_profile(), "外觀測試配置")
    check("切配置後名稱仍是自訂的",
          ctx.skill_loader.get_skill(sid)["name"], "測試名稱")

    settings = _read_user_settings(tmp_dir)
    check("名稱存在全域 settings（不在 profile）",
          settings.get("skill_name_overrides", {}).get(sid), "測試名稱")
    profile = cm.load_profile("外觀測試配置")
    check("profile 內沒有名稱欄位",
          any("name" in str(k) for k in profile), False)


def test_icon_import(ctx, sid: str, tmp_dir: str, source: str):
    """換圖 → 轉存進 skill_icons/、縮到 128px、各層指向新檔"""
    from src.infrastructure.skill_icon_store import MAX_EDGE

    ok = ctx.set_skill_appearance(sid, icon_source=source)
    check("換圖回報成功", ok, True)

    meta = ctx.skill_loader.get_skill(sid)
    check("元資料標記為自訂圖示", meta.get("icon_custom"), True)
    filename = meta.get("icon")
    check("檔名有副檔名 .png", str(filename).endswith(".png"), True)

    dest = os.path.join(tmp_dir, "skill_icons", filename)
    check("圖檔落在 skill_icons/", os.path.isfile(dest), True)
    with Image.open(dest) as img:
        check("縮到最長邊 128px", max(img.size), MAX_EDGE)
        check("維持長寬比（不壓成正方形）", img.size[0] == img.size[1], False)

    check("圖片快取改指向 skill_icons/",
          os.path.normcase(ctx.skill_manager.skill_image_paths[sid]),
          os.path.normcase(dest))
    check("覆寫寫進 settings",
          ctx.config_manager.get_skill_icon_overrides().get(sid), filename)
    check("解得出 pixmap（快取已 invalidate，會重讀新檔）",
          ctx.skill_manager.qpixmaps_card.get(sid) is not None, True)


def test_icon_is_global(ctx, sid: str, tmp_dir: str):
    """換圖同樣跨配置"""
    before = ctx.skill_loader.get_skill(sid)["icon"]
    ctx.switch_profile("預設配置")
    check("切回原配置後圖示仍是自訂的",
          ctx.skill_loader.get_skill(sid)["icon"], before)
    settings = _read_user_settings(tmp_dir)
    check("圖示存在全域 settings",
          settings.get("skill_icon_overrides", {}).get(sid), before)


def test_reset(ctx, sid: str, tmp_dir: str, factory_name: str, factory_icon: str):
    """還原預設 → 回出廠名稱與圖示，轉存的圖檔一併刪除"""
    old_file = ctx.config_manager.get_skill_icon_overrides().get(sid)
    ctx.set_skill_appearance(sid, name="", reset_icon=True)

    meta = ctx.skill_loader.get_skill(sid)
    check("名稱回到出廠值", meta["name"], factory_name)
    check("圖示回到出廠值", meta["icon"], factory_icon)
    check("不再標記自訂圖示", meta.get("icon_custom"), None)
    check("名稱覆寫已移除",
          sid in ctx.config_manager.get_skill_name_overrides(), False)
    check("圖示覆寫已移除",
          sid in ctx.config_manager.get_skill_icon_overrides(), False)
    check("轉存的圖檔已刪除",
          os.path.exists(os.path.join(tmp_dir, "skill_icons", old_file or "_")), False)
    check("圖片快取改回 images/",
          "skill_icons" in ctx.skill_manager.skill_image_paths[sid], False)


def test_retarget_profile_sounds(ctx, sid: str):
    """改名後，各配置裡指向舊名稱語音檔的音效覆寫會一起換"""
    from src.domain.services import tts_filename_for

    cm = ctx.config_manager
    factory_name = cm.get_factory_appearance(sid)[0]
    old_file = tts_filename_for(factory_name)

    # 另一個配置：明確寫入「念名稱」的 TTS 檔（有全域自訂語音時會這樣存）
    other = cm.load_profile("外觀測試配置") or {}
    other.setdefault("sound_overrides", {})[sid] = old_file
    cm.save_profile("外觀測試配置", other)
    # 當前配置也放一份，驗記憶體內的狀態有跟著改
    ctx.skill_sound_overrides[sid] = old_file

    ctx.set_skill_appearance(sid, name="改名後")

    new_file = tts_filename_for("改名後")
    check("當前配置的音效覆寫已換成新名稱",
          ctx.skill_sound_overrides.get(sid), new_file)
    reloaded = cm.load_profile("外觀測試配置") or {}
    check("其他配置的音效覆寫也換了",
          reloaded.get("sound_overrides", {}).get(sid), new_file)

    # 收尾：還原，免得影響後續檢查
    ctx.skill_sound_overrides.pop(sid, None)
    ctx.set_skill_appearance(sid, name="")


def test_malicious_override_dropped(ctx):
    """config_user.json 使用者改得到 —— 帶路徑的圖示檔名要被丟棄"""
    cm = ctx.config_manager
    cm.set_settings("skill_icon_overrides", {
        "evil1": "../../../windows/system32/calc.exe",
        "evil2": "sub/dir.png",
        "evil3": "..",
        "ok":    "fine.png",
    })
    kept = cm.get_skill_icon_overrides()
    check("path traversal 被丟棄", sorted(kept), ["ok"])

    cm.set_settings("skill_name_overrides", {"a": "   ", "b": 123, "c": "有效"})
    check("空白 / 非字串名稱被丟棄",
          sorted(cm.get_skill_name_overrides()), ["c"])

    # 收尾
    cm.set_settings("skill_icon_overrides", {})
    cm.set_settings("skill_name_overrides", {})
    cm.save()


def test_name_length_cap(ctx, sid: str):
    """超長名稱截斷到上限（檔名會含名稱，念起來也太長）"""
    cap = ctx.config_manager.SKILL_NAME_MAX_LEN
    ctx.set_skill_appearance(sid, name="一" * (cap + 10))
    check("名稱截斷到上限",
          len(ctx.skill_loader.get_skill(sid)["name"]), cap)
    ctx.set_skill_appearance(sid, name="")


class _StubDialog:
    """替掉真的對話框：記下被開啟過，`exec()` 立刻返回（不卡住 offscreen 事件圈）"""
    opened: list[tuple] = []

    def __init__(self, *args, **kwargs):
        type(self).opened.append((args, kwargs))

    def exec(self):
        return 0

    def show(self):
        return None


def test_card_entry_points(ctx, sid: str, parent):
    """技能卡：鉛筆鈕 / 名稱 label 真的點得開外觀對話框，且卡片能就地重繪"""
    import src.ui_v2.pages.skill_card_v2 as card_mod
    from src.ui_v2.pages.skill_card_v2 import SkillCardV2
    from src.ui_v2.theme_v2 import V2Theme as T

    from PySide6.QtWidgets import QApplication, QVBoxLayout

    # 真的擺進一個顯示中的容器：浮動鈕的位置是從 layout 後的 geometry 算的，
    # 沒跑過 layout 會全部是 (0,0)，量出來的東西沒有意義
    meta = ctx.skill_loader.get_skill(sid)
    host = QWidget()
    lay = QVBoxLayout(host)
    card = SkillCardV2(host, ctx, sid, meta, T.ORANGE)
    lay.addWidget(card)
    host.resize(360, 160)
    host.show()
    QApplication.processEvents()

    check("卡片有鉛筆鈕", hasattr(card, "_edit_btn"), True)
    # isHidden（而非 isVisible）：驗的是「有沒有被顯式 show 出來」
    check("鉛筆鈕預設收起（滑過才浮出）", card._edit_btn.isHidden(), True)

    # hover：離屏環境沒有真的游標，只假造 underMouse，其餘走真的邏輯
    def _hover(widget, on):
        widget.underMouse = lambda: on

    _hover(card._icon_badge, True)
    _hover(card._name_lbl, False)
    _hover(card._edit_btn, False)
    card._sync_edit_btn()
    check("滑過圖示 → 鉛筆鈕浮出", card._edit_btn.isHidden(), False)

    # 位置：壓著圖示右緣，但不蓋到名稱的第一個字
    btn = card._edit_btn.geometry()
    badge_left = card._icon_badge.parentWidget().mapTo(
        card, card._icon_badge.geometry().topLeft()).x()
    badge_right = badge_left + card._icon_badge.width()
    name_left = card._name_lbl.parentWidget().mapTo(
        card, card._name_lbl.geometry().topLeft()).x()
    check("鉛筆鈕壓在圖示右緣", btn.left() < badge_right, True)
    check("鉛筆鈕不蓋到名稱", btn.right() <= name_left, True)
    check("滑過時名稱轉橘（提示可點）",
          card._name_lbl.palette().color(
              card._name_lbl.foregroundRole()).name().lower(), T.ORANGE.lower())

    _hover(card._icon_badge, False)
    _hover(card._name_lbl, True)
    card._sync_edit_btn()
    check("滑過名稱 → 鉛筆鈕仍在", card._edit_btn.isHidden(), False)

    _hover(card._name_lbl, False)
    card._sync_edit_btn()
    check("都沒滑過 → 鉛筆鈕收起", card._edit_btn.isHidden(), True)

    # 走真的事件路徑一次（eventFilter → singleShot → _sync_edit_btn），
    # 直接呼叫 _sync_edit_btn 測不到事件過濾器本身有沒有接上
    from PySide6.QtCore import QEvent

    _hover(card._name_lbl, True)
    QApplication.sendEvent(card._name_lbl, QEvent(QEvent.Type.Enter))
    QApplication.processEvents()
    check("Enter 事件經 eventFilter 浮出鉛筆鈕", card._edit_btn.isHidden(), False)

    _hover(card._name_lbl, False)
    QApplication.sendEvent(card._name_lbl, QEvent(QEvent.Type.Leave))
    QApplication.processEvents()
    check("Leave 事件經 eventFilter 收起鉛筆鈕", card._edit_btn.isHidden(), True)

    # 真的點下去，確認接到的是外觀對話框（只驗接線，不開真的 modal）
    real = card_mod.SkillAppearanceDialogV2
    card_mod.SkillAppearanceDialogV2 = _StubDialog
    try:
        _StubDialog.opened = []
        card._edit_btn.click()
        check("點鉛筆鈕開外觀對話框", len(_StubDialog.opened), 1)

        _StubDialog.opened = []
        card._name_lbl._on_click()
        check("點名稱開外觀對話框", len(_StubDialog.opened), 1)
        check("帶著正確的 skill_id",
              _StubDialog.opened[0][0][2] if _StubDialog.opened else None, sid)
    finally:
        card_mod.SkillAppearanceDialogV2 = real

    check("圖示點擊仍是「開始倒數」（沒被外觀入口挪用）",
          card._icon_badge._on_click == card._on_trigger, True)

    # 就地重繪：改名後卡片不必整頁 rebuild
    ctx.set_skill_appearance(sid, name="卡片改名")
    card.refresh_appearance()
    check("卡片名稱已就地更新", card._name_lbl.text(), "卡片改名")
    ctx.set_skill_appearance(sid, name="")
    host.deleteLater()


def test_dialog_builds(ctx, sid: str, parent):
    """外觀對話框與詳細設定（第三個入口）都 build 得起來"""
    from src.ui_v2.dialogs.skill_appearance_dialog_v2 import SkillAppearanceDialogV2
    from src.ui_v2.dialogs.skill_detail_dialog_v2 import SkillDetailDialogV2

    try:
        dlg = SkillAppearanceDialogV2(parent, ctx, sid)
    except Exception as e:  # noqa: BLE001
        fail("外觀對話框 build", e)
        return
    check("外觀對話框 build", True, True)
    check("名稱欄帶入現值",
          dlg._name_edit.text(), ctx.skill_loader.get_skill(sid)["name"])
    check("名稱欄有長度上限",
          dlg._name_edit.maxLength(), ctx.config_manager.SKILL_NAME_MAX_LEN)
    check("沒有自訂圖示時「還原圖片」停用",
          dlg._reset_icon_btn.isEnabled(), False)
    check("沒有自訂名稱時「還原」停用",
          dlg._reset_name_btn.isEnabled(), False)
    dlg._name_edit.setText("改一下")
    check("改了名稱後「還原」可按",
          dlg._reset_name_btn.isEnabled(), True)
    dlg.deleteLater()

    try:
        detail = SkillDetailDialogV2(parent, ctx, sid)
    except Exception as e:  # noqa: BLE001
        fail("詳細設定 build", e)
        return
    check("詳細設定 build", True, True)
    check("詳細設定有外觀入口",
          callable(getattr(detail, "_open_appearance", None)), True)
    check("外觀說明標明所有配置共用",
          "所有配置共用" in detail._appearance_lbl.text(), True)
    detail.deleteLater()


def test_live_window_follows(ctx, sid: str):
    """已開著的倒數小窗：名稱即時跟著改，圖片有重載入口"""
    wm = ctx.window_manager
    check("window_manager 有換圖入口",
          callable(getattr(wm, "refresh_window_icon", None)), True)

    wm.create_permanent_window(sid)
    win = wm.active_windows.get(sid)
    if win is None:
        check("建得起小窗", False, True)
        return
    check("小窗持有的是 SkillLoader 內的同一個 dict",
          win.skill is ctx.skill_loader.get_skill(sid), True)

    ctx.set_skill_appearance(sid, name="小窗改名")
    check("小窗讀到新名稱（hover 提示用）", win.skill["name"], "小窗改名")
    check("換圖入口可呼叫（不拋例外）",
          wm.refresh_window_icon(sid) is None, True)

    ctx.set_skill_appearance(sid, name="")
    win.close()


def main():
    tmp_dir = tempfile.mkdtemp(prefix="skill_tracker_appearance_")
    qapp = QApplication.instance() or QApplication(sys.argv)
    try:
        _redirect_user_data(tmp_dir)

        print("── V2AppContext ──")
        try:
            import main_v2

            ctx = main_v2.V2AppContext()
        except Exception as e:  # noqa: BLE001
            fail("V2AppContext build", e)
            sys.exit(1)
        check("V2AppContext build", True, True)

        sid = next(iter(ctx.skill_loader.get_all_skills()))
        factory_name, factory_icon = ctx.config_manager.get_factory_appearance(sid)
        print(f"  ..   受測技能：{sid} / {factory_name} / {factory_icon}")

        source = _make_source_image(os.path.join(tmp_dir, "source.png"))

        print("── 名稱覆寫 ──")
        test_name_override_all_layers(ctx, sid, factory_name)

        print("── 名稱是全域的（切配置仍在）──")
        test_name_override_is_global(ctx, sid, tmp_dir)

        print("── 圖示覆寫 ──")
        test_icon_import(ctx, sid, tmp_dir, source)

        print("── 圖示是全域的 ──")
        test_icon_is_global(ctx, sid, tmp_dir)

        print("── 還原預設 ──")
        test_reset(ctx, sid, tmp_dir, factory_name, factory_icon)

        print("── 改名連動各配置的音效覆寫 ──")
        test_retarget_profile_sounds(ctx, sid)

        print("── 不合法的覆寫值 ──")
        test_malicious_override_dropped(ctx)
        test_name_length_cap(ctx, sid)

        print("── 入口：技能卡 ──")
        parent = QWidget()
        test_card_entry_points(ctx, sid, parent)

        print("── 入口：對話框 ──")
        test_dialog_builds(ctx, sid, parent)

        print("── 已開著的倒數小窗 ──")
        test_live_window_follows(ctx, sid)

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
