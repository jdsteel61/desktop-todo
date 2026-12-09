"""desktop-todo: a tiny TUI-styled to-do list that sits on the Windows desktop.

Standard library only. Double-click todo.pyw to run; press ? in the app for keys.
"""
import calendar
import copy
import ctypes
import hashlib
import json
import math
import os
import re
import sys
import time
import tkinter as tk
import traceback
from contextlib import suppress
from ctypes import wintypes
from datetime import date, datetime, timedelta
from datetime import time as dt_time
from pathlib import Path
from tkinter import font as tkfont

APP = Path(__file__).resolve()
DATA = Path(os.environ.get("TODO_DATA") or APP.with_name("data.json"))
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
ERROR_ALREADY_EXISTS = 183
MAX_ROWS = 20
DONE_KEEP = 500  # the done log keeps this many of the newest entries
UNDO_KEEP = 20
WIDTH_CACHE_MAX = 1024
MAX_IDLE_MS = 300_000  # cap waiting-only timer so sleep/hibernate wakes still refresh promptly
MAX_TIMESTAMP = 32_503_680_000  # year 3000; avoids Windows CRT localtime overflow
ENTRY = "\0entry"  # marks where the text input sits in a rendered line
GAP = "\t"  # splits a rendered line: what follows is right-aligned against the window edge

# Checkbox colour by priority: P0, P1, ... anything past the end uses the last.
PRI = ["#ff5555", "#ff9e3b", "#f1d263", "#7bd88f", "#5ccfe6", "#7aa2f7", "#bb9af7", "#8a8f98"]
PRI_LIGHT = ["#cf222e", "#bc4c00", "#9a6700", "#1a7f37", "#0969da", "#4f46e5", "#8250df", "#57606a"]
THEMES = {  # background, text, dim, selected row
    "dark": ("#0d1117", "#c9d1d9", "#5c6570", "#1f2937"),
    "light": ("#f6f8fa", "#1f2328", "#6e7781", "#dde5ef"),
    "amber": ("#120c00", "#ffb000", "#7a5600", "#2e2000"),
    "green": ("#00140a", "#39ff88", "#1a7a45", "#00301a"),
}
REPEATS = [None, "daily", "weekly", "monthly"]
REPEAT_TOKENS = {f"/{name}": r for r in REPEATS[1:] for name in (r, r[0])}
WEEKDAYS = {
    "mon": 0, "monday": 0, "tue": 1, "tues": 1, "tuesday": 1,
    "wed": 2, "wednesday": 2, "thu": 3, "thur": 3, "thurs": 3, "thursday": 3,
    "fri": 4, "friday": 4, "sat": 5, "saturday": 5, "sun": 6, "sunday": 6,
}
CLEAR_DUE_TOKENS = frozenset({"@-", "@clear", "@none"})
MODIFIERS = frozenset({
    "Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R",
    "Win_L", "Win_R", "Caps_Lock", "Num_Lock", "Scroll_Lock",
})
NUMPAD_DIGITS = {f"KP_{i}": str(i) for i in range(10)}

DEFAULTS = dict(theme="dark", font_size=11, width=44, on_top=False, linger=60, autostart=False)
OPTIONS = [  # setting, label, choices
    ("theme", "theme", list(THEMES)),
    ("font_size", "font size", list(range(8, 21))),
    ("width", "width", list(range(30, 82, 2))),
    ("on_top", "always on top", [False, True]),
    ("linger", "clear done after", [15, 30, 60, 120, 240, 480]),
    ("autostart", "start at login", [False, True]),
]
HELP = [
    ("a", "add: p1 title /d @tmrw"),
    ("f2 e", "rename (@- clears due)"),
    ("space x", "done / undo"),
    ("0-9", "priority (again: clear)"),
    ("+ -", "step priority"),
    ("r", "cycle repeat"),
    ("dd", "delete"),
    ("u  ^z", "undo"),
    ("^c", "copy title"),
    ("c", "clear done now"),
    ("j k", "move (pgup/dn, home/end)"),
    ("tab", "done list"),
    ("s", "settings"),
    ("q", "quit"),
    ("drag top", "move window"),
]
FOOTERS = {
    "list": "a add  0-9 pri  spc done  s set  ? keys",
    "log": "tab back  ^c copy",
    "settings": "left/right change  esc back",
    "help": "esc back",
}


TODO_FIELDS = dict(title="", pri=None, repeat=None, done_at=None, due=None, created=0.0)


def is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def is_ts(x):
    return is_num(x) and 0 <= x <= MAX_TIMESTAMP


def is_pri(x):
    return x is None or (isinstance(x, int) and not isinstance(x, bool) and x >= 0)


def instance_id(path=None):
    """Stable, short, case-insensitive Win32 identifier for a data file path."""
    norm = os.path.normcase(str((path or DATA).resolve()))
    return "desktop-todo-" + hashlib.sha256(norm.encode("utf-8")).hexdigest()[:32]


