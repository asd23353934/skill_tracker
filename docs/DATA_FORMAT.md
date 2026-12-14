# 資料格式

## 資料分區原則

| 分區 | 位置 | 性質 | 說明 |
|------|------|------|------|
| 靜態區 | `config.json` → `skills` / `items` | **唯讀** | 技能/道具元資料，隨版本更新覆蓋 |
| 全域可變區 | `config_user.json` → `settings` | 可變 | 跨配置共用，gitignored 不入 ZIP |
| 配置可變區 | `profiles/{name}.json` | 可變 | 每個配置獨立的使用者狀態，gitignored |

### 靜態區允許的欄位（skills / items）

靜態區只存放**不因使用者操作而改變**的元資料：

```
id, name, icon, cooldown, category, subcategory
```

> **禁止**在靜態區存放任何使用者狀態（快捷鍵、開關、覆寫值等）。

> `name` / `icon` 可被使用者的**全域**外觀覆寫（見下方 `skill_name_overrides` /
> `skill_icon_overrides`）。`ConfigManager` 啟動時把覆寫**就地**套到
> `initial_skills` / `initial_items` 的 dict 上，下游（`SkillLoader`、
> `SkillRepository`、`SkillPixmapCache`）因此一律讀到生效後的值，不必各自再查一次。
> 覆寫會蓋掉記憶體裡的原始值，所以套用前先留一份出廠快照
> （`ConfigManager.get_factory_appearance()`，「還原預設」用）。
> **config.json 的磁碟內容不變** —— `save()` 只寫 `config_user.json`。

### 配置可變區存放的欄位（profiles）

所有**因使用者、因配置而異**的狀態，一律存到 `profiles/{name}.json`：

```
hotkeys, permanent, loop, alert_enabled,
cooldown_overrides, alert_seconds_overrides,
sound_overrides, alert_sound_overrides,
collapsed_groups, group_order, skill_order
```

> `sound_overrides` / `alert_sound_overrides` 的值為三態：缺鍵或 `""` = 使用預設
> （該技能有全域自訂語音 → 念那段文字，見 `config_user.json` 的 `skill_voice_texts`；
> 否則念出技能名稱的 TTS 語音，無對應 TTS 時 fallback 全域聲音）；
> 實際檔名 = 指定音效；保留字 `"__mute__"`（`MUTE_SENTINEL`）= 靜音（該技能此類音效永不播放）。
> 有全域自訂語音時，配置選「念名稱」會明確寫入念名稱的 TTS 檔（`tts_{技能名稱}.wav` / `tts_{技能名稱}準備.wav`），只影響該配置。
> v4.18.0 曾把自訂語音存成配置裡的 `tts_{文字}.wav`；載入配置時若全域還沒有該技能的自訂文字，
> 會收為全域自訂語音並移除該覆寫（`SkillService.adopt_profile_custom_voices`）。
> TTS 檔缺檔時 `SoundManager.play` 會依檔名還原文字背景補生後再播，所以配置檔帶到新電腦也不會沒聲音。

> `collapsed_groups`：技能頁分組折疊狀態，`{ "<category>:<subcategory>": true/false }`（`true` = 折疊），
> 例 `"player:主教": false`。缺鍵（或整個欄位不存在）時套 `src/domain/job_groups.py` 的預設規則：
> BOSS／道具分組展開；玩家「共通」展開；玩家分組內有任一技能已設快捷鍵／常駐／循環則展開；其餘玩家分組折疊。
> 使用者點分組標題後即寫入明確值。新增配置選職業範本時，會寫入每個玩家分組的明確值（範本分組展開、其餘折疊）。
> 非 bool 的值在載入時丟棄（視同缺鍵）。

