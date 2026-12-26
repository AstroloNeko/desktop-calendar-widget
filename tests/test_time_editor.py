"""Exercise the isolated desktop owner, including durable proof and undo."""
import unittest
from contextlib import closing
from dataclasses import replace

import test_time_runtime as fixture
from desktop_calendar.time_contract import decode_timing


def timed(start='2027-01-01T23:40', end='2027-01-02T00:17', zone='Asia/Shanghai'):
    return dict(title='Test', priority='general', placement=dict(kind='timed', availability='busy',
                start=dict(local=start, zone=zone), end=dict(local=end, zone=zone)),
                deadline=dict(mode='fixed', date='2027-01-02', time='18:05',zone='Asia/Shanghai'),
                estimateMinutes=42)


class EditorTests(unittest.TestCase):
    setUp = fixture.RuntimeTests.setUp
    runtime = fixture.RuntimeTests.runtime

    def save(self, rt, data, op='create', key=None):
        return rt.request('timeEditorSave', dict(eventId=key, operation=op, draft=data,
                          cursor=rt.request('subscribe',{})['cursor']))

    def test_legacy_conversion_and_history(self):
        with self.runtime() as rt:
            old = rt.records['old']
            first = rt.plans['old']
            cursor = rt.request('subscribe', {})['cursor']
            read = rt.request('timeEditorRead', dict(eventId='old', cursor=cursor))
            self.assertTrue(read['legacy'])
            data = dict(read['draft'], title='renamed')
            self.assertEqual(data['deadline']['time'], '09:00')
            cursor = self.save(rt, data, 'rename', 'old')['cursor']
            renamed = replace(old, fields=dict(old.fields, title='renamed'))
            self.assertEqual(rt.records['old'], renamed)
            rt.reminder_tick(first.instant)
            data['estimateMinutes'] = 30
            with self.assertRaisesRegex(ValueError, 'explicit_conversion_required'):
                self.save(rt, data, 'convert', 'old')
            self.assertIsNone(rt.repo.receipt('convert'))
            cursor = rt.request('timeEditorSave', dict(cursor=cursor, eventId='old', draft=data,
                                                       operation='convert', convertLegacy=True))['cursor']
            self.assertEqual(rt.plans['old'].key, first.key)
            self.assertEqual(rt.reminder_tick(first.instant), ())
            self.assertEqual(rt.records['old'].fields['notes'], 'secret')
            self.assertEqual(rt.request('timeEditorRead', dict(cursor=cursor, eventId='old'))['draft'], data)
            cursor = rt.request('timePatch', dict(eventId='old', cursor=cursor, operation='done',
                                                  fields=dict(done=True)))['cursor']
            self.assertNotIn('old', rt.plans)
            with self.assertRaises(ValueError):
                rt.request('timeDelete',dict(eventId='old',cursor=cursor,operation='delete',confirm=False))
            cursor = rt.request('timeDelete',dict(eventId='old',cursor=cursor,operation='delete',confirm=True))['cursor']
            self.assertNotIn('old', rt.records)
            for target in ('delete','done','convert'):
                cursor = rt.request('timeUndo',dict(cursor=cursor,target=target,operation='undo-'+target))['cursor']
            self.assertEqual(rt.records['old'], renamed)
            self.assertEqual(rt.reminder_tick(first.instant), ())
            self.assertEqual(len(self.sent), 1)

    def test_legacy_metadata_survives_editor_conversion_history_and_restart(self):
        manager = fixture.StorageLifecycle(self.root, isolated=True)
        with manager.lease():
            store = fixture.Store(self.root/manager._read()['database'])
            with closing(store.repository):
                category = store.create_category('Synthetic', '#123456')
                original = replace(store.event_by_id('old'), category_id=category.id,
                                   color_mode='inherit', color=category.color, notes='A\nB · 备注')
                store.upsert(original)
                store.upsert(replace(original, id='skip', skip_non_working_days=True))
        with self.runtime() as rt:
            cursor = rt.request('subscribe', {})['cursor']
            before = rt.records['old']
            skipped = rt.records['skip']
            read = rt.request('timeEditorRead', dict(cursor=cursor,eventId='skip'))
            self.assertEqual(read['draft']['placement'],
                             dict(kind='date',startDate=original.due[:10],workdayCount=2))
            self.assertEqual(read['details']['notes'], original.notes)
            self.assertEqual(read['categories'][0]['id'], category.id)
            draft = rt.request('timeEditorRead', dict(cursor=cursor,eventId='old'))['draft']
            draft['estimateMinutes'] = 45
            cursor = rt.request('timeEditorSave',dict(cursor=cursor,eventId='old',draft=draft,
                                convertLegacy=True,operation='convert'))['cursor']
            after = rt.records['old']
            for k in ('id','category_id','color_mode','color','notes','created_at','done'):
                self.assertEqual(after.fields[k],getattr(original,k))
            self.assertIsNotNone(after.timing)
            self.assertIsNotNone(after.rule)
            cursor = rt.request('timeUndo',dict(cursor=cursor,target='convert',operation='undo'))['cursor']
            self.assertEqual(rt.records['old'],before)
            rt.request('timeRedo',dict(cursor=cursor,target='convert',operation='redo'))
            self.assertEqual(rt.records['old'],after)
            self.save(rt,dict(draft,title='renamed'),'rename','old')
        with self.runtime() as reopened:
            self.assertEqual(reopened.records['old'],replace(after,fields=dict(after.fields,title='renamed')))
            self.assertEqual(reopened.records['skip'],skipped)

    def test_legacy_date_to_timed(self):
        from calendar_core import Event
        from dataclasses import asdict
        from desktop_calendar.storage.time_records import Aggregate
        with self.runtime() as rt:
            old = Aggregate(asdict(Event('day','day','2027-01-01T00:00',has_time=False)), None)
            cursor = rt.apply({'day':old}, cursor=rt.request('subscribe',{})['cursor'], operation='day')['cursor']
            first = rt.plans['day']
            with self.assertRaisesRegex(ValueError,'missing_category'):
                rt.request('timePatch', dict(cursor=cursor, eventId='day', operation='bad',
                                              fields=dict(categoryId='missing')))
            data = dict(timed(), priority='general', deadline=dict(mode='none'))
            args = dict(cursor=cursor,eventId='day',draft=data)
            rt.request('timeEditorPreview',args)
            rt.request('timeEditorSave',dict(args,operation='convert',convertLegacy=True))
            self.assertEqual(rt.plans['day'].instant, first.instant)
            self.assertEqual(rt.plans['day'].key, first.key)
            self.assertEqual(rt.records['day'].rule['anchor'],'block')
            with self.assertRaisesRegex(ValueError,'stale_cursor'):
                rt.request('timeEditorSave',dict(args,operation='repeat',convertLegacy=True))

    def test_moved_deadline_gets_one_new_trigger(self):
        with self.runtime() as rt:
            first = rt.plans['old']
            rt.reminder_tick(first.instant)
            cursor = rt.request('subscribe', {})['cursor']
            data = rt.request('timeEditorRead', dict(cursor=cursor,eventId='old'))['draft']
            data['placement']['endDate'] = '2027-01-03'
            rt.request('timeEditorSave', dict(cursor=cursor, eventId='old', draft=data,
                                              operation='move', convertLegacy=True))
            second = rt.plans['old']
            self.assertEqual((second.instant-first.instant).total_seconds(), 86400)
            self.assertNotEqual(second.key, first.key)
            self.assertEqual(rt.reminder_tick(second.instant), (second.key,))
        with self.runtime() as rt:
            self.assertEqual(rt.reminder_tick(second.instant), ())
            self.assertEqual(len(self.sent), 2)

    def test_legacy_override_not_silently_replaced(self):
        with self.runtime() as rt:
            old = replace(rt.records['old'],rule=dict(mode='relative',minutes=30,explicit=True))
            cursor = rt.apply({'old':old},cursor=rt.request('subscribe',{})['cursor'],operation='override')['cursor']
            data = rt.request('timeEditorRead', dict(cursor=cursor,eventId='old'))['draft']
            data['estimateMinutes'] = 60
            with self.assertRaisesRegex(ValueError,'reminder_review_required'):
                rt.request('timeEditorSave', dict(cursor=cursor, eventId='old', draft=data,
                                                  operation='unsafe', convertLegacy=True))
            self.assertEqual(rt.repo.get_event('old'), old)
            self.assertIsNone(rt.repo.receipt('unsafe'))
            self.assertEqual(rt.request('subscribe',{})['cursor'], cursor)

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

    def test_legacy_deadline_clock_and_delivery_identity(self):
        from datetime import datetime
        from calendar_core import Event, Store
        from desktop_calendar.time_projection import DayPolicy, decode_item
        from desktop_calendar.time_service import overdue
        from desktop_calendar.reminders.time_plans import plan
        policy = DayPolicy({})
        policy.event_ends_at = Store.event_ends_at.__get__(policy)
        config = fixture.normalize_config(dict(enabled=True, ddl_days=0, time='09:15'))
        for explicit in (False, True):
            event = Event('legacy','Test','2027-01-01T23:59',has_time=explicit,
                          end_as_ddl=True,duration_days=2,reminder=10)
            item, _ = decode_item(event,policy)
            before = fixture._plan_for_event(policy,event,config)
            after = plan(item,event,policy,dict(config=config,ledger={},notified=[]),'Asia/Shanghai')
            self.assertEqual(after.key,before.key)
            self.assertEqual(before.when.isoformat(), '2027-01-02T'+('23:49:00' if explicit else '09:15:00'))
            now = datetime.fromisoformat('2027-01-02T23:59:30+08:00')
            self.assertTrue(Store.is_event_overdue(policy,event,now.replace(tzinfo=None)))
            self.assertEqual(overdue(item,now,'Asia/Shanghai'), explicit)
            self.assertTrue(overdue(item,datetime.fromisoformat('2027-01-03T00:00+08:00'),'Asia/Shanghai'))

    def test_block_deadline_follows_only_explicit_link(self):
        with self.runtime() as rt:
            data = dict(timed(),priority='urgent',deadline=dict(mode='linked_end',source='blockEnd'))
            key = self.save(rt,data)['eventId']
            data['placement']['end']['local'] = '2027-01-02T00:00'
            self.save(rt,data,'move',key)
            record = rt.repo.get_event(key)
            self.assertEqual(record.fields['event_type'],'urgent')
            t = decode_timing(record.timing)
            self.assertEqual(t.deadline,t.blocks[0].end)
            self.assertEqual(str(t.deadline_date),'2027-01-02')
            data['deadline']['time']='14:00'
            with self.assertRaises(ValueError):
                self.save(rt,data,'forge',key)
            self.assertIsNone(rt.repo.receipt('forge'))
        with self.runtime() as rt:
            self.assertEqual(rt.repo.get_event(key),record)

    def test_point_and_span_marker_are_free(self):
        with self.runtime() as rt:
            at = dict(local='2027-01-01T09:30',zone='Asia/Shanghai')
            data = dict(timed(),placement=dict(kind='point',at=at),deadline=dict(mode='none'))
            key = self.save(rt,data)['eventId']
            self.assertEqual(fixture.query(rt)['days'][0]['points'][0]['at']['clock'],'09:30')
            data.update(placement=dict(kind='date',startDate='2027-01-01',endDate='2027-01-03',startAt=at),
                        deadline=dict(mode='linked_end'))
            self.save(rt,data,'span',key)
            days = fixture.query(rt)['days']
            self.assertEqual(days[0]['points'][0]['eventId'],key)
            self.assertTrue(all(any(r['eventId']==key for r in day['anchors']) for day in days))
            self.assertFalse(any(day['slices'] for day in days))
            self.assertEqual(days[-1]['deadlines'][0]['eventId'],key)
            at['local']='2027-01-02T09:30'
            with self.assertRaisesRegex(ValueError,'invalid_start_marker'):
                self.save(rt,data,'badmarker',key)

    def test_grid_preview_move_overlap_and_history(self):
        from datetime import datetime
        def stamp(clock):
            return int(datetime.fromisoformat('2027-01-02T'+clock+'+08:00').timestamp()*1000)
        with self.runtime() as rt:
            key=self.save(rt,timed())['eventId']
            before=rt.repo.get_event(key)
            other=timed('2027-01-02T10:30','2027-01-02T11:00')
            self.save(rt,dict(other,title='Overlap'),'other')
            cursor=rt.request('subscribe',{})['cursor']
            target=dict(eventId=key,blockId=before.timing['blocks'][0]['blockId'],
                        occurrenceId=None,scope='event')
            args=dict(cursor=cursor,target=target,start=stamp('10:00'),end=stamp('10:37'))
            for bad in (dict(target,blockId='bad'),dict(target,occurrenceId='bad')):
                with self.assertRaises(ValueError):
                    rt.request('timeGridDraft',dict(args,target=bad))
            draft=rt.request('timeGridDraft',args)['draft']
            self.assertEqual(draft['deadline'],timed()['deadline'])
            check=dict(cursor=cursor,eventId=key,draft=draft)
            self.assertEqual(rt.request('timeEditorPreview',check)['conflicts'],['Overlap'])
            adjacent=rt.request('timeGridDraft',dict(args,end=stamp('10:30')))['draft']
            self.assertEqual(rt.request('timeEditorPreview',dict(check,draft=adjacent))['conflicts'],[])
            self.assertEqual(rt.request('subscribe',{})['cursor'],cursor)
            self.assertEqual(rt.repo.get_event(key),before)
            self.assertEqual(len(self.changes),2)
            saved=self.save(rt,draft,'drag',key)
            with self.assertRaisesRegex(ValueError,'stale_cursor'):
                rt.request('timeGridDraft',args)
            after=rt.repo.get_event(key)
            self.assertEqual(after.timing['blocks'][0]['blockId'],target['blockId'])
            undo=rt.request('timeUndo',dict(cursor=saved['cursor'],target='drag',operation='undoDrag'))
            self.assertEqual(rt.repo.get_event(key),before)
            rt.request('timeRedo',dict(cursor=undo['cursor'],target='drag',operation='redoDrag'))
            self.assertEqual(rt.repo.get_event(key),after)

    def test_grid_new_and_dst_fold(self):
        from datetime import datetime
        with self.runtime() as rt:
            data=timed('2027-11-07T00:30','2027-11-07T03:00','America/New_York')
            saved=self.save(rt,data)
            key=saved['eventId']
            target=dict(eventId=key,blockId=rt.repo.get_event(key).timing['blocks'][0]['blockId'],
                        occurrenceId=None,scope='event')
            ms=int(datetime.fromisoformat('2027-11-07T05:30+00:00').timestamp()*1000)
            args=dict(cursor=saved['cursor'],target=target,start=ms,end=ms+3600000)
            draft=rt.request('timeGridDraft',args)['draft']
            self.assertEqual([draft['placement'][side]['fold'] for side in ('start','end')],[0,1])
            new=rt.request('timeGridDraft',dict(args,target=None))['draft']
            self.assertEqual(new['placement']['start']['zone'],'Asia/Shanghai')
            self.assertFalse(new['title'])
            for start in (ms+1,ms+3600000,True):
                with self.assertRaises(ValueError):
                    rt.request('timeGridDraft',dict(args,start=start))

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