def check(raw):
    """Validate parsed file contents, filling in defaults. Raises for anything unusable."""
    if not isinstance(raw, dict):
        raise ValueError("not a todo file")
    data = {"todos": [], "done": [], "settings": {}, "pos": None, **raw}
    if not (isinstance(data["todos"], list) and isinstance(data["done"], list)):
        raise ValueError("bad lists")
    todos = [{**TODO_FIELDS, **t} for t in data["todos"]]
    done = [{"pri": None, **x} for x in data["done"]]
    for t in todos:
        if not (isinstance(t["title"], str) and is_pri(t["pri"]) and t["repeat"] in REPEATS
                and (t["done_at"] is None or is_ts(t["done_at"])) and is_ts(t["created"])):
            raise ValueError(f"bad todo: {t!r}")
        if t["due"] is not None:
            if not isinstance(t["due"], str):
                raise ValueError(f"bad due date: {t['due']!r}")
            date.fromisoformat(t["due"])
    for x in done:
        if not (isinstance(x["title"], str) and is_pri(x["pri"]) and is_ts(x["done_at"])):
            raise ValueError(f"bad done entry: {x!r}")
    for x in todos + done:  # a hand-edited newline or tab would break the box drawing
        x["title"] = " ".join(x["title"].split())

    # A bad setting or window position just falls back to its default.
    if not isinstance(data["settings"], dict):
        raise ValueError("bad settings")
    settings = {**DEFAULTS, **data["settings"]}
    for key, _, choices in OPTIONS:
        if type(settings[key]) is not type(DEFAULTS[key]) or settings[key] not in choices:
            settings[key] = DEFAULTS[key]
    pos = data["pos"]
    if not (isinstance(pos, list) and len(pos) == 2 and all(type(v) is int for v in pos)):
        pos = None
    return {**data, "todos": todos, "done": done, "settings": settings, "pos": pos}


def _backup_path(path):
    stamp = time.strftime("%Y%m%d-%H%M%S")
    kept = path.with_suffix(f".bad-{stamp}.json")
    n = 1
    while kept.exists():
        kept = path.with_suffix(f".bad-{stamp}-{n}.json")
        n += 1
    return kept


def load():
    """Read the data file -> (data, message). An unusable file is moved aside, never overwritten."""
    text = None
    for attempt in range(5):
        try:
            text = DATA.read_text("utf-8-sig")
            break
        except FileNotFoundError:
            return check({}), ""
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.05)
        except UnicodeDecodeError:
            break
    try:
        if text is None:
            raise ValueError("unreadable utf-8")
        return check(json.loads(text)), ""
    except (ValueError, TypeError, KeyError):
        kept = _backup_path(DATA)
        DATA.replace(kept)
        return check({}), f"couldn't read {DATA.name}; moved it aside"


def parse_due(token, today=None):
    """Parse an @due token into an ISO date string, '' to clear, or None if not a due token."""
    if not token.startswith("@"):
        return None
    low = token.lower()
    if low in CLEAR_DUE_TOKENS:
        return ""
    today = date.today() if today is None else today
    spec = low[1:]
    if spec in ("today", "tod"):
        return today.isoformat()
    if spec in ("tomorrow", "tom", "tmrw"):
        return (today + timedelta(days=1)).isoformat()
    if spec in WEEKDAYS:
        delta = (WEEKDAYS[spec] - today.weekday()) % 7 or 7
        return (today + timedelta(days=delta)).isoformat()
    if m := re.fullmatch(r"\+(\d+)([dw])", spec):
        amount, unit = int(m.group(1)), m.group(2)
        days = amount * (7 if unit == "w" else 1)
        if 0 < days <= 36500:
            return (today + timedelta(days=days)).isoformat()
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", spec):
        try:
            return date.fromisoformat(spec).isoformat()
        except ValueError:
            return None
    if m := re.fullmatch(r"(\d{1,2})-(\d{1,2})", spec):
        month, day = int(m.group(1)), int(m.group(2))
        for yr in range(today.year, today.year + 5):
            try:
                candidate = date(yr, month, day)
            except ValueError:
                continue
            if candidate >= today:
                return candidate.isoformat()
        return None
    return None


def parse(text, today=None):
    """'p1 pay rent /monthly @2026-12-20' -> (1, 'pay rent', 'monthly', '2026-12-20')."""
    words = text.split()
    repeat = next((REPEAT_TOKENS[w.lower()] for w in words if w.lower() in REPEAT_TOKENS), None)
    words = [w for w in words if w.lower() not in REPEAT_TOKENS]
    due = None
    kept = []
    for w in words:
        parsed_due = parse_due(w, today)
        if parsed_due is not None:
            due = parsed_due
        else:
            kept.append(w)
    words = kept
    pri = None
    for i in (0, -1):  # as the first or last word, so "p2" mid-sentence stays in the title
        if words and re.fullmatch(r"[pP]\d+", words[i]):
            pri = int(words.pop(i)[1:])
            break
    return pri, " ".join(words), repeat, due


