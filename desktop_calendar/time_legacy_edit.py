"""Explicit, single-event conversion in the isolated time owner."""
from dataclasses import replace

from calendar_core import Event
from .reminders.reminder_engine import normalize_config, _plan_for_event
from .reminders.reminder_rules import effective_mode
from .reminders.time_plans import resolve
from .storage.time_records import Aggregate, COMMON
from .time_contract import Moment, _check, decode_timing


def legacy_draft(old, policy, zone):
    event = Event.from_dict(old.fields.copy())
    _check(not event.skip_non_working_days, 'workday_edit_required')
    first, last = policy.event_start_date(event), policy.event_end_date(event)
    place = dict(kind='date', startDate=first.isoformat(), endDate=last.isoformat())
    deadline = dict(mode='none')
    clock = event.due_at.time().isoformat(timespec='minutes')
    if policy.event_has_deadline(event):
        deadline = dict(mode='linked_end')
        if event.has_time:
            deadline.update(time=clock, zone=zone)
    elif event.has_time:
        at = dict(local=first.isoformat()+'T'+clock, zone=zone)
        if first == last:
            place = dict(kind='point', at=at)
        else:
            place['startAt'] = at
    return dict(title=event.title, priority='urgent' if event.event_type=='urgent' else 'general',
                placement=place, deadline=deadline, estimateMinutes=None)


def _rule(old, policy, zone, config, timing):
    event = Event.from_dict(dict(old.fields, done=False))
    raw = old.rule or {}
    mode = effective_mode(event, raw)
    if mode == 'disabled':
        return dict(mode='off')
    config = normalize_config(config)
    # A per-event override can bypass the global toggle in v1. Do not silently
    # turn one into a global rule, or guess an anchor after removing a DDL.
    _check(mode == 'default', 'reminder_review_required')
    base = _plan_for_event(policy, event, config, preview=True)
    _check(base is not None, 'reminder_review_required')
    if base.ddl:
        anchor, source = 'deadline', timing.deadline
    elif timing.blocks:
        anchor, source = 'block', timing.blocks[0].start
    else:
        anchor = 'start'
        source = timing.anchor.start_marker or timing.anchor.start
    _check(source is not None, 'reminder_review_required')
    rule = dict(mode='zoned', anchor=anchor)
    if anchor == 'block':
        rule['blockId'] = timing.blocks[0].block_id
    if event.has_time and not raw:
        _check(isinstance(source, Moment), 'reminder_review_required')
        rule['minutes'] = event.reminder
    else:
        rule.update(days=config['ddl_days' if base.ddl else 'general_days'], time=config['time'], zone=zone)
    resolve(timing, rule)
    return rule


def prepare_legacy(old, data, policy, zone, config, *, convert):
    from .time_editor import prepare
    previous = legacy_draft(old, policy, zone)
    _check('priority' in data, 'invalid_fields')
    candidate = prepare(None, data, policy)
    if dict(previous, title=data['title']) == data:
        return replace(old, fields=dict(old.fields, title=data['title']))
    _check(convert is True, 'explicit_conversion_required')
    _check(not old.fields['snooze_until'], 'snooze_review_required')
    timing = decode_timing(candidate.timing, is_workday=policy.is_workday)
    rule = _rule(old, policy, zone, config, timing)
    fields = {k:old.fields[k] for k in COMMON}
    fields.update(title=data['title'], event_type=data['priority'])
    return Aggregate(fields, candidate.timing, rule)
