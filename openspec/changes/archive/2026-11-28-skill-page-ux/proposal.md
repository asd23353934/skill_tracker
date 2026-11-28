## Summary

從使用者實際操作流程（找技能 → 設快捷鍵 → 切常駐／循環／提醒 → 改秒數／語音 → 切配置）優化技能倒數頁：加搜尋與「只看已設定」篩選、頁首批次切換加確認、卡片圖示可直接試倒數、按鍵橫軸 chip 可跳到對應卡片，並修正與實際行為不符的說明文字。

## Motivation

離屏渲染預設視窗（1240×760）時，每欄只看得到約 4 張卡（卡片高 112px）。玩家欄 31 張、BOSS 欄 31 張，加上 job-grouped-skills 擴充後會到 59 張，只能捲動找卡。操作中觀察到的痛點：

- 頁首「快速切換」的常駐／循環／提醒 chip 一鍵改動**所有**技能（含 BOSS、道具），沒有確認也不能復原；按「常駐」會一次建立 62 個倒數小窗（`AppCoreMixin.toggle_all` → `_update_persistent_skill`）
- 沒有搜尋：要設定某個技能只能逐欄捲動找
- 無法只看自己有在用的技能：快捷鍵或常駐分散在三欄之中
- 說明對話框寫「點技能圖示開始倒數」，但卡片上的技能圖示沒有任何點擊行為；不進遊戲就無法測試倒數小窗與語音
- 頁首按鍵橫軸列出已設快捷鍵，但 chip 不能點，無法反查是哪張卡
- 「常／循／提」只有單字 checkbox，tooltip 只寫「常駐」「循環」，沒說明行為差異

好用、保留不動：秒數 chip 修改後變色並附 ↺ 重置；靜音鈕紅底一眼可辨；已設快捷鍵的卡片背景微染；配置下拉 + 齒輪管理入口；詳細設定為非 modal。

## Proposed Solution

1. 頁首新增搜尋框：依技能名稱即時篩選三欄卡片（不分大小寫、部分符合）；有關鍵字時，命中的分組暫時展開、無命中的分組隱藏，**不改寫** `collapsed_groups` 持久值；清空後恢復原折疊狀態
2. 頁首新增「只看已設定」切換 chip：只顯示有快捷鍵、常駐或循環的卡片，可與搜尋同時使用
3. 快速切換 chip 點擊時先跳確認對話框，寫出動作與影響技能數（例如「將所有 62 個技能設為常駐，會同時顯示 62 個倒數小窗」）；取消則不做任何事
4. 卡片技能圖示可點擊：呼叫既有的 `app.window_manager.trigger_skill(sid)` 開始一次倒數（與按快捷鍵相同行為），游標改為手指並附 tooltip；說明對話框文字同步更新
5. 按鍵橫軸 chip 可點擊：捲動到對應卡片，必要時暫時展開其分組，並短暫高亮該卡片
6. 「常／循／提」checkbox 的 tooltip 改為完整說明（例：「常駐：小窗固定顯示，按快捷鍵重新計時」）

## Non-Goals

- 不改 `src/ui/skill_window.py`、`src/ui/window_manager.py`（倒數小窗歸另一個 session），只呼叫 window_manager 既有的 `trigger_skill`
- 不改 `src/ui/hotkey_manager.py`：快捷鍵捕捉「無法按 Esc 取消」、「搶走其他技能的鍵時沒說被搶的是誰」兩個痛點列為範圍外建議，交主 session 決定
- 不改 `AppCoreMixin.toggle_all` 的語意（仍是全部技能），只在 UI 端加確認
- 不重新設計卡片版面與高度（先靠折疊、搜尋、篩選解決找卡問題）
- 不顯示「倒數中」狀態（需要輪詢 window_manager 或新增訊號，留待後續）

## Alternatives Considered

- 快速切換改成只作用在「目前展開的分組」：語意變化大、使用者容易誤會，先用確認對話框擋誤觸
- 併入 job-grouped-skills：該 change 已有 17 個任務，UX 項目獨立審查與驗收較清楚；本 change 依賴其折疊機制，須在 job-grouped-skills apply 之後才 apply

## Impact

- Affected specs: skill-cooldown-ui-v2
- Affected code:
  - Modified: src/ui_v2/pages/skill_page_v2.py, src/ui_v2/pages/skill_column_v2.py, src/ui_v2/pages/skill_card_v2.py, verify_skill_page_v2.py
  - New: (none)
  - Removed: (none)
- 基準版本：v4.13.0（3170c69）；沿用 src/ui_v2/components.py 既有的 icon_button（搜尋清除鈕）與 show_toast，不另寫樣板
- 依賴：job-grouped-skills（`SkillColumnV2` 的分組 header 與折疊狀態）
