## ADDED Requirements

### Requirement: Skill page search filters cards by name

`SkillPageV2` SHALL provide a search input in the page header. Typing SHALL filter cards in all three columns by case-insensitive substring match on the skill `name`. While the query is non-empty, a group containing at least one match SHALL be shown expanded with only matching cards visible, and a group with no match SHALL be hidden entirely. The filter SHALL NOT call `app.set_group_collapsed` or modify `collapsed_groups`. Clearing the query SHALL restore each group to its persisted collapse state.

#### Scenario: Search narrows visible cards

- **WHEN** the user types "祈禱" and the player column contains 神聖祈禱 (group 主教, collapsed) and 聖靈祈禱 (group 主教)
- **THEN** group 主教 is shown expanded with only those two cards visible, every other player group is hidden, and `app.set_group_collapsed` is not called

#### Scenario: Clearing search restores collapse state

- **WHEN** the user clears the search input
- **THEN** every group is visible again and each group's expanded/collapsed state equals `app.is_group_collapsed(category, subcategory)`

### Requirement: Show-configured-only filter

`SkillPageV2` SHALL provide a toggle chip labelled 只看已設定. When on, only cards whose skill has a non-empty hotkey, or permanent or loop enabled in the current profile, SHALL be visible; groups with no such card SHALL be hidden and groups with such cards SHALL be shown expanded without persisting. The filter SHALL combine with the search query using AND.

#### Scenario: Only configured cards visible

- **WHEN** the toggle is on and only 神聖祈禱 has a hotkey and 楓葉祝福 is permanent
- **THEN** exactly those two cards are visible across all columns

### Requirement: Bulk quick-toggle asks for confirmation

Clicking a header quick-toggle chip (常駐 / 循環 / 提醒) SHALL open a confirmation dialog stating the action and the number of affected skills before calling `app.toggle_all(key)`. Choosing cancel SHALL NOT call `app.toggle_all`.

#### Scenario: Cancel bulk toggle

- **WHEN** the user clicks 常駐 and chooses cancel in the confirmation
- **THEN** `app.toggle_all` is not called

#### Scenario: Confirm bulk toggle

- **WHEN** the user clicks 提醒 and confirms
- **THEN** `app.toggle_all("alert")` is called once

### Requirement: Card skill icon triggers a countdown

The skill icon on `SkillCardV2` SHALL use a pointing-hand cursor, carry a tooltip explaining that clicking starts a countdown, and on left click SHALL call `app.window_manager.trigger_skill(skill_id)` once. The page help text SHALL describe this behaviour.

#### Scenario: Click icon

- **WHEN** the user left-clicks the 神聖祈禱 card icon
- **THEN** `app.window_manager.trigger_skill("holySymbol")` is called once

### Requirement: Hotkey bar chip jumps to its card

Each chip in the header hotkey bar SHALL be clickable. Clicking SHALL make the target card visible (temporarily expanding its group without persisting, and clearing any active search or filter that hides it), scroll its column so the card is in view, and highlight the card for about 1.5 seconds.

#### Scenario: Jump to a card in a collapsed group

- **WHEN** the user clicks the chip for 神聖祈禱 while group 主教 is collapsed
- **THEN** the 神聖祈禱 card is visible and scrolled into view, and `app.set_group_collapsed` is not called

### Requirement: State checkbox tooltips explain behaviour

The 常 / 循 / 提 checkboxes on `SkillCardV2` SHALL have tooltips that explain the behaviour, not only the name: 常駐 keeps the countdown window shown and restarts on hotkey; 循環 restarts automatically when the countdown reaches zero; 提醒 flashes and plays a sound N seconds before the end.

#### Scenario: Tooltip text

- **WHEN** a card is built
- **THEN** the 常 checkbox tooltip contains "按快捷鍵重新計時" and the 循 checkbox tooltip contains "自動重新"
