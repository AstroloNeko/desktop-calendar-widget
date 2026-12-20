"""TE-2A offline candidate only. Accepts no input paths or real profiles."""
from contextlib import closing
from datetime import date, datetime
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
GOLD = ROOT / 'tests/fixtures/time_v017.json'


def rows(db, table, fields='*'):
    return sorted(map(tuple, db.execute(f'SELECT {fields} FROM "{table}"')), key=repr)


def snapshot(db):
    tables = db.execute("SELECT name FROM sqlite_master WHERE type='table'")
    return {name: rows(db, name) for name, in tables}


def verify(db):
    assert [tuple(row) for row in db.execute('PRAGMA integrity_check')] == [('ok',)]
    assert not db.execute('PRAGMA foreign_key_check').fetchone()


def migrate(db, fault=None):
    """Only called on a private SQLite backup. Never executes on the source."""
    from desktop_calendar.storage.sqlite_calendar_schema import COLUMNS, APPLICATION_ID
    assert db.execute('PRAGMA application_id').fetchone()[0] == APPLICATION_ID
    assert db.execute('PRAGMA user_version').fetchone()[0] == 1
    cols = COLUMNS['events'].copy()
    # Retain v1 wall timestamps verbatim. Native timing never needs a placeholder.
    cols.update(due='TEXT', has_time='INTEGER', duration_days='INTEGER',
                skip_non_working_days='INTEGER', end_as_ddl='INTEGER')
    fields = ','.join(f'"{k}" {v}' for k, v in cols.items())
    old = ','.join(['calendar_id', *cols, 'order_key', 'revision'])

    def checkpoint(n):
        if fault == n:
            raise InterruptedError(n)

    db.execute('PRAGMA foreign_keys=ON')
    with db:
        db.execute('BEGIN IMMEDIATE')
        db.execute(f"""CREATE TABLE next_events(
            calendar_id TEXT NOT NULL REFERENCES calendars(id), {fields},
            order_key INTEGER NOT NULL, revision INTEGER NOT NULL,
            time_version INTEGER NOT NULL CHECK(time_version IN (1,2)), timing_json TEXT,
            PRIMARY KEY(calendar_id,id), UNIQUE(calendar_id,id,time_version),
            CHECK(length(trim(id))>0),
            FOREIGN KEY(calendar_id,category_id) REFERENCES categories(calendar_id,id)
                DEFERRABLE INITIALLY DEFERRED,
            CHECK((time_version=1 AND timing_json IS NULL AND due IS NOT NULL
                   AND has_time IS NOT NULL AND has_time IN (0,1)
                   AND duration_days IS NOT NULL AND duration_days BETWEEN 1 AND 365
                   AND skip_non_working_days IS NOT NULL AND skip_non_working_days IN (0,1)
                   AND end_as_ddl IS NOT NULL AND end_as_ddl IN (0,1))
               OR (time_version=2 AND due IS NULL AND has_time IS NULL AND duration_days IS NULL
                   AND skip_non_working_days IS NULL AND end_as_ddl IS NULL AND event_type!='ddl'
                   AND timing_json IS NOT NULL AND json_valid(timing_json)
                   AND json_type(timing_json)='object' AND json_type(timing_json,'$.blocks') IS NULL)))""")
        db.execute(f'INSERT INTO next_events({old},time_version) SELECT {old},1 FROM events')
        checkpoint(1)
        db.execute('DROP TABLE events')
        checkpoint(2)
        db.execute('ALTER TABLE next_events RENAME TO events')
        db.execute('CREATE INDEX event_due_idx ON events(calendar_id,due,id)')
        db.execute('CREATE INDEX event_category_idx ON events(calendar_id,category_id,done)')
        db.execute("""CREATE TABLE time_blocks(
            calendar_id TEXT NOT NULL, event_id TEXT NOT NULL, time_version INTEGER NOT NULL CHECK(time_version=2),
            block_id TEXT NOT NULL CHECK(length(trim(block_id))>0),
            ordinal INTEGER NOT NULL CHECK(ordinal>=0),
            start_utc INTEGER NOT NULL, end_utc INTEGER NOT NULL CHECK(end_utc>start_utc),
            start_wall TEXT NOT NULL CHECK(json_valid(start_wall)),
            end_wall TEXT NOT NULL CHECK(json_valid(end_wall)),
            availability TEXT NOT NULL CHECK(availability IN
                ('busy','free','tentative','out_of_office','working_elsewhere','unknown')),
            PRIMARY KEY(calendar_id,event_id,block_id), UNIQUE(calendar_id,event_id,ordinal),
            FOREIGN KEY(calendar_id,event_id,time_version) REFERENCES events(calendar_id,id,time_version))""")
        db.execute('CREATE INDEX block_range_idx ON time_blocks(calendar_id,start_utc,end_utc)')
        checkpoint(3)
        db.execute('INSERT INTO schema_migrations(version) VALUES(2)')
        db.execute('PRAGMA user_version=2')
        checkpoint(4)
        verify(db)
    return old


