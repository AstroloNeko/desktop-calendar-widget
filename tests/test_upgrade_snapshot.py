"""No native dialogs, production profiles, credential stores or real updates."""
from contextlib import closing, ExitStack
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from calendar_core import Event, Store
from desktop_calendar.assistant.calendar_chat_sessions import ChatJournal
from desktop_calendar.assistant.llm_provider import AIConfiguration
from desktop_calendar.storage import upgrade_snapshot as snapshots
from desktop_calendar.storage.calendar_storage_lifecycle import StorageLifecycle, LifecycleError, digest
from desktop_calendar.storage.sqlite_calendar_repository import SqliteCalendarRepository
from install_fixture import portable_install
from test_calendar_runtime import EphemeralProtection


class UpgradeSnapshotTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / 'DesktopCalendar'
        self.manager = StorageLifecycle(self.root, isolated=True)
        self.source = self.root / 'calendar_data.json'
        self.original = b'{"version":8,"events":[],"routines":[]}'
        self.source.write_bytes(self.original)
        self.parent = self.root / snapshots.FOLDER

    def capture(self):
        with self.manager.lease() as lease:
            return snapshots.create_snapshot(self.manager, lease, 'update')

    def verify(self, folder):
        return snapshots.verify_snapshot(folder, self.root)

    def test_json_original_preferences_history_and_repeated_capture(self):
        (self.root / '.sqlite-upgrade-declined').touch()
        shell = self.base / 'DesktopCalendar-Web'
        shell.mkdir()
        (shell / 'compact-window.json').write_bytes(b'{"openHeight":700}')
        (shell / 'shell.jsonl').write_bytes(b'private')
        first = self.capture()
        self.assertEqual(self.verify(first)['storage'], dict(engine='json', epoch=None, schema=8))
        self.assertEqual((first / 'profile/calendar_data.json').read_bytes(), self.original)
        self.assertTrue((first / 'profile/.sqlite-upgrade-declined').is_file())
        self.assertEqual((first / 'shell/compact-window.json').read_bytes(), b'{"openHeight":700}')
        self.assertFalse((first / 'shell/shell.jsonl').exists())
        state = self.manager.migrate(expected_source_hash=digest(self.source))
        second = self.parent / state['upgrade_snapshot']
        self.assertNotEqual(first, second)
        self.assertEqual(self.verify(second)['purpose'], 'migration')
        self.assertEqual((self.root / state['protection']).read_bytes(), self.original)
        self.verify(first)

    def test_wal_multiple_databases_credentials_receipt_and_reconstruction(self):
        state = self.manager.migrate()
        db = self.root / state['database']
        vault = EphemeralProtection()
        ai = self.root / 'ai-assistant'
        config = AIConfiguration(ai, vault)
        secret = 'synthetic-value-never-in-clear'
        config.save(dict(config.defaults(), api_key=secret))
        journals = [ai / 'sessions.sqlite3', ai / 'wechat-jobs.sqlite3',
                    ai / ('epoch-' + 'a'*32) / 'sessions.sqlite3']
        with ExitStack() as handles:
            for path in journals:
                journal = ChatJournal(path, vault)
                handles.enter_context(closing(sqlite3.connect(path))).execute('SELECT count(*) FROM records').fetchone()
                journal.put('task', 't', 'synthetic', dict(secret=secret))
            repo = Store(db, repository_factory=SqliteCalendarRepository).repository
            handles.enter_context(closing(sqlite3.connect(db))).execute('SELECT count(*) FROM calendars').fetchone()
            repo.apply_changes({'events': [Event('id', 'wal title', '2026-10-20T12:00')]}, operation_id='intent')
            repo.close()
            for path in [db, *journals]:
                self.assertGreater(Path(str(path)+'-wal').stat().st_size, 32)
            backup = snapshots._backup
            def check_writer_barrier(src, dst):
                for path in [db, *journals]:
                    with closing(sqlite3.connect(path, timeout=0)) as other:
                        with self.assertRaisesRegex(sqlite3.OperationalError, 'locked'):
                            other.execute('BEGIN IMMEDIATE')
                backup(src, dst)
            with patch.object(snapshots, '_backup', side_effect=check_writer_barrier):
                folder = self.capture()
        manifest = self.verify(folder)
        self.assertEqual(manifest['storage']['epoch'], state['epoch'])
        for item in folder.rglob('*'):
            if item.is_file():
                self.assertNotIn(secret.encode(), item.read_bytes())
                self.assertFalse(item.name.endswith(('-wal', '-shm', '-journal')))
        rebuilt = self.base / 'rebuilt'
        shutil.copytree(folder / 'profile', rebuilt)
        lifecycle = StorageLifecycle(rebuilt, isolated=True)
        with lifecycle.lease():
            active, sqlite = lifecycle.update_source()
            self.assertTrue(sqlite)
            self.assertEqual(digest(rebuilt/state['protection']), state['source_hash'])
            self.assertEqual(digest(rebuilt/state['report']/'migration-report.json'), state['report_hash'])
            repo = Store(active, repository_factory=SqliteCalendarRepository).repository
            try:
                self.assertEqual(repo.get_event('id').title, 'wal title')
                self.assertIsNotNone(repo.receipt('intent'))
            finally:
                repo.close()
            self.assertEqual(AIConfiguration(rebuilt/'ai-assistant', vault).load()['api_key'], secret)
            for path in journals:
                j = ChatJournal(rebuilt/path.relative_to(self.root), vault)
                self.assertEqual(j.get('task', 't', 'synthetic'), dict(secret=secret))

    def test_mismatch_missing_corrupt_outside_and_foreign_profile(self):
        folder = self.capture()
        data = folder/'profile/calendar_data.json'
        for raw in (None, b'{}'):
            data.unlink()
            if raw is not None:
                data.write_bytes(raw)
            with self.assertRaises(LifecycleError):
                self.verify(folder)
            data.write_bytes(self.original)
        other = self.base / 'elsewhere'
        clone = other / snapshots.FOLDER / folder.name
        shutil.copytree(folder, clone)
        with self.assertRaises(LifecycleError):
            snapshots.verify_snapshot(clone, other)
        manifest = folder / 'manifest.json'
        doc = self.verify(folder)
        doc['files']['../secret'] = doc['files'].pop('profile/calendar_data.json')
        manifest.write_text(json.dumps(doc))
        with self.assertRaises(LifecycleError):
            self.verify(folder)
        resealed = folder.with_name(folder.name[:-64] + digest(manifest))
        folder.rename(resealed)
        with self.assertRaises(LifecycleError):
            self.verify(resealed)
        with self.assertRaises(LifecycleError):
            self.verify(self.parent/'..'/resealed.name)

    def test_lease_and_disk_or_access_failure_precede_migration(self):
        with self.manager.lease() as lease:
            with self.assertRaisesRegex(LifecycleError, 'directory_busy'):
                self.manager.migrate()
        with self.assertRaises(LifecycleError):
            snapshots.create_snapshot(self.manager, lease, 'migration')
        for failure in [patch.object(shutil, 'disk_usage', return_value=SimpleNamespace(free=0)),
                        patch.object(shutil, 'copyfileobj', side_effect=PermissionError()),
                        patch.object(snapshots, '_verify', side_effect=LifecycleError('corrupt')),
                        patch.object(Path, 'rename', side_effect=OSError('publish'))]:
            with failure, self.assertRaises((OSError,LifecycleError)):
                self.manager.migrate()
            self.assertEqual(self.source.read_bytes(), self.original)
            self.assertFalse(self.manager.witness.exists())
            self.assertFalse(self.manager.state_path.exists())
            self.assertFalse(list(self.parent.glob('*')))

    def test_abrupt_exit_leaves_only_unusable_staging(self):
        code = """
import os,sys
from desktop_calendar.storage import upgrade_snapshot as s
from desktop_calendar.storage.calendar_storage_lifecycle import StorageLifecycle
s._verify = lambda *args: os._exit(77)
StorageLifecycle(sys.argv[1],isolated=True).migrate()
"""
        proc = subprocess.run([sys.executable, '-B', '-c', code, str(self.root)], timeout=30)
        self.assertEqual(proc.returncode, 77)
        partial, = self.parent.iterdir()
        with self.assertRaises(LifecycleError):
            self.verify(partial)
        self.assertEqual(self.source.read_bytes(), self.original)
        self.assertFalse(self.manager.witness.exists())
        self.verify(self.capture())
        self.assertEqual(len(list(self.parent.glob('v1-*'))), 1)

    def test_staged_migration_rechecks_protection_on_restart(self):
        def interrupt(point):
            if point == 'STAGED':
                raise RuntimeError('pause')
        self.manager.checkpoint = interrupt
        with self.assertRaisesRegex(RuntimeError, 'pause'):
            self.manager.migrate()
        state = self.manager._read()
        (self.parent/state['upgrade_snapshot']/'profile/calendar_data.json').unlink()
        with self.manager.lease(), self.assertRaises(LifecycleError):
            self.manager._select()
        self.assertEqual(self.manager._read()['state'], 'STAGED')
        self.assertEqual(self.source.read_bytes(), self.original)

    def test_detect_configuration_change_and_busy_journal(self):
        ai = self.root / 'ai-assistant'
        journal = ChatJournal(ai/'sessions.sqlite3', EphemeralProtection())
        config = ai/'configuration.dpapi'
        config.write_bytes(b'opaque')
        with journal.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            with self.assertRaises(sqlite3.OperationalError):
                self.capture()
        backup = snapshots._backup
        def race(*args):
            backup(*args)
            config.write_bytes(b'replaced')
        with patch.object(snapshots, '_backup', side_effect=race), self.assertRaises(LifecycleError):
            self.capture()
        self.assertEqual(config.read_bytes(), b'replaced')
        self.assertFalse(list(self.parent.glob('*')))

    def test_same_bytes_replaced_after_review_block_migration(self):
        identity = self.source.stat()
        replacement = self.root / 'replacement'
        replacement.write_bytes(self.original)
        replacement.replace(self.source)
        with self.assertRaisesRegex(LifecycleError, 'source_changed'):
            self.manager.migrate(expected_identity=identity, expected_source_hash=digest(self.source))
        self.assertFalse(self.parent.exists())
        self.assertFalse(self.manager.state_path.exists())

    def test_import_protects_empty_sqlite_before_replacing_it(self):
        source = self.base / 'import.json'
        self.source.rename(source)
        with self.manager.lease():
            previous = self.manager._initialize_desktop()
        with patch.object(snapshots, '_backup', side_effect=OSError('full')), self.assertRaises(OSError):
            self.manager.import_legacy_json(source, authorize_import=True, expected_source_hash=digest(source))
        self.assertEqual(self.manager._read(), previous)
        self.assertFalse(list(self.parent.iterdir()))
        imported = self.manager.import_legacy_json(source, authorize_import=True, expected_source_hash=digest(source))
        manifest = self.verify(self.parent/imported['upgrade_snapshot'])
        self.assertEqual(manifest['storage']['epoch'], previous['epoch'])
        self.assertEqual(manifest['purpose'], 'import')
        self.assertEqual(self.verify(self.capture())['storage']['epoch'], imported['epoch'])

    def test_updater_failure_stops_before_copy_or_restart(self):
        import updater
        install = portable_install(self.base / 'install')
        (install/'app-version.txt').write_text('0.15.0')
        archive = self.base/'payload.zip'
        archive.write_bytes(b'synthetic zip')
        args = SimpleNamespace(install_dir=install, pid=1, executable='DesktopCalendar.exe', archive=archive)
        with ExitStack() as stack:
            for attr in ('wait_for_process','ensure_no_calendar_instance','reserve_installation','safe_extract','show_error'):
                stack.enter_context(patch.object(updater, attr))
            stack.enter_context(patch.object(updater,'parse_args',return_value=args))
            stack.enter_context(patch.object(updater,'payload_root',return_value=install))
            stack.enter_context(patch('desktop_calendar.updates.update_storage_guard.profile_root',return_value=self.root))
            copy = stack.enter_context(patch.object(updater,'copy_payload'))
            restart = stack.enter_context(patch.object(updater.subprocess,'Popen'))
            with patch.object(snapshots, '_verify', side_effect=LifecycleError('injected')):
                self.assertEqual(updater.main(), 1)
            copy.assert_not_called()
            restart.assert_not_called()
            self.assertTrue(archive.exists())
            self.assertEqual(self.source.read_bytes(), self.original)
            self.assertEqual(updater.main(), 0)
            folder, = self.parent.iterdir()
            manifest = self.verify(folder)
            self.assertEqual(manifest['source']['version'], '0.15.0')
            self.assertEqual(manifest['target']['sha256'], hashlib.sha256(b'synthetic zip').hexdigest())
            copy.assert_called_once()
            restart.assert_called_once()
