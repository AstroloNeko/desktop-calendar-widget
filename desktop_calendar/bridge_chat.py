"""Bounded presentation adapter over the Runtime's desktop ChatJournal and service."""
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore, Lock

from desktop_calendar.assistant.calendar_chat_protocol import ChatError, OWNER, fingerprint


FIELDS = {
    'agentState': {'sid', 'page'},
    'agentResult': {'sid','epoch','ref','kind'},
    'agentNew': {'sid', 'version'},
    'agentClear': {'sid', 'version'},
    'agentSend': {'sid', 'version', 'message', 'request'},
    'agentSelect': {'sid', 'version', 'candidate'},
    'agentConfirm': {'sid', 'version', 'operation', 'revision'},
    'agentCancel': {'sid', 'version', 'operation', 'revision'},
}


def validate(method, params):
    if set(params) != FIELDS[method]:
        raise ValueError('聊天参数无效')
    for key, value in params.items():
        if not isinstance(value, str) or not value.strip() or len(value) > (4000 if key == 'message' else 200):
            raise ValueError('聊天参数无效')
    if method == 'agentState' and params['page'] not in {str(n) for n in range(5)}:
        raise ValueError('页码无效')


def pick(row, keys):
    return {k:row[k] for k in keys if k in row}


def operation_card(op):
    if not op:
        return None
    preview = op['preview']
    # Project user-facing fields only. Configuration credentials, internal plans,
    # authorization flags and provider messages never cross the renderer boundary.
    labels = {'title':'标题','due':'日期时间','event_type':'性质','duration_days':'持续天数',
              'done':'完成','notes':'备注','reminder':'提前提醒','category_id':'分类',
              'color':'颜色','color_mode':'颜色来源','has_time':'指定时间',
              'skip_non_working_days':'仅工作日','end_as_ddl':'末日 DDL',
              'frequency':'周期','interval':'间隔','start_on':'开始','end_on':'结束'}
    before, after = preview.get('before'), preview.get('after')
    lines = []
    if isinstance(before,list) or isinstance(preview.get('summaries'),list):
        rows = before if isinstance(before,list) else preview['summaries']
        lines.extend(' · '.join(str(row[k]) for k in ('date','end','time','title') if row.get(k)) for row in rows)
    else:
        old = before if isinstance(before,dict) else {}
        new = after if isinstance(after,dict) else {}
        for field,label in labels.items():
            if old.get(field) != new.get(field):
                lines.append(f'{label}　{old.get(field,"—")} → {new.get(field,"—")}')
    dates = preview.get('dates')
    if dates:
        lines.append(f'有效日期　{dates[0]} 至 {dates[-1]}')
    if preview.get('schedule'):
        lines.append(str(preview['schedule']))
    if preview.get('instances'):
        lines.append(f'涉及 {len(preview["instances"])} 项提醒')
    destructive = op.get('status')=='pending' and after is None and bool(before)
    label = '确认执行'
    if destructive:
        label = {'reviewing_batch':f"删除这{len(preview.get('event_ids',()))}项",
                 'awaiting_final_confirmation':'最终确认删除'}.get(op.get('stage'),'确认删除')
    return dict(destructive=destructive,confirmLabel=label,**pick(op, ('operation_id','revision','status','stage','expires')),
                description=preview.get('description','待确认操作'), lines=lines)


