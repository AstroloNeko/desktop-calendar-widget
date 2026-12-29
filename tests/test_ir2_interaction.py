"""IR-2: Worker -> signed local conversation -> real isolated owner, no network."""
from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
import json
import unittest
from unittest.mock import patch

import test_ir1_time_queries as read
from test_calendar_chat import ScriptedProvider, tool
from desktop_calendar.assistant.calendar_chat_protocol import ChatError
from desktop_calendar.remote_interaction import CAPABILITIES, TIME_INTERACTIONS, TIME_CAPABILITIES, JOBS
from desktop_calendar.remote_notifications import VerifiedAccount
from desktop_calendar.remote_service import RemoteWorker
from desktop_calendar.remote_transport import Unavailable

DAY,NEXT=read.DAY,read.NEXT


def create(title='组会',**fields):
    return tool('propose_events',dict(action='create',items=[dict(fields=dict(title=title,date=DAY,**fields))]))


def change(title=None,action='update',*,many=False,**fields):
    data=dict(action=action)
    if title:
        data['target']=dict(titles=[title],quantity='all_matches' if many else 'one')
    if action=='update':
        data['fields']=fields
    else:
        data.update(fields)
    return tool('propose_events',data)


def ref(source,index=None):
    context=dict(kind='reference',schema_version=2,source_msg_id=source['msg_id'])
    if index is not None:
        context['index']=index
    return context


def button(source,kind='confirm',index=None):
    receipt=json.loads(source['receipt'])['business_receipt']
    act=next(a for a in receipt['available_actions'] if a['kind']==kind and a.get('index')==index)
    return dict(kind='action',schema_version=2,source_msg_id=source['msg_id'],action_id=act['id'])


def wire(row):
    return json.loads(row['receipt'])


class InteractionFixture(read.QueryFixture):
    def start(self, zone='Asia/Shanghai',**options):
        self.connect(zone,**options)
        self.now=read.SENT
        self.provider=self.service.provider=ScriptedProvider([])
        self.service.inference_enabled=lambda:True
        self.restart_worker()

    def restart_worker(self):
        before=self.worker.config
        self.worker.stop()
        self.worker=RemoteWorker(self.service,self.ledger,time_interactions=True)
        self.worker.config=before
        self.profile=VerifiedAccount(read.messages.ACCOUNT,'测试',2,CAPABILITIES)
        self.worker._notification(0,self.profile)
        self.assertEqual(self.worker.interaction_capabilities,TIME_INTERACTIONS)
        self.addCleanup(self.worker.stop)

    def post(self,text='',intent=None,context=None,*,ok=True,delay=0,**kw):
        self.now+=timedelta(seconds=1)
        job=self.make_job(context,text,sent=self.now,**kw)
        self.now+=timedelta(seconds=delay)
        row=read.jobs.RemoteServiceTests.process(self,job,[intent] if intent is not None else [])
        self.assertEqual(row['state'],'submitted',row)
        reply=wire(row)
        self.assertIs(reply['ok'],ok,reply)
        self.assertEqual(reply,json.loads(self.client.request.call_args.args[2]))
        self.assertNotIn('PRIVATE-NOTE',row['receipt'])
        self.assertNotIn('secret',row['receipt'])
        self.assertLessEqual(len(reply['reply_text'].encode()),1450)
        return row

    def value(self,key):
        return self.owner.executor(lambda:self.owner.repo.get_event(key))

    def values(self):
        return self.owner.executor(self.owner.repo.list_events)


