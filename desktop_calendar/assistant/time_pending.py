"""Time-owner branch of Operation Plan / Pending, scoped to the original QQ turn."""
from dataclasses import asdict
import json
import secrets

from .calendar_chat_protocol import fail, fingerprint
from .time_event_plan import check_snooze
from ..storage.time_records import Aggregate

SOURCE = 'qq_time'
CONFIRM = {'confirm':'确认','reviewing_specific':'确认删除',
           'reviewing_batch':'删除这批','awaiting_final_confirmation':'最终确认删除',
           'awaiting_remote_authorization':'授权确认'}


def new_operation(turn, preview, stage='confirm'):
    return dict(session_id=turn.sid, request_id=turn.request_id, operation_id=secrets.token_hex(20),
                revision=secrets.token_hex(16), status='pending', source=SOURCE, stage=stage,
                requires_confirmation=True, expires=turn.now()+900, created_at=turn.now(),
                route=turn.record['route'], scope=turn.scope, guard=turn.guard, preview=preview)


def pending(turn):
    identifier = turn.session.get('pending')
    if not identifier:
        return None
    op = turn.journal.get('operation',identifier,turn.user)
    if op['status'] != 'pending':
        return None
    if (op.get('source')!=SOURCE or op['session_id']!=turn.sid or op['route']!=turn.record['route']
            or op['scope']!=turn.scope):
        fail('该预览不属于当前会话。','operation_conflict')
    return op


def _transition(turn, op, status, **values):
    expected = dict(status=op['status'],revision=op['revision'],stage=op['stage'],session_id=turn.sid)
    changed = dict(op,status=status,**values)
    turn.journal.transition('operation',op['operation_id'],turn.user,expected,changed)
    return changed


def retire(turn):
    current = pending(turn)
    if current:
        _transition(turn,current,'cancelled')
    turn.session.update(pending=None,visible_preview={},event_input=None,clarification=None,reminder_input=None)


def show(turn, op, *, second=False):
    hint = CONFIRM[op['stage']]
    label = '最后一步，确认后会删除整批事项。' if second else ''
    text = f"{label}{op['preview']['summary']}\n核对后回复“{hint}”或“取消”。"
    turn.check_size(text)
    if not second:
        retire(turn)
        turn.journal.put('operation',op['operation_id'],turn.user,op)
    turn.session.update(pending=op['operation_id'],visible_preview=dict(
        id=op['operation_id'],revision=op['revision'],source=SOURCE,msg=turn.record['msg_id']))
    return turn.reply(text,'confirmation',status='confirmation_required',pending_operation=op)


def require_current(turn, op):
    # Undo consumes the original grant in one turn. Its local record is always
    # created after the incoming message, unlike a separately confirmed preview.
    earliest = op['preview']['confirmed_at'] if op['preview']['action']=='undo' else op['created_at']
    if (op['expires']<=turn.now() or op['guard']!=turn.guard
            or turn.sent.timestamp()<int(earliest)
            or op['preview']['cursor']!=turn.owner._cursor()):
        fail('预览已过期或档案已更改，请重新核对。','operation_conflict')


def approve(turn, op, answer):
    """An ordinary 'confirm' is never a deletion or privacy authorization."""
    require_current(turn,op)
    stage = op['stage']
    if answer!=CONFIRM[stage] or (stage=='awaiting_remote_authorization'
            and (turn.context or turn.word != CONFIRM[stage])):
        fail('确认阶段不符，请按最新预览中的提示操作。','confirmation_required')
    if stage=='reviewing_batch':
        second = _transition(turn,op,'pending',stage='awaiting_final_confirmation',
                             revision=secrets.token_hex(16),created_at=turn.now())
        return show(turn,second,second=True)
    return execute(turn,op)


def undo(turn, binding):
    owner = turn.owner
    op = turn.journal.get('operation',binding['operation_id'],turn.user)
    proof = op.get('operation_result') or {}
    if (op.get('source')!=SOURCE or op.get('route')!=turn.record['route'] or op['scope']!=turn.scope
            or op['session_id']!=turn.sid or op['status']!='succeeded' or not proof.get('goal_satisfied')
            or proof.get('action') not in ('create','update','complete','delete')
            or op['guard']!=turn.guard or op['undo_until']<=turn.now()
            or owner.snapshot['revision'].generation!=op['preview']['cursor']['revision']['generation']+1
            or owner.repo.history_target('undo',owner.snapshot['revision'])!=op['operation_id']):
        fail('原操作已过期或不再是最近一次可撤销的修改。','action_expired')
    original=op['preview']
    preview = dict(object_type='time_event',event_id=original['event_id'],action='undo',
                   description='撤销',summary='撤销原操作',cursor=owner._cursor(),target=op['operation_id'],
                   confirmed_at=op['confirmed_at'],
                   before=original['after'],after=original['before'])
    reverse = new_operation(turn,preview)
    reverse['expires'] = min(reverse['expires'], op['undo_until'])
    turn.journal.put('operation',reverse['operation_id'],turn.user,reverse)
    return execute(turn,reverse)


