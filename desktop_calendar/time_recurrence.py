"""Bounded local-calendar recurrence for the time service. No storage or clocks."""
from dataclasses import dataclass, replace
from datetime import date, timedelta
from hashlib import sha256

from .time_contract import DAY, Moment, TimeContractError, Timing, _check, _day, _identifier, _moment
from .time_service import Item


@dataclass(frozen=True)
class Rule:
    series_id: str
    frequency: str
    interval: int = 1
    weekdays: tuple[int, ...] = ()  # Monday = 0
    count: int | None = None
    until: date | None = None
    fold: int | None = None


@dataclass(frozen=True)
class ExceptionChange:
    timing: Timing | None  # None cancels the occurrence
    completed: bool = False
    occurrence_id: str | None = None


@dataclass(frozen=True)
class Page:
    items: tuple[Item, ...]
    skipped: tuple[date, ...]
    incomplete: bool


def _dates(seed, rule, last):
    if rule.frequency == 'monthly':
        month = seed.replace(day=1)
        while month <= last:
            candidate = month + (seed.day - 1) * DAY
            if candidate.month == month.month and candidate <= last:
                yield candidate
            year, index = divmod(month.month - 1 + rule.interval, 12)
            if month.year + year > last.year:
                break
            month = date(month.year + year, index + 1, 1)
    elif rule.frequency == 'weekly':
        week = seed - seed.weekday() * DAY
        while week <= last:
            for weekday in sorted(rule.weekdays):
                day = week + weekday * DAY
                if seed <= day <= last:
                    yield day
            week += 7 * rule.interval * DAY
    else:
        day = seed
        while day <= last:
            yield day
            day += rule.interval * DAY


def _shift(moment, delta, fold):
    if not delta:
        return moment
    wall = moment.local + delta
    obj = dict(local=wall.isoformat(timespec='minutes'), zone=moment.zone)
    try:
        return _moment(obj)
    except TimeContractError as exc:
        if str(exc) != 'ambiguous_time' or fold is None:
            raise
        return _moment(dict(obj, fold=fold))


def _instance(timing, delta, fold):
    if timing.blocks:
        block, = timing.blocks
        start, end = (_shift(m, delta, fold) for m in (block.start, block.end))
        _check(start.instant < end.instant, 'invalid_range')
        return replace(timing, blocks=(replace(block, start=start, end=end),)), start
    anchor = timing.anchor
    if anchor.kind == 'point':
        start = _shift(anchor.start, delta, fold)
        return replace(timing, anchor=replace(anchor, start=start)), start
    start, end = anchor.start + delta, anchor.end_exclusive + delta
    _day(end.isoformat(), exclusive=True)
    return replace(timing, anchor=replace(anchor, start=start, end_exclusive=end)), start


def expand(template, rule, from_date, to_exclusive, *, exceptions=None, budget=512):
    """Yield bounded pages. Keep the iterator as an in-process continuation.

    Exceptions use original local dates (at most one start per series per day).
    Scan through the last exception to validate even moves from outside the view.
    calculate() performs final clipping in the display zone.
    """
    first, stop = _day(from_date), _day(to_exclusive, exclusive=True)
    _check(0 < (stop - first).days <= 366, 'invalid_window')
    _check(type(budget) is int and 1 <= budget <= 4096, 'invalid_budget')
    t = template.timing
    _check(template.occurrence_id is None and t.deadline is None and
           ((len(t.blocks) == 1 and not t.anchor) or
            (not t.blocks and t.anchor and not t.anchor.start_marker and not t.anchor.workdays)), 'unsupported_template')
    if t.blocks:
        block, = t.blocks
        _check(block.start.zone == block.end.zone, 'mixed_series_zones')
        seed = block.start.local.date()
        length = block.end.local.date() - seed
    elif isinstance(t.anchor.start, Moment):
        seed, length = t.anchor.start.local.date(), timedelta()
    else:
        seed = t.anchor.start
        length = t.anchor.end_exclusive - seed
    _check(_identifier(rule.series_id) and rule.frequency in ('daily', 'weekly', 'monthly')
           and type(rule.interval) is int and 1 <= rule.interval <= 110000
           and (rule.fold is None or type(rule.fold) is int and rule.fold in (0, 1))
           and (rule.count is None or type(rule.count) is int and rule.count > 0)
           and (rule.until is None or type(rule.until) is date and rule.until >= seed
                and rule.count is None), 'invalid_rule')
    if rule.frequency == 'weekly':
        _check(all(type(d) is int and 0 <= d <= 6 for d in rule.weekdays)
               and len(set(rule.weekdays)) == len(rule.weekdays)
               and seed.weekday() in rule.weekdays, 'invalid_weekdays')
    else:
        _check(not rule.weekdays, 'invalid_weekdays')
    remaining = dict(exceptions or {})
    _check(all(type(k) is date and isinstance(v, ExceptionChange)
               for k, v in remaining.items()), 'invalid_exception')
    # Two days cover any difference between IANA offsets in source and view.
    pad = 2 * DAY
    last = min(max(stop + DAY, max(remaining, default=seed)),
               rule.until or date.max, date(2200, 12, 31))
    items, skipped, count, scanned = [], [], 0, 0
    for day in _dates(seed, rule, last):
        if count == rule.count:
            break
        if scanned == budget:
            yield Page(tuple(items), tuple(skipped), True)
            items, skipped, scanned = [], [], 0
        scanned += 1
        try:
            timing, original = _instance(t, day - seed, rule.fold)
        except TimeContractError as exc:
            if str(exc) != 'nonexistent_time':
                raise
            skipped.append(day)
            continue
        count += 1
        key = (f'{original.local.isoformat()}#{original.local.fold}'
               if isinstance(original, Moment) else original.isoformat())
        identity = sha256(f'{rule.series_id}\0{key}'.encode('ascii')).hexdigest()
        change = remaining.pop(day, None)
        if change is not None:
            _check(change.occurrence_id in (None, identity), 'wrong_occurrence')
            if change.timing is None:
                continue
            timing = change.timing
        elif day + length < first - pad or day >= stop + pad:
            continue
        items.append(Item(template.event_id, timing, identity,
                          change.completed if change else template.completed))
    _check(not remaining, 'unmatched_exception')
    yield Page(tuple(items), tuple(skipped), False)
