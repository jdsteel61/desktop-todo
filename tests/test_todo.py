"""Tests for todo.pyw. LayoutTest and AppBehaviorTest open a brief window on Windows only.

Run from the repo root:  python -m unittest discover -s tests -v
"""
import importlib.machinery
import importlib.util
import json
import sys
import tempfile
import time
import tkinter as tk
import unittest
from contextlib import suppress
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

# todo.pyw has no .py suffix, so load it with an explicit source loader.
_path = Path(__file__).resolve().parents[1] / "todo.pyw"
_loader = importlib.machinery.SourceFileLoader("todo", str(_path))
todo = importlib.util.module_from_spec(importlib.util.spec_from_loader("todo", _loader))
_loader.exec_module(todo)


def stamp(*args):
    return datetime(*args, 12).timestamp()  # midday, clear of any DST edge


def task(title, **fields):
    return {**todo.TODO_FIELDS, "title": title, **fields}


def key_event(keysym, state=0):
    return SimpleNamespace(keysym=keysym, state=state)


class ParseTest(unittest.TestCase):
    TODAY = date(2026, 12, 9)  # Wednesday

    def test_priority_title_repeat(self):
        self.assertEqual(todo.parse("p1 pay rent /monthly"), (1, "pay rent", "monthly", None))

    def test_priority_as_last_word(self):
        self.assertEqual(todo.parse("pay rent P2"), (2, "pay rent", None, None))

    def test_priority_mid_title_is_text(self):
        self.assertEqual(todo.parse("call p2 people"), (None, "call p2 people", None, None))

    def test_short_and_mixed_case_repeat(self):
        self.assertEqual(todo.parse("/D water plants"), (None, "water plants", "daily", None))
        self.assertEqual(todo.parse("bins /w"), (None, "bins", "weekly", None))

    def test_whitespace_collapses(self):
        self.assertEqual(todo.parse("  a \t b\nc  "), (None, "a b c", None, None))

    def test_empty(self):
        self.assertEqual(todo.parse(""), (None, "", None, None))
        self.assertEqual(todo.parse("p3"), (3, "", None, None))

    def test_due_date_tokens(self):
        t = self.TODAY
        self.assertEqual(todo.parse("p1 submit report @today", t), (1, "submit report", None, "2026-12-09"))
        self.assertEqual(todo.parse("call vet @tomorrow", t), (None, "call vet", None, "2026-12-10"))
        self.assertEqual(todo.parse("call vet @tmrw", t), (None, "call vet", None, "2026-12-10"))
        self.assertEqual(todo.parse("demo @fri", t), (None, "demo", None, "2026-12-11"))
        self.assertEqual(todo.parse("sync @wed", t), (None, "sync", None, "2026-12-16"))  # next week
        self.assertEqual(todo.parse("follow up @+3d", t), (None, "follow up", None, "2026-12-12"))
        self.assertEqual(todo.parse("review @+2w", t), (None, "review", None, "2026-12-23"))
        self.assertEqual(todo.parse("tax @2027-04-15", t), (None, "tax", None, "2027-04-15"))
        self.assertEqual(todo.parse("party @12-20", t), (None, "party", None, "2026-12-20"))
        self.assertEqual(todo.parse("renew @01-15", t), (None, "renew", None, "2027-01-15"))
        self.assertEqual(todo.parse("task @-", t), (None, "task", None, ""))

    def test_non_date_at_tokens_and_emails_stay_in_title(self):
        t = self.TODAY
        self.assertEqual(
            todo.parse("email sam@example.com and ping @sam @fri", t),
            (None, "email sam@example.com and ping @sam", None, "2026-12-11"),
        )
        self.assertEqual(todo.parse("bad date @2026-02-30", t), (None, "bad date @2026-02-30", None, None))


