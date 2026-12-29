"""QQ v2 adapter. Only a negotiated worker may enter a time-owner conversation."""
from datetime import datetime, timezone
import re
import secrets
import sqlite3

from .assistant import time_pending as pending
from .assistant import time_reminder_plan as reminders
from .assistant.calendar_chat_protocol import ChatError, envelope, fail, fingerprint
from .assistant.operation_plan import selected_reply
from .assistant.time_event_plan import bind_target, build_preview, describe, match, require_target
from .assistant.time_intent import interpret
from .remote_history import describe_response
from .remote_interaction import (
    ACTION_USE, JOBS, TIME_INTERACTIONS, TTL, UNDO_REPLIES, _ORDINAL, _reference_number,
    interaction_capability, time_owner,
)
from .remote_time_queries import TEXT_BUDGET, _agenda, _privacy_version, read_time_query
from .time_contract import _day

_CANCEL = ('取消','取消操作','不删','不删除','算了')
_PROMPTS = dict(date='请补充具体日期。',time='请补充起止时间。',target='请补充事项标题或引用查询结果。',
                intent='请说明要查询或修改的内容。')


def enabled(worker):
    return (worker.time_interactions and bool(worker.time_authority) and worker.interaction_version==2
            and set(TIME_INTERACTIONS)<=set(worker.interaction_capabilities))


def business_receipt(service, record, response):
    """All numbered content is in reply_text. v2 event rows cannot express end instants."""
    info = response['time_reply']
    kind = info['type']
    expires = int(service.clock())+TTL
    receipt = dict(schema_version=2,result_type=kind,summary=describe_response(response),
                   events=[],available_actions=[])
    local = dict(expires_at_ts=expires,targets=[],actions={})
    if not record.get('time_turn') or record.get('channel')!='qq' or record.get('interaction_version')!=2:
        return receipt,local

    def add(action,until,index=None,**binding):
        token = secrets.token_urlsafe(24)
        item = dict(id=token,kind=action,expires_at_ts=until)
        if index is not None:
            item['index']=index
        receipt['available_actions'].append(item)
        local['actions'][token]=dict(binding,kind=action,expires_at_ts=until)
        return token

    if kind=='query' and any(info.get('targets',())):
        local['targets']=info['targets']
        receipt['reference_until']=expires
    if kind=='candidates':
        for i,target in enumerate(info['choices'],1):
            if target:
                add('select_candidate',int(info['expires']),index=i,position=i,revision=info['revision'])
    if kind=='confirmation':
        op=response['pending_operation']
        stage=op['stage']
        until=min(expires,int(op['expires']))
        receipt['pending_confirmation']=dict(stage=stage,expires_at_ts=until)
        fields=dict(operation_id=op['operation_id'],revision=op['revision'],stage=stage)
        if stage!='awaiting_remote_authorization':
            add('confirm',until,**fields)
        add('cancel',until,**fields)
    outcome=response.get('operation_result')
    if (kind=='confirmation' and 'configuration_plan' in response['pending_operation']['preview']
            or kind=='config_update'):
        from .remote_reminder_receipt import reminder_fields
        reminder_fields(receipt, response)
    if outcome:
        receipt['outcome']={k:outcome[k] for k in ('committed','changed','goal_satisfied')}
        if info.get('undo_until'):
            receipt['undo_reference']=add('undo',int(info['undo_until']),operation_id=outcome['operation_id'])
    return receipt,local


