"""Strict read-only codec. Never infer an exception from a displayed slice."""
import json

from desktop_calendar.time_contract import _day, _shape, _identifier, decode_timing
from desktop_calendar.time_recurrence import Rule, ExceptionChange
from .time_records import unique, require


def read_series(ctx, records):
    by_series, result = {}, {}
    for cid, sid, event, version, codec, raw in ctx.db.execute('SELECT * FROM time_series'):
        require(cid == ctx.calendar and _identifier(sid) and version == 2 and codec == 1
                and event in records and records[event].value.timing is not None, 'series_codec_required')
        rule = json.loads(raw, object_pairs_hook=unique)
        _shape(rule, ('frequency',), ('interval','weekdays','until','count','fold'))
        if 'until' in rule:
            rule['until'] = _day(rule['until'])
        if 'weekdays' in rule:
            require(type(rule['weekdays']) is list)
            rule['weekdays'] = tuple(rule['weekdays'])
        result[event] = Rule(sid, **rule), {}
        by_series[sid] = result[event][1]
    for cid, sid, oid, original, cancelled, raw, first, last in ctx.db.execute('SELECT * FROM time_exceptions'):
        require(cid == ctx.calendar and sid in by_series and _identifier(oid), 'unknown_series')
        key = _day(original)
        if cancelled:
            require(raw is None and first is None and last is None)
            change = ExceptionChange(None, occurrence_id=oid)
        else:
            patch = json.loads(raw, object_pairs_hook=unique)
            _shape(patch, ('timing','completed'))
            require(type(patch['completed']) is bool and _day(first) <= _day(last))
            # Never filter on the denormalized index dates. Include all exceptions.
            timing = decode_timing(patch['timing'], is_workday=ctx.is_workday)
            change = ExceptionChange(timing, patch['completed'], oid)
        by_series[sid][key] = change
    return result
