## 1. 欄位可見性 API

- [x] 1.1 `src/ui_v2/pages/skill_column_v2.py`：新增 `apply_filter(predicate)`，用於「Skill page search filters cards by name」與「Show-configured-only filter」。predicate 為 None 時還原持久折疊狀態；非 None 時命中分組暫時展開、無命中分組整組隱藏，且不呼叫 `set_group_collapsed`
- [x] 1.2 `src/ui_v2/pages/skill_column_v2.py`：新增 `reveal_card(skill_id)`，用於「Hotkey bar chip jumps to its card」。暫時展開所屬分組、`ensureWidgetVisible`，並以 QTimer 高亮卡片約 1.5 秒

## 2. 頁首控制

- [x] 2.1 `src/ui_v2/pages/skill_page_v2.py`：頁首新增搜尋框（QLineEdit；清除鈕用 `src/ui_v2/components.py` 的 `icon_button("x", ...)`）與「只看已設定」切換 chip；兩者以 AND 組合成 predicate 套到每一欄；rebuild 後重新套用目前條件
- [x] 2.2 `src/ui_v2/pages/skill_page_v2.py`：`_on_toggle_all` 依「Bulk quick-toggle asks for confirmation」先跳 `QMessageBox.question`（與 command_page_v2 / message_page_v2 的危險操作確認同一模式），內容寫出動作名稱與技能總數（常駐／循環要提醒會同時顯示小窗），取消就 return
- [x] 2.3 `src/ui_v2/pages/skill_page_v2.py`：按鍵橫軸 chip 改為可點擊，點擊先清除會擋住目標卡的搜尋／篩選，再呼叫所屬欄的 `reveal_card`；清除篩選時以 `show_toast(self.app, ...)` 告知「已清除篩選以顯示 X」
- [x] 2.4 `src/ui_v2/pages/skill_page_v2.py`：`_show_help` 的「點技能圖示」說明改為描述卡片圖示可試倒數，並補上搜尋、只看已設定、橫軸 chip 跳轉

## 3. 卡片

- [x] 3.1 `src/ui_v2/pages/skill_card_v2.py`：依「Card skill icon triggers a countdown」讓 `SkillIconBadge` 可點擊（手指游標 + tooltip），左鍵呼叫 `app.window_manager.trigger_skill(skill_id)`
- [x] 3.2 `src/ui_v2/pages/skill_card_v2.py`：依「State checkbox tooltips explain behaviour」改寫 常／循／提 tooltip

## 4. 驗證

- [x] 4.1 `verify_skill_page_v2.py`：新增檢查 — 搜尋命中與清空還原、只看已設定、確認框取消不呼叫 `toggle_all`、確認後呼叫一次、點圖示呼叫 `trigger_skill`、橫軸 chip 跳轉不呼叫 `set_group_collapsed`、tooltip 文字
- [x] 4.2 設 PYTHONUTF8=1 跑 `python -m pytest tests/ -q` 與 `verify_skill_page_v2.py` 全綠（v4.13.0 基準 311 passed），再啟動 `python main.py` 手動操作搜尋、篩選、批次確認、點圖示試倒數、橫軸 chip 跳轉；無法驗證的明確標「未驗證」
