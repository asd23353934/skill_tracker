# skill-window-ux Specification

## Purpose

TBD - created by archiving change 'countdown-window-ux'. Update Purpose after archive.

## Requirements

### Requirement: Urgent phase timer text color

While a SkillWindow is running, the system SHALL paint the timer text in an urgent color when the time left reaches the window's `alert_before_seconds` threshold. The time left is `total - elapsed` for both countdown skills and count-up monsters. The threshold SHALL be the same value used for the early alert (per-skill override or global value for skills, `alert_before` for monsters), independent of `alert_enabled`.
The urgent colors SHALL be `V2Theme.YELLOW` when time left is less than or equal to the threshold, and `V2Theme.RED` when time left is also less than or equal to `URGENT_FINAL_SECONDS` (3). When the threshold is 0, when the window is not running, or when the global setting `countdown_urgent_color` is false, the timer text SHALL use the normal color `V2Theme.TEXT_HI`.
The border flash behavior of the early alert MUST remain unchanged.

#### Scenario: Text color follows time left

- **WHEN** a running countdown window with threshold 10 ticks
- **THEN** the timer text color is chosen from the time left as in the example table

##### Example: color by time left (threshold 10)

| Time left (s) | Text color | Notes |
| ------------- | ---------- | ----- |
| 15.0 | TEXT_HI | above threshold |
| 10.0 | YELLOW | equal to threshold |
| 4.2 | YELLOW | above final seconds |
| 3.0 | RED | final seconds |
| 0.4 | RED | quick-second display |

##### Example: threshold below final seconds

| Threshold | Time left (s) | Text color |
| --------- | ------------- | ---------- |
| 2 | 2.5 | TEXT_HI |
| 2 | 1.8 | RED |
| 0 | 1.0 | TEXT_HI |

#### Scenario: Count-up monster uses time to target

- **WHEN** a running count-up monster window with `total = 60` and threshold 10 has elapsed 52 seconds
- **THEN** the timer text is painted in `V2Theme.YELLOW`

#### Scenario: Color resets when the cycle ends

- **WHEN** the countdown finishes, is reset to zero by the reset button, or a loop window starts its next cycle
- **THEN** the timer text color returns to `V2Theme.TEXT_HI`

#### Scenario: Global switch disables urgent color

- **WHEN** `countdown_urgent_color` is false and a running window's time left is 2 seconds with threshold 10
- **THEN** the timer text is painted in `V2Theme.TEXT_HI`


<!-- @trace
source: countdown-window-ux
updated: 2026-11-28
code:
  - .release_notes_v4.8.0.md
  - .release_notes_v4.9.0.md
-->

---
### Requirement: Click-through mode for countdown windows

When the global setting `skill_window_click_through` is true, every SkillWindow managed by WindowManager SHALL ignore mouse input so that clicks reach the window underneath. The system SHALL implement this with the Qt window flag `WindowTransparentForInput` on the existing native window, without recreating the window and without taking keyboard focus.
Windows created while click-through is active SHALL be click-through from creation. Turning the setting off SHALL make all windows accept mouse input again immediately.

#### Scenario: Enabling click-through applies to all open windows

- **WHEN** three countdown windows are open and the user enables click-through in the settings dialog and confirms
- **THEN** all three windows have `WindowTransparentForInput` set and stay visible

#### Scenario: New window inherits click-through

- **WHEN** click-through is enabled and the user triggers a skill that has no open window
- **THEN** the newly created window has `WindowTransparentForInput` set

#### Scenario: Disabling click-through restores interaction

- **WHEN** click-through is disabled in the settings dialog
- **THEN** all open windows clear `WindowTransparentForInput` and their reset and close buttons respond to clicks


<!-- @trace
source: countdown-window-ux
updated: 2026-11-28
code:
  - .release_notes_v4.8.0.md
  - .release_notes_v4.9.0.md
-->

---
### Requirement: Hold Ctrl+Shift to temporarily interact

