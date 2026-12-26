"""Narrow single-placement editor. Only the owner creates identities and merges fields."""
from copy import deepcopy
from dataclasses import asdict
from uuid import uuid4
from datetime import datetime, timedelta, timezone

from calendar_core import Event
from .storage.time_records import Aggregate, COMMON
from .time_contract import _check, _shape, decode_timing, _moment, _zone, decode_block_target, TimeContractError


def draft(record):
    t = record.timing
    _check(t is not None, 'legacy_command_required')
    anchor, blocks = t['anchor'], t['blocks']
    # Keep the requested first day and count, not the current effective range.
    if anchor and not blocks and 'workdayCount' in anchor:
        placement = anchor
    elif anchor and not blocks and anchor.get('kind') in ('date', 'allDay'):
        span = decode_timing(t).anchor
        placement = dict(kind=anchor['kind'], startDate=span.start.isoformat(),
                         endDate=span.last_day.isoformat())
        if 'startAt' in anchor:
            placement['startAt'] = anchor['startAt']
        if anchor['kind'] == 'allDay':
            placement['availability'] = span.availability
    elif anchor and not blocks and anchor.get('kind') == 'point':
        placement = anchor
    elif not anchor and len(blocks) == 1:
        b = blocks[0]
        placement = dict(kind='timed', start=b['start'], end=b['end'], availability=b['availability'])
    else:
        raise TimeContractError('unsupported_placement')
    _check(placement.get('availability','free') in ('free','busy'), 'unsupported_availability')
    deadline = t['deadline'] or {'mode':'none'}
    _check('mode' in deadline, 'unsupported_deadline')
    return deepcopy(dict(title=record.fields['title'], priority=record.fields['event_type'], placement=placement,
                         deadline=deadline, estimateMinutes=t['estimateMinutes']))


def check_clock(value, field):
    try:
        _moment(value)
    except TimeContractError as exc:
        raise TimeContractError(field + '_' + str(exc)) from None


def prepare(old, data, policy):
    previous = draft(old) if old else None
    if old:
        _check(old.fields['snooze_until'] is None, 'snooze_review_required')
    _shape(data, ('title','placement','deadline','estimateMinutes'), ('priority',))
    priority = data.get('priority', old.fields['event_type'] if old else 'general')
    _check(priority in ('general','urgent'), 'invalid_priority')
    title, place, deadline = data['title'], data['placement'], data['deadline']
    _check(type(title) is str and title.strip() and len(title)<=500 and '\0' not in title, 'invalid_title')
    _check(type(place) is dict and place.get('kind') in ('date','allDay','timed','point'), 'invalid_placement')
    _check(place.get('availability','free') in ('busy','free'), 'unsupported_availability')
    _check(type(deadline) is dict and 'mode' in deadline, 'invalid_deadline')
    anchor, blocks = None, []
    if place['kind']=='timed':
        _shape(place, ('kind','start','end','availability'))
        for side in ('start','end'):
            check_clock(place[side],side)
        prior = old.timing['blocks'] if old else []
        blocks.append(dict(blockId=prior[0]['blockId'] if prior else uuid4().hex,
                           start=place['start'],end=place['end'],availability=place['availability']))
    elif place['kind']=='point':
        _shape(place, ('kind','at'))
        check_clock(place['at'],'start')
        anchor = place
    elif place['kind']=='date' and 'workdayCount' in place:
        _check('startAt' not in place, 'workday_clock_unsupported')
        _shape(place, ('kind','startDate','workdayCount'))
        anchor = place
    else:
        required = ('kind','startDate','endDate')
        if place['kind']=='date':
            _shape(place, required, ('startAt',))
            if 'startAt' in place:
                check_clock(place['startAt'],'start')
        else:
            _shape(place, (*required,'availability'))
        anchor = place
    # A title-only edit must not rewrite the stored half-open or shorthand form.
    if previous and 'workdayCount' not in place and previous['placement']==place:
        anchor = deepcopy(old.timing['anchor'])
    timing = dict(contract=2, anchor=anchor, blocks=blocks, deadline=deadline,
                  estimateMinutes=data['estimateMinutes'])
    decode_timing(timing, is_workday=policy.is_workday)
    if old:
        return Aggregate({**old.fields,'title':title,'event_type':priority},timing,old.rule)
    # No inferred reminder or fabricated legacy due time is stored.
    fields = asdict(Event(uuid4().hex,title,'',event_type=priority,reminder=None))
    return Aggregate({k:fields[k] for k in COMMON},timing,dict(mode='off'))


