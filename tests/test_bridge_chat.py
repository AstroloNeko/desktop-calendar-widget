from concurrent.futures import Future
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from uuid import uuid4

from desktop_calendar.bridge_chat import AgentPanel
from desktop_calendar.bridge_runtime import BridgeRuntime
from test_calendar_chat import ScriptedProvider, tool
from test_calendar_runtime import EphemeralProtection


class AgentBridgeTests(unittest.TestCase):
    day = '2026-12-04'

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)/'profile'
        self.changes = []
        self.provider = ScriptedProvider([])
        self.protector = EphemeralProtection()
        self.start()

    def start(self):
        self.runtime = BridgeRuntime(self.directory,self.changes.append,provider=self.provider,protector=self.protector)
        self.addCleanup(self.runtime.stop)
        self.chat = AgentPanel(self.runtime)
        self.addCleanup(self.chat.close)
        self.view = self.read()

    def read(self,sid='latest'):
        return self.chat.request('agentState',dict(sid=sid,page='0'))

    def act(self,method,**params):
        self.view = self.chat.request(method,dict(sid=self.view['sid'],version=self.view['version'],**params))
        return self.view

    def send(self,text,replies):
        self.provider.replies = replies
        return self.act('agentSend',message=text,request=uuid4().hex)

    def create(self):
        return self.send('新增事项，2026-12-04验收会议',[tool('propose_events',dict(action='create',
            items=[dict(fields=dict(title='验收会议',date=self.day))]))])

    def test_shared_views_receipt_incremental_update_and_restart(self):
        self.runtime.request('renderMonth',dict(date=self.day,page='0'))
        result = self.create()
        self.assertEqual(result['status'],'succeeded',result)
        self.assertTrue(result['result']['goal_satisfied'])
        self.assertEqual(self.read(),result)
        session=self.runtime.service.get_session(result['sid'])
        receipt=self.chat.request('agentResult',dict(sid=result['sid'],epoch=result['epoch'],kind='request',ref=session['messages'][-1]['request_id']))
        self.assertTrue(receipt['known'])
        self.assertIn('验收会议',receipt['message'])
        self.assertEqual(len(self.changes),1)
        identifier, = self.changes[0]['ids']
        patch = self.runtime.request('renderEvent',dict(date=self.day,id=identifier))
        self.assertEqual((patch['row']['title'],patch['metrics']['projections']),('验收会议',0))
        self.chat.close()
        self.runtime.stop()
        self.start()
        self.assertEqual(self.view['messages'],result['messages'])
        with self.assertRaisesRegex(ValueError,'变化'):
            self.chat.request('agentClear',dict(sid=result['sid'],version=result['version']))
        self.act('agentClear')
        self.assertEqual(self.view['messages'],[])
        self.assertEqual(len(self.changes),1)

    def test_select_update_cancel_and_double_confirm(self):
        self.create()
        self.create()
        def propose():
            return self.send('把验收会议改到16:00',[tool('propose_events',dict(action='update',
                target=dict(start=self.day,end=self.day,titles=['验收会议'],quantity='one'),fields=dict(time='16:00')))])
        self.runtime.service.auto_execute=False
        state=propose()
        self.assertEqual(state['status'],'clarification_required',state)
        self.assertEqual(len(state['candidates']),2)
        chosen=state['candidates'][0]['id']
        self.act('agentSelect',candidate=chosen)
        card=self.view['card']
        p=dict(operation=card['operation_id'],revision=str(card['revision']))
        stale=dict(sid=self.view['sid'],version=self.view['version'],**p)
        self.act('agentCancel',**p)
        with self.assertRaises(ValueError):
            self.chat.request('agentConfirm',stale)
        self.assertEqual(len(self.changes),2)
        self.act('agentNew')
        propose()
        self.act('agentSelect',candidate=chosen)
        card=self.view['card']
        stale=dict(sid=self.view['sid'],version=self.view['version'],operation=card['operation_id'],revision=str(card['revision']))
        result=self.chat.request('agentConfirm',stale)
        self.assertEqual(result['status'],'succeeded',result)
        with self.assertRaises(ValueError):
            self.chat.request('agentConfirm',stale)
        self.assertEqual(len(self.changes),3)
        row=self.runtime.request('editorRead',dict(kind='event',id=chosen,date=self.day,page='0'))
        self.assertEqual(row['values']['time'],'16:00')

    def test_waiting_model_does_not_occupy_calendar_owner(self):
        started,release=Event(),Event()
        def timeout(*args):
            started.set()
            release.wait(4)
            raise TimeoutError()
        self.provider.complete=timeout
        result=Future()
        signals=[]
        self.chat.submit('agentSend',dict(sid=self.view['sid'],version=self.view['version'],
            message='查询今天的事项',request=uuid4().hex),lambda r,e:result.set_result((r,e)),lambda:signals.append(1))
        try:
            self.assertTrue(started.wait(2))
            self.assertEqual(self.runtime.request('day',dict(date=self.day))['items'],[])
            cursor=self.runtime.request('health',{})['cursor']
            edit=self.runtime.request('create',dict(date=self.day,title='模型等待期间写入',cursor=cursor,operation='parallel-creation'))
            self.assertEqual(self.runtime.request('day',dict(date=self.day))['items'][0]['id'],edit['ids'][0])
            self.chat.submit('agentState',dict(sid='latest',page='0'),lambda r,e:self.assertTrue(r['busy']),lambda:None)
        finally:
            release.set()
        state,error=result.result(4)
        self.chat.close()
        self.assertIsNone(error)
        self.assertEqual(state['errorCode'],'model_unavailable')
        self.assertEqual(len(signals),2)
        self.assertEqual(len(self.changes),1)
        self.assertEqual(self.changes[0]['operation'],'parallel-creation')
