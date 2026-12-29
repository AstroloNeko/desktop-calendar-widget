"""Time-owner notification navigation and local reminder-instance actions."""
from datetime import timedelta, timezone
import re

from ..time_contract import Moment, _check, _shape
from ..time_projection import decode_item
from .notification_model import identity
from .reminder_engine import CATCHUP, SNOOZES, parse_activation
from .reminder_overview import CHANNEL_LABELS


def _windows_status(state, key):
    row = state.get('deliveries', {}).get(key, {})
    if row.get('windowsRetries'):
        row = row['windowsRetries'][-1]
    if 'batch' in row:
        batch = state.get('batches', {}).get(row['batch'], {})
        row = batch.get('channels', {}).get('windows', {})
        if not any(member[1] == key for member in row.get('members', ())):
            return None
    return row.get('status')


def _qq_by_plan(state):
    return {key:batch['channels']['qq'] for batch in state.get('batches', {}).values()
            if batch.get('timeQQ') for _,key in batch['members']}


def _cancelable(state, trigger, qq_by_plan):
    key = trigger.key
    deliveries = state.get('deliveries', {})
    if key in deliveries or key in qq_by_plan or key in state.get('handled', {}):
        return False
    if trigger.base_key:
        follow = state.get('timeSnoozes', {}).get(trigger.base_key, {})
        return follow.get('key') == key and not follow.get('cancelled')
    # A v1 pre-delivery action can carry a saved base delivery. Restoring it
    # would change retry eligibility. Only cancel ordinary post-send snoozes.
    old = state.get('snoozes', {}).get(trigger.event_id, {})
    return (trigger.anchor == 'legacy' and old.get('key') == key and 'base_delivery' not in old
            and deliveries.get(old.get('base'), {}).get('status') == 'snoozed')


def stage_snooze(state, trigger, minutes, now):
    base = trigger.base_key or trigger.key
    if minutes is None:
        _check(_cancelable(state, trigger, _qq_by_plan(state)), 'stale_plan')
        if trigger.base_key:
            state['timeSnoozes'][base]['cancelled'] = True
        else:
            del state['snoozes'][trigger.event_id]
        return
    rows = state.setdefault('timeSnoozes', {})
    _check(type(minutes) is int and minutes in SNOOZES and now.utcoffset() is not None, 'invalid_snooze')
    now = now.astimezone(timezone.utc)
    _check(trigger.instant <= now < trigger.instant + CATCHUP
           and _windows_status(state, trigger.key) == 'accepted'
           and trigger.key not in state.get('handled', {})
           and (trigger.base_key or base not in rows), 'stale_plan')
    _schedule(state, trigger, now + timedelta(minutes=minutes))


def _schedule(state, trigger, until):
    base = trigger.base_key or trigger.key
    at = until.astimezone(timezone.utc).isoformat()
    state.setdefault('timeSnoozes', {})[base] = dict(
        event=trigger.event_id, source=trigger.key, at=at,
        key=identity('time-snooze', base, trigger.key, at))


def stage_instances(state, triggers, action, now, until, operation):
    """The caller has revalidated the grant and plan identities in the owner transaction."""
    _check(action in ('acknowledge', 'snooze', 'cancel_snooze') and now.utcoffset() is not None,
           'invalid_reminder_action')
    if action == 'snooze':
        _check(until is not None and until.utcoffset() is not None and now < until <= now + timedelta(days=1),
               'invalid_snooze')
    else:
        _check(until is None, 'invalid_reminder_action')
    handled = state.setdefault('handled', {})
    for trigger in triggers:
        if action == 'cancel_snooze':
            stage_snooze(state, trigger, None, now)
            continue
        _check(trigger.key not in handled and now < trigger.instant + CATCHUP, 'stale_plan')
        if action == 'snooze':
            _check(trigger.instant < until, 'invalid_snooze')
            _schedule(state, trigger, until)
        else:
            handled[trigger.key] = now.isoformat()
    receipts = state.setdefault('runtime_actions', {})
    _check(operation not in receipts, 'already_handled')
    receipts[operation] = dict(action=action, count=len(triggers), changed=True,
                               keys=[t.key for t in triggers], recorded_at=now.isoformat(),
                               until=until.isoformat() if until else None)
    while len(receipts) > 256:
        previous = min((k for k in receipts if k != operation), key=lambda k: receipts[k].get('recorded_at', ''))
        del receipts[previous]


def _change(owner, trigger, minutes, now=None):
    snap = owner.snapshot
    try:
        snap['ledger'] = owner.repo.update_snooze(trigger, minutes, now,
            expected_revision=snap['revision'], expected_ledger=snap['ledger'])
        owner._refresh([trigger.event_id], snap, snap['revision'])
    except Exception:
        # Reload on the next request, never repeat a write on a lost reply.
        owner.snapshot = None
        raise


