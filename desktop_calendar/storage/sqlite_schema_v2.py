"""Time Evolution file layout. Not the active Store or the v1 upgrade declaration."""
import json
from functools import lru_cache
import sqlite3

from desktop_calendar.time_contract import decode_timing, TimeContractError
from . import sqlite_calendar_schema as v1
from .authority_state import LifecycleError

VERSION = 2
TZ_RULES = '2026f'
MAPPING = 'legacy-wall-v1'
# Frozen common columns, FKs and indexes are inherited from the v1 DDL.
LEGACY = ('due', 'has_time', 'duration_days', 'skip_non_working_days', 'end_as_ddl')
EVENT_COLUMNS = ('calendar_id', *v1.COLUMNS['events'], 'order_key', 'revision')
TABLES = ('schema_migrations', 'calendars', 'categories', 'events', 'routines',
          'routine_weekdays', 'habit_completions', 'habit_schedule_history', 'date_states',
          'preferences', 'reminder_delivery_state', 'operation_receipts')


def _events():
    columns = v1.COLUMNS['events'].copy()
    columns.update(due='TEXT', has_time='INTEGER', duration_days='INTEGER',
                   skip_non_working_days='INTEGER', end_as_ddl='INTEGER')
    fields = ','.join(f'"{key}" {definition}' for key, definition in columns.items())
    return f"""CREATE TABLE events(
        calendar_id TEXT NOT NULL REFERENCES calendars(id), {fields},
        order_key INTEGER NOT NULL, revision INTEGER NOT NULL,
        time_version INTEGER NOT NULL CHECK(time_version IN (1,2)),
        timing_json TEXT, tz_rules TEXT,
        PRIMARY KEY(calendar_id,id), UNIQUE(calendar_id,id,time_version),
        CHECK(length(trim(id))>0),
        FOREIGN KEY(calendar_id,category_id) REFERENCES categories(calendar_id,id)
            DEFERRABLE INITIALLY DEFERRED,
        CHECK((time_version=1 AND timing_json IS NULL AND tz_rules IS NULL AND due IS NOT NULL
               AND has_time IS NOT NULL AND has_time IN (0,1)
               AND duration_days IS NOT NULL AND duration_days BETWEEN 1 AND 365
               AND skip_non_working_days IS NOT NULL AND skip_non_working_days IN (0,1)
               AND end_as_ddl IS NOT NULL AND end_as_ddl IN (0,1))
           OR (time_version=2 AND due IS NULL AND has_time IS NULL AND duration_days IS NULL
               AND skip_non_working_days IS NULL AND end_as_ddl IS NULL AND event_type!='ddl'
               AND tz_rules IS NOT NULL AND length(tz_rules)>0
               AND timing_json IS NOT NULL AND length(CAST(timing_json AS BLOB))<=16384
               AND json_valid(timing_json) AND json_type(timing_json)='object'
               AND json_type(timing_json,'$.blocks') IS NULL)))"""


