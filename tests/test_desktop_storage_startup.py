import json
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from storage_fixture import legacy_bytes
from unittest.mock import patch

from desktop_storage_startup import StartupOptions, open_desktop_storage, prepare_product_storage
from desktop_calendar.storage.calendar_storage_lifecycle import StorageLifecycle, LifecycleError, DirectoryLease
from desktop_calendar.storage.sqlite_calendar_repository import SqliteCalendarRepository

FIXTURE = json.loads((Path(__file__).parent / 'fixtures/schema8_v0102.json').read_text(encoding='utf8'))['document']


class DesktopStartupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / 'calendar_data.json'
        self.source.write_text(json.dumps(FIXTURE), encoding='utf8')
        self.original = self.source.read_bytes()
        self.options = StartupOptions(self.root)

    def open(self, **kwargs):
        session = open_desktop_storage(self.options, **kwargs)
        self.addCleanup(session.close)
        return session

    def activate(self):
        self.options.manager().migrate()
        return self.open()

    def test_schema8_json(self):
        with self.assertRaisesRegex(LifecycleError, 'sqlite_upgrade_required'):
            self.open()
        self.assertTrue(self.activate().store.events)

    def test_cancel_keeps_json(self):
        with patch('desktop_storage_startup.DATA_DIR', self.root):
            with self.assertRaisesRegex(LifecycleError, 'migration_cancelled'):
                prepare_product_storage(lambda path: False)
        self.assertEqual(self.source.read_bytes(), self.original)

    def test_activation_and_restart(self):
        session = self.activate()
        self.assertIsInstance(session.store.repository, SqliteCalendarRepository)
        from event_commands import EventCommandHistory
        from calendar_event_service import CalendarEventService
        from datetime import date
        history = EventCommandHistory(session.store)
        result = CalendarEventService(history).create_quick('Isolated C1', date(2026, 11, 16))
        identifier = result.event_ids[0]
        self.assertEqual(self.source.read_bytes(), self.original)
        session.close()
        reopened = self.open()
        self.assertIn(identifier, [event.id for event in reopened.store.events])

    def test_lifetime_lock_and_close(self):
        session = self.activate()
        with self.assertRaisesRegex(LifecycleError, 'directory_busy'):
            open_desktop_storage(self.options)
        session.close()
        self.open()

    def test_missing_active_database_refused(self):
        session = self.activate()
        path = session.store.data_file
        session.close()
        path.unlink()
        with self.assertRaisesRegex(LifecycleError, 'database_missing'):
            self.open()
        self.assertFalse(path.exists())

    def test_corrupt_database_refused(self):
        session = self.activate()
        path = session.store.data_file
        session.close()
        path.write_bytes(b'broken')
        with self.assertRaises(LifecycleError): self.open()
        self.assertEqual(path.read_bytes(), b'broken')

    def test_missing_state_refused(self):
        session = self.activate()
        session.close()
        (self.root / 'storage-state.json').unlink()
        with self.assertRaisesRegex(LifecycleError, 'state_missing'): self.open()

    def test_corrupt_state_releases_lock(self):
        (self.root / 'storage-state.json').write_text('{}')
        with self.assertRaises(LifecycleError): self.open()
        with DirectoryLease(self.root): pass

    def test_invalid_source_not_changed(self):
        self.source.write_bytes(b'{invalid')
        with self.assertRaisesRegex(LifecycleError, 'invalid_source'):
            self.activate()
        self.assertEqual(self.source.read_bytes(), b'{invalid')

    def test_confirmation_source_change_refused(self):
        def confirm(path):
            self.source.write_bytes(self.original + b' ')
            return True
        with patch('desktop_storage_startup.DATA_DIR', self.root), self.assertRaisesRegex(LifecycleError, 'source_changed'):
            prepare_product_storage(confirm)

    def test_preparing_refused(self):
        def interrupt(point):
            if point == 'PREPARING': raise RuntimeError('interrupted')
        with self.assertRaises(RuntimeError):
            StorageLifecycle(self.root, isolated=True, checkpoint=interrupt).migrate()
        with self.assertRaisesRegex(LifecycleError, 'recovery_required'): self.open()

    def test_staged_recovery(self):
        def interrupt(point):
            if point == 'STAGED': raise RuntimeError('interrupted')
        with self.assertRaises(RuntimeError):
            StorageLifecycle(self.root, isolated=True, checkpoint=interrupt).migrate()
        self.assertTrue(self.open().state['state'] == 'ACTIVE')

    def test_production_cannot_migrate(self):
        manager = StorageLifecycle(self.root, existing_only=True)
        with self.assertRaisesRegex(LifecycleError, 'production_migration_disabled'): manager.migrate()
        with self.assertRaisesRegex(LifecycleError, 'sqlite_not_active'): manager.restore('unused')

    def test_real_directory_rejected_for_isolated_mode(self):
        with patch('desktop_calendar.storage.calendar_storage_lifecycle.DATA_DIR', self.root):
            with self.assertRaisesRegex(LifecycleError, 'explicit_isolated'): self.options.manager()

    def test_explicit_upgrade_gate_production_path_in_isolated_profile(self):
        with patch('desktop_storage_startup.DATA_DIR', self.root), patch('desktop_calendar.storage.calendar_migration.DATA_DIR', self.root):
            prepare_product_storage(lambda source: True)
            session = open_desktop_storage()
        self.addCleanup(session.close)
        self.assertTrue(session.state['state'] == 'ACTIVE')

    def test_new_profile_initializes_without_json_or_migration_dialog(self):
        self.source.unlink()
        with patch.object(StorageLifecycle, 'migrate', side_effect=AssertionError('no JSON migration')):
            session = self.open()
        self.assertTrue(session.state['state'] == 'ACTIVE')
        self.assertEqual(session.state['operation'], 'initialize')
        self.assertFalse(session.store.events)
        path = session.store.data_file
        epoch = session.state['epoch']
        from event_commands import EventCommandHistory
        from calendar_event_service import CalendarEventService
        from datetime import date
        created = CalendarEventService(EventCommandHistory(session.store)).create_quick('First SQLite task', date.today())
        session.close()
        self.assertFalse(self.source.exists())
        reopened = self.open()
        self.assertEqual((reopened.store.data_file, reopened.state['epoch']), (path, epoch))
        self.assertEqual([e.id for e in reopened.store.events], list(created.event_ids))
        self.assertEqual(list(self.root.glob('*.sqlite3')), [path])

    def test_legacy_empty_schema9_is_still_json(self):
        from calendar_core import Store
        self.source.unlink()
        self.source.write_bytes(legacy_bytes(Store(self.root/"seed.sqlite3")))
        (self.root/"seed.sqlite3").unlink()
        original = self.source.read_bytes()
        self.assertEqual(json.loads(original)['version'], 9)
        with self.assertRaisesRegex(LifecycleError, 'sqlite_upgrade_required'):
            self.open()
        self.assertFalse((self.root / 'storage-state.json').exists())
        self.assertEqual(self.source.read_bytes(), original)

    def test_unknown_profile_and_missing_metadata_do_not_initialize_or_fall_back(self):
        for name, legacy_source in (('calendar-old.sqlite3', True), ('historical.dcalbackup', False),
                                    ('storage-state.json', False), ('calendar_data.json.tmp', True)):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                data = b'{"format":1,"state":"NOT_STARTED"}' if name == 'storage-state.json' else b'original'
                (root / name).write_bytes(data)
                if legacy_source:
                    (root / self.source.name).write_bytes(self.original)
                with self.assertRaisesRegex(LifecycleError, 'unrecognized'):
                    open_desktop_storage(StartupOptions(root))
                self.assertEqual((root / name).read_bytes(), data)
                self.assertFalse((root / '.storage-managed').exists())

    def test_interrupted_fresh_initialization_is_recoverable_or_refused(self):
        for stage in ('PREPARING', 'STAGED', 'ACTIVATING', 'PLACED'):
            with self.subTest(stage=stage), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                def interrupt(point):
                    if point == stage:
                        raise RuntimeError('synthetic process interruption')
                manager = StorageLifecycle(root, isolated=True, checkpoint=interrupt)
                with patch.object(StartupOptions, 'manager', return_value=manager):
                    with self.assertRaisesRegex(RuntimeError, 'interruption'):
                        open_desktop_storage(StartupOptions(root))
                if stage == 'PREPARING':
                    with self.assertRaisesRegex(LifecycleError, 'recovery_required'):
                        open_desktop_storage(StartupOptions(root))
                    self.assertFalse(list(root.glob('*.sqlite3')))
                else:
                    session = open_desktop_storage(StartupOptions(root))
                    try:
                        self.assertTrue(session.state['state'] == 'ACTIVE')
                        self.assertEqual(session.state['operation'], 'initialize')
                    finally:
                        session.close()
                self.assertFalse((root / self.source.name).exists())

    def test_legacy_writer_appearing_during_initialization_is_not_ignored(self):
        self.source.unlink()
        def old_program(point):
            if point == 'PLACED':
                self.source.write_bytes(self.original)
        manager = StorageLifecycle(self.root, isolated=True, checkpoint=old_program)
        with patch.object(StartupOptions, 'manager', return_value=manager):
            with self.assertRaisesRegex(LifecycleError, 'json_appeared'):
                self.open()
        self.assertEqual(manager._read()['state'], 'ACTIVATING')
        self.assertEqual(self.source.read_bytes(), self.original)
        with self.assertRaisesRegex(LifecycleError, 'json_appeared'):
            self.open()

    def test_legacy_json_import_is_consented_verified_and_limited_to_empty_sqlite(self):
        from desktop_calendar.storage.calendar_storage_lifecycle import digest, inspect_database
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            opts = StartupOptions(root)
            empty = open_desktop_storage(opts)
            original_epoch = empty.state['epoch']
            empty_identity = inspect_database(empty.store.data_file)
            empty.close()
            manager = opts.manager()
            with self.assertRaisesRegex(LifecycleError, 'explicit_review'):
                manager.import_legacy_json(self.source)
            with self.assertRaisesRegex(LifecycleError, 'changed_since_review'):
                manager.import_legacy_json(self.source, authorize_import=True, expected_source_hash='0' * 64)
            self.assertEqual(manager._read()['epoch'], original_epoch)
            state = manager.import_legacy_json(self.source, authorize_import=True, expected_source_hash=digest(self.source))
            self.assertEqual(state['operation'], 'import_json')
            self.assertNotEqual(state['epoch'], original_epoch)
            self.assertEqual(inspect_database(root / state['protection']), empty_identity)
            active = open_desktop_storage(opts)
            try:
                self.assertEqual({e.id for e in active.store.events}, {e['id'] for e in FIXTURE['events']})
                self.assertIn(state['epoch'], str(active.journal_path))
            finally:
                active.close()
            with self.assertRaisesRegex(LifecycleError, 'requires_empty_sqlite'):
                manager.import_legacy_json(self.source, authorize_import=True, expected_source_hash=digest(self.source))
            self.assertEqual(manager._read(), state)
            self.assertEqual(self.source.read_bytes(), self.original)
            self.assertFalse((root / self.source.name).exists())

    def test_fresh_production_launch_does_not_require_migration_permission(self):
        self.source.unlink()
        with patch('desktop_storage_startup.DATA_DIR', self.root):
            session = open_desktop_storage(StartupOptions())
        self.addCleanup(session.close)
        self.assertTrue(session.manager.existing_only)
        self.assertTrue(session.state['state'] == 'ACTIVE')

    def test_schema9_import_into_fresh_sqlite(self):
        from calendar_core import Store, Event
        from desktop_calendar.storage.calendar_storage_lifecycle import digest
        legacy = self.root / 'source-schema9.json'
        source = Store(legacy.with_suffix(".sqlite3"))
        source.events = [Event('schema9-id', 'Schema 9', '2026-11-16T10:00')]
        legacy.write_bytes(legacy_bytes(source))
        with tempfile.TemporaryDirectory() as folder:
            opts = StartupOptions(Path(folder))
            open_desktop_storage(opts).close()
            opts.manager().import_legacy_json(legacy, authorize_import=True, expected_source_hash=digest(legacy))
            session = open_desktop_storage(opts)
            try:
                self.assertEqual([event.id for event in session.store.events], ['schema9-id'])
            finally:
                session.close()

    def test_chat_folder_retained(self):
        folder = self.root / 'ai-assistant'
        folder.mkdir()
        marker = folder / 'existing-history'
        marker.write_bytes(b'isolated marker')
        self.activate()
        self.assertEqual(marker.read_bytes(), b'isolated marker')
        self.assertFalse(list(self.root.glob('runtime-*')))

    def test_activating_recovery(self):
        def interrupt(point):
            if point == 'ACTIVATING': raise RuntimeError('interrupted')
        with self.assertRaises(RuntimeError):
            StorageLifecycle(self.root, isolated=True, checkpoint=interrupt).migrate()
        self.assertTrue(self.open().state['state'] == 'ACTIVE')

    def test_old_json_writer_not_authority(self):
        session = self.activate()
        expected = [event.id for event in session.store.events]
        session.close()
        self.source.write_bytes(b'{old program wrote this}')
        self.assertEqual([event.id for event in self.open().store.events], expected)

    def test_shared_mutations_undo_restart(self):
        from calendar_mutation_service import CalendarMutationService
        from event_commands import EventCommandHistory
        from calendar_core import RoutineItem
        from datetime import date
        session = self.activate()
        history = EventCommandHistory(session.store)
        service = CalendarMutationService(history)
        habit = deepcopy(session.store.routines[0])
        old = habit.title
        habit.title = 'C1 renamed'
        service.upsert_routine(habit)
        history.undo()
        self.assertEqual(session.store.routines[0].title, old)
        history.redo()
        service.set_date_status(date(2026, 11, 16), 'leave')
        session.close()
        restarted = self.open()
        self.assertEqual(restarted.store.routines[0].title, 'C1 renamed')
        self.assertEqual(self.source.read_bytes(), self.original)

    def test_reminder_device_preferences_preserved(self):
        from desktop_calendar.storage.calendar_migration import read_legacy_calendar
        before = read_legacy_calendar(self.source)
        settings = dict(before.settings)
        notified = deepcopy(before.notified)
        after = self.activate()
        self.assertEqual(after.store.settings, settings)
        self.assertEqual(after.store.notified, notified)

    def test_restore_requires_review_before_any_ui_services(self):
        session = self.activate()
        session.close()
        manager = StorageLifecycle(self.root, isolated=True)
        backup = self.root / 'isolated.dcalbackup'
        manager.backup(backup)
        manager.restore(backup, authorize_replacement=True)
        with self.assertRaisesRegex(LifecycleError, 'restored_desktop_requires_review'):
            self.open()
        with DirectoryLease(self.root): pass

    def test_source_change_revalidated_inside_migration_lease(self):
        manager = StorageLifecycle(self.root, isolated=True)
        with self.assertRaisesRegex(LifecycleError, 'source_changed'):
            manager.migrate(expected_source_hash='0' * 64)
        self.assertFalse(manager.witness.exists())

    def test_active_sqlite_export_and_restore_never_use_json_writer(self):
        from desktop_backup import export_sqlite
        session = self.activate()
        dest = self.root / 'active.dcalbackup'
        with patch('data_backup.create_backup') as export:
            export_sqlite(session.store, dest)
            session.close()
            session.manager.restore(dest, authorize_replacement=True, reminder_replay_reviewed=True)
            self.assertTrue(self.open().state['state'] == 'ACTIVE')
            export.assert_not_called()

    def test_production_without_consent_cannot_open_json(self):
        with patch('desktop_storage_startup.DATA_DIR', self.root):
            self.assertTrue(StartupOptions().manager().existing_only)
            with self.assertRaisesRegex(LifecycleError, 'sqlite_upgrade_required'):
                open_desktop_storage()
        self.assertEqual(self.source.read_bytes(), self.original)
        self.assertFalse((self.root/'storage-state.json').exists())

    def test_product_gate_ignores_decline_marker_requires_explicit_consent(self):
        (self.root/'.sqlite-upgrade-declined').touch()
        with patch('desktop_storage_startup.DATA_DIR', self.root):
            for answer in (False, None, 'yes'):
                with self.assertRaisesRegex(LifecycleError, 'migration_cancelled'):
                    prepare_product_storage(lambda _: answer)
            self.assertEqual(self.source.read_bytes(), self.original)
            self.assertFalse((self.root/'upgrade-snapshots').exists())
            self.assertFalse((self.root/'storage-state.json').exists())
            self.assertFalse((self.root/'ai-assistant').exists())

    def test_product_upgrade_one_verified_snapshot_and_restart(self):
        from desktop_calendar.storage.upgrade_snapshot import verify_snapshot
        with patch('desktop_storage_startup.DATA_DIR', self.root):
            prepare_product_storage(lambda path: path == self.source)
            snap, = (self.root/'upgrade-snapshots').iterdir()
            self.assertEqual(verify_snapshot(snap,self.root)['purpose'],'migration')
            self.assertEqual((snap/'profile/calendar_data.json').read_bytes(), self.original)
            for _ in range(2):
                prepare_product_storage(lambda _: self.fail('duplicate confirmation'))
                session = open_desktop_storage()
                try:
                    self.assertTrue(session.state['state'] == 'ACTIVE' and session.manager.existing_only)
                    self.assertEqual({e.id for e in session.store.events}, {e['id'] for e in FIXTURE['events']})
                    self.assertEqual((self.root/session.state['protection']).read_bytes(),self.original)
                finally:
                    session.close()
            self.assertEqual([snap],list(snap.parent.iterdir()))
            self.assertEqual(self.original,self.source.read_bytes())

    def test_product_consent_cannot_follow_replacement_or_changed_bytes(self):
        def changed(path):
            path.write_bytes(self.original+b' ')
            return True
        def replaced(path):
            other = self.root/'other'
            other.write_bytes(self.original)
            other.replace(path)
            return True
        with patch('desktop_storage_startup.DATA_DIR', self.root):
            for alter in (changed, replaced):
                self.source.write_bytes(self.original)
                with self.assertRaisesRegex(LifecycleError,'source_changed'):
                    prepare_product_storage(alter)
                self.assertFalse((self.root/'storage-state.json').exists())

    def test_product_gate_fresh_or_unrecognized_and_snapshot_failure(self):
        with patch('desktop_storage_startup.DATA_DIR', self.root):
            with patch('desktop_calendar.storage.upgrade_snapshot.create_snapshot',side_effect=OSError('disk full')):
                with self.assertRaises(OSError):
                    prepare_product_storage(lambda _: True)
            self.assertEqual(self.source.read_bytes(),self.original)
            self.assertFalse((self.root/'.storage-managed').exists())
            orphan = self.root/'orphan.sqlite3'
            orphan.touch()
            with self.assertRaisesRegex(LifecycleError,'recovery_required'):
                prepare_product_storage(lambda _: self.fail('orphan SQLite'))
            orphan.unlink()
            self.source.unlink()
            prepare_product_storage(lambda _: self.fail('new profile'))
            self.source.write_bytes(self.original)
            with self.assertRaisesRegex(LifecycleError,'sqlite_upgrade_required'):
                open_desktop_storage()

    def test_product_resume_staged_only_after_validating_snapshot(self):
        def interrupt(point):
            if point == 'STAGED':
                raise RuntimeError('interruption')
        with patch('desktop_storage_startup.DATA_DIR', self.root):
            with self.assertRaisesRegex(RuntimeError,'interruption'):
                StorageLifecycle(self.root,migration_authorized=True,checkpoint=interrupt).migrate()
            snap, = (self.root/'upgrade-snapshots').iterdir()
            authority = self.root/'storage-state.json'
            staged = authority.read_bytes()
            legacy = json.loads(staged)
            del legacy['upgrade_snapshot']
            authority.write_text(json.dumps(legacy))
            with self.assertRaisesRegex(LifecycleError,'conversion_snapshot_required'):
                open_desktop_storage()
            self.assertFalse((self.root/legacy['database']).exists())
            authority.write_bytes(staged)
            backup = snap/'profile/calendar_data.json'
            backup.write_bytes(b'bad')
            with self.assertRaises(LifecycleError):
                open_desktop_storage()
            self.assertEqual(self.source.read_bytes(),self.original)
            backup.write_bytes(self.original)
            prepare_product_storage(lambda _: self.fail('already staged'))
            session=open_desktop_storage()
            self.addCleanup(session.close)
            self.assertTrue(session.state['state'] == 'ACTIVE')

    def test_competing_staged_source_must_match_consent(self):
        def interrupt(point):
            if point == 'STAGED': raise RuntimeError('interrupted')
        manager = StorageLifecycle(self.root, isolated=True, checkpoint=interrupt)
        with self.assertRaises(RuntimeError): manager.migrate()
        manager.checkpoint = lambda point: None
        with self.assertRaisesRegex(LifecycleError, 'source_changed'):
            manager.migrate(expected_source_hash='0' * 64)
        self.assertEqual(manager._read()['state'], 'STAGED')

    def test_compact_density_new_install_vs_legacy_migration(self):
        from contextlib import closing
        import sqlite3
        from desktop_calendar.bridge_settings import appearance
        from desktop_calendar.storage.calendar_repository import RepositoryConflictError

        # 1. Existing JSON migration retains classic modern + solid + light + 372 DIP ('compact') without inflating
        migrated = self.activate()
        self.assertEqual(appearance(migrated.store)['theme'], 'modern')
        self.assertEqual(appearance(migrated.store)['material'], 'solid')
        self.assertEqual(appearance(migrated.store)['appearance_mode'], 'light')
        self.assertEqual(migrated.store.settings['compact_density'], 'compact')
        migrated.close()

        # 2. Fresh install stays at revision 0 while seeding slate + frosted + light + compact;
        #    pre-existing DB missing those rows resolves to legacy modern + solid + light + compact without rewriting
        with tempfile.TemporaryDirectory() as folder:
            existing_root = Path(folder)
            existing_opts = StartupOptions(existing_root)
            fresh_session = open_desktop_storage(existing_opts)
            self.assertEqual(fresh_session.state['identity']['revision'], 0)
            fresh_appearance = appearance(fresh_session.store)
            self.assertEqual(
                (fresh_appearance['theme'], fresh_appearance['material'],
                 fresh_appearance['appearance_mode'], fresh_appearance['compact_density']),
                ('slate', 'frosted', 'light', 'compact'),
            )
            with self.assertRaises(RepositoryConflictError):
                fresh_session.store.repository.seed_initial_preferences({'compact_density': 'spacious'})
            db_path = fresh_session.store.data_file
            fresh_session.close()
            with closing(sqlite3.connect(db_path)) as db:
                with db:
                    db.execute("DELETE FROM preferences WHERE key IN ('theme', 'material', 'appearance_mode', 'compact_density')")
            reopened = open_desktop_storage(existing_opts)
            try:
                legacy_appearance = appearance(reopened.store)
                self.assertEqual(
                    (legacy_appearance['theme'], legacy_appearance['material'],
                     legacy_appearance['appearance_mode'], legacy_appearance['compact_density']),
                    ('modern', 'solid', 'light', 'compact'),
                )
                with closing(sqlite3.connect(db_path)) as db:
                    rows = db.execute(
                        "SELECT key, value_json FROM preferences WHERE key IN ('theme', 'material', 'appearance_mode', 'compact_density')"
                    ).fetchall()
                self.assertEqual(rows, [])
            finally:
                reopened.close()
