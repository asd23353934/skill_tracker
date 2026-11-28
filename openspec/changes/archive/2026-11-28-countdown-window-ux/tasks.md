## 1. 設定持久化與設定對話框欄位（資料層）

- [x] 1.1 Countdown window display settings in global mutable zone：`src/infrastructure/config_manager.py` 的 `DEFAULT_USER_SETTINGS` 加入 `countdown_urgent_color: True`、`skill_window_click_through: False`；`tests/test_config_manager.py` 補 fresh install 預設值測試
- [x] 1.2 `src/ui/app_core.py` 啟動時讀入 `self.countdown_urgent_color` / `self.skill_window_click_through`（缺 key 用預設值）

## 2. 最後階段文字警示色

- [x] 2.1 Urgent phase timer text color：`src/ui/skill_window.py` 新增 `URGENT_FINAL_SECONDS = 3`、`COLOR_URGENT = V2Theme.YELLOW`、`COLOR_URGENT_FINAL = V2Theme.RED`、建構參數 `urgent_color_enabled`、方法 `_text_color_for(time_left)`，`_tick_count_down` / `_tick_count_up` 依浮點剩餘更新 `_timer_text_color`，`_paint_timer_text` 改讀該欄位
- [x] 2.2 在 `_on_finish`、`reset_to_zero`、`_loop_restart`、`start_countdown` 把文字色重設回 `COLOR_TEXT`
- [x] 2.3 `tests/test_skill_window_ux.py`：以 spec 表格（門檻 10 / 2 / 0、正數怪物、全域關閉）測 `_text_color_for` 與 tick 後的顏色

## 3. 多排排列行距修正

- [x] 3.1 Multi-row layout uses real window height：`SkillWindow` 新增類別方法 `layout_height(window_size)`，`_calc_dimensions` 的各區高度改用同一組共用計算，避免公式漂移
- [x] 3.2 `src/ui/window_manager.py` 的 `_calculate_position` 行距改為 `SkillWindow.layout_height(window_size) + V_GAP`；`tests/test_skill_window_ux.py` 測 48 / 96 的 layout_height 與第 11 個小窗不與第一排重疊

## 4. Hover 資訊 tooltip

- [x] 4.1 Hover tooltip shows window details：`SkillWindow` 新增 `_fmt_duration(seconds)`（≥60 秒 m:ss，否則「n秒」）、`_mode_label()`、`_info_tooltip_text()`（html.escape 後以 `<br>` 串接）
- [x] 4.2 `_sync_tooltip` 擴充為重置鈕／關閉鈕／本體三態，本體 tooltip 只在區塊切換或內容改變時重新 `showText`；`leaveEvent` 一併收起
- [x] 4.3 `tests/test_skill_window_ux.py` 補 `_fmt_duration` 表格、模式標籤、名稱跳脫測試

## 5. 滑鼠穿透與 Ctrl+Shift 暫時解除

- [x] 5.1 新增 `src/infrastructure/key_state.py`：`is_ctrl_shift_held()`，Windows 以 `GetAsyncKeyState(VK_CONTROL)` 與 `GetAsyncKeyState(VK_SHIFT)` 判斷，非 Windows 回 False；`tests/test_key_state.py` 以 monkeypatch 測四種組合
- [x] 5.2 Click-through mode for countdown windows：`SkillWindow.set_click_through(enabled)` 以 `windowHandle().setFlag(Qt.WindowType.WindowTransparentForInput, enabled)` 切換並清掉 hover / tooltip
- [x] 5.3 `WindowManager` 新增 `click_through_enabled` 狀態、`set_click_through_enabled(bool)`、`_apply_click_through(bool)`；三個建立小窗的路徑建立後立即套用目前狀態，並傳入 `urgent_color_enabled`
- [x] 5.4 Hold Ctrl+Shift to temporarily interact：`WindowManager` 100ms 輪詢 QTimer，只在穿透開啟且有小窗時運作；按住解除、放開恢復、拖曳中延到拖曳結束才恢復；沒有小窗時停止輪詢

## 6. 設定 UI 與 apply_settings

- [x] 6.1 Settings dialog exposes countdown window display options：`src/ui_v2/dialogs/settings_dialog_v2.py` 新增「倒數小窗」列（兩個 checkbox + hint），`_build_result` 帶出兩個 key，對話框高度調為 680
- [x] 6.2 apply_settings persists and applies countdown window options：`AppCoreMixin.apply_settings` 讀取兩個 key（缺 key 沿用現值）、`set_settings` 持久化、同步所有小窗 `urgent_color_enabled`、呼叫 `window_manager.set_click_through_enabled`，不重建小窗

## 7. 文件與驗證

- [x] 7.1 更新 `docs/DATA_FORMAT.md` 的 settings 說明（兩個新 key）與 `docs/PROJECT.md` 專案結構（`key_state.py`）
- [x] 7.2 新增 `verify_skill_window_ux.py`：實際建立小窗驗證變色、tooltip 文字、穿透旗標切換（含 Ctrl+Shift 模擬）、多排位置；更新 `verify_settings_dialog_v2.py` 涵蓋新欄位
- [x] 7.3 跑 `PYTHONUTF8=1 python -m pytest tests/ -q` 與相關 `verify_*.py` 全綠；啟動 App 實際操作倒數、提前提示、循環、常駐與新功能，無法驗證的項目明確標示
