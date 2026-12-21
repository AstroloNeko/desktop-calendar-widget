"""TE-1 value contract only. No Store, IPC, clock, or write authority.

Decode a complete canonical timing value, never a partial edit or a v1 record.
Keep the originating wall clock and zone alongside the resolved instant.
"""
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from importlib.resources import files
from zoneinfo import ZoneInfo


class TimeContractError(ValueError):
    """Stable reason code, with no event text or filesystem path."""


CONTRACT = 2
SNAP_MINUTES = 15  # Drag default only. Never round an existing value on read.


def _check(condition, code):
    if not condition:
        raise TimeContractError(code)


def _shape(obj, required, optional=()):
    _check(type(obj) is dict and set(required) <= obj.keys()
           and obj.keys() <= set(required).union(optional), "invalid_fields")


def _day(value, *, exclusive=False):
    _check(type(value) is str and len(value) == 10, "invalid_date")
    try:
        day = date.fromisoformat(value)
    except ValueError:
        raise TimeContractError("invalid_date") from None
    # The boundary after the last supported calendar day is not itself schedulable.
    valid = 1900 <= day.year <= 2200 or (exclusive and day == date(2201, 1, 1))
    _check(day.isoformat() == value and valid, "invalid_date")
    return day


def _identifier(key):
    return (type(key) is str and key.isascii() and key.isprintable()
            and key.strip() == key and 0 < len(key) <= 128)


@lru_cache(maxsize=1)
def _names():
    import tzdata
    _check(tzdata.IANA_VERSION == '2026f', 'timezone_data_version')
    return frozenset(files('tzdata').joinpath('zones').read_text(encoding='utf8').splitlines())


@lru_cache(maxsize=64)
def _zone(key):
    # Read only published names from the pinned package, never ambient OS rules.
    try:
        _check(key in _names(), "unknown_zone")
        resource = files('tzdata.zoneinfo').joinpath(*key.split('/'))
        with resource.open('rb') as stream:
            return ZoneInfo.from_file(stream, key=key)
    except TimeContractError:
        raise
    except (ImportError, OSError, ValueError, EOFError):
        raise TimeContractError("timezone_data_unavailable") from None


@dataclass(frozen=True)
class Moment:
    local: datetime
    zone: str
    instant: datetime  # UTC. Never compare two same-zone wall times across a fold.


def _moment(obj):
    _shape(obj, ('local', 'zone'), ('fold',))
    value, key = obj['local'], obj['zone']
    _check(type(key) is str and 0 < len(key) <= 128, "unknown_zone")
    _check(type(value) is str and len(value) == 16, "invalid_local")
    _day(value[:10])
    try:
        wall = datetime.fromisoformat(value)
    except ValueError:
        raise TimeContractError("invalid_local") from None
    _check(wall.tzinfo is None and wall.isoformat(timespec='minutes') == value, "invalid_local")
    zone = _zone(key)
    candidates = {}
    for fold in (0, 1):
        instant = wall.replace(tzinfo=zone, fold=fold).astimezone(timezone.utc)
        back = instant.astimezone(zone)
        if back.replace(tzinfo=None) == wall and back.fold == fold:
            candidates[fold] = instant
    _check(candidates, "nonexistent_time")
    if len(candidates) == 2:
        _check('fold' in obj, "ambiguous_time")
    fold = obj.get('fold', 0)
    _check(type(fold) is int and fold in candidates, "invalid_fold")
    return Moment(wall.replace(fold=fold), key, candidates[fold])


AVAILABILITY = ('free', 'busy', 'tentative', 'out_of_office', 'working_elsewhere', 'unknown')
DAY = timedelta(days=1)


def _availability(obj, default):
    if 'busy' in obj:
        _check(type(obj['busy']) is bool and 'availability' not in obj, 'invalid_busy')
        return 'busy' if obj['busy'] else 'free'
    state = obj.get('availability', default)
    _check(state in AVAILABILITY, 'invalid_availability')
    return state


@dataclass(frozen=True)
class Block:
    block_id: str
    start: Moment
    end: Moment
    availability: str

    @property
    def busy(self):
        # Conservative compatibility view. Only explicit free proves availability.
        return self.availability != 'free'


@dataclass(frozen=True)
class Anchor:
    kind: str
    start: date | Moment
    end_exclusive: date | None = None
    availability: str = 'free'
    workdays: tuple[date, ...] = ()
    start_marker: Moment | None = None

    @property
    def busy(self):
        return self.availability != 'free'

    @property
    def last_day(self):
        return self.end_exclusive - DAY if self.end_exclusive else None


