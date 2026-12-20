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

from calendar_core import Event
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

    def test_failed_commit_never_notifies_and_lost_response_is_not_replayed(self):
        runtime = self.open()
        params = dict(date='2026-12-06', title='once', cursor=runtime.cursor(), operation='ui-write-once')
        with patch.object(runtime._store.repository, '_commit', side_effect=OSError('disk')):
            with self.assertRaises((OSError, ValueError, RuntimeError)):
                runtime.request('create', params)
        self.assertEqual(self.changes, [])
        self.assertEqual(runtime.cursor(), params['cursor'])
        self.assertEqual(runtime.request('receipt', dict(operation=params['operation'])),
                         dict(persistent=True, committedRevision=None))
        with patch.object(runtime, 'notify', side_effect=RuntimeError('view unavailable')) as notify:
            with self.assertRaisesRegex(RuntimeError, 'view unavailable'):
                runtime.request('create', params)
            notify.assert_called_once()
        self.assertIsNotNone(runtime.request('receipt', dict(operation=params['operation']))['committedRevision'])
        with self.assertRaises(ValueError):
            runtime.request('create', dict(params, cursor=runtime.cursor()))
        self.assertEqual(runtime._call(lambda: [e.title for e in runtime._store.events]), ['once'])

    def test_activation_rejects_invalid_missing_and_stale_targets(self):
        from datetime import datetime
        runtime = self.open(notification_backend=Mock())
        runtime.on_notification = Mock()
        now = datetime(2026, 12, 6)
        event = runtime.request('create', dict(date='2026-12-06', title='stale',
            cursor=runtime.cursor(), operation='stale-notice'))['ids'][0]
        engine = runtime._reminders
        with patch.object(engine, 'activation_is_current', return_value=False) as current, patch.object(engine, 'snooze') as snooze:
            for target in ('missing', event):
                for action in ('open', '10', 'invalid'):
                    args = f"v=1&event={target}&plan={'a'*64}&action={action}"
                    runtime._call(lambda: runtime._native_activation((1, args), now))
            self.assertEqual(current.call_count, 2)
            snooze.assert_not_called()
        runtime.on_notification.assert_not_called()
        self.assertEqual(len(self.changes), 1)

    def test_producers_close_under_lease_and_restart_requires_valid_authority(self):
        from desktop_calendar.storage.calendar_storage_lifecycle import DirectoryLease, LifecycleError
        runtime = self.open(notification_backend=Mock())
        qq = Mock(thread=None)
        runtime.attach_delivery(qq, queue.Queue())
        def check_exclusion():
            with self.assertRaisesRegex(LifecycleError, 'directory_busy'):
                with DirectoryLease(self.directory):
                    self.fail('lease released before stopping producers')
        qq.close.side_effect = check_exclusion
        runtime.stop()
        runtime.stop()
        qq.close.assert_called_once()
        with DirectoryLease(self.directory):
            pass
        (self.directory / 'storage-state.json').unlink()
        with self.assertRaisesRegex(LifecycleError, 'state_missing'):
            self.open()
        with DirectoryLease(self.directory):
            pass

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
        from desktop_storage_startup import StartupOptions
        (self.directory/'calendar_data.json').write_bytes(b'{"version":8,"events":[]}')
        StartupOptions(self.directory).manager().migrate()
        r = self.open()
        self.assertEqual(r.request('health',{})['storage'],'sqlite')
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
        from desktop_calendar.updates.update_storage_guard import capabilities, transition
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
                    # TE-2E requires an explicit transition contract from 0.18 onward.
                    self.assertIn('error', rpc(8, 'stageUpdate', {'tag': 'v99.0.0'}))
                    self.assertEqual(progress_events, [45, 100])
                    progress_events.clear()
                    with zipfile.ZipFile(archive, 'a') as zf:
                        zf.writestr('DesktopCalendar/storage-transition.json', json.dumps(transition('99.0.0')))
                    staged = rpc(18, 'stageUpdate', {'tag': 'v99.0.0'})['result']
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

    @staticmethod
    def _validate_proactive_schema(instance, schema=None, root=None):
        import re
        if root is None:
            schema_path = Path(__file__).resolve().parents[1] / 'docs/proactive-notifications-v1.schema.json'
            root = json.loads(schema_path.read_text(encoding='utf-8'))
        if schema is None:
            schema = root

        def resolve_ref(ref):
            assert ref.startswith('#/'), ref
            node = root
            for part in ref[2:].split('/'):
                node = node[part]
            return node

        def check(val, node):
            if '$ref' in node:
                if not check(val, resolve_ref(node['$ref'])):
                    return False
            if 'type' in node:
                t = node['type']
                if t == 'object' and not isinstance(val, dict):
                    return False
                if t == 'array' and not isinstance(val, list):
                    return False
                if t == 'string' and not isinstance(val, str):
                    return False
                if t == 'boolean' and type(val) is not bool:
                    return False
                if t == 'integer' and (type(val) is bool or not isinstance(val, int)):
                    return False
            if 'const' in node and (type(val) is not type(node['const']) or val != node['const']):
                return False
            if 'enum' in node and not any(type(val) is type(opt) and val == opt for opt in node['enum']):
                return False
            if isinstance(val, str):
                if 'minLength' in node and len(val) < node['minLength']:
                    return False
                if 'maxLength' in node and len(val) > node['maxLength']:
                    return False
                if 'pattern' in node and re.search(node['pattern'], val) is None:
                    return False
            if type(val) is int:
                if 'minimum' in node and val < node['minimum']:
                    return False
                if 'maximum' in node and val > node['maximum']:
                    return False
            if isinstance(val, list):
                if 'maxItems' in node and len(val) > node['maxItems']:
                    return False
                if 'items' in node and not all(check(item, node['items']) for item in val):
                    return False
            if isinstance(val, dict):
                if 'required' in node and not all(k in val for k in node['required']):
                    return False
                props = node.get('properties', {})
                if node.get('additionalProperties') is False and any(k not in props for k in val):
                    return False
                for k, sub in props.items():
                    if k in val and not check(val[k], sub):
                        return False
            if 'not' in node and check(val, node['not']):
                return False
            if 'allOf' in node and not all(check(val, sub) for sub in node['allOf']):
                return False
            if 'anyOf' in node and not any(check(val, sub) for sub in node['anyOf']):
                return False
            if 'oneOf' in node and sum(1 for sub in node['oneOf'] if check(val, sub)) != 1:
                return False
            if 'if' in node:
                if check(val, node['if']):
                    if 'then' in node and not check(val, node['then']):
                        return False
                elif 'else' in node and not check(val, node['else']):
                    return False
            return True

        return check(instance, schema)

    def test_delivery_and_scheduled_notices_conform_to_proactive_schema(self):
        from datetime import datetime, timedelta
        from threading import RLock
        from types import SimpleNamespace
        from desktop_calendar.reminders.qq_reminders import QQReminderBackend

        schema_path = Path(__file__).resolve().parents[1] / 'docs/proactive-notifications-v1.schema.json'
        root = json.loads(schema_path.read_text(encoding='utf-8'))
        req_schema = {'$ref': '#/$defs/proactiveNotificationRequest'}
        valid_req = lambda payload: self._validate_proactive_schema(payload, req_schema, root)

        # Regression guard: confirm pre-fix invalid combinations are rejected by the authoritative schema
        bad_test_with_flag = {
            'protocol_version': 1, 'notification_id': 'a' * 32, 'type': 'test', 'attempt': 1,
            'account_id': 'acc-1', 'channel': 'qq',
            'triggered_at': '2026-12-08T08:00:00+08:00', 'expires_at': '2026-12-08T08:02:00+08:00',
            'private': True, 'count': 0, 'items': [], 'fallback_text': 'test', 'is_test': True, 'actions': [],
        }
        for kind in ('test', 'event', 'ddl', 'brief'):
            base = dict(bad_test_with_flag, type=kind, notification_id='a' * (32 if kind == 'test' else 64))
            del base['is_test']
            with self.subTest(kind=kind):
                self.assertTrue(valid_req(base))
                self.assertTrue(valid_req(dict(base, is_test=False)))
                self.assertEqual(valid_req(dict(base, is_test=True)), kind == 'brief')
        self.assertFalse(valid_req(bad_test_with_flag))
        bad_brief_hex32 = {
            'protocol_version': 1, 'notification_id': 'b' * 32, 'type': 'brief', 'attempt': 1,
            'account_id': 'acc-1', 'channel': 'qq',
            'triggered_at': '2026-12-08T08:00:00+08:00', 'expires_at': '2026-12-08T08:02:00+08:00',
            'private': False, 'count': 0, 'items': [],
            'brief_counts': {'timed': 0, 'untimed': 0, 'unfinished': 0, 'upcoming': 0, 'overdue': 0},
            'fallback_text': 'brief', 'is_test': True, 'actions': [],
        }
        self.assertFalse(valid_req(bad_brief_hex32))

        win_calls = []
        win_backend = Mock(events=queue.Queue())
        win_backend.send.side_effect = lambda notice, title, text, actions: win_calls.append((notice, title, text, actions))

        r = self.open(notification_backend=win_backend)
        today = datetime.now().date().isoformat()
        now_dt = datetime.now().replace(second=0, microsecond=0)
        cursor = lambda: r.request('health', {})['cursor']
        r.request('create', {'date': today, 'title': '敏感会议A', 'operation': 'schema-ev-1', 'cursor': cursor()})
        r.request('create', {'date': today, 'title': '敏感DDL项', 'kind': 'ddl', 'color': '#E65D67', 'operation': 'schema-ev-2', 'cursor': cursor()})
        done_ev = Event(id='done-ev-1', title='已完成事项', due=f'{today}T09:00', has_time=True, done=True)
        r._call(lambda: r._core.events.commit(r._core.events.preview_upsert(done_ev), operation_id='schema-done-1'))

        sent_payloads = []
        http_client = Mock()
        def capture_post(path, token, raw_bytes):
            body = json.loads(raw_bytes.decode('utf-8'))
            sent_payloads.append(body)
            return {
                'notification_id': body['notification_id'],
                'account_id': body['account_id'],
                'channel': 'qq',
                'status': 'sent',
                'outcome': 'sent',
                'attempt': body.get('attempt', 1),
            }
        http_client.request.side_effect = capture_post

        remote_state = SimpleNamespace(
            condition=RLock(),
            generation=1,
            config=('https://example.test', 'worker-tok', '', 'acc-1'),
            proactive_enabled=True,
            proactive_actions=('acknowledge', 'view_items', 'snooze_10m', 'view_today', 'view_week', 'view_ddl'),
            brief_context_version=1,
            _current=lambda gen: gen == remote_state.generation,
        )
        qq = QQReminderBackend(lambda: remote_state, client_factory=lambda _url: http_client)
        self.addCleanup(qq.close)
        r.attach_delivery(qq, None)

        def drain_qq(expected=1):
            import time
            deadline = time.monotonic() + 3
            while qq.events.qsize() < expected and time.monotonic() < deadline:
                time.sleep(0.005)
            r.reminder_tick(datetime.now())

        for ctx_ver in (0, 1):
            remote_state.brief_context_version = ctx_ver
            for priv in (False, True):
                for slot in ('test', 'morning', 'evening'):
                    s = r.request('settingsState', {})
                    payload_arg = json.dumps({'brief': s['reminders']['brief'], 'private': priv})
                    sent_payloads.clear()
                    r.request('testDelivery', {'slot': slot, 'channel': 'qq', 'version': s['version'], 'payload': payload_arg})
                    drain_qq()
                    self.assertEqual(len(sent_payloads), 1)
                    wire = sent_payloads[0]
                    self.assertTrue(valid_req(wire), f'Invalid schema for slot={slot}, priv={priv}, ctx={ctx_ver}: {wire}')
                    if slot == 'test':
                        self.assertEqual(len(wire['notification_id']), 32)
                        self.assertEqual(wire['type'], 'test')
                        self.assertNotIn('is_test', wire)
                        self.assertNotIn('测试测试', wire['fallback_text'])
                    else:
                        self.assertEqual(len(wire['notification_id']), 64)
                        self.assertEqual(wire['type'], 'brief')
                        self.assertIs(wire['is_test'], True)
                        self.assertEqual(wire['actions'], [])
                        if priv:
                            self.assertEqual(wire['items'], [])
                            self.assertNotIn('brief_counts', wire)
                            self.assertNotIn('敏感', wire['fallback_text'])
                            if 'brief_context' in wire:
                                self.assertNotIn('completion', wire['brief_context'])

        # Windows testDelivery title & lab-free formatting check
        for slot, expected_title in (
            ('test', '桌面月历 · 测试通知'),
            ('morning', '桌面月历 · 晨间简报（测试）'),
            ('evening', '桌面月历 · 晚间简报（测试）'),
        ):
            win_calls.clear()
            r.delivery_tests.clear()
            s = r.request('settingsState', {})
            r.request('testDelivery', {
                'slot': slot, 'channel': 'windows', 'version': s['version'],
                'payload': json.dumps({'brief': s['reminders']['brief'], 'private': False}),
            })
            self.assertEqual(len(win_calls), 1)
            self.assertEqual(win_calls[0][1], expected_title)

        # Scheduled event, ddl, and morning/evening brief regression check (public & private)
        for idx, priv in enumerate((False, True), 1):
            day_str = (now_dt.date() + timedelta(days=idx)).isoformat()
            sched_time = f'{day_str}T09:00'
            ev_a = Event(id=f'sched-ev-{idx}', title=f'定时普通-{idx}', due=sched_time, has_time=True, reminder=0)
            ev_b = Event(id=f'sched-ddl-{idx}', title=f'定时DDL-{idx}', due=sched_time, has_time=True, reminder=0, event_type='ddl')
            r._call(lambda a=ev_a, b=ev_b, i=idx: (
                r._core.events.commit(r._core.events.preview_upsert(a), operation_id=f'sched-op-a-{i}'),
                r._core.events.commit(r._core.events.preview_upsert(b), operation_id=f'sched-op-b-{i}'),
            ))
            r._call(lambda p=priv: r._reminders.configure({
                'enabled': True, 'windows': False, 'qq': True, 'private': p,
                'brief': {'enabled': True, 'time': '08:00', 'evening_enabled': True, 'evening_time': '18:00',
                          'windows': False, 'qq': True, 'send_empty': True},
            }))
            sent_payloads.clear()
            tick_day = datetime.fromisoformat(f'{day_str}T08:05:00')
            r._call(lambda t=tick_day: r._reminders.tick(t))
            drain_qq(1)
            tick_due = datetime.fromisoformat(f'{day_str}T09:00:00')
            r._call(lambda t=tick_due: r._reminders.tick(t))
            drain_qq(2)
            tick_eve = datetime.fromisoformat(f'{day_str}T18:05:00')
            r._call(lambda t=tick_eve: r._reminders.tick(t))
            drain_qq(1)
            self.assertGreaterEqual(len(sent_payloads), 4)
            kinds_seen = {w['type'] for w in sent_payloads}
            self.assertEqual(kinds_seen, {'brief', 'event', 'ddl'})
            for wire in sent_payloads:
                self.assertTrue(valid_req(wire), f'Scheduled payload failed schema (priv={priv}): {wire}')
                self.assertEqual(len(wire['notification_id']), 64)
                self.assertNotIn('is_test', wire)
                if priv:
                    self.assertEqual(wire['items'], [])
                    self.assertNotIn('定时', wire['fallback_text'])

    def test_qq_capability_persists_across_bridge_runtime_restart(self):
        from datetime import datetime
        from threading import RLock
        from types import SimpleNamespace
        from desktop_calendar.reminders.qq_reminders import QQReminderBackend
        from desktop_calendar.remote_transport import StatusError

        remote_state = SimpleNamespace(
            condition=RLock(),
            generation=1,
            config=('https://example.test', 'worker-tok', '', 'acc-cap'),
            proactive_enabled=True,
            proactive_actions=(),
            brief_context_version=1,
            _current=lambda gen: gen == remote_state.generation,
        )

        # 1. Observe HTTP 404 -> capability persisted as False and read back after restart
        r1 = BridgeRuntime(self.directory, self.changes.append, provider=self.provider, protector=self.protector, notification_backend=Mock(events=queue.Queue()))
        try:
            client_404 = Mock()
            client_404.request.side_effect = StatusError(404, {'error': 'not_found'})
            qq1 = QQReminderBackend(lambda: remote_state, client_factory=lambda _u: client_404)
            r1.attach_delivery(qq1, None)
            scope = qq1.binding().scope
            s = r1.request('settingsState', {})
            r1.request('testDelivery', {
                'slot': 'test', 'channel': 'qq', 'version': s['version'],
                'payload': json.dumps({'brief': s['reminders']['brief'], 'private': True}),
            })
            import time
            deadline = time.monotonic() + 3
            while qq1.events.empty() and time.monotonic() < deadline:
                time.sleep(0.005)
            r1.reminder_tick(datetime.now())
            self.assertEqual(r1.request('deliveryTests', {})[-1]['status'], 'failed')
            self.assertEqual(r1._reminders._state()['qq_capabilities'], {'scope': scope, 'available': False})
        finally:
            r1.stop()

        r2 = BridgeRuntime(self.directory, self.changes.append, provider=self.provider, protector=self.protector, notification_backend=Mock(events=queue.Queue()))
        try:
            self.assertEqual(r2._reminders._state()['qq_capabilities'], {'scope': scope, 'available': False})
            # Unverified backend reads persisted capability from storage
            unverified_qq = Mock(thread=None)
            unverified_qq.binding.return_value = QQReminderBackend(lambda: remote_state).binding()
            unverified_qq.proactive_capability.return_value = None
            r2.attach_delivery(unverified_qq, None)
            self.assertEqual(r2._reminders.delivery.qq_status(), ('unsupported', scope))

            # 2. Observe HTTP 200 sent -> capability persisted as True and read back after restart
            client_200 = Mock()
            def ok_post(_path, _tok, raw_bytes):
                body = json.loads(raw_bytes.decode('utf-8'))
                resp = {
                    'notification_id': body['notification_id'],
                    'account_id': body['account_id'],
                    'channel': 'qq',
                    'status': 'sent',
                    'outcome': 'sent',
                    'attempt': body.get('attempt', 1),
                }
                self.assertTrue(self._validate_proactive_schema(resp))
                return resp
            client_200.request.side_effect = ok_post
            qq2 = QQReminderBackend(lambda: remote_state, client_factory=lambda _u: client_200)
            r2.attach_delivery(qq2, None)
            s2 = r2.request('settingsState', {})
            r2.request('testDelivery', {
                'slot': 'test', 'channel': 'qq', 'version': s2['version'],
                'payload': json.dumps({'brief': s2['reminders']['brief'], 'private': True}),
            })
            deadline = time.monotonic() + 3
            while qq2.events.empty() and time.monotonic() < deadline:
                time.sleep(0.005)
            r2.reminder_tick(datetime.now())
            self.assertEqual(r2.request('deliveryTests', {})[-1]['status'], 'sent')
            self.assertEqual(r2._reminders._state()['qq_capabilities'], {'scope': scope, 'available': True})
        finally:
            r2.stop()

        r3 = self.open(notification_backend=Mock(events=queue.Queue()))
        self.assertEqual(r3._reminders._state()['qq_capabilities'], {'scope': scope, 'available': True})
        unverified_qq2 = Mock(thread=None)
        unverified_qq2.binding.return_value = QQReminderBackend(lambda: remote_state).binding()
        unverified_qq2.proactive_capability.return_value = None
        r3.attach_delivery(unverified_qq2, None)
        self.assertEqual(r3._reminders.delivery.qq_status(), ('available', scope))

    def test_appearance_mode_validation_persistence_and_presentation_cache(self):
        r = self.open()
        self.assertEqual(r.request('appearanceState', {})['appearance_mode'], 'light')
        month_before = r.request('renderMonth', {'date': '2026-12-01', 'page': '0'})
        self.assertEqual(month_before['metrics']['projections'], 1)
        ws_before = r.request('workspace', {'date': '2026-12-01', 'mode': 'timeline', 'page': '0', 'filter': 'null'})
        self.assertEqual(ws_before['metrics']['monthBuilds'], 1)

        s = r.request('settingsState', {})
        self.assertEqual(s['appearance']['appearance_mode'], 'light')
        self.changes.clear()

        saved_dark = r.request('saveAppearance', {
            'version': s['version'],
            'payload': json.dumps({'appearance_mode': 'dark'}),
        })
        self.assertEqual(saved_dark['appearance']['appearance_mode'], 'dark')
        self.assertEqual(self.changes[-1]['type'], 'presentation')

        for invalid in ('auto', None, 123):
            with self.assertRaises(ValueError):
                r.request('saveAppearance', {
                    'version': saved_dark['version'],
                    'payload': json.dumps({'appearance_mode': invalid}),
                })
        with self.assertRaises(ValueError):
            r.request('saveAppearance', {
                'version': s['version'],
                'payload': json.dumps({'appearance_mode': 'system'}),
            })
        self.assertEqual(r.request('appearanceState', {})['appearance_mode'], 'dark')

        saved_sys = r.request('saveAppearance', {
            'version': saved_dark['version'],
            'payload': json.dumps({'appearance_mode': 'system'}),
        })
        self.assertEqual(saved_sys['appearance']['appearance_mode'], 'system')
        self.assertEqual(self.changes[-1]['type'], 'presentation')

        month_after = r.request('renderMonth', {'date': '2026-12-01', 'page': '0'})
        self.assertEqual(month_after['metrics']['projections'], 0)
        self.assertEqual(month_after['metrics']['scans'], 0)
        ws_after = r.request('workspace', {'date': '2026-12-01', 'mode': 'timeline', 'page': '0', 'filter': 'null'})
        self.assertEqual(ws_after['metrics']['monthBuilds'], 0)
        r.stop()

        r2 = self.open()
        self.assertEqual(r2.request('appearanceState', {})['appearance_mode'], 'system')

    def test_material_is_independent_of_opacity_and_projections(self):
        runtime = self.open()
        state = runtime.request('settingsState', {})
        self.assertEqual(
            (state['appearance']['theme'], state['appearance']['material'],
             state['appearance']['appearance_mode'], state['appearance']['compact_density']),
            ('slate', 'frosted', 'light', 'compact'),
        )
        month = {'date': '2026-12-01', 'page': '0'}
        runtime.request('renderMonth', month)
        for value in ['mica', None, True, {}]:
            with self.assertRaises(ValueError):
                runtime.request('saveAppearance', {'version': state['version'],
                    'payload': json.dumps({'material': value})})
        for patch in [{'opacity': .92}, {'material': 'solid'}, {'theme': 'modern'}, {'material': 'frosted'}]:
            state = runtime.request('saveAppearance', {'version': state['version'],
                'payload': json.dumps(patch)})
            self.assertEqual(self.changes[-1]['type'], 'presentation')
        metrics = runtime.request('renderMonth', month)['metrics']
        self.assertEqual((metrics['projections'], metrics['scans']), (0, 0))
        runtime.stop()
        reopened = self.open()
        prefs = reopened.request('appearanceState', {})
        self.assertEqual((prefs['material'], prefs['opacity'], prefs['theme']), ('frosted', .92, 'modern'))

    def test_compact_density_validation_persistence_and_zero_projection(self):
        r = self.open()
        self.assertEqual(r.request('appearanceState', {})['compact_density'], 'compact')
        month_before = r.request('renderMonth', {'date': '2026-12-01', 'page': '0'})
        self.assertEqual(month_before['metrics']['projections'], 1)
        ws_before = r.request('workspace', {'date': '2026-12-01', 'mode': 'timeline', 'page': '0', 'filter': 'null'})
        self.assertEqual(ws_before['metrics']['monthBuilds'], 1)

        s = r.request('settingsState', {})
        self.assertEqual(s['appearance']['compact_density'], 'compact')
        self.changes.clear()

        saved_standard = r.request('saveAppearance', {
            'version': s['version'],
            'payload': json.dumps({'compact_density': 'standard'}),
        })
        self.assertEqual(saved_standard['appearance']['compact_density'], 'standard')
        self.assertEqual(self.changes[-1]['type'], 'presentation')

        for invalid in ('wide', 'narrow', None, 420):
            with self.assertRaises(ValueError):
                r.request('saveAppearance', {
                    'version': saved_standard['version'],
                    'payload': json.dumps({'compact_density': invalid}),
                })
        self.assertEqual(r.request('appearanceState', {})['compact_density'], 'standard')

        saved_spacious = r.request('saveAppearance', {
            'version': saved_standard['version'],
            'payload': json.dumps({'compact_density': 'spacious'}),
        })
        self.assertEqual(saved_spacious['appearance']['compact_density'], 'spacious')
        self.assertEqual(self.changes[-1]['type'], 'presentation')

        month_after = r.request('renderMonth', {'date': '2026-12-01', 'page': '0'})
        self.assertEqual(month_after['metrics']['projections'], 0)
        self.assertEqual(month_after['metrics']['scans'], 0)
        ws_after = r.request('workspace', {'date': '2026-12-01', 'mode': 'timeline', 'page': '0', 'filter': 'null'})
        self.assertEqual(ws_after['metrics']['monthBuilds'], 0)
        r.stop()

        r2 = self.open()
        self.assertEqual(r2.request('appearanceState', {})['compact_density'], 'spacious')

    def test_quick_add_category_inherit_override_ddl_and_undo_redo(self):
        r = self.open()
        day = '2026-12-10'
        def write(method, operation, **fields):
            return r.request(method, dict(operation=operation, cursor=r.request('health', {})['cursor'], **fields))

        initial_info = r.request('compactInfo', {})
        self.assertEqual(initial_info['categories'], [])

        write('saveCategory', 'cat-create-01', id='new', payload=json.dumps({'name': '科研组会', 'color': '#2B8A6E'}))
        info_after = r.request('compactInfo', {})
        cat_id = info_after['categories'][0]['id']
        self.assertEqual(info_after['categories'][0]['name'], '科研组会')
        self.assertEqual(info_after['categories'][0]['color'], '#2B8A6E')

        # Baseline renderMonth so we verify single-event incremental notify + renderEvent zero-projection
        r.request('renderMonth', {'date': day, 'page': '0'})
        self.changes.clear()

        created = write(
            'create',
            'qa-inherit-ddl',
            title='论文终稿提交',
            date=day,
            kind='ddl',
            categoryId=cat_id,
            colorMode='inherit',
        )
        ev_id = created['ids'][0]
        self.assertEqual(self.changes[-1]['type'], 'events')
        self.assertEqual(self.changes[-1]['ids'], [ev_id])
        patch = r.request('renderEvent', {'date': day, 'id': ev_id})
        self.assertEqual(patch['metrics']['projections'], 0)
        self.assertEqual((patch['row']['title'], patch['row']['kind'], patch['row']['color']),
                         ('论文终稿提交', 'ddl', '#2B8A6E'))
        inh_ev = r.request('editorRead', {'kind': 'event', 'id': ev_id, 'date': day, 'page': '0'})['values']
        self.assertEqual((inh_ev['category_id'], inh_ev['color_mode'], inh_ev['color']), (cat_id, 'inherit', '#2B8A6E'))

        # Custom color + category override + urgent kind
        ovr = write(
            'create',
            'qa-cat-override',
            title='自定义色科研项',
            date=day,
            kind='urgent',
            categoryId=cat_id,
            color='#D9515D',
            colorMode='override',
        )['ids'][0]
        ovr_ev = r.request('editorRead', {'kind': 'event', 'id': ovr, 'date': day, 'page': '0'})['values']
        self.assertEqual((ovr_ev['category_id'], ovr_ev['color_mode'], ovr_ev['color'], ovr_ev['event_type']),
                         (cat_id, 'override', '#D9515D', 'urgent'))

        # Legacy uncategorized {kind, color} compatibility
        legacy_id = write('create', 'qa-legacy-01', title='旧参数兼容', date=day, kind='general', color='#6687F2')['ids'][0]
        self.assertTrue(legacy_id)

        # Validation failures reject cleanly without mutating state
        for bad_op, bad_fields in (
            ('qa-bad-01', dict(kind='general', colorMode='inherit')),
            ('qa-bad-02', dict(kind='general', categoryId=cat_id, colorMode='override')),
            ('qa-bad-03', dict(kind='general', categoryId='missing-id', colorMode='inherit')),
            ('qa-bad-04', dict(kind='general', categoryId=' ', colorMode='inherit')),
            ('qa-bad-05', dict(kind='general', categoryId=cat_id, colorMode='unknown')),
        ):
            with self.assertRaises(ValueError):
                write('create', bad_op, title='非法提交', date=day, **bad_fields)

        # Undo/Redo on quick-added items while category exists
        self.assertEqual(len(r.request('day', {'date': day})['items']), 3)
        write('undo', 'qa-undo-legacy')
        self.assertEqual(len(r.request('day', {'date': day})['items']), 2)
        write('redo', 'qa-redo-legacy')
        self.assertEqual(len(r.request('day', {'date': day})['items']), 3)

        # Deleted category rejected cleanly even if stale categoryId submitted
        write('deleteCategory', 'cat-del-01', id=cat_id, payload=json.dumps({}))
        self.assertEqual(r.request('compactInfo', {})['categories'], [])
        with self.assertRaises(ValueError):
            write('create', 'qa-after-del', title='已删分类提交', date=day, kind='ddl', categoryId=cat_id, colorMode='inherit')
