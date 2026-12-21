"""Narrow single-placement editor. Only the owner creates identities and merges fields."""
from copy import deepcopy
from dataclasses import asdict
from uuid import uuid4

from calendar_core import Event
from .storage.time_records import Aggregate, COMMON
from .time_contract import _check, _shape, decode_timing, _moment, TimeContractError


def draft(record):
    t = record.timing
    _check(t is not None, 'legacy_command_required')
    anchor, blocks = t['anchor'], t['blocks']
    # Never flatten multi-block schedules, workday rules or a second anchor.
    if anchor and not blocks and anchor.get('kind') in ('date', 'allDay'):
        _check('workdayCount' not in anchor, 'unsupported_placement')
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
    if previous and previous['placement']==place:
        anchor = deepcopy(old.timing['anchor'])
    timing = dict(contract=2, anchor=anchor, blocks=blocks, deadline=deadline,
                  estimateMinutes=data['estimateMinutes'])
    decode_timing(timing, is_workday=policy.is_workday)
    if old:
        return Aggregate({**old.fields,'title':title,'event_type':priority},timing,old.rule)
    # No inferred reminder or fabricated legacy due time is stored.
    fields = asdict(Event(uuid4().hex,title,'',event_type=priority,reminder=None))
    return Aggregate({k:fields[k] for k in COMMON},timing,dict(mode='off'))
