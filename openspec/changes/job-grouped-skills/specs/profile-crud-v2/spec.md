## ADDED Requirements

### Requirement: New profile can be created from a job template

`ProfileManagerDialogV2` 新增 button SHALL open a dialog (subclass of `BaseDialogV2`) containing a name input and a template combo box. The combo's first item SHALL be `不使用範本（全部技能，預設折疊）`, followed by every key of `JOB_TEMPLATES` in order. On confirm with a non-empty name the dialog SHALL call `app.create_profile(name, template=<key or None>)`. `AppCoreMixin.create_profile(name, template=None)` SHALL build the factory default state; when `template` is given it SHALL additionally set `collapsed_groups` from `build_template_overrides` and set `permanent[sid] = True` and `alert_enabled[sid] = True` for each template buff id that exists in the loaded skills. When `template` is None, the saved profile SHALL contain an empty `collapsed_groups`, so the default collapse rule applies (all player job groups collapsed except 共通).

#### Scenario: Create with bishop template

- **WHEN** the user enters "主教練功" and selects template "主教" then confirms
- **THEN** `app.create_profile("主教練功", template="主教")` is called once
- **THEN** the saved profile has `collapsed_groups["player:主教"] == False`, `collapsed_groups["player:英雄"] == True`, and `permanent["holySymbol"] == True`

#### Scenario: Create without template

- **WHEN** the user confirms with the first combo item selected
- **THEN** `app.create_profile(name, template=None)` is called and the saved profile has an empty `collapsed_groups`

#### Scenario: Cancel creates nothing

- **WHEN** the user cancels the new-profile dialog or submits an empty name
- **THEN** `app.create_profile` is NOT called
