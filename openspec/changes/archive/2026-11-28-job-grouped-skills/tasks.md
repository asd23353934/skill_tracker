## 1. 分組與範本 domain 模組

- [x] 1.1 新增 `src/domain/job_groups.py`（Player skill groups have a fixed job order、Job templates define expanded groups and default buffs）：依「分組順序與範本集中在 src/domain/job_groups.py」實作 `PLAYER_GROUP_ORDER`、`JOB_TEMPLATES`（17 個範本，內容同 design 表）、`collapse_key()`、`sort_sections()`、`build_template_overrides()`
- [x] 1.2 在 `src/domain/job_groups.py` 實作 `is_group_collapsed()`（Group collapse key and default collapse rule），遵循「預設折疊規則與舊配置相容」（缺鍵：非 player 展開、共通展開、有狀態分組展開、其餘折疊）
- [x] 1.3 新增 `tests/test_job_groups.py`：涵蓋 spec 的 default rule 表格 6 列、Bishop template、Unknown template KeyError、`sort_sections` 排序（含未知分組附加在後）

## 2. 折疊狀態持久化

- [x] 2.1 `src/domain/services.py`（Profile zone stores all per-profile user state）：依「折疊狀態存在 profile 的 collapsed_groups」在 `SkillService` 新增 `_collapsed_groups`、`get_collapsed_groups()`、`set_group_collapsed()`，並納入 `serialize_to_dict()` / `load_from_profile()` / `reset_all_to_defaults()`
- [x] 2.2 `tests/test_services.py` 新增測試：載入含 `collapsed_groups` 的 profile → 修改其他設定 → `serialize_to_dict()` 仍保留該值
- [x] 2.3 `src/ui/app_core.py`：新增 `is_group_collapsed(category, sub)`（計算 group_has_state：該分組技能有快捷鍵 / 常駐 / 循環）與 `set_group_collapsed(category, sub, collapsed)`（寫入後 `auto_save_current_profile()`）；`_build_factory_default_profile_state()` 加入 `collapsed_groups: {}`

## 3. 可折疊的子分類標題

- [x] 3.1 `src/ui_v2/pages/skill_column_v2.py`（Sub-section headers are collapsible）：依「子分類標題改為可點擊的 header widget」新增 `_GroupHeader`（chevron + 名稱 + 數量 + 橫線，點擊切換），`SkillColumnV2` 接收 category key，卡片照常建立註冊、折疊時 `setVisible(False)` 並呼叫 `app.set_group_collapsed`
- [x] 3.2 `src/ui_v2/pages/skill_page_v2.py`：傳 category key 給 `SkillColumnV2`；`_collect_sections("player")` 改用 `sort_sections()`
- [x] 3.3 `verify_skill_page_v2.py`：新增檢查 — 初始折疊狀態依 `app.is_group_collapsed`、點擊 header 切換卡片可見性並呼叫 `set_group_collapsed`、折疊卡片仍在 `skill_card_widgets`

## 4. 新增配置的職業範本

- [x] 4.1 `src/ui/app_core.py`：`create_profile(name, template=None)`，template 非 None 時套 `build_template_overrides()` 的 collapsed_groups 與 buff 的 permanent / alert_enabled（不存在的 id 略過）
- [x] 4.2 `src/ui_v2/dialogs/profile_manager_dialog_v2.py`（New profile can be created from a job template）：依「新增配置對話框加入職業範本下拉」新增 `_NewProfileDialogV2`（名稱 + 範本下拉），`_on_create` 改用它；取消或空名稱不呼叫 `create_profile`
- [x] 4.3 `verify_profile_crud_v2.py`：新增檢查 — 選「主教」範本建立後 profile 內 `collapsed_groups["player:主教"] is False`、`permanent["holySymbol"] is True`；不選範本時 `collapsed_groups == {}`

## 5. 技能資料與圖示

- [x] 5.1 `config.json`：依「既有技能重新分組」改 31 個 player 技能 subcategory，依「新增技能清單」在 player 區塊尾端追加 28 個技能（秒數取值依「計時秒數取值規則」；「官方未列秒數本次不加」清單內的技能不加）；寫回前後 `git diff config.json` 確認主 session 的 boss 技能與 4 個秒數修正仍在、楓葉祝福 270 / 魔力無限 423 / 精準砲擊 50 未變
- [x] 5.2 新增 `scripts/gen_job_skill_icons.py`（依「placeholder 圖示由腳本產生」），執行後產生 28 個 `images/<id>.png`，確認每個新技能 icon 檔都存在

## 6. 文件與驗證

- [x] 6.1 `docs/DATA_FORMAT.md`：profiles 欄位清單與 JSON 範例加入 `collapsed_groups`，說明 key 格式與缺鍵預設規則
- [x] 6.4 `docs/PROJECT.md`：專案結構的 src/domain 區塊加入 `job_groups.py`（職業分組順序 / 預設折疊規則 / 職業範本），scripts 區塊加入 `gen_job_skill_icons.py`
- [x] 6.2 設 PYTHONUTF8=1 跑 `python -m pytest tests/ -q` 全綠（v4.13.0 基準為 311 passed，加上本 change 新測試）；跑 `verify_skill_page_v2.py`、`verify_profile_crud_v2.py` 全綠
- [x] 6.3 啟動 `python main.py` 手動驗證：折疊 / 展開並重啟後保留、切換配置後折疊狀態跟著切、用「主教」範本新增配置後只展開共通 / 法師共通 / 主教且神聖祈禱為常駐；無法驗證的項目明確標「未驗證」
