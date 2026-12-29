"""Actions against an actual QQ delivery or an independently reviewed reminder plan."""
from datetime import datetime, timedelta, timezone
import re

from .notification_model import batch_identity, brief_enabled, identity
from .reminder_engine import CATCHUP, normalize_config
from .time_plans import channel_eligible
from .time_qq import grants_enabled, notice_kind
from .time_retry import _instant
from ..assistant.calendar_chat_protocol import fail, require_calendar_write
from ..remote_interaction import _ORDINAL, _reference_number, proactive_id
from ..remote_time_queries import TEXT_BUDGET, _title, read_time_query


def _stale():
    fail('原提醒已变化、过期或无法核验，请重新查询。', 'action_expired')


def binding_for(turn):
    delivery = turn.owner.briefs and turn.owner.briefs.delivery
    binding = delivery and delivery.binding()
    if (not binding or binding.worker is not turn.worker or binding.generation != turn.generation
            or not grants_enabled(binding) or not turn.worker.proactive_enabled
            or (binding.url, binding.token, turn.scope, binding.account) != turn.worker.config):
        _stale()
    return binding


def verified_notice(turn, now):
    owner, context = turn.owner, turn.context
    binding = binding_for(turn)
    snap = owner.snapshot
    state = snap['ledger']
    config = normalize_config(snap['config'])
    key = context['notification_id']
    batch = state.get('batches', {}).get(key, {})
    entry = batch.get('channels', {}).get('qq', {})
    grant = entry.get('timeGrant')
    kind = batch.get('kind')
    attempt = context['attempt']
    if (not grant or kind != context.get('notification_type', grant['kind']) or kind != grant['kind']
            or entry.get('status') != 'sent' or entry.get('attempts') != attempt
            or entry.get('delivery_attempt', attempt) != attempt or grant['attempt'] != attempt
            or grant['scope'] != binding.scope or batch.get('scope') != binding.scope
            or grant.get('authority') != binding.time_authority
            or grant['epoch'] != snap['revision'].epoch or grant['zone'] != owner.zone_id
            or grant['private'] is not turn.guard['private']
            or any(state.get('config_versions', {}).get(k, 0) != v for k, v in grant['versions'].items())
            or grant['order'] != identity(entry.get('members', ()))
            or _instant(grant['issued'], owner.zone_id) > min(now, turn.sent) + timedelta(seconds=1)
            or max(now, turn.sent) >= _instant(batch['expires'], owner.zone_id)):
        _stale()
    if kind == 'brief':
        slot = batch.get('brief_slot', 'morning')
        if not config['brief']['qq'] or not brief_enabled(config['brief'], slot):
            _stale()
    elif (kind not in ('event', 'ddl') or not config['qq'] or not batch.get('timeQQ')
          or not entry.get('members') or key != batch_identity(kind, batch['members'])
          or state.get('qq_cutover', {}).get('scope') != binding.scope):
        _stale()
    return binding, batch, entry, grant


def instruction(turn, count):
    """Reference numbers always refer to the original display order, even after edits."""
    context = turn.context
    if 'action' in context:
        return context['action'], None, 10
    text, index, minutes = turn.word, None, 10
    if _ORDINAL.search(text):
        index = _reference_number(context, text, min(count, 20))
        text = _ORDINAL.sub('', text).strip(' ：:，,')
    text, all_items = re.subn(r'^(?:所有|全部|整条)\s*|(?:都|全部)$', '', text)
    if all_items and index:
        fail('请指定一个编号或明确全部。', 'reference_conflict')
    if text in ('知道了', '已处理', '标记已处理'):
        action = 'acknowledge'
    elif text in ('查看事项', '查看提醒', '查看'):
        action = 'view_items'
    elif match := re.fullmatch(r'(?:稍后|推迟|延后)?\s*([0-9]{1,4})\s*分钟(?:后)?(?:提醒)?', text):
        action, minutes = 'snooze_10m', int(match[1])
    elif text in ('推迟半小时', '延后半小时', '半小时后提醒'):
        action, minutes = 'snooze_10m', 30
    else:
        fail('请回复「查看事项」「知道了」或「10分钟后提醒」。', 'clarification_required')
    if not 1 <= minutes <= 1440:
        fail('延后时间请填写 1 至 1440 整分钟。', 'invalid_arguments')
    if action != 'view_items' and count > 1 and index is None and not all_items:
        fail('请指定原提醒中的编号，或明确操作全部。', 'clarification_required')
    return action, index, minutes


