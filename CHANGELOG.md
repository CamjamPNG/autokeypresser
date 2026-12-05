# Changelog

All notable changes to AutoKeyPresser are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and
this project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
Entries for versions 1.0 through 2.0 were reconstructed on 2026-11-19 from the
published GitHub release notes and the repository history.

## [Unreleased]

### Added

- Importing a `.akpt` theme now measures its contrast before it is applied. A theme
  whose text is hard to read on the window, on a panel, or in a field is named by
  colour pair with its ratio — `panel and card text: text #1b1e26 on panel #191c24,
  1.02:1 (needs 4.5:1)` — and the import asks first. Declining keeps the current
  theme and writes nothing, not even the saved copy the import would have made;
  importing anyway applies the theme exactly as before. The ratio is the WCAG 2.1
  one, computed from sRGB-linearised relative luminance over the three body-text
  pairs the styles actually draw (`text` on `window`, `panel` and `input`), so the
  six built-in themes are untouched and a normal import raises no prompt. Only
  **Import...** is measured: switching between installed themes, the remembered
  theme at startup and a `.akpt` path passed on the command line all skip the
  check. The ratio a user is shown is floored, so a failing pair always reads
  below 4.5:1 rather than rounding up to it.

- The last recording now survives closing the window. Stopping a recording writes the
  take to `~/.autokeypresser/.recording-draft.akp` through the same `save_macro` the
  Save button uses, so the draft is an ordinary `.akp` the existing loader reads, and
  the next launch offers it back in a notice that names how many actions it holds. The
  notice appears once per launch, never takes the keyboard, and is closed by its own
  buttons or Escape. Declining with "Not now" keeps the draft rather than deleting it,
  because the draft is the only copy of that take. The draft goes away when the take is
  saved under a name or replaced by a new recording, and only then: a restore that is
  never saved, or a `.akp` loaded from elsewhere, leaves it in place. Recording over an
  earlier draft says so — `Recorded 12 actions · draft replaced the earlier unsaved
  take` — instead of reporting a fresh save. Save refuses to write to the draft's path
  even when that name is typed into the dialog, case-folded and tolerant of the trailing
  dots Windows drops, so a restored take can never be mistaken for a saved file and a
  cancelled save writes nothing; the leading dot only keeps the file out of a picker's
  listing on Linux and macOS, so the name check is what protects it on every platform.
  Restore reads the draft again when it is clicked, so a notice left open while a new
  take is recorded cannot swap the older take in and delete the newer one. The write goes
  through a temporary file in the same directory, is flushed to disk, and is renamed with
  `os.replace`, so a crash or a full disk mid-write leaves the previous draft intact
  instead of a truncated file the checksum would reject; an empty take is not written at
  all, so stopping a recording the instant it starts cannot wipe a larger draft from an
  earlier session. Closing the window while
  a recording runs stops it first, which is the case that used to lose the take. A draft
  that cannot be read is named in a notice with the loader's own reason and left on disk
  rather than deleted or silently skipped, and the notice says deleting that file is what
  stops it. The file is written on the Tk thread, the same
  thread that stops the recorder, and no new work touches the window from another thread.
- A step count in the status line while a sequence runs, so a stalled profile says
  where it stopped instead of only how many actions landed. The engine's `status`
  message now carries the step's place in the pass and the pass's own length beside
  the running count — `("status", count, index, total)` — and the run plan reads
  `Running · Step 2 of 5 · 12 actions`. The index counts 1..N within one pass of the
  profile's steps and returns to 1 when the next repeat cycle starts. Each step posts
  twice, once as it starts with the count that has landed and once as its own action
  lands, so the line names the step in flight for the whole of a drag or a hold — a
  run that hangs inside a step has already said which step it is on rather than naming
  the step before it. A per-step delay is a pause after the action and posts nothing,
  so it never advances the index on its own, and a drag or a hold is one step like any
  other. A single action, from the card or from a one-step profile, reports `1 of 1`
  and keeps the plain count-only line, because one action has no position to place. The
  run plan takes its steps from the engine's own `run_actions`, so the pre-roll line
  and the per-action messages count one list. The final `done` message keeps its
  existing shape exactly — one argument, the count — so the count-mode tests, the limit
  message, and the re-queue path read it unchanged.
