import json
import io
import importlib.util
import sqlite3
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from calendar_core import Store, Event
from desktop_calendar.bridge_runtime import BridgeRuntime
from desktop_calendar.reminders.time_plans import native_trigger
from desktop_calendar.reminders.reminder_engine import _plan_for_event, normalize_config
from desktop_calendar.storage.calendar_storage_lifecycle import StorageLifecycle
from desktop_calendar.storage.calendar_storage_lifecycle import digest
from desktop_calendar.time_contract import decode_timing
from desktop_calendar.time_runtime import TimeRuntime
from desktop_calendar.time_service import Item
from desktop_storage_startup import StartupOptions
from test_time_repository import native
from test_calendar_runtime import EphemeralProtection
from test_calendar_chat import ScriptedProvider


def query(runtime, first='2027-01-01', stop='2027-01-04', **kw):
    cursor = runtime.request('subscribe', {})['cursor']
    params = dict(fromDate=first, toDateExclusive=stop, zone='Asia/Shanghai', working=[], cursor=cursor)
    return runtime.request('timeRange', {**params, **kw})


def alarm():
    return replace(native(), rule=dict(mode='zoned', anchor='block', blockId='a', minutes=0))


class RuntimeTests(unittest.TestCase):
    def test_conversion_alias_excludes_sibling_blocks(self):
        from desktop_calendar.reminders.time_plans import plan
        timing = decode_timing(native().timing)
        a = timing.blocks[0]
        item = Item('task',replace(timing,blocks=(a,replace(a,block_id='b'))))
        links = {'task':{'2026-12-30T00:00:00+00:00':['a'*64,'task:reminder:2026-12-30T08:00']}}
        def trigger(block):
            rule = dict(mode='zoned',anchor='block',blockId=block,minutes=0)
            snap = dict(config=dict(enabled=True,events={'task':rule}), ledger=dict(legacyTriggers=links))
            return plan(item,None,None,snap,'Asia/Shanghai')
        self.assertNotEqual(trigger('a').key,trigger('b').key)

    def test_leave_preserves_legacy_reminders_across_upgrade_and_restart(self):
        from datetime import date
        from calendar_mutation_service import CalendarMutationService
        from event_commands import EventCommandHistory
        manager = StorageLifecycle(self.root, isolated=True)
        with manager.lease():
            store = Store(manager.update_source()[0])
            with closing(store.repository):
                event = Event('work', 'Synthetic', '2026-12-21T10:00', duration_days=2,
                              skip_non_working_days=True, reminder=60)
                marker = 'work:reminder:2026-12-21T09:00'
                store._commit_fields(events=[event], notified={marker}, operation_id='work-seed')
                service = CalendarMutationService(EventCommandHistory(store))
                self.assertFalse(service.set_date_status(date(2026,12,28), 'leave').event_ids)
                self.assertIn(marker, store.notified)
                for status in ('leave', 'holiday'):
                    service.set_date_status(date(2026,12,21), status)
                    plan = _plan_for_event(store, event, normalize_config(dict(enabled=True)))
                    self.assertEqual(plan.when, datetime(2026,12,22,9))
                    self.assertNotIn('work:reminder:2026-12-22T09:00', store.notified)
                    service.set_date_status(date(2026,12,21), 'normal')
                    self.assertIn(marker, store.notified)
        for _ in range(2):
            with self.runtime() as rt:
                self.assertIn(marker, rt.snapshot['notified'])
                self.assertFalse(rt.reminder_tick(datetime(2026,12,21,1,1,tzinfo=timezone.utc)))
                self.assertFalse(self.sent)

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))/'test'
        manager = StorageLifecycle(self.root, isolated=True)
        with manager.lease():
            old = manager._initialize_desktop()
            store = Store(self.root/old['database'])
            with closing(store.repository):
                event = Event('old','Legacy','2027-01-01T09:00',notes='secret',duration_days=2,end_as_ddl=True)
                config = dict(enabled=True)
                store._commit_fields(events=[event],operation_id='seed')
                store.repository.write_reminder_preference('native_reminders',config)
                self.legacy = _plan_for_event(store,event,normalize_config(config))
        self.changes = []
        self.sent = []
        self.now = datetime(2027,1,1,15,30,tzinfo=timezone.utc)

    def runtime(self, submit=None):
        return TimeRuntime.open(StartupOptions(self.root),lambda source:True,zone='Asia/Shanghai',
                                notify=self.changes.append,submit=submit or (lambda t:self.sent.append(t) or True))

    def add(self, rt, item=None):
        cursor = rt.request('subscribe',{})['cursor']
        return rt.apply({'task':item or alarm()},cursor=cursor,operation='add')['cursor']

    def convert(self, rt):
        from desktop_calendar.storage.time_records import Aggregate, COMMON
        old = rt.records['old']
        timing = dict(contract=2, anchor=dict(kind='date', startDate='2027-01-01', endDate='2027-01-02'),
                      blocks=[], estimateMinutes=None,
                      deadline=dict(mode='linked_end', time='09:00', zone='Asia/Shanghai'))
        item = Aggregate({k:old.fields[k] for k in COMMON}, timing,
                         dict(mode='zoned', anchor='deadline', minutes=60))
        return rt.repo.apply_changes({'old':item}, expected_revision=rt.snapshot['revision'],
                                     operation_id='convert', convert_ids=['old'])

    def check_conversion(self, accepted):
        with self.runtime(lambda t:self.sent.append(t) or accepted) as rt:
            first = rt.plans['old']
            rt.reminder_tick(first.instant)
            self.convert(rt)
        with self.runtime() as rt:
            self.assertEqual(rt.plans['old'].key, first.key)
            self.assertEqual(rt.snapshot['ledger']['deliveries'][first.key]['status'],
                             'accepted' if accepted else 'unknown')
            self.assertEqual(rt.reminder_tick(first.instant), ())
            self.assertEqual(len(self.sent), 1)

    def test_conversion_accepted(self):
        self.check_conversion(True)

    def test_conversion_unknown(self):
        self.check_conversion(False)

    def check_reconversion(self, accepted, first_point=False, second_point=False):
        from dataclasses import asdict
        from desktop_calendar.storage.time_records import Aggregate
        def save(rt, op, hour, point):
            cursor = rt.request('subscribe', {})['cursor']
            data = rt.request('timeEditorRead', dict(cursor=cursor, eventId='work'))['draft']
            def at(h):
                return dict(local=f'2027-01-01T{h}:00', zone='Asia/Shanghai')
            data['placement'] = dict(kind='timed', start=at(hour), end=at(14), availability='busy')
            if point:
                data['placement'] = dict(kind='point', at=at(hour))
            rt.request('timeEditorSave', dict(cursor=cursor, eventId='work', operation=op,
                                              draft=data, convertLegacy=True))
            return rt.plans['work']

        with self.runtime(lambda t:self.sent.append(t) or accepted) as rt:
            event = Event('work','Synthetic','2027-01-01T10:00',reminder=60)
            rt.apply({'work':Aggregate(asdict(event),None)}, operation='seed-work',
                     cursor=rt.request('subscribe', {})['cursor'])
            original = rt.plans['work']
            first = save(rt, 'convert-a', 11, first_point)
            self.assertEqual(rt.reminder_tick(first.instant), (first.key,))
            for method, op in [('timeUndo','back'),('timeRedo','forward'),('timeUndo','back-again')]:
                rt.request(method,dict(cursor=rt.request('subscribe', {})['cursor'],
                                       target='convert-a',operation=op))
                # First Undo restores the still-unclaimed 09:00 reminder,
                # a separate trigger inside the 24-hour catch-up window.
                self.assertEqual(rt.reminder_tick(first.instant), (original.key,) if op=='back' else ())
            second = save(rt, 'convert-b', 11, second_point)
            self.assertNotEqual(first.block_id, second.block_id)
            self.assertEqual(first.key, second.key)
            self.assertFalse(rt.reminder_tick(first.instant))
        with self.runtime() as rt:
            self.assertFalse(rt.reminder_tick(first.instant))
            self.assertEqual([t.key for t in self.sent], [first.key, original.key])
            self.assertEqual(rt.snapshot['ledger']['deliveries'][first.key]['status'],
                             'accepted' if accepted else 'unknown')
            rt.request('timeEditorSave', dict(cursor=rt.request('subscribe', {})['cursor'],
                eventId='work', operation='move', draft=dict(title='Synthetic', priority='general',
                placement=dict(kind='point',at=dict(local='2027-01-01T12:00',zone='Asia/Shanghai'))
                if second_point else dict(kind='timed', availability='busy',
                    start=dict(local='2027-01-01T12:00',zone='Asia/Shanghai'),
                    end=dict(local='2027-01-01T14:00',zone='Asia/Shanghai')),
                deadline=dict(mode='none'), estimateMinutes=None)))
            moved = rt.plans['work']
            self.assertNotEqual(first.key, moved.key)
            self.assertEqual(rt.reminder_tick(moved.instant), (moved.key,))

    def test_point_to_block_accepted(self):
        self.check_reconversion(True, first_point=True)

    def test_point_to_block_unknown(self):
        self.check_reconversion(False, first_point=True)

    def test_block_to_point_accepted(self):
        self.check_reconversion(True, second_point=True)

    def test_block_to_point_unknown(self):
        self.check_reconversion(False, second_point=True)

    def test_preexisting_point_claim(self):
        from desktop_calendar.reminders.time_plans import plan, _native_key
        item = Item('task',decode_timing(native().timing))
        rule = dict(mode='zoned',anchor='block',blockId='a',minutes=0)
        instant = native_trigger(item,rule).instant
        old = _native_key(item,dict(mode='zoned',anchor='start',minutes=0),instant)
        single = replace(item,timing=replace(item.timing,blocks=item.timing.blocks[:1]))
        links = {'task':{'2026-12-20T00:00:00+00:00':['a'*64,'task:reminder:2026-12-20T08:00']}}
        for key in ('handled','deliveries'):
            snap = dict(config=dict(enabled=True,events={'task':rule}),
                        ledger={'legacyTriggers':links,key:{old:{}}})
            self.assertNotEqual(plan(item,None,None,snap,'Asia/Shanghai').key,old)
            self.assertEqual(plan(single,None,None,snap,'Asia/Shanghai').key,old)

    def test_reconversion_accepted(self):
        self.check_reconversion(True)

    def test_reconversion_unknown(self):
        self.check_reconversion(False)

    def test_conversion_rollback_and_history(self):
        with self.runtime() as rt:
            first = rt.plans['old']
            with patch.object(rt.repo, '_commit', side_effect=OSError), self.assertRaises(OSError):
                self.convert(rt)
            self.assertEqual(rt.repo.read_calendar_snapshot(scheduling=True)['ledger'], rt.snapshot['ledger'])
            self.convert(rt)
            cursor = rt.request('subscribe', {})['cursor']
            self.assertEqual(rt.reminder_tick(first.instant), (first.key,))
            for method, target, op in [('timeUndo','convert','undo'), ('timeRedo','convert','redo')]:
                cursor = rt.request(method,dict(cursor=cursor,target=target,operation=op))['cursor']
                self.assertEqual(rt.reminder_tick(first.instant), ())
            self.assertEqual(len(self.sent), 1)

    def test_conversion_handled_and_notified(self):
        with self.runtime() as rt:
            first = rt.plans['old']
            with rt.repo._transaction(write=True) as db:
                rt.repo._write_ledger(db, dict(version=1, handled={first.key:True}))
                db.commit()
            self.convert(rt)
        with self.runtime() as rt:
            self.assertEqual(rt.reminder_tick(first.instant), ())
            self.assertFalse(self.sent)
            from desktop_calendar.time_projection import decode_item
            from desktop_calendar.reminders.time_plans import plan
            item, _ = decode_item(rt.records['old'], rt.policy)
            snap = dict(rt.snapshot, notified={'old:reminder:2027-01-02T08:00'})
            self.assertIsNone(plan(item, None, rt.policy, snap, rt.zone_id))

    def test_mixed_range(self):
        with self.runtime() as rt:
            self.assertEqual(rt.plans['old'].key,self.legacy.key)
            cursor = self.add(rt)
            r = query(rt)
            self.assertEqual(r['cursor'],cursor)
            self.assertNotIn('secret',json.dumps(r))
            self.assertEqual([len(day['slices']) for day in r['days']],[1,2,0])
            self.assertEqual(len(r['busy']),1)
            self.assertEqual(r['days'][1]['deadlines'][0]['eventId'],'old')
            self.assertEqual(r['days'][2]['deadlines'][0]['eventId'],'task')
            self.assertEqual([v['floatingTime'] for v in r['events'] if v['legacy']],['09:00'])
            self.assertEqual(len(self.changes),1)
            self.assertEqual(self.changes[0]['last'],'2027-01-03')
            fixture = json.loads((Path(__file__).parent/'fixtures/te4-time-range.json').read_text('utf8'))
            result = rt.request(fixture['method'],dict(fixture['params'],cursor=cursor))
            self.assertEqual(result,dict(fixture['result'],cursor=cursor))

    def test_patch_history_and_receipt(self):
        with self.runtime() as rt:
            cursor = self.add(rt)
            old = rt.repo.get_event('task')
            patch_args = dict(eventId='task',fields=dict(done=True),cursor=cursor,operation='done')
            result = rt.request('timePatch',patch_args)
            self.assertNotIn('task',rt.plans)
            with self.assertRaisesRegex(ValueError,'stale_cursor'):
                rt.request('timePatch',patch_args)
            proof = rt.request('timeReceipt',dict(operation='done'))
            self.assertEqual(proof['committedRevision'],result['committedRevision'])
            self.assertEqual(old.timing,rt.repo.get_event('task').timing)
            undo = rt.request('timeUndo',dict(target='done',operation='u',cursor=result['cursor']))
            self.assertEqual(old,rt.repo.get_event('task'))
            self.assertIn('task',rt.plans)
            rt.request('timeRedo',dict(target='done',operation='r',cursor=undo['cursor']))
            self.assertEqual(len(self.changes),4)
            self.assertEqual(rt.reminder_tick(self.now),())
        with self.runtime() as rt:
            with self.assertRaisesRegex(ValueError,'stale_cursor'):
                query(rt,cursor=cursor)

    def test_dispatch_once_across_restart(self):
        with self.runtime() as rt:
            self.add(rt)
            key = rt.plans['task'].key
            self.assertEqual(rt.reminder_tick(self.now),(key,))
            self.assertEqual(rt.reminder_tick(self.now),())
        with self.runtime() as rt:
            self.assertEqual(rt.reminder_tick(self.now),())
            self.assertEqual(rt.snapshot['ledger']['deliveries'][key]['status'],'accepted')
        self.assertEqual(len(self.sent),1)

    def test_lost_ack(self):
        def fail(trigger):
            raise OSError('lost')
        with self.runtime(fail) as rt:
            self.add(rt)
            key = rt.plans['task'].key
            with self.assertRaises(OSError):
                rt.reminder_tick(self.now)
        with self.runtime() as rt:
            self.assertEqual(rt.snapshot['ledger']['deliveries'][key]['status'],'unknown')
            self.assertEqual(rt.reminder_tick(self.now),())
            self.assertFalse(self.sent)

    def test_backup_after_delivery_and_restore(self):
        with self.runtime() as rt:
            cur = self.add(rt)
            rt.reminder_tick(self.now)
        manager = StorageLifecycle(self.root,isolated=True)
        path = self.root.parent/'time.dcalbackup'
        manager.backup(path)
        manager.restore(path, authorize_replacement=True, reminder_replay_reviewed=True,
                        expected_backup_hash=digest(path))
        with self.runtime() as rt:
            self.assertNotEqual(rt.repo.revision().epoch,cur['epoch'])
            self.assertIn('task',rt.plans)
            self.assertFalse(rt.reminder_tick(self.now))
            self.assertEqual(len(self.sent),1)

    def test_failed_commit(self):
        with self.runtime() as rt:
            with patch.object(rt.repo,'_commit',side_effect=OSError('disk')):
                with self.assertRaises(OSError):
                    self.add(rt)
            self.assertFalse(self.changes)
            self.assertNotIn('task',rt.plans)
            self.assertIsNone(rt.repo.receipt('add'))

    def test_incremental_title_and_move(self):
        with self.runtime() as rt:
            cur = self.add(rt)
            key = rt.plans['task'].key
            with patch.object(rt.repo,'read_calendar_snapshot',side_effect=AssertionError('full refresh')):
                new = rt.request('timePatch',dict(eventId='task',fields=dict(title='new'),
                                                  cursor=cur,operation='rename'))
                self.assertEqual(key,rt.plans['task'].key)
                item = rt.repo.get_event('task')
                first = item.timing['blocks'][0]
                first['start']['local'] = '2026-12-31T23:30'
                rt.apply({'task':item},cursor=new['cursor'],operation='move')
                self.assertNotEqual(key,rt.plans['task'].key)
                self.assertEqual(self.changes[-1]['first'],'2026-12-31')
                self.assertEqual(self.changes[-1]['last'],'2027-01-03')
                self.assertEqual(query(rt)['days'][0]['slices'][0]['startMinute'],0)

    def test_series_read_only_and_exception_identity(self):
        from desktop_calendar.time_recurrence import Rule, expand
        template = replace(native(),timing=dict(contract=2,anchor=dict(kind='date',date='2027-01-01'),
                            deadline=None,blocks=[],estimateMinutes=None))
        series = Item('task', decode_timing(template.timing))
        first, second, third = next(expand(series,Rule('s','daily',count=3),
                                         '2027-01-01','2027-01-04')).items
        with self.runtime() as rt:
            self.add(rt,template)
            path = rt.repo._path
        with closing(sqlite3.connect(path)) as db:
            db.execute("INSERT INTO time_series SELECT calendar_id,'s',id,2,1,? FROM events WHERE id='task'",
                       (json.dumps(dict(frequency='daily',count=3)),))
            db.execute("INSERT INTO time_exceptions SELECT calendar_id,'s',?,'2027-01-02',1,NULL,NULL,NULL FROM time_series",
                       (second.occurrence_id,))
            db.execute("INSERT INTO time_exceptions SELECT calendar_id,'s',?,'2027-01-03',0,?,'2027-01-01','2027-01-01' FROM time_series",
                       (third.occurrence_id,json.dumps(dict(timing=template.timing,completed=True))))
            db.commit()
        with self.runtime() as rt:
            self.assertTrue(rt.request('subscribe',{})['readOnly'])
            r = query(rt)
            rows = [v for v in r['events'] if v['eventId']=='task']
            self.assertEqual([v['occurrenceId'] for v in rows],[first.occurrence_id,third.occurrence_id])
            self.assertTrue(rows[1]['done'])
            view = rt.request('timeViews', dict(cursor=r['cursor'], date='2027-01-01', mode='compact'))
            entries = [v for v in view['entries'] if v.get('eventId')=='task']
            self.assertEqual({v['occurrenceId'] for v in entries},{first.occurrence_id,third.occurrence_id})
            self.assertEqual(len({v['id'] for v in entries}),2)
            with self.assertRaisesRegex(ValueError,'series_codec_required'):
                self.add(rt)
            self.assertFalse(rt.reminder_tick(self.now))
        with closing(sqlite3.connect(path)) as db:
            db.execute("UPDATE time_exceptions SET occurrence_id='wrong' WHERE cancelled=1")
            db.commit()
        with self.runtime() as rt:
            with self.assertRaisesRegex(ValueError,'wrong_occurrence'):
                query(rt)

    def test_rule_validation(self):
        with self.runtime() as rt:
            with self.assertRaisesRegex(ValueError,'missing_reminder_anchor'):
                self.add(rt,replace(native(),rule=dict(mode='zoned',anchor='block',blockId='z',minutes=0)))
            self.assertFalse(self.changes)
            self.assertIsNone(rt.repo.get_event('task'))

    def test_legacy_bridge(self):
        import os
        from unittest.mock import Mock
        self.enterContext(patch.dict(os.environ,DESKTOP_CALENDAR_BRIEF_ZONE='Asia/Shanghai'))
        rt = BridgeRuntime(self.root,self.changes.append,provider=ScriptedProvider([]),
                           notification_backend=Mock(events=None),
                           protector=EphemeralProtection())
        self.addCleanup(rt.stop)
        r = query(rt)
        self.assertEqual(len(r['events']),1)
        self.assertFalse(r['busy'])
        base = dict(cursor=r['cursor'],zone='Asia/Shanghai',page=0)
        for mode in ('compact','flow','timeline'):
            data = rt.request('timeViews',dict(base,mode=mode,date='2027-01-01'))
            self.assertEqual(data['entries'][0]['eventId'],'old')
        self.assertEqual(rt.request('timeSearch',dict(base,text='secret'))['rows'][0]['eventId'],'old')
        preview = rt.request('briefPreview',dict(slot='morning',payload=json.dumps(
            dict(brief={},private=True,zone='Asia/Shanghai'))))
        self.assertEqual(preview['titles'],[])
        self.assertTrue(preview['private'])
        from desktop_calendar.reminders.notification_model import brief_settings
        with patch('desktop_calendar.reminders.time_summary._wall') as wall:
            at = datetime(2027,1,1,8)
            wall.return_value.instant = at.astimezone()
            from desktop_calendar.reminders.time_brief import to_preview_dict
            brief = rt._call(lambda: to_preview_dict(
                rt._reminders.delivery.time_brief(at,brief_settings({}),'morning',True)))
            self.assertTrue(brief['private'])
            self.assertNotIn('Legacy',str(brief))

    def test_wire_time_owner_control(self):
        path = Path(__file__).resolve().parents[1]/'experiments/windows-shell/backend.py'
        spec = importlib.util.spec_from_file_location('time_backend',path)
        backend = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(backend)
        output = io.BytesIO()
        requests = [('hello',dict(version=1)), ('toolsGrant',dict(
            label='TimeQA',kind='cli',scopes=['events.read'])), ('toolsState',{}), ('shutdown',{})]
        source = io.BytesIO(b''.join((json.dumps(dict(jsonrpc='2.0',id=i,method=m,params=p))+'\n').encode()
                                   for i,(m,p) in enumerate(requests,1)))
        backend.serve(self.root,source,output,time_session=dict(confirm=lambda _:True,zone='Asia/Shanghai'),
                      time_protection=EphemeralProtection())
        rows = [json.loads(row)['result'] for row in output.getvalue().splitlines()]
        self.assertTrue(rows[2]['listening'])
        self.assertEqual(rows[2]['grants'][0]['id'],rows[1]['id'])
        self.assertTrue(rows[3]['stopped'])

    def test_wire_roundtrip(self):
        path = Path(__file__).resolve().parents[1]/'experiments/windows-shell/backend.py'
        spec = importlib.util.spec_from_file_location('time_backend',path)
        backend = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(backend)
        output = io.BytesIO()
        def frames():
            for i, (method, params) in enumerate([
                ('timeRange',{}), ('hello',dict(version=1)), ('subscribe',{}),
                ('timeRange',dict(fromDate='2027-01-01',toDateExclusive='2027-01-03',
                                  zone='Asia/Shanghai',working=[])),
                ('delete',dict(id='old')), ('shutdown',{})],1):
                if i==4:
                    params['cursor'] = json.loads(output.getvalue().splitlines()[-1])['result']['cursor']
                yield (json.dumps(dict(jsonrpc='2.0',id=i,method=method,params=params))+'\n').encode()
        source = unittest.mock.Mock()
        source.readline.side_effect = frames()
        backend.serve(self.root,source,output,time_session=dict(confirm=lambda _:True,zone='Asia/Shanghai'))
        rows = [json.loads(row) for row in output.getvalue().splitlines()]
        self.assertEqual(rows[0]['error']['message'],'handshake_required')
        self.assertEqual(rows[3]['result']['events'][0]['title'],'Legacy')
        self.assertEqual(rows[4]['error']['message'],'unsupported_method')
        self.assertTrue(rows[5]['result']['stopped'])

    def test_unknown_claim_is_durable_before_callback(self):
        with self.runtime() as rt:
            self.add(rt)
            with patch.object(rt.repo,'record_trigger',side_effect=OSError('full')):
                with self.assertRaises(OSError):
                    rt.reminder_tick(self.now)
            self.assertFalse(self.sent)
            held = rt.plans['task'].key
            rt.submit = lambda t: False
            rt.reminder_tick(self.now)
            self.assertEqual(rt.snapshot['ledger']['deliveries'][held]['status'],'unknown')
            with patch.object(rt.repo,'_transaction',side_effect=AssertionError('idle SQL')):
                self.assertEqual(rt.reminder_tick(self.now),())

    def test_undo_redo_never_reissues_delivered_plan(self):
        with self.runtime() as rt:
            cursor = self.add(rt)
            rt.reminder_tick(self.now)
            undo = rt.request('timeUndo',dict(target='add',operation='u',cursor=cursor))
            rt.request('timeRedo',dict(target='add',operation='r',cursor=undo['cursor']))
            self.assertFalse(rt.reminder_tick(self.now))
            self.assertEqual(len(self.sent),1)