class NextDueTest(unittest.TestCase):
    def test_daily_and_weekly(self):
        self.assertEqual(todo.next_due(stamp(2026, 3, 31), "daily"), "2026-04-01")
        self.assertEqual(todo.next_due(stamp(2026, 12, 28), "weekly"), "2027-01-04")

    def test_monthly_clamps_to_month_end(self):
        self.assertEqual(todo.next_due(stamp(2026, 1, 31), "monthly"), "2026-02-28")
        self.assertEqual(todo.next_due(stamp(2028, 1, 31), "monthly"), "2028-02-29")

    def test_monthly_rolls_year(self):
        self.assertEqual(todo.next_due(stamp(2026, 12, 15), "monthly"), "2027-01-15")
        self.assertEqual(todo.next_due(stamp(2026, 11, 30), "monthly"), "2026-12-30")


class SmallHelpersTest(unittest.TestCase):
    def test_is_waiting(self):
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        self.assertTrue(todo.is_waiting({"repeat": "daily", "due": tomorrow}))
        self.assertFalse(todo.is_waiting({"repeat": None, "due": tomorrow}))
        self.assertFalse(todo.is_waiting({"repeat": "daily", "due": date.today().isoformat()}))
        self.assertFalse(todo.is_waiting({"repeat": "daily", "due": None}))

    def test_due_status(self):
        today = date(2026, 12, 9)
        self.assertEqual(todo.due_status("2026-12-07", today), ("2d late", "overdue"))
        self.assertEqual(todo.due_status("2026-10-01", today), ("Oct 01", "overdue"))
        self.assertEqual(todo.due_status("2026-12-09", today), ("today", "due_today"))
        self.assertEqual(todo.due_status("2026-12-10", today), ("tmrw", "dim"))
        self.assertEqual(todo.due_status("2026-12-12", today), ("Sat", "dim"))
        self.assertEqual(todo.due_status("2026-12-20", today), ("Dec 20", "dim"))

    def test_clip(self):
        self.assertEqual(todo.clip("hello", 5), "hello")
        self.assertEqual(todo.clip("hello world", 5), "hell…")
        self.assertEqual(todo.clip("hello", 0), "")
        self.assertEqual(todo.clip("hello", -3), "")

    def test_clip_by_display_width(self):
        def wide(s):  # CJK counts as two columns
            return sum(2 if ord(c) >= 0x3000 else 1 for c in s)

        self.assertEqual(todo.clip("日本語です", 10, wide), "日本語です")
        self.assertEqual(todo.clip("日本語です", 6, wide), "日本…")
        self.assertEqual(todo.clip("ab日本", 4, wide), "ab…")
        self.assertEqual(todo.clip("hello", 0.5, lambda s: len(s) * 1.0), "")

    def test_pri_tag_caps_at_last_colour(self):
        self.assertEqual(todo.pri_tag(None), "")
        self.assertEqual(todo.pri_tag(2), "p2")
        self.assertEqual(todo.pri_tag(99), f"p{len(todo.PRI) - 1}")

    def test_is_num_and_is_ts_reject_non_finite_and_out_of_range(self):
        for bad in (True, False, float("nan"), float("inf"), float("-inf"), "1"):
            self.assertFalse(todo.is_num(bad))
            self.assertFalse(todo.is_ts(bad))
        self.assertFalse(todo.is_ts(-1.0))
        self.assertFalse(todo.is_ts(todo.MAX_TIMESTAMP + 1))
        self.assertTrue(todo.is_ts(0.0))
        self.assertTrue(todo.is_ts(1_700_000_000.0))

    def test_instance_id_is_short_and_normalized(self):
        with tempfile.TemporaryDirectory() as d:
            p1 = Path(d) / "Data.JSON"
            p2 = Path(d) / "data.json"
            id1 = todo.instance_id(p1)
            self.assertTrue(id1.startswith("desktop-todo-"))
            self.assertLess(len(id1), 64)
            self.assertNotIn("\\", id1)
            if sys.platform == "win32":
                self.assertEqual(id1, todo.instance_id(p2))


