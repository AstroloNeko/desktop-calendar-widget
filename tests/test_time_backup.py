"""Synthetic Schema 2 recovery and package compatibility."""
import json
import os
from pathlib import Path
import tempfile
import unittest
import zipfile
from unittest.mock import patch

from desktop_calendar.storage.calendar_storage_lifecycle import StorageLifecycle, LifecycleError, digest
from desktop_calendar.storage.calendar_repository import RepositoryConflictError
from desktop_calendar.storage.calendar_sqlite_backup import read_container
from desktop_calendar.storage.upgrade_snapshot import verify_snapshot
from desktop_calendar.updates import update_storage_guard as guard
from desktop_storage_startup import StartupOptions, open_time_storage
from test_time_repository import native


@unittest.skipUnless(os.name=='nt','Windows storage')
class TimeBackupTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.opts = StartupOptions(self.base/'profile')
        self.m = self.opts.manager()
        with self.m.lease():
            self.m._initialize_desktop()
        self.old = self.base/'v1.dcalbackup'
        self.m.backup(self.old)
        self.m.migrate_time(lambda _:True)
        self.file = self.base/'v2.dcalbackup'

    def restore(self,path):
        return self.m.restore(path,authorize_replacement=True,reminder_replay_reviewed=True,
                              expected_backup_hash=digest(path))

    def test_roundtrip_native_with_retired_operation(self):
        with open_time_storage(self.opts,self.fail) as repo:
            repo.apply_changes({'task':native()},operation_id='create',expected_revision=repo.revision())
            original = repo.get_event('task')
            self.assertEqual(original.timing['deadline']['time'],'17:45')
            self.assertEqual(len(original.timing['blocks']),2)
        self.assertEqual(self.m.backup(self.file)['format_version'],3)
        with self.assertRaises(LifecycleError):
            read_container(self.file)
        with open_time_storage(self.opts,self.fail) as repo:
            repo.apply_changes({'task':None},operation_id='remove',expected_revision=repo.revision())
            revision = repo.revision()
        state = self.restore(self.file)
        snap = self.m.root/'upgrade-snapshots'/state['protection_snapshot']
        self.assertEqual(verify_snapshot(snap,self.m.root)['storage']['revision'],revision.generation)
        with open_time_storage(self.opts,self.fail) as repo:
            self.assertEqual(repo.get_event('task'),original)
            self.assertNotEqual(repo.revision().epoch,revision.epoch)
            self.assertIsNone(repo.receipt('remove'))
            with self.assertRaises(RepositoryConflictError):
                repo.apply_changes({'task':None},operation_id='remove',expected_revision=repo.revision())

    def test_legacy_and_interruption(self):
        def fault(point):
            if point=='TIME_PLACED':
                raise InterruptedError()
        with patch.object(self.m,'checkpoint',fault), self.assertRaises(InterruptedError):
            self.restore(self.old)
        with self.assertRaises(LifecycleError):
            self.m.update_source()
        with open_time_storage(self.opts,self.fail) as repo:
            self.assertEqual(repo.list_events(),[])
        self.assertEqual(self.m._read()['identity']['schema'],2)

    def test_legacy_json(self):
        from data_backup import create_backup
        create_backup(b'{"events":[]}',self.file)
        self.assertEqual(self.restore(self.file)['identity']['schema'],2)

    def test_invalid_backup_and_consent(self):
        before = self.m._read()
        self.m.backup(self.file)
        with self.assertRaises(LifecycleError):
            self.m.restore(self.file)
        self.file.write_bytes(b'broken')
        with self.assertRaises(LifecycleError):
            self.restore(self.file)
        self.assertEqual(before,self.m._read())

    def test_archive_and_directory_agree(self):
        for version,marker,allowed in [('0.17.0',None,False),('0.17.0',True,False),
                                        ('0.18.0',False,False),('0.18.0',True,True)]:
            folder = self.base/self.id().split('.')[-1]
            folder.mkdir(exist_ok=True)
            files = {'app-version.txt':version,'storage-capabilities.json':json.dumps(guard.capabilities(version))}
            if marker is not None:
                files['storage-transition.json'] = json.dumps(guard.transition(version) if marker else {})
            with zipfile.ZipFile(self.file,'w') as z:
                for name,value in files.items():
                    z.writestr('DesktopCalendar/'+name,value)
                    (folder/name).write_text(value,encoding='ascii')
            for check in (lambda:guard.check_archive(self.file,self.m.root),
                          lambda:guard.check_directory(folder,time_schema=True)):
                if allowed:
                    check()
                else:
                    with self.assertRaises(LifecycleError):
                        check()
