import importlib.util
from concurrent.futures import ThreadPoolExecutor
import json
import queue
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
import urllib.request

from calendar_core import Event, Store
from desktop_calendar.bridge_chat import operation_card
from calendar_executor import SerialExecutor
from desktop_calendar.bridge_runtime import BridgeRuntime
from desktop_calendar.remote_service import RemoteWorker
from desktop_calendar.storage.calendar_storage_lifecycle import LifecycleError
from test_calendar_runtime import EphemeralProtection
from test_calendar_chat import ScriptedProvider, tool


class BridgeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name) / 'profile'
        self.changes = []
        self.provider = ScriptedProvider([])
        self.protector = EphemeralProtection()

    def open(self, **options):
        runtime = BridgeRuntime(self.directory, self.changes.append, provider=self.provider,
                                protector=self.protector, **options)
        self.addCleanup(runtime.stop)
        return runtime

    def test_binding_local_retry_and_unbind_write_outcomes(self):
        from desktop_calendar import bridge_binding as binding
        from desktop_calendar.remote_cloud import Binding
        r = self.open()
        core = r._core
        state = lambda: r.request('settingsState', {})
        url = 'https://fixture.invalid'
        start = lambda: binding.begin(r, {'url':url,'version':state()['version']})
        original, target = start()
        activated = Binding('device-one','fixture-local-token')
        r.request('saveAppearance',dict(version=state()['version'],payload='{"theme":"slate"}'))
        with patch.object(core.configuration,'save',side_effect=PermissionError()):
            receipt = binding.finish(r,original,target,activated)
            ticket = receipt['remote']['pendingSave']
            self.assertTrue(ticket)
            self.assertEqual(receipt['remote']['pendingUrl'],url)
            for _ in range(2):
                self.assertEqual(binding.retry(r,ticket)['bindingResult']['code'],'local_save')
            self.assertNotIn(activated.worker_token,str(receipt))
            with self.assertRaises(ValueError):
                r.request('saveRemote',dict(version=state()['version'],payload='{"remote_url":"https://other.invalid"}'))
            self.assertEqual(state()['remote']['pendingSave'],ticket)
            self.assertEqual(binding.unbind(r,state()['version'])['bindingResult']['code'],'local_save')
            self.assertEqual(state()['remote']['pendingSave'],ticket)
        r.request('saveRemote',dict(version=state()['version'],payload='{"remote_safety_check_minutes":10}'))
        self.assertEqual(state()['remote']['pendingSave'],ticket)
        self.assertTrue(binding.retry(r,ticket)['remote']['bound'])
        self.assertFalse(state()['remote']['pendingSave'])
        with patch.object(core.configuration,'save',side_effect=PermissionError()):
            receipt = binding.unbind(r,state()['version'])
            self.assertEqual(receipt['bindingResult']['code'],'local_save')
            self.assertTrue(receipt['remote']['bound'])
            self.assertEqual(core.configuration.load()['remote_token'],activated.worker_token)
        self.assertIn('cursor',r.request('health',{}))
        self.assertIn('items',r.request('day',{'date':'2026-12-01'}))
        original,target = start()
        replacement = Binding('device-two','different-local-token')
        core.save_remote_binding(url,replacement)
        self.assertEqual(binding.finish(r,original,target,activated)['bindingResult']['code'],'conflict')
        self.assertEqual(core.configuration.load()['remote_token'],replacement.worker_token)
        original,target = start()
        r.session_id = 'another-session'
        self.assertEqual(binding.finish(r,original,target,activated)['bindingResult']['code'],'conflict')
        save = core.configuration.save
        def after_replace(config):
            save(config)
            raise OSError('synthetic after replace')
        with patch.object(core.configuration,'save',side_effect=after_replace):
            receipt = binding.unbind(r,state()['version'])
            self.assertFalse(receipt['remote']['bound'])
            self.assertEqual(receipt['bindingResult']['code'],'')
        self.assertFalse(binding.unbind(r,state()['version'])['remote']['bound'])

    def test_windows_notification_receipt_and_activation(self):
        from datetime import datetime
        from queue import Queue
        backend = Mock(events=Queue())
        runtime = self.open(notification_backend=backend)
        day = '2026-12-06'
        event = runtime.request('create',dict(date=day,title='Synthetic',cursor=runtime.cursor(),
                                             operation='windows-activation-test'))['ids'][0]
        key = 'a'*64
        runtime.delivery_tests[key] = dict(channel='windows',status='pending')
        backend.events.put(('notice_delivery',(key,1,'failed','test failure')))
        runtime.on_notification = Mock()
        action = 'v=1&event='+event+'&plan='+key+'&action='
        for suffix in ('open','open','10'):
            backend.events.put(('native',(1,action+suffix)))
        engine = runtime._reminders
        now = datetime.fromisoformat(day)
        with patch.object(engine,'tick',return_value=2000), patch.object(engine,'activation_is_current',return_value=True), patch.object(engine,'snooze') as snooze:
            runtime.reminder_tick(now)
            snooze.assert_called_once_with(event,key,10,now)
        runtime.on_notification.assert_called_once_with(dict(kind='event',id=event,date=day))
        self.assertEqual(runtime.delivery_tests[key],dict(channel='windows',status='failed',detail='test failure'))

    def test_freeze_ddl_pages_and_agent_risk(self):
        runtime = self.open()
        events = [Event(id=str(i),title=str(i),event_type='ddl',due='2020-01-01T09:00',done=i>=31)
                  for i in range(35)]
        runtime._call(lambda: runtime._store._commit_fields(events=events))
        def page(n):
            return runtime.request('commandSearch',dict(group='ddl',text='',page=str(n)))
        first, last = page(0), page(1)
        self.assertTrue(first['more'])
        self.assertFalse(last['more'])
        self.assertEqual([(r['id'],r['tier']) for r in first['rows']+last['rows']],
                         [(e.id,'completed' if e.done else 'overdue') for e in events])
        self.assertEqual(runtime.request('compactInfo',{})['pinned']['rows'][0]['tier'],'overdue')
        operation=dict(status='pending',stage='reviewing_batch',preview=dict(
            before=[dict(title='测试')],after=None,event_ids=['a']))
        self.assertEqual(operation_card(operation)['confirmLabel'],'删除这1项')
        self.assertTrue(operation_card(operation)['destructive'])
        operation['stage']='awaiting_final_confirmation'
        self.assertEqual(operation_card(operation)['confirmLabel'],'最终确认删除')
        operation['status']='succeeded'
        self.assertFalse(operation_card(operation)['destructive'])

    def test_direct_agent_http_and_undo_share_commit_stream(self):
        r = self.open()
        day = '2026-12-02'
        def write(method, operation, **fields):
            return r.request(method, dict(operation=operation, cursor=r.request('health', {})['cursor'], **fields))
        event = write('create','direct-001',title='测试事项',date=day)['ids'][0]
        self.assertEqual(len(self.changes),1)
        self.assertEqual(r.request('month', {'date':day})['blocks'][0]['id'], event)
        with self.assertRaisesRegex(ValueError,'回执'):
            write('edit','direct-001',id=event,title='拒绝')
        self.assertEqual(len(self.changes),1)
        sid = r.service.new_session()['session_id']
        r.request('renderMonth', dict(date=day,page='0'))
        self.provider.replies = [tool('propose_events', {'action':'create',
            'items':[{'fields':{'title':'实验记录','date':day}}]})]
        result = r.service.send_message(sid,'新增事项，2026-12-02做实验记录','agent-create')
        self.assertEqual(result['status'],'succeeded',result)
        self.assertEqual(self.changes[-1]['type'],'events')
        changed_id = self.changes[-1]['ids'][0]
        patch_row = r.request('renderEvent',dict(date=day,id=changed_id))
        self.assertEqual(patch_row['row']['title'],'实验记录')
        self.assertEqual(patch_row['metrics']['projections'],0)
        config = r._core.configuration
        settings = {**config.load(),'http_enabled':True,'port':0,'token':'x'*48}
        with patch.object(config, 'load', return_value=settings):
            server = r.apply_http()
        def post(route, body):
            req = urllib.request.Request('http://127.0.0.1:'+str(server.port)+route,
                data=json.dumps(body).encode(), headers={'Authorization':'Bearer '+settings['token'],
                                                         'Content-Type':'application/json'})
            with urllib.request.urlopen(req,timeout=5) as response:
                return json.load(response)
        self.provider.replies = [tool('preview_create', {'title':'HTTP测试','date':day})]
        sid = post('/v1/sessions', {})['session_id']
        result = post('/v1/chat/messages', dict(session_id=sid,message='新增事项，2026-12-02做HTTP测试',request_id='http-create'))
        self.assertEqual(result['status'],'succeeded',result)
        self.assertEqual(len(r.request('day',{'date':day})['items']),3)
        write('undo','undo-001')
        self.assertEqual(len(r.request('day',{'date':day})['items']),2)
        self.assertEqual([x['cursor']['seq'] for x in self.changes],[1,2,3,4])
        self.assertTrue(all(x['ids'] for x in self.changes))

    def test_legacy_and_active_guard(self):
        self.directory.mkdir()
        legacy = Store(self.directory/'calendar_data.json')
        legacy.save()
        legacy.repository.close()
        r = self.open()
        self.assertEqual(r.request('health',{})['storage'],'json')
        original = r.request('health',{})['cursor']
        r.request('create',dict(cursor=original, operation='legacy-001', title='legacy', date='2026-12-02'))
        with self.assertRaisesRegex(ValueError,'重新查询'):
            r.request('create',dict(cursor=original, operation='legacy-001', title='legacy', date='2026-12-02'))
        r.stop()
        self.assertEqual(len(self.open().request('day',{'date':'2026-12-02'})['items']),1)

    def test_restore_epoch_rejects_old_pending_cursor_and_receipts(self):
        r = self.open()
        manager = r.storage_session.manager
        old_journal = r._core.journal.path
        item = r.request('create',dict(cursor=r.request('health',{})['cursor'],operation='before-restore',
                        title='实验记录',date='2026-12-02'))['ids'][0]
        sid = r.service.new_session()['session_id']
        self.provider.replies = [tool('query_events', {'keyword':'实验记录'})]
        r.service.send_message(sid,'查询实验记录','query-experiment')
        self.provider.replies = [tool('preview_delete', {'event_id':item})]
        result = r.service.send_message(sid,'删除刚才那个实验记录','delete-experiment')
        pending = result['pending_operation']
        self.assertIsNotNone(pending,result)
        self.assertEqual(len(self.changes),1)
        old = r.request('health',{})['cursor']
        r.stop()
        backup = self.directory.parent/'backup.sqlite3'
        manager.backup(backup)
        with patch("desktop_calendar.assistant.llm_provider.UserProtection", return_value=self.protector):
            manager.restore(backup,authorize_replacement=True,reminder_replay_reviewed=True)
        new = self.open()
        self.assertNotEqual(old_journal,new._core.journal.path)
        with self.assertRaises(ValueError):
            new.service.confirm_operation(sid,pending['operation_id'],revision=pending['revision'])
        with self.assertRaisesRegex(ValueError,'重新查询'):
            new.request('delete',dict(id=item,cursor=old,operation='old-candidate'))
        self.assertEqual(len(self.changes),1)
        self.assertIsNone(new.request('receipt',dict(operation='before-restore'))['committedRevision'])
        self.assertEqual(new.request('day',{'date':'2026-12-02'})['items'][0]['id'],item)
        path = new._store.data_file
        new.stop()
        path.unlink()
        with self.assertRaises((LifecycleError,OSError)):
            self.open()

    def test_scheduler_and_remote_share_owner_and_stop(self):
        r = self.open(notification_backend=Mock(events=queue.Queue()))
        ticked = threading.Event()
        owners = []
        def tick(now):
            owners.append(threading.get_ident())
            ticked.set()
            return 60000
        listener = Mock(thread=None)
        def isolated_worker(service, journal, **options):
            return RemoteWorker(service, journal, client_factory=Mock(),
                                notification_factory=lambda *args: listener, **options)
        settings = dict(remote_enabled=True, remote_url='https://example.invalid',
                        remote_token='synthetic-worker-token', remote_account='owner-one')
        with patch.object(r._reminders,'tick',side_effect=tick), patch('calendar_runtime.RemoteWorker',
                side_effect=isolated_worker), patch.object(r._core.configuration,'load',return_value=settings):
            r.start_producers(remote=True)
            self.assertTrue(ticked.wait(3))
            worker = r._core.remote
            self.assertIs(worker.service,r.service)
            self.assertTrue(worker.thread.is_alive())
            listener.configure.assert_called_once()
            r.stop()
        self.assertFalse(worker.thread.is_alive())
        listener.stop.assert_called_once()
        self.assertEqual(owners,[r.executor.owner])
        self.assertFalse(r._timer.is_alive())

    def test_notification_overflow_retains_detectable_latest_cursor(self):
        script = Path(__file__).resolve().parents[1]/'experiments/windows-shell/backend.py'
        spec = importlib.util.spec_from_file_location('bridge_protocol', script)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        received = []
        output = module.ChangeOutput(received.append)
        for seq in range(1,34):
            output.put(dict(cursor={'seq':seq}, type='events', visibleInvalidated=True))
        with output:
            pass
        self.assertEqual(len(received),1)
        self.assertEqual(received[0]['params']['type'],'invalidate')
        self.assertEqual(received[0]['params']['cursor']['seq'],33)

    def test_owner_queue_refuses_excess_work_before_execution(self):
        executor = SerialExecutor(capacity=1)
        self.addCleanup(executor.stop)
        entered, release, queued = threading.Event(), threading.Event(), threading.Event()
        def hold_owner():
            entered.set()
            release.wait(5)
        with ThreadPoolExecutor(2) as callers:
            first = callers.submit(executor, hold_owner)
            try:
                self.assertTrue(entered.wait(2))
                put = executor._queue.put_nowait
                def signal_put(task):
                    put(task)
                    queued.set()
                with patch.object(executor._queue,'put_nowait',side_effect=signal_put):
                    second = callers.submit(executor, lambda: 2)
                    self.assertTrue(queued.wait(2))
                    with self.assertRaisesRegex(ValueError,'队列已满'):
                        executor(lambda: self.fail('Rejected work executed'))
            finally:
                release.set()
            first.result()
            self.assertEqual(second.result(),2)

    def test_non_destructive_update_check_and_verified_staging(self):
        import json
        import os
        import shutil
        import zipfile
        from desktop_calendar.updates.update_manager import UpdateError, UpdateInfo
        from desktop_calendar.updates.update_storage_guard import capabilities
        from version import __version__

        script = Path(__file__).resolve().parents[1]/'experiments/windows-shell/backend.py'
        spec = importlib.util.spec_from_file_location('bridge_update_protocol', script)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        archive = self.directory.parent / 'release.zip'
        with zipfile.ZipFile(archive, 'w') as zf:
            zf.writestr('DesktopCalendar/DesktopCalendar.exe', b'MZapp')
            zf.writestr('DesktopCalendar/DesktopCalendarUpdater.exe', b'MZupdater')
            zf.writestr('DesktopCalendar/_internal/runtime.dll', b'MZdll')
            zf.writestr('DesktopCalendar/app-version.txt', '99.0.0\n')
            zf.writestr('DesktopCalendar/storage-capabilities.json', json.dumps(capabilities('99.0.0')))

        responses = iter([
            UpdateError('无法连接 GitHub：offline'),
            UpdateInfo(f'v{__version__}', __version__, f'v{__version__}', 'current notes', 'https://example.invalid', 'https://example.invalid/a.zip', 'https://example.invalid/a.sha256'),
            UpdateInfo('v99.0.0', '99.0.0', 'v99.0.0', 'newer notes', 'https://example.invalid', 'https://example.invalid/a.zip', 'https://example.invalid/a.sha256'),
        ])
        self.provider.check_update = lambda: (lambda v: (_ for _ in ()).throw(v) if isinstance(v, Exception) else v)(next(responses))
        def fake_download(_info, progress):
            progress(45)
            progress(100)
            return archive
        self.provider.download_update = fake_download

        r_in, w_in = os.pipe()
        r_out, w_out = os.pipe()
        staged_paths = []
        with os.fdopen(r_in, 'rb') as src, os.fdopen(w_in, 'wb') as writer, \
             os.fdopen(r_out, 'rb') as reader, os.fdopen(w_out, 'wb') as dst:
            orig_open = module.BridgeRuntime.__init__
            def allow_existing_only(inst, directory, notify, **opts):
                opts.setdefault('protector', self.protector)
                orig_open(inst, directory, notify, **opts)
                inst.storage_session.manager.existing_only = True
            def run_serve():
                try:
                    module.serve(self.directory, src, dst, provider=self.provider)
                finally:
                    dst.close()
            with patch.object(module.BridgeRuntime, '__init__', allow_existing_only), \
                 patch('desktop_calendar.updates.update_manager.running_as_packaged_app', return_value=True), \
                 patch('desktop_calendar.updates.update_storage_guard.profile_root', return_value=self.directory):
                worker = threading.Thread(target=run_serve, daemon=True)
                worker.start()
                progress_events = []
                def rpc(req_id, method, params=None):
                    writer.write((json.dumps({'jsonrpc':'2.0','id':req_id,'method':method,'params':params or {}})+'\n').encode('utf-8'))
                    writer.flush()
                    while True:
                        line = reader.readline()
                        self.assertTrue(line)
                        msg = json.loads(line.decode('utf-8'))
                        if msg.get('method') == 'update.progress':
                            progress_events.append(msg['params']['percent'])
                            continue
                        if msg.get('id') == req_id:
                            return msg
                try:
                    hello = rpc(1, 'hello', {'version': 1})['result']
                    err = rpc(2, 'checkUpdate')
                    self.assertIn('offline', err['error']['message'])
                    # Runtime remains alive and functional after failed update check
                    self.assertEqual(rpc(3, 'health')['result']['cursor']['session'], hello['cursor']['session'])
                    same = rpc(4, 'checkUpdate')['result']
                    self.assertFalse(same['newer'])
                    self.assertEqual(same['current'], __version__)
                    # Cannot stage when no newer update was checked
                    self.assertIn('error', rpc(5, 'stageUpdate', {'tag': f'v{__version__}'}))
                    newer = rpc(6, 'checkUpdate')['result']
                    self.assertTrue(newer['newer'])
                    self.assertEqual(newer['tag'], 'v99.0.0')
                    # Mismatched tag rejected without losing checked target
                    self.assertIn('error', rpc(7, 'stageUpdate', {'tag': 'v99.0.1'}))
                    staged = rpc(8, 'stageUpdate', {'tag': 'v99.0.0'})['result']
                    staged_paths.append(Path(staged['updater']).parent)
                    self.assertTrue(Path(staged['updater']).is_file())
                    self.assertEqual(progress_events, [45, 100])
                    # Runtime is still alive until Electron Main explicitly quits after spawning updater
                    self.assertEqual(rpc(9, 'health')['result']['cursor']['session'], hello['cursor']['session'])
                    self.assertTrue(rpc(10, 'shutdown')['result']['stopped'])
                finally:
                    writer.close()
                    worker.join(timeout=5)
                    for folder in staged_paths:
                        shutil.rmtree(folder, ignore_errors=True)
