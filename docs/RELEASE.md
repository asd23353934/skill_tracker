# 版本管理與發布

## 打包環境 — 必須是乾淨 venv

`release.py` 的第一道前置檢查就是這個，不在 venv 裡會直接擋下。第一次設定：

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt -r requirements-dev.txt
```

兩個 requirements 檔的版本**全部用 `==` 鎖死**，所以這個環境在哪台機器重建都一樣。
升級套件的流程是：改 requirements 的版本 → 重建 venv → 跑 `tests/` 與 `verify/` → 再發布。

**不要在這個 venv 裡 `pip install` 別的東西。** PyInstaller 的 hook 會掃環境裡裝了什麼，
把它判斷「可能用得到」的套件一併收進產物 —— 跟本專案有沒有 import 無關。
v4.20.1 就是從裝了 112 個套件的全域環境打包，夾帶了解壓後 25.8 MB 的 numpy
（別的專案裝的，本專案一行都沒 import）。前置檢查會列出 requirements 沒宣告的套件當警告。

## 發布 — 只有一條路

```bash
python release.py
```

`release.py` 是**唯一**的打包入口，從前置檢查跑到產出 ZIP，中間沒有需要人工介入
的步驟。不要手動去跑底下的個別步驟 —— 流程分散正是 v4.10.2 事故的成因。

發布前先跑：

```bash
python bump_version.py
```

（版本遞增是決策，刻意留在流程外；`release.py` 會印出即將發布的版本號。）

### release.py 做了什麼

| 步驟 | 內容 |
|------|------|
| 1. 前置檢查 | **在 venv 裡且套件版本與 requirements 相符**、images/ 有圖示、icon.ico 存在、**所有 .ps1 帶 UTF-8 BOM**、沒有殘留的 `config.json.dev_backup`、列出 dist/ 內待排除的使用者資料、**ruff 慣例檢查**（沒裝 ruff 也算失敗） |
| 2. strip | `config.json` 的 user 可變區重設為出廠預設並加上 `_user_data_stripped` 標記 |
| 3. build | `pyinstaller skill_tracker.spec` |
| 4. restore | 還原 `config.json` —— 放在 `finally`，**build 失敗也一定會還原** |
| 5. zip | 排除所有使用者資料，壓完回讀 ZIP 驗證；驗出使用者資料就刪檔並中止；最後掃描孤兒檔 |

選項：`--no-build` 跳過 PyInstaller，直接用現有 `dist/` 重新打包。

### 為什麼要有這些防護

v4.10.2 的事故：使用者資料當時寫在 PyInstaller 的 `_internal/`，開發者在 `dist/`
跑 exe 驗證後生成的 `config_user.json`（全預設值）被打包進 ZIP，
`update_launcher.ps1` 解壓時逐檔覆寫，使用者的設定全被打回預設。

現在有三道獨立防線：

1. **落點**：使用者資料一律放執行檔同層，`ConfigManager` 的 `user_dir` 預設就是
   正確位置（省略參數不會退回舊的危險落點）
2. **打包排除**：`zip_release.py` 依 `helpers.USER_DATA_FILES` / `USER_DATA_DIRS` 排除
   —— 另外 `sounds/` 不是整個複製，只帶 `release_sound_filenames()` 算出來的出廠清單
   （內建音效 + 依 `config.json` 推導的 312 個 TTS）。那個目錄同時是使用者放自訂
   音效的地方，整包複製等於把開發機的使用痕跡發給所有人：v4.20.3 就夾帶了 16 個
   自訂語音／改名殘留和 1 個開發者自己匯入的 MP3，同時少掉前一版帶過的 4 個 ——
   每次打包帶什麼都不一樣，而且沒有人決定過。
3. **產物驗證**：壓完回讀 ZIP，驗出使用者資料就刪檔、中止發布

> **新增任何一種使用者可寫檔案時，必須同步加進 `src/infrastructure/helpers.py` 的
> `USER_DATA_FILES` / `USER_DATA_DIRS`。** 那是單一來源，漏加就會重演同一個 bug。

---

## 孤兒檔 — 刪掉的檔案不會從使用者機器上消失

`update_launcher.ps1` 的兩條解壓路徑都**只覆寫、不刪除**：

- `Expand-ZipFast` → `ZipFileExtensions::ExtractToFile(entry, target, $true)`
- fallback 的 `Expand-Archive -Force`

兩者都只處理 ZIP 裡有的 entry，解壓前也沒有清空 `_internal/` 的步驟。所以
**任何從 ZIP 裡消失的檔案，都會永久留在靠自動更新升上來的使用者機器上**
（乾淨安裝不受影響）。

分清楚哪些會留下：

| 類型 | 打包後的落點 | 刪掉後會留下嗎 |
|------|--------------|----------------|
| `.py` 原始碼 | 編進 exe 內的單一 PYZ | **不會**，整塊換新 |
| `images/*.png` | `_internal/` 散檔（spec 的 `datas`） | **會** |
| `src/ui_v2/icons/*.svg` | 同上 | **會** |
| `sounds/*` | exe 同層 | **會** |
| PySide6 / Python runtime DLL | `_internal/` 散檔 | **會**（升 PySide6 時量最大） |

所以砍掉一整頁（`*_page_v2.py` + manager）不會留下任何痕跡，但**跟著砍掉的圖示
和音效會**。

### 掃描

`zip_release.py` 在 ZIP 通過使用者資料驗證後，自動比對
`release_manifest.json`（上次發布記錄的產物清單，入版控）列出這次消失的檔案。

**只報告，不阻擋** —— 刪檔多半是故意的，重點是看得見。

> 套用 `sounds/` 篩選後的第一次發布，會報出一批「消失」的 `tts_*.wav`（上一版
> 夾帶、這一版不再帶的那些）。那是預期內的一次性落差，不是誤刪。
真的想清乾淨只有一條路：
請使用者重新下載完整 ZIP 解到新資料夾。

基準是「上次**發布**時記錄的清單」，不保證剛好是前一個版本號；報告會印出它比的
是哪一版。manifest 只在 ZIP 通過全部驗證後才更新，中止的發布不會污染基準。

單獨跑（只掃描、不寫入基準）：

```bash
python scripts/scan_orphan_files.py dist/skill_tracker_v4.18.0.zip
```

---

## 版本管理

- 版本號唯一定義在 `version.py` 的 `VERSION` 變數
- `version.py` 也提供 `get_version()`、`get_changelog()` 等工具函數
- Changelog 格式: emoji 標記 (🎉 新版 / ✨ 功能 / 🐛 修復 / ✅ 任務)
- 使用 `bump_version.py` 自動遞增版本

---

## 開發常用指令

```bash
# 執行
python main.py

# 安裝依賴（開發工具 ruff 在 requirements-dev.txt）
pip install -r requirements.txt -r requirements-dev.txt

# 慣例檢查（規則見 pyproject.toml / docs/CODE_STYLE.md）
python -m ruff check .

# 跑單元測試（純邏輯層：domain / infrastructure）
python -m pytest tests/ -v
```

UI 層以 `verify/` 底下的腳本驗證（各自獨立執行，全綠 exit 0）：

```bash
python verify/verify_skill_page_v2.py
```

一律從專案根目錄執行；腳本自己會把根目錄補進 `sys.path`。

### 改動跨層時務必跑這支

```bash
python verify/verify_app_wiring.py
```

`tests/` 與其他 `verify/` 腳本都用 fake / MagicMock 當 app 替身測單一元件，替身是照
「當下的介面」寫的 —— 所以某一層改名或搬家、另一層還在呼叫舊的，這類接線斷裂全部
測綠也抓不到，只有真的開 app 才會炸。`verify_app_wiring.py` 不用任何替身，建真正的
`V2AppContext` + 每一頁 + 側邊欄 + 主視窗，專門守這一塊。

新增 / 移除頁面、改 `AppCoreMixin` 的欄位或方法、動 `page_registry.py`、
搬 manager 的位置之後都該跑一次。它把使用者資料導到暫存目錄，不會動到你自己的
`config_user.json` / `profiles/`，也不依賴你本機的設定。

---

## 個別步驟（僅供除錯，正常發布不要單獨跑）

`release.py` 內部會依序呼叫這些；單獨跑的唯一時機是流程中斷後要手動收尾。

```bash
# strip / restore config.json 的 user 可變區
python scripts/strip_config_for_release.py
python scripts/strip_config_for_release.py --restore

# 打包
pyinstaller skill_tracker.spec

# 壓縮為 ZIP（含使用者資料排除 + 產物驗證）
python zip_release.py
```

⚠️ strip 之後若沒 restore，`config.json` 會留在出廠預設狀態被 commit 掉。
`release.py` 用 `finally` 保證還原，手動跑就得自己記得。
