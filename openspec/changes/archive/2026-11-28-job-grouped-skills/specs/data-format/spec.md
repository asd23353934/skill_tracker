## MODIFIED Requirements

### Requirement: Profile zone stores all per-profile user state

The `profiles/{name}.json` file SHALL be the sole storage location for:
`hotkeys`, `permanent`, `loop`, `alert_enabled`, `cooldown_overrides`,
`alert_seconds_overrides`, `sound_overrides`, `alert_sound_overrides`,
`collapsed_groups`.

`collapsed_groups` SHALL be a dict mapping `"<category>:<subcategory>"` to a boolean (`true` = collapsed). A missing key or a missing `collapsed_groups` field SHALL fall back to the default collapse rule defined in the `job-skill-groups` capability. `SkillService.serialize_to_dict()` SHALL include `collapsed_groups` so that `auto_save_current_profile()` does not drop it.

No duplicate copy of these fields SHALL exist in `config.json`.

#### Scenario: Skill hotkey is read from profile only

- **WHEN** the application loads or switches profiles
- **THEN** skill hotkeys SHALL be read exclusively from `profiles/{name}.json → hotkeys`
- **THEN** any `hotkey` field in `config.json → skills[]` SHALL be ignored

#### Scenario: Profile fields are complete on load

- **WHEN** `ConfigManager.load_profile()` loads a profile missing a required key
- **THEN** the missing key SHALL be filled with an empty dict `{}`
- **THEN** the application SHALL continue normally without error

#### Scenario: Collapse state survives auto-save

- **WHEN** a profile with `collapsed_groups = {"player:主教": false}` is loaded and any skill setting is changed
- **THEN** the re-saved profile still contains `collapsed_groups = {"player:主教": false}`
