# job-skill-groups Specification

## Purpose

TBD - created by archiving change 'job-grouped-skills'. Update Purpose after archive.

## Requirements

### Requirement: Player skill groups have a fixed job order

The system SHALL define the player group order in `src/domain/job_groups.py` as `PLAYER_GROUP_ORDER` (a list of subcategory names). The player column SHALL render its sections in that order; subcategories absent from `PLAYER_GROUP_ORDER` SHALL be appended after the known groups in config.json first-appearance order. Groups with zero skills SHALL NOT be rendered. Boss and item columns SHALL keep config.json first-appearance order.

#### Scenario: Sections sorted by job order

- **WHEN** the player category contains subcategories in config order `["槍神", "共通", "主教", "自訂"]`
- **THEN** the rendered section order is `["共通", "主教", "槍神", "自訂"]`


<!-- @trace
source: job-grouped-skills
updated: 2026-11-28
code:
  - .release_notes_v4.8.0.md
  - .release_notes_v4.9.0.md
-->

---
### Requirement: Group collapse key and default collapse rule

A collapse key SHALL be `"<category>:<subcategory>"`. `is_group_collapsed(category, subcategory, collapsed_map, group_has_state)` SHALL return the explicit boolean when the key exists in `collapsed_map`. When the key is absent it SHALL return the default: `False` for non-player categories, `False` for the player group `共通`, `False` for a player group where `group_has_state` is True (at least one skill in the group has a hotkey, permanent or loop set in the current profile), otherwise `True`.

#### Scenario: Default collapse resolution

- **WHEN** `is_group_collapsed` is called with the inputs below
- **THEN** it returns the values in the example table

##### Example: default rule

| category | subcategory | collapsed_map | group_has_state | Expected |
| -------- | ----------- | ------------- | --------------- | -------- |
| player | 主教 | {} | False | True |
| player | 主教 | {} | True | False |
| player | 共通 | {} | False | False |
| boss | 拉圖斯 | {} | False | False |
| player | 主教 | {"player:主教": False} | False | False |
| player | 共通 | {"player:共通": True} | False | True |


<!-- @trace
source: job-grouped-skills
updated: 2026-11-28
code:
  - .release_notes_v4.8.0.md
  - .release_notes_v4.9.0.md
-->

---
### Requirement: Job templates define expanded groups and default buffs

`src/domain/job_groups.py` SHALL expose `JOB_TEMPLATES`, an ordered mapping from template display name to `{"groups": [subcategory, ...], "buffs": [skill_id, ...]}`, covering the 12 explorer 4th-job classes and the 5 Cygnus Knight classes. `build_template_overrides(template_name, all_player_groups)` SHALL return `{"collapsed_groups": {...}, "permanent_on": [...]}` where every player group in `all_player_groups` maps to `True` (collapsed) except groups listed in the template, which map to `False`. Unknown template names SHALL raise `KeyError`. Skill ids listed in `buffs` that do not exist in the loaded skills SHALL be ignored by the caller.

#### Scenario: Bishop template

- **WHEN** `build_template_overrides("主教", ["共通", "法師共通", "主教", "英雄"])` is called
- **THEN** `collapsed_groups` equals `{"player:共通": False, "player:法師共通": False, "player:主教": False, "player:英雄": True}`
- **THEN** `permanent_on` contains `holySymbol` and `mapleWarrior`

#### Scenario: Unknown template

- **WHEN** `build_template_overrides("不存在", ["共通"])` is called
- **THEN** `KeyError` is raised

<!-- @trace
source: job-grouped-skills
updated: 2026-11-28
code:
  - .release_notes_v4.8.0.md
  - .release_notes_v4.9.0.md
-->