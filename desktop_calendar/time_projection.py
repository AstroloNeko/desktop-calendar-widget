"""Read-only timeRange projection shared by legacy and Schema 2 desktop sessions."""
from datetime import timedelta

from calendar_core import Event, Store
from .time_contract import Anchor, Moment, Timing, _check, _moment, _shape, decode_timing
from .time_service import Item, Span, calculate
from .time_recurrence import expand


class DayPolicy:
    is_workday = Store.is_workday
    event_dates = Store.event_dates
    event_start_date = Store.event_start_date
    event_end_date = Store.event_end_date
    event_has_deadline = staticmethod(Store.event_has_deadline)

    def __init__(self, states):
        self.states = states

    def date_status(self, day):
        return self.states.get(day.isoformat())


def decode_item(value, policy):
    if isinstance(value, Event) or value.timing is None:
        event = value if isinstance(value, Event) else Event.from_dict(value.fields.copy())
        days = policy.event_dates(event)
        anchor = Anchor('date', days[0], days[-1]+timedelta(days=1), workdays=days)
        ddl = policy.event_has_deadline(event)
        timing = Timing(anchor, days[-1] if ddl else None, None, (), 'linked_end' if ddl else 'none')
        return Item(event.id, timing, completed=event.done), event
    timing = decode_timing(value.timing, is_workday=policy.is_workday)
    return Item(value.fields['id'], timing, completed=value.fields['done']), None


def _span(s):
    return dict(start=s.start.isoformat(), end=s.end.isoformat())


def _target(t):
    return dict(eventId=t.event_id, occurrenceId=t.occurrence_id, blockId=t.block_id)


def _ref(item):
    return dict(eventId=item.event_id, occurrenceId=item.occurrence_id)


def _mark(value):
    if isinstance(value, Moment):
        return dict(instant=value.instant.isoformat(), zone=value.zone, fold=value.local.fold,
                    local=value.local.isoformat(timespec='minutes'))
    return value.isoformat() if value else None


def project(snapshot, params, cursor, *, page_budget=8):
    _shape(params, ('fromDate','toDateExclusive','zone','working','cursor'))
    _check(params['cursor'] == cursor, 'stale_cursor')
    _check(type(params['zone']) is str and type(params['working']) is list
           and len(params['working']) <= 732, 'invalid_range')
    windows = []
    for window in params['working']:
        _shape(window, ('start','end'))
        windows.append(Span(_moment(window['start']).instant, _moment(window['end']).instant))
    first, stop = params['fromDate'], params['toDateExclusive']
    policy = DayPolicy(snapshot['date_states'])
    sources, items, warnings = {}, [], []
    complete = True
    for value in snapshot['events']:
        item, legacy = decode_item(value, policy)
        fields = vars(legacy) if legacy else value.fields
        sources[item.event_id] = dict(title=fields['title'], color=fields['color'],
                                     categoryId=fields['category_id'], eventType=fields['event_type'],
                                     legacy=bool(legacy), floatingTime=(
                                         legacy.due_at.time().isoformat(timespec='minutes')
                                         if legacy and legacy.has_time else None))
        series = snapshot.get('series', {}).get(item.event_id)
        if series is None:
            items.append(item)
            continue
        rule, exceptions = series
        if page_budget <= 0:
            complete = False
            break
        for page in expand(item, rule, first, stop, exceptions=exceptions):
            items.extend(page.items)
            warnings.extend(dict(eventId=item.event_id, skipped=d.isoformat()) for d in page.skipped)
            page_budget -= 1
            if page_budget <= 0 and page.incomplete:
                complete = False
                break
        if page_budget <= 0 and not complete:
            break
    result = calculate(items, first, stop, params['zone'], working=windows, complete=complete)
    records, days = {}, []
    for day in result.days:
        for item in day.items:
            if item.key not in records:
                records[item.key] = dict(**_ref(item), **sources[item.event_id], done=item.completed,
                    estimateMinutes=item.timing.estimate_minutes,
                    anchorKind=item.timing.anchor.kind if item.timing.anchor else None,
                    anchorAvailability=item.timing.anchor.availability if item.timing.anchor else None,
                    blocks=[dict(blockId=b.block_id, start=_mark(b.start), end=_mark(b.end),
                                 availability=b.availability) for b in item.timing.blocks],
                    deadlineMode=item.timing.deadline_mode, deadline=_mark(item.timing.deadline))
        days.append(dict(date=day.day.isoformat(), minutes=day.minutes,
            items=[_ref(i) for i in day.items], deadlines=[_ref(i) for i in day.deadlines],
            points=[dict(**_ref(i), at=_mark(i.timing.anchor.start)) for i in day.points],
            slices=[dict(**_target(s.target), **_span(s.span), availability=s.availability,
                         startMinute=s.start_minute, endMinute=s.end_minute) for s in day.slices]))
    return dict(contract=2, cursor=cursor, zone=params['zone'], days=days, events=list(records.values()),
                incomplete=result.incomplete, issues=list(result.issues), warnings=warnings,
                busy=[_span(s) for s in result.busy],
                gaps=None if result.incomplete else [_span(s) for s in result.gaps],
                conflicts=None if result.incomplete else [
                    dict(first=_target(c.first), second=_target(c.second), **_span(c.overlap))
                    for c in result.conflicts])