class NextTickTest(unittest.TestCase):
    def test_idle_without_timed_tasks_returns_none(self):
        todos = [task("open task"), task("due today", repeat="daily", due="2026-06-10")]
        now = stamp(2026, 6, 10)
        self.assertIsNone(todo.next_tick_ms(todos, linger=60, view="list", now=now, today=date(2026, 6, 10)))

    def test_lingering_task_wakes_on_minute_boundary_in_list_view(self):
        now = stamp(2026, 6, 10)
        # 54m 17s remaining (3257s): list view wakes in ~17s, log view waits ~3257s for archive.
        todos = [task("done", done_at=now - (60 * 60 - 3257))]
        ms_list = todo.next_tick_ms(todos, linger=60, view="list", now=now, today=date(2026, 6, 10))
        ms_log = todo.next_tick_ms(todos, linger=60, view="log", now=now, today=date(2026, 6, 10))
        self.assertEqual(ms_list, 17_050)
        self.assertEqual(ms_log, 3_257_050)

    def test_expired_lingering_task_wakes_immediately(self):
        now = stamp(2026, 6, 10)
        todos = [task("expired", done_at=now - 4000)]
        self.assertEqual(todo.next_tick_ms(todos, linger=60, view="list", now=now, today=date(2026, 6, 10)), 0)

    def test_waiting_task_caps_idle_interval(self):
        now = stamp(2026, 6, 10)  # midday -> 12h until midnight
        todos = [task("weekly", repeat="weekly", due="2026-06-15")]
        ms = todo.next_tick_ms(todos, linger=60, view="list", now=now, today=date(2026, 6, 10))
        self.assertEqual(ms, todo.MAX_IDLE_MS + 50)

    def test_one_off_due_task_schedules_midnight_refresh(self):
        now = stamp(2026, 6, 10)
        todos = [task("invoice", due="2026-06-10")]
        ms = todo.next_tick_ms(todos, linger=60, view="list", now=now, today=date(2026, 6, 10))
        self.assertEqual(ms, todo.MAX_IDLE_MS + 50)


class ArchiveTest(unittest.TestCase):
    def test_moves_finished_and_reschedules_repeats(self):
        hours_ago = time.time() - 7200
        data = {"todos": [task("old", done_at=hours_ago), task("recent", done_at=time.time()),
                          task("daily", repeat="daily", done_at=hours_ago), task("open")], "done": []}
        self.assertTrue(todo.archive(data, linger=60))
        self.assertEqual([t["title"] for t in data["todos"]], ["recent", "daily", "open"])
        self.assertEqual(sorted(x["title"] for x in data["done"]), ["daily", "old"])
        self.assertIsNone(data["todos"][1]["done_at"])
        self.assertTrue(todo.is_waiting(data["todos"][1]))
        self.assertFalse(todo.archive(data, linger=60))
        self.assertTrue(todo.archive(data, linger=60, force=True))
        self.assertEqual([t["title"] for t in data["todos"]], ["daily", "open"])

    def test_done_log_keeps_only_the_newest(self):
        n = todo.DONE_KEEP + 50
        data = {"todos": [], "done": [{"title": str(i), "pri": None, "done_at": float(i)} for i in range(n)]}
        self.assertTrue(todo.archive(data, linger=60))
        self.assertEqual(len(data["done"]), todo.DONE_KEEP)
        self.assertEqual((data["done"][0]["done_at"], data["done"][-1]["done_at"]), (n - 1, n - todo.DONE_KEEP))
        self.assertFalse(todo.archive(data, linger=60))

    def test_done_log_stays_bounded_over_time(self):
        data = {"todos": [], "done": []}
        for i in range(todo.DONE_KEEP * 3):
            data["todos"].append(task(f"t{i}", done_at=float(i)))
            todo.archive(data, linger=0)
        self.assertEqual(len(data["done"]), todo.DONE_KEEP)
        self.assertEqual(data["done"][0]["title"], f"t{todo.DONE_KEEP * 3 - 1}")


class LoadTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.data = Path(self.dir.name) / "data.json"
        self._saved, todo.DATA = todo.DATA, self.data
        self.addCleanup(setattr, todo, "DATA", self._saved)

    def write(self, obj):
        self.data.write_text(obj if isinstance(obj, str) else json.dumps(obj), "utf-8")

    def assertMovedAside(self, content):
        data, msg = todo.load()
        self.assertEqual(data["todos"], [])
        self.assertFalse(self.data.exists())
        kept = list(Path(self.dir.name).glob("data.bad-*.json"))
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0].read_text("utf-8"), content)
        self.assertIn("moved it aside", msg)

    def test_missing_file_is_empty(self):
        data, msg = todo.load()
        self.assertEqual((data["todos"], data["done"], data["pos"], msg), ([], [], None, ""))
        self.assertEqual(data["settings"], todo.DEFAULTS)

    def test_round_trip_is_unchanged(self):
        saved = {
            "todos": [{"title": "pay rent", "pri": 1, "repeat": "monthly", "done_at": None,
                       "due": "2026-12-01", "created": 1.5}],
            "done": [{"title": "file taxes", "pri": None, "done_at": 2.0}],
            "settings": {**todo.DEFAULTS, "theme": "light"},
            "pos": [10, 20],
        }
        self.write(saved)
        self.assertEqual(todo.load(), (saved, ""))

    def test_utf8_bom_loads_cleanly(self):
        payload = json.dumps({"todos": [{"title": "from notepad"}]})
        self.data.write_bytes(b"\xef\xbb\xbf" + payload.encode("utf-8"))
        data, msg = todo.load()
        self.assertEqual(msg, "")
        self.assertEqual(data["todos"][0]["title"], "from notepad")

    def test_corrupt_json_is_kept(self):
        self.write('{"todos": [')
        self.assertMovedAside('{"todos": [')

    def test_multiple_bad_files_do_not_overwrite_previous_backup(self):
        self.write("{bad1")
        todo.load()
        self.write("{bad2")
        todo.load()
        kept = sorted(Path(self.dir.name).glob("data.bad-*.json"))
        self.assertEqual(len(kept), 2)
        self.assertEqual(sorted(p.read_text("utf-8") for p in kept), ["{bad1", "{bad2"])

    def test_wrong_shapes_and_non_finite_numbers_are_kept(self):
        for bad in ([], {"todos": {}}, {"done": ""}, {"todos": ["x"]}, {"todos": [{"title": 3}]},
                    {"todos": [{"title": "a", "due": "someday"}]}, {"todos": [{"title": "a", "due": 123}]},
                    {"todos": [{"title": "a", "created": -5.0}]},
                    {"done": [{"title": "a"}]}, {"done": [{"title": "a", "done_at": 1e18}]},
                    {"settings": []}):
            with self.subTest(bad=bad):
                self.write(bad)
                self.assertMovedAside(json.dumps(bad))
                for f in Path(self.dir.name).glob("*.bad-*.json"):
                    f.unlink()
        self.write('{"todos": [{"title": "a", "created": NaN}]}')
        self.assertMovedAside('{"todos": [{"title": "a", "created": NaN}]}')

    def test_old_todos_get_defaults(self):
        self.write({"todos": [{"title": "a\nb"}]})
        data, _ = todo.load()
        self.assertEqual(data["todos"], [{**todo.TODO_FIELDS, "title": "a b"}])

    def test_bad_settings_and_pos_fall_back(self):
        self.write({"settings": {"theme": "blue", "font_size": True, "width": 44, "extra": 1},
                    "pos": [1, "2"], "future": "kept"})
        data, msg = todo.load()
        self.assertEqual(msg, "")
        self.assertEqual(data["settings"], {**todo.DEFAULTS, "extra": 1})
        self.assertIsNone(data["pos"])
        self.assertEqual(data["future"], "kept")


