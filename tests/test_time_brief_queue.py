import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

import test_time_runtime as fixture
from desktop_calendar.time_runtime import TimeRuntime
from desktop_calendar.reminders.qq_reminders import VerifiedBinding, notice_payload
from desktop_storage_startup import StartupOptions


class BriefQueueTests(unittest.TestCase):
    setUp = fixture.RuntimeTests.setUp

    def test_invalid_dst_slot_does_not_block_event_or_other_briefs(self):
        for day, clock, event_time, reason in (
            ("2027-03-14", "02:30", "03:15", "不存在"),
            ("2027-11-07", "01:30", "02:15", "重复"),
        ):
            with self.subTest(day=day):
                root = self.root.parent / day
                manager = fixture.StorageLifecycle(root, isolated=True)
                with manager.lease():
                    state = manager._initialize_desktop()
                    store = fixture.Store(root / state["database"])
                    with closing(store.repository):
                        store.upsert(fixture.Event("x", "Synthetic", day+"T"+event_time, reminder=0))
                        store.repository.write_reminder_preference("native_reminders", dict(
                            enabled=True, windows=True, brief=dict(
                                enabled=True, time=clock, evening_enabled=True, send_empty=True)))
                now = datetime.fromisoformat(day+"T07:15:00+00:00")
                sent, backend = [], Mock()
                for minutes in (0, 2, 180):
                    with TimeRuntime.open(StartupOptions(root), lambda _: True, zone="America/New_York",
                                          notify=self.changes.append, brief_backend=backend,
                                          submit=lambda t: sent.append(t.event_id) or True) as rt:
                        rt.reminder_tick(now + timedelta(minutes=minutes))
                        self.assertEqual(sent, ["x"])
                        backend.send.assert_not_called()
                        morning, = [b for b in rt.snapshot["ledger"]["batches"].values()
                                    if b.get("brief_slot") == "morning"]
                        entry = morning["channels"]["windows"]
                        self.assertEqual((entry["status"], entry["attempts"]), ("cancelled", 0))
                        self.assertIn(reason, entry["reason"])
                        if minutes == 180:
                            rt.reminder_tick(now + timedelta(hours=16))
                            backend.send.assert_called_once()
                            self.assertEqual(backend.send.call_args.args[0].brief_slot, "evening")
                            self.assertEqual(sent, ["x"])

    def test_other_clock_errors_propagate(self):
        from desktop_calendar.time_contract import TimeContractError
        self.configure()
        with TimeRuntime.open(StartupOptions(self.root), lambda _: True, zone="Asia/Shanghai",
                              notify=self.changes.append, brief_backend=Mock()) as rt:
            with patch("desktop_calendar.reminders.time_summary._wall",
                       side_effect=TimeContractError("timezone_data_unavailable")):
                with self.assertRaisesRegex(TimeContractError, "timezone_data_unavailable"):
                    rt.reminder_tick(datetime(2027, 1, 1, tzinfo=timezone.utc))

    def configure(self):
        manager = fixture.StorageLifecycle(self.root, isolated=True)
        with manager.lease():
            store = fixture.Store(self.root/manager._read()['database'])
            with closing(store.repository):
                store.repository.write_reminder_preference('native_reminders',dict(
                    enabled=True,brief=dict(enabled=True,evening_enabled=True,send_empty=True)))

    def test_failed_claim_and_stale_ledger(self):
        from desktop_calendar.storage.time_repository import RepositoryConflictError
        self.configure()
        backend = Mock()
        now = datetime(2027,1,1,0,tzinfo=timezone.utc)
        with TimeRuntime.open(StartupOptions(self.root),lambda _:True,zone='Asia/Shanghai',
                              notify=self.changes.append,brief_backend=backend) as rt:
            before = rt.snapshot['ledger']
            with patch.object(rt.repo, '_write_ledger',side_effect=OSError('synthetic write failure')):
                with self.assertRaises(OSError):
                    rt.reminder_tick(now)
            backend.send.assert_not_called()
            self.assertEqual(rt.repo.read_calendar_snapshot(scheduling=True)['ledger'],before)
            rt.reminder_tick(now)
            backend.send.assert_called_once()
            with self.assertRaises(RepositoryConflictError):
                rt.repo.record_briefs({},expected_revision=rt.snapshot['revision'],expected_ledger=before)
            self.assertEqual(rt.repo.read_calendar_snapshot(scheduling=True)['ledger'],rt.snapshot['ledger'])

    def test_converted_link_survives_native_queue(self):
        self.configure()
        backend = Mock()
        sent = []
        def open_owner():
            return TimeRuntime.open(StartupOptions(self.root),lambda _:True,zone='Asia/Shanghai',
                                    notify=self.changes.append,brief_backend=backend,
                                    submit=lambda trigger:sent.append(trigger) or True)
        with open_owner() as rt:
            first = rt.plans['old']
            rt.reminder_tick(first.instant)
            self.assertEqual(len(sent),1)
            fixture.RuntimeTests.convert(self,rt)
        with open_owner() as rt:
            links = rt.snapshot['ledger']['legacyTriggers']
            self.assertTrue(links)
            rt.reminder_tick(datetime(2027,1,2,10,tzinfo=timezone.utc))
            self.assertTrue(any(b.get('brief_slot')=='evening' for b in rt.snapshot['ledger']['batches'].values()))
            self.assertEqual(rt.snapshot['ledger']['legacyTriggers'],links)
        with open_owner() as rt:
            self.assertEqual(rt.plans['old'].key,first.key)
            rt.reminder_tick(first.instant)
            self.assertEqual(len(sent),1)

    def test_delivery(self):
        self.configure()
        backend = Mock()
        now = datetime(2027,1,1,0,tzinfo=timezone.utc)
        for first in (True,False):
            with TimeRuntime.open(StartupOptions(self.root),lambda _:True,zone='Asia/Shanghai',
                                  notify=self.changes.append,brief_backend=backend) as rt:
                if first:
                    fixture.RuntimeTests.add(self,rt,fixture.native())
                cur = rt.request('subscribe',{})['cursor']
                view = rt.request('timeBrief',dict(cursor=cur,date='2027-01-01',slot='morning'))
                self.assertIn('draft',str(view))
                rt.reminder_tick(now)
                rt.reminder_tick(now)
                self.assertEqual(backend.send.call_count,1)
                notice = backend.send.call_args.args[0]
                self.assertTrue(notice.time_brief)
                binding = VerifiedBinding(None,1,'https://example.invalid','fake','test')
                payload = notice_payload(notice,binding,False)
                self.assertEqual(payload['notification_id'],notice.key)
                self.assertEqual(payload['count'],view['count'])
                self.assertIn('draft',notice.windows_summary())
                with self.assertRaises(ValueError):
                    notice_payload(notice,binding,True)
                self.assertNotIn('draft',str(rt.snapshot['ledger']))
                self.assertEqual(cur,rt.request('subscribe',{})['cursor'])
