import unittest
from contextlib import ExitStack
from unittest.mock import patch
from uuid import uuid4

import test_time_runtime as fixture
from desktop_calendar.tools_http import Endpoint


def at(clock):
    return dict(local='2027-01-01T'+clock,zone='Asia/Shanghai')


class ExternalTimes(unittest.TestCase):
    runtime = fixture.RuntimeTests.runtime

    def setUp(self):
        fixture.RuntimeTests.setUp(self)
        self.lifecycle = self.enterContext(ExitStack())
        self.owner = self.lifecycle.enter_context(self.runtime())
        self.messages = []
        self.crypto = fixture.EphemeralProtection()
        self.open_endpoint()
        self.api.desktop('toolsAgent',dict(enabled=False))
        self.client = self.grant(['events.read','events.create','events.update'])
        self.args = dict(title='sample',start=at('12:00'),end=at('13:00'),
                         availability='busy',deadlineAtEnd=True)

    def open_endpoint(self):
        self.api = Endpoint(self.owner,self.messages.append,time_protection=self.crypto)
        self.addCleanup(self.api.close)

    def grant(self, scopes):
        return self.api.desktop('toolsGrant',dict(kind='mcp',label='Demo',scopes=scopes))['id']

    def call(self, method, args, op=None, client=None):
        req = dict(version=1,requestId='sample',method=method,args=args)
        if op:
            req['operationId'] = op
        return self.api.call(lambda:self.api.tools.invoke(client or self.client,req))

    def propose(self, method='time_create', args=None):
        op = uuid4().hex
        self.assertEqual(self.call(method,args or self.args,op),dict(status='pending'))
        return op,self.messages[-1]['params']['ticket']

    def decide(self, ticket, allow=True, ack=False):
        return self.api.desktop('toolsDecision',dict(ticket=ticket,approve=allow,warningsAccepted=ack))

    def test_memo_isolated_receipts(self):
        args = dict(content='private-memo')
        op = uuid4().hex
        before = self.owner.request('subscribe', {})
        with self.assertRaisesRegex(ValueError, 'denied'):
            self.call('memos_create', args, op)
        client = self.grant(['memos.create'])
        result = self.call('memos_create', args, op, client)
        self.assertEqual(result['status'], 'committed')
        self.assertEqual(set(result['data']), {'id','undo'})
        self.assertFalse(result['data']['undo'])
        self.assertEqual(result, self.call('memos_create', args, op, client))
        self.assertEqual(before, self.owner.request('subscribe', {}))
        self.assertNotIn(args['content'], repr((self.messages,self.owner.snapshot)))
        self.assertEqual(self.owner.request('memoState', {})['revision'], 1)
        with self.assertRaisesRegex(ValueError, 'denied'):
            self.call('memoState', {}, client=client)
        with self.assertRaisesRegex(ValueError, 'not_found'):
            self.call('operations_get', dict(operationId=op))
        self.assertFalse(self.changes)

    def test_shared_desktop_revision_and_approval(self):
        with self.assertRaisesRegex(ValueError,'denied'):
            self.call('categories_list',{})
        reader = self.grant(['categories.read'])
        result = self.call('categories_list',{},client=reader)['data']
        self.assertEqual(result['items'],self.owner.request('subscribe',{})['categories'])
        with self.assertRaisesRegex(ValueError,'denied'):
            self.call('time_range',{},client=reader)
        query = dict(date='2027-01-01',page='0')
        month = self.owner.request('renderMonth',query)
        op, ticket = self.propose()
        key = self.decide(ticket)['data']['id']
        row = self.owner.request('renderEvent',dict(date=query['date'],id=key))['row']
        self.assertEqual(row['title'],self.args['title'])
        with self.assertRaisesRegex(ValueError,'stale_cursor'):
            self.owner.request('undo',dict(cursor=month['cursor'],operation='stale-undo'))
        _, ticket = self.propose(args=dict(self.args,title='second'))
        self.owner.request('undo',dict(cursor=self.changes[-1]['cursor'],operation='operator-undo'))
        self.assertNotIn(key,self.owner.records)
        with self.assertRaises(ValueError):
            self.decide(ticket,ack=True)
        self.assertEqual(self.call('time_create',self.args,op)['status'],'committed')
        self.assertNotIn(key,self.owner.records)
        self.assertEqual(len(self.changes),2)

    def test_create_move_undo(self):
        op,t = self.propose()
        self.assertFalse(self.changes)
        self.assertEqual(self.call('time_create',self.args,op)['status'],'pending')
        self.assertEqual(len(self.messages),1)
        with self.assertRaises(ValueError):
            self.call('toolsDecision',dict(ticket=t,approve=True))
        result = self.decide(t)
        self.assertEqual(result['status'],'committed')
        key = result['data']['id']
        self.assertEqual(self.call('time_create',self.args,op),result)
        self.assertEqual(len(self.changes),1)
        query = dict(start='2027-01-01',stop='2027-01-04',zone='Asia/Shanghai')
        data = self.call('time_range',query)['data']
        row = next(r for r in data['items'] if r['eventId']==key)
        self.assertEqual(row['deadline']['clock'],'13:00')
        move = dict(id=key,blockId=row['blocks'][0]['blockId'],start=at('23:00'),
                    end=dict(local='2027-01-02T01:00',zone='Asia/Shanghai'),expectedRevision=data['revision'])
        _,ticket = self.propose('time_move',move)
        self.assertEqual(self.decide(ticket)['status'],'committed')
        self.assertEqual(self.changes[-1]['last'],'2027-01-02')
        self.assertEqual(self.owner.records[key].timing['blocks'][0]['blockId'],move['blockId'])
        self.owner.request('timeUndo',dict(target=self.changes[-1]['operation'],operation='undo-move',
                                           cursor=self.changes[-1]['cursor']))
        self.assertEqual(self.owner.records[key].timing['blocks'][0]['end'],at('13:00'))
        self.assertEqual(len(self.changes),3)
        self.assertEqual(self.call('operations_get',dict(operationId=op)),result)

    def test_conflict_requires_independent_ack(self):
        self.decide(self.propose()[1])
        _,t = self.propose()
        self.assertTrue(self.messages[-1]['params']['summary']['warnings'])
        with self.assertRaises(ValueError):
            self.decide(t)
        self.assertEqual(len(self.changes),1)
        _,t = self.propose()
        self.assertEqual(self.decide(t,ack=True)['status'],'committed')

    def test_denial_stale_expiry_and_revoke(self):
        op,t = self.propose()
        self.assertEqual(self.decide(t,False)['status'],'cancelled')
        self.assertEqual(self.call('time_create',self.args,op)['status'],'cancelled')
        op,t = self.propose()
        with patch('desktop_calendar.open_tools.time.monotonic',return_value=10**12):
            with self.assertRaises(ValueError):
                self.decide(t)
        op,t = self.propose()
        fixture.RuntimeTests.add(self,self.owner,fixture.native())
        with self.assertRaises(ValueError):
            self.decide(t)
        op,t = self.propose()
        other = self.grant(['events.read'])
        with self.assertRaises(ValueError):
            self.call('operations_get',dict(operationId=op),client=other)
        with self.assertRaises(ValueError):
            self.call('time_create',self.args,uuid4().hex,other)
        self.api.desktop('toolsRevoke',dict(id=self.client))
        with self.assertRaises(ValueError):
            self.decide(t)
        self.assertEqual(len(self.changes),1)

    def test_restart_and_lost_result(self):
        op,t = self.propose()
        with patch.object(self.owner,'notify',side_effect=OSError):
            with self.assertRaises(ValueError):
                self.decide(t)
        pending,t = self.propose()
        self.api.close()
        self.open_endpoint()
        self.assertEqual(self.call('time_create',self.args,op)['status'],'committed')
        self.assertEqual(self.call('time_create',self.args,pending)['status'],'unknown')
        self.assertFalse(self.api.tools.pending)
        self.assertEqual(len(self.owner.records),2)

    def test_restart_owner(self):
        op,t = self.propose()
        result = self.decide(t)
        self.api.close()
        self.lifecycle.close()
        self.owner = self.lifecycle.enter_context(self.runtime())
        self.open_endpoint()
        self.assertEqual(self.call('operations_get',dict(operationId=op)),result)
        with self.assertRaisesRegex(ValueError,'operation_conflict'):
            self.call('time_create',dict(self.args,title='different'),op)
        self.assertEqual(len(self.changes),1)

    def test_unrepresentable_move(self):
        fixture.RuntimeTests.add(self,self.owner,fixture.native())
        revision = self.api.call(self.api.tools.revision)
        for key in ('old','task'):
            with self.assertRaisesRegex(ValueError,'unsupported_version'):
                self.propose('time_move',dict(id=key,blockId='a',expectedRevision=revision,
                                            start=at('09:00'),end=at('10:00')))
        self.assertFalse(self.messages)
        self.assertEqual(len(self.changes),1)

    def test_fixed_deadline(self):
        from test_time_editor import timed
        saved = self.owner.request('timeEditorSave',dict(
            cursor=self.owner.request('subscribe',{})['cursor'],operation='seed-one',
            eventId=None,draft=timed()))
        key = saved['eventId']
        original = self.owner.records[key].timing
        args = dict(id=key,blockId=original['blocks'][0]['blockId'],
                    start=dict(local='2027-01-02T17:00',zone='Asia/Shanghai'),
                    end=dict(local='2027-01-02T19:00',zone='Asia/Shanghai'),
                    expectedRevision=self.api.call(self.api.tools.revision))
        _,ticket = self.propose('time_move',args)
        self.assertTrue(self.messages[-1]['params']['summary']['warnings'])
        self.assertEqual(self.decide(ticket,ack=True)['status'],'committed')
        self.assertEqual(original['deadline'],self.owner.records[key].timing['deadline'])

    def test_dst_and_unknown(self):
        args = dict(self.args,start=dict(local='2027-11-07T01:30',zone='America/New_York'),
                    end=dict(local='2027-11-07T01:30',zone='America/New_York',fold=1))
        with self.assertRaisesRegex(ValueError,'ambiguous_time'):
            self.propose(args=args)
        args['start']['fold'] = 0
        op,t = self.propose(args=args)
        rows = self.messages[-1]['params']['summary']['rows']
        self.assertIn('-04:00',rows[0]['after'])
        self.assertIn('-05:00',rows[1]['after'])
        with patch.object(self.owner.repo,'_commit',side_effect=OSError('fault')):
            with self.assertRaises(ValueError):
                self.decide(t)
        self.assertEqual(self.call('time_create',args,op)['status'],'unknown')
        self.assertFalse(self.changes)
        self.assertFalse(self.api.tools.pending)

    def test_invalid(self):
        for extra in [dict(approved=True),dict(end=at('11:00')),dict(start=dict(
                local='2027-03-14T02:30',zone='America/New_York')),dict(deadlineAtEnd=1)]:
            with self.assertRaises(ValueError):
                self.propose(args=dict(self.args,**extra))
        with self.assertRaisesRegex(ValueError,'unsupported_version'):
            self.call('events_get',dict(id='old'))
        self.assertFalse(self.changes)
        self.assertFalse(self.messages)