> `group_order` / `skill_order`：技能頁拖曳排序，**同時決定倒數小窗的排列順序**。
> `group_order` 為 `{ "<category>": ["<subcategory>", ...] }`（某欄的分組順序），
> `skill_order` 為 `{ "<category>:<subcategory>": ["<skill_id>", ...] }`（某分組內的卡片順序，key 同 `collapsed_groups`）。
> 缺鍵沿用預設順序（玩家欄依 `job_groups.PLAYER_GROUP_ORDER`、其他依 config.json 順序）；
> 清單裡沒有的分組／技能（例如新版新增）依預設順序接在後面，清單裡已不存在的 id 忽略。
> 卡片只能在同一分組內移動，所以技能不會換分組。非 list 的值、清單內非字串在載入時丟棄。

---

## config.json 結構

```json
{
  "skills": [
    { "id": "", "name": "", "icon": "", "cooldown": 0, "category": "", "subcategory": "" }
  ],
  "items": [
    { "id": "", "name": "", "icon": "", "cooldown": 0, "category": "item", "subcategory": "" }
  ],
  "settings": { "player_name": "", "skill_start_x": 0, "skill_start_y": 0, "current_profile": "" }
}
```

- `skills` / `items`：唯讀，`ConfigManager` 以初始快照覆寫以防意外修改
- `settings`：僅存跨配置的全域設定（視窗位置、完成/提前提示音開關 `enable_end_sound` / `enable_alert_sound`、倒數小窗顯示 `countdown_urgent_color` / `skill_window_click_through`、音量、快捷鍵限定 `hotkey_app_filter_enabled` / `hotkey_app_target_exe` / `hotkey_app_target_label`、指令頁 per-command 玩家名稱 `command_names`、指令頁快捷鍵 `command_hotkeys`、current_profile 等）
  - `command_names`：指令頁「需玩家名稱」指令的名稱記憶，結構為 `{ <指令key>: ["名稱1", ...] }`（每個指令各自一份、最近在前、去重、上限 20，名稱含 `#代碼` 原樣保存）。讀寫走 `ConfigManager.get_command_names` / `add_command_name` / `remove_command_name` / `rename_command_name`。
  - 升級相容（per-key fallback）：舊版單一共用清單 `command_recent_names` 仍可讀 — **未曾寫入過的指令 key**（不在 `command_names` map 中）以其作為唯讀初始來源；某指令 key 一旦被寫入（含被刪到空清單）即以 map 內的值為準、不再回填舊清單。fallback 以「key 是否在 map 中」判斷而非「map 是否存在」，避免對任一指令的首次刪除連帶清空其他尚未操作指令的繼承名單。
  - `command_hotkeys`：指令頁快捷鍵（指令層級 / MRU 觸發），結構為 `{ <指令key>: "KEY" }`。
  - `command_name_hotkeys`：指令頁快捷鍵（名稱層級，needs_name 指令下特定名稱專屬），結構為 `{ <指令key>: { <名稱>: "KEY" } }`。
  - 兩者共用同一份按鍵去重池（設定其中一筆會清掉另一層裡值相同的按鍵），確保同一實體按鍵在「指令」命名空間裡只對應唯一觸發目標；改名會遷移該名稱的專屬快捷鍵、刪除名稱會連帶清除其快捷鍵，避免孤兒綁定。與技能是各自獨立的命名空間（僅指令彼此之間去重，不互相清除）；`HotkeyManager` 實際觸發時兩個命名空間不互斥，同一按鍵若同時綁在技能與指令上，兩者會一起觸發。按下快捷鍵＝觸發一次「複製」：指令層級複製最近使用的名稱，名稱層級固定複製綁定當下的那個名稱，皆等同點擊該指令卡的複製鈕 / 名稱 chip。讀寫走 `ConfigManager.get_command_hotkey` / `get_command_name_hotkey` / `get_command_hotkey_target` / `set_command_hotkey` / `set_command_name_hotkey`。
  - `command_hotkeys_enabled`：指令快捷鍵觸發總開關（bool，預設 `true`）。關閉後 `HotkeyManager` 比對按鍵時整個跳過指令命名空間，任何指令快捷鍵按下都不會觸發複製；不影響設定／清除快捷鍵本身。讀寫走 `ConfigManager.get_command_hotkeys_enabled` / `set_command_hotkeys_enabled`。
  - `command_hotkey_overlay_enabled`：指令頁「顯示快捷鍵小窗」勾選狀態（bool，預設 `false`）。啟動時由 `CommandPageV2` 還原 —— 勾選中就把 `CommandHotkeyOverlayV2` 自動開回來；小窗自己的 X 關閉也會寫回 `false`。小窗位置不持久化（每次從預設座標出現）。讀寫走 `ConfigManager.get_command_hotkey_overlay_enabled` / `set_command_hotkey_overlay_enabled`。
  - `item_prices`：收支頁「物品取得」的單價記憶，結構為 `{ "<item_id>": 單價 }`（JSON 鍵只能是字串，寫入時明確轉 str、讀取時轉回 int）。全域、所有配置共用。選地圖帶出掉落時用它回填單價，優先序為 **使用者已輸入的值 > `item_prices` > 道具的 NPC 收購價 > 0**；使用者改完單價（`editingFinished`，不是每個字）就寫回。NPC 收購價是遊戲資料內建定值（隨 `training_maps_data.py` 一起產生，不會過時）；玩家市場行情則無可程式化來源，想記市場價就靠這份記憶蓋過 NPC 價 —— 卷軸尤其需要，NPC 一律只收 1 元。鍵值轉不成 int、或 id／價格非正數的項目在讀取時丟棄；單價設為 0 即移除該筆。`item_id` 為 0 的道具（來源無對應 id，如錢袋）記不了價。讀寫走 `ConfigManager.get_item_prices` / `set_item_price`。
  - 藥水售價：`potions_data.py` 的 `price` 是**藥水店實際售價**，整份抄自巴哈 Artale 板的藥水店價格整理表（`potions_data.GUIDE_URL`，腳本裡的 `CATALOG_HP` / `CATALOG_MP` / `CATALOG_BOTH`）。同一款在不同店價格不同（防衛本部／玩具城那幾間便宜約 5%），記的是**最便宜的那個價**。
    曾經改用「WZ 價 × 2」推算，多數品項對得上但不是全部 —— 鹽味拉麵 WZ 225，推出來 450，店裡實際賣 550。差這一截就足以讓 CP 排名失真，所以推算法已廢除，資料檔只留 `wz_price` 當對照，**不要再拿它乘倍率**。
    收錄範圍跟著整理表：**只收補血補魔的補品**，共 45 款。增益食物（章魚燒加物攻）、治療藥（解毒劑）、變身祕藥都不在表上所以不收。唯二例外是超級／特殊藥水 —— NPC 不賣、價格只能看玩家市場，標 `market: True`（會隨行情過時，`potions.is_estimated()` 為 True），合計 47 款。
    使用者改過的價一律優先，走下面的 `item_prices`。
  - `training_level`：藥水挑選器的練功等級門檻（int，預設 `0` ＝ 未設定）。全域、所有配置共用。挑選器用它算「一下被打掉多少血」，濾掉回復量補不滿一下的藥水 —— 蘋果 CP 值很高但回 30 點，Lv70 的怪一下打掉好幾百，列出來只是干擾。傷害值的來源有優先序：**收入側已選的練功地圖 > 這個等級的怪物傷害中位數**；地圖準得多（`training_maps.damage_at_map`），等級中位數在高等會失真（Lv120~150 同時住著忘卻的守護隊長 645 和幽靈船那票 85~220，中位數誰都不像）。使用者在挑選器裡手動改等級就不再跟著地圖走，關掉對話框時寫回。超出 1–200 或非數字視為清除（寫 0）。讀寫走 `ConfigManager.get_training_level` / `set_training_level`。
  - `messages`：複製訊息頁存的整段訊息（`list[str]`，新的在前）。內容整段由使用者輸入，重複內容不重覆存、上限 100 則（達上限時拒絕新增而非擠掉最舊的）。讀寫走 `ConfigManager.get_messages` / `add_message` / `update_message` / `remove_message`。
  - `countdown_urgent_color`：倒數小窗「最後階段文字變色」（bool，預設 `true`）。計時中剩餘秒數 ≤ 該小窗的提前提示秒數（per-skill override 或全域 `alert_before_seconds`）時倒數文字轉黃，最後 3 秒轉紅；不看該技能是否開啟提前提示。由全域設定對話框切換，`apply_settings` 即時套用到存活小窗。
  - `skill_window_click_through`：倒數小窗「滑鼠穿透」（bool，預設 `false`）。開啟後所有倒數小窗不攔截滑鼠，點擊落到底下的遊戲；同時按住 Ctrl+Shift 時暫時恢復可互動（拖曳／重置／關閉），放開後恢復穿透（拖曳中放開會等拖曳結束）。由全域設定對話框切換，`apply_settings` 即時套用、不重建小窗。
  - 以上兩個 key 舊版設定檔沒有時一律用 `DEFAULT_USER_SETTINGS` 的預設值。
  - `last_seen_version`：使用者最後看過「這次更新」的版本號（str）。啟動時與 `version.VERSION` 比對，較舊就自動開一次「這次更新」（列出兩者之間的版本），開窗前先寫回目前版本。三態：`""` = 全新安裝（`DEFAULT_USER_SETTINGS` 的值，不跳）；缺 key = 從加入此功能前的版本升上來（只列目前版本）；版本字串 = 正常比對。讀寫走 `ConfigManager.get_last_seen_version` / `set_last_seen_version`。
  - `skill_name_overrides` / `skill_icon_overrides`：技能自訂名稱 / 圖示，結構為
    `{ <skill_id>: "值" }`，預設 `{}`。全域、所有配置共用 —— 名稱與圖片是「這個技能長什麼樣」，
    不是「這份配置怎麼用它」，所以**刻意不放 `profiles/`**：改一次每份配置都跟著變。
    名稱去前後空白、上限 `ConfigManager.SKILL_NAME_MAX_LEN`（12 字），
    空字串或與出廠名相同＝移除該筆（回到 config.json 的原始名稱）。
    圖示的值是 `skill_icons/`（exe 同層）內的**純檔名**，帶路徑分隔符 / `..` 的項目在讀取時丟棄
    （`config_user.json` 使用者改得到）；生效的技能元資料會多帶 `icon_custom: True`，
    `SkillPixmapCache` 靠它決定去 `skill_icons/` 還是打包資源的 `images/` 找檔。
    非 dict、非字串、空白項目一律丟棄。讀寫走 `ConfigManager.get_skill_name_overrides` /
    `set_skill_name_override` / `get_skill_icon_overrides` / `set_skill_icon_override`，
    實際套用（含各層同步、小窗與卡片重繪）走 `AppCoreMixin.set_skill_appearance`。
    圖檔的轉存 / 刪除走 `src/infrastructure/skill_icon_store.py`：解碼一次當驗證、
    縮到最長邊 128px、統一存成 PNG，檔名由 skill_id 清理而來並對其他技能已佔用的檔名去重。
    改名時，各配置裡指向舊名稱 TTS 檔（`tts_{舊名稱}.wav`）的音效覆寫會一併換成新名稱的
    （`ConfigManager.retarget_profile_sounds`）—— 不換的話那份配置會繼續念舊名字。
  - `skill_voice_texts` / `skill_alert_voice_texts`：技能自訂語音文字（冷卻完成 / 提前提示各一份），結構為 `{ <skill_id>: "要念的文字" }`，預設 `{}`。全域、所有配置共用：配置沒有該技能的音效覆寫時（含新建配置）預設念這段文字。技能設定對話框選「自訂語音」儲存即寫入（以最後一次輸入為準）；文字清空或改回技能名稱＝移除該技能的項目。非 dict、非字串或空白項目在讀取時丟棄。讀寫走 `ConfigManager.get_skill_voice_texts` / `set_skill_voice_text`。