- Drag mode beside Mouse, Keyboard, and Text in the Action card, for the gestures a
  click at a point cannot express: a slider, a window move, a file dragged onto a
  folder. The card takes the start point, the end point, the button, and a travel time
  in milliseconds, and the engine presses at the start, moves to the end in small
  steps over that time, and releases. The release is guaranteed: it sits in a `finally`
  around the press and the travel, so Stop or F12 mid-drag, a failed move, the
  stop-after deadline, or the end of the run all release the button before the run
  ends. A drag in flight counts as the action in flight for the stop-after deadline
  the same way a hold does: it finishes at the pace it was given and the deadline
  ends the run afterwards, so a run may last up to one drag longer than its limit
  instead of a slider snapping back mid-travel. A drag step is stored as an
  optional `"drag"` key on the action (`to_x`, `to_y`, `duration_ms`), so every profile
  written before this change loads and runs exactly as it did, and an older build
  reading a newer `profiles.json` ignores the key and performs the click it always did.
  The step list names it, as in `3. Drag Left button (100, 200) → (400, 200) · 400 ms
  travel`, and a step the card cannot reproduce stays queued and runs from what the
  profile stores.
- Text mode beside Mouse and Keyboard in the Action card. A whole printable string is
  sent through `pyautogui.write` as one action, so typing a sentence, a URL, or a
  command line is a single step instead of one key press per character. Text actions
  are stored as an optional `"text"` field in profiles and saved settings, so existing
  profiles and configuration files load unchanged.
- Start delay of 0 to 30 seconds in the run plan, with a live countdown in the run
  card. The wait happens inside the engine before the first action, so it applies to
  a hotkey start as well as the Start button, and Stop or F12 during the countdown
  ends the run without sending anything. The delay is saved as `"start_delay_s"` and
  defaults to `"0"`, which keeps the previous timing exactly.
- Step editor in the profile dialog, replacing the read-only detail pane. A profile's
  steps are listed in order, and Move up, Move down, Remove, and Replace with current
  action change that list in place; Save steps writes it back. The dialog shows
  whether the list matches what is on disk, and Close or Escape asks before discarding
  edits and never writes them. Save current now asks before it replaces a profile's
  stored steps with the action card, so a sequence is not shrunk by one click. Profiles
  keep their existing `"actions"` list on disk, so saved profiles load in older builds
  unchanged.
- A delay of its own for any profile step, set in the step editor's Step delay field.
  A step that carries `"delay_ms"` waits that long before the next step instead of the
  global interval, so a sequence can click, pause two seconds, and then type without
  being recorded as a macro. Steps without the field keep the global interval exactly
  as before, and the key is simply absent from old profiles, so no conversion step is
  needed and older builds ignore it. The list names the pause, as in
  `2. Key B · then waits 2000 ms`.
- Stop after in the run plan: an until-stopped run can be given a duration in minutes and
  ends itself at that deadline, with Stop or F12 still ending it sooner. The deadline is
  checked on the same pause that paces the loop, so a run stops on time even when the
  interval or a step delay is longer than the time left, and it never waits out a pause
  it will not use. The final `done` message is the one a manual stop sends; the status
  line names the limit as the reason (`Stopped · 45 min limit · 1200 actions`). The clock
  starts when the actions begin, so a start delay is not counted against the limit. An
  exact-count run ignores it entirely. The value is saved as `"stop_after_min"` and
  defaults to `"0"`, which means no limit.
