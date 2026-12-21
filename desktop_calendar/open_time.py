"""Read contract 2 inside the existing authenticated tools v1 envelope."""
from collections import Counter
from hashlib import sha256
import re

from .open_tools import check, encode
from .time_contract import _day, _zone
from .time_projection import calculate_range, _mark


def time_range(snapshot, revision, client, args):
    check(set(args) <= {'start', 'stop', 'zone', 'limit', 'cursor'})
    start, stop, zone = args['start'], args['stop'], args['zone']
    limit = args.get('limit', 50)
    check(type(limit) is int and 1 <= limit <= 100)
    check(type(zone) is str and 1 <= (_day(stop, exclusive=True) - _day(start)).days <= 31)
    token = sha256(encode(['time_range', 2, client, revision, start, stop, zone, limit])).hexdigest()
    offset = 0
    if 'cursor' in args:
        value = args['cursor']
        check(type(value) is str and re.fullmatch(token + r'\.[0-9]{1,9}', value), 'stale_cursor')
        offset = int(value.split('.')[1])

    tz = _zone(zone)
    result, sources, warnings = calculate_range(snapshot, start, stop, zone)
    items, days = {}, {}
    for day in result.days:
        for item in day.items:
            items[item.key] = item
            days.setdefault(item.key, []).append(day.day.isoformat())
    conflicts = Counter()
    for conflict in result.conflicts or ():
        conflicts.update({(t.event_id,t.occurrence_id) for t in (conflict.first,conflict.second)})
    keys = sorted(items, key=lambda k: (days[k][0], k[0], k[1] or ''))
    check(offset == 0 or offset < len(keys), 'stale_cursor')
    rows = []
    size = 0
    for key in keys[offset:offset+limit]:
        item = items[key]
        timing = item.timing
        anchor = timing.anchor
        row = dict(eventId=item.event_id, occurrenceId=item.occurrence_id, done=item.completed,
                   **sources[item.event_id], visibleDates=days[key],
                   anchor=None if anchor is None else dict(
                       kind=anchor.kind, start=_mark(anchor.start,tz),
                       endExclusive=_mark(anchor.end_exclusive,tz),
                       startMarker=_mark(anchor.start_marker,tz), availability=anchor.availability),
                   blocks=[dict(blockId=b.block_id, start=_mark(b.start,tz), end=_mark(b.end,tz),
                                elapsedMinutes=int((b.end.instant-b.start.instant).total_seconds()/60),
                                availability=b.availability) for b in timing.blocks],
                   deadlineMode=timing.deadline_mode, deadline=_mark(timing.deadline,tz),
                   followsBlock=timing.follows_block, estimateMinutes=timing.estimate_minutes,
                   conflictCount=None if result.incomplete else conflicts[key])
        size += len(encode(row))
        if size > 512*1024:
            check(rows, 'result_too_large')
            break
        rows.append(row)
    end = offset + len(rows)
    return dict(contract=2, revision=revision, zone=zone, start=start, stop=stop,
                incomplete=result.incomplete, issues=list(result.issues), skippedCount=len(warnings),
                items=rows, nextCursor=f'{token}.{end}' if end<len(keys) else None)