class AgentPanel:
    def __init__(self, runtime, *, time_service=None):
        if time_service is None:
            self.service = runtime.service
            self.identity = lambda: (runtime.session_id, runtime.storage_session.state.get('epoch'))
        else:
            self.service = time_service
            cursor = runtime.request('subscribe', {})['cursor']
            self.identity = lambda: (cursor['session'], cursor['epoch'])
        self.last = {}  # Last presentation response per journal session (journal limit 50).
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix='bridge-chat')
        self.slots = BoundedSemaphore(8)
        self.lock = Lock()
        self.busy = False

    def submit(self, method, params, reply, notify):
        validate(method,params)
        write = method not in ('agentState','agentResult')
        with self.lock:
            if self.busy:
                if write:
                    raise ChatError('agent_busy','助理正在处理请求')
                reply(dict(busy=True),None)
                return
            if not self.slots.acquire(False):
                raise ChatError('agent_busy','聊天队列已满')
            self.busy = write
        def run():
            result = error = None
            try:
                if write:
                    notify()
                result = self.request(method,params)
            except (ValueError, ChatError) as exc:
                error = str(exc)
            except Exception:
                error = 'execution_uncertain' if write else 'agent_read_failed'
            finally:
                with self.lock:
                    if write:
                        self.busy = False
                self.slots.release()
            try:
                reply(result,error)
            finally:
                if write:
                    notify()
        self.worker.submit(run)

    def close(self):
        self.worker.shutdown(wait=True)

    def state(self, sid, page=0):
        sessions = self.service.list_sessions()
        live_sessions = {s['session_id'] for s in sessions}
        for removed in self.last.keys() - live_sessions:
            del self.last[removed]
        if sid not in live_sessions:
            sid = sessions[0]['session_id'] if sessions else self.service.new_session()['session_id']
            sessions = self.service.list_sessions()
        session = self.service.get_session(sid)
        messages = session['messages']
        turn = messages[-1]['request_id'] if messages else ''
        cached_turn, response = self.last.get(sid, (None,{}))
        if cached_turn != turn:
            response = (self.service.recover_message(sid,turn,OWNER) if turn else {}) or {}
        pending = self.service.get_pending_operations(sid)
        op = pending.get('pending_operation')
        shown = response.get('pending_operation') or {}
        oid = session.get('pending') or shown.get('operation_id')
        if not op and oid:
            resolved = self.service.get_operation_result(sid,oid)
            if (response.get('pending_operation') or {}).get('operation_id') == oid:
                op = resolved['pending_operation']
                if op['status'] != 'pending' and not response.get('error_code'):
                    response = {**response, **resolved}
        candidates = (pending.get('candidates') or response.get('habit_candidates') or response.get('candidates') or [])
        session_id, epoch = self.identity()
        version = fingerprint([session_id, epoch,
                               session,operation_card(op),candidates])
        end = max(0,len(messages)-page*20)
        return dict(busy=False,sid=sid,epoch=str(epoch),sessions=sessions,version=version,page=page,total=len(messages),
                    messages=[pick(m,('role','message_id','content')) for m in messages[max(0,end-20):end]],
                    candidates=[pick(row,('id','title','date','end','schedule','time','event_type','done','category')) for row in candidates],
                    selection=pending.get('selection_revision') or response.get('selection_revision'),
                    card=operation_card(op),status=response.get('status','ok'),
                    feedback=response.get('error_message') or response.get('assistant_message',''),
                    errorCode=response.get('error_code'),result=pick(response.get('operation_result') or {},
                    ('action','committed','goal_satisfied','event_ids','operation_id')))

    def request(self, method, p):
        validate(method,p)
        sid = p['sid']
        with self.service.lock:
            if method == 'agentState':
                return self.state(sid,int(p['page']))
            self.service.get_session(sid)
            if method == 'agentResult':
                if p['epoch'] != str(self.identity()[1]):
                    raise ValueError('档案已更换，请在当前档案重新核对。')
                if p['kind']=='operation':
                    result = self.service.get_operation_result(sid,p['ref'])
                elif p['kind']=='request':
                    result = self.service.recover_message(sid,p['ref'],OWNER)
                else:
                    raise ValueError('回执类型无效')
                if not result or result.get('session_id') != sid:
                    return dict(known=False)
                return dict(known=True,status=result['status'],message=result.get('error_message') or result.get('assistant_message',''))
            current = self.state(sid)
            if current['sid'] != sid or p['version'] != current['version']:
                raise ValueError('对话已变化，请核对最新消息及预览。')
            if method in ('agentNew','agentClear'):
                if method == 'agentClear':
                    self.service.clear_history(sid)
                    self.last.pop(sid,None)
                return self.state(self.service.new_session()['session_id'])
            if method == 'agentSend':
                result = self.service.send_message(sid,p['message'],p['request'])
            elif method == 'agentSelect':
                if p['candidate'] not in {row.get('id') for row in current['candidates']}:
                    raise ValueError('候选事项已变化')
                result = self.service.select_candidate(sid,p['candidate'],revision=current['selection'])
            else:
                card = current['card']
                if not card or card['status']!='pending' or (p['operation'],p['revision'])!=(card['operation_id'],str(card['revision'])):
                    raise ValueError('预览已过期，请重新核对。')
                if method == 'agentConfirm':
                    result = self.service.confirm_operation(sid,p['operation'],revision=card['revision'])
                else:
                    result = self.service.cancel_operation(sid,p['operation'])
            messages = self.service.get_history(sid)['messages']
            self.last[sid] = (messages[-1]['request_id'] if messages else '', result)
            return self.state(sid)