def observe(store, event, view, source):
    from desktop_calendar.reminders.reminder_engine import _plan_for_event, normalize_config
    row = view.rows[event.id]
    rule = {'minutes': 60} if event.has_time else {'mode': 'relative', 'days': 1}
    plan = _plan_for_event(store, event, normalize_config({}), rule, preview=True)
    return dict(source=source, dates=[str(day) for day in store.event_dates(event)],
                deadline=store.event_has_deadline(event),
                overdue=store.is_event_overdue(event, datetime(2026, 12, 19)),
                timeLabel=row['timeLabel'], progress={str(k): v for k,v in row['progress'].items()},
                done=row['done'], deadlineOffset=row['deadline'],
                reminder=None if plan is None else [plan.anchor, plan.when.isoformat(), plan.key])


def compare(db, path, expected):
    from calendar_core import Store
    from desktop_calendar.bridge_projection import CalendarProjection
    from desktop_calendar.storage.sqlite_calendar_repository import SqliteCalendarRepository

    class LegacyRead:
        # Expose only the inherited records to the old projection in this test.
        def __init__(self, store):
            pass

        def read_document(self):
            assert not db.execute('SELECT 1 FROM events WHERE time_version!=1').fetchone()
            return SqliteCalendarRepository._document(None, db, public_settings=True)

    db.row_factory = sqlite3.Row
    store = Store(path, repository_factory=LegacyRead)
    assert not store.load_error and {e.id for e in store.events} == set(expected) | {'extra'}
    view = CalendarProjection()
    view.query(store, date(2026,12,18), dict(seq=1, epoch='test', session='test',
                                           revision=dict(session='test', generation=1)))
    for event in store.events:
        if event.id == 'extra':
            assert event.category_id == 'lab' and not event.end_as_ddl
            assert store.event_has_deadline(event)
            assert store.event_ends_at(event) == datetime(2026,12,24,17,34,56)
            assert event.snooze_until == '2026-12-24T18:00'
            continue
        old = expected[event.id]
        actual = observe(store, event, view, old['source'])
        assert actual == old, (event.id, [k for k in old if actual[k] != old[k]])
    db.row_factory = None


def check_native(db):
    """Exercise the new branch on the throwaway candidate, then discard writes."""
    from desktop_calendar.time_contract import decode_timing
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('BEGIN')
    header = dict(contract=2, anchor=None, deadline=None, estimateMinutes=90)
    clock = lambda v: dict(local=v, zone='Asia/Shanghai')
    blocks = [dict(blockId='a', start=clock('2027-01-01T23:30'), end=clock('2027-01-02T00:30')),
              dict(blockId='b', start=clock('2027-01-02T15:00'), end=clock('2027-01-02T15:30'))]
    original = decode_timing(dict(header, blocks=blocks))
    db.execute("""INSERT INTO events(calendar_id,id,title,color,event_type,notes,done,
                  created_at,color_mode,order_key,revision,time_version,timing_json)
                  SELECT calendar_id,'native',title,color,'general',notes,done,created_at,
                  color_mode,99,revision,2,? FROM events WHERE id='work'""", (json.dumps(header),))
    insert = 'INSERT INTO time_blocks VALUES(?,?,2,?,?,?,?,?,?,?)'
    cid, = db.execute('SELECT id FROM calendars').fetchone()
    for i,b in enumerate(original.blocks):
        params = (cid,'native',b.block_id,i,int(b.start.instant.timestamp()),int(b.end.instant.timestamp()),
                  json.dumps(blocks[i]['start']),json.dumps(blocks[i]['end']),b.availability)
        db.execute(insert,params)
    saved = json.loads(db.execute("SELECT timing_json FROM events WHERE id='native' AND due IS NULL").fetchone()[0])
    saved['blocks'] = [dict(blockId=k,start=json.loads(a),end=json.loads(b),availability=state)
                       for k,a,b,state in db.execute('SELECT block_id,start_wall,end_wall,availability FROM time_blocks ORDER BY ordinal')]
    assert decode_timing(saved) == original
    for sql,args in [
        ("UPDATE events SET due='2026-01-01' WHERE id='native'",()),
        ("UPDATE events SET timing_json='{}' WHERE id='work'",()),
        ("UPDATE time_blocks SET end_utc=start_utc",()),
        ("UPDATE time_blocks SET event_id='work'",()),
        (insert, params)]:
        try:
            db.execute(sql,args)
        except sqlite3.IntegrityError:
            continue
        raise AssertionError(sql)
    verify(db)
    db.rollback()
    print('Native block-only two-block round trip and 5 invalid writes rejected OK')


