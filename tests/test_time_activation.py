"""Windows only, isolated synthetic profiles, no desktop processes."""
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import json
from unittest.mock import patch
from contextlib import closing

from desktop_calendar.storage.calendar_storage_lifecycle import StorageLifecycle, LifecycleError, digest
from desktop_calendar.storage.time_repository import TimeRepository
from desktop_calendar.assistant.calendar_chat_sessions import ChatJournal
from desktop_calendar.user_protection import UserProtection
from desktop_calendar.open_tools import load_integration, encode, _fingerprint
from desktop_storage_startup import StartupOptions, open_desktop_storage, open_time_storage
from test_time_repository import native
from calendar_core import Store, Event
from tools.te2.schema_probe import GOLD, snapshot


def approve(source):
    return True


@unittest.skipUnless(os.name=='nt','Windows cutover')
class ActivationTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))/'synthetic'
        self.m = StorageLifecycle(root,isolated=True)
        with self.m.lease():
            self.old = self.m._initialize_desktop()
        self.source = root/self.old['database']
        self.hash = digest(self.source)

    def interrupt(self, step):
        def fail(point):
            if point==step:
                raise OSError('injected')
        with patch.object(self.m,'checkpoint',fail), self.assertRaisesRegex(OSError,'injected'):
            self.m.migrate_time(approve)
        self.blocked()
        return self.m._read()

    def blocked(self):
        self.assertEqual(self.m._read()['state'],'RECOVERY_REQUIRED')
        self.assertEqual(digest(self.source),self.hash)
        with self.assertRaises(LifecycleError):
            open_desktop_storage(StartupOptions(self.m.root))
        with self.assertRaises(LifecycleError):
            self.m.update_source()
        with self.m.lease() as lease, self.assertRaises(LifecycleError):
            TimeRepository.open_active(self.m,lease,caller='desktop')

    def test_active_round_trip_no_old_store_or_fallback(self):
        state = self.m.migrate_time(approve)
        self.assertNotEqual(state['epoch'],self.old['epoch'])
        self.assertEqual(state['identity']['calendar_id'],self.old['identity']['calendar_id'])
        with self.m.lease() as lease:
            repo = TimeRepository.open_active(self.m,lease,caller='desktop')
            self.addCleanup(repo.close)
            start = repo.revision()
            result = repo.apply_changes({'task':native()},expected_revision=start,operation_id='add')
            self.assertEqual(result.revision.generation,start.generation+1)
            repo.undo(expected_revision=result.revision,operation_id='undo',expected_operation='add')
            repo.redo(expected_revision=repo.revision(),operation_id='redo',expected_operation='add')
            repo.close()
        with self.m.lease() as lease, closing(TimeRepository.open_active(self.m,lease,caller='desktop')) as repo:
            self.assertTrue(repo.receipt('add'))
            self.assertEqual(repo.get_event('task').fields['title'],'draft')
            self.assertEqual(start.session,repo.revision().session)
            self.assertNotEqual(start.handle,repo.revision().handle)
            self.m._write(dict(state,epoch='a'*32))
            with self.assertRaises(LifecycleError):
                repo.revision()
            self.m._write(state)
        with self.assertRaisesRegex(LifecycleError,'database_schema'):
            open_desktop_storage(StartupOptions(self.m.root))
        self.assertEqual(digest(self.source),self.hash)

    def test_refuse_cancel_busy_stale_and_existing_only(self):
        with self.assertRaisesRegex(LifecycleError,'cancelled'):
            self.m.migrate_time(lambda _:1)
        with self.m.lease(), self.assertRaisesRegex(LifecycleError,'directory_busy'):
            self.m.migrate_time(approve)
        with self.assertRaisesRegex(LifecycleError,'not_enabled'):
            StorageLifecycle(self.m.root,existing_only=True).migrate_time(approve)
        def change(_):
            self.m._write(dict(self.old,epoch='1'*32))
            return True
        with self.assertRaisesRegex(LifecycleError,'conversion_changed'):
            self.m.migrate_time(change)
        self.assertEqual(digest(self.source),self.hash)
        self.assertEqual(self.m._read()['database'],self.source.name)

    def test_startup_reopen_and_busy(self):
        opts = StartupOptions(self.m.root)
        with open_time_storage(opts,approve) as repo:
            revision = repo.revision()
            with self.assertRaisesRegex(LifecycleError,'directory_busy'), open_time_storage(opts,self.fail):
                self.fail()
        with open_time_storage(opts,self.fail) as repo:
            self.assertEqual(repo.revision().epoch,revision.epoch)
        with self.assertRaisesRegex(LifecycleError,'not_enabled'), open_time_storage(StartupOptions(),self.fail):
            self.fail()

    def test_nonempty_profile_end_to_end(self):
        gold = json.loads(GOLD.read_text(encoding='utf8'))
        with self.m.lease():
            store = Store(self.source)
            with closing(store.repository):
                store._commit_fields(events=[Event(id=k,title=k,created_at='2026-01-01T00:00:00',
                                                  **v['source']) for k,v in gold.items()],
                                     notified={gold['last']['reminder'][2]},operation_id='seed')
                store.repository.commit_memo('memoCreate',dict(content='fixture',operation='b'*32,
                    epoch=self.old['epoch'],expectedRevision=0))
        with closing(sqlite3.connect(self.source)) as src:
            original = snapshot(src)
        with open_time_storage(StartupOptions(self.m.root),approve) as repo:
            for key in gold:
                self.assertEqual(repo.get_event(key).fields['title'],key)
            self.assertNotEqual(repo.revision().epoch,self.old['epoch'])
        with closing(sqlite3.connect(self.m.root/self.m._read()['database'])) as active:
            current = snapshot(active)
        for table, rows in original.items():
            if table not in ('schema_migrations','events'):
                self.assertEqual(current[table],rows,table)

    def test_startup_resumes_only_approved_gate(self):
        gate = self.interrupt('TIME_PLACED')
        with open_time_storage(StartupOptions(self.m.root),self.fail) as repo:
            self.assertEqual(repo.revision().epoch,gate['epoch'])

    def test_failure_publishing_active_keeps_gate(self):
        gate = self.interrupt('TIME_PLACED')
        with patch('desktop_calendar.storage.calendar_storage_lifecycle.os.replace',
                   side_effect=OSError('no space')), self.assertRaisesRegex(OSError,'no space'):
            self.m.resume_time_migration()
        self.blocked()
        self.assertEqual(self.m.resume_time_migration()['epoch'],gate['epoch'])

    def test_process_death_twice_and_active_ack_loss(self):
        code = """import sys,os
from desktop_calendar.storage.calendar_storage_lifecycle import StorageLifecycle
m=StorageLifecycle(sys.argv[1],isolated=True,checkpoint=lambda p:os._exit(74) if p==sys.argv[2] else None)
if m._read()['state']=='ACTIVE':m.migrate_time(lambda _:True)
else:m.resume_time_migration()
"""
        for step in ['RECOVERY_REQUIRED','JOURNALS_RETIRED','TOOLS_RETIRED','TIME_PLACED','ACTIVE']:
            proc = subprocess.run([sys.executable,'-B','-c',code,str(self.m.root),step],timeout=25)
            self.assertEqual(proc.returncode,74,step)
            if step!='ACTIVE':
                self.blocked()
        with self.m.lease() as lease, closing(TimeRepository.open_active(self.m,lease,caller='desktop')) as repo:
            self.assertEqual(repo.revision().epoch,self.m._read()['epoch'])
        with self.assertRaises(LifecycleError):
            self.m.resume_time_migration()

    def test_journals_and_grants_no_resurrection(self):
        folder = self.m.root/'ai-assistant'
        protector = UserProtection()
        journals = []
        for parent in (folder,folder/('epoch-'+'a'*32)):
            j = ChatJournal(parent/'sessions.sqlite3',protector)
            j.put('operation','o','owner',dict(status='ready'))
            j.put('operation','done','owner',dict(status='committed'))
            journals.append(j)
        path = folder/'integration.dpapi'
        op = 'a'*32
        grant = dict(secret='fake-private-key',records={op:dict(key='demo')})
        path.write_bytes(protector.encrypt(encode(dict(version=1,agent=False,
            profile=[str(path.resolve()),self.old['epoch']],grants={'client':grant}))))
        gate = self.interrupt('TOOLS_RETIRED')
        for j in journals:
            self.assertEqual(j.get('operation','o','owner')['status'],'cancelled')
            self.assertEqual(j.get('operation','done','owner')['status'],'committed')
        self.assertNotIn(b'fake-private-key',protector.decrypt(path.read_bytes()))
        active = self.m.resume_time_migration()
        self.assertEqual(gate['epoch'],active['epoch'])
        self.assertEqual(load_integration(folder,protector,active['epoch']),(False,{}, {_fingerprint(op)}))

    def test_remote_evidence_changed(self):
        j = ChatJournal(self.m.root/'ai-assistant'/'wechat-jobs.sqlite3',UserProtection())
        j.put('task','job','owner',dict(status='committed'))
        self.interrupt('TIME_PLACED')
        j.put('task','job','owner',dict(status='ready'))
        with self.assertRaisesRegex(LifecycleError,'delivery_changed'):
            self.m.resume_time_migration()
        self.blocked()

    def test_journal_missing(self):
        path = self.m.root/'ai-assistant'/'sessions.sqlite3'
        ChatJournal(path,UserProtection()).put('operation','old','owner',dict(status='ready'))
        self.interrupt('RECOVERY_REQUIRED')
        path.parent.rename(self.m.root/'missing-journals')
        with self.assertRaisesRegex(LifecycleError,'auxiliary_inventory'):
            self.m.resume_time_migration()
        self.blocked()

    def test_replaced_target_after_placement(self):
        gate = self.interrupt('TIME_PLACED')
        path = self.m.root/gate['database']
        saved = path.rename(path.with_suffix('.original'))
        path.write_bytes(saved.read_bytes())
        with self.assertRaisesRegex(LifecycleError,'candidate_changed'):
            self.m.resume_time_migration()
        self.blocked()

    def test_ambiguous_or_missing_target(self):
        gate = self.interrupt('RECOVERY_REQUIRED')
        path = self.m.root/gate['database']
        path.write_bytes(b'foreign')
        with self.assertRaisesRegex(LifecycleError,'ambiguous'):
            self.m.resume_time_migration()
        self.assertEqual(path.read_bytes(),b'foreign')
        self.blocked()

    def test_gate_tamper_and_snapshot_loss(self):
        gate = self.interrupt('RECOVERY_REQUIRED')
        self.m._write(dict(gate,stage='../other'))
        with self.assertRaisesRegex(LifecycleError,'time_authority'):
            self.m.resume_time_migration()
        self.m._write(gate)
        (self.m.root/'upgrade-snapshots'/gate['upgrade_snapshot']/'manifest.json').write_bytes(b'{}')
        with self.assertRaises(LifecycleError):
            self.m.resume_time_migration()
        self.blocked()

    def test_source_changed_after_gate(self):
        self.interrupt('RECOVERY_REQUIRED')
        with closing(sqlite3.connect(self.source)) as db, db:
            db.execute('UPDATE calendars SET revision=revision+1')
        with self.assertRaisesRegex(LifecycleError,'source_changed'):
            self.m.resume_time_migration()
        self.assertEqual(self.m._read()['state'],'RECOVERY_REQUIRED')

    def test_disaster_restore_cannot_replace_time_gate_or_active(self):
        from desktop_calendar.storage.calendar_disaster_recovery import disaster_restore
        backup = self.m.root/'historic.dcalbackup'
        self.m.backup(backup)
        def rejected():
            before = {p:digest(p) for p in self.m.root.rglob('*') if p.is_file()}
            with self.assertRaisesRegex(LifecycleError,'proven_schema1'):
                disaster_restore(self.m,backup,authorize_replacement=True,reminder_replay_reviewed=True)
            self.assertEqual(before,{p:digest(p) for p in self.m.root.rglob('*') if p.is_file()})
        self.interrupt('RECOVERY_REQUIRED')
        rejected()
        def stop(point):
            if point=='TIME_PLACED':
                raise InterruptedError()
        with patch.object(self.m,'checkpoint',stop), self.assertRaises(InterruptedError):
            self.m.resume_time_migration()
        rejected()
        self.m.resume_time_migration()
        rejected()
        self.m.state_path.write_bytes(b'torn')
        rejected()