def _brief(turn, batch, binding, grant, now):
    scope = {'查看简报': 'agenda', '查看事项': 'agenda', '查看DDL': 'ddl', '查看截止事项': 'ddl'}.get(turn.word)
    if not scope or turn.context['kind'] != 'proactive_reference':
        fail('引用简报可回复「查看简报」或「查看DDL」。', 'clarification_required')
    required = 'view_ddl' if scope == 'ddl' else 'view_today'
    if grant['private'] or required not in grant['actions'] or required not in binding.supported_actions:
        _stale()
    day = batch['when'][:10]
    context = dict(command='brief', date=day, scope=scope)
    text = f'/brief {day}' + (' ddl' if scope == 'ddl' else '')
    return turn.reply(read_time_query(turn.owner, context, text, turn.sent, now), 'brief')


def _members(owner, batch, entry, grant, index, now):
    members = entry['members']
    current = owner.repo.current_notice_members(members, grant['revision'],
                                                expected_revision=owner.snapshot['revision'])
    state = owner.snapshot['ledger']
    items = []
    for position, (key, plan_key) in enumerate(members, 1):
        if index is not None and position != index:
            continue
        trigger = owner.plans.get(key)
        if (key not in current or not trigger or trigger.key != plan_key or key in owner.review
                or [key, plan_key] not in batch['members'] or notice_kind(owner, trigger) != batch['kind']
                or not trigger.instant <= now < trigger.instant + CATCHUP
                or _instant(batch['planned_at'][plan_key], owner.zone_id) != trigger.instant
                or not channel_eligible(trigger, owner.snapshot, owner.zone_id, 'qq')
                or plan_key in state.get('handled', {}) or plan_key in state.get('timeSnoozes', {})):
            continue
        items.append((position, trigger))
    if not items:
        _stale()
    return items


def _describe(owner, items):
    text = f'原通知中仍有效的提醒共 {len(items)} 项，编号沿用原通知。'
    for i, (position, trigger) in enumerate(items):
        title = _title(owner.records[trigger.event_id].fields['title'])
        line = f'\n{position}. {title}'
        if position > 20 or len((text + line).encode()) > TEXT_BUDGET - 85:
            text += f'\n另有 {len(items) - i} 项，请在桌面月历查看。'
            break
        text += line
    return text


def proof_for(turn, operation):
    turn.owner._ensure()
    return turn.owner.snapshot['ledger'].get('runtime_actions', {}).get(operation)


def result(turn, proof):
    count = proof['count']
    if proof['action'] == 'snooze':
        when = datetime.fromisoformat(proof['until']).astimezone(turn.owner.zone)
        text = f'已将 {count} 项提醒延至 {when.isoformat(" ", timespec="minutes")}。'
    elif proof['action'] == 'acknowledge':
        text = f'已处理 {count} 项提醒。日程完成状态不变。'
    else:
        text = f'已取消 {count} 项稍后提醒。'
    return turn.reply(text, 'reminder_action', status='succeeded', operation_result=dict(
        action='reminder_action', kind=proof['action'], count=count, until=proof['until'],
        committed=True, changed=True, goal_satisfied=True))


def commit(turn, triggers, action, now, until, operation):
    """Serialize the final authority check and ledger CAS with changes of worker binding."""
    owner = turn.owner
    snap = owner.snapshot
    with turn.worker.condition:
        require_calendar_write()
        turn.check_authority()
        binding_for(turn)
        turn.claimed = True
        try:
            ledger = owner.repo.change_instances(triggers, action, now, until, operation,
                expected_revision=snap['revision'], expected_ledger=snap['ledger'])
            snap['ledger'] = ledger
            owner._refresh([t.event_id for t in triggers], snap, snap['revision'])
        except Exception:
            owner.snapshot = None
            if not proof_for(turn, operation):
                turn.claimed = False
                _stale()
    proof = proof_for(turn, operation)
    if not proof or proof['action'] != action or proof['keys'] != [t.key for t in triggers]:
        _stale()
    return proof


def process_notice(turn):
    now = datetime.fromtimestamp(turn.now(), timezone.utc)
    binding, batch, entry, grant = verified_notice(turn, now)
    if batch['kind'] == 'brief':
        return _brief(turn, batch, binding, grant, now)
    count = len(entry['members'])
    action, index, minutes = instruction(turn, count)
    if action not in grant['actions'] or action not in binding.supported_actions:
        _stale()
    if grant['private'] and (action != 'acknowledge' or index is not None):
        _stale()
    if action == 'snooze_10m' and count > 20 and index is None:
        fail('原通知仅展示前 20 项，请指定已展示的编号。', 'clarification_required')
    items = _members(turn.owner, batch, entry, grant, index, now)
    if action == 'view_items':
        return turn.reply(_describe(turn.owner, items))
    until = None
    if action == 'snooze_10m':
        action = 'snooze'
        until = now + timedelta(minutes=minutes)
    with turn.worker.condition:
        if binding_for(turn) != binding:
            _stale()
        proof = commit(turn, [t for _, t in items], action, now, until, proactive_id(turn.record))
    return result(turn, proof)
