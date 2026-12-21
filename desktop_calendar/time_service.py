"""Pure calculations over decoded TE timings. All intervals are half open."""
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache

from .time_contract import DAY, Block, Moment, Timing, _check, _day, _identifier, _zone


def _utc(value):
    _check(isinstance(value, datetime) and value.utcoffset() is not None, 'missing_offset')
    return value.astimezone(timezone.utc)


@dataclass(frozen=True, order=True)
class Span:
    start: datetime
    end: datetime

    def __post_init__(self):
        for name in ('start', 'end'):
            object.__setattr__(self, name, _utc(getattr(self, name)))
        _check(self.start < self.end, 'invalid_range')

    def clip(self, start, end):
        left, right = max(self.start, start), min(self.end, end)
        return Span(left, right) if left < right else None


@lru_cache(maxsize=2048)
def _boundary(day, zone):
    """First instant of a local day, including a repeated or missing midnight."""
    midnight = datetime.combine(day, time.min)
    a, b = sorted(_utc(midnight.replace(tzinfo=zone, fold=i)) for i in (0, 1))
    if a.astimezone(zone).date() == day:
        # Some historical offsets roll back into yesterday *after* midnight.
        # Such a date is not one contiguous UTC interval.
        if a != b:
            _check((b - timedelta(seconds=1)).astimezone(zone).date() == day,
                   'discontinuous_day')
        return a
    # Midnight lies inside a gap. Locate the transition, not midnight + gap.
    _check(a.astimezone(zone).date() < day <= b.astimezone(zone).date(), 'invalid_day')
    while b - a > timedelta(seconds=1):
        mid = a + timedelta(seconds=int((b - a).total_seconds()) // 2)
        if mid.astimezone(zone).date() < day:
            a = mid
        else:
            b = mid
    return b


@dataclass(frozen=True)
class Item:
    event_id: str
    timing: Timing
    occurrence_id: str | None = None
    completed: bool = False
    legacy_deadline_clock: time | None = None

    @property
    def key(self):
        return self.event_id, self.occurrence_id


@dataclass(frozen=True)
class Target:
    event_id: str
    occurrence_id: str | None
    block_id: str | None  # None denotes the all-day anchor


@dataclass(frozen=True)
class Slice:
    target: Target
    span: Span
    availability: str
    start_minute: float
    end_minute: float


@dataclass(frozen=True)
class Day:
    day: date
    minutes: float
    items: tuple[Item, ...]
    slices: tuple[Slice, ...]
    deadlines: tuple[Item, ...]
    points: tuple[Item, ...]


@dataclass(frozen=True)
class Conflict:
    first: Target
    second: Target
    overlap: Span


@dataclass(frozen=True)
class Result:
    days: tuple[Day, ...]
    busy: tuple[Span, ...]
    conflicts: tuple[Conflict, ...] | None
    gaps: tuple[Span, ...] | None
    issues: tuple[str, ...]

    @property
    def incomplete(self):
        return bool(self.issues)


def overdue(item, now, calendar_zone):
    deadline = item.timing.deadline
    if item.completed or deadline is None:
        return False
    if isinstance(deadline, Moment):
        return _utc(now) > deadline.instant
    local = _utc(now).astimezone(_zone(calendar_zone))
    if item.legacy_deadline_clock is not None:
        return local.replace(tzinfo=None) > datetime.combine(deadline, item.legacy_deadline_clock)
    return local.date() > deadline


def past_deadline(timing, calendar_zone):
    """Warnings only. Ending exactly at the cutoff is allowed."""
    deadline = timing.deadline
    if deadline is None:
        return ()
    limit = (deadline.instant if isinstance(deadline, Moment)
             else _boundary(deadline + DAY, _zone(calendar_zone)))
    return tuple(b.block_id for b in timing.blocks if b.end.instant > limit)


def _union(spans):
    merged = []
    for s in sorted(spans):
        if merged and s.start <= merged[-1].end:
            merged[-1] = Span(merged[-1].start, max(merged[-1].end, s.end))
        else:
            merged.append(s)
    return tuple(merged)


def _subtract(windows, busy):
    i = 0
    for window in _union(windows):
        pos = window.start
        while i < len(busy) and busy[i].start < window.end:
            if busy[i].start > pos:
                yield Span(pos, busy[i].start)
            pos = max(pos, busy[i].end)
            if pos >= window.end:
                break
            i += 1
        if pos < window.end:
            yield Span(pos, window.end)


def _conflicts(intervals, limit):
    active, pairs = [], []
    for span, target in sorted(intervals, key=lambda row: row[0]):
        active = [(s, t) for s, t in active if s.end > span.start]
        if len(pairs) + len(active) > limit:
            return None
        pairs.extend(Conflict(t, target, Span(span.start, min(s.end, span.end)))
                     for s, t in active)
        active.append((span, target))
    return tuple(pairs)


def _on(value, zone):
    return value.instant.astimezone(zone).date() if isinstance(value, Moment) else value


def calculate(items, from_date, to_exclusive, zone, *, working=(), complete,
              moves=None, conflict_limit=4096):
    """Compute one bounded display window. Caller supplies explicit work spans.

    moves is a preview of validated replacement blocks, never an exclusion list.
    An incomplete source cannot establish negative answers about availability.
    """
    first, stop = _day(from_date), _day(to_exclusive, exclusive=True)
    _check(0 < (stop - first).days <= 366, 'invalid_window')
    _check(type(complete) is bool, 'invalid_completeness')
    _check(type(conflict_limit) is int and 0 < conflict_limit <= 65536, 'invalid_limit')
    zone = _zone(zone)
    dates = [first + DAY * i for i in range((stop - first).days)]
    bounds = {d: _boundary(d, zone) for d in dates + [stop]}
    left, right = bounds[first], bounds[stop]
    issues = [] if complete else ['incomplete_source']
    if len(set(bounds.values())) != len(bounds):
        issues.append('skipped_day')
    members, deadlines, points, slices = ({d: [] for d in dates} for _ in range(4))
    intervals, seen = [], set()
    pending = dict(moves or {})
    for item in items:
        _check(type(item.event_id) is str and item.event_id.strip() and
               (item.occurrence_id is None or _identifier(item.occurrence_id)), 'invalid_identity')
        _check(item.key not in seen, 'duplicate_instance')
        seen.add(item.key)
        timing = item.timing
        _check(isinstance(timing, Timing), 'missing_timing')
        if pending:
            blocks = []
            for original in timing.blocks:
                target = Target(*item.key, original.block_id)
                if target not in pending:
                    blocks.append(original)
                    continue
                block = pending.pop(target)
                _check(isinstance(block, Block) and block.block_id == original.block_id, 'wrong_target')
                _check(left <= block.start.instant < block.end.instant <= right,
                       'preview_outside_window')
                blocks.append(block)
            timing = replace(timing, blocks=tuple(blocks),
                             deadline=blocks[0].end if timing.follows_block else timing.deadline)
            item = replace(item, timing=timing)
        visible = set()
        if timing.deadline:
            d = _on(timing.deadline, zone)
            if d in deadlines:
                deadlines[d].append(item)
                visible.add(d)
        anchor = timing.anchor
        if anchor and anchor.start_marker:
            d = _on(anchor.start_marker, zone)
            if d in points:
                points[d].append(item)
                visible.add(d)
        if anchor and anchor.kind == 'point':
            d = _on(anchor.start, zone)
            if d in points:
                points[d].append(item)
                visible.add(d)
        elif anchor:
            start, end = max(first, anchor.start), min(stop, anchor.end_exclusive)
            if start < end:
                if anchor.workdays:
                    visible.update(d for d in anchor.workdays if start <= d < end)
                else:
                    visible.update(start + i * DAY for i in range((end - start).days))
                if anchor.busy and bounds[start] < bounds[end]:
                    intervals.append((Span(bounds[start], bounds[end]), Target(*item.key, None)))

        for block in timing.blocks:
            target = Target(*item.key, block.block_id)
            span = Span(block.start.instant, block.end.instant).clip(left, right)
            if not span:
                continue
            if block.busy:
                intervals.append((span, target))
            d = span.start.astimezone(zone).date()
            while d < stop and bounds[d] < span.end:
                part = span.clip(bounds[d], bounds[d + DAY])
                if part:
                    visible.add(d)
                    slices[d].append(Slice(target, part, block.availability,
                                           (part.start - bounds[d]).total_seconds() / 60,
                                           (part.end - bounds[d]).total_seconds() / 60))
                d += DAY
        for d in visible:
            members[d].append(item)
    _check(not pending, 'unknown_target')
    days = tuple(Day(d, (bounds[d + DAY] - bounds[d]).total_seconds() / 60,
                     tuple(members[d]), tuple(sorted(slices[d], key=lambda s: s.span)),
                     tuple(deadlines[d]), tuple(points[d])) for d in dates)
    busy = _union(s for s, _ in intervals)
    conflicts = None if issues else _conflicts(intervals, conflict_limit)
    if not issues and conflicts is None:
        issues.append('conflict_limit')
    windows = (part for s in working if (part := s.clip(left, right)))
    gaps = None if issues else tuple(_subtract(windows, busy))
    return Result(days, busy, conflicts, gaps, tuple(issues))