- A hotkey of its own for any saved profile, set in the profile dialog's Hotkey
  row and registered with the same pynput listener as the quick-toggle and F12, so a
  favourite sequence starts from any app while the window stays in the background.
  The combination is stored as an optional `"hotkey"` key inside the profile's own
  entry, which is absent from every existing file and ignored by older builds. The
  listener is rebuilt only when the set of combinations changes, so adding, editing,
  renaming, or deleting a profile never doubles a handler or leaves a dead binding
  behind. The quick-toggle hotkey, F12, and every other profile count as taken: a
  clash is skipped at registration with a line naming the profile that owns the
  combination, and a hand-edited value this build cannot parse is named the same way
  instead of stopping the app. A typed key needs a modifier in front of it, so a bare
  letter or digit is refused rather than firing while you type, while a bare function
  key such as F9 is a normal global binding. Pressing a profile hotkey while a run is
  already going says so instead of queueing the sequence behind it. The quick-toggle
  callback posts through the same queue as the profile ones, and F12 halts the run on
  the keyboard thread before the window catches up, so a dialog cannot hold the stop
  while input keeps going; no listener callback touches the interface from pynput's
  thread. F12 still stops a hotkey-started run, and a profile started this way behaves
  exactly like one started by Run sequence. Save current writes the hotkey row the
  same way Save steps does.
- Startup notice when input automation cannot work on this PC. A Wayland session is
  now reported at launch with what actually fails (keys and clicks from this app do
  not reach native Wayland windows, and the global hotkey and F12 only see X11
  windows there), with the note that an app running under XWayland still receives
  input, and with the fix when the target is a Wayland app: log out and pick an
  Xorg or X11 session at the login screen. macOS without the
  Accessibility permission is reported the same way, naming System Settings >
  Privacy & Security > Accessibility for Start, with Input Monitoring mentioned
  only for the hotkey and macro recorder. The check reads `XDG_SESSION_TYPE` and
  the macOS trust answer through `ctypes`, both standard library, and shows a
  single dismissible notice that never blocks the window; Windows, X11, and any
  session it cannot read stay silent, so a failed check never raises a false alarm.
- Convert to profile in Macro studio, which turns a recorded or loaded `.akp` into
  editable profile steps instead of an opaque recording. Each key press/release pair
  becomes one hold action carrying the duration measured from the recording's own
  timestamps, each mouse press/release pair a fixed-point click at the recorded point
  with its button (held for longer than 500 ms), and the pauses between steps are
  carried across so the rhythm survives. The steps open in the profile dialog as an
  unsaved draft under a name no stored profile holds, so they can be reordered,
  replaced, or given their own delays and nothing is written until Save steps. The
  conversion reports what a profile step cannot express yet - "12 scroll events could
  not be converted" - and counts unclosed presses and stray releases instead of
  dropping them. The conversion itself is a pure function over the recorded events in
  `autoclicker/macro.py`, and `.akp` and profile files keep their existing shape.

### Fixed

- A run with a "Stop after" limit could send an extra action past the deadline on
  Windows. The engine compares the monotonic clock against the deadline, and Windows'
  clock is coarser than the millisecond the check assumed: CPython 3.12 reads
  `GetTickCount64`, whose resolution is 15.625 ms, so a check taken just after the pause
  clamped to the deadline could still report the previous tick and start another step.
  The deadline now allows one tick of the clock it reads, taken from the platform's own
  reported resolution rather than assumed.
- A "Stop after" run could still miss that deadline by one action on Windows, because one
  tick of slack sat exactly on the boundary: the coarse clock can report up to a tick
  behind real time both where the deadline is taken and where it is checked. The check now
  allows two ticks of the resolution it measures from the platform, so on that clock a run
  may stop up to about 47 ms - three ticks - before its limit, where it could already stop
  up to about 31 ms early. That is under a tenth of a percent of a one-minute limit, the
  smallest the app accepts, so it stays invisible where limits are set in whole minutes.