def _event_date(owner, trigger):
    item, legacy = decode_item(owner.records[trigger.event_id], owner.policy)
    timing = item.timing
    if legacy is not None:
        return timing.deadline or timing.anchor.start
    if trigger.anchor == 'deadline' and timing.deadline:
        start = timing.deadline
    elif trigger.block_id or (not timing.anchor and timing.blocks):
        start = next(b.start for b in timing.blocks if not trigger.block_id or b.block_id == trigger.block_id)
    elif timing.anchor:
        start = timing.anchor.start
    else:
        start = timing.deadline
    return start.instant.astimezone(owner.zone).date() if isinstance(start, Moment) else start


def activate(driver, event, now):
    if not isinstance(event, (tuple, list)) or len(event) != 2 or event[0] != 1:
        return
    owner = driver.owner
    notices = owner.briefs.delivery.current_notices
    args = event[1]
    if not isinstance(args, str):
        return
    state = owner.snapshot['ledger']
    if re.fullmatch(r'batch=[0-9a-f]{64}', args):
        key = args[6:]
        batch = state.get('batches', {}).get(key, {})
        if (batch.get('kind') == 'brief'
                and batch['channels'].get('windows', {}).get('status') == 'submitted'
                and any(n.key == key and n.kind == 'brief'
                        and now.astimezone(owner.zone).replace(tzinfo=None) < n.expires
                        for n, _, _ in notices.values())):
            driver.on_open(dict(kind='batch', key=key))
        return
    action = parse_activation(args)
    if not action:
        return
    trigger = owner.plans.get(action['event'])
    if (not trigger or trigger.key != action['plan']
            or not trigger.instant <= now < trigger.instant + CATCHUP
            or _windows_status(state, trigger.key) != 'accepted'
            or trigger.key in state.get('handled', {})):
        return
    issued = [tag for tag, (n, _, _) in notices.items()
              if (n.event_id, n.key) == (trigger.event_id, trigger.key)]
    if not issued:
        return
    if action['action'] == 'open':
        day = _event_date(owner, trigger)
        if day is not None:
            driver.on_open(dict(kind='event', id=trigger.event_id, date=day.isoformat()))
        return
    _change(owner, trigger, int(action['action']), now)
    for tag in issued:
        notices.pop(tag, None)
        driver.windows.remove(tag)


def reminder_request(owner, cursor, method, params):
    if method == 'cancelSnooze':
        _shape(params, ('cursor', 'id', 'plan'))
        _check(cursor == params['cursor'] and not owner.snapshot['series'], 'stale_cursor')
        _check(type(params['id']) is str, 'invalid_fields')
        trigger = owner.plans.get(params['id'])
        state = owner.snapshot['ledger']
        if not trigger or trigger.key != params['plan'] or not _cancelable(state, trigger, _qq_by_plan(state)):
            return False
        _change(owner, trigger, None)
        return True
    _shape(params, ('page',), ('batch',))
    page = params['page']
    _check(type(page) is str and re.fullmatch(r'[0-9]{1,8}', page), 'invalid_page')
    ledger = owner.snapshot['ledger']
    batches = ledger.get('batches', {})
    members = None
    if 'batch' in params:
        key = params['batch']
        _check(type(key) is str and re.fullmatch(r'[0-9a-f]{64}', key), 'invalid_batch')
        batch = batches.get(key, {})
        members = {pair[0] for pair in batch.get('members', ())}
        members.update(item.get('eventId') for item in batch.get('brief_items', ()))
    rows = [row for _,row,_ in plan_rows(owner, members)]
    start = int(page)*50
    return dict(cursor=cursor,total=len(rows),rows=rows[start:start+50])


def plan_rows(owner, members=None):
    """Current plans only. The settings page and local chat read the same evidence."""
    ledger = owner.snapshot['ledger']
    batches = ledger.get('batches', {})
    qq_by_plan = _qq_by_plan(ledger)
    labels = dict(CHANNEL_LABELS, accepted='已提交', exhausted='重试已结束')
    for t in sorted(owner.plans.values(), key=lambda p:p.instant):
        if members is not None and t.event_id not in members:
            continue
        windows = _windows_status(ledger, t.key)
        record = ledger.get('deliveries', {}).get(t.key, {})
        remote = batches.get(record.get('batch', t.key), {}).get('channels', {}).get('qq', {})
        qq = qq_by_plan.get(t.key,remote).get('status')
        can_cancel = _cancelable(ledger, t, qq_by_plan)
        local = t.instant.astimezone(owner.zone).replace(tzinfo=None)
        status = labels.get(windows or qq, '已计划')
        if t.key in ledger.get('handled', {}):
            status = '已处理'
        elif windows == 'snoozed':
            # v1 retains this suppression marker after the follow-up is cancelled.
            status = '原提醒已停止'
        elif can_cancel:
            status = '稍后提醒'
        elif not windows and not qq and t.event_id in ledger.get('snoozes', {}):
            status = '稍后提醒 · 请核对'
        row = dict(id=t.event_id, plan=t.key, snoozed=can_cancel,
                   title=owner.records[t.event_id].fields['title'],
                   when=local.isoformat(timespec='seconds' if local.second or local.microsecond else 'minutes'),
                   status=status, detail=owner.zone_id, qq=labels.get(qq, '—'), windows=labels.get(windows, '—'))
        yield t, row, dict(windows=windows, qq=qq)