def _anchor(obj, is_workday):
    if obj is None:
        return None
    _check(type(obj) is dict, "invalid_anchor")
    kind = obj.get('kind')
    if kind == 'date' and 'date' in obj:
        _shape(obj, ('kind', 'date'))
        start = _day(obj['date'])
        return Anchor(kind, start, start + DAY)
    if kind == 'point':
        _shape(obj, ('kind', 'at'))
        return Anchor(kind, _moment(obj['at']))
    if kind == 'date' and 'workdayCount' in obj:
        _shape(obj, ('kind', 'startDate', 'workdayCount'))
        start, count = _day(obj['startDate']), obj['workdayCount']
        _check(type(count) is int and 1 <= count <= 365, 'invalid_workday_count')
        _check(callable(is_workday), 'missing_workday_policy')
        day, days = start, []
        while len(days) < count:
            _check(day.year <= 2200, 'invalid_range')
            eligible = is_workday(day)
            _check(type(eligible) is bool, 'unknown_workday')
            if eligible:
                days.append(day)
            day += DAY
        return Anchor(kind, start, day, workdays=tuple(days))
    _check(kind in ('date', 'allDay'), 'invalid_anchor')
    optional = ('busy', 'availability') if kind == 'allDay' else ('startAt',)
    if 'endDate' in obj:
        _shape(obj, ('kind', 'startDate', 'endDate'), optional)
        end = _day(obj['endDate']) + DAY
    else:
        _shape(obj, ('kind', 'startDate', 'endDateExclusive'), optional)
        end = _day(obj['endDateExclusive'], exclusive=True)
    start = _day(obj['startDate'])
    _check(start < end, 'invalid_range')
    marker = _moment(obj['startAt']) if 'startAt' in obj else None
    if marker:
        _check(marker.local.date() == start and end > start + DAY, 'invalid_start_marker')
    return Anchor(kind, start, end, _availability(obj, 'free'), start_marker=marker)


@dataclass(frozen=True)
class Timing:
    anchor: Anchor | None
    deadline: date | Moment | None
    estimate_minutes: int | None
    blocks: tuple[Block, ...]
    deadline_mode: str
    follows_block: bool = False

    @property
    def deadline_date(self):
        return self.deadline.local.date() if isinstance(self.deadline, Moment) else self.deadline

    @property
    def deadline_time(self):
        return self.deadline.local.time() if isinstance(self.deadline, Moment) else None


def _deadline(obj, anchor):
    if obj is None:
        return 'none', None
    _check(type(obj) is dict, 'invalid_deadline')
    if 'mode' not in obj:  # TE-1 fixed-date and fixed-instant shorthand
        if 'date' in obj:
            _shape(obj, ('date',))
            return 'fixed', _day(obj['date'])
        return 'fixed', _moment(obj)
    mode = obj['mode']
    if mode == 'none':
        _shape(obj, ('mode',))
        return mode, None
    _check(mode in ('fixed', 'linked_end'), 'invalid_deadline_mode')
    required = ('mode', 'date') if mode == 'fixed' else ('mode',)
    # Never accept a caller-supplied derived date, even if currently correct.
    _shape(obj, required, ('time', 'zone', 'fold') if 'time' in obj else ())
    if mode == 'linked_end':
        _check(anchor and anchor.last_day, 'missing_date_span')
        day = anchor.last_day
    else:
        day = _day(obj['date'])
    if 'time' not in obj:
        return mode, day
    _check(type(obj['time']) is str and 'zone' in obj, 'invalid_deadline_time')
    wall = dict(local=day.isoformat() + 'T' + obj['time'], zone=obj['zone'])
    if 'fold' in obj:
        wall['fold'] = obj['fold']
    return mode, _moment(wall)


def decode_timing(value, *, is_workday=None):
    """Validate a v2 snapshot. Allocation, ownership and approval belong to services."""
    _shape(value, ('contract', 'anchor', 'deadline', 'estimateMinutes', 'blocks'))
    _check(type(value['contract']) is int and value['contract'] == CONTRACT, 'unsupported_version')
    anchor = _anchor(value['anchor'], is_workday)
    # Explicit discriminator keeps independent fixed cutoffs independent even at equal instants.
    follows = value['deadline'] == {'mode':'linked_end', 'source':'blockEnd'}
    if not follows:
        mode, deadline = _deadline(value['deadline'], anchor)
    estimate = value['estimateMinutes']
    _check(estimate is None or type(estimate) is int and 0 < estimate <= 2147483647, 'invalid_estimate')
    _check(type(value['blocks']) is list, 'invalid_blocks')
    blocks = []
    seen = set()
    for item in value['blocks']:
        _shape(item, ('blockId', 'start', 'end'), ('busy', 'availability'))
        key = item['blockId']
        _check(_identifier(key), 'invalid_block_id')
        _check(key not in seen, 'duplicate_block_id')
        seen.add(key)
        start, end = _moment(item['start']), _moment(item['end'])
        _check(start.instant < end.instant, 'invalid_range')
        blocks.append(Block(key, start, end, _availability(item, 'busy')))
    if follows:
        _check(anchor is None and len(blocks) == 1, 'missing_single_block')
        mode, deadline = 'linked_end', blocks[0].end
    _check(anchor or deadline or blocks, 'missing_placement')
    return Timing(anchor, deadline, estimate, tuple(blocks), mode, follows)


@dataclass(frozen=True)
class BlockTarget:
    event_id: str
    block_id: str
    scope: str
    occurrence_id: str | None


def decode_block_target(value, *, recurring: bool):
    """Existing block edits. The caller resolves recurrence from authoritative state.

    A series edit must be explicit. A segment is never a writable identity.
    This is a shape check, not a grant or proof of ownership.
    """
    _shape(value, ('eventId', 'blockId', 'scope', 'occurrenceId'))
    event_id, block_id = value['eventId'], value['blockId']
    scope, occurrence = value['scope'], value['occurrenceId']
    _check(type(event_id) is str and event_id.strip() and _identifier(block_id), 'invalid_target')
    _check(type(recurring) is bool, 'invalid_scope')
    if recurring and scope == 'occurrence':
        _check(_identifier(occurrence), 'missing_occurrence')
    else:
        _check(scope == ('series' if recurring else 'event') and occurrence is None, 'invalid_scope')
    return BlockTarget(event_id, block_id, scope, occurrence)