def next_due(done_at, repeat):
    try:
        d = date.fromtimestamp(done_at)
    except (OSError, OverflowError, ValueError):
        d = date.today()
    if repeat == "daily":
        d += timedelta(days=1)
    elif repeat == "weekly":
        d += timedelta(days=7)
    else:
        year, month = d.year + d.month // 12, d.month % 12 + 1
        d = date(year, month, min(d.day, calendar.monthrange(year, month)[1]))
    return d.isoformat()


def is_waiting(t, today=None):
    """A repeating todo that is hidden from the active list until its next date."""
    return bool(t.get("repeat")) and (t["due"] or "") > (today or date.today()).isoformat()


def due_status(due_iso, today=None):
    """Return (label, tag) for a one-off due date: overdue, due today, or upcoming."""
    today = date.today() if today is None else today
    due = date.fromisoformat(due_iso)
    delta = (due - today).days
    if delta < 0:
        label = f"{-delta}d late" if -delta < 30 else due.strftime("%b %d")
        return label, "overdue"
    if delta == 0:
        return "today", "due_today"
    if delta == 1:
        return "tmrw", "dim"
    return due.strftime("%a" if delta < 7 else "%b %d"), "dim"


def clip(s, n, width=len):
    """Cut s to fit n columns, ending in an ellipsis. width measures a string in columns."""
    if n <= 0:
        return ""
    if width(s) <= n:
        return s
    if width("…") > n:
        return ""
    lo, hi = 0, len(s)  # binary search for the longest prefix that fits
    while lo < hi:
        mid = (lo + hi + 1) // 2
        lo, hi = (mid, hi) if width(s[:mid] + "…") <= n else (lo, mid - 1)
    return s[:lo] + "…"


def next_tick_ms(todos, linger, view="list", now=None, today=None):
    """Milliseconds until the next countdown/midnight/archive update, or None when fully idle."""
    now = time.time() if now is None else now
    today = date.today() if today is None else today
    wait_s = None
    has_dated = False
    for t in todos:
        if t["done_at"] is not None:
            left = t["done_at"] + linger * 60 - now
            if left <= 0:
                return 0
            step = (left % 60 or 60.0) if view == "list" and left > 60 else left
            wait_s = step if wait_s is None else min(wait_s, step)
        elif t["due"] is not None and (not t["repeat"] or is_waiting(t, today)):
            has_dated = True
    if has_dated:
        tomorrow = datetime.combine(today + timedelta(days=1), dt_time.min)
        midnight_wait = min(max(1.0, tomorrow.timestamp() - now), MAX_IDLE_MS / 1000)
        wait_s = midnight_wait if wait_s is None else min(wait_s, midnight_wait)
    if wait_s is None:
        return None
    return max(50, int(math.ceil(wait_s * 1000)) + 50)


def archive(data, linger, force=False):
    """Move todos finished over `linger` minutes ago to the done log. Returns True if data changed."""
    cutoff = time.time() - linger * 60
    todos, done = data["todos"], data["done"]
    finished = [t for t in todos if t["done_at"] and (force or t["done_at"] <= cutoff)]
    for t in finished:
        done.append({"title": t["title"], "pri": t["pri"], "done_at": t["done_at"]})
        if t["repeat"]:
            t["due"], t["done_at"] = next_due(t["done_at"], t["repeat"]), None
        else:
            todos.remove(t)
    if not finished and len(done) <= DONE_KEEP:
        return False
    done.sort(key=lambda x: x["done_at"], reverse=True)
    del done[DONE_KEEP:]  # so neither the log nor the data file grows forever
    return True


def pri_tag(pri):
    return "" if pri is None else f"p{min(pri, len(PRI) - 1)}"


def pri_label(pri):
    return "  " if pri is None else f"P{pri}"


def set_autostart(on):
    """Add or remove the HKCU Run entry that starts this app at login."""
    import winreg  # Windows-only: imported here so the module itself loads anywhere (tests)

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if on:
            exe = Path(sys.executable).with_name("pythonw.exe")  # no console window
            exe = exe if exe.exists() else Path(sys.executable)
            winreg.SetValueEx(key, "desktop-todo", 0, winreg.REG_SZ, f'"{exe}" "{APP}"')
        else:
            try:
                winreg.DeleteValue(key, "desktop-todo")
            except FileNotFoundError:
                pass


def _win32_user32():
    user32 = ctypes.windll.user32
    user32.GetParent.argtypes = [wintypes.HWND]
    user32.GetParent.restype = wintypes.HWND
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowLongW.restype = ctypes.c_long
    user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
    user32.SetWindowLongW.restype = ctypes.c_long
    user32.SetPropW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.HANDLE]
    user32.SetPropW.restype = wintypes.BOOL
    user32.GetPropW.argtypes = [wintypes.HWND, wintypes.LPCWSTR]
    user32.GetPropW.restype = wintypes.HANDLE
    user32.RemovePropW.argtypes = [wintypes.HWND, wintypes.LPCWSTR]
    user32.RemovePropW.restype = wintypes.HANDLE
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsIconic.restype = wintypes.BOOL
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindow.restype = wintypes.BOOL
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL
    return user32


