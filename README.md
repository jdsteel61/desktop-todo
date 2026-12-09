# desktop-todo

A small, keyboard-driven to-do list that sits on your Windows desktop, drawn like a terminal UI.

![desktop-todo showing a list of tasks with coloured priorities](docs/screenshot.png)

- **One file, no dependencies.** Python's standard library only. Nothing to `pip install`.
- **Priorities** `P0`–`P9`, colour-coded and sorted to the top.
- **One-off due dates** (`@today`, `@tomorrow`, `@fri`, `@+3d`, `@2026-12-20`) with `today` and overdue indicators.
- **Repeating tasks** (daily, weekly, monthly) step aside until they're next due.
- **Finished tasks linger** struck through with a countdown, then move to a done log that keeps the newest 500.
- **Undo & copy** (`u` / `Ctrl+Z` to undo up to 20 changes, `Ctrl+C` to copy the selected title).
- **Any text**: emoji and CJK titles keep the box lined up.
- **Themes** (dark, light, amber, green), adjustable font size and width, always-on-top, start at login.
- **Quiet when idle**: pauses timers when hidden or when nothing is counting down, using ~19 MB private RAM and zero GPU acceleration overhead.
- **Plain JSON storage**, written atomically with `fsync`. A damaged file is set aside, never overwritten.

## Requirements

- Windows 10 or 11
- Python 3.10 or newer, with Tkinter. The [python.org installer](https://www.python.org/downloads/windows/) includes it.

## Install

```
git clone https://github.com/jdsteel61/desktop-todo.git
```

Or download **Source code (zip)** from the [latest release](https://github.com/jdsteel61/desktop-todo/releases/latest)
and unzip it. Then double-click `todo.pyw`.
The `.pyw` extension runs it without a console window.

To have it open when you sign in, press `s` and turn on **start at login**.

## Use

Press `a` and type a task. A `p0`–`p9` at the start or end sets its priority.
`/daily`, `/weekly` or `/monthly` (or `/d`, `/w`, `/m`) makes it repeat, and `@today`, `@tomorrow` (`@tmrw`),
a weekday (`@fri`), a relative offset (`@+3d`, `@+2w`), or a date (`@2026-12-20`, `@12-20`) sets a one-off due date
(`@-` clears it when renaming):

```
p1 pay rent /monthly
p2 renew passport @2026-12-20
```

| Key | Action |
| --- | --- |
| `a` | add a task |
| `Enter` `F2` `e` | rename the selected task |
| `Space` `x` | mark done / undo (or pull a waiting repeat to today) |
| `0`–`9` | set priority (press the same digit again to clear it; numpad works too) |
| `+` `-` | step priority number up / down (`None → P0 → P1 → …`) |
| `r` | cycle repeat: none → daily → weekly → monthly |
| `d` `d` | delete |
| `u` / `Ctrl+Z` | undo last task change (up to 20 steps) |
| `Ctrl+C` | copy the selected task title to the clipboard |
| `c` | move finished tasks to the done log now |
| `j` `k` / `↓` `↑` | move the selection (`PgUp`/`PgDn`/`Home`/`End` jump in long lists) |
| `Tab` | switch to the done log and back |
| `s` | settings (`←` `→` to change a value) |
| `?` | key help |
| `Esc` | back to the list |
| `q` | quit |

With the mouse, click a checkbox to tick it. Click a selected task, or double-click any task, to rename it.
Drag the top border to move the window, and use the scroll wheel to move the selection.

A repeating task that you finish comes back on its next date: tomorrow, in a week, or on the same day next month.
Until then it waits, dimmed, at the bottom of the list. Tick it to bring it forward to today.

## Your data

Tasks and settings are saved to `data.json` next to `todo.pyw`. Git ignores that file, so `git pull` won't touch it.

To keep it somewhere else, such as a synced folder, set the `TODO_DATA` environment variable to a file path.
If you also use **start at login**, set it as a user environment variable in Windows settings so the login launch sees it.
Only one window runs per data file. Launching it again while it's open brings the existing window to the front.

If the file can't be read, it's renamed to `data.bad-<date>-<time>.json` and the app starts with an empty list.

## Limitations

- **Windows only.** Uses Win32 APIs (`ctypes` / `winreg`) for the borderless taskbar window, single-instance focus, and start at login.
- **Plain-text local storage.** `data.json` is not encrypted; don't store passwords or secrets in tasks (see [SECURITY.md](SECURITY.md)).
- **Single-line tasks only.** Multi-line notes, sub-tasks, desktop notifications/reminders, and built-in cloud sync are intentionally out of scope.

## Uninstall

Turn off **start at login** in settings. That removes the `desktop-todo` entry under
`HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run`. Then delete the folder.

## Development

```
python -m unittest discover -s tests -v
ruff check .
```

Unit tests use temporary synthetic fixtures and never touch your `data.json`. Most tests are headless; `LayoutTest` and window-behavior tests briefly open a window on Windows only.
To propose a change, see [CONTRIBUTING.md](CONTRIBUTING.md) and [CHANGELOG.md](CHANGELOG.md).

## License

[MIT](LICENSE)
