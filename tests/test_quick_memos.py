"""Bounded, private memo document in a synthetic SQLite v1 profile."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from desktop_calendar import quick_memos as memos
from desktop_calendar.bridge_runtime import BridgeRuntime
from desktop_calendar.storage.calendar_migration_validation import validate_source
from desktop_calendar.storage.calendar_storage_lifecycle import LifecycleError, digest, empty_calendar, inspect_database
from test_calendar_runtime import EphemeralProtection
from test_calendar_chat import ScriptedProvider, tool


class MemoTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.changes = []
        self.provider = ScriptedProvider([])
        self.r = BridgeRuntime(self.root/'profile', self.changes.append, provider=self.provider,
                               protector=EphemeralProtection())
        self.addCleanup(self.r.stop)
        self.repo = self.r._store.repository
        state = self.r.request('memoState', {})
        self.base = dict(session=state['session'], epoch=state['epoch'])
        self.create = dict(self.base, expectedRevision=0, operation=uuid4().hex, content='private-🔐')

    def evidence(self):
        with closing(sqlite3.connect(self.repo.path)) as db:
            return [db.execute('SELECT * FROM '+table).fetchall()
                    for table in ('calendars', 'operation_receipts', 'reminder_delivery_state')]

    def test_calendar_cursor_settings_and_pending_stay_valid(self):
        r = self.r
        day = '2026-12-02'
        r.request('renderMonth', dict(date=day, page='0'))
        cursor = r.cursor()
        before = self.evidence()
        version = r.request('settingsState', {})['version']
        r.request('memoCreate', self.create)
        self.assertEqual(before, self.evidence())
        self.assertEqual(cursor, r.cursor())
        self.assertFalse(self.changes)
        self.assertEqual(version, r.request('settingsState', {})['version'])
        self.assertNotIn('private-', str(r.request('settingsState', {})))
        item = r.request('create', dict(cursor=cursor, operation='calendar-test', date=day, title='实验记录'))['ids'][0]
        sid = r.service.new_session()['session_id']
        self.provider.replies = [tool('query_events', {'keyword':'实验记录'})]
        r.service.send_message(sid, '查询实验记录', 'query-experiment')
        self.provider.replies = [tool('preview_delete', {'event_id':item})]
        pending = r.service.send_message(sid, '删除刚才那个实验记录', 'delete-experiment')['pending_operation']
        before = self.evidence()
        r.request('memoCreate', dict(self.create, operation=uuid4().hex, expectedRevision=1))
        self.assertEqual(before, self.evidence())
        self.assertEqual(len(self.changes), 1)
        r.service.confirm_operation(sid, pending['operation_id'], revision=pending['revision'])
        self.assertFalse(r.request('day', dict(date=day))['items'])

    def test_full_save_import_guard_and_reserved_key(self):
        self.r.request('memoCreate', self.create)
        original = self.repo.read_memos()
        store = self.r._store
        self.assertFalse(empty_calendar(store))
        self.r.executor(lambda: store.save_preferences({'theme':'slate'}))
        self.r.executor(store.save)
        self.assertEqual(original, self.repo.read_memos())
        self.assertNotIn(memos.KEY, self.repo.read_preferences())
        with self.assertRaisesRegex(ValueError, 'reserved_preference'):
            self.repo.write_preferences({memos.KEY: {}})
        with self.assertRaisesRegex(ValueError, 'reserved_preference'):
            self.repo.write_reminder_preference(memos.KEY, {})
        with closing(self.repo._connect()) as db:
            raw = self.repo._document(db)
        source = self.root/'legacy.json'
        source.write_text(json.dumps(raw), encoding='utf8')
        self.assertFalse(validate_source(source).valid)
        del raw['settings'][memos.KEY]
        source.write_text(json.dumps(raw), encoding='utf8')
        self.assertTrue(validate_source(source).valid)
        self.assertEqual(original, self.repo.read_memos())
        manager = self.r.storage_session.manager
        self.r.stop()
        with self.assertRaisesRegex(LifecycleError, 'json_import_requires_empty_sqlite'):
            manager.import_legacy_json(source, authorize_import=True, expected_source_hash=digest(source))

    def test_fences_receipts_and_bounded_replay(self):
        call = self.r.request
        first = call('memoCreate', self.create)
        for field, value, error in [('epoch', uuid4().hex, 'stale_session'), ('session', uuid4().hex, 'stale_session'),
                                    ('operation', uuid4().hex, 'memo_conflict'), ('content', 'other', 'operation_conflict')]:
            with self.assertRaisesRegex(ValueError, error):
                call('memoCreate', {**self.create, field:value})
        for rev in range(1, 34):
            call('memoUpdate', dict(self.base, operation=uuid4().hex, expectedRevision=rev,
                                    id=first['id'], content=str(rev)))
            if rev == 1:
                self.assertEqual(call('memoCreate', self.create),
                                 dict(first, replayed=True, revision=2))
        self.assertIsNone(call('memoReceipt', dict(self.base, operation=self.create['operation']))['id'])
        with self.assertRaisesRegex(ValueError, 'memo_conflict'):
            call('memoCreate', self.create)
        call('memoDelete', dict(self.base, operation=uuid4().hex, expectedRevision=34, id=first['id']))
        self.assertEqual(call('memoState', {})['items'], [])
        self.assertEqual(len(self.repo.read_memos()['recent_operations']), 32)

    def test_failed_commit_and_lost_ack(self):
        def lost(db):
            db.commit()
            raise OSError('never expose')
        with patch.object(self.repo, '_commit', side_effect=sqlite3.OperationalError('never expose')):
            with self.assertRaisesRegex(ValueError, '^memo_storage_error$'):
                self.r.request('memoCreate', self.create)
        self.assertEqual(self.repo.read_memos()['revision'], 0)
        with patch.object(self.repo, '_commit', side_effect=lost):
            self.assertEqual(self.r.request('memoCreate', self.create)['revision'], 1)
            op = uuid4().hex
            with patch.object(self.repo, 'read_memos', side_effect=OSError()), self.assertRaisesRegex(
                    ValueError, 'execution_uncertain'):
                self.r.request('memoCreate', dict(self.create, operation=op, expectedRevision=1))
        self.assertEqual(self.r.request('memoReceipt', dict(self.base, operation=op))['committedRevision'], 2)
        self.assertEqual(len(self.repo.read_memos()['items']), 2)

    def test_bad_document_is_not_empty_or_overwritten(self):
        self.r.request('memoCreate', self.create)
        with closing(self.repo._connect()) as db:
            db.execute("UPDATE preferences SET value_json='{}' WHERE key=?", (memos.KEY,))
        for action in (lambda: empty_calendar(self.r._store), lambda: self.r.request('memoCreate', self.create),
                       lambda: self.r.request('memoState', {})):
            with self.assertRaisesRegex(ValueError, 'memo_invalid_document'):
                action()
        with self.assertRaisesRegex(LifecycleError, 'memo_invalid_document'):
            inspect_database(self.repo.path, validate_memos=True)
        self.r.executor(self.r._store.save)
        with self.assertRaisesRegex(ValueError, 'memo_invalid_document'):
            self.repo.read_memos()

    def test_limits_and_exact_contract(self):
        for change in ({'content':' '}, {'content':'a'*2001}, {'expectedRevision':False},
                       {'id':'x'}, {'content':'\ud800'}, {'operation':'bad'}):
            with self.assertRaisesRegex(ValueError, 'memo_invalid'):
                self.r.request('memoCreate', {**self.create, **change})
        with patch.object(memos, 'MAX_BYTES', 9000):
            with self.assertRaisesRegex(ValueError, 'memo_limit'):
                self.r.request('memoCreate', dict(self.create, content='🥝'*2000))
        self.assertEqual(self.repo.read_memos()['revision'], 0)
        self.r.request('memoCreate', dict(self.create, content='🥝'*2000))

    def test_restart_can_lookup_but_cannot_replay_old_session(self):
        self.r.request('memoCreate', self.create)
        self.r.stop()
        runtime = BridgeRuntime(self.root/'profile', self.changes.append, provider=self.provider,
                                protector=EphemeralProtection())
        self.addCleanup(runtime.stop)
        state = runtime.request('memoState', {})
        self.assertNotEqual(state['session'], self.base['session'])
        op = self.create['operation']
        rec = runtime.request('memoReceipt', dict(self.base, session=state['session'], operation=op))
        self.assertEqual(rec['id'], state['items'][0]['id'])
        with self.assertRaisesRegex(ValueError, 'memo_stale_session'):
            runtime.request('memoCreate', self.create)
