# 參考來源 — hsin-dev-notes

本專案開發時請同時參考 `~/Desktop/gitlab/hsin-dev-notes/`（個人跨專案知識庫）。對話開始時依需要讀以下檔案：

- `_global/rules.md` — 全域長期指令（語言、回覆風格、版本驗證、debug 流程；最高優先）
- `python/conventions.md` — Python 共通寫法慣例（型別 hint、命名、logging、try/except）
- `python/errors.md` — Python 踩坑紀錄（遇錯先查）

## 本專案版本（以 requirements.txt / spec 為準）

| 項目 | 版本 | 備註 |
|------|------|------|
| Python | 3.10+ | 用新型別語法（`list[T]` / `X \| None`） |
| PySide6 | 6.10.2 | GUI 主框架 |
| Pillow | 12.2.0 | 圖片處理 |
| requests | 2.32.5 | 僅用於更新檢查（同步即可） |
| pynput | 1.7.6 | 全域鍵盤監聽（daemon thread） |
| 打包 | PyInstaller 6.17.0 | `skill_tracker.spec`；**必須在乾淨 venv 裡打包**，見 `docs/RELEASE.md` |

版本全部用 `==` 鎖死（含 ruff / pyinstaller / pytest）。要升級就改 requirements
再重建 venv，不要在 venv 裡 `pip install` 別的套件 —— PyInstaller 的 hook 會把環境裡
無關的套件也收進產物。

## 與 dev-notes 的差異 / 限制

dev-notes/python 預設是**爬蟲 / Worker 專案**（Playwright + httpx + bs4 + asyncio）。本專案是 **PySide6 GUI 桌面應用**，形態不同，**以下不適用**：

- `scrape_<platform>` 模組規範、`_price_utils.py` 等 scraper helper
- Playwright `timeout=15_000` / httpx `timeout=15` 約定
- `asyncio.gather(*tasks, return_exceptions=True)` async scraper 模板
- 「改用 `httpx`、棄用 `requests`」的建議 — 本專案僅做版本檢查，同步 `requests` 已足夠

**仍適用**：

- 型別 hint 用 Python 3.10+ 新語法（`list[T]` / `X | None`，禁用 `typing.List/Optional`）
- 命名規範（snake_case 模組、PascalCase 類別、`_` 前綴內部 helper）
- Logging 用 lazy `%` 格式（**不用 f-string**），module level 宣告 logger，錯誤用 `logger.exception()`
- `try/except Exception`，不裸 `except`
- 版本驗證三步驟（任何具體版本號都先驗證，不可憑記憶）
- 不主動重構與當前需求無關的程式碼

## 對話結束時

依 dev-notes/_global/rules.md 規則，主要任務完成後**主動提議**：本次重點是否寫入 `~/Desktop/gitlab/hsin-dev-notes/_global/session-log.md`（Python 踩坑解法則寫 `python/errors.md`）。skill_tracker 本身的開發紀錄不寫進 dev-notes。


# 技能追蹤器 開發規範

@docs/PROJECT.md
@docs/CODE_STYLE.md
@docs/ARCHITECTURE.md
@docs/DATA_FORMAT.md
@docs/RELEASE.md
