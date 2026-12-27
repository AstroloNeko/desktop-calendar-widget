"""Read-only timeRange projection shared by legacy and Schema 2 desktop sessions."""
from datetime import timedelta

from calendar_core import Event, Store
from .time_contract import Anchor, Moment, Timing, _check, _day, _moment, _shape, _zone, decode_timing
from .time_service import Item, Span, calculate, _boundary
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
        return Item(event.id, timing, completed=event.done,
                    legacy_deadline_clock=event.due_at.time() if ddl and event.has_time else None), event
    timing = decode_timing(value.timing, is_workday=policy.is_workday)
    return Item(value.fields['id'], timing, completed=value.fields['done']), None


def _span(s):
    return dict(start=s.start.isoformat(), end=s.end.isoformat())


def _target(t):
    return dict(eventId=t.event_id, occurrenceId=t.occurrence_id, blockId=t.block_id)


def _ref(item):
    return dict(eventId=item.event_id, occurrenceId=item.occurrence_id)


def _anchored(item, day):
    anchor = item.timing.anchor
    if not anchor or anchor.kind == 'point':
        return False
    return day in anchor.workdays if anchor.workdays else anchor.start <= day < anchor.end_exclusive


def _mark(value, display_zone):
    if isinstance(value, Moment):
        return dict(instant=value.instant.isoformat(), zone=value.zone, fold=value.local.fold,
                    local=value.local.isoformat(timespec='minutes'),
                    clock=value.instant.astimezone(display_zone).strftime('%H:%M'))
    return value.isoformat() if value else None


def display_events(snapshot, first, stop, zone):
    """Skip only records known to lie wholly outside the display window."""
    events = snapshot['events']
    hint = snapshot.get('display_spans')
    if not hint or hint[0] != zone or snapshot.get('series'):
        return events
    start, end = _day(first), _day(stop, exclusive=True)
    spans = hint[1]
    return [v for v in events if (span := spans.get(v.fields['id'])) is None
            or span[0] < end and span[1] >= start]


def project(snapshot, params, cursor, *, page_budget=8):
    _shape(params, ('fromDate','toDateExclusive','zone','working','cursor'))
    _check(params['cursor'] == cursor, 'stale_cursor')
    _check(type(params['zone']) is str and type(params['working']) is list
           and len(params['working']) <= 732, 'invalid_range')
    windows = []
    for window in params['working']:
        _shape(window, ('start','end'))
        windows.append(Span(_moment(window['start']).instant, _moment(window['end']).instant))
    first, stop, zone = params['fromDate'], params['toDateExclusive'], params['zone']
    events = display_events(snapshot, first, stop, zone)
    result, sources, warnings = calculate_range(dict(snapshot, events=events), first, stop, zone, windows, page_budget)
    return _grid(result, sources, warnings, cursor, params)


def calculate_range(snapshot, first, stop, zone, windows=(), page_budget=8):
    policy = DayPolicy(snapshot['date_states'])
    sources, items, warnings = {}, [], []
    complete = True
    for value in snapshot['events']:
        item, legacy = decode_item(value, policy)
        fields = vars(legacy) if legacy else value.fields
        sources[item.event_id] = dict(title=fields['title'], color=fields['color'],
                                     floatingDate=(item.timing.deadline_date or item.timing.anchor.start).isoformat()
                                     if legacy and legacy.has_time else None,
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
    return calculate(items, first, stop, zone, working=windows, complete=complete), sources, warnings


def _grid(result, sources, warnings, cursor, params):
    records, days = {}, []
    zone = _zone(params['zone'])
    for day in result.days:
        # The renderer uses elapsed coordinates, including both folds. Never
        # infer a midnight from a browser's potentially different zone database.
        origin = _boundary(day.day, zone)
        def clock(instant):
            return instant.astimezone(zone).strftime('%H:%M')
        for item in day.items:
            if item.key not in records:
                records[item.key] = dict(**_ref(item), **sources[item.event_id], done=item.completed,
                    estimateMinutes=item.timing.estimate_minutes,
                    anchorKind=item.timing.anchor.kind if item.timing.anchor else None,
                    anchorAvailability=item.timing.anchor.availability if item.timing.anchor else None,
                    blocks=[dict(blockId=b.block_id, start=_mark(b.start, zone), end=_mark(b.end, zone),
                                 availability=b.availability) for b in item.timing.blocks],
                    deadlineMode=item.timing.deadline_mode, deadline=_mark(item.timing.deadline, zone))
        days.append(dict(date=day.day.isoformat(), minutes=day.minutes, origin=origin.isoformat(),
            anchors=[_ref(i) for i in day.items if _anchored(i, day.day)],
            ticks=[clock(origin+timedelta(minutes=n)) for n in range(0,int(day.minutes),60)],
            items=[_ref(i) for i in day.items], deadlines=[_ref(i) for i in day.deadlines],
            points=[dict(**_ref(i), at=_mark(i.timing.anchor.start_marker or i.timing.anchor.start, zone)) for i in day.points],
            slices=[dict(**_target(s.target), **_span(s.span), availability=s.availability,
                         startClock=clock(s.span.start), endClock=clock(s.span.end),
                         startMinute=s.start_minute, endMinute=s.end_minute) for s in day.slices]))
    return dict(contract=2, cursor=cursor, zone=params['zone'], days=days, events=list(records.values()),
                incomplete=result.incomplete, issues=list(result.issues), warnings=warnings,
                busy=[_span(s) for s in result.busy],
                gaps=None if result.incomplete else [_span(s) for s in result.gaps],
                conflicts=None if result.incomplete else [
                    dict(first=_target(c.first), second=_target(c.second), **_span(c.overlap))
                    for c in result.conflicts])