class TimeInteractionTests(InteractionFixture,unittest.TestCase):
    def test_renewed_session_does_not_reactivate_pending_review(self):
        self.start()
        original = self.value('old')
        draft = self.post('改Legacy', change('Legacy', date=NEXT))
        self.worker._notification(0, replace(self.profile, interaction_capabilities=TIME_CAPABILITIES))
        self.restart_worker()
        self.post(context=button(draft), ok=False)
        self.post('确认', ok=False)
        self.assertEqual(self.value('old'), original)
        fresh = self.post('改Legacy', change('Legacy', date=NEXT))
        self.worker._notification(0, self.profile)
        self.restart_worker()
        self.post(context=button(fresh))
        self.assertNotEqual(self.value('old'), original)

    def test_interrupted_revocation_closes_worker_until_new_grant(self):
        self.start()
        before = self.value('old')
        draft = self.post('改Legacy', change('Legacy', date=NEXT))
        with patch.object(self.ledger, 'put', side_effect=OSError('synthetic journal failure')):
            with self.assertRaises(OSError):
                self.worker._notification(0, replace(self.profile, interaction_capabilities=TIME_CAPABILITIES))
        self.assertFalse(self.worker._current(0))
        self.worker._notification(0, self.profile)
        self.post(context=button(draft), ok=False)
        self.assertEqual(before, self.value('old'))

    def test_disabled_binding_retires_received_and_outgoing_jobs(self):
        self.start()
        before = self.value('old')
        draft = self.post('改Legacy', change('Legacy', date=NEXT))
        incoming = self.make_job(button(draft), sent=self.now)
        self.worker._intake(incoming, read.jobs.SERVER)
        query = self.make_job(read.shortcut('week', DAY, '2027-01-03'), '/week', sent=self.now)
        outbound = self.worker._intake(query, read.jobs.SERVER)
        self.client.request.side_effect = Unavailable('offline')
        self.assertFalse(self.worker._handle(outbound, self.client, 'test', read.jobs.SERVER, 0))
        self.assertIn('Legacy', json.loads(self.client.request.call_args.args[2])['reply_text'])
        binding = self.worker.config
        self.worker.configure({'remote_enabled': False})
        self.worker.config = binding
        self.restart_worker()
        self.client.request.side_effect = lambda path,token,b:read.jobs.completion(b)
        retry = read.jobs.RemoteServiceTests.process(self, query)
        self.assertTrue(retry['query_withheld'])
        self.assertNotIn('Legacy', json.loads(self.client.request.call_args.args[2])['reply_text'])
        delayed = read.jobs.RemoteServiceTests.process(self, incoming)
        self.assertFalse(wire(delayed)['ok'])
        self.assertEqual(before, self.value('old'))

    def test_legacy_change_review_confirm_readback_direct_undo(self):
        self.start()
        before=self.value('old')
        review=self.post('把Legacy推迟一天',change('Legacy',shift_days=1))
        self.assertIn('2027-01-03',wire(review)['reply_text'])
        self.assertEqual(before,self.value('old'))
        saved=self.post('确认')
        self.assertEqual(wire(saved)['business_receipt']['result_type'],'update')
        self.assertEqual(self.value('old'),replace(before,fields=dict(before.fields,due='2027-01-02T09:00')))
        self.assertEqual(self.changes[-1]['ids'],['old'])
        self.assertIn('undo_reference',wire(saved)['business_receipt'])
        self.service.inference_enabled=lambda:False
        self.post('撤销')
        self.assertEqual(before,self.value('old'))
        self.post('撤销',ok=False)
        self.assertEqual(len(self.provider.messages),1)

    def test_cross_midnight_reference_keeps_block_fixed_deadline_and_undo(self):
        self.start()
        self.apply(read.sample())
        before=self.value('night')
        query=self.post('/tomorrow',context=read.shortcut('tomorrow',NEXT))
        self.assertIn('06:00',wire(query)['reply_text'])
        self.assertIn('17:45',wire(query)['reply_text'])
        self.assertIn('reference_until',wire(query)['business_receipt'])
        self.assertEqual(query['interaction_reply']['targets'][1]['id'],'night')
        review=self.post('把第 2 个推迟半小时',change(shift_minutes=30),ref(query,2))
        self.assertIn('06:30',wire(review)['reply_text'])
        self.assertEqual(wire(review)['reply_text'].count('17:45'),2)
        self.service.inference_enabled=lambda:False
        saved=self.post(context=button(review))
        block=self.value('night').timing['blocks'][0]
        self.assertEqual(block['start']['local'],DAY+'T22:30')
        self.assertEqual(block['end']['local'],NEXT+'T06:30')
        self.assertEqual(block['blockId'],'a')
        self.assertEqual(self.value('night').timing['deadline'],before.timing['deadline'])
        self.post(context=button(review),ok=False)
        self.post('撤销',context=ref(saved))
        self.assertEqual(self.value('night'),before)
        self.post(context=button(saved,'undo'),ok=False)

    def test_point_date_allday_and_linked_block(self):
        self.start()
        for title, args, kind in [
            ('值班',dict(time='22:00',end_date=NEXT,end_time='06:00',deadline=dict(mode='linked_end')),'timed'),
            ('交书',{},'date'),('汇报',dict(time='15:00'),'point'),('出差',dict(all_day=True),'allDay')]:
            review=self.post('安排'+title,create(title,**args))
            saved=self.post(context=button(review))
            self.assertEqual(wire(saved)['business_receipt']['result_type'],'create')
            item=next(r for r in self.values() if r.fields['title']==title)
            if kind=='timed':
                self.assertEqual(item.timing['deadline'],dict(mode='linked_end',source='blockEnd'))
                self.post('把值班推迟半小时',change(title,shift_minutes=30))
                self.assertIn('06:30',wire(self.post('确认'))['reply_text'])
            else:
                self.assertEqual(item.timing['anchor']['kind'],kind)
        self.assertEqual(len(self.values()),5)

    def test_candidate_and_revision_never_auto_confirm(self):
        self.start()
        self.apply(read.sample())
        before=self.snapshot()
        options=self.post('同名值班推迟一小时',change('同名值班',shift_minutes=60))
        self.assertEqual(len(wire(options)['business_receipt']['available_actions']),2)
        draft=self.post(context=button(options,'select_candidate',2))
        amended=self.post('地点在西区',tool('revise_event',dict(fields=dict(notes='西区'))))
        self.assertIn('西区',wire(amended)['reply_text'])
        self.post(context=button(draft),ok=False)
        self.post(context=button(options,'select_candidate',1),ok=False)
        self.assertEqual(self.snapshot(),before)
        self.post(context=button(amended))
        self.assertEqual(sum(r.fields['notes']=='西区' for r in self.values()),1)

    def test_high_risk_delete_two_distinct_confirmations(self):
        self.start()
        self.apply(read.sample())
        first=self.post('删除全部同名值班',change('同名值班','delete',many=True))
        self.assertIn('删除这批',wire(first)['reply_text'])
        self.post('确认',ok=False)
        second=self.post(context=button(first))
        self.assertIn('最终确认删除',wire(second)['reply_text'])
        self.post(context=button(first),ok=False)
        self.post('删除这批',ok=False)
        self.assertEqual(len(self.values()),5)
        saved=self.post('最终确认删除')
        self.assertEqual(len(self.values()),3)
        self.post(context=button(saved,'undo'))
        self.assertEqual(len(self.values()),5)


    def test_single_delete_cancelled_then_explicit_confirm(self):
        self.start()
        op=self.post('删除Legacy',change('Legacy','delete'))
        self.post('确认',ok=False)
        self.post('取消')
        self.post(context=button(op),ok=False)
        review=self.post('删除Legacy',change('Legacy','delete'))
        self.assertIn('确认删除',wire(review)['reply_text'])
        saved=self.post('确认删除')
        self.assertIsNone(self.value('old'))
        self.post('撤销',context=ref(saved))
        self.assertEqual(self.value('old').fields['notes'],'secret')

    def test_delayed_undo_uses_original_grant_for_text_reference_and_button(self):
        self.start()
        original=self.value('old')
        for mode in ('direct','reference','button'):
            with self.subTest(mode=mode):
                review=self.post('删除Legacy',change('Legacy','delete'),delay=2)
                saved=self.post(context=button(review),delay=2)
                self.assertIsNone(self.value('old'))
                context={'direct':None,'reference':ref(saved),'button':button(saved,'undo')}[mode]
                self.now+=timedelta(seconds=3)
                undone=self.post('' if mode=='button' else '撤销',context=context,delay=3)
                self.assertIn('已撤销原操作',wire(undone)['reply_text'])
                self.assertEqual(self.value('old'),original)
                self.post(context=button(saved,'undo'),delay=2,ok=False)
                self.assertEqual(self.value('old'),original)

    def test_delayed_commands_cannot_predate_review_or_outlive_undo(self):
        self.start()
        original=self.value('old')
        self.post('删除Legacy',change('Legacy','delete'),delay=5)
        self.now-=timedelta(seconds=3)
        self.post('确认删除',delay=4,ok=False)
        self.assertEqual(self.value('old'),original)
        saved=self.post('确认删除',delay=5)
        self.now-=timedelta(seconds=3)
        self.post('撤销',delay=4,ok=False)
        self.assertIsNone(self.value('old'))
        self.now+=timedelta(seconds=595)
        self.post('撤销',context=ref(saved),delay=3,ok=False)
        self.assertIsNone(self.value('old'))

    def test_complete_uncomplete_and_cancelled_proposal(self):
        self.start()
        self.apply(read.sample())
        self.post('完成外勤',change('外勤','complete',done=True))
        self.post('确认')
        done=self.value('offsite')
        self.assertTrue(done.fields['done'])
        op=self.post('外勤取消完成',change('外勤','complete',done=False))
        self.post(context=button(op,'cancel'))
        self.assertEqual(done,self.value('offsite'))
        self.post('外勤取消完成',change('外勤','complete',done=False))
        self.post('确认')
        self.assertFalse(self.value('offsite').fields['done'])

    def test_natural_query_clarification_and_original_number(self):
        self.start()
        self.apply(read.sample())
        self.post('周一有几项',tool('clarify',dict(missing='date')))
        result=self.post('28日的值班',tool('query_events',dict(start=DAY,end=DAY,keyword='值班')))
        self.assertIn('共 2 项',wire(result)['reply_text'])
        self.assertEqual([r['id'] for r in result['interaction_reply']['targets']],['other','night'])
        self.assertIn('周一有几项',str(self.provider.messages[-1]))
        self.assertNotIn('PRIVATE-NOTE',str(self.provider.messages))
        self.post('把第 2 个改到明天',context=ref(result,1),ok=False)
        self.post('把第 2 个和第 1 个都改了',context=ref(result,1),ok=False)
        self.post('改到明天',context=ref(result),ok=False)
        self.post('改到明天',context=ref(result,2),ok=False)
        self.post('把第 3 个改到明天',context=ref(result,3),ok=False)
        self.assertEqual(len(self.provider.messages),2)
        self.post('把第二项改到明天',change(date=NEXT),ref(result))
        self.post('确认')
        self.assertEqual(self.value('night').timing['blocks'][0]['end']['local'],'2026-12-30T06:00')

    def test_no_model_for_unknown_slash_disabled_or_malformed_tool(self):
        self.start()
        self.post('/no-such-command',ok=False)
        self.service.inference_enabled=lambda:False
        self.post('新增',ok=False)
        self.post('/week',context=read.shortcut('week',DAY,'2027-01-03'))
        self.assertFalse(self.provider.messages)
        self.service.inference_enabled=lambda:True
        for bad in (tool('confirm',dict()),tool('propose_events',dict(action='update',event_id='old')),
                    dict(content='操作已完成'),dict(tool_calls=2*create()['tool_calls'])):
            self.post('随便修改',bad,ok=False)
        self.post('确认',ok=False)
        self.assertEqual(len(self.values()),1)

    def test_decline_unsupported_homonyms_and_references(self):
        self.start()
        multi=read.fixture.native('multi')
        self.apply(dict(multi=replace(multi,fields=dict(multi.fields,title='Legacy'))))
        before=self.snapshot()
        batch=self.post('把Legacy改到明天',change('Legacy',date=NEXT))
        self.assertEqual(len(wire(batch)['business_receipt']['available_actions']),1)
        bad=next(i for i,x in enumerate(self.service.journal.get('session',batch['session_id'],
                 batch['owner'])['event_input']['targets'],1) if not x)
        self.post(str(bad),ok=False)
        self.assertEqual(self.snapshot(),before)

    def test_stale_preview_after_desktop_undo_or_changed_authority(self):
        self.start()
        review=self.post('Legacy推迟一天',change('Legacy',shift_days=1))
        op=review['operation_ids'][0]
        with self.assertRaises(ChatError):
            self.service.confirm_operation(review['session_id'],op,review['owner'])
        old=self.value('old')
        self.apply(dict(old=replace(old,fields=dict(old.fields,title='桌面已改'))))
        self.owner.request('timeUndo',dict(cursor=self.owner.request('subscribe',{})['cursor'],
                                           target='add-synthetic',operation='desktop-undo'))
        self.assertEqual(self.value('old'),old)
        self.post(context=button(review),ok=False)
        self.post('确认',ok=False)
        another=self.post('Legacy推迟一天',change('Legacy',shift_days=1))
        self.worker._notification(0,replace(self.profile,interaction_capabilities=TIME_CAPABILITIES))
        self.post('确认',ok=False)
        self.post(context=button(another),ok=False)
        self.assertEqual(self.value('old'),old)

    def test_stale_selection_and_undo_history_head(self):
        self.start()
        self.apply(read.sample())
        options=self.post('完成同名值班',change('同名值班','complete',done=True))
        op=self.post('第 2 个')
        saved=self.post(context=button(op))
        self.post(context=button(options,'select_candidate',1),ok=False)
        self.post('/today',context=read.shortcut())
        self.post('撤销',ok=False)
        self.owner.request('timePatch',dict(cursor=self.owner.request('subscribe',{})['cursor'],
            operation='desktop-at-top',eventId='old',fields=dict(title='桌面修改')))
        self.post('撤销',context=ref(saved),ok=False)
        self.assertEqual(self.value('old').fields['title'],'桌面修改')
        self.assertEqual(sum(v.fields['done'] for v in self.values()),1)

    def test_revoke_routing_privacy_and_expiry(self):
        self.start()
        self.apply(read.sample())
        origin=self.post('/today',context=read.shortcut())
        before=len(self.provider.messages)
        self.post('把第2个移到明天',context=ref(origin,2),key='qq:123456789:other',ok=False)
        self.post('把第2个移到明天',context=ref(origin,2),key='qq:123456780:user',app='123456780',ok=False)
        self.now+=timedelta(minutes=16)
        self.post('把第2个移到明天',context=ref(origin,2),ok=False)
        self.assertEqual(len(self.provider.messages),before)
        draft=self.post('改Legacy',change('Legacy',date=NEXT))
        self.settings(private=True)
        self.post(context=button(draft),ok=False)
        private=self.post('/today',context=read.shortcut())
        self.assertNotIn('同名值班',private['receipt'])
        self.assertNotIn('reference_until',private['receipt'])
        self.post('修改',ok=False)
        self.settings(private=False)
        self.post('确认',ok=False)
        self.assertEqual(self.value('old').fields['due'],'2027-01-01T09:00')

    def test_lost_response_and_duplicate_job_one_commit(self):
        self.start()
        self.post('安排组会',create())
        job=self.make_job(None,'确认',sent=self.now)
        first=self.worker._intake(job,read.jobs.SERVER)
        self.client.request.side_effect=Unavailable('offline')
        self.assertFalse(self.worker._handle(first,self.client,'test',read.jobs.SERVER,0))
        body=self.client.request.call_args.args[2]
        self.restart_worker()
        self.client.request.side_effect=lambda path,token,b:read.jobs.completion(b)
        retry=read.jobs.RemoteServiceTests.process(self,job)
        self.assertEqual(retry['state'],'submitted')
        self.assertEqual(body,self.client.request.call_args.args[2])
        self.assertEqual(len(self.changes),1)
        self.assertEqual(len(self.values()),2)

    def test_restart_after_confirmed_commit_recovers_without_execution(self):
        self.start()
        self.post('安排值班',create())
        job=self.make_job(None,'确认',sent=self.now)
        record=self.worker._intake(job,read.jobs.SERVER)
        with patch('desktop_calendar.assistant.time_pending.finish',side_effect=OSError('power loss')):
            with patch('desktop_calendar.remote_time_interaction.recover_turn',return_value=None):
                self.worker._handle(record,self.client,'test',read.jobs.SERVER,0)
        self.assertEqual(self.ledger.get(JOBS,record['id'],read.jobs.SERVER)['state'],'uncertain')
        self.restart_worker()
        with patch.object(self.owner,'_commit',side_effect=AssertionError('must not repeat')):
            restored=read.jobs.RemoteServiceTests.process(self,job)
        self.assertTrue(wire(restored)['business_receipt']['outcome']['goal_satisfied'])
        self.assertEqual(len(self.changes),1)

    def test_restart_after_readback_mismatch_never_claims_success(self):
        self.start()
        self.post('Legacy改期',change('Legacy',date=DAY))
        with patch.object(self.owner.repo,'get_event',return_value=None):
            partial=self.post('确认',ok=False)
        self.assertEqual(wire(partial)['business_receipt']['result_type'],'partial')
        self.assertNotIn('undo_reference',partial['receipt'])
        self.assertEqual(self.value('old').fields['due'],DAY+'T09:00')
        self.post('确认',ok=False)
        self.assertEqual(len(self.changes),1)

    def test_precommit_failure_rolls_back_and_cannot_reconfirm(self):
        self.start()
        before=self.snapshot()
        op=self.post('Legacy改期',change('Legacy',date=DAY))
        with patch.object(self.owner.repo,'_commit',side_effect=OSError('disk')):
            self.post(context=button(op),ok=False)
        self.post('确认',ok=False)
        self.assertEqual(self.snapshot(),before)

    def test_dst_gaps_folds_offsets_and_elapsed_shift(self):
        self.start('America/New_York')
        for stamp in ['2026-03-08T02:30','2026-11-01T01:15']:
            intent=create(time=stamp[11:])
            data=json.loads(intent['tool_calls'][0]['function']['arguments'])
            data['items'][0]['fields']['date']=stamp[:10]
            row=self.post('安排组会',tool('propose_events',data),ok=False)
            self.assertIn('重复时刻',wire(row)['reply_text'])
        explicit=self.post('上海晚上九点',create(time='21:00',zone='Asia/Shanghai'))
        self.assertIn('Asia/Shanghai',explicit['receipt'])
        self.assertIn('+08:00',explicit['receipt'])
        self.assertIn('America/New_York',explicit['receipt'])

    def test_forbidden_reference_does_not_unlock_by_model(self):
        self.start()
        self.apply(read.sample())
        result=self.post('/today',context=read.shortcut())
        self.post('把第2个改到明天',change('Legacy',date=NEXT),ref(result,2),ok=False)
        self.post('把第2个改到明天',create(),ref(result,2),ok=False)
        self.post('确认',ok=False)
        self.assertEqual(len(self.values()),5)

    def test_privacy_change_redacts_queued_card_and_its_actions(self):
        self.start()
        job=self.make_job(None,'新增事项',sent=self.now)
        self.provider.replies=[create('仅供本人')]
        record=self.worker._intake(job,read.jobs.SERVER)
        with patch.object(self.worker,'_upload',return_value=False):
            self.worker._handle(record,self.client,'test',read.jobs.SERVER,0)
        self.settings(private=True)
        self.settings(private=False)
        stored=read.jobs.RemoteServiceTests.process(self,job)
        body=json.loads(self.client.request.call_args.args[2])
        self.assertTrue(stored['query_withheld'])
        self.assertNotIn('仅供本人',str(body))
        self.assertNotIn('business_receipt',body)
        self.post(context=button(stored),ok=False)
        self.post('确认',ok=False)
        self.assertEqual(len(self.values()),1)