class TriggerTests(unittest.TestCase):
    def test_grid_axis_and_anchors_follow_display_zone(self):
        from desktop_calendar.time_projection import project
        template = native()
        for day,stop,hours in [('2027-03-14','2027-03-15',23),('2027-11-07','2027-11-08',25)]:
            value = replace(template,timing=dict(contract=2,estimateMinutes=None,blocks=[],
                anchor=dict(kind='allDay',startDate=day,endDate=day),
                deadline=dict(local=day+'T08:45',zone='UTC')))
            params = dict(cursor={},zone='America/New_York',fromDate=day,toDateExclusive=stop,working=[])
            data = project(dict(events=[value],date_states={}),params,{})
            axis, = data['days']
            self.assertEqual(len(axis['ticks']),hours)
            self.assertEqual(axis['ticks'][2],'03:00' if hours==23 else '01:00')
            self.assertEqual(axis['anchors'],axis['deadlines'])
            self.assertEqual(data['events'][0]['deadline']['clock'],'04:45' if hours==23 else '03:45')

    def test_absolute_and_fold(self):
        item = Item('x',decode_timing(native().timing))
        rule = dict(mode='zoned',anchor='absolute',
                    at=dict(local='2027-11-07T01:30',zone='America/New_York'))
        with self.assertRaisesRegex(ValueError,'ambiguous_time'):
            native_trigger(item,rule)
        a,b = (native_trigger(item,dict(rule,at=dict(rule['at'],fold=f))) for f in (0,1))
        self.assertNotEqual(a.key,b.key)
        self.assertEqual((b.instant-a.instant).total_seconds(),3600)

    def test_elapsed_and_local(self):
        timing = decode_timing(dict(contract=2,anchor=None,estimateMinutes=None,blocks=[],
            deadline=dict(local='2027-03-14T09:00',zone='America/New_York')))
        item = Item('x',timing)
        day = native_trigger(item,dict(mode='zoned',anchor='deadline',days=1))
        hours = native_trigger(item,dict(mode='zoned',anchor='deadline',minutes=1440))
        self.assertEqual((day.instant.hour,hours.instant.hour),(14,13))
        self.assertNotEqual(day.key,hours.key)
