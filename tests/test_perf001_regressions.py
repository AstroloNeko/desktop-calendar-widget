"""Regression tests for PERF-001 rendering, reminder decoupling, and partial persistence."""
from __future__ import annotations

from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from calendar_core import Event, Store
from desktop_calendar.reminders.reminder_engine import STATE_KEY, ReminderEngine, normalize_config
from desktop_calendar.storage.sqlite_calendar_repository import SqliteCalendarRepository


class Perf001P0RegressionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

    def _sqlite_store(self, name: str = "cal.sqlite3") -> Store:
        store = Store(Path(self.temp.name) / name, repository_factory=SqliteCalendarRepository)
        self.addCleanup(store.repository.close)
        return store

    def test_idle_reminder_tick_uses_zero_deepcopy_and_zero_writes_but_clones_on_due(self):
        store = self._sqlite_store("reminders.sqlite3")
        now = datetime(2026, 11, 27, 9, 0)
        later_event = Event(id="ev-future", title="明日提醒", due="2026-11-28T15:00", has_time=True, reminder=0)
        store.repository.apply_changes({"events": [later_event]})

        backend = Mock()
        engine = ReminderEngine(store, backend)
        engine.configure(normalize_config({"enabled": True, "windows": True, "ddl_days": 0}))
        engine.tick(now)  # Warm up initial plan rebuild & cutover if needed.

        with (
            patch("desktop_calendar.reminders.reminder_engine.deepcopy", side_effect=AssertionError("unexpected deepcopy")),
            patch.object(store.repository, "_commit", wraps=store.repository._commit) as commit_spy,
        ):
            for _ in range(10):
                engine.tick(now)
            self.assertEqual(commit_spy.call_count, 0)

        # Now add an event that is due immediately and verify save failure rolls back/does not mutate store.settings.
        due_event = Event(id="ev-due", title="现在提醒", due="2026-11-27T09:00", has_time=True, reminder=0)
        store.repository.apply_changes({"events": [later_event, due_event]})
        engine.invalidate()
        before_state = repr(store.settings.get(STATE_KEY))

        with patch.object(store.repository, "_commit", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                engine.tick(now)
        self.assertEqual(repr(store.settings.get(STATE_KEY)), before_state)

        engine.tick(now)
        self.assertIn(STATE_KEY, store.settings)
        self.assertTrue(store.settings[STATE_KEY]["batches"])

    def test_sqlite_write_preferences_skips_document_and_noop_commits(self):
        store = self._sqlite_store("prefs.sqlite3")
        store.repository.apply_changes({"events": [Event(id="e1", title="事项", due="2026-11-27T10:00", has_time=True)]})
        rev_before = store.repository.revision()

        with (
            patch.object(store.repository, "_document", side_effect=AssertionError("full _document read not allowed")),
            patch.object(store.repository, "_commit", wraps=store.repository._commit) as commit_spy,
        ):
            changed = store.save_preferences({"global_geometry": {"width": 1120, "height": 760, "x": 40, "y": 40}})
            self.assertTrue(changed)
            self.assertEqual(commit_spy.call_count, 1)
            self.assertEqual(store.repository.revision().generation, rev_before.generation + 1)

            changed_again = store.save_preferences({"global_geometry": {"width": 1120, "height": 760, "x": 40, "y": 40}})
            self.assertFalse(changed_again)
            self.assertEqual(commit_spy.call_count, 1)
            self.assertEqual(store.repository.revision().generation, rev_before.generation + 1)

        reopened = Store(store.data_file, repository_factory=SqliteCalendarRepository)
        self.addCleanup(reopened.repository.close)
        self.assertEqual(reopened.settings["global_geometry"], {"width": 1120, "height": 760, "x": 40, "y": 40})
        with closing(reopened.repository._connect()) as db:
            sync_mode = db.execute("PRAGMA synchronous").fetchone()[0]
        self.assertEqual(sync_mode, 2)  # FULL

    def test_default_write_preferences_noop_and_rollback(self):
        store = Store(Path(self.temp.name) / "default_prefs.sqlite3")
        self.assertTrue(store.save_preferences({"theme": "slate"}))
        self.assertEqual(store.settings["theme"], "slate")

        with patch.object(store.repository, '_commit', wraps=store.repository._commit) as save_spy:
            self.assertFalse(store.save_preferences({"theme": "slate"}))
            self.assertEqual(save_spy.call_count, 0)

        with patch.object(store.repository, '_commit', side_effect=OSError("fail")):
            with self.assertRaises(OSError):
                store.save_preferences({"theme": "modern"})
        self.assertEqual(store.settings["theme"], "slate")

    def test_grid_index_matches_existing_day_and_ddl_queries_with_workday_overrides(self):
        store = self._sqlite_store()
        first = date(2026, 10, 26)
        events = [
            Event("work", "Workdays", "2026-10-23T08:00", duration_days=8, skip_non_working_days=True, end_as_ddl=True),
            Event("overlap", "Span", "2026-10-25T12:00", duration_days=5),
            Event("ddl", "Due", "2026-10-27T18:00", event_type="ddl"),
            Event("done", "Closed", "2026-10-27T08:00", event_type="ddl", done=True),
            Event("early", "Historical", "2026-01-01T10:00"),
        ]
        store.repository.apply_changes({"events": events, "date_states": {"2026-10-27": "leave"}})
        for leave in (True, False):
            if not leave:
                store.repository.apply_changes({"date_states": {}})
            buckets, deadlines = store.month_grid_events(first, first + timedelta(days=41))
            for offset in range(42):
                day = first + timedelta(days=offset)
                expected = sorted((e for e in events if day in e.occurrence_dates(store.is_workday)),
                                  key=lambda e: (e.done, {"ddl": 0, "general": 2}[e.event_type]))
                self.assertEqual(store.events_on(day), expected)
                self.assertEqual(buckets.get(day, []), expected)
                self.assertEqual(day in deadlines, store.has_ddl_on(day))

    def test_complete_and_undo_via_desktop_commands_change_the_queue(self):
        from event_commands import EventCommandHistory
        store = self._sqlite_store()
        history = EventCommandHistory(store)
        item = Event("scheduled", "Meeting", "2026-12-03T10:00", has_time=True, reminder=0)
        history.upsert(item)
        engine = ReminderEngine(store, Mock())
        engine.configure({"enabled": True})
        from dataclasses import replace
        def queued():
            engine.tick(datetime(2026, 12, 1))
            return [plan.event_id for _, _, plan in engine.queue]
        self.assertEqual(queued(), [item.id])
        history.upsert(replace(item, done=True))
        engine.invalidate()
        self.assertEqual(queued(), [])
        history.undo()
        engine.invalidate()
        self.assertEqual(queued(), [item.id])


if __name__ == "__main__":
    unittest.main()
