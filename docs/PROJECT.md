# 技能追蹤器 — 專案概要

## 簡介

**技能追蹤器 (Skill Tracker)** — Artale 楓之谷技能冷卻追蹤工具。
Python 3 + PySide6 GUI 桌面應用，支援 PyInstaller 打包為 exe。

## 技術棧

- **GUI**: PySide6 (QMainWindow, QWidget, QSS 樣式)
- **圖片**: Pillow (PIL)
- **快捷鍵**: pynput (全域鍵盤監聽)
- **HTTP**: requests (更新檢查)
- **音效**: winsound + Windows MCI (支援 MP3/WAV)
- **打包**: PyInstaller (`skill_tracker.spec`)

## 專案結構

```
main.py                  # 入口（薄 wrapper — 佔 single instance 鎖後委派給 main_v2）
main_v2.py               # V2 入口（紫色漸層 dashboard，正式 UI）
version.py               # 版本號 (VERSION = "x.y.z")
config.json              # 靜態：skills / items 元資料（tracked）
config_user.json         # 可變：settings（gitignored，ConfigManager 自建）
profiles/                # 使用者配置檔 JSON（gitignored）
skill_icons/             # 使用者自訂的技能圖示（gitignored；exe 同層，更新不覆蓋）
images/                  # 技能 / BOSS / 道具圖示（出廠，隨 ZIP 更新）
sounds/                  # 音效檔案
icon.ico / icon.png      # app icon（.ico 給 exe；.png 給 V2 sidebar logo）
release.py               # 發布單一入口（前置檢查→strip→build→restore→zip；唯一該跑的打包指令）
release_manifest.json    # 上次發布的產物清單（入版控）；供孤兒檔掃描比對，由 zip_release.py 自動更新
scripts/
  strip_config_for_release.py  # release 前清 config.json 內可變區（--restore 還原）；由 release.py 呼叫
  scan_orphan_files.py         # 比對 release_manifest.json，列出這次從 ZIP 消失、
                               #   會永久留在使用者機器上的檔案（解壓只覆寫不刪檔）；由 zip_release.py 呼叫
  gen_job_skill_icons.py       # 補齊玩家技能缺少的 placeholder 圖示（職業色塊 + 技能名首字；已存在不覆蓋）
  gen_skill_tts.py             # 補齊出廠該帶的技能語音 WAV（每個技能／道具的
                               #   「名稱」與「名稱準備」各一，共 312 個）。
                               #   TTS 走 Windows SAPI，使用者的機器沒裝中文語音
                               #   就唸不出來（SAPI 不報錯，產出 46 bytes 的空檔），
                               #   所以 ZIP 必須預先帶著 —— 這支就是補齊用的。
                               #   **必須在有中文語音的機器上跑**，產出太小會刪檔報錯
  gen_potions.py               # 產生 src/domain/potions_data.py + images/potion_icons/：
                               #   名稱／補量／售價一律抄自巴哈 Artale 板的藥水店價格
                               #   整理表（腳本內的 CATALOG_*，GUIDE_URL 有連結），
                               #   同一款取最便宜那間店的價；不要再從遊戲資料推算
                               #   —— 「WZ 價 × 2」多數成立但會失準（鹽味拉麵 WZ 225，
                               #   店裡賣 550），已廢除；
                               #   maplestory.io GMS v83 只用來拿圖示（base64，不另發請求）
                               #   與補量對照，對不上就印警告；
                               #   只收補血補魔的補品 —— 增益食物／治療藥／變身祕藥
                               #   不在整理表上所以不收，唯二例外是 NPC 不賣的
                               #   超級／特殊藥水（market=True，價格會過時）
  gen_training_maps.py         # 產生 src/domain/training_maps_data.py：抓 a2983456456/artale-drop
                               #   （--prices 另向 maplestory.io 逐筆補 NPC 收購價，約 3 分鐘；
                               #   --damage 另逐隻補怪物物理攻擊力，約 2 分鐘；
                               #   兩者不加都沿用現有資料檔內的值，不重打 API）
                               #   的 zipball（單一請求），套上游 main.js 的地圖／區域校正規則，
                               #   同時補 images/item_icons/ 與 images/mob_icons/ 圖示
src/infrastructure/      # 外部邊界（檔案 I/O、OS、第三方）
  config_manager.py      # 靜態 config.json（_internal/）+ 可變 config_user.json（exe 同層）分檔讀寫 + legacy 位置遷移
                         #   啟動時把全域外觀覆寫（自訂名稱 / 圖示）就地套到元資料，
                         #   並留一份出廠快照供「還原預設」
  skill_loader.py        # 技能元資料載入（update_appearance 就地改名／換圖，
                         #   倒數小窗持有的是同一個 dict，所以不換物件）
  skill_icon_store.py    # 自訂技能圖示的轉存 / 刪除：解碼一次當驗證、縮到最長邊
                         #   128px、統一存 PNG 到 skill_icons/，檔名由 skill_id
                         #   清理而來並對其他技能已佔用的檔名去重
  repositories.py        # SkillRepository / 其他資料存取
  sound_manager.py       # 音效播放 / 清單 / 匯入
  helpers.py             # resource_path / user_data_path / atomic_write_json 等
  updater.py             # 版本更新檢查
  window_enum.py         # 視窗列舉 / 前景 exe / PrintWindow 縮圖（Windows ctypes，快捷鍵限定用）
  window_topmost.py      # 置頂重申 SetWindowPos(HWND_TOPMOST, NOACTIVATE)；倒數小窗每次觸發拉回最前且不搶焦點
  key_state.py           # 全域修飾鍵狀態（GetAsyncKeyState）；小窗滑鼠穿透時偵測 Ctrl+Shift 暫時解除
src/domain/              # 純 Python 領域層（零 Qt 依賴）
  models.py              # 領域資料模型
  services.py            # SkillService
  potion_service.py      # 藥水費用計算 / autosave / 紀錄序列化
  potions.py             # 藥水查詢 + CP 值（每 1 元補幾點，只供參考不下結論）；
                         #   三個分類：HP／MP／複合（整理表只收補血補魔的）；
                         #   by_recovery() 依補量大→小（UI 預設序）；
                         #   usable_at(name, damage) 判斷該場合用不用得上；
                         #   note_of() 給整理表的備註（如櫻桃派附帶 +2 攻）
  potions_data.py        # 上述資料的產生結果（勿手改；跑 scripts/gen_potions.py 重生）
  exp_table.py           # 經典 pre-Big-Bang 楓之谷每級所需經驗（Lv1–199；Artale 同系）
  exp_service.py         # 升級時間估算（區間經驗 / 需打隻數 / 預估時間）
  job_groups.py          # 玩家技能職業分組順序 / 分組預設折疊規則 / 新增配置的職業範本 / 拖曳排序套用
  training_maps.py       # 練等地圖 → 怪物 → 掉落道具查詢 API（收支頁「物品取得」用）；
                         #   map_names 預設只回 featured（Lv70+ 非王圖）；
                         #   每筆帶 NPC 收購價（遊戲資料定值，非市場行情）；
                         #   typical_damage_at(level) / damage_at_map(map) 回一擊傷害
                         #   中位數，供藥水挑選器算「補不滿一下的就不要列」
  training_maps_data.py  # 上述資料的產生結果（勿手改；跑 scripts/gen_training_maps.py 重生）
src/ui/                  # V1/V2 共用控制層（V1 已下架；保留共用基礎）
  app_core.py            # AppCoreMixin — 提供 V2AppContext 的 domain backing
                         #   技能互動 + profile CRUD + apply_settings + switch_profile + delegates
                         #   set_skill_appearance：改技能名稱／圖片的單一入口（全域，
                         #   所有配置共用）—— 持久化 + loader/repo/圖片快取同步 +
                         #   TTS 重生 + 活躍小窗與卡片重繪都在這一支
  dispatcher.py          # Dispatcher — 跨執行緒安全的回呼排程
  skill_pixmap_cache.py  # 技能 QPixmap 多尺寸快取（lazy 解碼）；圖示路徑依 icon_custom
                         #   決定取 skill_icons/ 或 images/，換圖後 invalidate() 重解
  hotkey_manager.py      # pynput 鍵盤監聽 / 快捷鍵綁定
  window_manager.py      # 浮動技能視窗生命週期 / 固定順序多排排列（顯示中的小窗依技能頁順序〔含拖曳排序〕緊密排列，
                         #   關閉後往前補位；行距＝小窗實際高度）/ 滑鼠穿透與 Ctrl+Shift 輪詢
  skill_window.py        # 單一技能倒數視窗（QWidget frameless；最後階段文字變色 / hover 資訊 tooltip / 滑鼠穿透切換）
                         #   reload_icon()：換圖不重建小窗（重建會把倒數歸零）
  theme.py               # 共用主題常量 AppTheme（浮動視窗 / hotkey manager 等使用；V2 頁面用 V2Theme）
  window_geometry.py     # 浮動視窗跨螢幕幾何：位置 clamp（防多螢幕拔除後座標看不見）
                         #   + DpiSizeGuardMixin（拖到不同縮放螢幕後補回縮水的邏輯尺寸，
                         #   由技能小窗使用；子類別實作 _target_size 回報合法尺寸）
src/ui_v2/               # V2 UI（正式 UI）
  page_registry.py       # 頁面註冊單一來源（key / 標題 / lucide icon / tooltip / factory）；main_v2 與 sidebar_v2 共讀
  theme_v2.py            # V2 主題常量 V2Theme
  header_v2.py           # V2 頁首（精簡為視窗控制 + 拖曳區）
  sidebar_v2.py          # V2 左側導覽（導覽項讀自 page_registry；齒輪→SettingsDialogV2）
  components.py          # V2 共用元件（ArrowComboBox / IconBadge / StatusChip 等）
                         #   另含跨頁共用 helper：icon_button（純圖示方形鈕）/
                         #   clear_layout_widgets（清空 layout）/ show_toast（toast 容錯包裝）
  toast_v2.py            # V2 Toast 浮層（右下角、fade-out、PlainText 防注入）
  hotkey_hint_v2.py      # 快捷鍵設定提示小窗（技能/指令共用 HotkeyManager 捕捉時的視覺提示，
                         #   取代 main_v2 原本只印 console 的 _NoopHeader）
  lucide.py / icons/     # Lucide SVG 圖示載入 + 來源
  drop_icons.py          # 掉落資料圖示載入（images/item_icons/ 依 item_id、
                         #   images/mob_icons/ 依 training_maps 給的 icon 檔名）+ 快取
  pages/
    skill_page_v2.py / skill_column_v2.py / skill_card_v2.py   # 卡片把手 / 分組標題可拖曳排序（同分組內）
                              #   卡片圖示點擊＝開始倒數（不可挪用）；改外觀走
                              #   「滑過圖示或名稱才浮出」的鉛筆鈕，或直接點名稱。
                              #   鉛筆鈕不進 layout（擺在圖示右上角、壓著圖示與名稱
                              #   之間的縫），所以 CARD_MIN_W 不受影響
    potion_page_v2.py         # 練功收支（支出藥水／收入物品）；物品列依類別分區可折疊、
                              #   每列 tooltip 標「哪隻怪掉的」、怪物 chip 可勾選篩掉落、
                              #   單價改過即記住（config_user.json 的 item_prices）；
                              #   支出側是**單一藥水卡**（HP／MP／複合三張已合併 ——
                              #   挑選器本身就有分類篩選，三張卡只是重複它），
                              #   每列用分類色標示；存檔仍是 hp/mp/combined 三份清單，
                              #   由 _collect_form 依分類分流、_restore_form 串回一份，
                              #   舊存檔照樣讀得回來
    exp_calculator_page_v2.py # 經驗值計算器（升級時間估算；純邏輯走 exp_service）
    command_page_v2.py        # 指令快速複製（資料驅動 _GROUPS；統一兩欄網格，
                               #   不跨型別配對，順序照 _GROUPS 不重排；
                               #   需名稱者以名稱 chips 增刪改；
                               #   頁首搜尋框即時過濾（指令／說明／分組／已記住的名稱）；
                               #   有關鍵字時攤平成依相關度排序的單一清單（指令名 > 名稱 >
                               #   分組 > 說明），沒關鍵字才照分組瀏覽；
                               #   Ctrl+F 聚焦（限顯示中的本頁）／Esc 清空／Enter 複製第一筆；
                               #   指令/名稱皆可綁快捷鍵，總開關可暫停觸發；
                               #   「編輯快捷鍵」未勾選時（預設）只顯示已綁定的按鍵，
                               #   未綁定的設定鈕藏起來（不持久化，每次啟動都關閉）；
                               #   「顯示快捷鍵小窗」勾選狀態會記住，啟動時還原）
    message_page_v2.py        # 複製訊息（使用者自存的整段話；卡片列表 + 新增/複製/就地編輯/刪除）
    command_hotkey_overlay_v2.py # 指令快捷鍵小窗（按鍵→指令對照）+ 複製回饋小窗（螢幕級浮動提示）
  dialogs/
    base_dialog_v2.py
    skill_detail_dialog_v2.py      # 頁首多一個「外觀」區，委派給下面那支
    skill_appearance_dialog_v2.py  # 技能外觀（自訂名稱 + 圖片）；**全域，所有配置共用**
                                   #   入口三個：技能卡的浮動鉛筆鈕（滑過圖示或名稱才出現）
                                   #   / 技能卡的名稱 / 詳細設定裡的「外觀」
    skill_help_dialog_v2.py        # 技能倒數使用說明（頁首「!」開啟；三步驟 + 倒數小窗示意 + 分組說明，內容在 STEPS / HELP_SECTIONS）
    settings_dialog_v2.py          # 全域設定（完成/提前音開關 / 音量 / 視窗位置 / 快捷鍵限定 / 倒數小窗變色與穿透…）
    window_picker_dialog_v2.py     # 視窗挑選器（縮圖卡片網格，選快捷鍵限定的目標視窗）
    potion_picker_dialog_v2.py     # 藥水挑選器（圖示卡片網格；可複選、三分類篩選；
                                   #   預設依回復量大→小排，另可切 CP 值／售價；
                                   #   預設套傷害門檻：一瓶至少要補回一下的傷害，
                                   #   有選地圖就用該圖實際傷害、否則用等級中位數，
                                   #   可關；刻意不標「CP 值最高」—— 蘋果 CP 高卻沒人吃）
    map_picker_dialog_v2.py        # 練等地圖挑選器（怪物圖卡片網格；搜尋地圖／區域／怪物名、
                                   #   區域篩選、預設只列 featured，一次最多畫 150 張）
    profile_manager_dialog_v2.py   # 配置管理（切換 / 新增 / 複製 / 重命名 / 刪除）
    potion_save_dialog_v2.py / potion_load_dialog_v2.py
    changelog_dialog_v2.py         # 更新日記 / 這次更新（側邊欄版本號開完整日記；更新後首次啟動自動開「這次更新」；
                                   #   CHANGELOG 行首 emoji 轉分類圖示、濾掉測試／重構等開發者向內容）
docs/DESIGN_V2.md        # V2 設計規範（顏色、間距、元件契約）
```