## config_user.json（user 可變區實際儲存位置）

從 `config-static-merge` 起，`settings` 這個全域可變區實際**只**儲存在 `config_user.json`（與 `config.json` 同層）。`ConfigManager` 啟動時：

- 一律讀 `config.json` 取靜態區（`skills` / `items`）
- 若 `config_user.json` 存在 → 讀入後覆蓋 in-memory 的 settings
- 若 `config_user.json` 不存在 + `config.json` 含 `_user_data_stripped: true` → 建空白 user 檔（防止讀到 release placeholder）
- 若 `config_user.json` 不存在 + 無 stripped 標記（pre-split 升級）→ 從 `config.json` 抽出 settings 寫成 user 檔
- 舊版 user 檔內的 `monsters` / `overlays`（怪物重生 / 浮動圖片，功能已移除）讀到就忽略，`save()` 後不再回寫

`save()` 只寫 `config_user.json`，`config.json` 在程式運行期間磁碟內容不變。

`config_user.json` 加入 `.gitignore`，不入版控；release ZIP 也不打包。

## profiles/{name}.json 結構

```json
{
  "hotkeys": {},
  "permanent": {},
  "loop": {},
  "alert_enabled": {},
  "cooldown_overrides": {},
  "alert_seconds_overrides": {},
  "sound_overrides": {},
  "alert_sound_overrides": {},
  "collapsed_groups": {},
  "group_order": {},
  "skill_order": {}
}
```