def focus_existing(prop_name):
    """Bring an already-running window for the same data file to the front."""
    user32 = _win32_user32()
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def callback(hwnd, _lparam):
        if user32.GetPropW(hwnd, prop_name):
            found.append(hwnd)
            return False
        return True

    user32.EnumWindows(callback, 0)
    if found:
        hwnd = found[0]
        user32.ShowWindow(hwnd, 9 if user32.IsIconic(hwnd) else 5)  # SW_RESTORE / SW_SHOW
        user32.SetForegroundWindow(hwnd)
        return True
    return False


class App:
    def __init__(self):
        self.d, self.msg = load()  # msg: one-off note shown in the footer until the next key
        self.s = self.d["settings"]
        self.view = "list"
        self.cursor = dict.fromkeys(FOOTERS, 0)
        self.top = 0
        self.editing = None  # None, "new", or the todo being edited
        self.armed = False  # first d of dd has been pressed
        self.drag = None
        self.last = None
        self.undo_stack = []
        self._widths = {}
        self._font_size = None
        self._dirty = False
        self._visible = True
        self._timer = None
        self._reveal_timer = None
        self._title = None
        self._hwnd = None
        self._prop = instance_id()

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
        self.root = root = tk.Tk()
        root.title("todo")
        root.overrideredirect(True)
        root.protocol("WM_DELETE_WINDOW", self.quit)
        root.report_callback_exception = self.on_error
        family = next((f for f in ("Cascadia Mono", "Consolas") if f in tkfont.families()), "Courier New")
        self.font = tkfont.Font(family=family, size=self.s["font_size"])
        self.text = tk.Text(root, font=self.font, wrap="none", bd=0, padx=0, pady=0, height=1,
                            highlightthickness=0, cursor="arrow", takefocus=0, state="disabled")
        self.text.pack()
        self.entry = None

        root.bind("<Key>", self.on_key)
        root.bind("<Unmap>", self.on_unmap)
        root.bind("<Map>", self.on_map)
        root.bind("<FocusIn>", self.on_focus)
        for seq, fn in (("<Button-1>", self.on_press), ("<Double-Button-1>", self.on_double),
                        ("<B1-Motion>", self.on_motion), ("<ButtonRelease-1>", self.on_release),
                        ("<MouseWheel>", self.on_wheel)):
            self.text.bind(seq, fn)

        if self.s["autostart"]:  # rewrite the entry in case the folder or Python has moved
            self.autostart(True)
        self.sweep()
        self.apply()
        self.show_in_taskbar()
        self.schedule_tick()

    def on_error(self, exc, value, tb):
        """Show errors in the footer: pythonw has no console to print them to."""
        if sys.stderr:
            traceback.print_exception(exc, value, tb)
        self.msg = f"error: {value or exc.__name__}"
        if self.editing is None:  # a redraw would destroy the text box
            self.render()

    # --- data ---------------------------------------------------------------

    def snapshot(self):
        self.undo_stack.append((copy.deepcopy(self.d["todos"]), copy.deepcopy(self.d["done"])))
        del self.undo_stack[:-UNDO_KEEP]

    def undo(self):
        if not self.undo_stack:
            self.msg = "nothing to undo"
            return False
        self.d["todos"], self.d["done"] = self.undo_stack.pop()
        self.msg = "undid"
        self.save()
        return True

    def copy_selected(self):
        if self.view not in ("list", "log"):
            return
        items = self.items()
        if not items:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(items[self.idx]["title"])
        self.msg = "copied"

    def save(self):
        """Write atomically with fsync, retrying briefly: antivirus and sync tools can hold the file."""
        tmp = DATA.with_suffix(".tmp")
        payload = json.dumps(self.d, indent=1, ensure_ascii=False)
        for _ in range(5):
            try:
                DATA.parent.mkdir(parents=True, exist_ok=True)
                with tmp.open("w", encoding="utf-8", newline="\n") as f:
                    f.write(payload)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp, DATA)
                self._dirty = False
                return
            except OSError as e:
                error = e
                with suppress(OSError):
                    tmp.unlink()
                time.sleep(0.05)
        self._dirty = True
        self.msg = f"can't save: {error.strerror or error}"

    def autostart(self, on):
        try:
            set_autostart(on)
            return True
        except OSError as e:
            self.msg = f"start at login failed: {e.strerror or e}"
            return False

    def rows(self, today=None):
        today = today or date.today()

        def key(t):
            waiting = is_waiting(t, today)
            return (
                waiting,
                t["due"] if waiting else "",
                t["pri"] is None,
                t["pri"] or 0,
                t["due"] is None,
                t["due"] or "",
                t["created"],
            )

        return sorted(self.d["todos"], key=key)

    def sweep(self, force=False):
        if force and any(t["done_at"] for t in self.d["todos"]):
            self.snapshot()
        if archive(self.d, self.s["linger"], force):
            self.save()

    def toggle(self, t):
        if is_waiting(t):  # pull a waiting repeat forward to today
            t["due"] = None
        else:
            t["done_at"] = None if t["done_at"] else time.time()

    def follow(self, t):
        """Keep the cursor on a todo after the list has been reordered."""
        self.idx = next((i for i, x in enumerate(self.rows()) if x is t), self.idx)

    # --- view state ---------------------------------------------------------

    def items(self, today=None):
        return {"list": lambda: self.rows(today), "log": lambda: self.d["done"],
                "settings": lambda: OPTIONS, "help": lambda: HELP}[self.view]()

    @property
    def idx(self):
        return self.cursor[self.view]

    @idx.setter
    def idx(self, value):
        self.cursor[self.view] = max(0, min(value, len(self.items()) - 1))

    def switch(self, view):
        self.view, self.top = view, 0
        self.schedule_tick()

    # --- rendering ----------------------------------------------------------

    def cols(self, s):
        """Width of s in character cells. Emoji and CJK come from fallback fonts and aren't whole cells,
        so lines are laid out by measuring, with a GAP tab stop lining up the right edge exactly."""
        w = self._widths.get(s)
        if w is None:
            if len(self._widths) >= WIDTH_CACHE_MAX:
                self._widths.clear()
            w = self.font.measure(s) / self.cw
            self._widths[s] = w
        return w

    def bar(self, left, right, label, tag=""):
        label = clip(label, self.s["width"] - 5, self.cols)
        fill = "─" * max(0, int(self.s["width"] - 5 - self.cols(label)))
        return [(f"{left}─ ", "dim"), (label, tag), (GAP, ""), (fill + right, "dim")]

    def boxed(self, segs, selected=False):
        """Frame a row in borders. Anything after a GAP sits right-aligned, a space in from the border."""
        if any(s == GAP for s, _ in segs):
            segs = [(" ", ""), *segs, (" ", "")]
        else:
            segs = [(" ", ""), *segs, (GAP, "")]
        if selected:
            segs = [(s, f"{tag} cursor".strip()) for s, tag in segs]
        return [("│", "dim"), *segs, ("│", "dim")]

    def todo_row(self, t, now=None, today=None):
        now = time.time() if now is None else now
        today = today or date.today()
        waiting = is_waiting(t, today)
        status = [f"~{t['repeat'][0]}"] if t["repeat"] else []
        status_tag = "dim"
        if t["done_at"]:
            left = self.s["linger"] * 60 - (now - t["done_at"])
            status.append(f"{max(math.ceil(left / 60), 1)}m")
        elif waiting:
            due = date.fromisoformat(t["due"])
            status.append(due.strftime("%a" if (due - today).days < 7 else "%b %d"))
        elif not t["repeat"] and t["due"]:
            due_text, status_tag = due_status(t["due"], today)
            status.append(due_text)
        status = " ".join(status)
        label = pri_label(t["pri"])
        color = "dim" if waiting else pri_tag(t["pri"])
        room = self.s["width"] - 9 - len(label) - (self.cols(status) + 1 if status else 0)
        title = clip(t["title"], room, self.cols)
        row = [("[x]" if t["done_at"] else "[ ]", color), (" ", ""), (label, color), (" ", ""),
               (title, "struck" if t["done_at"] else "dim" if waiting else "")]
        return [*row, (GAP, ""), (status, status_tag)] if status else row

    def log_row(self, x):
        try:
            stamp = datetime.fromtimestamp(x["done_at"]).strftime("%b %d %H:%M")
        except (OSError, OverflowError, ValueError):
            stamp = "--- -- --:--"
        label = pri_label(x["pri"])
        room = self.s["width"] - 6 - self.cols(stamp) - len(label)
        return [(stamp, "dim"), (" ", ""), (label, pri_tag(x["pri"])), (" ", ""),
                (clip(x["title"], room, self.cols), "")]

    def setting_row(self, option):
        key, label, _ = option
        value = self.s[key]
        if isinstance(value, bool):
            value = "on" if value else "off"
        elif key == "linger":
            value = f"{value // 60}h" if value >= 60 else f"{value}m"
        value = f"< {value} >"
        return [(label, ""), (GAP, ""), (value, "")]

    def help_row(self, row):
        return [(f"{row[0]:<9}", "dim"), (clip(row[1], self.s["width"] - 13, self.cols), "")]

    def input_prefix(self):
        """What sits left of the text box: a prompt, or the checkbox and priority being renamed."""
        return [("> ", "dim")] if self.editing == "new" else self.todo_row(self.editing)[:4]

    def input_row(self):
        prefix = [(s, f"{tag} cursor".strip()) for s, tag in self.input_prefix()]
        return [("│", "dim"), (" ", "cursor"), *prefix, (ENTRY, ""), (" ", "cursor"), ("│", "dim")]

    def build(self):
        now = time.time()
        today = date.today()
        items = self.items(today)
        self.cursor[self.view] = max(0, min(self.idx, len(items) - 1))
        i = self.idx
        if i < self.top:
            self.top = i
        elif i >= self.top + MAX_ROWS:
            self.top = i - MAX_ROWS + 1
        self.top = max(0, min(self.top, len(items) - MAX_ROWS))

        row = {"list": lambda x: self.todo_row(x, now, today), "log": self.log_row,
               "settings": self.setting_row, "help": self.help_row}[self.view]
        body = [self.input_row() if x is self.editing
                else self.boxed(row(x), self.top + n == i and self.view != "help")
                for n, x in enumerate(items[self.top:self.top + MAX_ROWS])]
        if not items:
            empty = {"list": "nothing to do - press a", "log": "nothing finished yet"}[self.view]
            body = [self.boxed([(empty, "dim")])]

        active = sum(not t["done_at"] and not is_waiting(t, today) for t in self.d["todos"])
        win_title = f"todo ({active})" if active else "todo"
        if win_title != self._title:
            self._title = win_title
            self.root.title(win_title)

        titles = {
            "list": f"todo {active}",
            "log": f"done {len(items)}",
            "settings": "settings",
            "help": "keys",
        }
        title = titles[self.view]
        if len(items) > MAX_ROWS:
            title += f" {i + 1}/{len(items)}"

        footer = (self.msg, "") if self.msg else (FOOTERS[self.view], "dim")
        if self.editing == "new":
            body.append(self.input_row())
        if self.editing is not None:
            footer = ("[p1] task [/d] [@due]  enter  esc", "dim")
        return [self.bar("┌", "┐", title), *body, self.bar("└", "┘", *footer)]

    def render(self, reposition=True):
        lines = self.build()
        if lines == self.last:
            return
        resized = self.last is None or len(lines) != len(self.last)
        self.last = lines
        t = self.text
        t.configure(state="normal", height=len(lines))
        t.delete("1.0", "end")
        for n, line in enumerate(lines):
            if n:
                t.insert("end", "\n")
            for s, tags in line:
                if s == ENTRY:
                    t.window_create("end", window=self.entry)
                else:
                    t.insert("end", s, tags)
        t.configure(state="disabled")
        t.yview_moveto(0)
        if resized and reposition:
            self.place()

    def apply(self):
        """Push the current settings onto the window."""
        s = self.s
        bg, fg, dim, sel = THEMES[s["theme"]]
        palette = PRI_LIGHT if s["theme"] == "light" else PRI
        if self._font_size != s["font_size"]:
            self._font_size = s["font_size"]
            self.font.configure(size=s["font_size"])
            self.cw = self.font.measure("0")  # one cell; Tk sizes the text widget in these
            self._widths.clear()
        self.root.attributes("-topmost", s["on_top"])
        self.root.configure(bg=bg)
        self.text.configure(bg=bg, fg=fg, width=s["width"],  # GAP tabs right-align at the edge
                            tabs=(self.cw * s["width"], "right"), tabstyle="tabular")
        self.text.tag_configure("dim", foreground=dim)
        self.text.tag_configure("struck", foreground=dim, overstrike=True)
        self.text.tag_configure("overdue", foreground=palette[0])
        self.text.tag_configure("due_today", foreground=palette[2])
        self.text.tag_configure("cursor", background=sel)  # not "sel": Tk reserves that tag
        for n, color in enumerate(palette):
            self.text.tag_configure(f"p{n}", foreground=color)
        self.render(reposition=False)
        self.place()

    def place(self):
        """Position the window, pulling it back on screen if monitors changed."""
        r = self.root
        r.update_idletasks()
        vx, vy, vw, vh = (ctypes.windll.user32.GetSystemMetrics(n) for n in (76, 77, 78, 79))
        w, h = r.winfo_reqwidth(), r.winfo_reqheight()
        x, y = self.d["pos"] or (r.winfo_screenwidth() - w - 24, 24)
        cx = max(vx, min(x, vx + vw - w))
        cy = max(vy, min(y, vy + vh - h))
        r.geometry(f"+{cx}+{cy}")

    def show_in_taskbar(self):
        """Borderless windows get no taskbar entry, so it could be lost behind others."""
        r = self.root
        r.update_idletasks()
        user32 = _win32_user32()
        hwnd = user32.GetParent(r.winfo_id())
        self._hwnd = hwnd
        user32.SetPropW(hwnd, self._prop, 1)
        style = user32.GetWindowLongW(hwnd, -20)
        user32.SetWindowLongW(hwnd, -20, (style & ~0x80) | 0x40000)  # not TOOLWINDOW, but APPWINDOW
        r.withdraw()
        self._reveal_timer = r.after(10, self.reveal)

    def reveal(self):
        self._reveal_timer = None
        self.root.deiconify()
        self.root.focus_force()

    def _cancel_timer(self):
        if self._timer is not None:
            with suppress(tk.TclError):
                self.root.after_cancel(self._timer)
            self._timer = None

    def schedule_tick(self):
        """Schedule the next wakeup only when something time-dependent needs updating."""
        self._cancel_timer()
        if not self._visible:
            return
        delay = next_tick_ms(self.d["todos"], self.s["linger"], self.view)
        if delay is not None:
            self._timer = self.root.after(delay, self.tick)

    def tick(self):
        self._timer = None
        if self.editing is None:  # never redraw over text being typed
            self.sweep()
            self.render()
        self.schedule_tick()

    def on_unmap(self, e):
        if e.widget is self.root:
            self._visible = False
            self._cancel_timer()

    def on_map(self, e):
        if e.widget is self.root:
            self._visible = True
            if self.editing is None:
                self.sweep()
                self.render()
            self.schedule_tick()

    def on_focus(self, e):
        if e.widget is self.root and self.editing is None:
            self.sweep()
            self.render()
            self.schedule_tick()

    # --- input --------------------------------------------------------------

    def close_input(self):
        """Explicitly destroy the embedded Entry widget so Tk doesn't leak child widgets."""
        if self.entry is not None:
            with suppress(tk.TclError):
                self.entry.destroy()
            self.entry = None

    def begin_input(self, t=None):
        """Open the input row inside the text widget."""
        self.close_input()
        self.editing = t or "new"
        _, fg, _, sel = THEMES[self.s["theme"]]
        width = max(1, self.s["width"] - 4 - sum(len(s) for s, _ in self.input_prefix()))
        self.entry = tk.Entry(self.text, font=self.font, bd=0, highlightthickness=0, bg=sel, fg=fg,
                              insertbackground=fg, width=width)
        self.entry.bind("<Return>", self.commit)
        self.entry.bind("<KP_Enter>", self.commit)
        self.entry.bind("<Escape>", self.cancel)
        self.entry.bind("<Tab>", lambda e: "break")
        if t:
            self.entry.insert(0, t["title"])
            self.entry.icursor("end")
        self.render()
        self.entry.focus_force()

    def commit(self, _event=None):
        t, self.editing = self.editing, None
        raw = self.entry.get() if self.entry is not None else ""
        self.close_input()
        pri, title, repeat, due = parse(raw)
        if title:
            self.snapshot()
            if t == "new":
                t = {"title": title, "pri": pri, "repeat": repeat, "done_at": None,
                     "due": due or None, "created": time.time()}
                self.d["todos"].append(t)
            else:  # a rename keeps priority, repeat and due date unless new ones were typed
                t["title"] = title
                t["pri"] = t["pri"] if pri is None else pri
                t["repeat"] = repeat or t["repeat"]
                if due is not None:
                    t["due"] = due or None
            self.save()
            self.follow(t)
        self.root.focus_force()
        self.render()
        self.schedule_tick()
        return "break"

    def cancel(self, _event=None):
        self.editing = None
        self.close_input()
        self.root.focus_force()
        self.render()
        self.schedule_tick()
        return "break"

    def change(self, step):
        key, _, choices = OPTIONS[self.idx]
        now = choices.index(self.s[key]) if self.s[key] in choices else 0
        self.s[key] = choices[(now + step) % len(choices)]
        if key == "autostart" and not self.autostart(self.s[key]):
            self.s[key] = not self.s[key]
        self.save()
        self.apply()
        self.schedule_tick()

    def list_key(self, k, armed):
        if k == "a":
            return self.begin_input()
        if k == "c":
            self.sweep(force=True)
            return self.schedule_tick()
        if k == "u":
            self.undo()
            return self.schedule_tick()
        rows = self.rows()
        if not rows:
            return
        t = rows[self.idx]
        if k in ("space", "x"):
            self.snapshot()
            self.toggle(t)
        elif k in ("F2", "e", "Return", "KP_Enter"):
            return self.begin_input(t)
        elif k.isdigit():
            self.snapshot()
            t["pri"] = None if t["pri"] == int(k) else int(k)
        elif k in ("plus", "equal", "KP_Add"):
            self.snapshot()
            t["pri"] = 0 if t["pri"] is None else t["pri"] + 1
        elif k in ("minus", "KP_Subtract"):
            self.snapshot()
            t["pri"] = None if not t["pri"] else t["pri"] - 1
        elif k == "r":
            self.snapshot()
            t["repeat"] = REPEATS[(REPEATS.index(t["repeat"]) + 1) % len(REPEATS)]
            if not t["repeat"]:
                t["due"] = None
        elif k == "d":
            if armed:
                self.snapshot()
                self.d["todos"].remove(t)
                self.save()
                return self.schedule_tick()
            self.armed, self.msg = True, "press d again to delete"
            return
        else:
            return
        self.save()
        self.follow(t)
        self.schedule_tick()

    def on_key(self, e):
        if self.editing is not None or e.keysym in MODIFIERS:
            return None
        ctrl, alt = bool(e.state & 0x4), bool(e.state & 0x20000)
        if alt:
            return None
        k = NUMPAD_DIGITS.get(e.keysym, e.keysym.lower() if len(e.keysym) == 1 else e.keysym)
        if ctrl:
            if k == "z":
                self.armed, self.msg = False, ""
                self.undo()
                self.render()
                self.schedule_tick()
                return "break"
            if k == "c":
                self.armed, self.msg = False, ""
                self.copy_selected()
                self.render()
                return "break"
            return None
        armed, self.armed, self.msg = self.armed, False, ""
        if k == "q":
            self.quit()
            return "break"
        if k in ("j", "Down"):
            self.idx += 1
        elif k in ("k", "Up"):
            self.idx -= 1
        elif k == "Prior":
            self.idx -= MAX_ROWS
        elif k == "Next":
            self.idx += MAX_ROWS
        elif k == "Home":
            self.idx = 0
        elif k == "End":
            self.idx = len(self.items()) - 1
        elif k == "Tab":
            self.switch("log" if self.view == "list" else "list")
        elif k == "s":
            self.switch("list" if self.view == "settings" else "settings")
        elif k == "question":
            self.switch("list" if self.view == "help" else "help")
        elif k == "Escape":
            self.switch("list")
        elif self.view == "settings":
            if k in ("Left", "h"):
                self.change(-1)
            elif k in ("Right", "l", "space", "Return", "KP_Enter"):
                self.change(1)
        elif self.view == "log":
            if k == "u":
                self.undo()
                self.schedule_tick()
        elif self.view == "list":
            self.list_key(k, armed)
        if self.editing is None:
            self.render()
        return "break"

    def at(self, e):
        line, col = self.text.index(f"@{e.x},{e.y}").split(".")
        return int(line), int(col)

    def row_at(self, line):
        """The item under a line of the window, or None for the borders."""
        row = line - 2 + self.top
        return row if 1 < line < len(self.last) and row < len(self.items()) else None

    def on_press(self, e):
        line, col = self.at(e)
        if line == 1:  # the top border is the drag handle
            self.drag = (e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y())
            if self.editing is not None:
                self.entry.focus_force()
                return "break"
        elif self.editing is not None:  # clicking away saves, same as enter
            return self.commit()
        self.root.focus_force()
        row = self.row_at(line)
        if row is None:
            return "break"
        again, self.idx = row == self.idx, row
        if self.view == "list":
            t = self.rows()[row]
            if col <= 5:
                self.snapshot()
                self.toggle(t)
                self.save()
                self.follow(t)
                self.schedule_tick()
            elif again:  # click to highlight, click again to rename
                self.begin_input(t)
                return "break"
        elif self.view == "settings":
            self.change(1)
        self.render()
        return "break"

    def on_double(self, e):
        line, col = self.at(e)
        row = self.row_at(line)
        if self.editing is None and self.view == "list" and col > 5 and row is not None:
            self.begin_input(self.rows()[row])
        return "break"

    def on_motion(self, e):
        if self.drag:
            x, y = e.x_root - self.drag[0], e.y_root - self.drag[1]
            self.d["pos"] = [x, y]
            self._dirty = True
            self.root.geometry(f"+{x}+{y}")
        return "break"

    def on_release(self, _event):
        if self.drag:
            self.drag = None
            self.save()
        return "break"

    def on_wheel(self, e):
        if self.editing is None and e.delta:
            self.idx += -1 if e.delta > 0 else 1
            self.render()
        return "break"

    def quit(self):
        self._cancel_timer()
        if self._reveal_timer is not None:
            with suppress(tk.TclError):
                self.root.after_cancel(self._reveal_timer)
            self._reveal_timer = None
        self.close_input()
        if self._dirty:
            self.save()
        if self._hwnd:
            with suppress(OSError):
                _win32_user32().RemovePropW(self._hwnd, self._prop)
            self._hwnd = None
        self.root.destroy()


def main():
    if sys.platform != "win32":
        sys.exit("desktop-todo runs on Windows only.")
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    prop = instance_id()
    mutex = kernel32.CreateMutexW(None, False, "Local\\" + prop)  # one window per data file
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        if mutex:
            kernel32.CloseHandle(mutex)
        focus_existing(prop)
        return
    try:
        App().root.mainloop()
    except Exception:  # pythonw has no console, so say why it didn't start
        ctypes.windll.user32.MessageBoxW(None, traceback.format_exc(), "desktop-todo", 0x10)
        raise
    finally:
        if mutex:
            kernel32.CloseHandle(mutex)


if __name__ == "__main__":
    main()
