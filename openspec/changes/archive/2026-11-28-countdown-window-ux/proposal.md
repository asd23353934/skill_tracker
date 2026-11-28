## Why

技能／怪物倒數小窗是玩家在遊戲畫面上「瞄一眼」的資訊，但實測現況有幾個痛點：提前提示只閃邊框 0.7 秒，之後「剩 3 秒」和「剩 19 秒」的小窗外觀完全相同；小窗疊在遊戲上會擋住滑鼠點擊；小窗只顯示圖示與數字，看不出是哪個技能、總冷卻多久；超過一排（10 個）時第二排以圖示邊長當行距，比小窗實際高度（96px 尺寸時 174px）矮，兩排會互相重疊。

## What Changes

- 倒數進入「最後階段」（剩餘秒數 ≤ 該小窗的提前提示秒數）時，倒數文字持續改為警示色（V2Theme.YELLOW），最後 3 秒再轉為 V2Theme.RED；邊框閃爍行為不變。可在設定中關閉。
- 新增「小窗滑鼠穿透」設定：開啟後所有倒數小窗不攔截滑鼠，點擊直接落到底下的遊戲；同時按住 Ctrl+Shift 時暫時恢復可互動，可拖曳、重置、關閉，放開後自動回到穿透。
- 滑鼠停在小窗本體（非按鈕區）時顯示 tooltip：技能／怪物名稱、剩餘／總時間、模式（一般／常駐／循環／怪物）、快捷鍵。
- 修正多排排列：行距改用小窗實際高度，第二排起不再與上一排重疊。關閉小窗後的自動補位維持現有行為。
- 新增兩個全域設定 `countdown_urgent_color`、`skill_window_click_through`，存於 `config_user.json` 的 settings，設定 UI 放在全域設定對話框。

## Capabilities

### New Capabilities

- `skill-window-ux`: 倒數小窗的最後階段文字警示色、滑鼠穿透（含 Ctrl+Shift 暫時解除）、hover 資訊 tooltip、多排排列行距

### Modified Capabilities

- `settings-dialog-v2`: 設定對話框新增「最後階段文字變色」「小窗滑鼠穿透」兩個欄位，並經 apply_settings 持久化與即時套用
- `data-format`: settings 新增 `countdown_urgent_color`、`skill_window_click_through` 兩個 key 與預設值

## Impact

- Affected specs: skill-window-ux（新）、settings-dialog-v2、data-format
- Affected code:
  - New: src/infrastructure/key_state.py, tests/test_skill_window_ux.py, tests/test_key_state.py, verify_skill_window_ux.py
  - Modified: src/ui/skill_window.py, src/ui/window_manager.py, src/ui/app_core.py, src/infrastructure/config_manager.py, src/ui_v2/dialogs/settings_dialog_v2.py, tests/test_config_manager.py, verify_settings_dialog_v2.py, docs/DATA_FORMAT.md, docs/PROJECT.md
