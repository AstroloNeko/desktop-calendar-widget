"""Upgrade actual v1 failure batches. No system notifications."""
from contextlib import closing
from copy import deepcopy
from datetime import datetime, timedelta
import unittest
from unittest.mock import Mock, patch

import test_time_runtime as fixture
from desktop_calendar.reminders.reminder_engine import ReminderEngine
from desktop_calendar.reminders.time_retry import DEFINITE_FAILURE, next_attempt


class RetryTests(unittest.TestCase):
    runtime = fixture.RuntimeTests.runtime

    def setUp(self):
        fixture.RuntimeTests.setUp(self)
        self.now = datetime.fromisoformat('2026-12-21T09:00:00+08:00')
        manager = fixture.StorageLifecycle(self.root,isolated=True)
        with manager.lease():
            with closing((store := fixture.Store(manager.update_source()[0])).repository):
                for key in ('a','b'):
                    store.upsert(fixture.Event(key,'Synthetic','2026-12-21T10:00',reminder=60))
                engine = ReminderEngine(store,Mock())
                wall = self.now.replace(tzinfo=None)
                engine.tick(wall)
                self.batch = engine.backend.send.call_args.args[0].key
                engine.acknowledge(self.batch,False,wall)
                self.before = engine.batch_record(self.batch)
                self.assertEqual(len(self.before['members']),2)

    def test_batch_reopens_and_resumes_per_member(self):
        def submit(t):
            self.sent.append(t.event_id)
            return True if t.event_id=='a' else DEFINITE_FAILURE
        with self.runtime(submit) as rt:
            self.assertFalse(rt.reminder_tick(self.now+timedelta(seconds=119)))
            self.assertEqual(len(rt.reminder_tick(self.now+timedelta(minutes=2))),2)
            self.assertFalse(rt.reminder_tick(self.now+timedelta(minutes=3)))
        with self.runtime(submit) as rt:
            rt.reminder_tick(self.now+timedelta(minutes=4))
            rt.reminder_tick(self.now+timedelta(minutes=6))
            state = rt.snapshot['ledger']
            self.assertEqual(state['batches'][self.batch],self.before)
            self.assertCountEqual(self.sent,['a','b','b'])
            retries = state['deliveries'][rt.plans['b'].key]['windowsRetries']
            self.assertEqual([r['attempts'] for r in retries],[2,3])

    def test_expiration_and_unresolved(self):
        with self.runtime() as rt:
            state = rt.snapshot['ledger']
            trigger = rt.plans['a']
            now = self.now+timedelta(minutes=3)
            batch = state['batches'][self.batch]
            channels = batch['channels']
            windows = channels.pop('windows')
            channels['qq'] = dict(windows)
            def check():
                return next_attempt(state,trigger,now,rt.zone_id)
            self.assertEqual(check(),0)
            for status in ('submitted','unknown','sent','cancelled','expired'):
                channels['windows'] = dict(windows,status=status)
                self.assertEqual(check(),0)
            channels['windows'] = dict(windows,retryable=False)
            self.assertEqual(check(),0)
            channels['windows'] = dict(windows,retry_at='2026-12-21T09:04:00')
            self.assertIsNone(check())
            channels['windows'] = windows
            channels['qq']['status']='sent'
            self.assertEqual(check(),2)
            self.assertEqual(next_attempt(state,trigger,self.now+timedelta(days=1),rt.zone_id),0)
            windows['members'] = []
            self.assertFalse(rt.reminder_tick(now))
            self.assertTrue({'a','b'} <= rt.review)

    def test_waiting_does_not_block_and_false_is_unknown(self):
        from dataclasses import asdict
        from desktop_calendar.storage.time_records import Aggregate
        with self.runtime(lambda t:self.sent.append(t.event_id) or False) as rt:
            event = fixture.Event('next','Synthetic','2026-12-21T10:01',reminder=60)
            rt.apply({'next':Aggregate(asdict(event),None)},operation='another',
                     cursor=rt.request('subscribe',{})['cursor'])
            rt.reminder_tick(self.now+timedelta(minutes=1))
            self.assertEqual(self.sent,['next'])
            rt.reminder_tick(self.now+timedelta(minutes=2))
            self.assertCountEqual(self.sent,['a','b','next'])
        with self.runtime() as rt:
            self.assertFalse(rt.reminder_tick(self.now+timedelta(minutes=5)))

    def test_claim_failure_and_lost_ack(self):
        now = self.now+timedelta(minutes=3)
        with self.runtime() as rt:
            prior = deepcopy(rt.snapshot['ledger'])
            with patch.object(rt.repo,'_write_ledger',side_effect=OSError('full')), self.assertRaises(OSError):
                rt.reminder_tick(now)
            self.assertEqual(rt.repo.read_calendar_snapshot(scheduling=True)['ledger'],prior)
            self.assertFalse(self.sent)
            original = rt.repo.record_trigger
            def fail(*args, **kw):
                if 'outcome' in kw:
                    raise OSError('ack')
                return original(*args,**kw)
            with patch.object(rt.repo,'record_trigger',side_effect=fail), self.assertRaises(OSError):
                rt.reminder_tick(now)
            self.assertEqual(len(self.sent),1)
        with self.runtime() as rt:
            rt.reminder_tick(now)
            self.assertCountEqual([t.event_id for t in self.sent],['a','b'])

    def test_direct_failure(self):
        with self.runtime() as rt:
            trigger = rt.plans['a']
            entry = dict(status='failed',attempts=1,at=self.now.isoformat())
            state = dict(deliveries={trigger.key:entry})
            self.assertIsNone(next_attempt(state,trigger,self.now,rt.zone_id))
            self.assertEqual(next_attempt(state,trigger,self.now+timedelta(minutes=2),rt.zone_id),2)
            state['handled'] = {trigger.key:{}}
            self.assertEqual(next_attempt(state,trigger,self.now+timedelta(minutes=2),rt.zone_id),0)
