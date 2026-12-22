"""Calendar policy changes must leave a reopenable Schema 2 snapshot."""
import unittest
from unittest.mock import patch

import test_time_runtime as fixture
from desktop_calendar.storage.time_backup import inspect_time
from desktop_calendar.time_contract import decode_timing


class CalendarDays(unittest.TestCase):
    setUp = fixture.RuntimeTests.setUp
    runtime = fixture.RuntimeTests.runtime

    def seed(self, rt, first='2027-04-28', clock='00:30', reminder=False):
        event = fixture.native()
        event.timing.update(blocks=[], anchor=dict(kind='date', startDate=first, workdayCount=2),
                            deadline=dict(mode='linked_end', time=clock, zone='Africa/Cairo'))
        if reminder:
            event = fixture.replace(event, rule=dict(mode='zoned', anchor='deadline', days=0,
                                                     time='00:30',zone='Africa/Cairo'))
        cursor = fixture.RuntimeTests.add(self, rt, event)
        self.changes.clear()
        return cursor

    def reject(self, first, day, clock, reason, reminder=False):
        with self.runtime() as rt:
            cursor = self.seed(rt, first, clock, reminder)
            before = rt.repo.read_calendar_snapshot(scheduling=True)
            with self.assertRaisesRegex(ValueError,reason):
                rt.request('setDayStatus',dict(date=day,end=day,status='leave',cursor=cursor,operation='bad'))
            self.assertEqual(before,rt.repo.read_calendar_snapshot(scheduling=True))
            self.assertIsNone(rt.repo.receipt('bad'))
            self.assertEqual(rt.request('subscribe',{})['cursor'],cursor)
            self.assertEqual(self.changes,[])
        with self.runtime() as rt:
            self.assertEqual(inspect_time(rt.repo._path)['schema'],2)
            self.assertEqual(rt.snapshot['date_states'],{})

    def test_gap(self):
        self.reject('2027-04-28','2027-04-29','00:30','nonexistent_time')

    def test_fold(self):
        self.reject('2027-10-26','2027-10-26','23:30','ambiguous_time')

    def test_only_reminder_in_gap(self):
        self.reject('2027-04-28','2027-04-28','12:00','nonexistent_time',True)

    def test_success_retry_stale_failure_and_restore(self):
        with self.runtime() as rt:
            initial = self.seed(rt, clock='12:00')
            args = dict(date='2027-04-29',end='2027-04-29',status='holiday',operation='days',cursor=initial)
            with patch.object(rt.repo,'_commit',side_effect=OSError('full')), self.assertRaises(OSError):
                rt.request('setDayStatus',args)
            self.assertIsNone(rt.repo.receipt('days'))
            self.assertFalse(self.changes)
            self.assertFalse(rt.repo.read_calendar_snapshot()['date_states'])
            current = rt.request('setDayStatus',args)['cursor']
            self.assertEqual(self.changes[-1]['type'],'invalidate')
            self.assertEqual(rt.request('dayStatus',dict(date=args['date']))['status'],'holiday')
            def deadline():
                return str(decode_timing(rt.records['task'].timing,is_workday=rt.policy.is_workday).deadline_date)
            self.assertEqual(deadline(),'2027-04-30')
            with self.assertRaisesRegex(ValueError,'stale_cursor'):
                rt.request('setDayStatus',args)
            with self.assertRaisesRegex(ValueError,'operation_conflict'):
                rt.request('setDayStatus',dict(args,cursor=current,status='normal'))
            result = rt.request('setDayStatus',dict(args,cursor=current,operation='noop'))
            self.assertFalse(result['changed'])
            self.assertTrue(rt.request('setDayStatus',dict(args,cursor=current,operation='noop'))['replayed'])
            self.assertEqual(len(self.changes),1)
            rt.request('setDayStatus',dict(args,cursor=current,status='normal',operation='reset-days'))
            self.assertEqual(deadline(),'2027-04-29')
            self.assertEqual(inspect_time(rt.repo._path)['schema'],2)