def run(tmp):
    for name in ('APPDATA','LOCALAPPDATA','USERPROFILE','TEMP','TMP'):
        (tmp/name).mkdir()
        os.environ[name] = str(tmp/name)
    tempfile.tempdir = os.environ['TEMP']
    sys.path.insert(0, str(ROOT))
    from calendar_core import DATA_DIR, Store, Event, RoutineItem, EventCategory
    from desktop_calendar.storage.calendar_storage_lifecycle import StorageLifecycle, inspect_database, digest
    from desktop_calendar.storage.calendar_sqlite_backup import create_sqlite_backup, read_container
    from desktop_calendar.storage.upgrade_snapshot import create_snapshot, verify_snapshot
    from desktop_calendar import quick_memos

    assert DATA_DIR == tmp/'APPDATA/DesktopCalendar'
    manager = StorageLifecycle(DATA_DIR, existing_only=True)
    expected = json.loads(GOLD.read_text(encoding='utf8'))
    assert len(expected) == 10
    with manager.lease() as lease:
        state = manager._initialize_desktop()
        path, active = manager.update_source()
        assert active and path.resolve().is_relative_to(tmp)
        store = Store(path)
        try:
            events = [Event(id=k, title=k, created_at='2026-01-01T00:00:00', **v['source'])
                      for k,v in expected.items()]
            store._commit_fields(events=events, operation_id='te2-seed')
            store.set_date_status(date(2026,12,21), 'leave')
            store.set_date_status(date(2026,12,22), 'holiday')
            extra = Event('extra','legacy span','2026-12-18T17:34:56',event_type='ddl',
                          skip_non_working_days=True,duration_days=3,category_id='lab',
                          snooze_until='2026-12-24T18:00')
            store._commit_fields(events=events+[extra], categories=[EventCategory('lab','Lab')],
                                 routines=[RoutineItem('habit','Study', created_on='2026-12-01',
                                                       habit_done=['2026-12-12']),
                                           RoutineItem('todo','Read',kind='todo',created_on='2026-12-01')],
                                 notified={expected['last']['reminder'][2]})
            store.repository.commit_memo('memoCreate', dict(operation='a'*32, epoch=state['epoch'],
                                                           content='fixture', expectedRevision=0))
        finally:
            store.repository.close()
        identity = inspect_database(path, validate_memos=True)
        snap = create_snapshot(manager, lease, 'update')
        assert verify_snapshot(snap, manager.root)['storage']['epoch'] == state['epoch']
        archive = tmp/'regular.zip'
        create_sqlite_backup(path, archive)
        _, payload, kind = read_container(archive)
        assert kind == 'sqlite'
        restored = tmp/'format2.db'
        restored.write_bytes(payload)
        assert inspect_database(restored) == identity
        before = digest(path)
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as src:
            original = snapshot(src)
            with closing(sqlite3.connect(restored)) as check:
                assert snapshot(check) == original
            for name in ('operation_receipts','reminder_delivery_state','date_states','categories',
                         'preferences','habit_completions','routines'):
                assert original[name], name
            assert quick_memos.decode(next(v for _,_,k,v in original['preferences']
                                           if k==quick_memos.KEY))['revision'] == 1
            for fault in (1,2,3,4,None):
                dest = tmp/f'copy-{fault}.db'
                with closing(sqlite3.connect(dest)) as db:
                    src.backup(db)
                    try:
                        fields = migrate(db, fault)
                    except InterruptedError as exc:
                        assert exc.args == (fault,) and fault
                    else:
                        assert fault is None
                with closing(sqlite3.connect(dest)) as db:
                    verify(db)
                    if fault:
                        assert snapshot(db)==original and inspect_database(dest)==identity
                        continue
                    assert db.execute('PRAGMA user_version').fetchone()==(2,)
                    assert rows(db,'events',fields)==original['events']
                    for name in original.keys()-{'events','schema_migrations'}:
                        assert rows(db,name)==original[name], name
                    assert not rows(db,'time_blocks')
                    compare(db,dest,expected)
                    check_native(db)
                    from desktop_calendar.storage.calendar_storage_lifecycle import LifecycleError
                    try:
                        inspect_database(dest)
                    except LifecycleError as exc:
                        assert 'database_schema' in str(exc)
                    else:
                        raise AssertionError('v1 reader accepted v2')
                    print('10 golden rows, legacy columns, auxiliary tables, memo, receipt, reminder and 4 rollbacks OK')
            assert snapshot(src)==original
        assert digest(path)==before and inspect_database(path)==identity
        print('Source unchanged; full snapshot and Format 2 verified')


if __name__=='__main__':
    if not __debug__ or len(sys.argv)!=1:
        raise SystemExit('Run without arguments and without optimization')
    base=ROOT/'build/te2-a'
    base.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=base) as temp:
        run(Path(temp))