---

## 檔案實際落點（打包後）

| 檔案 | 位置 | 理由 |
|------|------|------|
| `config.json` | `_internal/`（`resource_path`） | 靜態唯讀區，隨 ZIP 覆蓋更新 |
| `config_user.json` | **exe 同層**（`user_data_path`） | 更新解壓只覆蓋 `_internal/`，user 資料必須在外面 |
| `profiles/` | **exe 同層** | 同上 |
| `potion_saves/` / `potion_autosave.json` | **exe 同層** | 同上 |
| `skill_icons/` | **exe 同層** | 使用者自訂技能圖示；放 `_internal/images/` 會被更新覆寫 |

`ConfigManager(config_path, user_dir=...)`：`config_path` 指靜態區，`user_dir` 指
user 可變區目錄。`user_dir` 省略時退回與 `config.json` 同層（開發模式 / 測試 —— 兩者
本來就同層，行為不變）。打包入口 `main_v2.py` 明確傳入 `user_data_path("")`。

> ⚠️ v4.10.2 以前 user 檔寫在 `_internal/`（= config.json 同層）。該目錄是 PyInstaller
> bundle，release ZIP 解壓時會逐檔覆寫 —— 只要 ZIP 內混進 `_internal/config_user.json`，
> 使用者的設定就會被打回預設值。`ConfigManager._migrate_legacy_user_dir()` 負責在升級後
> 把舊位置的資料接過來（只在新位置不存在時複製，絕不覆蓋使用者現有資料）。

## 升級行為

- `config.json` 隨 release ZIP 更新（靜態區覆蓋 → 新技能 / items 自動帶入）
- `config_user.json` / `profiles/` / `skill_icons/` 在 ZIP 內不存在 → 升級不會覆蓋使用者個人狀態
  - 由 `zip_release.py` 的 `is_user_data()` 在打包時排除，壓完再回讀 ZIP 二次確認，
    驗出使用者資料就刪檔並中止發布
- 第一次安裝的使用者會由 `ConfigManager` 自建 `config_user.json`（從 `DEFAULT_USER_SETTINGS`）和預設 profile
