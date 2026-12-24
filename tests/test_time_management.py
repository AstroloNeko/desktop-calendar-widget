import json
import unittest
from unittest.mock import patch

import test_time_runtime as fixture


class ManagementTests(unittest.TestCase):
    setUp = fixture.RuntimeTests.setUp
    runtime = fixture.RuntimeTests.runtime

    def read(self, rt, kind, identifier='new', page=0):
        return rt.request('editorRead', dict(kind=kind,id=identifier,date='2027-01-01',page=str(page)))

    def write(self, rt, method, operation, identifier='new', **payload):
        return rt.request(method, dict(id=identifier,operation=operation,
                          cursor=rt.request('health',{})['cursor'],payload=json.dumps(payload)))

    def test_routine_history_and_reopen(self):
        with self.runtime() as rt:
            values = self.read(rt,'routine')['values']
            values.update(title='Read',frequency='daily',reminder_enabled=True,reminder_time='09:00')
            rid = self.write(rt,'saveRoutine','create-habit',**values)['id']
            def history(action, name):
                return rt.request(action,dict(cursor=rt.request('health',{})['cursor'],operation=name))['changed']
            self.assertTrue(history('undo','undo-habit'))
            self.assertEqual(self.read(rt,'routines')['total'],0)
            self.assertTrue(history('redo','redo-habit'))
            self.assertEqual(self.read(rt,'routines')['rows'][0]['id'],rid)
            args = dict(day='2027-01-01', done=True)
            self.write(rt,'completeRoutine','tick-habit',rid,**args)
            with self.assertRaisesRegex(ValueError,'already_committed'):
                self.write(rt,'completeRoutine','tick-habit',rid,**args)
            self.assertFalse(self.write(rt,'completeRoutine','tick-again',rid,**args)['changed'])
            self.assertFalse(history('undo','cannot-erase-completions'))
            values.update(title='Reading')
            self.write(rt,'saveRoutine','edit-habit',rid,**values)
            self.assertTrue(history('undo','undo-rename'))
            self.assertEqual(self.read(rt,'routine',rid)['values']['title'],'Read')
            self.assertTrue(self.read(rt,'routine',rid)['done'])
            self.assertTrue(history('redo','redo-rename'))
        with self.runtime() as rt:
            self.assertEqual(self.read(rt,'completions',rid)['days'],['2027-01-01'])
            self.assertTrue(self.read(rt,'routine',rid)['done'])
            row = next(r for r in rt.request('renderMonth',dict(date=args['day'],page='0'))['rows'] if r['id']==rid)
            self.assertTrue(row['done'])
            args.update(done=False)
            self.write(rt,'completeRoutine','clear-habit',rid,**args)
            self.assertFalse(self.read(rt,'routine',rid)['done'])
            self.write(rt,'deleteRoutine','drop-habit',rid)
            self.assertEqual(self.read(rt,'routines')['total'],0)

    def test_category_rollback_and_references(self):
        with self.runtime() as rt:
            fixture.RuntimeTests.add(self,rt)
            cid = self.write(rt,'saveCategory','new-category',name='Lab',color='#123456')['id']
            self.assertEqual(self.read(rt,'event')['categories'][0]['id'],cid)
            for key in ['task','old']:
                rt.request('timePatch',dict(eventId=key,cursor=rt.request('health',{})['cursor'],
                           operation='assign-'+key,fields=dict(categoryId=cid)))
            prior = rt.repo.read_calendar_snapshot(scheduling=True)
            with patch('desktop_calendar.storage.time_backup.validate_contents',side_effect=ValueError('fault')):
                with self.assertRaisesRegex(ValueError,'fault'):
                    self.write(rt,'deleteCategory','fault-remove',cid)
            self.assertEqual(prior,rt.repo.read_calendar_snapshot(scheduling=True))
            self.assertIsNone(rt.request('receipt',dict(operation='fault-remove'))['committedRevision'])
            self.write(rt,'saveCategory','edit-category',cid,name='Lab2',color='#776655')
            self.assertEqual(self.read(rt,'category',cid)['values']['name'],'Lab2')
            self.assertTrue(all(r.fields['color']=='#776655' for r in rt.records.values()))
            self.write(rt,'deleteCategory','drop-category',cid)
            for r in rt.records.values():
                self.assertIsNone(r.fields['category_id'])
                self.assertEqual(r.fields['color_mode'],'override')
                self.assertEqual(r.fields['color'],'#776655')
            self.assertEqual(self.read(rt,'categories')['total'],0)
            self.assertFalse(rt.request('undo',dict(cursor=rt.request('health',{})['cursor'],operation='undo-barrier'))['changed'])

    def test_mixed_batch(self):
        with self.runtime() as rt:
            fixture.RuntimeTests.add(self,rt)
            cid = self.write(rt,'saveCategory','new-category',name='Lab',color='#123456')['id']
            def batch(op,action,ids=('old','task'),**opts):
                return self.write(rt,'bulkEvents',op,ids=list(ids),action=action,**opts)
            prior = rt.records.copy()
            for ids in [('old','old'),('task','missing')]:
                with self.assertRaises(ValueError):
                    batch('invalid-del','delete',ids)
            self.assertEqual(rt.records,prior)
            batch('shift-both','shift',days=2)
            self.assertEqual(rt.records['old'].fields['due'],'2027-01-03T09:00')
            item = rt.records['task']
            self.assertEqual(item.timing['blocks'][0]['end']['local'],'2027-01-04T00:15')
            self.assertEqual(item.timing['deadline'],prior['task'].timing['deadline'])
            self.assertEqual(item.rule,prior['task'].rule)
            def history(method):
                rt.request(method,dict(cursor=rt.request('health',{})['cursor'],operation='batch-'+method))
            history('undo')
            self.assertEqual(rt.records,prior)
            history('redo')
            self.assertEqual(item,rt.records['task'])
            batch('categorize','category',category_id=cid)
            self.assertTrue(all(r.fields['category_id']==cid for r in rt.records.values()))
            batch('finish-both','complete',done=True)
            self.assertTrue(all(r.fields['done'] for r in rt.records.values()))
            batch('delete-both','delete')
            self.assertFalse(rt.records)

    def test_shift_into_dst_gap_aborts_whole_batch(self):
        with self.runtime() as rt:
            native = fixture.native()
            block = native.timing['blocks'][0]
            block.update(start=dict(local='2027-03-13T02:30',zone='America/New_York'),
                         end=dict(local='2027-03-13T04:00',zone='America/New_York'))
            native.timing.update(blocks=[block], deadline=dict(mode='none'))
            fixture.RuntimeTests.add(self,rt,native)
            before = rt.repo.read_calendar_snapshot(scheduling=True)
            with self.assertRaisesRegex(ValueError,'nonexistent_time'):
                self.write(rt,'bulkEvents','gap-shift',ids=['old','task'],action='shift',days=1)
            self.assertEqual(before,rt.repo.read_calendar_snapshot(scheduling=True))
            self.assertIsNone(rt.request('receipt',dict(operation='gap-shift'))['committedRevision'])
