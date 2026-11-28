## Why

Artale 2026-11-24「皇家騎士團登場及冒險家平衡調整」新增 5 個皇家職業並調整冒險家四轉技能。技能頁玩家欄已有 31 張卡、分組只到「劍士／法師…」五大類，補上新技能後會更長、找卡困難；使用者通常只玩 1~2 個職業，需要按職業分組、可折疊，並在新增配置時用職業範本一鍵帶出常用 buff。

## What Changes

- 技能資料：在 `config.json → skills` 新增 28 個 player 技能（冒險家四轉漏掉的 7 個 + 皇家五職 21 個），秒數全部來自官方 patch notes；官方未列秒數者本次不加，列入清單交使用者決定
- 既有 31 個玩家技能的 `subcategory` 從五大類改為職業分組（共通、英雄、聖騎士、黑騎士、法師共通、火毒、冰雷、主教、弓箭手共通、箭神、神射手、盜賊共通、夜使者、暗影神偷、拳霸、槍神、皇家共通、聖魂劍士、烈焰巫師、破風使者、暗夜行者、閃雷悍將）；**技能 id 不變**
- 新技能附非遊戲版權的幾何 placeholder 圖示（`images/職業-技能名.png`），由新腳本產生
- 技能欄子分類標題可點擊折疊／展開，顯示 chevron 箭頭；玩家欄分組依固定職業順序排列
- 折疊狀態存於 profile 新欄位 `collapsed_groups`（per-profile），切換配置時跟著切換
- 配置管理「新增」可選職業範本：只展開該職業相關分組，並把該職業常用 buff 預設為常駐 + 提前提示；不選範本（預設）時全部技能列出、玩家職業分組預設折疊

## Capabilities

### New Capabilities

- `job-skill-groups`: 玩家技能的職業分組定義（分組順序、預設折疊規則）與職業範本（展開分組 + 常用 buff 預設狀態）

### Modified Capabilities

- `skill-cooldown-ui-v2`: 子分類標題可折疊／展開、玩家欄分組依職業順序排序
- `profile-crud-v2`: 新增配置可選職業範本
- `data-format`: profile 新增 `collapsed_groups` 欄位

## Impact

- Affected specs: job-skill-groups（新）、skill-cooldown-ui-v2、profile-crud-v2、data-format
- Affected code:
  - New: src/domain/job_groups.py, scripts/gen_job_skill_icons.py, tests/test_job_groups.py, images/ 下 28 個新技能 placeholder 圖示
  - Modified: config.json（只改 player 技能 subcategory + 追加新技能；保留主 session 未 commit 的 boss 與秒數修正）, src/domain/services.py, src/ui/app_core.py, src/ui_v2/pages/skill_column_v2.py, src/ui_v2/pages/skill_page_v2.py, src/ui_v2/dialogs/profile_manager_dialog_v2.py, docs/DATA_FORMAT.md, docs/PROJECT.md, verify_skill_page_v2.py, verify_profile_crud_v2.py
  - Removed: (none)
- 基準版本：v4.13.0（3170c69）。v4.13.0 對本 change 涉及的檔案只有 skill_page_v2.py 改用 src/ui_v2/components.py 的 clear_layout_widgets，其餘（services、app_core、skill_column_v2、profile_manager_dialog_v2、profile 欄位）未變
- 不動：src/ui/skill_window.py、src/ui/window_manager.py（另一 session 修改中）、version.py