@unittest.skipUnless(sys.platform == "win32", "the window is Windows-only")
class LayoutTest(unittest.TestCase):
    """Every line must end exactly at the window's right edge, whatever the text, in every view."""

    TITLES = ["plain ascii", "日本語のタスクを書く", "party 🎉 prep ✅", "x" * 200,
              "a long title that ends in emoji so it gets clipped 🎉🎉🎉"]

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self._saved, todo.DATA = todo.DATA, Path(tmp.name) / "data.json"
        self.addCleanup(setattr, todo, "DATA", self._saved)
        soon = (date.today() + timedelta(days=3)).isoformat()
        overdue = (date.today() - timedelta(days=2)).isoformat()
        todos = [task(t, pri=i, created=float(i)) for i, t in enumerate(self.TITLES)]
        todos += [
            task("submit expense report", pri=1, due=overdue, created=10.0),
            task("send invoice", pri=2, due=date.today().isoformat(), created=11.0),
            task("週次 review 🗓", repeat="weekly", due=soon),
            task("done 🎉 日本", done_at=time.time()),
        ]
        done = [{"title": t, "pri": None, "done_at": time.time() - 60} for t in self.TITLES]
        todo.DATA.write_text(json.dumps({"todos": todos, "done": done}), "utf-8")
        self.app = todo.App()  # default settings: start at login is off, so the registry is untouched
        self.addCleanup(self.app.quit)
        self.app.root.deiconify()

    def assertAligned(self):
        app = self.app
        app.render()
        app.root.update()
        t, edge = app.text, app.cw * app.s["width"]
        lines = int(t.index("end -1c").split(".")[0])
        for n in range(1, lines + 1):
            box = t.bbox(f"{n}.end -1c")  # the border character; None if pushed out of view
            self.assertIsNotNone(box, f"line {n} overflows")
            self.assertEqual(box[0] + box[2], edge, f"line {n}: {t.get(f'{n}.0', f'{n}.end')!r}")

    def test_every_view_and_theme(self):
        for theme in todo.THEMES:
            self.app.s["theme"] = theme
            self.app.apply()
            for view in ("list", "log", "settings", "help"):
                with self.subTest(theme=theme, view=view):
                    self.app.switch(view)
                    self.assertAligned()

    def test_other_sizes_and_editing(self):
        self.app.s.update(font_size=16, width=36)
        self.app.apply()
        self.assertAligned()
        self.app.begin_input(self.app.rows()[1])
        self.assertAligned()
        self.app.cancel()
        self.assertEqual(len(self.app.text.children), 0)