## 注意事項

- 浮動視窗使用 `QWidget` + `Qt.FramelessWindowHint` + `Qt.WindowStaysOnTopHint`
- 透明背景：`setAttribute(Qt.WA_TranslucentBackground)` + 圓角 QSS
- PySide6 Qt override 方法（如 `paintEvent`）需加 `# noqa: N802` 抑制 PEP 8 警告
- 圖片快取：`SkillPixmapCache` 是 **lazy** 的 —— 啟動只索引檔名、不開檔；首次對某技能取圖才解碼，一次解出四種尺寸（主 UI 50 / 小圖示 28 / 倒數視窗 64 / 技能卡 36，數字是外框邊長，圖等比縮放不壓成正方形）。`preload_all()` 只給測試用，正常啟動不會呼叫
- 新增技能只需在 `config.json` 加入資料 + 放入對應圖片檔到 `images/`
- 使用者可自行改技能的名稱與圖片（全域、所有配置共用）；出廠值永遠留在 `config.json`，
  覆寫存在 `config_user.json`，自訂圖檔存在 exe 同層的 `skill_icons/`
- 新增頁面請在 `src/ui_v2/pages/` 建立
- 新增對話框請繼承 `src/ui_v2/dialogs/base_dialog_v2.py`
- 音效檔放在 `sounds/`，使用者可自訂（exe 同層目錄）
- 升級時 ZIP 不覆蓋 `config_user.json` / `profiles/` / `skill_icons/`；既有 user 資料保留