class TimeTurn:
    """The service lock serializes conversation state. Only the owner executor touches the calendar."""
    def __init__(self, worker, record, scope, generation):
        self.service,self.worker,self.record=worker.service,worker,record
        self.scope,self.generation=scope,generation
        self.owner=time_owner(self.service.gateway)
        self.journal,self.now=self.service.journal,self.service.clock
        self.sid,self.user=record['session_id'],record['owner']
        self.request_id=record['request_id']
        self.sent=datetime.fromisoformat(record['reference_now'])
        self.text=record['text'].strip()
        self.word=self.text.strip(' 。！!')
        self.context=record.get('interaction') or {}
        self.claimed=False
        self.session=self.service.get_session(self.sid,self.user)
        self.guard=self.owner.executor(self._guard)

    def _guard(self):
        self.owner._ensure()
        snap=self.owner.snapshot
        return dict(epoch=snap['revision'].epoch,policy=_privacy_version(snap),zone=self.owner.zone_id,
                    private=snap['config'].get('private',False) is not False,
                    binding=fingerprint(self.worker.config), authority=self.worker.time_authority)

    def check_authority(self):
        w,r=self.worker,self.record
        if (not w._current(self.generation) or not enabled(w) or self.service.stopped
                or r.get('time_authority') != w.time_authority
                or not r.get('time_turn') or r.get('channel')!='qq' or r.get('interaction_version')!=2
                or r.get('verified_scope')!=self.scope or w.config[2]!=self.scope or not r.get('route')
                or r['agent_journal']!=w.agent_journal or time_owner(w.service.gateway) is not self.owner
                or self.context and interaction_capability(self.context) not in w.interaction_capabilities
                or self._guard()!=self.guard):
            fail('远程服务授权或档案已变化，请重新发送。','remote_authorization_changed')

    def owned(self, function):
        def run():
            self.check_authority()
            return function()
        return self.owner.executor(run)

    @staticmethod
    def check_size(text):
        if len(text.encode('utf8'))>TEXT_BUDGET:
            fail('无法完整显示，请缩小范围或在桌面月历核对。','preview_too_long')

    def reply(self,text,kind='message',*,status='ok',operation_result=None,pending_operation=None,
              error_code=None,**info):
        self.check_size(text)
        return envelope(self.sid,self.request_id,status=status,assistant_message=text,plain_reminder=True,
                        operation_result=operation_result,pending_operation=pending_operation,error_code=error_code,
                        time_query=self.guard,time_reply=dict(info,type=kind))

    def origin(self,msg_id):
        row=self.worker.journal.get(JOBS,fingerprint([self.scope,msg_id]),self.scope)
        local=row.get('interaction_reply',{})
        if (row.get('verified_scope')!=self.scope or row['state']!='submitted'
                or row.get('notify_status')!='sent' or row.get('query_withheld')
                or row.get('agent_journal')!=self.worker.agent_journal
                or row.get('time_query_guard')!=self.guard or not row.get('time_turn')
                or row.get('route')!=self.record['route'] or row.get('owner')!=self.user
                or row.get('session_id')!=self.sid or local.get('expires_at_ts',0)<=self.now()
                or datetime.fromisoformat(row['reference_now'])>self.sent):
            fail('原回执未确认送达、已过期或不属于本会话，请重新查询。','reference_conflict')
        return row,local

    def offered(self, op):
        shown=self.session.get('visible_preview') or {}
        if (not op or shown.get('id')!=op['operation_id'] or shown.get('source')!=pending.SOURCE
                or shown.get('revision')!=op['revision']):
            fail('当前没有有效的确认预览。','operation_conflict')
        _, local=self.origin(shown['msg'])
        if not any(a.get('operation_id')==op['operation_id'] and a.get('revision')==op['revision']
                   and a.get('stage')==op['stage'] for a in local['actions'].values()):
            fail('原预览已失效。','operation_conflict')
        return op

    def button(self, msg, token=None):
        origin,local=self.origin(msg)
        if token is None:  # A direct or quoted undo can only use the original undo grant.
            token=next((k for k,v in local['actions'].items() if v['kind']=='undo'),None)
        action=local['actions'].get(token)
        if not action or action['expires_at_ts']<=self.now():
            fail('该操作已失效。','action_expired')
        key=fingerprint([origin['id'],token])
        try:
            self.worker.journal.get(ACTION_USE,key,self.scope)
        except ChatError as err:
            if err.code!='authentication_failed':
                raise
        else:
            fail('该按钮已经处理过。','action_already_used')
        self.worker.journal.put(ACTION_USE,key,self.scope,dict(used_at=self.now()))
        kind=action['kind']
        if kind=='undo':
            return self.owned(lambda:pending.undo(self,action))
        if kind=='select_candidate':
            return self.select(action['position'],action['revision'])
        op=self.offered(pending.pending(self))
        if (kind not in ('confirm','cancel') or op['operation_id']!=action['operation_id']
                or op['revision']!=action['revision'] or op['stage']!=action['stage']
                or kind=='confirm' and op['stage']=='awaiting_remote_authorization'):
            fail('当前预览与按钮不匹配。','operation_conflict')
        if kind=='cancel':
            return self.cancel()
        return self.owned(lambda:pending.approve(self,op,pending.CONFIRM[op['stage']]))

    def cancel(self):
        pending.retire(self)
        return self.reply('已取消，未修改日历。','cancelled',status='cancelled')

    def query(self,args=None):
        targets=[]
        keys=[]
        if args is None:
            text=read_time_query(self.owner,self.context,self.text,self.sent,
                                 datetime.fromtimestamp(self.now(),timezone.utc),targets=targets,reminder_keys=keys)
            name=self.context['command']
        else:
            name='ddl' if args.get('ddl_only') else 'agenda'
            first,last=_day(args['start']),_day(args['end'])
            if not 0<=(last-first).days<=366 or name=='ddl' and args.get('done'):
                fail('请指定一年内的日期范围，截止列表只含未完成项。')
            text=_agenda(self.owner,dict(args,command=name),first,last,self.guard['private'],
                         targets=targets,keyword=args.get('keyword',''))
        pending.retire(self)
        if keys and self.reminder_tools():
            reminders.remember(self, keys)
        kind={'brief':'brief','reminders':'reminder_query'}.get(name,'query')
        if any(targets):
            hint='\n引用此消息并指明编号可预览修改。'
            if len((text+hint).encode())<=TEXT_BUDGET:
                text+=hint
        return self.reply(text,kind,targets=targets)

    def select(self, index, revision):
        waiting=self.session.get('event_input') or {}
        if (not revision or waiting.get('revision')!=revision or waiting['guard']!=self.guard
                or waiting['expires']<=self.now() or not 1<=index<=len(waiting['targets'])):
            fail('候选已失效，请重新查询。','operation_conflict')
        self.origin(waiting['message'])
        return self.owned(lambda:self.propose(waiting['plan'],[waiting['targets'][index-1]]))

    def propose(self, proposal, targets=None):
        if proposal['action']=='create':
            targets=[]
        if targets is None:
            target=proposal['target']
            clarification=self.session.get('clarification') or {}
            words=self.text
            if clarification.get('expires',0)>self.now() and clarification.get('guard')==self.guard:
                words+='\n'+clarification['request']
            if any(title.strip() not in words for title in target['titles']):
                fail('请给出事项原题或引用原查询。','reference_conflict')
            keys=match(self.owner,target)
            targets=[bind_target(self.owner,key) for key in keys]
            if target['quantity']=='all_matches':
                if (proposal['action']!='delete' or not re.search('全[部都]|所有|整批|这批|都删|清空',self.text)
                        or not re.search('删|清空',self.text)):
                    fail('请明确指定要整批删除的范围。','clarification_required')
            elif len(keys)>1:
                lines=[f'{i}. '+describe(self.owner,self.owner.records[k],alarm=False)
                       for i,k in enumerate(keys,1)]
                text='请按编号选择一项\n'+'\n'.join(lines)
                self.check_size(text)
                pending.retire(self)
                revision=secrets.token_hex(16)
                expires=self.now()+TTL
                self.session['event_input']=dict(plan=proposal,guard=self.guard,targets=targets,
                    message=self.record['msg_id'],revision=revision,expires=expires)
                return self.reply(text,'candidates',status='clarification_required',choices=targets,
                                  revision=revision,expires=expires)
        preview=build_preview(self.owner,proposal,targets)
        stage='confirm'
        if proposal['action']=='delete':
            stage='reviewing_batch' if len(targets)>1 else 'reviewing_specific'
        return pending.show(self,pending.new_operation(self,preview,stage))

    def reminder_tools(self):
        return self.worker.time_reminders and 'proactive_action' in self.worker.interaction_capabilities

    def natural(self, target=None, *, reminder_only=False):
        if self.text.startswith(('/','／')) or not self.text:
            fail('无法识别此命令，请发送 /help。','unsupported_version')
        op=pending.pending(self)
        if target:
            self.owned(lambda:require_target(self.owner,target))
        question=self.session.get('clarification')
        if question and (question.get('guard')!=self.guard or question.get('expires',0)<=self.now()):
            question=None
        name,args=interpret(self.service,self.text,self.sent,self.owner.zone,locked=bool(target),
                            pending=bool(op) and not target,question=question if not target else None,
                            extra=reminders.tools() if self.reminder_tools() else None)
        def plan():
            if not self.service.inference_enabled():
                fail('内置助理已停用。','model_unavailable')
            if reminder_only and name != 'propose_reminder_action':
                fail('该编号只用于处理原查询中的提醒。','reference_conflict')
            if name in reminders.NAMES and self.reminder_tools() and not target:
                return reminders.dispatch(self, name, args)
            if name=='query_events':
                return self.query(args)
            if name=='clarify':
                prompt=_PROMPTS[args['missing']]
                if target or op:
                    fail('请重新引用原消息并补充完整信息，或取消后重试。','clarification_required')
                pending.retire(self)
                self.session['clarification']=dict(request=self.text,prompt=prompt,guard=self.guard,
                                                    expires=self.now()+TTL)
                return self.reply(prompt,'clarification',status='clarification_required')
            if name=='revise_event':
                self.offered(op)
                pending.require_current(self,op)
                prior=op['preview']
                if prior['action'] not in ('update','create'):
                    fail('请先取消当前操作，再单独发起修改。','operation_conflict')
                proposal=prior['proposal']
                patch=args['fields']
                if not patch:
                    fail('未提供修改内容。')
                merged=dict(proposal['fields'])
                if patch.keys() & {'date','end_date','time','end_time','shift_minutes','shift_days','all_day'}:
                    for k in ('shift_minutes','shift_days'):
                        merged.pop(k,None)
                merged.update(patch)
                return self.propose(dict(proposal,fields=merged),prior['targets'])
            if target:
                require_target(self.owner,target)
                return self.propose(args,[target])
            return self.propose(args)
        return self.owned(plan)

    def run(self):
        self.owned(lambda:None)
        kind=self.context.get('kind')
        if kind=='quick_query':
            return self.owned(self.query)
        if not -60 <= self.now()-self.sent.timestamp() < TTL:
            fail('消息已过期，请重新发送。','action_expired')
        if kind in ('proactive_action', 'proactive_reference'):
            from .reminders.time_remote import process_notice
            return self.owned(lambda: process_notice(self))
        if self.reminder_tools() and not self.context:
            if self.word in ('查看提醒设置','查看提醒配置'):
                return self.owned(lambda:reminders.settings(self))
            if self.word in ('开启隐私保护','关闭隐私保护'):
                return self.owned(lambda:reminders.configure(self,dict(private=self.word=='开启隐私保护')))
        if self.guard['private']:
            op=pending.pending(self)
            if (self.reminder_tools() and op and op['preview']['object_type']=='time_config'
                    and op['guard']==self.guard):
                if kind=='action':
                    return self.button(self.context['source_msg_id'],self.context['action_id'])
                if not self.context and self.word in _CANCEL:
                    return self.cancel()
                if not self.context and self.word in pending.CONFIRM.values():
                    self.offered(op)
                    return self.owned(lambda:pending.approve(self,op,self.word))
            fail('已启用隐私保护，请在桌面月历操作。','privacy_enabled')
        if kind=='action':
            return self.button(self.context['source_msg_id'],self.context['action_id'])
        if kind=='reference':
            msg=self.context['source_msg_id']
            if self.word in UNDO_REPLIES:
                return self.button(msg)
            _,local=self.origin(msg)
            choices=local['targets']
            if len(choices)>1 and not _ORDINAL.search(self.text):
                fail('请在引用消息中明确指定事项编号。','reference_conflict')
            index=_reference_number(self.context,self.text,len(choices))
            if not choices[index-1]:
                fail('此项不支持引用修改，请在桌面月历查看。','reference_conflict')
            return self.natural(choices[index-1])
        if kind:
            fail('此交互尚未启用。','unsupported_version')
        if self.word in UNDO_REPLIES:
            last=self.session.get('time_last')
            if not last:
                fail('没有可撤销的远程操作。','action_expired')
            return self.button(last)
        if self.word in _CANCEL:
            return self.cancel()
        if self.word in set(pending.CONFIRM.values())|{'确认执行'}:
            op=self.offered(pending.pending(self))
            answer='确认' if self.word=='确认执行' else self.word
            return self.owned(lambda:pending.approve(self,op,answer))
        waiting=self.session.get('event_input')
        if waiting:
            choices=[dict(id=str(i),title='') for i in range(1,len(waiting['targets'])+1)]
            selected=selected_reply(re.sub(r'\s+','',self.word),choices)
            if selected:
                return self.select(int(selected),waiting['revision'])
        if _ORDINAL.search(self.word) or self.word.isdigit():
            if self.session.get('reminder_input') and self.reminder_tools() and _ORDINAL.search(self.word):
                return self.natural(reminder_only=True)
            fail('请引用原消息并确认编号，不会按当前日历顺序猜测。','reference_conflict')
        return self.natural()


