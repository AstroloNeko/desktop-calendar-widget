"""TE-1 value contract only. No Store, IPC, clock, or write authority.

Decode a complete canonical timing value, never a partial edit or a v1 record.
Keep the originating wall clock and zone alongside the resolved instant.
"""
from dataclasses import dataclass
from datetime import date, datetime, timezone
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


def _day(value):
    _check(type(value) is str and len(value) == 10, "invalid_date")
    try:
        day = date.fromisoformat(value)
    except ValueError:
        raise TimeContractError("invalid_date") from None
    _check(day.isoformat() == value and 1900 <= day.year <= 2200, "invalid_date")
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


@dataclass(frozen=True)
class Block:
    block_id: str
    start: Moment
    end: Moment
    busy: bool


@dataclass(frozen=True)
class Anchor:
    kind: str
    start: date | Moment
    end_exclusive: date | None = None
    busy: bool = False


def _anchor(obj):
    if obj is None:
        return None
    _check(type(obj) is dict, "invalid_anchor")
    kind = obj.get('kind')
    if kind == 'date':
        _shape(obj, ('kind', 'date'))
        return Anchor(kind, _day(obj['date']))
    if kind == 'point':
        _shape(obj, ('kind', 'at'))
        return Anchor(kind, _moment(obj['at']))
    _check(kind == 'allDay', 'invalid_anchor')
    _shape(obj, ('kind', 'startDate', 'endDateExclusive'), ('busy',))
    start, end = _day(obj['startDate']), _day(obj['endDateExclusive'])
    _check(start < end, 'invalid_range')
    busy = obj.get('busy', False)
    _check(type(busy) is bool, 'invalid_busy')
    return Anchor(kind, start, end, busy)


@dataclass(frozen=True)
class Timing:
    anchor: Anchor | None
    deadline: date | Moment | None
    estimate_minutes: int | None
    blocks: tuple[Block, ...]


def decode_timing(value):
    """Validate a v2 snapshot. Allocation, ownership and approval belong to services."""
    _shape(value, ('contract', 'anchor', 'deadline', 'estimateMinutes', 'blocks'))
    _check(type(value['contract']) is int and value['contract'] == CONTRACT, 'unsupported_version')
    anchor = _anchor(value['anchor'])
    deadline = value['deadline']
    if deadline is not None:
        if type(deadline) is dict and 'date' in deadline:
            _shape(deadline, ('date',))
            deadline = _day(deadline['date'])
        else:
            deadline = _moment(deadline)
    estimate = value['estimateMinutes']
    _check(estimate is None or type(estimate) is int and 0 < estimate <= 2147483647, 'invalid_estimate')
    _check(type(value['blocks']) is list, 'invalid_blocks')
    blocks = []
    seen = set()
    for item in value['blocks']:
        _shape(item, ('blockId', 'start', 'end'), ('busy',))
        key = item['blockId']
        _check(_identifier(key), 'invalid_block_id')
        _check(key not in seen, 'duplicate_block_id')
        seen.add(key)
        start, end = _moment(item['start']), _moment(item['end'])
        _check(start.instant < end.instant, 'invalid_range')
        busy = item.get('busy', True)
        _check(type(busy) is bool, 'invalid_busy')
        blocks.append(Block(key, start, end, busy))
    _check(anchor or deadline or blocks, 'missing_placement')
    return Timing(anchor, deadline, estimate, tuple(blocks))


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
