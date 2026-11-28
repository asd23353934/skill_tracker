## ADDED Requirements

### Requirement: Sub-section headers are collapsible

Each sub-section header in `SkillColumnV2` SHALL be clickable and SHALL display a chevron icon (`chevron-down` when expanded, `chevron-right` when collapsed) followed by the group name and skill count. Clicking the header SHALL toggle the visibility of that group's cards without rebuilding the page, and SHALL call `app.set_group_collapsed(category, subcategory, collapsed)` to persist the state. Cards of a collapsed group SHALL still be constructed and registered into the App widget dictionaries so hotkey triggers and `refresh_card` keep working. The initial collapsed state SHALL come from `app.is_group_collapsed(category, subcategory)`.

#### Scenario: Collapse a group

- **WHEN** the user clicks the expanded "主教" header in the player column
- **THEN** all 主教 cards become hidden, the chevron switches to `chevron-right`, and `app.set_group_collapsed("player", "主教", True)` is called once

#### Scenario: Expand a group

- **WHEN** the user clicks a collapsed header
- **THEN** its cards become visible, the chevron switches to `chevron-down`, and `app.set_group_collapsed(category, subcategory, False)` is called once

#### Scenario: Collapsed cards remain registered

- **WHEN** a group is collapsed on build
- **THEN** its skill ids are still present in `app.skill_card_widgets`

#### Scenario: Profile switch restores collapse state

- **WHEN** the user switches to another profile
- **THEN** the page rebuilds and each header reflects the new profile's collapse state
