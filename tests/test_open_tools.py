"""Only synthetic profiles, fake crypto, loopback and a provider spy."""
from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from calendar_core import Event
from event_input import build_event_candidate
from desktop_calendar.bridge_runtime import BridgeRuntime
from desktop_calendar.open_tools import SCOPES, encode
from desktop_calendar.tools_http import Endpoint, mac
from test_calendar_runtime import EphemeralProtection


class OpenToolsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)/'profile'
        self.crypto = EphemeralProtection()
        self.provider = Mock()
        self.changes, self.messages = [], []
        self.start()
        self.assertFalse(self.endpoint.server)
        self.endpoint.desktop('toolsAgent',dict(enabled=False))
        self.client = self.grant(list(SCOPES.values()))
        self.addCleanup(self.check_provider)

    def check_provider(self):
        self.assertFalse(self.provider.mock_calls)
        self.assertFalse(self.r._core.configuration.load()['api_key'])

    def start(self):
        self.r = BridgeRuntime(self.folder,self.changes.append,provider=self.provider,protector=self.crypto)
        self.addCleanup(self.r.stop)
        self.endpoint = Endpoint(self.r,self.messages.append)
        self.addCleanup(self.endpoint.close)
        self.tools = self.endpoint.tools

    def grant(self,scopes,kind='mcp'):
        return self.endpoint.desktop('toolsGrant',dict(label='demo',kind=kind,scopes=scopes))['id']

    def call(self,method,args,op=None,client=None):
        req = dict(method=method,args=args,requestId='demo',version=1)
        if op: req.update(operationId=op)
        return self.r._call(lambda:self.tools.invoke(client or self.client,req))

    def create(self):
        op = uuid4().hex
        args = dict(title='demo',date='2026-12-16',event_type='ddl')
        result = self.call('events_create',args,op)
        self.assertEqual(result['status'],'committed')
        self.assertEqual(result,self.call('events_create',args,op))
        with self.assertRaisesRegex(ValueError,'operation_conflict'):
            self.call('events_create',dict(args,title='other'),op)
        return result['data']['id']

    def pending(self,identifier,complete=False):
        row = self.call('events_get',dict(id=identifier))['data']
        args = dict(id=identifier,expectedRevision=row['revision'])
        if not complete: args.update(patch=dict(title='changed'))
        op = uuid4().hex
        result = self.call('events_complete' if complete else 'events_update',args,op)
        self.assertEqual(result['status'],'pending')
        return op,self.messages[-1]['params']['ticket']

    def decide(self,ticket,approve=True):
        return self.endpoint.desktop('toolsDecision',dict(ticket=ticket,approve=approve))

    def test_private_review_uses_validated_candidate_and_not_agent_explanation(self):
        identifier = self.create()
        row = self.call('events_get',dict(id=identifier))['data']
        op = uuid4().hex
        args = dict(id=identifier,expectedRevision=row['revision'],
                    patch=dict(date='2026-12-19',time='09:30',title='<script>'))
        self.assertEqual(self.call('events_update',args,op), {'status':'pending'})
        review = self.messages[-1]['params']
        summary = review['summary']
        self.assertEqual((summary['scope'],summary['operation']), ('events.update',op))
        changes = {r['field']:(r['before'],r['after']) for r in summary['rows'] if r['before']!=r['after']}
        self.assertEqual(changes['标题'], ('demo','<script>'))
        self.assertNotIn('结束日期',changes)
        self.assertEqual(changes['开始日期'], ('2026-12-16','2026-12-19'))
        self.assertEqual(changes['时刻'], ('未设置','09:30'))
        self.assertEqual(self.call('events_get',dict(id=identifier))['data'],row)
        self.decide(review['ticket'],False)
        _,ticket = self.pending(identifier,True)
        complete = self.messages[-1]['params']['summary']
        self.assertEqual(complete['scope'],'events.complete')
        self.assertEqual([r['field'] for r in complete['rows'] if r['before']!=r['after']],['状态'])
        self.decide(ticket,False)

    def test_review_exposes_indirect_end_and_cleared_reminder(self):
        def project():
            current = Event('sample','review','2026-12-15T12:00',duration_days=3,reminder=15)
            candidate = build_event_candidate(dict(date='2026-12-16',time=None),
                current=current,identifier=current.id,context=self.r._store)
            return self.tools._review(current,candidate,'events_update',uuid4().hex)
        rows = self.r._call(project)['rows']
        changes = {r['field']:(r['before'],r['after']) for r in rows if r['before']!=r['after']}
        self.assertEqual(changes['结束日期'],('2026-12-17','2026-12-18'))
        self.assertEqual(changes['提醒'],('提前 15 分钟','无'))

    def test_commands(self):
        with patch.object(self.r,'_invalidate_reminders',wraps=self.r._invalidate_reminders) as tick:
            identifier = self.create()
            self.assertTrue(tick.called)
        self.assertEqual([c['ids'] for c in self.changes],[[identifier]])
        for m in ('events_list','ddl_list'):
            self.assertEqual(self.call(m,dict(start='2026-12-16',end='2026-12-17'))['data']['items'][0]['id'],identifier)
        self.call('categories_list',{})
        for complete in (False,True):
            op,ticket = self.pending(identifier,complete)
            with self.assertRaises(ValueError):
                self.call('toolsDecision',dict(ticket=ticket,approve=True))
            self.assertEqual(self.decide(ticket)['status'],'committed')
            with self.assertRaises(ValueError): self.decide(ticket)
            self.assertEqual(self.call('operations_get',dict(operationId=op))['status'],'committed')
        self.r.undo()
        self.assertFalse(self.call('events_get',dict(id=identifier))['data']['done'])
        self.r.redo()
        self.assertTrue(self.call('events_get',dict(id=identifier))['data']['done'])

    def test_approval_fences(self):
        identifier = self.create()
        reader = self.grant(['events.read'],'cli')
        op,ticket = self.pending(identifier)
        with self.assertRaises(ValueError): self.call('operations_get',dict(operationId=op),client=reader)
        with self.assertRaises(ValueError): self.call('events_create',{},uuid4().hex,reader)
        self.call('operations_cancel',dict(operationId=op))
        self.assertEqual(self.messages[-1],dict(method='tools.reviewClosed',params=dict(ticket=ticket)))
        with self.assertRaises(ValueError): self.decide(ticket)
        _,ticket = self.pending(identifier)
        self.create()
        with self.assertRaises(ValueError): self.decide(ticket)
        _,ticket = self.pending(identifier)
        self.endpoint.desktop('toolsRevoke',dict(id=self.client))
        with self.assertRaises(ValueError): self.decide(ticket)
        self.assertEqual(self.call('events_get',dict(id=identifier),client=reader)['data']['title'],'demo')

    def test_epoch_repair_preserves_unknown_and_committed_reservations(self):
        from desktop_calendar.open_tools import Tools
        op, memo = uuid4().hex, uuid4().hex
        args = dict(title='synthetic',date='2026-12-16')
        with patch.object(self.tools,'proof',side_effect=TimeoutError):
            with self.assertRaises(TimeoutError):
                self.call('events_create',args,op)
        with patch.object(self.r._store.repository,'commit_memo',side_effect=OSError):
            with self.assertRaises(ValueError):
                self.call('memos_create',dict(content='private'),memo)
        self.r.storage_session.state['epoch'] = uuid4().hex
        def reload_tools():
            self.tools = self.r.executor(lambda:Tools(self.r,self.messages.append))
        reload_tools()
        self.assertFalse(self.tools.agent)
        with self.assertRaisesRegex(ValueError,'denied'):
            self.call('events_create',args,op)
        client = self.r._call(lambda:self.tools.control('toolsGrant',
            dict(label='demo',kind='cli',scopes=['events.create','memos.create'])))['id']
        reload_tools()
        for method, payload, key in [('events_create',args,op),('memos_create',dict(content='other'),memo)]:
            with self.assertRaisesRegex(ValueError,'not_found'):
                self.call('operations_get',dict(operationId=key),client=client)
            with self.assertRaisesRegex(ValueError,'operation_conflict'):
                self.call(method,payload,key,client)
        self.assertFalse(self.r.request('memoState',{})['items'])
        self.assertEqual(self.call('events_create',args,uuid4().hex,client)['status'],'committed')
        ledger = self.tools.path.with_name('retired-operations.dpapi')
        raw = self.crypto.decrypt(ledger.read_bytes())
        for value in (op,memo,'private','synthetic'):
            self.assertNotIn(value.encode(),raw)
        ledger.write_bytes(b'broken')
        reload_tools()
        self.assertTrue(self.tools.broken)
        self.assertFalse(self.tools.grants)

    def test_revoke_retirement_failure_and_restart(self):
        op = uuid4().hex
        args = dict(content='private')
        proof = self.call('memos_create',args,op)
        with patch('desktop_calendar.open_tools.atomic',side_effect=OSError):
            with self.assertRaisesRegex(ValueError,'tools_control_failed'):
                self.endpoint.desktop('toolsRevoke',dict(id=self.client))
        self.assertEqual(self.call('memos_create',args,op),proof)
        self.endpoint.desktop('toolsRevoke',dict(id=self.client))
        self.endpoint.close()
        self.r.stop()
        self.start()
        client = self.grant(['memos.create'])
        with self.assertRaisesRegex(ValueError,'operation_conflict'):
            self.call('memos_create',args,op,client)
        self.assertEqual(len(self.r.request('memoState',{})['items']),1)

    def test_memos(self):
        c = self.grant(['memos.create'],'cli')
        for method in ('memos_list','memos_get','memos_update','memos_delete','memoState','memoReceipt'):
            with self.assertRaises(ValueError): self.call(method,{},client=c)
        op = uuid4().hex
        a = dict(content='private')
        proof = self.call('memos_create',a,op,c)
        self.assertEqual(proof['status'],'committed')
        self.assertNotIn('private',str(proof)+str(self.messages))
        self.assertFalse(proof['data']['undo'])
        self.endpoint.close()
        self.r.stop()
        self.start()
        self.assertFalse(self.tools.agent)
        self.assertEqual(proof,self.call('memos_create',a,op,c))
        for _ in range(32): self.call('memos_create',a,uuid4().hex,c)
        self.assertEqual(self.call('memos_create',a,op,c)['status'],'unknown')
        self.assertEqual(len(self.r.request('memoState',{})['items']),33)
        self.assertFalse(self.changes)

    def test_v1_refuses_time_write(self):
        with self.assertRaisesRegex(ValueError,'unsupported_version'):
            self.call('time_create',dict(title='no conversion'),uuid4().hex)
        self.assertFalse(self.tools.pending)
        self.assertFalse(self.changes)

    def test_time_contract_read_grant_and_cursor(self):
        args = dict(start='2026-12-16', stop='2026-12-17', zone='Asia/Shanghai', limit=1)
        self.create()
        self.create()
        cli = self.grant(['events.read'],'cli')
        self.assertEqual(self.call('time_capabilities',{},client=cli)['data']['writeContracts'],[1])
        first = self.call('time_range',args)['data']
        self.assertEqual(first['contract'],2)
        self.assertFalse(first['incomplete'])
        row = first['items'][0]
        self.assertEqual(row['deadline'],'2026-12-16')
        self.assertIsNone(row['floatingTime'])
        self.assertNotIn('notes',row)
        more = dict(args,cursor=first['nextCursor'])
        second = self.call('time_range',more)['data']
        self.assertIsNone(second['nextCursor'])
        self.assertNotEqual(second['items'][0]['eventId'],row['eventId'])
        with self.assertRaisesRegex(ValueError,'stale_cursor'):
            self.call('time_range',more,client=cli)
        with self.assertRaisesRegex(ValueError,'stale_cursor'):
            self.call('time_range',dict(more,zone='UTC'))
        with self.assertRaisesRegex(ValueError,'denied'):
            self.call('time_range',args,client=self.grant(['categories.read']))
        for extra in [dict(stop='2027-02-02'),dict(limit=True),dict(approved=True)]:
            with self.assertRaises(ValueError):
                self.call('time_range',dict(args,**extra))
        self.create()
        with self.assertRaisesRegex(ValueError,'stale_cursor'):
            self.call('time_range',more)
        self.endpoint.desktop('toolsRevoke',dict(id=cli))
        with self.assertRaisesRegex(ValueError,'denied'):
            self.call('time_range',args,client=cli)

    def test_http(self):
        port = self.endpoint.server.server_port
        credential=self.tools.credential(self.client)
        key = json.loads(self.crypto.decrypt(credential.read_bytes()))['secret']
        def post(route,body,**headers):
            conn=HTTPConnection('127.0.0.1',port,timeout=3)
            try:
                conn.request('POST','/tools/v1/'+route,body,{'Content-Type':'application/json','X-Client':self.client,**headers})
                res=conn.getresponse()
                return json.loads(res.read()) if res.status==200 else res.status
            finally: conn.close()
        nonce = uuid4().hex
        self.assertEqual(post('challenge',encode(dict(nonce=nonce)),Origin='null'),403)
        challenge = post('challenge',encode(dict(nonce=nonce)))
        value=challenge['challenge']
        self.assertEqual(challenge['signature'],mac(key,('server:'+nonce+':'+value).encode()))
        body=encode(dict(version=1,method='categories_list',args={},requestId='1'))
        headers={'X-Challenge':value,'X-Signature':mac(key,b'call:'+value.encode()+b':'+body)}
        result=post('call',body,**headers)
        self.assertEqual(result['result']['status'],'ok')
        self.assertEqual(result['signature'],mac(key,b'result:'+value.encode()+b':'+encode(result['result'])))
        self.assertEqual(post('call',body,**headers),403)
        challenge = post('challenge',encode(dict(nonce=uuid4().hex)))['challenge']
        body = encode(dict(version=1,requestId='read',method='time_range',
                           args=dict(start='2026-12-16',stop='2026-12-17',zone='UTC')))
        result = post('call', body, **{'X-Challenge':challenge,
                      'X-Signature':mac(key,b'call:'+challenge.encode()+b':'+body)})
        self.assertEqual(result['result']['data']['contract'],2)

        def signed_write():
            value=post('challenge',encode(dict(nonce=uuid4().hex)))['challenge']
            body=encode(dict(version=1,requestId='2',operationId=uuid4().hex,
                             method='events_create',args=dict(title='over HTTP',date='2026-12-16')))
            return body,{'X-Challenge':value,'X-Signature':mac(key,b'call:'+value.encode()+b':'+body)}
        body,headers=signed_write()
        self.assertEqual(post('call',body,**headers)['result']['status'],'committed')
        self.assertEqual(post('call',body,**headers),403)
        self.grant(['events.read'],'cli')
        body,headers=signed_write()
        self.endpoint.desktop('toolsRevoke',dict(id=self.client))
        self.assertFalse(credential.exists())
        self.assertEqual(post('call',body,**headers),403)
        self.assertEqual(len(self.changes),1)

    def test_expiry_rejection_and_version(self):
        identifier=self.create()
        op,ticket=self.pending(identifier)
        with patch('desktop_calendar.open_tools.time') as clock:
            clock.monotonic.return_value=10**12
            self.assertEqual(self.call('operations_get',dict(operationId=op))['status'],'expired')
        with self.assertRaises(ValueError): self.decide(ticket)
        _,ticket=self.pending(identifier)
        self.assertEqual(self.decide(ticket,False)['status'],'cancelled')
        with self.assertRaisesRegex(ValueError,'unsupported_version'):
            self.r._call(lambda:self.tools.invoke(self.client,dict(version=2)))
        self.assertEqual(len(self.changes),1)

    def test_disabled_agent_and_cli_only(self):
        service = self.r._core.service
        sid = service.new_session()['session_id']
        for source in ('desktop','loopback-http'):
            with self.assertRaisesRegex(ValueError,'内置助理已关闭'):
                service.send_message(sid,'test',uuid4().hex,source=source)
        self.endpoint.desktop('toolsRevoke',dict(id=self.client))
        self.assertIsNone(self.endpoint.server)
        self.client = self.grant(list(SCOPES.values()),'cli')
        self.test_commands()
        self.endpoint.desktop('toolsAgent',dict(enabled=True))
        self.create()

    def test_lost_reply_and_restore_fence(self):
        op = uuid4().hex
        args = dict(content='secret')
        with patch.object(self.tools,'emit',side_effect=OSError):
            with self.assertRaises(OSError):
                self.call('memos_create',args,op)
        self.assertEqual(self.call('memos_create',args,op)['status'],'committed')
        with self.assertRaises(ValueError): self.endpoint.fence_restore(0)
        self.endpoint.fence_restore(1)
        self.assertIsNone(self.endpoint.server)
        with self.assertRaises(ValueError): self.call('categories_list',{})

    def test_reservation_failure_and_unknown_never_replays(self):
        op=uuid4().hex
        args=dict(content='test')
        with patch.object(self.tools,'save',side_effect=OSError):
            with self.assertRaises(OSError): self.call('memos_create',args,op)
        with patch.object(self.r._store.repository,'commit_memo',side_effect=OSError):
            with self.assertRaises(ValueError): self.call('memos_create',args,op)
        self.assertEqual(self.call('memos_create',args,op)['status'],'unknown')
        self.assertEqual(self.r.request('memoState',{})['items'],[])

    def test_revoke_before_queued_approval(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        identifier = self.create()
        _,ticket=self.pending(identifier)
        entered,release=Event(),Event()
        original=self.tools.save
        def paused():
            entered.set()
            assert release.wait(3)
            original()
        with ThreadPoolExecutor(2) as pool, patch.object(self.tools,'save',side_effect=paused):
            revoke=pool.submit(self.endpoint.desktop,'toolsRevoke',dict(id=self.client))
            self.assertTrue(entered.wait(3))
            approval=pool.submit(self.decide,ticket)
            release.set()
            revoke.result()
            with self.assertRaises(ValueError): approval.result()
        self.assertEqual(len(self.changes),1)