def grid_draft(records, params, zone):
    """Resolve the whole block, never a clipped midnight slice. No writes or receipts."""
    target = params['target']
    if target is None:
        data = dict(title='', priority='general', deadline=dict(mode='none'), estimateMinutes=None,
                    placement=dict(kind='timed', availability='busy'))
        original = None
    else:
        ref = decode_block_target(target, recurring=False)
        record = records.get(ref.event_id)
        _check(record is not None, 'missing_event')
        data = draft(record)
        _check(data['placement']['kind'] == 'timed' and
               record.timing['blocks'][0]['blockId'] == ref.block_id, 'wrong_target')
        original = decode_timing(record.timing).blocks[0]
    placement = data['placement']
    for side in ('start','end'):
        ms = params[side]
        _check(type(ms) is int and abs(ms) < 10**13 and ms % 60000 == 0, 'invalid_instant')
        instant = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=ms)
        if original and instant == getattr(original, side).instant:
            continue  # preserve the original optional fold exactly
        name = placement[side]['zone'] if original else zone
        wall = instant.astimezone(_zone(name))
        _check(wall.second == 0, 'invalid_instant')
        placement[side] = dict(local=wall.replace(tzinfo=None).isoformat(timespec='minutes'), zone=name)
        if wall.fold or wall.utcoffset() != wall.replace(fold=1).utcoffset():
            placement[side]['fold'] = wall.fold
        _check(_moment(placement[side]).instant == instant, 'invalid_instant')
    _check(params['start'] < params['end'], 'invalid_range')
    return data


def preview(records, old, data, policy, zone, *, candidate=None):
    """Check only candidate conflicts in one bounded window, excluding its previous state."""
    from .time_projection import decode_item
    from .time_service import calculate, past_deadline

    _check(type(data) is dict and 'title' in data, 'invalid_fields')
    if candidate is None:
        candidate = prepare(old, {**data, 'title':'preview'}, policy)
    item, _ = decode_item(candidate, policy)
    t = item.timing
    late = bool(past_deadline(t, zone))
    if t.anchor and t.anchor.workdays:
        return dict(incomplete=False, conflicts=[], late=late,
                    workdays=dict(first=str(t.anchor.workdays[0]), last=str(t.anchor.workdays[-1])))
    if t.blocks:
        block, = t.blocks
        first, last = [m.instant.astimezone(_zone(zone)).date() for m in (block.start, block.end)]
    elif t.anchor.busy:
        first, last = t.anchor.start, t.anchor.last_day
    else:
        return dict(incomplete=False, conflicts=[], late=late)
    if (last-first).days >= 366:
        return dict(incomplete=True, conflicts=[], late=late)
    others = [decode_item(row, policy)[0] for key, row in records.items() if key != item.event_id]
    result = calculate([item, *others], first.isoformat(), (last+timedelta(days=1)).isoformat(),
                       zone, complete=True)
    ids = set()
    for pair in result.conflicts or ():
        if pair.first.event_id == item.event_id:
            ids.add(pair.second.event_id)
        if pair.second.event_id == item.event_id:
            ids.add(pair.first.event_id)
    return dict(incomplete=result.incomplete, late=late,
                conflicts=[records[k].fields['title'] for k in sorted(ids)[:5]], count=len(ids))