@unittest.skipUnless(sys.platform == "win32", "the window is Windows-only")
class AppBehaviorTest(unittest.TestCase):
    """Behavior, idle-efficiency, widget lifecycle, undo, copy, and key-handling tests."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self._saved, todo.DATA = todo.DATA, Path(self.tmp.name) / "data.json"
        self.addCleanup(setattr, todo, "DATA", self._saved)
        todos = [task(f"task {i}", pri=i if i < 3 else None, created=float(i)) for i in range(25)]
        todo.DATA.write_text(json.dumps({"todos": todos, "done": []}), "utf-8")
        self.app = todo.App()
        self.addCleanup(self._safe_quit)
        self.app.root.deiconify()
        self.app.root.update()

    def _safe_quit(self):
        with suppress(tk.TclError):
            if self.app.root.winfo_exists():
                self.app.quit()

    def test_entry_widgets_do_not_leak(self):
        for i in range(10):
            self.app.begin_input()
            self.app.entry.insert(0, f"added {i}")
            self.app.commit()
        self.app.begin_input()
        self.app.cancel()
        self.assertEqual(len(self.app.text.children), 0)

    def test_idle_timer_absent_when_no_timed_tasks_and_paused_on_unmap(self):
        # Initial fixture has no lingering or waiting tasks -> no background timer needed.
        self.assertIsNone(self.app._timer)
        # Mark one task done -> timer is scheduled for the countdown.
        self.app.on_key(key_event("space"))
        self.assertIsNotNone(self.app._timer)
        # Minimizing/unmapping pauses the timer completely.
        self.app.on_unmap(SimpleNamespace(widget=self.app.root))
        self.assertIsNone(self.app._timer)
        # Mapping restores scheduling.
        self.app.on_map(SimpleNamespace(widget=self.app.root))
        self.assertIsNotNone(self.app._timer)

    def test_width_cache_reused_and_cleared_on_font_change(self):
        # Warm cache for both idx=0 ("todo 25 1/25") and idx=1 ("todo 25 2/25").
        self.app.idx = 0
        self.app.render()
        self.app.idx = 1
        self.app.render()
        self.assertGreater(len(self.app._widths), 0)
        orig_measure = self.app.font.measure
        calls = 0

        def counting(s):
            nonlocal calls
            calls += 1
            return orig_measure(s)

        self.app.font.measure = counting
        self.app.idx = 0
        self.app.render()
        self.app.idx = 1
        self.app.render()
        self.app.font.measure = orig_measure
        self.assertEqual(calls, 0)

        self.app.s["font_size"] = 14
        self.app.apply()
        self.assertEqual(self.app._font_size, 14)

    def test_undo_and_modifier_preservation(self):
        before = len(self.app.d["todos"])
        self.app.on_key(key_event("d"))
        self.assertTrue(self.app.armed)
        # Bare Shift / Control keypresses must not cancel a pending dd or clear the message.
        self.app.on_key(key_event("Shift_L"))
        self.app.on_key(key_event("Control_L"))
        self.assertTrue(self.app.armed)
        self.assertEqual(self.app.msg, "press d again to delete")
        # Confirm delete, then undo with Ctrl+Z.
        self.app.on_key(key_event("d"))
        self.assertEqual(len(self.app.d["todos"]), before - 1)
        self.app.on_key(key_event("z", state=0x4))
        self.assertEqual(len(self.app.d["todos"]), before)
        self.assertEqual(self.app.msg, "undid")

    def test_copy_navigation_numpad_and_title(self):
        self.assertEqual(self.app._title, "todo (25)")
        # Ctrl+C copies selected task title.
        self.app.on_key(key_event("c", state=0x4))
        self.assertEqual(self.app.root.clipboard_get(), "task 0")
        self.assertEqual(self.app.msg, "copied")
        # Fast navigation.
        self.app.on_key(key_event("End"))
        self.assertEqual(self.app.idx, 24)
        self.app.on_key(key_event("Home"))
        self.assertEqual(self.app.idx, 0)
        self.app.on_key(key_event("Next"))
        self.assertEqual(self.app.idx, todo.MAX_ROWS)
        self.app.on_key(key_event("Prior"))
        self.assertEqual(self.app.idx, 0)
        # Numpad priority and stepping.
        self.app.on_key(key_event("KP_5"))
        self.assertEqual(self.app.rows()[self.app.idx]["pri"], 5)
        self.app.on_key(key_event("KP_Add"))
        self.assertEqual(self.app.rows()[self.app.idx]["pri"], 6)
        self.app.on_key(key_event("KP_Subtract"))
        self.assertEqual(self.app.rows()[self.app.idx]["pri"], 5)

    def test_one_off_due_date_add_sort_and_clear(self):
        self.app.d["todos"] = []
        self.app.begin_input()
        self.app.entry.insert(0, "p1 later @+5d")
        self.app.commit()
        self.app.begin_input()
        self.app.entry.insert(0, "p1 sooner @today")
        self.app.commit()
        self.app.begin_input()
        self.app.entry.insert(0, "p1 undated")
        self.app.commit()
        ordered = [t["title"] for t in self.app.rows()]
        self.assertEqual(ordered, ["sooner", "later", "undated"])
        # Renaming without @ preserves due; renaming with @- clears due.
        self.app.begin_input(self.app.rows()[0])
        self.app.entry.delete(0, "end")
        self.app.entry.insert(0, "sooner renamed")
        self.app.commit()
        self.assertEqual(self.app.rows()[0]["due"], date.today().isoformat())
        self.app.begin_input(self.app.rows()[0])
        self.app.entry.delete(0, "end")
        self.app.entry.insert(0, "sooner cleared @-")
        self.app.commit()
        self.assertIsNone(next(t for t in self.app.d["todos"] if t["title"] == "sooner cleared")["due"])

    def test_clean_quit_does_not_rewrite_unchanged_file(self):
        todo.DATA.unlink()
        self.app._dirty = False
        self.app.quit()
        self.assertFalse(todo.DATA.exists())


if __name__ == "__main__":
    unittest.main()