## [2.0] - 2026-09-16

### Added

- Aurora theme as the new default, with refreshed palettes for the existing built-in
  themes.
- Live run-plan summary in the action, timing, and run-plan workspace.

### Changed

- Redesigned the desktop workspace along with the profile, appearance, hotkey, help,
  and macro controls.
- Clearer running, stopped, recording, and emergency-stop states.
- Hold duration and randomized interval settings now persist between launches.
- Updated installer and package-manager metadata for version 2.0.
- Existing `.akp` macros, `.akpt` themes, profiles, and saved settings load unchanged.

## [1.6] - 2026-08-15

### Added

- Five built-in themes: Classic Gray, Midnight, Ocean, Forest, and Sunset.
- Live theme selector with apply, import, export, and a remembered selection.
- Proprietary `.akpt` theme files with signature, version, colour and font
  validation, and SHA-256 integrity checks, plus a Windows file association.
- `THEMING.md` and the complete GitHub Wiki documentation set.

### Changed

- Updated package-manager manifests and cross-platform CI release validation.

## [1.5] - 2026-08-15

### Added

- Keyboard and mouse macro recorder with playback of recorded timing.
- Proprietary `.akp` macro files with signature, version, and SHA-256 validation,
  plus a Windows file association.
- GitHub Actions CI across Windows, Linux, and macOS, with automated release builds
  for the portable and installer packages.
- Contributor, security-report, and issue-template files.
- Package-manager manifests for winget, Chocolatey, Scoop, Homebrew, and the AUR.

## [1.4] - 2026-08-15

### Fixed

- Removed PyAutoGUI's default 100 ms pause between calls, so zero and low interval
  settings run at the configured speed instead of stalling near 10 actions per second.

## [1.3] - 2026-08-15

### Added

- F12 emergency stop that always halts active input.
- Hold mode for keyboard keys and mouse buttons with a configurable hold duration.
- Randomized interval mode with minimum and maximum values and range validation.

### Changed

- Update checks and installer metadata synchronised to version 1.3.

## [1.2] - 2026-08-15

### Added

- Saved profiles with a profile manager for save, load, and delete.
- Multiple keyboard and mouse actions in one sequence, with a sequence runner
  supporting repeat counts.
- Profile data stored in the user AutoKeyPresser configuration directory.

## [1.1] - 2026-08-15

### Added

- Background GitHub release update checks with an in-app prompt for newer versions.
- Windows installer download and launch flow, with a release-page fallback on Linux
  and macOS.

## [1.0] - 2026-08-15

### Added

- First public release: intervals from milliseconds to hours, keyboard keys with
  Ctrl, Shift, Alt, and Win/Cmd modifiers, left, right, and middle mouse buttons,
  single and double presses.
- Fixed repeat counts or repeat until stopped, with the live cursor or a fixed X/Y
  coordinate.
- Configurable global start/stop hotkey, F6 by default.
- Portable and installer builds for Windows, Linux, and macOS.

[Unreleased]: https://github.com/CamjamPNG/autokeypresser/compare/v2.0...HEAD
[2.0]: https://github.com/CamjamPNG/autokeypresser/compare/v1.6...v2.0
[1.6]: https://github.com/CamjamPNG/autokeypresser/compare/v1.5...v1.6
[1.5]: https://github.com/CamjamPNG/autokeypresser/compare/v1.4...v1.5
[1.4]: https://github.com/CamjamPNG/autokeypresser/compare/v1.3...v1.4
[1.3]: https://github.com/CamjamPNG/autokeypresser/compare/v1.2...v1.3
[1.2]: https://github.com/CamjamPNG/autokeypresser/compare/v1.1...v1.2
[1.1]: https://github.com/CamjamPNG/autokeypresser/compare/v1.0...v1.1
[1.0]: https://github.com/CamjamPNG/autokeypresser/releases/tag/v1.0
