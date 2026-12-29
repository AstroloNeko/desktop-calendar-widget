"""Installed startup contract on a disposable profile, with no native or remote calls."""
from contextlib import closing
from io import BytesIO
import json
import os
from pathlib import Path
from queue import Queue
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from calendar_core import Event, Store
from desktop_calendar.remote_service import RemoteWorker
from desktop_calendar.reminders.time_delivery import TimeDelivery
from desktop_calendar.storage.calendar_storage_lifecycle import StorageLifecycle, digest
from desktop_calendar.storage.time_activation import InstalledTimeStorage
from desktop_calendar.storage.upgrade_snapshot import verify_snapshot
from desktop_calendar.updates.update_storage_guard import check_directory, release_metadata
from test_calendar_runtime import EphemeralProtection
from test_time_desktop_owner import backend, product_backend
from test_time_desktop_upgrade import frame, messages, reply
from tools.write_storage_metadata import write
from version import __version__


def newer_patch(offset=1):
    series, patch_number = __version__.rsplit('.', 1)
    return f'{series}.{int(patch_number) + offset}'


class PackagedTimeTests(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = base/'roaming'/'DesktopCalendar'
        self.install = base/'application'
        self.window = self.install/'DesktopCalendar.exe'
        runtime = self.install/'_internal'/'CalendarRuntime'/'CalendarRuntime.exe'
        runtime.parent.mkdir(parents=True)
        for path in (self.window, runtime):
            path.write_bytes(b'test placeholder')
        # Keep the installed metadata and the updater's import-time version in sync.
        write(self.install, __version__)
        self.enterContext(patch.dict(os.environ, APPDATA=str(self.root.parent),
            LOCALAPPDATA=str(base/'local'), DESKTOP_CALENDAR_BRIEF_ZONE='Asia/Shanghai'))
        for module in ('calendar_core', 'desktop_storage_startup',
                       'desktop_calendar.storage.calendar_storage_lifecycle',
                       'desktop_calendar.storage.time_repository', 'desktop_calendar.storage.time_activation'):
            self.enterContext(patch(module+'.DATA_DIR', self.root))
        self.enterContext(patch.object(product_backend, 'DATA_FILE', self.root/'calendar_data.json'))
        self.enterContext(patch.object(sys, 'frozen', True, create=True))
        self.enterContext(patch.object(sys, '_MEIPASS', str(runtime.parent), create=True))
        self.enterContext(patch.object(sys, 'executable', str(runtime)))
        self.enterContext(patch.object(backend, 'BridgeRuntime', side_effect=AssertionError('legacy owner')))
        self.enterContext(patch.object(RemoteWorker, '_run', lambda worker: None))
        self.enterContext(patch.object(TimeDelivery, '_run', lambda delivery: delivery.stop.wait()))
        self.enterContext(patch('desktop_calendar.user_protection.UserProtection', return_value=EphemeralProtection()))
        self.native = self.enterContext(patch.object(product_backend, 'WindowsNotificationBackend'))
        self.native.return_value = Mock(events=Queue())
        self.network = Mock(side_effect=AssertionError('no network'))
        for service in ('remote_transport.Client', 'remote_notifications.NotificationListener',
                        'remote_cloud.activate_binding', 'remote_service.test_connection', 'weather.fetch',
                        'updates.update_manager.check_for_update', 'assistant.llm_provider.DeepSeekProvider.complete'):
            self.enterContext(patch('desktop_calendar.'+service, self.network))
        self.addCleanup(self.network.assert_not_called)

    @property
    def manager(self):
        return StorageLifecycle(self.root, existing_only=True)

    def legacy(self):
        manager = StorageLifecycle(self.root, migration_authorized=True)
        with manager.lease():
            state = manager._initialize_desktop()
            store = Store(self.root/state['database'])
            with closing(store.repository):
                store._commit_fields(events=[Event('old','Synthetic','2027-01-01T09:00')],operation_id='seed')
        return self.manager._read()

    def pipe(self, answers=b'', read=False):
        out, source = BytesIO(), Mock()
        def frames():
            yield from answers.splitlines(keepends=True)
            yield frame(1,'hello',version=1)
            if read:
                yield frame(2,'timeEditorRead',cursor=reply(out,1)['result']['cursor'],eventId='old')
            yield frame(3,'shutdown')
        source.readline.side_effect = frames()
        product_backend.run_packaged(source, out, self.window, '--desktop-stdio')
        return out

    def test_unreviewed_pipe_and_wrong_host_are_rejected_before_initialization(self):
        with self.assertRaisesRegex(ValueError, 'storage_review_required'):
            product_backend.run_packaged(BytesIO(), BytesIO(), self.window, '--stdio')
        with patch.object(sys, 'executable', str(self.window)):
            self.assertEqual(reply(self.pipe(),0)['error']['message'],'invalid_time_installation')
        self.assertFalse(self.root.exists())

    def test_compiled_version_and_exact_transition_required(self):
        self.assertEqual(set(release_metadata('0.17.0')), {'app-version.txt','storage-capabilities.json'})
        self.assertEqual(check_directory(self.install,time_schema=True),__version__)
        with patch('version.__version__',newer_patch()):
            self.assertEqual(reply(self.pipe(),0)['error']['message'],'invalid_time_installation')
        marker = self.install/'storage-transition.json'
        marker.write_text('{}', encoding='ascii')
        self.assertEqual(reply(self.pipe(),0)['error']['message'],'storage_transition_invalid')
        marker.unlink()
        self.assertEqual(reply(self.pipe(),0)['error']['message'],'storage_transition_invalid')
        self.assertFalse(self.root.exists())

    def test_zone_validation_precedes_profile_creation_or_conversion(self):
        for key in ('', 'not/a/zone'):
            with patch.dict(os.environ, DESKTOP_CALENDAR_BRIEF_ZONE=key):
                self.assertEqual(reply(self.pipe(),0)['error']['message'],'timezone_data_unavailable')
        self.assertFalse(self.root.exists())

    def test_fresh_and_reopen(self):
        out = self.pipe()
        self.assertTrue(reply(out,0)['result'])
        self.assertEqual(reply(out,1)['result']['contract'],2)
        state = self.manager._read()
        self.assertEqual(state['identity']['schema'],2)
        self.native.return_value.close.assert_called()
        self.native.return_value = Mock(events=Queue())
        self.assertEqual(reply(self.pipe(),1)['result']['cursor']['epoch'],state['epoch'])
        self.native.return_value.close.assert_called()

    def test_refuse_then_upgrade_and_read_existing_event(self):
        old = self.legacy()
        path = self.root/old['database']
        before = digest(path)
        out = self.pipe(b'cancel\n')
        self.assertEqual(reply(out,0)['error']['message'],'migration_cancelled')
        self.assertEqual(self.manager._read(),old)
        out = self.pipe(b'upgrade-time-v2\n',read=True)
        self.assertEqual(messages(out)[0]['method'],'storage.timeReview')
        self.assertTrue(reply(out,0)['result'])
        self.assertEqual(reply(out,2)['result']['draft']['title'],'Synthetic')
        current = self.manager._read()
        self.assertNotEqual(old['epoch'],current['epoch'])
        self.assertEqual(digest(path),before)
        snap = self.root/'upgrade-snapshots'/current['upgrade_snapshot']
        self.assertEqual(verify_snapshot(snap,self.root)['purpose'],'migration')
        self.assertEqual(reply(self.pipe(read=True),2)['result']['draft']['title'],'Synthetic')

    def test_json_and_time_consent_are_separate(self):
        self.root.mkdir(parents=True)
        original = self.root/'calendar_data.json'
        data = json.loads((Path(__file__).parent/'fixtures/schema8_v0102.json').read_text(encoding='utf8'))
        original.write_text(json.dumps(data['document']),encoding='utf8')
        before = digest(original)
        out = self.pipe(b'upgrade-sqlite\ncancel\n')
        self.assertEqual([m.get('method') for m in messages(out)],['storage.review','storage.timeReview',None])
        self.assertEqual(reply(out,0)['error']['message'],'migration_cancelled')
        self.assertEqual(self.manager._read()['identity']['schema'],1)
        self.assertTrue(reply(self.pipe(b'upgrade-time-v2\n'),0)['result'])
        self.assertEqual(self.manager._read()['identity']['schema'],2)
        self.assertEqual(digest(original),before)

    def test_only_checked_compatible_package_can_be_staged_from_the_installed_owner(self):
        from desktop_calendar.updates.update_manager import UpdateInfo
        update = UpdateInfo('v'+newer_patch(),newer_patch(),'QA','','','','')
        archive = self.install.parent/'qa.zip'
        def package(version):
            with ZipFile(archive,'w') as z:
                for name, value in release_metadata(version).items():
                    z.writestr('DesktopCalendar/'+name, value)
                for name in ('DesktopCalendar.exe','DesktopCalendarUpdater.exe','_internal/test.txt'):
                    z.writestr('DesktopCalendar/'+name, b'MZ stub - never execute')
        inbox = Queue()
        source, output = Mock(), Mock()
        output.write.side_effect = lambda data: inbox.put(json.loads(data))
        def read(n):
            while True:
                row = inbox.get(timeout=10)
                if 'id' in row:
                    self.assertEqual(row['id'], n)
                    return row
        def frames():
            self.assertTrue(read(0)['result'])
            yield frame(1,'hello',version=1)
            self.assertEqual(read(1)['result']['contract'], 2)
            yield frame(2,'checkUpdate')
            self.assertTrue(read(2)['result']['newer'])
            yield frame(3,'stageUpdate',tag='v'+newer_patch(2))
            self.assertIn('error',read(3))
            download.assert_not_called()
            package('0.17.0')
            yield frame(4,'stageUpdate',tag=update.tag)
            self.assertIn('error',read(4))
            package(update.version)
            yield frame(5,'stageUpdate',tag=update.tag)
            path = Path(read(5)['result']['updater'])
            self.assertTrue(path.is_relative_to(self.install.parent))
            self.assertEqual(path.read_bytes(),b'MZ stub - never execute')
            yield frame(6,'stageUpdate',tag=update.tag)
            self.assertIn('error',read(6))
            self.assertEqual(download.call_count,2)
            yield frame(7,'shutdown')
        source.readline.side_effect = frames()
        with (patch('desktop_calendar.updates.update_manager.check_for_update', return_value=update),
              patch('desktop_calendar.updates.update_manager.download_update',return_value=archive) as download,
              patch('tempfile.tempdir',str(self.install.parent))):
            product_backend.run_packaged(source, output, self.window, '--desktop-stdio')
        self.assertTrue(read(7)['result']['stopped'])

    def test_interruption_after_publication_resumes_without_second_conversion(self):
        self.legacy()
        init = InstalledTimeStorage.__init__
        def interrupt(step):
            if step == 'TIME_PLACED':
                raise InterruptedError()
        def fault(manager):
            init(manager)
            manager.checkpoint = interrupt
        with patch.object(InstalledTimeStorage,'__init__',fault):
            self.assertIn('error',reply(self.pipe(b'upgrade-time-v2\n'),0))
        pending = self.manager._read()
        self.assertEqual(pending['state'],'RECOVERY_REQUIRED')
        self.assertEqual(reply(self.pipe(read=True),2)['result']['draft']['title'],'Synthetic')
        active = self.manager._read()
        self.assertEqual(active['state'],'ACTIVE')
        self.assertEqual(active['upgrade_snapshot'],pending['upgrade_snapshot'])