def _observe(turn, op):
    """A successful journal entry requires the matching repository receipt AND a read-back."""
    owner = turn.owner
    content = op['preview']
    action = content['action']
    if action == 'reminder_action':
        from .time_reminder_plan import observe_instance
        return observe_instance(turn, op)
    proof = owner.repo.receipt(op['operation_id'])
    if not proof:
        return None
    if action == 'reminder_config':
        from .time_reminder_plan import observe_settings
        return observe_settings(turn, op, proof)
    after = content['after']
    verified = (proof['changed']==1 and proof['operation_type'].endswith('/'+('undo' if action=='undo' else 'apply'))
                and proof['committed_revision']==content['cursor']['revision']['generation']+1
                and json.loads(proof['affected_ids'])==dict(events=sorted(after)))
    for key,expected in after.items():
        row = owner.repo.get_event(key)
        if (asdict(row) if row else None)!=expected:
            verified=False
    return dict(action=action,operation_id=op['operation_id'],committed=True,changed=bool(proof['changed']),
                goal_satisfied=verified,count=len(after))


def finish(turn, op, *, recovered=False):
    if op['status']=='executing':
        result = _observe(turn,op)
        if result is None:
            return None
        ok = result['goal_satisfied']
        status = 'succeeded' if ok else 'committed_unverified'
        op = _transition(turn,op,status,operation_result=dict(result,recovered=recovered))
        turn.service._audit(op,turn.user,SOURCE)
    if op['status'] not in ('succeeded','committed_unverified'):
        return None
    result = op['operation_result']
    if not result['goal_satisfied']:
        return turn.reply('已提交，但当前内容已变化，未重新执行。请在桌面月历核对。','partial',
                          status='committed_unverified',operation_result=result,error_code='verification_failed')
    action = result['action']
    if action == 'reminder_config':
        return turn.reply('提醒设置已保存并核验。', 'config_update', status='succeeded', operation_result=result)
    if action == 'reminder_action':
        from ..reminders.time_remote import result as instance_result
        return instance_result(turn, result['proof'])
    if action=='undo':
        return turn.reply('已撤销原操作。已发送的通知无法撤回。','undo',status='succeeded',operation_result=result)
    offered = (turn.owner.repo.history_target('undo',turn.owner.snapshot['revision'])==op['operation_id']
               and turn.now()<op['undo_until'])
    msg = '已核验'+op['preview']['summary']
    if offered:
        msg+='\n可回复“撤销”。已发送的通知无法撤回。'
    return turn.reply(msg,action,status='succeeded',operation_result=result,
                      undo_until=op['undo_until'] if offered else None)


def execute(turn, op):
    owner = turn.owner
    preview = op['preview']
    require_current(turn,op)
    kind = preview['object_type']
    for key,expected in (preview['before'] if kind=='time_event' else {}).items():
        actual = owner.records.get(key)
        if (asdict(actual) if actual else None)!=expected:
            fail('事项已更改，请重新预览。','operation_conflict')
        check_snooze(owner,key)
    # Persist the request link before claiming. Recovery only reads the proof,
    # even if the program stopped after claiming but before invoking SQLite.
    rid = fingerprint([turn.user,turn.request_id])
    turn.journal.put('request',rid,turn.user,dict(time_operation=op['operation_id'],session_id=turn.sid))
    op = _transition(turn,op,'executing',execution_request_id=turn.request_id,confirmed_at=turn.now(),
                     authorization=('remote_authorization' if op['stage']=='awaiting_remote_authorization'
                                    else 'explicit_confirmation'), undo_until=turn.now()+600)
    turn.claimed=True
    try:
        lock = (owner.briefs.preference_guard(turn.worker) if kind=='time_config'
                else turn.worker.condition)
        with lock:
            turn.check_authority()
            require_current(turn,op)
            if kind=='time_config':
                from .time_reminder_plan import apply_settings
                apply_settings(turn, op)
            elif kind=='time_instance':
                from .time_reminder_plan import apply_instance
                apply_instance(turn, op)
            elif preview['action']=='undo':
                owner._commit('undo',op['operation_id'],preview['cursor'],expected_operation=preview['target'])
            elif kind=='time_event':
                changes={key:Aggregate(**v) if v else None for key,v in preview['after'].items()}
                owner._commit('apply_changes',op['operation_id'],preview['cursor'],changes,
                              convert_ids=preview['convert'], reminder_edit=preview.get('reminder_edit',False))
            else:
                fail('预览类型未知，请重新发起。','operation_conflict')
    except Exception:
        owner.snapshot=None
        owner._ensure()
        if _observe(turn, op) is None:
            _transition(turn,op,'failed',error_code='operation_conflict')
            turn.claimed=False
            fail('未能提交，请重新核对事项与授权。','operation_conflict')
    turn.session.update(pending=None,visible_preview={},event_input=None,clarification=None,reminder_input=None)
    return finish(turn,op)
