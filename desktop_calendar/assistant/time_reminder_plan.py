"""Reminder configuration and per-instance review on the time owner.

Model output describes intent. The active profile, delivered query and worker
binding provide identity, version, time zone and permission at execution time.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from . import time_pending as pending
from .calendar_chat_protocol import fail, fingerprint, require_calendar_write
from .calendar_chat_tools import DESCRIPTIONS, SCHEMAS
from .calendar_reminder_tools import LABELS, configuration_query
from .time_gateway import TimeAgentGateway
from ..reminders import time_remote
from ..reminders.reminder_config import config_plan, field_lines, impacts, lookup, verify_plan
from ..reminders.reminder_engine import CATCHUP, normalize_config
from ..reminders.time_actions import _cancelable, _qq_by_plan
from ..reminders.time_brief import build_time_brief, render_qq_text
from ..reminders.time_query import reminder_query
from ..remote_interaction import TTL, _ORDINAL, _reference_number
from ..remote_time_queries import TEXT_BUDGET, _date_range, _numbered, _title
from ..time_contract import _day, _moment

NAMES = ('query_reminder_config', 'propose_reminder_config', 'query_reminders',
         'query_brief', 'propose_reminder_action')


def tools():
    schemas = {k: (deepcopy(SCHEMAS[k]), DESCRIPTIONS[k]) for k in NAMES}
    del schemas['propose_reminder_action'][0]['properties']['target']['properties']['key']
    return schemas


def utc(turn):
    return datetime.fromtimestamp(turn.now(), timezone.utc)


def settings(turn, scope='all'):
    gateway = TimeAgentGateway(turn.owner, lambda: utc(turn))
    result = configuration_query(gateway, scope)
    pending.retire(turn)
    return turn.reply(result['text'])


def _config(owner):
    return (normalize_config(owner.snapshot['config']),
            owner.snapshot['ledger'].get('config_versions', {}))


def _authorized(turn):
    binding = time_remote.binding_for(turn)
    if turn.owner.briefs.delivery.qq_status() != ('available', binding.scope):
        fail('当前绑定未核验主动推送能力，无法扩大通知权限。', 'remote_authorization_changed')


def configure(turn, changes):
    owner = turn.owner
    if not owner.briefs:
        fail('请在桌面月历中核对提醒设置。', 'reminder_unavailable')
    config, versions = _config(owner)
    plan = config_plan(dict(config=config, versions=versions), changes)
    if not plan['fields']:
        pending.retire(turn)
        return turn.reply('当前提醒设置已符合要求。')
    lines = ['待确认的提醒设置', *field_lines(plan['fields']), impacts(plan['fields'])]
    if plan['remote_authorization']:
        _authorized(turn)
        plan.update(qq_status='available')
        lines.append('隐私提示 · 该修改可能向已核验的 QQ 通道发送私人日历内容。')
    preview = dict(object_type='time_config', action='reminder_config', event_id='',
                   description='修改提醒设置', summary='\n'.join(lines), cursor=owner._cursor(),
                   configuration_plan=plan, changes=changes)
    stage = 'awaiting_remote_authorization' if plan['remote_authorization'] else 'confirm'
    return pending.show(turn, pending.new_operation(turn, preview, stage))


def apply_settings(turn, op):
    require_calendar_write()
    owner, preview = turn.owner, op['preview']
    plan = preview['configuration_plan']
    config, versions = _config(owner)
    verify_plan(plan, config, versions)
    current = config_plan(dict(config=config, versions=versions), preview['changes'])
    if (current['fields'] != plan['fields'] or current['remote_authorization'] != plan['remote_authorization']
            or plan['remote_authorization'] != (op['stage'] == 'awaiting_remote_authorization')):
        fail('设置或授权范围已变化，请重新预览。', 'operation_conflict')
    if plan['remote_authorization']:
        _authorized(turn)
    owner._commit('save_settings', op['operation_id'], preview['cursor'], 'reminders', preview['changes'],
                  route='verified' if plan['remote_authorization'] else 'disable_only')


def observe_settings(turn, op, proof):
    owner, preview = turn.owner, op['preview']
    plan = preview['configuration_plan']
    config, versions = _config(owner)
    fields = plan['fields']
    ok = (proof['changed'] == 1 and proof['operation_type'].endswith('/settings')
          and proof['committed_revision'] == preview['cursor']['revision']['generation'] + 1
          and all(lookup(config, k) == edit['after'] and versions.get(k) == edit['version'] + 1
                  for k, edit in fields.items()))
    # Invalidate any open desktop settings form, including after a lost commit reply.
    owner.desktop.settings_version = uuid4().hex
    turn.guard = turn._guard()
    return dict(action='reminder_config', operation_id=op['operation_id'], committed=True,
                changed=bool(proof['changed']), goal_satisfied=ok, fields=fields,
                remote_authorization=plan['remote_authorization'], qq_status=plan.get('qq_status'))


def _signature(owner, key):
    trigger = next((t for t in owner.plans.values() if t.key == key), None)
    if not trigger:
        return None
    state = owner.snapshot['ledger']
    remote = _qq_by_plan(state).get(key, {})
    return fingerprint([trigger.event_id, key, trigger.instant.isoformat(), trigger.base_key,
                        state.get('handled', {}).get(key), state.get('deliveries', {}).get(key),
                        remote, state.get('snoozes', {}).get(trigger.event_id),
                        state.get('timeSnoozes', {}).get(trigger.base_key or key)])


def remember(turn, keys):
    if keys and not turn.guard['private']:
        turn.session['reminder_input'] = dict(
            msg=turn.record['msg_id'], guard=turn.guard, cursor=turn.owner._cursor(), expires=turn.now()+TTL,
            entries=[(dict(key=k, signature=_signature(turn.owner, k)) if k else None) for k in keys])


def _when(turn, local):
    return _moment(dict(local=local, zone=turn.owner.zone_id)).instant


def _query(turn, args):
    owner = turn.owner
    today = turn.sent.astimezone(owner.zone).date()
    kind = args.get('filter', 'all')
    if kind == 'last_notification':
        fail('请直接引用要处理的那条通知。', 'reference_conflict')
    if args.get('at'):
        _when(turn, args['at'])
        today = _day(args['at'][:10])
    first = _day(args['start']) if 'start' in args else today
    last = _day(args['end']) if 'end' in args else (
        first + timedelta(days=30) if kind == 'next' and 'start' not in args else first)
    if not 0 <= (last-first).days <= 366:
        fail('请指定一年内的日期范围。')
    result = reminder_query(owner, _config(owner)[0], first, last, kind, args.get('channel'), utc(turn),
                            title=args.get('title'), at=args.get('at'))
    count = len(result.rows)
    header = f'提醒 · {_date_range(first, last)} · {owner.zone_id}\n{result.notice}匹配 {count} 项'
    keys = []
    text = _numbered(header, (row.display(_title(row.title), owner.zone) for row in result.rows),
                     count, on_shown=lambda n: keys.append(result.keys[n]))
    pending.retire(turn)
    remember(turn, keys)
    return turn.reply(text, 'reminder_query')


def _stale():
    fail('提醒计划或投递状态已改变，请重新查询。', 'operation_conflict')


def _resolve(turn, target):
    owner = turn.owner
    if target.get('context') == 'last_notification' or target.get('quantity', 'one') != 'one':
        fail('请直接引用原通知，并指定编号或明确全部。', 'reference_conflict')
    title, at = target.get('title'), target.get('at')
    if at:
        _when(turn, at)
    if title and title.strip() not in turn.text:
        fail('请提供事项原题或按查询编号指定。', 'reference_conflict')
    if 'index' in target or 'context' in target or _ORDINAL.search(turn.word):
        data = turn.session.get('reminder_input')
        if (not data or data['guard'] != turn.guard or data['expires'] <= turn.now()
                or owner._cursor() != data['cursor'] or not _ORDINAL.search(turn.word)):
            _stale()
        turn.origin(data['msg'])
        index = _reference_number({}, turn.word, len(data['entries']))
        entry = data['entries'][index-1]
        if (not entry or target.get('index', index) != index
                or not entry['signature'] or _signature(owner, entry['key']) != entry['signature']):
            _stale()
        options = [t for t in owner.plans.values() if t.key == entry['key']]
    else:
        if not (title and title.strip() or at):
            fail('请给出事项标题或先查提醒，再按编号指定。', 'reference_conflict')
        options = owner.plans.values()
    matches = [t for t in options
               if (not title or title.strip() == owner.records[t.event_id].fields['title'].strip())
               and (not at or t.instant.astimezone(owner.zone).strftime('%Y-%m-%dT%H:%M') == at)]
    if len(matches) != 1:
        fail('未定位到唯一提醒，请用 /reminders 查询并按编号指定。', 'reference_conflict')
    return matches[0]


def _validate(turn, trigger, action, now, until):
    state = turn.owner.snapshot['ledger']
    if action == 'cancel_snooze':
        if not _cancelable(state, trigger, _qq_by_plan(state)):
            _stale()
    elif trigger.key in state.get('handled', {}) or now >= trigger.instant+CATCHUP:
        _stale()
    if action == 'snooze' and not (max(now, trigger.instant) < until <= now+timedelta(days=1)):
        fail('延后时刻需晚于原提醒，且在未来 24 小时内。')


def _review(turn, args):
    time_remote.binding_for(turn)
    owner = turn.owner
    trigger = _resolve(turn, args['target'])
    action, now = args['action'], utc(turn)
    until = None
    if action == 'snooze':
        if ('minutes' in args) == ('until' in args):
            fail('请明确延后多少分钟或指定一个时刻。')
        until = (_when(turn, args['until']) if 'until' in args
                 else max(now, trigger.instant) + timedelta(minutes=args['minutes']))
    elif 'minutes' in args or 'until' in args:
        fail('该操作不接受延后时间。')
    _validate(turn, trigger, action, now, until)
    title = _title(owner.records[trigger.event_id].fields['title'])
    stamp = trigger.instant.astimezone(owner.zone).isoformat(' ', timespec='minutes')
    summary = f'{LABELS[action]} · {title}\n原计划 {stamp} · {owner.zone_id}'
    if until:
        summary += '\n延后到 ' + until.astimezone(owner.zone).isoformat(' ', timespec='minutes')
    summary += '\n仅影响本次提醒，事项完成状态不变。'
    preview = dict(object_type='time_instance', action='reminder_action', event_id=trigger.event_id,
                   description=LABELS[action], summary=summary, cursor=owner._cursor(), key=trigger.key,
                   signature=_signature(owner, trigger.key), kind=action, until=until.isoformat() if until else None)
    return pending.show(turn, pending.new_operation(turn, preview))


def apply_instance(turn, op):
    p = op['preview']
    trigger = turn.owner.plans.get(p['event_id'])
    if not trigger or trigger.key != p['key'] or _signature(turn.owner, p['key']) != p['signature']:
        _stale()
    now = utc(turn)
    until = datetime.fromisoformat(p['until']) if p['until'] else None
    _validate(turn, trigger, p['kind'], now, until)
    time_remote.commit(turn, [trigger], p['kind'], now, until, op['operation_id'])


def observe_instance(turn, op):
    p = op['preview']
    proof = time_remote.proof_for(turn, op['operation_id'])
    if not proof:
        return None
    ok = (proof['action'] == p['kind'] and proof['keys'] == [p['key']] and proof['until'] == p['until']
          and proof['changed'] and proof['count'] == 1)
    return dict(action='reminder_action', operation_id=op['operation_id'], kind=p['kind'],
                committed=True, changed=True, goal_satisfied=ok, proof=proof)


def dispatch(turn, name, args):
    if name == 'query_reminder_config':
        return settings(turn, args.get('scope', 'all'))
    if name == 'propose_reminder_config':
        return configure(turn, args['changes'])
    if name == 'query_reminders':
        return _query(turn, args)
    if name == 'query_brief':
        owner = turn.owner
        day = _day(args['date']) if 'date' in args else turn.sent.astimezone(owner.zone).date()
        brief = build_time_brief(owner.snapshot, turn.sent, owner.zone_id, _config(owner)[0]['brief'],
                                 scope=args.get('scope', 'agenda'), slot=args.get('slot', 'morning'), brief_date=day)
        return turn.reply(render_qq_text(brief, max_bytes=TEXT_BUDGET), 'brief')
    if name == 'propose_reminder_action':
        return _review(turn, args)
    fail('未识别的提醒请求。')
