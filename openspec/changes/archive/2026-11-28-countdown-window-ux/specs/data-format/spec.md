## ADDED Requirements

### Requirement: Countdown window display settings in global mutable zone

`config_user.json → settings` SHALL store two global booleans for the countdown windows: `countdown_urgent_color` (default `true`) and `skill_window_click_through` (default `false`). Both SHALL be listed in `ConfigManager.DEFAULT_USER_SETTINGS`. They MUST NOT be stored in `profiles/{name}.json` or in the static zone of `config.json`. When a key is absent (settings written by an older version), the app SHALL use the default value.

#### Scenario: Fresh install defaults

- **WHEN** `ConfigManager` creates a new `config_user.json` from `DEFAULT_USER_SETTINGS`
- **THEN** settings contain `countdown_urgent_color: true` and `skill_window_click_through: false`

#### Scenario: Upgrade from older settings

- **WHEN** an existing `config_user.json` has no `skill_window_click_through` key
- **THEN** the app starts with click-through disabled