While click-through is enabled and at least one window is open, WindowManager SHALL poll every 100 ms whether both Ctrl and Shift are held (via `GetAsyncKeyState` on Windows; always false on other platforms). While both are held, all windows SHALL accept mouse input so they can be dragged, reset and closed. When the keys are released, click-through SHALL be restored, but not before an in-progress group drag ends.
Polling SHALL stop when click-through is disabled or no window is open.

#### Scenario: Holding Ctrl+Shift unlocks windows

- **WHEN** click-through is enabled and the poll detects Ctrl and Shift both held
- **THEN** all open windows clear `WindowTransparentForInput`

#### Scenario: Releasing restores click-through

- **WHEN** the poll detects the keys are no longer both held and no drag is in progress
- **THEN** all open windows set `WindowTransparentForInput` again

#### Scenario: Release during drag waits for drag end

- **WHEN** the keys are released while a group drag is in progress
- **THEN** windows stay interactive until the drag ends, and click-through is restored on the next poll after the drag ends

#### Scenario: Only one modifier does not unlock

- **WHEN** only Ctrl is held
- **THEN** windows remain click-through


<!-- @trace
source: countdown-window-ux
updated: 2026-11-28
code:
  - .release_notes_v4.8.0.md
  - .release_notes_v4.9.0.md
-->

---
### Requirement: Hover tooltip shows window details

When the mouse hovers over a SkillWindow outside the reset and close buttons, the window SHALL show a tooltip with, one item per line: the name (`title` if set, otherwise the skill or monster `name`), the time left and the total time as `剩餘 <left> / 共 <total>`, the mode label, and `快捷鍵 <key>` when the window has a hotkey. Durations of 60 seconds or more SHALL be formatted as `m:ss`, shorter ones as `<n>秒`.
Mode labels SHALL be: `一般` for a plain skill, `常駐` for a permanent skill, `循環` for a loop skill, `怪物` for a count-up monster, and `怪物・循環` for a looping count-up monster.
Text from names and hotkeys MUST be HTML-escaped before being shown. Hovering the reset or close button SHALL keep showing that button's existing tooltip.

#### Scenario: Tooltip content for a running skill

- **WHEN** the mouse hovers the icon of a loop skill named "楓葉祝福" with total 270 s, 125 s left and hotkey F1
- **THEN** the tooltip lines are "楓葉祝福", "剩餘 2:05 / 共 4:30", "循環", "快捷鍵 F1"

##### Example: duration formatting

| Seconds | Text |
| ------- | ---- |
| 45 | 45秒 |
| 60 | 1:00 |
| 125 | 2:05 |
| 0 | 0秒 |

#### Scenario: Name is escaped

- **WHEN** a monster named "<b>王</b>" is hovered
- **THEN** the tooltip shows the literal text "<b>王</b>" rather than bold text

#### Scenario: Button tooltips are kept

- **WHEN** the mouse moves from the icon onto the close button
- **THEN** the tooltip changes to "關閉"


<!-- @trace
source: countdown-window-ux
updated: 2026-11-28
code:
  - .release_notes_v4.8.0.md
  - .release_notes_v4.9.0.md
-->

---
### Requirement: Multi-row layout uses real window height

WindowManager SHALL compute the vertical distance between rows of countdown windows as `SkillWindow.layout_height(window_size) + V_GAP`, where `layout_height` is the total height of a window that has a hotkey caption and no title, computed by the same formula SkillWindow uses for its own size. Column spacing, row capacity (10 per row) and direction SHALL stay unchanged. Closing a window SHALL keep re-flowing the remaining windows into the freed slots.

#### Scenario: Eleventh window does not overlap the first row

- **WHEN** eleven windows of size 96 are open
- **THEN** the eleventh window's bottom edge is above the first row's top edge by at least `V_GAP` pixels

##### Example: row offset by window size

| window_size | layout_height | row stride (V_GAP 6) |
| ----------- | ------------- | -------------------- |
| 48 | 91 | 97 |
| 96 | 174 | 180 |

<!-- @trace
source: countdown-window-ux
updated: 2026-11-28
code:
  - .release_notes_v4.8.0.md
  - .release_notes_v4.9.0.md
-->