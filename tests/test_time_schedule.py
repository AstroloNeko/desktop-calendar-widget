import json
import unittest
from dataclasses import replace
from datetime import timedelta
from unittest.mock import patch

import test_time_runtime as fixture
import test_time_editor as editor
from test_time_editor import timed


class ScheduleTests(unittest.TestCase):
    setUp = fixture.RuntimeTests.setUp
    runtime = fixture.RuntimeTests.runtime
    save = editor.EditorTests.save

    def gesture(self, rt, key, anchor, target, edge='move', operation=None, cursor=None):
        args = dict(id=key,cursor=cursor or rt.request('health',{})['cursor'],
                    payload=json.dumps(dict(anchor=anchor,target=target,edge=edge)))
        if operation:
            return rt.request('commitSchedule',dict(args,operation=operation))
        return rt.request('previewSchedule',args)

    def test_legacy_move_history_receipt_and_stale(self):
        with self.runtime() as rt:
            before = rt.repo.read_calendar_snapshot(scheduling=True)
            src = rt.records['old']
            trigger = rt.plans['old']
            args = rt,'old','2027-01-02','2027-01-04'
            preview = self.gesture(*args)
            self.assertEqual(preview['deadlineDate'],'2027-01-04')
            self.assertEqual(rt.repo.read_calendar_snapshot(scheduling=True),before)
            self.assertFalse(self.changes)
            saved = self.gesture(*args,operation='move-legacy')
            self.assertEqual(saved['startDate'],'2027-01-03')
            self.assertEqual(rt.plans['old'].instant,trigger.instant+timedelta(days=2))
            self.assertEqual(saved['committedRevision'],rt.request('receipt',dict(operation='move-legacy'))['committedRevision'])
            self.assertEqual(len(self.changes),1)
            with self.assertRaisesRegex(ValueError,'stale_cursor'):
                self.gesture(*args,operation='stale-drag',cursor=preview['cursor'])
            with self.assertRaisesRegex(ValueError,'already_committed'):
                self.gesture(*args,operation='move-legacy')
            undo = rt.request('undo',dict(cursor=saved['cursor'],operation='undo-move'))
            self.assertEqual(rt.records['old'],src)
            self.assertFalse(self.gesture(rt,'old','2027-01-01','2027-01-01',operation='noop-drag')['changed'])
            rt.request('redo',dict(cursor=undo['cursor'],operation='redo-move'))
            self.assertEqual(rt.records['old'].fields['due'],'2027-01-03T09:00')

    def test_midnight_exclusive_and_linked_end(self):
        with self.runtime() as rt:
            data = timed(end='2027-01-02T00:00')
            data['deadline'] = dict(mode='linked_end',source='blockEnd')
            key = self.save(rt,data)['eventId']
            block = rt.records[key].timing['blocks'][0]
            with self.assertRaisesRegex(ValueError,'invalid_schedule_anchor'):
                self.gesture(rt,key,'2027-01-02','2027-01-03')
            saved = self.gesture(rt,key,'2027-01-01','2027-01-03','end','resize-end')
            self.assertEqual(saved['endDate'],'2027-01-03')
            self.assertEqual(saved['deadlineDate'],'2027-01-04')
            updated = rt.records[key].timing['blocks'][0]
            self.assertEqual(updated['start'],block['start'])
            self.assertEqual(updated['blockId'],block['blockId'])
            self.assertEqual(updated['end']['local'],'2027-01-04T00:00')
            with self.assertRaisesRegex(ValueError,'clipped_schedule_edge'):
                self.gesture(rt,key,'2027-01-02','2027-01-03','start')

    def test_fixed_deadline_and_cross_month(self):
        with self.runtime() as rt:
            key = self.save(rt,timed())['eventId']
            old = rt.records[key]
            saved = self.gesture(rt,key,'2027-01-02','2027-02-01','move','move-month')
            self.assertEqual(saved['deadlineDate'],'2027-01-02')
            self.assertEqual(saved['startDate'],'2027-01-31')
            self.assertEqual(rt.records[key].timing['blocks'][0]['end']['local'],'2027-02-01T00:17')
            for day, edges in [('2027-01-31',(False,True)), ('2027-02-01',(True,False))]:
                view = rt.request('workspace',dict(date=day,page='0',mode='timeline',filter='null'))
                row = next(r for r in view['rows'] if r['id']==key)
                self.assertEqual((row['before'],row['after']),edges)
            self.assertEqual(rt.records[key].rule,old.rule)
            with self.assertRaisesRegex(ValueError,'invalid_schedule_anchor'):
                self.gesture(rt,key,'2027-01-02','2027-01-03')
        with self.runtime() as rt:
            self.assertEqual(rt.records[key].timing['deadline'],old.timing['deadline'])
            self.assertEqual(rt.records[key].timing['blocks'][0]['start']['local'],'2027-01-31T23:40')

    def test_date_and_workday_resize(self):
        with self.runtime() as rt:
            for kind in ('date','allDay'):
                data = timed()
                data['placement'] = dict(kind=kind,startDate='2027-01-05',endDate='2027-01-07')
                if kind=='allDay':
                    data['placement']['availability']='busy'
                data['deadline'] = dict(mode='linked_end')
                key = self.save(rt,data,op='new-'+kind)['eventId']
                saved = self.gesture(rt,key,'2027-01-05','2027-01-04','start','resize-'+kind)
                self.assertEqual(saved['startDate'],'2027-01-04')
                self.assertEqual(saved['deadlineDate'],'2027-01-07')
            old = rt.records['old']
            rt.apply({'old':replace(old,fields=dict(old.fields,skip_non_working_days=True,due='2027-01-02T09:00'))},
                     cursor=saved['cursor'],operation='workday-seed')
            preview = self.gesture(rt,'old','2027-01-04','2027-01-05')
            self.assertEqual(preview['effectiveDays'],['2027-01-05','2027-01-06'])
            self.assertEqual(self.gesture(rt,'old','2027-01-05','2027-01-08','end')['deadlineDate'],'2027-01-08')

    def test_dst_point_and_ambiguous_blocks(self):
        with self.runtime() as rt:
            data = timed()
            data['placement'] = dict(kind='point',at=dict(local='2027-03-13T02:30',zone='America/New_York'))
            key = self.save(rt,data)['eventId']
            for op in (None,'dst-commit'):
                with self.assertRaisesRegex(ValueError,'nonexistent_time'):
                    self.gesture(rt,key,'2027-03-13','2027-03-14',operation=op)
            with self.assertRaisesRegex(ValueError,'point_move_only'):
                self.gesture(rt,key,'2027-03-13','2027-03-15','end')
            self.gesture(rt,key,'2027-03-13','2027-03-15',operation='move-point')
            self.assertEqual(rt.records[key].timing['anchor']['at']['local'],'2027-03-15T02:30')
            fixture.RuntimeTests.add(self,rt)
            with self.assertRaisesRegex(ValueError,'ambiguous_schedule'):
                self.gesture(rt,'task','2027-01-01','2027-01-03',operation='multi-drag')

    def test_rollback_without_receipt(self):
        with self.runtime() as rt:
            before = rt.repo.read_calendar_snapshot(scheduling=True)
            with patch.object(rt.repo,'_commit',side_effect=RuntimeError('fault')):
                with self.assertRaisesRegex(RuntimeError,'fault'):
                    self.gesture(rt,'old','2027-01-02','2027-01-05','end','fault-drag')
            self.assertEqual(rt.repo.read_calendar_snapshot(scheduling=True),before)
            self.assertIsNone(rt.request('receipt',dict(operation='fault-drag'))['committedRevision'])
            self.assertFalse(self.changes)

    def test_flow_projection_moves_between_weeks(self):
        with self.runtime() as rt:
            def flow():
                return rt.request('workspace',dict(date='2027-01-01',mode='flow',page='0',filter='null'))['weeks']
            initial = flow()
            self.gesture(rt,'old','2027-01-01','2027-01-15',operation='move-weeks')
            current = flow()
            self.assertTrue(rt.desktop.workspace.last_partial)
            self.assertEqual([w['index'] for w in current if w['blocks']],[2])
            self.assertEqual(current[2]['blocks'][0]['item']['start'],'2027-01-15')
            self.assertEqual(initial[1],current[1])
            self.assertEqual(initial[3:],current[3:])

    def test_fold_choice_is_not_reused_on_another_date(self):
        with self.runtime() as rt:
            data = timed()
            data['placement'] = dict(kind='date',startDate='2027-11-07',endDate='2027-11-07')
            data['deadline'] = dict(mode='linked_end',time='01:30',zone='America/New_York',fold=1)
            key = self.save(rt,data)['eventId']
            self.gesture(rt,key,'2027-11-07','2027-11-08',operation='exit-fold')
            self.assertNotIn('fold',rt.records[key].timing['deadline'])
            with self.assertRaisesRegex(ValueError,'ambiguous_time'):
                self.gesture(rt,key,'2027-11-08','2027-11-07',operation='enter-fold')

    def test_snoozed_schedule_cannot_be_moved(self):
        with self.runtime() as rt:
            old = rt.records['old']
            snoozed = replace(old,fields=dict(old.fields,snooze_until='2027-01-02T12:00'))
            rt.apply({'old':snoozed},cursor=rt.request('health',{})['cursor'],operation='seed-snooze')
            for op in (None,'move-snoozed'):
                with self.assertRaisesRegex(ValueError,'snooze_review_required'):
                    self.gesture(rt,'old','2027-01-01','2027-01-02',operation=op)
            self.assertEqual(rt.records['old'],snoozed)
