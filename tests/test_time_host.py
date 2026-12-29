"""Exercise the complete desktop pipe. Only synthetic local data and loopback."""
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
import io
import json
import os
from xml.etree import ElementTree
from pathlib import Path
from queue import Queue
import socket
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from desktop_calendar import dcal_client
from desktop_calendar.remote_cloud import Binding
from desktop_calendar.remote_interaction import CAPABILITIES
from desktop_calendar.remote_notifications import VerifiedAccount
from desktop_calendar.remote_service import RemoteWorker
from desktop_calendar.time_host import DesktopChannels, TimeDesktopServices
from desktop_calendar.reminders.time_delivery import TimeDelivery
from test_calendar_runtime import EphemeralProtection, ScriptedProvider
from test_time_desktop_owner import product_backend
from test_time_runtime import alarm


class DesktopHostTests(unittest.TestCase):
    def setUp(self):
        base = self.enterContext(TemporaryDirectory())
        self.root = Path(base).resolve() / 'DesktopCalendar'
        self.enterContext(patch.dict(os.environ, APPDATA=base, LOCALAPPDATA=base))
        self.now = datetime(2027, 1, 1, 3, 0, tzinfo=timezone.utc)
        self.windows = Mock(events=Queue())
        self.provider = ScriptedProvider([])
        self.crypto = EphemeralProtection()
        self.enterContext(patch.object(dcal_client, 'UserProtection', return_value=self.crypto))
        self.channels = DesktopChannels(
            self.crypto, self.windows, lambda cfg: self.provider,
            Mock(side_effect=AssertionError('no cloud')), lambda *args: None,
            Mock(side_effect=AssertionError('no weather')), Mock(side_effect=AssertionError('no updater')),
            Mock(return_value=Binding('offline-qa','synthetic-credential','QA')), Mock(return_value=True),
            lambda: self.now)
        self.signals = []
        self.inbox = Queue()
        self.sequence = 0
        self.enterContext(patch.object(TimeDelivery, '_run', lambda driver: driver.stop.wait()))
        self.enterContext(patch.object(RemoteWorker, '_run', lambda worker: None))
        # Record the actual instance used by the pipe, without creating a second owner.
        def create(*args):
            self.core = TimeDesktopServices(*args)
            return self.core
        self.enterContext(patch('desktop_calendar.time_host.TimeDesktopServices', side_effect=create))

    def read(self, identifier):
        while True:
            response = self.inbox.get(timeout=6)
            if response.get('id') == identifier:
                return response
            self.assertIn('method', response)
            self.signals.append(response)

    def call(self, method, *, error=False, **params):
        self.sequence += 1
        frame = dict(jsonrpc='2.0', id=self.sequence, method=method, params=params)
        yield json.dumps(frame).encode() + b'\n'
        result = self.read(self.sequence)
        if error:
            self.assertIn('error', result)
            return result['error']
        self.assertNotIn('error', result)
        return result['result']

    def session(self, scenario, *, closes=False):
        def frames():
            self.assertTrue(self.read(0)['result'])
            hello = yield from self.call('hello',version=1)
            self.assertEqual(hello['contract'],2)
            self.assertEqual(hello['cursor'], (yield from self.call('subscribe'))['cursor'])
            self.owner = self.core.service.gateway.owner
            self.assertIs(self.owner, self.core.delivery.owner)
            yield from scenario()
            if not closes:
                yield from self.call('shutdown')
        source, sink = Mock(), Mock()
        sink.write.side_effect = lambda wire:self.inbox.put(json.loads(wire))
        source.readline.side_effect = frames()
        product_backend.serve_desktop(source, sink, isolated_directory=self.root, zone='Asia/Shanghai',
                                      review_upgrade=True, time_channels=self.channels)
        if not closes:
            self.assertTrue(self.read(self.sequence)['result']['stopped'])
        self.assertTrue(self.core.delivery.stop.is_set())
        self.assertEqual(self.core.state,'stopped')
        self.assertTrue(self.core.service.stopped)

    def grant(self, kind):
        grant = yield from self.call('toolsGrant', kind=kind, label='Offline',
                                     scopes=['events.read','events.create'])
        return grant['id']

    def test_real_loopback_with_agent_off_and_desktop_decisions(self):
        def scenario():
            yield from self.call('toolsAgent',enabled=False)
            self.assertEqual((yield from self.call('toolsState'))['timeAccess'], 'readWrite')
            yield from self.call('toolsGrant', kind='cli', label='Denied',
                                 scopes=['events.read', 'events.complete'], error=True)
            self.assertFalse((yield from self.call('toolsState'))['listening'])
            who = yield from self.grant('mcp')
            cli = yield from self.grant('cli')
            def propose():
                args = dict(title='Room A', deadlineAtEnd=True, availability='busy', operationId=uuid4().hex,
                            start=dict(local='2027-01-01T12:00',zone='Asia/Shanghai'),
                            end=dict(local='2027-01-01T13:00',zone='Asia/Shanghai'))
                def send():
                    return dcal_client.call(who, 'mcp', 'time_create', args)
                self.assertEqual(send()['status'], 'pending')
                review = self.read_signal('tools.review')
                return send, review['ticket'], args['operationId']
            query = dict(start='2027-01-01',stop='2027-01-02',zone='Asia/Shanghai',limit=10)
            rejected, ticket, _ = propose()
            yield from self.call('toolsDecision', ticket=ticket, approve=False)
            self.assertNotEqual(rejected()['status'],'committed')
            send, ticket, operation = propose()
            result = yield from self.call('toolsDecision', ticket=ticket, approve=True)
            self.assertEqual(result['status'],'committed')
            before = yield from self.call('subscribe')
            response = send()
            self.assertRegex(response.pop('requestId'), '^[a-f0-9]{32}$')
            self.assertEqual(response, dict(result, operationId=operation, version=1))
            yield from self.call('toolsDecision', ticket=ticket, approve=True, error=True)
            self.assertEqual(before['cursor'], (yield from self.call('subscribe'))['cursor'])
            self.assertIn('Room A', str(dcal_client.call(cli,'cli','time_range',query)))
            self.assertNotIn('Room A', str(dcal_client.call(cli,'mcp','time_range',query)))
            _, ticket, _ = propose()
            yield from self.call('toolsRevoke',id=who)
            yield from self.call('toolsDecision',ticket=ticket,approve=True,error=True)
            yield from self.call('toolsRevoke',id=cli)
            self.assertFalse((yield from self.call('toolsState'))['listening'])
            self.assertEqual(self.provider.messages, [])
        self.session(scenario)

    def test_read_only_schedule_advertises_and_grants_only_reads(self):
        def scenario():
            # The series reader has its own expansion tests. Exercise its
            # read-only flag here without writing unsupported recurrence data.
            with patch.dict(self.owner.snapshot, series={'qa': object()}):
                self.assertTrue((yield from self.call('subscribe'))['readOnly'])
                self.assertEqual((yield from self.call('toolsState'))['timeAccess'], 'read')
                for scope in ('events.create', 'events.update', 'events.complete', 'memos.create'):
                    yield from self.call('toolsGrant', kind='mcp', label='ReadOnly',
                                         scopes=['events.read', scope], error=True)
                self.assertFalse((yield from self.call('toolsState'))['listening'])
                client = (yield from self.call('toolsGrant', kind='cli', label='Reader',
                                               scopes=['events.read', 'categories.read']))['id']
                caps = dcal_client.call(client, 'cli', 'time_capabilities', {})['data']
                self.assertEqual(caps['readContracts'], [2])
                self.assertEqual(caps['writeContracts'], [])
                yield from self.call('toolsRevoke', id=client)
            self.assertEqual(self.provider.messages, [])
        self.session(scenario)

    def read_signal(self, method):
        while True:
            frame = self.inbox.get(timeout=5)
            self.assertIn('method',frame)
            self.signals.append(frame)
            if frame['method']==method:
                return frame['params']

    def test_settings_loopback_restart_and_stale_writes(self):
        def scenario():
            settings = yield from self.call('settingsState')
            self.assertNotIn('isolatedTimeZone',settings)
            self.assertFalse(settings['provider']['hasKey'])
            with closing(socket.socket()) as listener:
                listener.bind(('127.0.0.1',0))
                port = listener.getsockname()[1]
            payload = dict(port=port, http_enabled=True, api_key='offline-secret')
            edited = yield from self.call('saveProvider',version=settings['version'], payload=json.dumps(payload))
            self.assertTrue(edited['provider']['httpRunning'])
            self.assertTrue(edited['provider']['hasKey'])
            self.assertNotIn('offline-secret',str(edited))
            yield from self.call('saveAppearance', version=settings['version'], payload='{"theme":"modern"}', error=True)
            token = yield from self.call('localToken')
            self.assertNotIn(token,str(edited))
            yield from self.call('toolsAgent',enabled=False)
            with closing(HTTPConnection("127.0.0.1",port,timeout=5)) as client:
                client.request('GET','/v1/health',headers={'Authorization':'Bearer '+token})
                response = client.getresponse()
                response.read()
                self.assertEqual(response.status,200)
            yield from self.call('saveProvider',version=edited['version'],
                                 payload='{"endpoint":"https://other.invalid"}',error=True)
            saved = yield from self.call('saveProvider',version=edited['version'],payload='{"http_enabled":false}')
            self.assertFalse(saved['provider']['httpRunning'])
        self.session(scenario)
        def again():
            settings = yield from self.call('settingsState')
            self.assertTrue(settings['provider']['hasKey'])
            self.assertFalse(settings['provider']['httpRunning'])
            self.assertFalse((yield from self.call('toolsState'))['agent'])
            state = yield from self.call('clearProvider',version=settings['version'])
            self.assertFalse(state['provider']['hasKey'])
            self.assertIn('notes',(yield from self.call('releaseHistory',version='latest')))
            self.assertEqual(self.provider.messages,[])
        self.session(again)

    def enable_qq(self):
        state = yield from self.call('settingsState')
        bound = yield from self.call('remoteBind', url='https://example.invalid', code='000000',
                                     version=state['version'])
        self.assertTrue(bound['remote']['bound'])
        self.assertNotIn('synthetic-credential', str(bound))
        before = yield from self.call('saveRemote',version=bound['version'],
                                      payload='{"remote_enabled":true}')
        worker = self.core.remote
        profile = VerifiedAccount('offline-qa', 'QA', 2, CAPABILITIES, True,
                                  ('acknowledge','view_today','view_ddl','view_week'), 2)
        self.assertTrue(worker._verify_account(worker.generation,profile))
        self.assertEqual(worker.proactive_actions, profile.proactive_actions)
        self.assertFalse(state['remote']['qqQueryOnly'])
        self.assertTrue(worker.time_reminders)
        self.assertEqual(json.loads(self.core.remote_contract.request_body)['capabilities'],
                         list(worker.interaction_capabilities))
        self.assertEqual(worker.interaction_capabilities, CAPABILITIES)
        self.assertTrue(worker._calendar_ready())
        return before, (yield from self.call('settingsState'))

    def test_qq_authorization_with_binding_change_and_channel_cutoff(self):
        def scenario():
            before, current = yield from self.enable_qq()
            self.assertNotEqual(before['version'],current['version'])
            values = dict(qq=True,brief=dict(qq=True,enabled=True),authorized=True)
            for cfg, edit in [(before,values), (current,dict(values,authorized=False))]:
                yield from self.call('saveReminders', version=cfg['version'],payload=json.dumps(edit),error=True)
            self.assertFalse((yield from self.call('settingsState'))['reminders']['qq'])
            approved = yield from self.call('saveReminders',version=current['version'],payload=json.dumps(values))
            self.assertTrue(approved['reminders']['qq'])
            self.assertTrue(approved['reminders']['brief']['qq'])
            ledger = self.owner.snapshot['ledger']
            self.assertIn('event.qq',ledger['config_cutovers'])
            self.assertIn('brief.qq',ledger['config_cutovers'])
            state = yield from self.call('remoteUnbind',version=approved['version'])
            self.assertFalse(state['remote']['bound'])
            yield from self.call('testDelivery',slot='test',channel='qq',version=approved['version'],
                                 payload='{"private":true,"brief":{}}',error=True)
            saved = yield from self.call('saveReminders',version=state['version'],
                payload='{"qq":false,"brief":{"qq":false},"authorized":false}')
            self.assertFalse(saved['reminders']['qq'])
            self.assertFalse(saved['reminders']['brief']['qq'])
            self.channels.client.assert_not_called()
        self.session(scenario)

    def test_private_brief_probe_is_unrelated_to_automatic_delivery_ledger(self):
        clock = self
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return clock.now.astimezone(tz) if tz else clock.now.replace(tzinfo=None)
        self.enterContext(patch('desktop_calendar.reminders.qq_reminders.datetime',Clock))
        received = []
        def request(path, token, body):
            payload = json.loads(body)
            received.append(payload)
            return dict(channel="qq",account_id="offline-qa",notification_id=payload['notification_id'],
                        status="sent",outcome="sent",attempt=payload['attempt'])
        self.channels = replace(self.channels,client=lambda _:Mock(request=request))
        def scenario():
            _, state = yield from self.enable_qq()
            driver = self.core.delivery
            initial = self.owner.snapshot['ledger'].copy()
            payload = dict(slot='morning', channel='qq',version=state['version'],
                           payload='{"private":true,"brief":{}}')
            self.assertTrue((yield from self.call('testDelivery',**payload)))
            yield from self.call('testDelivery',**payload,error=True)
            reply = driver.qq.events.get(timeout=4)
            driver.qq.events.put(reply)
            driver.tick()
            self.assertEqual(len(received),1)
            self.assertTrue(received[0]['private'])
            self.assertEqual(received[0]['actions'],[])
            rows = yield from self.call('deliveryTests')
            self.assertEqual(rows[0]['status'],'sent',rows)
            self.assertEqual(initial,self.owner.snapshot['ledger'])
        self.session(scenario)

    def test_windows_probe_status_privacy_and_timeout(self):
        def scenario():
            state = yield from self.call('settingsState')
            driver = self.core.delivery
            initial = self.owner.snapshot['ledger'].copy()
            params = dict(channel='windows',version=state['version'],payload='{"private":false,"brief":{}}')
            yield from self.call('testDelivery',slot='test',**params)
            notice, _, text, actions = self.windows.send.call_args.args
            self.assertIn('不含日历数据',text)
            self.assertFalse(actions)
            self.windows.events.put(('notice_delivery',(notice.key,2,'submitted','')))
            driver.tick()
            self.assertEqual((yield from self.call('deliveryTests'))[0]['status'],'pending')
            self.windows.events.put(('notice_delivery',(notice.key,1,'submitted','')))
            driver.tick()
            self.assertEqual((yield from self.call('deliveryTests'))[0]['status'],'submitted')
            yield from self.call('testDelivery',slot='morning',**params)
            brief = self.windows.send.call_args.args[0]
            self.assertTrue(brief.manual_test)
            self.now += timedelta(minutes=3)
            self.assertEqual((yield from self.call('deliveryTests'))[-1]['status'],'unknown')
            self.assertEqual(initial,self.owner.snapshot['ledger'])
            self.assertEqual(self.windows.send.call_count,2)
        self.session(scenario)

    def test_windows_queue_activation_and_snooze_return_to_same_owner(self):
        from notification_backend import WindowsNotificationBackend
        clock = self
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                if tz:
                    return clock.now.astimezone(tz)
                return clock.now.astimezone(clock.owner.zone).replace(tzinfo=None)
        self.enterContext(patch('desktop_calendar.reminders.time_settings.datetime', Clock))
        self.enterContext(patch('notification_backend.datetime', Clock))
        registration = self.enterContext(patch('notification_backend.NotificationRegistration'))
        transport = self.enterContext(patch('notification_backend.WinRTTransport'))
        transport.return_value.setting.return_value = 0
        windows = WindowsNotificationBackend(self.root, self.root/'data', executable=self.root/'offline.exe')
        self.channels = replace(self.channels, windows=windows)

        def scenario():
            settings = yield from self.call('settingsState')
            yield from self.call('saveReminders', version=settings['version'],
                                 payload='{"enabled":true,"windows":true}')
            cursor = (yield from self.call('subscribe'))['cursor']
            self.owner.apply({'task': alarm()}, cursor=cursor, operation='add')
            plan = self.owner.plans['task']
            self.now = plan.instant
            driver = self.core.delivery
            driver.tick()
            returned = [windows.events.get(timeout=3) for _ in range(2)]
            self.assertEqual(returned[0][0], 'status')
            self.assertEqual(returned[1], ('notice_delivery', (plan.key, 1, 'submitted', '')))
            windows.events.put(returned[1])
            tag, xml = transport.return_value.show.call_args.args
            root = ElementTree.fromstring(xml)
            click = transport.call_args.kwargs['event_sink']
            click((1, root.attrib['launch']))
            driver.tick()
            self.assertEqual(self.read_signal('notification.open'), dict(kind='event', id='task', date='2027-01-01'))
            snooze, = [a.attrib['arguments'] for a in root.iter('action') if 'action=10' in a.attrib['arguments']]
            for _ in range(2):
                click((1, snooze))
                driver.tick()
            self.assertEqual(self.owner.plans['task'].instant, plan.instant+timedelta(minutes=10))
            self.assertEqual(len(self.owner.snapshot['ledger']['timeSnoozes']), 1)
            self.assertEqual(transport.return_value.show.call_count, 1)

        self.session(scenario)
        self.assertFalse(windows._thread.is_alive())
        registration.return_value.close.assert_called_once()
        transport.return_value.remove.assert_called_once_with(transport.return_value.show.call_args.args[0])

    def test_bound_remote_has_only_private_reads_without_agent(self):
        from desktop_calendar.remote_interaction import execute_interaction, ChatError
        def scenario():
            yield from self.call('toolsAgent', enabled=False)
            _, state = yield from self.enable_qq()
            cursor = (yield from self.call('subscribe'))['cursor']
            saved = self.owner.apply({'task': alarm()}, cursor=cursor, operation='add')
            def query(command, **values):
                job = dict(kind='quick_query', schema_version=2, command=command, **values)
                record = dict(session_id='synthetic', request_id=uuid4().hex, interaction=job)
                return execute_interaction(self.core.service, None, None, record, self.now)
            day = '2027-01-01'
            today = dict(start=day, end=day, ddl_only=False)
            result = query('today', **today)
            self.assertIn('draft', str(result))
            self.assertNotIn('reference_until', result)
            self.assertIn('draft', str(query('brief', scope='agenda', date=day)))
            for command, parameters in [('week', today), ('ddl', dict(today, ddl_only=True)),
                                        ('reminders', dict(start=day, end=day, filter='all'))]:
                with self.assertRaises(ChatError) as rejected:
                    query(command, **parameters)
                self.assertEqual(rejected.exception.code, 'unsupported_version')
            self.assertEqual((yield from self.call('subscribe'))['cursor'], saved['cursor'])
            yield from self.call('saveReminders', version=state['version'], payload='{"private":true}')
            protected = (yield from self.call('subscribe'))['cursor']
            self.assertNotEqual(protected, saved['cursor'])
            self.assertNotIn('draft', str(query('today', **today)))
            self.assertNotIn('draft', str(query('brief', scope='agenda', date=day)))
            self.assertEqual((yield from self.call('subscribe'))['cursor'], protected)
            self.assertEqual(self.provider.messages, [])
        self.session(scenario)

    def test_product_qq_worker_uses_desktop_owner_and_handles_live_capability_changes(self):
        from desktop_calendar.remote_interaction import TIME_CAPABILITIES, JOBS
        from test_ir2_interaction import button, create, wire
        from test_ir1_time_queries import shortcut
        from test_remote_service import completion

        def scenario():
            _, state = yield from self.enable_qq()
            worker = self.core.remote
            self.assertFalse(state['remote']['qqQueryOnly'])
            self.core.service.clock = lambda:self.now.timestamp()
            client = Mock()
            client.request.side_effect = lambda path, token, body: completion(body)

            def receive(text='', interaction=None, intent=None, *, ok=True):
                self.now += timedelta(seconds=1)
                msg = dict(msg_id=uuid4().hex, text=text, owner_id='offline-qa',
                           channel='qq', channel_app_id='123456789',
                           conversation_key='qq:123456789:synthetic-qq-user',
                           created_at_ts=int(self.now.timestamp()))
                if interaction is not None:
                    msg['interaction'] = interaction
                _, token, scope, _ = worker.config
                self.provider.replies = [intent] if intent else []
                record = worker._intake(msg, scope)
                self.assertTrue(worker._handle_active(record, client, token, scope, worker.generation))
                row = worker.journal.get(JOBS, record['id'], scope)
                self.assertEqual(row['state'], 'submitted')
                self.assertIs(wire(row)['ok'], ok, wire(row))
                return row

            initial = (yield from self.call('subscribe'))['cursor']
            yield from self.call('toolsAgent', enabled=False)
            week = shortcut('week','2026-12-28','2027-01-03')
            receive('/week', week)
            receive('新建一项活动', ok=False)
            self.assertFalse(self.provider.messages)
            yield from self.call('toolsAgent', enabled=True)
            request = create('模拟讨论', time='13:00', end_time='14:30')
            first = receive('12月28日安排模拟讨论', intent=request)
            ticket = button(first)
            self.assertEqual((yield from self.call('subscribe'))['cursor'],initial)
            limited = VerifiedAccount('offline-qa','QA',2,TIME_CAPABILITIES,True,
                                      ('view_today','snooze_10m','view_week'),2)
            self.assertTrue(worker._verify_account(worker.generation,limited))
            self.assertTrue((yield from self.call('settingsState'))['remote']['qqQueryOnly'])
            self.assertEqual(worker.proactive_actions,('view_today',))
            receive('/today',shortcut('today','2027-01-01'))
            receive('/week',week,ok=False)
            receive(interaction=ticket,ok=False)
            receive('确认',ok=False)
            self.assertEqual((yield from self.call('subscribe'))['cursor'],initial)
            self.assertTrue(worker._verify_account(worker.generation,
                replace(limited,interaction_capabilities=CAPABILITIES)))
            self.assertFalse((yield from self.call('settingsState'))['remote']['qqQueryOnly'])
            preview = receive('12月28日安排模拟讨论',intent=request)
            receive(interaction=ticket,ok=False)
            yield from self.call('toolsAgent',enabled=False)
            saved = receive(interaction=button(preview))
            self.assertTrue(wire(saved)['business_receipt']['outcome']['goal_satisfied'])
            changed = (yield from self.call('subscribe'))['cursor']
            self.assertEqual(changed['revision']['generation'],initial['revision']['generation']+1)
            self.assertIn('模拟讨论',wire(receive('/week',week))['reply_text'])
            receive(interaction=button(saved,'undo'))
            self.assertNotIn('模拟讨论',wire(receive('/week',week))['reply_text'])
            self.assertEqual(len(self.provider.messages),2)
        self.session(scenario)

    def test_restore_fences_grants_and_pending_operations(self):
        self.enterContext(patch('desktop_calendar.user_protection.UserProtection', return_value=self.crypto))
        self.enterContext(patch('desktop_calendar.assistant.llm_provider.UserProtection', return_value=self.crypto))
        path = str(self.root.parent/'previous.dcalbackup')
        args = dict(title='After snapshot', operationId=uuid4().hex, availability='busy',
                    start=dict(local='2027-01-01T12:00',zone='Asia/Shanghai'),
                    end=dict(local='2027-01-01T13:00',zone='Asia/Shanghai'))
        def restore():
            yield from self.call('toolsAgent', enabled=False)
            self.granted = yield from self.grant('mcp')
            self.assertTrue((yield from self.call('backupTo', path=path)))
            self.assertEqual(dcal_client.call(self.granted, 'mcp', 'time_create', args)['status'], 'pending')
            ticket = self.read_signal('tools.review')['ticket']
            result = yield from self.call('toolsDecision', ticket=ticket, approve=True)
            self.assertEqual(result['status'], 'committed')
            self.cursor = (yield from self.call('subscribe'))['cursor']
            self.previous_journal = self.core.journal
            self.previous_journal.put('operation', 'qa-op', 'qa', {'status': 'pending'})
            self.pending = dict(args, operationId=uuid4().hex, title='Pending')
            self.assertEqual(dcal_client.call(self.granted, 'mcp', 'time_create', self.pending)['status'], 'pending')
            self.ticket = self.read_signal('tools.review')['ticket']
            yield from self.call('storageReview', action='restore', path=path)
            yield from self.call('storageApply')
            self.fail('retired owner accepted a request')

        self.session(restore, closes=True)
        response = self.read(self.sequence)
        self.assertEqual(response.get('result'), True, response)
        previous = self.previous_journal
        gate = json.loads((self.root / 'storage-state.json').read_bytes())
        saved = self.root / 'upgrade-snapshots' / gate['protection_snapshot'] / 'profile'
        archived = saved / previous.path.relative_to(self.root)
        self.assertTrue(archived.is_file(), archived)
        with closing(sqlite3.connect(archived.as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
            row = db.execute("SELECT payload FROM records WHERE kind='operation' AND id='qa-op'").fetchone()
            self.assertEqual(json.loads(self.crypto.decrypt(row[0]))['status'], 'pending')
        self.assertEqual(previous.get('operation', 'qa-op', 'qa')['status'], 'cancelled')
        def after():
            self.assertNotEqual(previous.path, self.core.journal.path)
            with self.core.journal.connect() as db:
                self.assertIsNone(db.execute("SELECT 1 FROM records WHERE id='qa-op'").fetchone())
            state = yield from self.call('toolsState')
            self.assertEqual(state['grants'], [])
            self.assertFalse(state['agent'])
            self.assertFalse(state['listening'])
            self.assertNotEqual(self.cursor, (yield from self.call('subscribe'))['cursor'])
            self.assertEqual(len(self.owner.records), 0)
            who = yield from self.grant('mcp')
            yield from self.call('toolsDecision', ticket=self.ticket, approve=True, error=True)
            for old in (args, self.pending):
                self.assertEqual(dcal_client.call(self.granted, 'mcp', 'time_create', old)['status'], 'error')
                replay = dcal_client.call(who, 'mcp', 'time_create', old)
                self.assertEqual(replay['error']['code'], 'operation_conflict')
            self.assertEqual(len(self.owner.records), 0)
        self.session(after)

    def test_frozen_entry_cannot_select_synthetic_channels(self):
        with patch.object(sys,'frozen',True,create=True):
            with self.assertRaisesRegex(ValueError,'invalid_desktop_startup'):
                product_backend.serve_desktop(io.BytesIO(),io.BytesIO(),executable=self.root/'fake.exe',
                                              time_channels=self.channels)
            with self.assertRaisesRegex(ValueError,'isolated_copy_required'):
                product_backend.serve_desktop(io.BytesIO(),io.BytesIO(),isolated_directory=self.root,
                    zone='Asia/Shanghai',time_channels=self.channels,review_upgrade=True)
        self.assertFalse(self.root.exists())
