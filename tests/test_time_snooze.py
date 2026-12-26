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

    def test_cancel_after_upgrade_keeps_original_delivery(self):
        saved = self.schedule(datetime(2026,12,21,9,0,53))
        with self.runtime() as owner:
            ledger = owner.snapshot["ledger"]
            original = ledger["deliveries"][saved["base"]].copy()
            status = owner.request("reminderStatus",dict(page="0"))
            row, = [r for r in status["rows"] if r["id"]=="later"]
            self.assertTrue(row["snoozed"])
            self.assertEqual(row["when"],"2026-12-21T09:10:53")
            self.assertEqual(row["plan"], saved["key"])
            params = dict(cursor=status["cursor"],id="later",plan=row["plan"])
            self.assertTrue(owner.request("cancelSnooze",params))
            self.assertFalse(owner.request("cancelSnooze",params))
        with self.runtime() as owner:
            self.assertNotIn("later",owner.snapshot["ledger"]["snoozes"])
            rows = owner.request("reminderStatus",dict(page="0"))["rows"]
            row, = [r for r in rows if r["id"]=="later"]
            self.assertFalse(row["snoozed"])
            self.assertEqual(row["status"],"原提醒已停止")
            self.assertEqual(owner.snapshot["ledger"]["deliveries"][saved["base"]],original)
            self.assertFalse(owner.reminder_tick(datetime(2026,12,21,1,11,tzinfo=timezone.utc)))
            self.assertFalse(self.sent)

    def test_legacy_cancel_requires_unclaimed_instance_and_proven_base(self):
        from desktop_calendar.reminders.time_actions import stage_snooze
        from copy import deepcopy
        saved = self.schedule(datetime(2026,12,21,9,0,53))
        with self.runtime() as owner:
            trigger = owner.plans["later"]
            for case in ("saved_base","unproven","handled","windows","qq"):
                with self.subTest(case=case):
                    state = deepcopy(owner.snapshot["ledger"])
                    if case == "saved_base":
                        state["snoozes"]["later"]["base_delivery"] = None
                    elif case == "unproven":
                        del state["deliveries"][saved["base"]]
                    elif case == "handled":
                        state.setdefault("handled",{})[trigger.key] = saved["at"]
                    elif case == "windows":
                        state["deliveries"][trigger.key] = dict(status="unknown")
                    else:
                        state.setdefault("batches",{})[trigger.key] = dict(timeQQ=True,
                            members=[["later",trigger.key]],channels=dict(qq=dict(status="sent")))
                    before = deepcopy(state)
                    with self.assertRaisesRegex(ValueError, "stale_plan"):
                        stage_snooze(state,trigger,None,None)
                    self.assertEqual(state,before)

    def test_legacy_ddl_opens_on_last_day(self):
        from desktop_calendar.reminders.time_actions import _event_date
        with self.runtime() as owner:
            self.assertEqual(_event_date(owner,owner.plans["old"]).isoformat(),"2027-01-02")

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
