"""Schema 2 event transactions on disposable siblings of a verified candidate."""
from contextlib import closing
from dataclasses import asdict, replace
from datetime import date
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from calendar_core import Event, EventCategory, RoutineItem, Store, MutationUncertainError
from desktop_calendar.time_contract import decode_timing
from desktop_calendar.storage.calendar_repository import RepositoryConflictError
from desktop_calendar.storage.calendar_storage_lifecycle import StorageLifecycle, LifecycleError
from desktop_calendar.storage.time_conversion import convert, preview
from desktop_calendar.storage.time_records import Aggregate, COMMON, Context
from desktop_calendar.storage.time_repository import TimeRepository
from tools.te2.schema_probe import GOLD, snapshot


def moment(clock):
    return dict(local=clock,zone='Asia/Shanghai')


def native(key='task'):
    fields = asdict(Event(key,'draft','2027-01-01T12:00',created_at='2026-12-01T12:00:00'))
    blocks = [dict(blockId='a',start=moment('2027-01-01T23:30'),end=moment('2027-01-02T00:15')),
              dict(blockId='b',start=moment('2027-01-02T11:10'),end=moment('2027-01-02T12:10'),busy=False)]
    timing = dict(contract=2,anchor=None,estimateMinutes=105,blocks=blocks,
                  deadline=dict(mode='fixed',date='2027-01-03',time='17:45',zone='Asia/Shanghai'))
    return Aggregate({k:fields[k] for k in COMMON},timing,dict(mode='off'))


class RepositoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = cls.enterClassContext(tempfile.TemporaryDirectory())
        source = StorageLifecycle(Path(tmp)/'source',isolated=True)
        cls.gold = json.loads(GOLD.read_text(encoding='utf8'))
        with source.lease() as lease:
            state = source._initialize_desktop()
            store = Store(source.update_source()[0])
            try:
                events = [Event(id=k,title=k,created_at='2026-01-01T00:00:00',**v['source'])
                          for k,v in cls.gold.items()]
                store._commit_fields(events=events,notified={'work:old'},operation_id='legacy',
                                     categories=[EventCategory('lab','Lab')],
                                     routines=[RoutineItem('h','Read',created_on='2026-12-01')])
                store.set_date_status(date(2026,12,21),'leave')
                store.set_date_status(date(2026,12,22),'holiday')
                store.repository.commit_memo('memoCreate',dict(operation='b'*32,content='private',
                                             epoch=state['epoch'],expectedRevision=0))
            finally:
                store.repository.close()
            cls.old_epoch = state['epoch']
            cls.seed = convert(source,lease,approved_source=preview(source,lease)).path

    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.manager = StorageLifecycle(Path(tmp)/'working',isolated=True)
        self.lease = self.enterContext(self.manager.lease())
        self.path = self.manager.root/'repository-v2.sqlite3'
        with closing(sqlite3.connect(self.seed.as_uri()+'?mode=ro',uri=True)) as src, closing(sqlite3.connect(self.path)) as db:
            src.backup(db)
        self.repo = self.open()
        self.start = self.repo.revision()

    def open(self, caller='desktop', epoch='c'*32):
        repo = TimeRepository(self.manager,self.lease,epoch=epoch,caller=caller)
        self.addCleanup(repo.close)
        return repo

    def state(self):
        with closing(sqlite3.connect(self.path)) as db:
            return snapshot(db)

    def put(self, changes, op='add', **kw):
        return self.repo.apply_changes(changes,operation_id=op,expected_revision=self.repo.revision(),**kw)

    def step(self, action, target, op):
        return getattr(self.repo,action)(operation_id=op,expected_revision=self.repo.revision(),
                                         expected_operation=target)

    def test_history_single_commit_and_sibling_stability(self):
        requested = native()
        result = self.put({'task':requested})
        self.assertEqual(result.revision.generation,self.start.generation+1)
        requested.fields['title'] = 'caller mutation'
        original = self.repo.get_event('task')
        self.assertEqual(original.fields['title'],'draft')
        self.assertEqual(self.open().get_event('task'),original)
        item = self.repo.get_event('task')
        item.timing['blocks'][0]['start'] = moment('2027-01-01T23:00')
        item.fields['done'] = True
        with closing(sqlite3.connect(self.path)) as db:
            sibling = db.execute("SELECT rowid,* FROM time_blocks WHERE block_id='b'").fetchone()
        self.put({'task':item},'edit')
        self.assertEqual(self.repo.get_event('task'),item)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(sibling,db.execute("SELECT rowid,* FROM time_blocks WHERE block_id='b'").fetchone())
        self.step('undo','edit','undo1')
        self.assertEqual(self.repo.get_event('task'),original)
        self.step('redo','edit','redo1')
        self.assertEqual(self.repo.get_event('task'),item)
        self.assertEqual(self.repo.revision().generation,self.start.generation+4)
        for key in ('add','edit','undo1','redo1'):
            proof = self.repo.receipt(key)
            self.assertEqual(json.loads(proof['affected_ids']),{'events':['task']})
            self.assertNotIn('draft',str(proof))

    def test_old_rows_and_explicit_conversion(self):
        self.assertEqual(len(self.repo.list_events()),10)
        for item in self.repo.list_events():
            self.assertIsNone(item.timing)
            for k,v in self.gold[item.fields['id']]['source'].items():
                self.assertEqual(item.fields[k],v)
        old = self.repo.get_event('work')
        renamed = replace(old,fields=dict(old.fields,title='renamed'))
        self.put({'work':renamed})
        new = native('work')
        new.fields['created_at'] = old.fields['created_at']
        with self.assertRaisesRegex(ValueError,'explicit_conversion_required'):
            self.put({'work':new},'convert')
        self.put({'work':new},'convert',convert_ids=['work'])
        with self.assertRaisesRegex(ValueError,'native_downgrade'):
            self.put({'work':old},'unsafe')
        self.step('undo','convert','revert')
        self.assertEqual(self.repo.get_event('work'),renamed)
        self.step('redo','convert','again')
        self.assertIsNotNone(self.repo.get_event('work').timing)
        self.assertEqual(self.state()['reminder_delivery_state'],self.initial()['reminder_delivery_state'])
        self.assertIn(self.initial()['operation_receipts'][0],self.state()['operation_receipts'])

    def initial(self):
        with closing(sqlite3.connect(self.seed.as_uri()+'?mode=ro',uri=True)) as db:
            return snapshot(db)

    def test_multi_event_delete_reorder_and_new_branch(self):
        self.put({'task':native(),'two':native('two')})
        first = self.repo.list_events()
        changed = self.repo.get_event('task')
        changed.timing['blocks'].reverse()
        self.put({'two':None,'task':changed},'batch')
        self.assertIsNone(self.repo.get_event('two'))
        self.assertEqual(self.repo.get_event('task'),changed)
        self.step('undo','batch','u')
        self.assertEqual(self.repo.list_events(),first)
        self.step('undo','add','u2')
        self.assertEqual(len(self.repo.list_events()),10)
        self.step('redo','add','r')
        self.put({'two':None},'delete')
        with self.assertRaises(RepositoryConflictError):
            self.step('redo','batch','r2')

    def test_replay_never_republishes(self):
        self.put({'task':native()})
        self.step('undo','add','u')
        before = self.state()
        got = self.repo.apply_changes({'task':native()},operation_id='add',expected_revision=self.start)
        self.assertTrue(got.replayed)
        self.assertLess(got.revision.generation,self.repo.revision().generation)
        self.assertIsNone(self.repo.get_event('task'))
        self.assertEqual(before,self.state())
        with self.assertRaises(RepositoryConflictError):
            self.repo.apply_changes({'other':native('other')},operation_id='add',expected_revision=self.start)
        self.step('redo','add','r')

    def test_noop_and_receipt_ownership(self):
        old = self.repo.get_event('work')
        result = self.put({'work':old})
        self.assertFalse(result.changed)
        self.assertEqual(self.repo.revision(),self.start)
        self.assertTrue(self.put({'work':old}).replayed)
        self.assertIsNone(self.repo.receipt('legacy'))
        with self.assertRaises(RepositoryConflictError):
            self.put({'task':native()},'legacy')
        for other in (self.open(caller='other'),self.open(epoch='d'*32)):
            self.assertIsNone(other.receipt('add'))
            with self.assertRaises(RepositoryConflictError):
                other.apply_changes({'work':old},expected_revision=other.revision(),operation_id='add')

    def test_revision_history_and_session(self):
        other = self.open()
        token = other.revision()
        self.put({'task':native()})
        with self.assertRaises(RepositoryConflictError):
            other.apply_changes({'task':None},expected_revision=token,operation_id='stale')
        other.apply_changes({'task':None},expected_revision=other.revision(),operation_id='external')
        with self.assertRaises(RepositoryConflictError):
            self.step('undo','add','u')
        with self.assertRaises(RepositoryConflictError):
            other.apply_changes({'task':native()},expected_revision=self.repo.revision(),operation_id='wrong')
        with self.assertRaises(ValueError):
            self.open(epoch=self.old_epoch)
        self.repo.close()
        with self.assertRaises(RuntimeError):
            self.repo.list_events()

    def test_lost_commit_response(self):
        def lost(db):
            db.commit()
            raise OSError('lost')
        with patch.object(self.repo,'_commit',lost):
            self.assertTrue(self.put({'task':native()}).changed)
        self.step('undo','add','u')
        with patch.object(self.repo,'_commit',lost),patch.object(self.repo,'receipt',return_value=None):
            with self.assertRaises(MutationUncertainError):
                self.step('redo','add','r')
        self.assertIsNotNone(self.repo.receipt('r'))
        with self.assertRaises(MutationUncertainError):
            self.put({'task':None},'retry')
        self.assertIsNotNone(self.open().get_event('task'))

    def test_failure_atomicity(self):
        original = Context.write
        def fail(ctx,*args):
            original(ctx,*args)
            raise OSError('mid-write')
        initial = self.state()
        for fault in (patch.object(Context,'write',fail),
                      patch.object(Context,'write_rules',side_effect=OSError('rules')),
                      patch.object(self.repo,'_commit',side_effect=OSError('commit'))):
            with fault, self.assertRaises(OSError):
                self.put({'task':native(),'two':native('two')})
            self.assertEqual(initial,self.state())
        self.put({'task':native()})
        with patch.object(self.repo,'_commit',side_effect=OSError), self.assertRaises(OSError):
            self.step('undo','add','u')
        self.step('undo','add','u')
        self.assertIsNone(self.repo.get_event('task'))

    def test_strict_and_corrupt_rows(self):
        for field,value in [('done',1),('category_id','absent')]:
            item = native()
            item.fields[field] = value
            with self.assertRaises(ValueError):
                self.put({'task':item})
        item = native()
        item.timing['blocks'][1]['blockId']='a'
        with self.assertRaises(ValueError):
            self.put({'task':item})
        self.put({'task':native()})
        with closing(sqlite3.connect(self.path)) as db:
            db.execute('UPDATE time_blocks SET start_utc=start_utc-60')
            db.commit()
        with self.assertRaisesRegex(ValueError,'instant_mismatch'):
            self.repo.get_event('task')
        with self.assertRaisesRegex(ValueError,'instant_mismatch'):
            self.open()

    def test_lease_required(self):
        self.lease.__exit__(None,None,None)
        with self.assertRaises(LifecycleError):
            self.put({'task':native()})

    def test_linked_end_snapshot_and_privacy(self):
        item = native()
        item.timing.update(anchor=dict(kind='date',startDate='2026-12-18',workdayCount=3),
                           deadline=dict(mode='linked_end',time='18:00',zone='Asia/Shanghai'))
        self.put({'task':item})
        current = self.repo.read_calendar_snapshot()
        self.assertEqual(current['revision'],self.repo.revision())
        self.assertEqual(current['categories'][0].id,'lab')
        self.assertEqual(current['routines'][0].id,'h')
        self.assertNotIn('private',repr(current))
        with closing(sqlite3.connect(self.path)) as db:
            decoded = decode_timing(self.repo.get_event('task').timing,is_workday=Context(db).is_workday)
            self.assertEqual(decoded.deadline_date,date(2026,12,24))
        item.timing['deadline']['date']='2026-12-23'
        with self.assertRaises(ValueError):
            self.put({'task':item},'stale')
        self.assertEqual(current,self.repo.read_calendar_snapshot())

    def test_rule_undo_preserves_delivery_and_memo_receipts(self):
        old = self.repo.get_event('work')
        new = replace(old,rule={'mode':'relative','minutes':45})
        self.put({'work':new})
        self.assertEqual(self.open().get_event('work'),new)
        self.step('undo','add','u')
        self.assertEqual(self.open().get_event('work'),old)
        self.step('redo','add','r')
        self.assertEqual(self.open().get_event('work'),new)
        changed = self.state()
        before = self.initial()
        self.assertEqual(changed['reminder_delivery_state'],before['reminder_delivery_state'])
        for row in before['preferences']:
            if row[2]!='native_reminders':
                self.assertIn(row,changed['preferences'])

    def test_single_block_dml_and_order(self):
        self.put({'task':native()})
        item = self.repo.get_event('task')
        item.timing['blocks'][0]['start']=moment('2027-01-01T23:01')
        queries = []
        connect = sqlite3.connect
        def trace(*args,**kw):
            db = connect(*args,**kw)
            db.set_trace_callback(queries.append)
            return db
        with patch.object(sqlite3,'connect',trace):
            self.put({'task':item},'move')
        writes = [q for q in queries if q.startswith(('INSERT INTO time_blocks','DELETE FROM time_blocks'))]
        self.assertEqual(len(writes),2)
        self.assertTrue(all("'a'" in q and "'b'" not in q for q in writes))
        self.assertTrue(all('calendar_id=' in q for q in queries if 'FROM time_blocks' in q))

    def test_history_replay_and_target_guard(self):
        self.put({'task':native()})
        base = self.repo.revision()
        with self.assertRaises(RepositoryConflictError):
            self.step('undo','not-the-top','u')
        self.step('undo','add','u')
        self.step('redo','add','r')
        self.assertTrue(self.repo.undo(expected_operation='add',expected_revision=base,operation_id='u').replayed)
        self.assertIsNotNone(self.repo.get_event('task'))
        self.step('undo','add','u2')
        self.assertIsNone(self.repo.get_event('task'))

    def test_late_database_failure_and_busy_writer(self):
        initial = self.state()
        with closing(sqlite3.connect(self.path)) as db:
            db.execute('BEGIN IMMEDIATE')
            with self.assertRaises(sqlite3.OperationalError):
                self.put({'task':native()})
        self.assertEqual(initial,self.state())
        with patch.object(self.repo,'_commit',side_effect=sqlite3.OperationalError('full')):
            with self.assertRaises(sqlite3.OperationalError):
                self.put({'task':native()})
        self.assertEqual(initial,self.state())

    def test_unsupported_series_refused(self):
        self.put({'task':native()})
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("INSERT INTO time_series SELECT calendar_id,'series',id,2,1,'{}' FROM events WHERE id='task'")
            db.commit()
        with self.assertRaisesRegex(ValueError,'series_codec_required'):
            self.put({'task':None},'del')
        self.assertTrue(self.state()['time_series'])
