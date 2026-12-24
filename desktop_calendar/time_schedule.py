"""Monthly schedule gestures. Recompute from the authoritative snapshot on commit."""
from copy import deepcopy
from dataclasses import replace
from datetime import timedelta

from calendar_core import Store
from .reminders.time_plans import plan, resolve
from .time_contract import _anchor, _check, _day, _shape
from .time_projection import decode_item
from .time_service import _on

DAY = timedelta(days=1)


def _span(timing, zone):
    anchor = timing.anchor
    if timing.blocks:
        _check(len(timing.blocks)==1 and anchor is None, 'ambiguous_schedule')
        block = timing.blocks[0]
        # Midnight belongs to the next day, but is not a visible day of this block.
        return (_on(block.start,zone),
                (block.end.instant-timedelta(microseconds=1)).astimezone(zone).date())
    _check(anchor is not None, 'deadline_only')
    if anchor.kind=='point':
        day = _on(anchor.start,zone)
        return day, day
    if anchor.workdays:
        return anchor.workdays[0],anchor.workdays[-1]
    return anchor.start,anchor.last_day


def _dates(old, legacy, first, last, edge, delta, policy):
    raw = deepcopy(old.timing)
    anchor = raw['anchor'] if raw else None
    stored = legacy.due_date if legacy else _day(anchor.get('date') or anchor['startDate'])
    workdays = legacy.skip_non_working_days if legacy else 'workdayCount' in anchor
    start = stored if edge=='end' else first+delta
    _day(str(start))
    count = None
    if edge!='move':
        last = last+delta if edge=='end' else last
        count = Store.duration_for_range(policy,start,last,skip_non_working_days=workdays)
    if legacy:
        fields = dict(old.fields,due=str(start)+legacy.due[10:],
                      duration_days=count if count is not None else legacy.duration_days)
        return replace(old,fields=fields)
    if 'date' in anchor:
        anchor.pop('date')
    anchor['startDate'] = str(start)
    if workdays:
        if count is not None:
            anchor['workdayCount'] = count
    else:
        if edge=='move':
            last += delta
        if 'endDateExclusive' in anchor:
            anchor['endDateExclusive'] = str(last+DAY)
        else:
            anchor['endDate'] = str(last)
    if 'startAt' in anchor and start!=stored:
        clock = anchor['startAt']
        clock['local'] = str(start)+clock['local'][10:]
        clock.pop('fold',None)
    deadline = raw['deadline'] or {}
    if deadline.get('mode')=='linked_end' and 'fold' in deadline:
        previous = _anchor(old.timing['anchor'],policy.is_workday)
        if previous.last_day != _anchor(anchor,policy.is_workday).last_day:
            # A fold choice only applies to the date on which it was made.
            deadline.pop('fold')
    return replace(old,timing=raw)


def _clock(old, timing, edge, delta):
    raw = deepcopy(old.timing)
    if timing.blocks:
        block = raw['blocks'][0]
        clocks = [block[k] for k in ('start','end') if edge in ('move',k)]
    else:
        _check(edge=='move','point_move_only')
        clocks = [raw['anchor']['at']]
    for clock in clocks:
        clock['local'] = str(_day(clock['local'][:10])+delta)+clock['local'][10:]
        clock.pop('fold',None)
    return replace(old,timing=raw)


def schedule(owner, cursor, identifier, data, operation=None):
    _shape(data, ('anchor','target','edge'))
    edge = data['edge']
    _check(edge in ('start','end','move'),'invalid_edge')
    grab, target = _day(data['anchor']), _day(data['target'])
    _check(type(identifier) is str and identifier in owner.records,'missing_event')
    old = owner.records[identifier]
    item, legacy = decode_item(old,owner.policy)
    timing = item.timing
    first,last = _span(timing,owner.zone)
    _check(first<=grab<=last and (not timing.anchor or not timing.anchor.workdays
           or grab in timing.anchor.workdays),'invalid_schedule_anchor')
    _check(edge=='move' or grab==(first if edge=='start' else last),'clipped_schedule_edge')
    delta = target-grab
    if not delta:
        return dict(changed=False,cursor=cursor)
    _check(not old.fields['snooze_until'] and identifier not in
           owner.snapshot['ledger'].get('snoozes',{}),'snooze_review_required')
    clock = timing.blocks or timing.anchor.kind=='point'
    if clock:
        candidate = _clock(old,timing,edge,delta)
    else:
        candidate = _dates(old,legacy,first,last,edge,delta,owner.policy)
    updated, event = decode_item(candidate,owner.policy)
    start,end = _span(updated.timing,owner.zone)
    _day(str(start))
    _day(str(end))
    if clock:
        # A zone offset transition can move a wall clock to another display day.
        _check((edge=='end' or start==first+delta) and (edge=='start' or end==last+delta),
               'display_day_mismatch')
    if candidate.rule and candidate.rule.get('mode')=='zoned':
        resolve(updated.timing,candidate.rule)
    plan(updated,event,owner.policy,owner.snapshot,owner.zone_id)
    deadline = updated.timing.deadline
    result = dict(cursor=cursor,changed=candidate!=old,ids=[identifier],
                  startDate=str(start),endDate=str(end),
                  deadlineDate=str(_on(deadline,owner.zone)) if deadline else None,
                  effectiveDays=list(map(str,updated.timing.anchor.workdays)) if not clock else [])
    if operation and result['changed']:
        result.update(owner._commit('apply_changes',operation,cursor,{identifier:candidate}))
    return result
