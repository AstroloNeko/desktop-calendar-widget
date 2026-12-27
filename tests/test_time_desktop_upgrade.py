"""C5-D private desktop admission. Disposable profiles, no window or OS service."""
from io import BytesIO
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from desktop_calendar.storage.calendar_storage_lifecycle import LifecycleError, digest
from desktop_calendar.storage.upgrade_snapshot import verify_snapshot
from desktop_storage_startup import StartupOptions
import test_time_runtime as fixture
from test_time_desktop_owner import backend, product_backend


def frame(n, method, **params):
    return (json.dumps(dict(jsonrpc='2.0', id=n, method=method, params=params))+'\n').encode()


def messages(output):
    return list(map(json.loads, output.getvalue().splitlines()))


def reply(output, n):
    return next(m for m in messages(output) if m.get('id') == n)


class DesktopUpgrade(unittest.TestCase):
    setUp = fixture.RuntimeTests.setUp

    def serve(self, frames, *, path=None, zone='Asia/Shanghai', **options):
        output = BytesIO()
        source = Mock()
        source.readline.side_effect = iter(frames(output))
        with patch.object(backend, 'BridgeRuntime', side_effect=AssertionError('second owner')):
            product_backend.serve_desktop(source, output, isolated_directory=path or self.root,
                                          zone=zone, review_upgrade=True, **options)
        return output

    def test_decline_eof_and_wrong_approval_cannot_advance(self):
        m = StartupOptions(self.root).manager()
        before = m._read()
        path = self.root/before['database']
        original = digest(path)
        for answer in (b'cancel\n', b'', b'upgrade-sqlite\n', frame(1,'hello',version=1)):
            with self.subTest(answer=answer):
                output = self.serve(lambda _: [answer])
                self.assertEqual(messages(output)[0]['method'],'storage.timeReview')
                self.assertEqual(reply(output,0)['error']['message'],'migration_cancelled')
                self.assertEqual(len(messages(output)),2)
                self.assertEqual(m._read(),before)
                self.assertEqual(digest(path),original)
        self.assertFalse((self.root/'upgrade-snapshots').exists())

    def test_upgrade_holds_one_lease_and_restart_keeps_epoch_and_event(self):
        m = StartupOptions(self.root).manager()
        before = m._read()
        source = self.root/before['database']
        original = digest(source)
        def stream(out):
            ask, = messages(out)
            self.assertEqual(ask['method'],'storage.timeReview')
            self.assertEqual(Path(ask['params']['source']),source)
            with self.assertRaisesRegex(LifecycleError,'directory_busy'),m.lease():
                self.fail()
            yield b'upgrade-time-v2\n'
            self.assertTrue(reply(out,0)['result'])
            with self.assertRaisesRegex(LifecycleError,'directory_busy'),m.lease():
                self.fail()
            yield frame(1,'hello',version=1)
            hello = reply(out,1)['result']
            self.assertEqual(hello['contract'],2)
            yield frame(2,'timeEditorRead',cursor=hello['cursor'],eventId='old')
            yield frame(3,'shutdown')
        out = self.serve(stream)
        current = m._read()
        self.assertEqual(reply(out,2)['result']['draft']['title'],'Legacy')
        self.assertNotEqual(current['epoch'],before['epoch'])
        self.assertEqual(current['state'],'ACTIVE')
        self.assertEqual(digest(source),original)
        snap = self.root/'upgrade-snapshots'/current['upgrade_snapshot']
        self.assertEqual(verify_snapshot(snap,self.root)['purpose'],'migration')
        out = self.serve(lambda _: [frame(1,'hello',version=1),frame(2,'shutdown')])
        self.assertEqual(reply(out,1)['result']['cursor']['epoch'],current['epoch'])
        self.assertEqual(m._read(),current)
        self.assertFalse(any('method' in msg for msg in messages(out)))

    def test_fresh_install_is_distinct_from_unrecognized_or_busy_profile(self):
        fresh = self.root.parent/'new'
        out = self.serve(lambda _: [frame(1,'hello',version=1),frame(2,'shutdown')],path=fresh)
        self.assertEqual(messages(out)[0].get('result'),True)
        self.assertEqual(reply(out,1)['result']['contract'],2)
        unknown = self.root.parent/'unknown'
        unknown.mkdir()
        (unknown/'other.sqlite3').write_bytes(b'unmanaged')
        failure = self.serve(lambda _: [],path=unknown)
        self.assertIn('error',reply(failure,0))
        self.assertFalse((unknown/'storage-state.json').exists())
        with StartupOptions(self.root).manager().lease():
            busy = self.serve(lambda _: [])
            self.assertEqual(reply(busy,0)['error']['message'],'directory_busy')

    def test_json_approval_is_not_time_approval(self):
        root = self.root.parent/'legacy'
        root.mkdir()
        file = root/'calendar_data.json'
        data = json.loads((Path(__file__).parent/'fixtures/schema8_v0102.json').read_text(encoding='utf8'))
        file.write_text(json.dumps(data['document']),encoding='utf8')
        original = digest(file)
        cancelled = self.serve(lambda _: [b'cancel\n'],path=root)
        self.assertEqual(reply(cancelled,0)['error']['message'],'migration_cancelled')
        self.assertFalse((root/'storage-state.json').exists())
        out = self.serve(lambda _: [b'upgrade-sqlite\n',b'cancel\n'],path=root)
        self.assertEqual([r.get('method') for r in messages(out)],['storage.review','storage.timeReview',None])
        self.assertEqual(reply(out,0)['error']['message'],'migration_cancelled')
        m = StartupOptions(root).manager()
        self.assertEqual(m._read()['identity']['schema'],1)
        out = self.serve(lambda _: [b'upgrade-time-v2\n',frame(1,'hello',version=1),frame(2,'shutdown')],path=root)
        self.assertTrue(reply(out,0)['result'])
        self.assertEqual(m._read()['identity']['schema'],2)
        self.assertEqual(digest(file),original)

    def test_source_change_after_review_never_reaches_hello(self):
        m = StartupOptions(self.root).manager()
        original = m._read()
        def stream(out):
            self.assertEqual(messages(out)[0]['method'],'storage.timeReview')
            m._write(dict(original,epoch='b'*32))
            yield b'upgrade-time-v2\n'
        result = self.serve(stream)
        self.assertIn('error',reply(result,0))
        self.assertEqual(m._read()['database'],original['database'])
        self.assertFalse((self.root/'upgrade-snapshots').exists())

    def test_interrupted_legacy_publication_still_requires_separate_time_consent(self):
        data = json.loads((Path(__file__).parent/'fixtures/schema8_v0102.json').read_text(encoding='utf8'))
        for point in ('STAGED','PLACED','ACTIVE'):
            with self.subTest(interrupted=point):
                root = self.root.parent/point
                root.mkdir()
                file = root/'calendar_data.json'
                file.write_text(json.dumps(data['document']),encoding='utf8')
                saved = digest(file)
                m = StartupOptions(root).manager()
                def interrupt(step):
                    if step == point:
                        raise InterruptedError(point)
                with patch.object(m,'checkpoint',interrupt), self.assertRaises(InterruptedError):
                    m.migrate(expected_source_hash=saved,expected_identity=file.stat())
                state = m._read()
                source = root/state['database']
                out = self.serve(lambda _:[b'cancel\n'],path=root)
                self.assertEqual(messages(out)[0].get('method'),'storage.timeReview',messages(out))
                self.assertEqual(reply(out,0)['error']['message'],'migration_cancelled')
                self.assertEqual(m._read()['epoch'],state['epoch'])
                self.assertEqual(m._read()['identity']['schema'],1)
                self.assertEqual(digest(source),state['database_hash'])
                self.assertEqual(source.stat().st_nlink,1)
                self.assertEqual(digest(file),saved)
                out = self.serve(lambda _: [b'upgrade-time-v2\n',frame(1,'hello',version=1),
                                             frame(2,'shutdown')],path=root)
                self.assertEqual(reply(out,1)['result']['contract'],2)
                self.assertEqual(digest(source),state['database_hash'])

    def test_ambiguous_legacy_publication_preserves_every_file(self):
        for issue in ('replaced', 'third-link', 'pending-log', 'changed-json', 'lost-snapshot'):
            with self.subTest(issue=issue):
                root = self.root.parent/issue
                m = StartupOptions(root).manager()
                source = root/'calendar_data.json'
                data = json.loads((Path(__file__).parent/'fixtures/schema8_v0102.json').read_text(encoding='utf8'))
                source.write_text(json.dumps(data['document']),encoding='utf8')
                def interrupt(step):
                    if step == 'ACTIVE':
                        raise InterruptedError(step)
                with patch.object(m,'checkpoint',interrupt), self.assertRaises(InterruptedError):
                    m.migrate()
                state = m._read()
                candidate = root/state['candidate']
                final = root/state['database']
                self.assertTrue(candidate.samefile(final))
                files = [source, final, candidate]
                if issue == 'replaced':
                    other = root/'different.sqlite3'
                    other.write_bytes(candidate.read_bytes())
                    other.replace(candidate)
                elif issue == 'third-link':
                    alias = root/'unrelated.sqlite3'
                    alias.hardlink_to(final)
                    files.append(alias)
                elif issue == 'pending-log':
                    log = candidate.with_name(candidate.name+'-journal')
                    log.write_bytes(b'synthetic pending pages')
                    files.append(log)
                elif issue == 'changed-json':
                    source.write_bytes(source.read_bytes()+b' ')
                else:
                    snap = root/'upgrade-snapshots'/state['upgrade_snapshot']
                    snap.rename(snap.with_name('unavailable'))
                before = [(p.stat().st_ino,p.stat().st_nlink,digest(p)) for p in files]
                out = self.serve(lambda _:[],path=root)
                self.assertEqual(len(messages(out)),1)
                self.assertIn('error',reply(out,0))
                self.assertEqual(m._read(),state)
                self.assertEqual(before,[(p.stat().st_ino,p.stat().st_nlink,digest(p)) for p in files])

    def test_candidate_swapped_during_publish_is_not_removed(self):
        m = StartupOptions(self.root.parent/'interrupted').manager()
        def swap(step):
            if step == 'ACTIVE':
                state = m._read()
                other = m.root/'other'
                other.write_bytes(b'unrelated synthetic file')
                other.replace(m.root/state['candidate'])
        with m.lease(),patch.object(m,'checkpoint',swap),self.assertRaisesRegex(LifecycleError,'ambiguous_publication_links'):
            m._initialize_desktop()
        state = m._read()
        self.assertEqual((m.root/state['candidate']).read_bytes(),b'unrelated synthetic file')
        self.assertEqual(digest(m.root/state['database']),state['database_hash'])

    def test_interrupt_after_publication_recovers_only_approved_candidate(self):
        manager = StartupOptions(self.root).manager()
        def interrupt(step):
            if step == 'TIME_PLACED':
                raise OSError('synthetic interruption')
        with patch.object(StartupOptions,'manager',return_value=manager),patch.object(manager,'checkpoint',interrupt):
            out = self.serve(lambda _: [b'upgrade-time-v2\n'])
        self.assertIn('error',reply(out,0))
        pending = manager._read()
        self.assertEqual(pending['state'],'RECOVERY_REQUIRED')
        out = self.serve(lambda _: [frame(1,'hello',version=1),frame(2,'shutdown')])
        self.assertTrue(messages(out)[0]['result'])
        self.assertEqual(reply(out,1)['result']['cursor']['epoch'],pending['epoch'])
        self.assertEqual(manager._read()['state'],'ACTIVE')

    def test_invalid_zone_and_packaged_injection_fail_before_migration(self):
        before = StartupOptions(self.root).manager()._read()
        out = self.serve(lambda _: [],zone='Invalid/Zone')
        self.assertIn('error',reply(out,0))
        self.assertEqual(StartupOptions(self.root).manager()._read(),before)
        with patch.object(sys,'frozen',True,create=True):
            with self.assertRaisesRegex(ValueError,'isolated_copy_required'):
                self.serve(lambda _: [])
            with self.assertRaisesRegex(ValueError,'invalid_desktop_startup'):
                product_backend.serve_desktop(BytesIO(),BytesIO(),executable='x',review_upgrade=True)

    def test_orphan_time_stage_beside_json_is_not_a_new_profile(self):
        root = self.root.parent/'orphan'
        (root/'time-stage-incomplete').mkdir(parents=True)
        data = json.loads((Path(__file__).parent/'fixtures/schema8_v0102.json').read_text(encoding='utf8'))
        (root/'calendar_data.json').write_text(json.dumps(data['document']), encoding='utf8')
        out = self.serve(lambda _: [], path=root)
        self.assertIn('error', reply(out,0))
        self.assertFalse((root/'storage-state.json').exists())

    def export(self):
        path = self.root.parent/'test.dcalbackup'
        out = self.serve(lambda _: [b'upgrade-time-v2\n', frame(1,'hello',version=1),
                                     frame(2,'backupTo',path=str(path)), frame(3,'shutdown')])
        self.assertEqual(reply(out,2).get('result'),True,reply(out,2))
        return path

    def test_export_and_apply_restore_retire_previous_owner_under_lease(self):
        from desktop_calendar.storage.calendar_sqlite_backup import read_container
        m = StartupOptions(self.root).manager()
        path = self.export()
        self.assertEqual(read_container(path,allow_time=True)[0]['format_version'],3)
        original = m._read()
        saved = digest(path)
        def stream(out):
            yield frame(1,'hello',version=1)
            cursor = reply(out,1)['result']['cursor']
            yield frame(2,'backupTo',path=str(path))
            self.assertIn('error',reply(out,2))
            self.assertEqual(digest(path),saved)
            yield frame(3,'timeEditorRead',cursor=cursor,eventId='old')
            draft = dict(reply(out,3)['result']['draft'], title='Edited')
            yield frame(4,'timeEditorSave',cursor=cursor,eventId='old',draft=draft,operation=uuid4().hex)
            self.assertIn('result',reply(out,4))
            yield frame(5,'storageReview',action='restore',path=str(path))
            self.assertEqual(reply(out,5)['result']['timeSchema'],2)
            yield frame(6,'storageApply')
            self.fail('retired owner still reading')
        def locked(step):
            if step == 'TIME_PLACED':
                with self.assertRaisesRegex(LifecycleError,'directory_busy'), m.lease():
                    self.fail()
        with patch.object(StartupOptions,'manager',return_value=m), patch.object(m,'checkpoint',locked):
            out = self.serve(stream)
        self.assertEqual(reply(out,6).get('result'),True,reply(out,6))
        restored = m._read()
        self.assertNotEqual(restored['epoch'],original['epoch'])
        self.assertEqual(restored['previous_database'],original['database'])
        self.assertEqual(restored['restore_hash'],saved)
        def reopen(out):
            yield frame(1,'hello',version=1)
            yield frame(2,'timeEditorRead',cursor=reply(out,1)['result']['cursor'],eventId='old')
            yield frame(3,'shutdown')
        self.assertEqual(reply(self.serve(reopen),2)['result']['draft']['title'],'Legacy')

    def test_review_fences_replaced_file_same_bytes_and_independent_memo_edits(self):
        path = self.export()
        m = StartupOptions(self.root).manager()
        original = m._read()
        def changed(out):
            yield frame(1,'hello',version=1)
            yield frame(2,'storageReview',action='restore',path=str(path))
            self.assertIn('result',reply(out,2))
            other = path.with_suffix('.tmp')
            other.write_bytes(path.read_bytes())
            other.replace(path)
            yield frame(3,'storageApply')
        self.assertEqual(reply(self.serve(changed),3)['error']['message'],'backup_changed_since_review')
        def memo(out):
            yield frame(1,'hello',version=1)
            yield frame(2,'storageReview',action='restore',path=str(path))
            yield frame(3,'memoState')
            state = reply(out,3)['result']
            yield frame(4,'memoCreate',session=state['session'],epoch=state['epoch'],operation=uuid4().hex,
                        expectedRevision=state['revision'],content='synthetic')
            self.assertIn('result',reply(out,4))
            yield frame(5,'storageApply')
        self.assertEqual(reply(self.serve(memo),5)['error']['message'],'profile_changed_since_review')
        self.assertEqual(m._read(),original)
        out = self.serve(lambda _: [frame(1,'hello',version=1),frame(2,'memoState'),frame(3,'shutdown')])
        self.assertEqual(reply(out,2)['result']['items'][0]['content'],'synthetic')

    def test_failed_review_clears_previous_ticket_and_import_requires_empty(self):
        path = self.export()
        data = json.loads((Path(__file__).parent/'fixtures/schema8_v0102.json').read_text(encoding='utf8'))
        legacy = self.root.parent/'legacy.json'
        legacy.write_text(json.dumps(data['document']),encoding='utf8')
        saved = digest(legacy)
        out = self.serve(lambda _: [frame(1,'hello',version=1),
            frame(2,'storageReview',action='restore',path=str(path)),
            frame(3,'storageReview',action='import',path=str(legacy)),frame(4,'storageApply'),frame(5,'shutdown')])
        self.assertIn('result',reply(out,2))
        self.assertIn('需要空的 SQLite 档案',reply(out,3)['error']['message'])
        self.assertEqual(reply(out,4)['error']['message'],'storage_review_required')
        fresh = self.root.parent/'fresh'
        out = self.serve(lambda _: [frame(1,'hello',version=1),
            frame(2,'storageReview',action='import',path=str(legacy)),frame(3,'storageApply')],path=fresh)
        self.assertIn('result',reply(out,2))
        self.assertEqual(reply(out,3).get('result'),True,reply(out,3))
        self.assertEqual(StartupOptions(fresh).manager()._read()['restore_hash'],saved)
        self.assertEqual(digest(legacy),saved)

    def test_v1_backup_interrupt_resumes_without_another_approval(self):
        m = StartupOptions(self.root).manager()
        path = self.root.parent/'old.dcalbackup'
        m.backup(path)
        def interrupt(step):
            if step == 'TIME_PLACED':
                raise OSError('synthetic interruption')
        self.export()
        with patch.object(StartupOptions,'manager',return_value=m), patch.object(m,'checkpoint',interrupt):
            out = self.serve(lambda _: [frame(1,'hello',version=1),
                frame(2,'storageReview',action='restore',path=str(path)), frame(3,'storageApply')])
        self.assertEqual(reply(out,3)['error']['code'],-32603)
        pending = m._read()
        self.assertEqual(pending['state'],'RECOVERY_REQUIRED')
        self.assertEqual(pending['restore_hash'],digest(path))
        out = self.serve(lambda _: [frame(1,'hello',version=1),frame(2,'shutdown')])
        self.assertEqual(reply(out,1)['result']['cursor']['epoch'],pending['epoch'])
        self.assertEqual(m._read()['state'],'ACTIVE')

    def test_receipt_arriving_at_shutdown_blocks_restore_and_survives_restart(self):
        from queue import Queue
        from desktop_calendar.reminders.time_delivery import TimeDelivery
        path = self.export()
        with fixture.RuntimeTests.runtime(self) as rt:
            fixture.RuntimeTests.add(self,rt)
        driver = TimeDelivery(Mock(events=Queue()), clock=lambda: self.now)
        m = StartupOptions(self.root).manager()
        active = m._read()
        def stream(out):
            yield frame(1,'hello',version=1)
            driver.tick()
            notice, = [c.args[0] for c in driver.windows.send.call_args_list if c.args[0].event_id=='task']
            yield frame(2,'storageReview',action='restore',path=str(path))
            self.assertIn('result',reply(out,2))
            driver.windows.close.side_effect = lambda: driver.windows.events.put(
                ('notice_delivery', (notice.key,notice.attempt,'submitted','')))
            yield frame(3,'storageApply')
        out = self.serve(stream,time_delivery=driver)
        self.assertEqual(reply(out,3)['error']['message'],'profile_changed_since_review')
        self.assertEqual(m._read(),active)
        with fixture.RuntimeTests.runtime(self) as rt:
            self.assertEqual(rt.snapshot['ledger']['deliveries'][rt.plans['task'].key]['status'],'accepted')
            rt.reminder_tick(self.now)
            self.assertEqual(self.sent,[])
        rejected = self.serve(lambda _: [frame(1,'hello',version=1),
            frame(2,'storageReview',action='restore',path=str(path)),frame(3,'storageApply')])
        self.assertEqual(reply(rejected,3)['error']['message'],'delivery_review_required')
        self.assertEqual(m._read(),active)

    def test_changed_bytes_abort_without_publishing_new_authority(self):
        from desktop_calendar.storage.calendar_sqlite_backup import read_container
        path = self.export()
        m = StartupOptions(self.root).manager()
        active = m._read()
        saved = digest(path)
        def change(out):
            yield frame(1,'hello',version=1)
            yield frame(2,'storageReview',action='restore',path=str(path))
            self.assertIn('result',reply(out,2))
            with path.open('ab') as selected:
                selected.write(b'changed')
            yield frame(3,'storageApply')
        self.assertEqual(reply(self.serve(change),3)['error']['message'],'backup_changed_since_review')
        with self.assertRaisesRegex(LifecycleError,'backup_changed_since_review'):
            read_container(path,allow_time=True,expected_sha256=saved)
        self.assertEqual(m._read(),active)
