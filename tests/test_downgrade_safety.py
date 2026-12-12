from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from calendar_core import Store, Event
from desktop_calendar.assistant.calendar_chat_sessions import ChatJournal
from desktop_calendar.assistant.llm_provider import AIConfiguration
from desktop_calendar.storage.authority_state import LifecycleError
from desktop_calendar.storage.downgrade_safety import prepare_database, check_auxiliary
from desktop_calendar.storage.sqlite_calendar_repository import SqliteCalendarRepository
from test_calendar_runtime import EphemeralProtection


class SafetyTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.live = self.root/'current.sqlite3'
        self.copy = self.root/'candidate.sqlite3'
        self.repo = Store(self.live, repository_factory=SqliteCalendarRepository).repository
        self.addCleanup(self.repo.close)
        self.event = Event('existing','old','2026-12-12T10:00')
        self.old = 'bridge:'+'a'*32+':original-001'
        self.epoch = 'b'*32

    def test_only_proven_snapshot_effect_gets_new_epoch_key(self):
        self.repo.apply_changes({'events':[self.event],'notified':set()},operation_id=self.old)
        self.repo.backup_to(self.copy)
        self.repo.apply_changes({'events':[]})
        prepare_database(self.copy,self.live,self.epoch)
        recovered = Store(self.copy,repository_factory=SqliteCalendarRepository).repository
        try:
            self.assertEqual(recovered.get_event('existing').title,'old')
            self.assertEqual(recovered.receipt('bridge:'+self.epoch+':original-001')['committed_revision'],1)
            self.assertTrue(recovered.receipt(self.old))
        finally:
            recovered.close()

    def test_post_snapshot_success_missing_from_target_is_not_aliased(self):
        self.repo.backup_to(self.copy)
        self.repo.apply_changes({'events':[self.event]},operation_id=self.old)
        with self.assertRaisesRegex(LifecycleError,'post_snapshot_bridge_operation'):
            prepare_database(self.copy,self.live,self.epoch)
        self.assertTrue(self.repo.receipt(self.old))
        with closing(sqlite3.connect(self.copy)) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM operation_receipts').fetchone(),(0,))

    def test_superseded_or_changed_effect_refused(self):
        self.repo.apply_changes({'events':[self.event]},operation_id=self.old)
        self.repo.apply_changes({'events':[]})
        self.repo.backup_to(self.copy)
        with self.assertRaisesRegex(LifecycleError,'unprovable_bridge_effect'):
            prepare_database(self.copy,self.live,self.epoch)

    def test_revoke_all_generations_without_losing_history_or_results(self):
        vault = EphemeralProtection()
        folder = self.root/'ai-assistant'
        config = AIConfiguration(folder,vault)
        config.save(config.defaults())
        paths = [folder, folder/('epoch-'+'e'*32),self.root/'runtime-json']
        for path in paths:
            journal = ChatJournal(path/'sessions.sqlite3',vault)
            journal.put('session','s','owner',dict(session_id='s',created_at=1,messages=['text'],pending='op'))
            journal.put('operation','op','owner',dict(status='ready'))
            journal.put('task','t','owner',dict(status='needs_clarification'))
            journal.put('operation','done','owner',dict(status='succeeded',result='original'))
        with self.assertRaises(KeyError):
            check_auxiliary(self.root,EphemeralProtection())
        check_auxiliary(self.root,vault,retire=True)
        for path in paths:
            journal = ChatJournal(path/'sessions.sqlite3',vault)
            self.assertEqual(journal.get('session','s','owner')['messages'],['text'])
            self.assertIsNone(journal.get('session','s','owner')['pending'])
            self.assertEqual(journal.get('operation','op','owner')['status'],'cancelled')
            self.assertEqual(journal.get('task','t','owner')['status'],'cancelled')
            self.assertEqual(journal.get('operation','done','owner')['result'],'original')

    def test_unresolved_delivery_and_remote_job_block(self):
        self.repo.backup_to(self.copy)
        self.repo.write_preferences({'native_reminder_state':{'batches':{'item':{'channels':{'qq':{'status':'dispatching'}}}}}})
        with self.assertRaisesRegex(LifecycleError,'notification_requires_review'):
            prepare_database(self.copy,self.live,self.epoch)
        vault = EphemeralProtection()
        journal = ChatJournal(self.root/'ai-assistant/wechat-jobs.sqlite3',vault)
        for state in ('received','executing','uncertain'):
            journal.put('wechat-job','job','server',dict(state=state,id='job'))
            with self.assertRaisesRegex(LifecycleError,'remote_job_requires_review'):
                check_auxiliary(self.root,vault,retire=True)
