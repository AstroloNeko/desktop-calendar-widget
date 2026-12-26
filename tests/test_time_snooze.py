"""Isolated v1 snoozes carried into the time owner, with a simulated clock."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import Mock

import test_time_runtime as fixture
from desktop_calendar.reminders.reminder_engine import ReminderEngine
from desktop_calendar.reminders.time_plans import plan
from desktop_calendar.time_projection import DayPolicy, decode_item
from desktop_storage_startup import StartupOptions


class LegacySnoozeTests(unittest.TestCase):
    setUp = fixture.RuntimeTests.setUp
    runtime = fixture.RuntimeTests.runtime

    def schedule(self, wall):
        manager = StartupOptions(self.root).manager()
        with manager.lease():
            with closing((store := fixture.Store(manager.update_source()[0])).repository):
                store.upsert(fixture.Event("later", "Synthetic", "2026-12-21T10:00", reminder=60))
                engine = ReminderEngine(store, Mock())
                engine.tick(wall)
                notice = engine.backend.send.call_args.args[0]
                engine.acknowledge(notice.key, True, wall)
                self.assertTrue(engine.snooze("later", notice.key, 10, wall))
                saved = engine._state()["snoozes"]["later"]
                self.assertEqual(datetime.fromisoformat(saved["at"]), wall + timedelta(minutes=10))
                return saved

    def test_legacy_snooze_keeps_exact_due_instant(self):
        saved = self.schedule(datetime(2026, 12, 21, 9, 0, 53, 457621))
        due = datetime(2026, 12, 21, 1, 10, 53, 457621, tzinfo=timezone.utc)
        with self.runtime() as owner:
            self.assertEqual(owner.plans["later"].key, saved["key"])
            self.assertFalse(owner.reminder_tick(due.replace(second=0, microsecond=0)))
            self.assertFalse(owner.reminder_tick(due - timedelta(microseconds=1)))
            self.assertNotIn(saved["key"], owner.snapshot["ledger"]["deliveries"])
        with self.runtime() as owner:
            self.assertEqual(owner.plans["later"].instant, due)
            self.assertEqual(owner.reminder_tick(due), (saved["key"],))
        with self.runtime() as owner:
            self.assertFalse(owner.reminder_tick(due + timedelta(minutes=1)))
        self.assertEqual([t.key for t in self.sent], [saved["key"]])

    def test_legacy_dst_snooze_still_requires_review(self):
        saved = self.schedule(datetime(2026, 12, 21, 9, 0, 53))
        with self.runtime() as owner:
            policy = DayPolicy({})
            item, legacy = decode_item(owner.records["later"], policy)
            for wall, error in (("2026-03-08T02:10:53", "nonexistent_time"),
                                ("2026-11-01T01:10:53.999999", "ambiguous_time")):
                ledger = dict(snoozes={"later":dict(saved, at=wall)})
                with self.assertRaisesRegex(ValueError, error):
                    plan(item, legacy, policy, dict(owner.snapshot, ledger=ledger), "America/New_York")
