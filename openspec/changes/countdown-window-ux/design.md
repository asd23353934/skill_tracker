## Context

倒數小窗由 `SkillWindow`（QPainter 全自繪的 frameless / Tool / WindowDoesNotAcceptFocus 視窗）負責單窗繪製與計時，`WindowManager` 負責建立、排列（`_calculate_position`：由 `skill_start_x/y` 起點往左排，每排 `MAX_PER_ROW = 10` 個，超過往上一排）與群組拖曳。

實測（96px 尺寸、5 個技能、提前提示 10 秒）觀察到：

- 提前提示只閃邊框 6 次 × 120ms，閃完後外觀回到常態，玩家錯過那 0.7 秒就分不出哪個快好了。
- 小窗實際高度 = 倒數文字區 `ws*0.5` + 圖片 `ws+4` + 快捷鍵字幕 `3 + max(12, ws*0.24)` = 174px，但 `_calculate_position` 行距用 `window_size + V_GAP` = 102px，第 11 個小窗起與第一排重疊 72px。
- 關閉一個小窗後 `_on_window_close` 已會 `reposition_all()` 自動補位（不需新功能）。
- 小窗上看不到技能名稱；hover 只有重置／關閉鈕的 tooltip。

已驗證：對小窗 `windowHandle().setFlag(Qt.WindowType.WindowTransparentForInput, on)` 可在不重建 hwnd 的前提下即時加上 / 移除 `WS_EX_TRANSPARENT`，原有的 `WS_EX_LAYERED`、`WS_EX_NOACTIVATE` 保持不變，視窗持續可見。

## Goals / Non-Goals

**Goals:**

- 最後階段的倒數文字持續變色，一眼看出哪個技能快好了
- 小窗可設定為滑鼠穿透，且穿透時仍有不必開設定就能拖曳／關閉的方式
- hover 小窗即可看到技能名稱與完整資訊
- 修正多排排列的重疊

**Non-Goals:**

- 依剩餘時間排序小窗：每次觸發技能都會讓小窗換位置，破壞「F1 永遠在最右邊」的位置記憶，玩家反而要重新找；不做
- 精簡清單模式（一條長條列出圖示 + 名稱 + 剩餘時間）：是一整個新的顯示模式（新 widget、新排列、新拖曳），規模與本 change 其他項目不同級，另開 change 評估
- 放大倒數文字：文字區高度固定為 `ws*0.5`、字級已是 `ws*0.4`，放大會被裁切或得改整體版面；只做變色
- 每個技能各自的穿透 / 變色開關：先做全域設定，有需求再細分

## Decisions

### 最後階段文字警示色

- 判定門檻用該小窗的 `alert_before_seconds`（技能為 per-skill override 或全域值，怪物為 `alert_before`），與提前提示秒數連動，不另開秒數設定。門檻為 0 時不進入最後階段。
- 不看 `alert_enabled`：變色是無聲的視覺提示，提前提示關閉的技能同樣受益；不想要的玩家可用全域開關 `countdown_urgent_color` 關掉。
- 兩段色：剩餘 ≤ 門檻 → `V2Theme.YELLOW`（與閃框同色）；剩餘 ≤ `URGENT_FINAL_SECONDS = 3` → `V2Theme.RED`。最後 3 秒的紅色也只在已進入最後階段時才會出現（門檻 < 3 時以門檻為準，例如門檻 2 秒就 2 秒起直接紅）。
- 倒數模式用浮點剩餘 `total - elapsed` 判定；怪物正數模式用 `total - elapsed`（距離目標的時間）判定。
- 只在計時中（`running`）才套用；待機 0、結束、`reset_to_zero`、循環下一輪開始時都回到 `COLOR_TEXT`。
- 實作：`SkillWindow` 新增 `_text_color_for(remaining_float) -> str` 純函式式方法，`_tick_*` 每次算出顏色存到 `_timer_text_color`，有變才 `update()`；`_paint_timer_text` 改讀這個欄位。
- 替代方案：用 `alert_enabled` 決定是否變色 — 會讓大多數沒開提前提示的技能完全沒有效果，不採用。

### 滑鼠穿透與 Ctrl+Shift 暫時解除

