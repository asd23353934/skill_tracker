## ADDED Requirements

### Requirement: Settings dialog exposes countdown window display options

`SettingsDialogV2` SHALL show a row labelled "倒數小窗" containing two checkboxes: "最後階段文字變色" bound to `countdown_urgent_color`, and "滑鼠穿透" bound to `skill_window_click_through`, with a hint line explaining that holding Ctrl+Shift temporarily allows dragging, resetting and closing windows while click-through is on. Both checkboxes SHALL be initialised from the current app values. `_build_result()` SHALL include both keys as booleans.

#### Scenario: Checkboxes reflect current values

- **WHEN** the dialog opens with `countdown_urgent_color = true` and `skill_window_click_through = false`
- **THEN** "最後階段文字變色" is checked and "滑鼠穿透" is unchecked

#### Scenario: Result carries both keys

- **WHEN** the user checks "滑鼠穿透" and confirms
- **THEN** the dict passed to `apply_settings` contains `skill_window_click_through: True` and `countdown_urgent_color` with the checkbox's state

### Requirement: apply_settings persists and applies countdown window options

`AppCoreMixin.apply_settings(result)` SHALL read `countdown_urgent_color` and `skill_window_click_through` from `result`, keeping the current value when a key is missing. It SHALL persist both through `config_manager.set_settings(...)` before `save()`, set `urgent_color_enabled` on every open SkillWindow, and call `window_manager.set_click_through_enabled(value)`. These two options MUST NOT cause windows to be closed and recreated.

#### Scenario: Toggling click-through takes effect without restart

- **WHEN** `apply_settings` receives `skill_window_click_through: True` while two windows are open
- **THEN** both windows become click-through, remain open with their countdown intact, and `config_user.json` settings contain `skill_window_click_through: true`

#### Scenario: Missing keys keep current values

- **WHEN** `apply_settings` receives a result without `countdown_urgent_color`
- **THEN** `self.countdown_urgent_color` keeps its previous value