def statements():
    for sql in v1.statements():
        yield _events() if sql.startswith('CREATE TABLE events ') else sql
    yield """CREATE TABLE time_blocks(
        calendar_id TEXT NOT NULL, event_id TEXT NOT NULL, time_version INTEGER NOT NULL CHECK(time_version=2),
        block_id TEXT NOT NULL CHECK(length(trim(block_id)) BETWEEN 1 AND 128),
        ordinal INTEGER NOT NULL CHECK(ordinal>=0),
        start_utc INTEGER NOT NULL, end_utc INTEGER NOT NULL CHECK(end_utc>start_utc),
        start_wall TEXT NOT NULL CHECK(json_valid(start_wall) AND length(CAST(start_wall AS BLOB))<=1024),
        end_wall TEXT NOT NULL CHECK(json_valid(end_wall) AND length(CAST(end_wall AS BLOB))<=1024),
        availability TEXT NOT NULL CHECK(availability IN
            ('busy','free','tentative','out_of_office','working_elsewhere','unknown')),
        PRIMARY KEY(calendar_id,event_id,block_id), UNIQUE(calendar_id,event_id,ordinal),
        FOREIGN KEY(calendar_id,event_id,time_version) REFERENCES events(calendar_id,id,time_version)) STRICT"""
    yield 'CREATE INDEX block_range_idx ON time_blocks(calendar_id,start_utc,end_utc)'
    yield """CREATE INDEX anchor_idx ON events(calendar_id,coalesce(
        json_extract(timing_json,'$.anchor.startDate'),json_extract(timing_json,'$.anchor.date'),
        substr(json_extract(timing_json,'$.anchor.at.local'),1,10))) WHERE time_version=2"""
    yield """CREATE INDEX fixed_deadline_idx ON events(calendar_id,coalesce(
        json_extract(timing_json,'$.deadline.date'),substr(json_extract(timing_json,'$.deadline.local'),1,10)))
        WHERE time_version=2"""
    # Reserve identity and original occurrence separately from the moved projection.
    # Rule/patch codecs are not enabled by the converter.
    yield """CREATE TABLE time_series(
        calendar_id TEXT NOT NULL, series_id TEXT NOT NULL CHECK(length(trim(series_id))>0),
        event_id TEXT NOT NULL, time_version INTEGER NOT NULL CHECK(time_version=2),
        rule_version INTEGER NOT NULL CHECK(rule_version>0), rule_json TEXT NOT NULL
            CHECK(json_valid(rule_json) AND json_type(rule_json)='object'),
        PRIMARY KEY(calendar_id,series_id), UNIQUE(calendar_id,event_id),
        FOREIGN KEY(calendar_id,event_id,time_version) REFERENCES events(calendar_id,id,time_version)) STRICT"""
    yield """CREATE TABLE time_exceptions(
        calendar_id TEXT NOT NULL, series_id TEXT NOT NULL,
        occurrence_id TEXT NOT NULL CHECK(length(trim(occurrence_id))>0),
        original_key TEXT NOT NULL CHECK(length(trim(original_key))>0),
        cancelled INTEGER NOT NULL CHECK(cancelled IN (0,1)),
        patch_json TEXT, first_day TEXT, last_day TEXT,
        PRIMARY KEY(calendar_id,series_id,occurrence_id), UNIQUE(calendar_id,series_id,original_key),
        FOREIGN KEY(calendar_id,series_id) REFERENCES time_series(calendar_id,series_id),
        CHECK((cancelled=1 AND patch_json IS NULL AND first_day IS NULL AND last_day IS NULL)
           OR (cancelled=0 AND patch_json IS NOT NULL AND json_valid(patch_json)
               AND json_type(patch_json)='object' AND first_day IS NOT NULL AND last_day IS NOT NULL
               AND first_day<=last_day))) STRICT"""
    yield 'CREATE INDEX exception_range_idx ON time_exceptions(calendar_id,first_day,last_day)'
    yield """CREATE TABLE conversion_proof(
        version INTEGER PRIMARY KEY CHECK(version=2), mapping TEXT NOT NULL, tz_rules TEXT NOT NULL,
        calendar_id TEXT NOT NULL REFERENCES calendars(id), source_revision INTEGER NOT NULL,
        source_epoch TEXT NOT NULL, source_digest TEXT NOT NULL, snapshot_seal TEXT NOT NULL) STRICT"""


@lru_cache(maxsize=2)
def layout(version):
    if version not in (1, VERSION):
        raise LifecycleError('unsupported_schema')
    db = sqlite3.connect(':memory:')
    try:
        for sql in (v1.statements() if version == 1 else statements()):
            db.execute(sql)
        return objects(db)
    finally:
        db.close()


def objects(db):
    return tuple(tuple(row) for row in db.execute(
        'SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name'))


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise TimeContractError('duplicate_field')
    return obj


def read_timing(header, rules, rows, *, is_workday=None):
    """Rows in ordinal order. Never accept indexed instants as independent edits."""
    if rules != TZ_RULES:
        raise TimeContractError('timezone_data_version')
    try:
        value = json.loads(header, object_pairs_hook=_unique)
        if type(value) is not dict or 'blocks' in value:
            raise TimeContractError('invalid_fields')
        blocks = []
        instants = []
        for ordinal, key, start, end, availability, utc_start, utc_end in rows:
            if ordinal != len(blocks):
                raise TimeContractError('invalid_order')
            blocks.append(dict(blockId=key, start=json.loads(start, object_pairs_hook=_unique),
                               end=json.loads(end, object_pairs_hook=_unique), availability=availability))
            instants.append((utc_start, utc_end))
        timing = decode_timing(dict(value, blocks=blocks), is_workday=is_workday)
    except (json.JSONDecodeError, RecursionError, TypeError):
        raise TimeContractError('invalid_timing_json') from None
    for b, pair in zip(timing.blocks, instants):
        if (b.start.instant.timestamp(), b.end.instant.timestamp()) != pair:
            raise TimeContractError('instant_mismatch')
    return timing