- 機制：`SkillWindow.set_click_through(enabled)` 呼叫 `windowHandle().setFlag(Qt.WindowType.WindowTransparentForInput, enabled)`，並清掉 hover 狀態、收起 tooltip。不用 ctypes 改 `GWL_EXSTYLE`：Qt 已正確處理 layered / noactivate 並保持 Qt 端旗標同步。
- 集中由 `WindowManager` 管：持有 `click_through_enabled`（設定值）與目前實際套用狀態；`set_click_through_enabled(bool)` 套到所有存活小窗，新建小窗在建立後立即套用目前狀態。
- 暫時解除：設定開啟且有小窗時，`WindowManager` 啟動 100ms 的 `QTimer` 輪詢 `is_ctrl_shift_held()`（新模組 `src/infrastructure/key_state.py`，Windows 上以 `GetAsyncKeyState(VK_CONTROL)` 與 `GetAsyncKeyState(VK_SHIFT)` 判斷，其他平台回 False）。按住時對所有小窗解除穿透，放開時恢復；只有狀態改變時才套用。設定關閉或沒有小窗時停止輪詢。
- 拖曳中放開 Ctrl+Shift：等拖曳結束（`drag_data["dragging"]` 為 False）才恢復穿透，避免拖到一半視窗突然不收滑鼠事件、拖曳狀態卡住。
- 為什麼用 Ctrl+Shift 而不是單一鍵：楓之谷預設 Ctrl 是攻擊、Alt 是跳躍、Shift 常綁技能，單按任一鍵在戰鬥中會頻繁誤觸；兩鍵同時按住在遊戲中幾乎不會發生。
- 不用 pynput：`HotkeyManager` 只追蹤 key press 不追蹤放開與修飾鍵狀態；輪詢 `GetAsyncKeyState` 在 Qt 主執行緒內完成，不需要跨執行緒排程。
- 替代方案：用一個全域快捷鍵切換穿透 — 要新增快捷鍵綁定 UI 與命名空間，成本高且容易忘記目前狀態；不採用。

### Hover 資訊 tooltip

- 滑鼠在小窗內、但不在重置／關閉鈕上時，顯示 tooltip，內容逐行為：名稱（`title` 或 `skill["name"]`）、`剩餘 X / 共 Y`（以 `_fmt_duration` 顯示，≥ 60 秒用 `m:ss`）、模式（一般／常駐／循環／怪物；怪物循環顯示「怪物・循環」）、快捷鍵（有才顯示）。
- 文字經 `html.escape` 後以 `<br>` 串接（怪物名稱為使用者輸入，避免被當 rich text 解讀）。
- `_sync_tooltip` 擴充為三態（重置鈕／關閉鈕／本體），本體 tooltip 只在 hover 區塊切換或內容字串改變時重新 `showText`，避免每次滑鼠移動都重設造成閃爍。
- 穿透模式下收不到滑鼠事件，自然不顯示；按住 Ctrl+Shift 時可用。
- 不加設定：tooltip 只在滑鼠停留時出現，不干擾。

### 多排排列行距修正

- `SkillWindow` 新增類別方法 `layout_height(window_size) -> int`，回傳「有快捷鍵字幕、無標題」小窗的總高度（與 `_calc_dimensions` 同一套公式，抽出共用計算避免兩邊漂移）。
- `WindowManager._calculate_position` 的行距改為 `SkillWindow.layout_height(window_size) + V_GAP`；欄距與排列方向（由右往左、由下往上）不變。
- 沒有快捷鍵的小窗較矮，用最大高度當行距會在下方多留空白，但保證任何組合都不重疊。

### 設定持久化與設定對話框欄位

- `ConfigManager.DEFAULT_USER_SETTINGS` 新增 `countdown_urgent_color: True`、`skill_window_click_through: False`。
- `AppCoreMixin` 啟動時讀入 `self.countdown_urgent_color` / `self.skill_window_click_through`；`apply_settings` 從 result 讀取（缺 key 時沿用現值，相容其他呼叫端），寫回 config 並即時套用：變色開關同步到所有存活小窗的 `urgent_color_enabled`，穿透開關呼叫 `window_manager.set_click_through_enabled`。
- `WindowManager` 建立小窗時傳入 `urgent_color_enabled=self.app.countdown_urgent_color`（以 `getattr` 預設 True，相容測試用的假 app）。
- `SettingsDialogV2` 新增一列「倒數小窗」，內含兩個 checkbox：「最後階段文字變色」「滑鼠穿透（按住 Ctrl+Shift 可暫時操作）」，下方 hint 說明穿透的操作方式；對話框高度由 620 調到 680 容納新列。

## Risks / Trade-offs

- [穿透開啟後忘了怎麼關] → 設定列 hint 明寫「按住 Ctrl+Shift 可暫時拖曳／關閉」；設定本身在主視窗，永遠可關。
- [Ctrl+Shift 與使用者自訂的遊戲快捷鍵衝突] → 只是暫時讓小窗可點，不攔截按鍵、不影響遊戲輸入；最壞情況是那一瞬間點到小窗。
- [100ms 輪詢的成本] → 只在穿透開啟且有小窗時執行，一次輪詢 = 兩次 `GetAsyncKeyState`，與既有 500ms 前景輪詢同級。
- [行距變大後多排小窗往上延伸更多] → 只影響 11 個以上的情境，原本那個情境是重疊（不可用），變高是修正。
- [最後階段變色與閃框同色（YELLOW）] → 刻意一致：閃框是「進入最後階段」的瞬間提醒，文字色是持續狀態。

## Open Questions

- 暫時解除的組合鍵是否要可自訂：本 change 先固定 Ctrl+Shift，使用者回饋再決定。
