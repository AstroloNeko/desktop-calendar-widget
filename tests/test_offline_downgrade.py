"""Offline fault injection. No system mutex, installed app, real DPAPI or network."""
from contextlib import closing, ExitStack, nullcontext
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from calendar_core import Store, Event
from desktop_calendar.storage import offline_downgrade as recovery
from desktop_calendar.storage import upgrade_snapshot as snapshots
from desktop_calendar.storage.calendar_storage_lifecycle import LifecycleError, StorageLifecycle
from desktop_calendar.storage.sqlite_calendar_repository import SqliteCalendarRepository
from desktop_calendar.assistant.calendar_chat_sessions import ChatJournal
from desktop_calendar.assistant.llm_provider import AIConfiguration
from desktop_storage_startup import StartupOptions, open_desktop_storage
from test_calendar_runtime import EphemeralProtection


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.base = Path(stack.enter_context(TemporaryDirectory()))
        self.root = self.base/'DesktopCalendar'
        self.manager = StorageLifecycle(self.root,isolated=True)
        self.install = self.base/'release'
        self.install.mkdir()
        self.vault = EphemeralProtection()
        for name, value in [('reserve_installation',nullcontext),('UserProtection',lambda:self.vault),
                            ('verify_package',lambda *args:None),('authenticate',lambda *args:None)]:
            stack.enter_context(patch.object(recovery,name,value))
        with self.manager.lease() as lease:
            self.state = self.manager._initialize_desktop()
        self.db = self.root/self.state['database']
        ai = self.root/'ai-assistant'
        cfg = AIConfiguration(ai,self.vault)
        cfg.save(cfg.defaults())
        self.journal = ChatJournal(ai/'sessions.sqlite3', self.vault)
        self.journal.put('operation','x','owner',dict(status='pending'))
        repo = Store(self.db,repository_factory=SqliteCalendarRepository).repository
        try:
            repo.apply_changes({'events':[Event('one','old','2026-12-12T10:00'),Event('two','deleted','2026-12-13T10:00')]})
            with self.manager.lease() as lease:
                self.snapshot = snapshots.create_snapshot(self.manager,lease,'update')
            repo.apply_changes({'events':[Event('one','edited','2026-12-12T10:00'),Event('three','new','2026-12-14T10:00')]})
        finally:
            repo.close()

    def restore(self, **kwargs):
        return recovery.restore(self.manager,self.snapshot.name,None,self.install,confirmed=True,**kwargs)

    def test_external_history_denies_only_automatic_017_handoff(self):
        doc = dict(source=dict(version='0.17.0'),external_history_clear=True)
        recovery._external_guard(self.root,doc,doc)
        for unknown in (False,None,1):
            with self.assertRaisesRegex(LifecycleError,'external_history_rescue_only'):
                recovery._external_guard(self.root,dict(doc,external_history_clear=unknown))
        with self.assertRaises(LifecycleError):
            recovery._external_guard(self.root,doc,{})
        for name in ('retired-operations.dpapi','tools-old.dpapi','integration.dpapi'):
            path = self.root/'ai-assistant'/name
            path.write_bytes(b'synthetic')
            with self.manager.lease() as lease:
                snap = snapshots.create_snapshot(self.manager,lease,'update')
            saved = snapshots.verify_snapshot(snap,self.root)
            self.assertIs(saved['external_history_clear'],False)
            self.assertFalse((snap/'profile'/'ai-assistant'/name).exists())
            with self.assertRaises(LifecycleError):
                recovery._external_guard(self.root,doc)
            path.rename(self.base/name)
            with self.assertRaises(LifecycleError):
                recovery._external_guard(self.root,doc,saved)
        self.assertEqual(self.manager._read(),self.state)

    def titles(self,db):
        with closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as conn:
            return dict(conn.execute('SELECT id,title FROM events'))

    def assert_restored(self,protection):
        state = self.manager._read()
        self.assertEqual(state['state'],'ACTIVE')
        self.assertNotEqual(state['epoch'],self.state['epoch'])
        self.assertEqual(self.titles(self.root/state['database']),{'one':'old','two':'deleted'})
        self.assertEqual(self.titles(protection/'profile'/self.db.name),{'one':'edited','three':'new'})
        self.assertEqual(self.journal.get('operation','x','owner')['status'],'cancelled')
        self.assertEqual(snapshots.verify_snapshot(protection,self.root)['purpose'],'before-downgrade')
        for _ in range(2):
            session = open_desktop_storage(StartupOptions(isolated_directory=self.root))
            self.assertEqual(session.state,state)
            session.close()
        with self.assertRaisesRegex(LifecycleError,'already_restored'):
            self.restore()

    def test_restored_and_protected_are_distinct(self):
        self.assert_restored(self.restore())

    def test_memo_after_snapshot_is_protected_without_false_bridge_receipts(self):
        from desktop_calendar import quick_memos
        repo = Store(self.db, repository_factory=SqliteCalendarRepository).repository
        try:
            repo.commit_memo('memoCreate', dict(session='b'*32, epoch=self.state['epoch'],
                             expectedRevision=0, operation='c'*32, content='only after upgrade'))
        finally:
            repo.close()
        protection = self.restore()
        self.assert_restored(protection)
        with closing(sqlite3.connect(protection/'profile'/self.db.name)) as db:
            raw = db.execute('SELECT value_json FROM preferences WHERE key=?', (quick_memos.KEY,)).fetchone()
            self.assertEqual(quick_memos.decode(raw[0])['items'][0]['content'], 'only after upgrade')
        with closing(sqlite3.connect(self.root/self.manager._read()['database'])) as db:
            self.assertIsNone(db.execute('SELECT 1 FROM preferences WHERE key=?', (quick_memos.KEY,)).fetchone())

    def test_no_mutations_without_verified_current_protection(self):
        for failure in (patch.object(recovery,'create_snapshot',side_effect=OSError('full')),
                        patch.object(recovery,'verify_package',side_effect=LifecycleError('wrong package')),
                        patch.object(recovery,'UserProtection',return_value=EphemeralProtection()),
                        patch.object(recovery.shutil,'disk_usage',return_value=SimpleNamespace(free=0))):
            with failure, self.assertRaises((LifecycleError,OSError,KeyError)):
                self.restore()
            self.assertEqual(self.manager._read(),self.state)
            self.assertEqual(self.journal.get('operation','x','owner')['status'],'pending')
        with self.manager.lease(), self.assertRaisesRegex(LifecycleError,'directory_busy'):
            self.restore()
        with self.assertRaisesRegex(LifecycleError,'explicit_confirmation'):
            recovery.restore(self.manager,self.snapshot.name,None,self.install)

    def test_corrupt_or_foreign_rejected(self):
        data = self.snapshot/'profile'/self.db.name
        data.write_bytes(b'broken')
        with self.assertRaises((LifecycleError,sqlite3.Error)):
            self.restore()
        with self.assertRaises(LifecycleError):
            recovery.restore(self.manager,'../foreign',None,self.install,confirmed=True)
        self.assertEqual(self.manager._read(),self.state)

    def test_blocked_mid_group_and_resume(self):
        publish = recovery._publish
        def locked(src,path):
            if path.name == 'sessions.sqlite3':
                raise PermissionError('locked')
            publish(src,path)
        with patch.object(recovery,'_publish',side_effect=locked), self.assertRaises(PermissionError):
            self.restore()
        self.assertEqual(self.manager._read()['state'],'RECOVERY_REQUIRED')
        with self.assertRaisesRegex(LifecycleError,'recovery_required'):
            open_desktop_storage(StartupOptions(isolated_directory=self.root))
        with self.assertRaises(LifecycleError):
            self.restore()
        self.assert_restored(self.restore(resume=True))

    def test_failure_after_validation_before_publish_keeps_guard(self):
        def stop(point):
            if point == 'verified':
                raise OSError('power loss')
        self.manager.checkpoint = stop
        with self.assertRaises(OSError):
            self.restore()
        self.assertEqual(self.manager._read()['state'],'RECOVERY_REQUIRED')
        self.manager.checkpoint = lambda _: None
        with patch.object(recovery,'UserProtection',return_value=EphemeralProtection()), self.assertRaises(KeyError):
            self.restore(resume=True)
        self.assert_restored(self.restore(resume=True))

    def test_real_windows_file_lock_blocks_publication(self):
        import os
        if os.name != 'nt':
            self.skipTest('Windows sharing violation')
        path = self.root/'ai-assistant/configuration.dpapi'
        with path.open('rb') as locked:
            before = locked.read()
            with self.assertRaises(PermissionError):
                self.restore()
            self.assertEqual(path.read_bytes(), before)
        self.assertEqual(self.manager._read()['state'], 'RECOVERY_REQUIRED')
        self.assert_restored(self.restore(resume=True))

    def test_space_failure_after_protection_retains_valid_copy(self):
        disk_usage = recovery.shutil.disk_usage
        checks = []
        def space(path):
            checks.append(path)
            return disk_usage(path) if len(checks) == 1 else SimpleNamespace(free=0)
        with patch.object(recovery.shutil,'disk_usage',side_effect=space), self.assertRaisesRegex(
                LifecycleError,'insufficient_recovery_space'):
            self.restore()
        self.assertEqual(self.manager._read(),self.state)
        protection, = [p for p in self.snapshot.parent.iterdir() if p != self.snapshot]
        self.assertEqual(snapshots.verify_snapshot(protection,self.root)['purpose'],'before-downgrade')

    def test_json_rescue_only(self):
        m = StorageLifecycle(self.base/'legacy',isolated=True)
        source = m.root/'calendar_data.json'
        source.write_bytes(b'{"version":9,"events":[],"categories":[],"routines":[],"date_states":{},"settings":{},"notified":[]}')
        with m.lease() as lease:
            snapshot = snapshots.create_snapshot(m,lease,'update')
        with self.assertRaisesRegex(LifecycleError,'json_rescue_only'):
            recovery.restore(m,snapshot.name,None,self.install,confirmed=True)
        self.assertEqual(source.read_bytes(),(snapshot/'profile/calendar_data.json').read_bytes())
        self.assertFalse(m.state_path.exists())
        self.assertEqual(m.migrate()['state'],'ACTIVE')