def execute_turn(worker,record,scope,generation):
    turn=TimeTurn(worker,record,scope,generation)
    try:
        response=turn.run()
    except (ValueError, TypeError, OverflowError, KeyError, OSError, sqlite3.Error, RuntimeError) as err:
        if turn.claimed:
            return dict(status='uncertain',error_code='execution_uncertain')
        if isinstance(err,ChatError):
            response=turn.reply(str(err),'failed',status='failed',error_code=err.code)
        else:
            # Do not reflect untrusted fields, IDs, provider text or raw errors in QQ.
            message='此安排无法安全修改，请核对时间或在桌面月历处理。'
            if 'ambiguous_time' in str(err) or 'nonexistent_time' in str(err):
                message='所选时区存在跳时或重复时刻，请换一个明确的时刻。'
            response=turn.reply(message,'failed',status='failed',error_code='invalid_arguments')
    turn.session['time_last']=record['msg_id']
    turn.journal.put('session',turn.sid,turn.user,turn.session)
    return response


def recover_turn(worker, record, scope, generation):
    """Recover only what SQLite can prove. No model, resubmission or second confirmation."""
    try:
        turn=TimeTurn(worker,record,scope,generation)
        if turn.context.get('kind') in ('proactive_action', 'proactive_reference'):
            from .reminders.time_remote import proof_for, result
            from .remote_interaction import proactive_id
            proof = turn.owned(lambda: proof_for(turn, proactive_id(record)))
            return result(turn, proof) if proof and not turn.guard['private'] else None
        key=fingerprint([turn.user,turn.request_id])
        link=turn.journal.get('request',key,turn.user)
        op=turn.journal.get('operation',link['time_operation'],turn.user)
        if (op['execution_request_id']!=turn.request_id or op['session_id']!=turn.sid
                or op['scope']!=scope or op['route']!=record['route'] or op['source']!=pending.SOURCE
                or op['guard']!=turn.guard):
            return None
        return turn.owned(lambda:pending.finish(turn,op,recovered=True))
    except (ChatError, KeyError, ValueError, OSError, sqlite3.Error):
        return None
