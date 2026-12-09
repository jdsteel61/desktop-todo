# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [1.2.0] - 2026-12-09

### Added
- **One-off due dates:** add `@today`, `@tomorrow`/`@tmrw`, weekdays (`@fri`), relative offsets (`@+3d`, `@+2w`), or calendar dates (`@2026-12-20`, `@12-20`) when adding or renaming (`@-` clears). Shows subtle `today` and overdue (`2d late`) indicators and sorts dated tasks earliest-first within each priority tier.
- **Light theme** (`light`) with contrast-tuned priority colours alongside `dark`, `amber`, and `green`.
- **Undo** (`u` or `Ctrl+Z`) covering the last 20 task edits, completions, clears, and deletions.
- **Copy title** (`Ctrl+C`) in both the task list and done log.
- **Fast navigation** with `PgUp`, `PgDn`, `Home`, `End`, plus numpad digits (`0`–`9`), `+`, `-`, and `Enter`.
- **Single-instance focus:** launching `todo.pyw` again brings the existing window for that data file to the front instead of silently doing nothing.
- **Dynamic taskbar title** showing the open task count (e.g. `todo (6)`).
- Open-source hygiene: `CHANGELOG.md`, `SECURITY.md`, `.gitattributes`, and deferred roadmap ideas in `CONTRIBUTING.md`.

### Changed
- **Idle-efficient scheduling:** replaced the fixed 20-second polling timer with demand-driven wakeups aligned to exact minute/archive/midnight boundaries, pausing completely when hidden or when no timed tasks exist.
- **Cached text measurement:** cached `font.measure` widths per font size to cut redundant Tcl/GDI work during navigation and redraws.
- **Hardened atomic saves & loading:** added `flush()` + `os.fsync()` before atomic replace, UTF-8 BOM (`utf-8-sig`) tolerance, transient lock retries on read, non-colliding `.bad-*.json` backup names, finite/range timestamp validation, and dirty tracking so clean quits do not rewrite disk unnecessarily.
- **Hashed Win32 single-instance identifier:** scoped under `Local\` using a case-insensitive SHA-256 hash of the data path (fixing long-path and Windows case-sensitivity edge cases).

### Fixed
- Destroyed embedded `tk.Entry` widgets when closing input, fixing a child-widget leak on every add/rename.
- Ignored bare modifier keypresses (`Shift`, `Ctrl`, `Alt`, etc.) so they no longer cancel a pending `dd` delete or clear footer messages.
- Guarded `clip()` against zero/negative available widths and clamped `place()` so the top drag bar stays reachable on oversized or changed monitor layouts.
- Guarded `next_due()` and `log_row()` against Windows CRT `localtime` timestamp edge cases.

## [1.1.0] - 2026-11-24

### Changed
- Bounded the done log to the newest 500 entries so the log and `data.json` stay compact.
- Pixel-measured text layout with a right-aligned tab stop so emoji and CJK titles keep the box border aligned.

## [1.0.0] - 2026-11-24

### Added
- Initial release of `desktop-todo`: single-file, stdlib-only Windows desktop TUI to-do list (`todo.pyw`).
- Colour-coded priorities (`P0`–`P9`), daily/weekly/monthly repeating tasks, lingering done countdown, and done log.
- `dark`, `amber`, and `green` themes, adjustable font size and width, always-on-top, and optional start at login.
- Plain JSON storage with atomic replacement and backup-aside on corrupt files.
