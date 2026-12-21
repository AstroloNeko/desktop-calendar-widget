"""Exercise the isolated desktop owner, including durable proof and undo."""
import unittest
from dataclasses import replace

import test_time_runtime as fixture
from desktop_calendar.time_contract import decode_timing


def timed(start='2027-01-01T23:40', end='2027-01-02T00:17', zone='Asia/Shanghai'):
    return dict(title='Test', placement=dict(kind='timed', availability='busy',
                start=dict(local=start, zone=zone), end=dict(local=end, zone=zone)),
                deadline=dict(mode='fixed', date='2027-01-02', time='18:05',zone='Asia/Shanghai'),
                estimateMinutes=42)


class EditorTests(unittest.TestCase):
    setUp = fixture.RuntimeTests.setUp
    runtime = fixture.RuntimeTests.runtime

    def save(self, rt, data, op='create', key=None):
        return rt.request('timeEditorSave', dict(eventId=key, operation=op, draft=data,
                          cursor=rt.request('subscribe',{})['cursor']))

    def test_create_read_change_undo_restart(self):
        with self.runtime() as rt:
            initial = rt.request('subscribe',{})['cursor']
            result = self.save(rt,timed())
            key = result['eventId']
            first = rt.repo.get_event(key)
            self.assertEqual(first.rule,{'mode':'off'})
            self.assertEqual(len(self.changes),1)
            self.assertEqual(rt.request('timeEditorRead',dict(cursor=result['cursor'],eventId=key))['draft'],timed())
            with self.assertRaisesRegex(ValueError,'stale_cursor'):
                rt.request('timeEditorSave',dict(eventId=None,operation='create',draft=timed(),cursor=initial))
            with self.assertRaises(ValueError):
                self.save(rt,timed())
            moved=timed('2027-01-01T23:50')
            saved=self.save(rt,moved,'move',key)
            second=rt.repo.get_event(key)
            self.assertEqual(first.timing['blocks'][0]['blockId'],second.timing['blocks'][0]['blockId'])
            self.assertEqual(first.fields,second.fields)
            self.assertEqual(len(fixture.query(rt)['events']),2)
            undo=rt.request('timeUndo',dict(cursor=saved['cursor'],target='move',operation='undo'))
            self.assertEqual(rt.repo.get_event(key),first)
            rt.request('timeRedo',dict(cursor=undo['cursor'],target='move',operation='redo'))
        with self.runtime() as rt:
            self.assertEqual(rt.repo.get_event(key),second)
            self.assertEqual(rt.request('timeReceipt',dict(operation='move'))['committedRevision'],saved['committedRevision'])

    def test_half_open_read_roundtrip(self):
        with self.runtime() as rt:
            old=fixture.native()
            anchor=dict(kind='allDay',startDate='2027-01-01',endDateExclusive='2027-01-03',busy=True)
            old=replace(old,timing={**old.timing,'anchor':anchor,'blocks':[]})
            cursor=fixture.RuntimeTests.add(self,rt,old)
            form=rt.request('timeEditorRead',dict(cursor=cursor,eventId='task'))['draft']
            self.assertEqual(form['placement']['endDate'],'2027-01-02')
            self.assertEqual(form['placement']['availability'],'busy')
            self.save(rt,{**form,'title':'changed'},'edit','task')
            self.assertEqual(rt.repo.get_event('task').timing,old.timing)

    def test_dates_and_linked_end(self):
        with self.runtime() as rt:
            data=timed()
            data['placement']=dict(kind='date',startDate='2027-01-01',endDate='2027-01-02')
            data['deadline']=dict(mode='linked_end',time='14:05',zone='Asia/Shanghai')
            key=self.save(rt,data)['eventId']
            data['placement'].update(kind='allDay',availability='free',endDate='2027-01-03')
            self.save(rt,data,'edit',key)
            t=decode_timing(rt.repo.get_event(key).timing)
            self.assertEqual(str(t.deadline_date),'2027-01-03')
            self.assertFalse(t.anchor.busy)
            data['deadline']['date']='2027-01-03'
            with self.assertRaises(ValueError):
                self.save(rt,data,'derived',key)

    def test_fail_closed(self):
        with self.runtime() as rt:
            fixture.RuntimeTests.add(self,rt)
            for key in ('old','task','unknown'):
                with self.assertRaises(ValueError):
                    self.save(rt,timed(),'bad',key)
            for invalid in (dict(notes='x'),dict(done=True),dict(estimateMinutes=-3),dict(title=' ')):
                with self.assertRaises(ValueError):
                    self.save(rt,{**timed(),**invalid},'bad')
            self.assertIsNone(rt.repo.receipt('bad'))
            self.assertEqual(len(self.changes),1)

    def test_dst_and_interval(self):
        with self.runtime() as rt:
            for start,code in [('2027-03-14T02:30','nonexistent_time'),('2027-11-07T01:30','ambiguous_time'),
                               ('2027-11-07T03:01','invalid_range')]:
                data=timed(start,'2027-11-07T03:00','America/New_York')
                with self.assertRaisesRegex(ValueError,code):
                    self.save(rt,data)
            data=timed('2027-11-07T01:30','2027-11-07T01:15','America/New_York')
            data['placement']['start']['fold']=0
            data['placement']['end']['fold']=1
            self.save(rt,data)
            self.assertEqual(len(self.changes),1)

    def test_preserve_hidden_fields_and_reminder_identity(self):
        with self.runtime() as rt:
            key=self.save(rt,timed())['eventId']
            old=rt.repo.get_event(key)
            block=old.timing['blocks'][0]['blockId']
            rule=dict(mode='zoned',anchor='block',blockId=block,minutes=0)
            enriched=replace(old,fields={**old.fields,'notes':'private'},rule=rule)
            rt.apply({key:enriched},cursor=rt.request('subscribe',{})['cursor'],operation='rule')
            self.save(rt,timed('2027-01-01T23:45'),'move',key)
            self.assertEqual(rt.repo.get_event(key).fields['notes'],'private')
            self.assertEqual(rt.repo.get_event(key).rule,rule)
            self.assertIn(key,rt.plans)
            with self.assertRaisesRegex(ValueError,'missing_reminder_anchor'):
                self.save(rt,{**timed(),'placement':dict(kind='date',startDate='2027-01-01',endDate='2027-01-01')},'drop',key)
            self.assertIsNone(rt.repo.receipt('drop'))
