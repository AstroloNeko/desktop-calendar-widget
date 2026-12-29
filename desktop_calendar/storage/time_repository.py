"""Schema 2 event transactions. Not a replacement for Store's v1 document loader.

The caller owns the profile lease and passes a trusted epoch and caller scope.
Maintenance uses the same lease and retires the owner before replacement.
"""
from contextlib import contextmanager, closing
from copy import deepcopy
from dataclasses import asdict, dataclass, replace
import hashlib
import json
import os
import sqlite3
from threading import RLock
import uuid

from calendar_core import DATA_DIR, EventCategory, MutationUncertainError, RoutineItem
from . import sqlite_schema_v2 as schema
from .calendar_repository import RepositoryCommit, RepositoryConflictError, SnapshotToken
from .sqlite_calendar_repository import SqliteCalendarRepository, encoded
from .sqlite_calendar_schema import APPLICATION_ID, preference_scope
from .. import quick_memos
from .time_conversion import _check_layout, _lease
from .time_records import Aggregate, Context, Stored, require, unique

DISPLAY_KEYS = frozenset(('theme','appearance_mode','compact_density','agenda_open','show_holidays',
                          'material','opacity','window_mode','global_pinned','keyboard_hotkeys',
                          'assistant_hotkey','global_view_hotkey'))
LAYOUT_KEYS = frozenset(('web_sidebar_width','web_sidebar_open','web_global_view','global_display_mode',
                         'web_window_geometry','weather_v1'))
# Pre-Electron geometry can be read, never written through the new service.
LEGACY_GEOMETRY = frozenset(('compact_geometry','global_geometry'))


@dataclass(frozen=True)
class TimeRevision(SnapshotToken):
    # SnapshotToken.session remains the calendar ID. Bind each preview to this opening.
    epoch: str
    handle: str


@dataclass(frozen=True)
class _Command:
    operation: str
    before: dict
    after: dict


@dataclass(frozen=True)
class _RoutineCommand:
    operation: str
    before: dict | None
    after: dict


def _hash(value):
    return hashlib.sha256(encoded(value).encode()).hexdigest()


def _match(ok, reason):
    if not ok:
        raise RepositoryConflictError(reason)


class TimeRepository:
    """Open a disposable copy or bind a verified ACTIVE generation, never staging."""
    @classmethod
    def open_active(cls, manager, lease, *, caller, series_reader=False):
        state = manager._read()
        from .time_activation import active_path
        active_path(manager,lease,state)
        return cls(manager,lease,epoch=state['epoch'],caller=caller,_authority=state,
                   series_reader=series_reader)

    def __init__(self, manager, lease, *, epoch, caller, _authority=None, series_reader=False):
        self._series_reader = series_reader
        self.calendar_zone = None
        require(type(epoch) is str and epoch.strip() and type(caller) is str and caller.strip())
        # A scratch repository may never target a real profile. For an active
        # database active_path below validates admission, lease and file identity.
        if _authority is None:
            require(not manager.existing_only and not manager.root.is_relative_to(DATA_DIR.resolve()),
                    'isolated_copy_required')
        self._manager, self._lease = manager, lease
        self._authority = _authority
        self._path = manager.root/'repository-v2.sqlite3'
        if _authority is not None:
            from .time_activation import active_path
            self._path = active_path(manager,lease,_authority)
            require(_authority['epoch']==epoch,'invalid_epoch')
        self._file = self._path.lstat()
        self._lock = RLock()
        self._closed = self._uncertain = False
        self._undo, self._redo = [], []
        self._scope = 'time2/'+_hash([epoch,caller])+'/'
        self._epoch = epoch
        self._session = uuid.uuid4().hex
        with self._transaction(range_read=True) as db:
            db.row_factory = None
            _check_layout(db,schema.VERSION)
            self._cookie = db.execute('PRAGMA schema_version').fetchone()[0]
            calendars = db.execute('SELECT id,revision FROM calendars').fetchall()
            require(len(calendars)==1,'invalid_calendar')
            self._calendar, generation = calendars[0]
            proof = db.execute('SELECT source_epoch,calendar_id,source_revision,mapping,tz_rules FROM conversion_proof').fetchall()
            require(len(proof)==1 and proof[0][0]!=epoch and proof[0][1]==self._calendar
                    and proof[0][2]<=generation and proof[0][3:]==(schema.MAPPING,schema.TZ_RULES),
                    'invalid_conversion_proof')
            self._head = generation
            if _authority is not None:
                anchor = _authority['identity']
                require(anchor == dict(schema=2,calendar_id=self._calendar,revision=proof[0][2])
                        and proof[0][0] == _authority['source_epoch']
                        and db.execute('SELECT * FROM conversion_proof').fetchone()[6:] ==
                        (_authority['source_hash'],_authority['proof_seal'] if 'restore_hash' in _authority
                         else _authority['upgrade_snapshot'].rsplit('-',1)[1]),
                        'invalid_conversion_proof')
            db.row_factory = sqlite3.Row
            Context(db).read()

    @property
    def profile_root(self):
        require(self._authority is not None, 'active_profile_required')
        return self._manager.root

    def _guard(self):
        if self._closed:
            raise RuntimeError('closed_repository')
        _lease(self._manager,self._lease)
        if self._authority is None:
            require(self._manager._read()['state']=='NOT_STARTED','isolated_copy_required')
        else:
            from .time_activation import active_path
            active_path(self._manager,self._lease,self._authority)
        stat = self._path.lstat()
        require(self._path.resolve()==self._path and stat.st_nlink==1
                and os.path.samestat(self._file,stat),'database_replaced')

    @contextmanager
    def _transaction(self, write=False, *, range_read=False):
        with self._lock:
            self._guard()
            if write and self._uncertain:
                raise MutationUncertainError('receipt_review_required')
            mode = 'rw' if write else 'ro'
            with closing(sqlite3.connect(self._path.as_uri()+'?mode='+mode,uri=True,
                                         isolation_level=None,timeout=0.25)) as db:
                db.row_factory = sqlite3.Row
                db.execute('PRAGMA foreign_keys=ON')
                db.execute('PRAGMA trusted_schema=OFF')
                if write:
                    db.execute('PRAGMA synchronous=FULL')
                db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
                self._guard()
                if hasattr(self,'_cookie'):
                    require(db.execute('PRAGMA application_id').fetchone()[0]==APPLICATION_ID
                            and db.execute('PRAGMA user_version').fetchone()[0]==schema.VERSION
                            and db.execute('PRAGMA schema_version').fetchone()[0]==self._cookie,
                            'schema_changed')
                # Series may only be read as a complete range snapshot. Keep the
                # write barrier until history and backups can round-trip them.
                if write or not (range_read and self._series_reader):
                    require(not db.execute('SELECT 1 FROM time_series LIMIT 1').fetchone()
                            and not db.execute('SELECT 1 FROM time_exceptions LIMIT 1').fetchone(),
                            'series_codec_required')
                yield db

    def _token(self, db):
        rows = db.execute('SELECT id,revision FROM calendars').fetchall()
        require(len(rows)==1 and rows[0][0]==self._calendar and type(rows[0][1]) is int,
                'invalid_calendar')
        return self._revision(rows[0][1])

    def _revision(self, generation):
        return TimeRevision(self._calendar,generation,self._epoch,self._session)

    def revision(self):
        with self._transaction(range_read=True) as db:
            return self._token(db)

    def _memo_document(self, db):
        self._token(db)
        row = db.execute('SELECT value_json FROM preferences WHERE calendar_id=? AND key=?',
                         (self._calendar, quick_memos.KEY)).fetchone()
        return quick_memos.decode(row[0] if row else None)

    def read_memos(self):
        with self._transaction(range_read=True) as db:
            return self._memo_document(db)

    def export_backup(self, destination):
        from .calendar_sqlite_backup import create_sqlite_backup
        with self._transaction() as db:
            self._token(db)
            require(self._authority is not None and not self._uncertain, 'storage_review_required')
            require(destination.is_absolute() and destination.resolve() == destination
                    and not destination.is_relative_to(self._manager.root), 'invalid_backup_path')
            create_sqlite_backup(self._path, destination, time_schema=True)

    def review_replacement(self, action, source):
        from .time_backup import review_replacement
        with self._transaction() as db:
            require(self._authority is not None and not self._uncertain, 'storage_review_required')
            if action == 'import':
                tables = ('events', 'categories', 'routines', 'date_states', 'reminder_delivery_state')
                require(not any(db.execute('SELECT 1 FROM '+table+' LIMIT 1').fetchone()
                                for table in tables) and not self._memo_document(db)['items'],
                        'empty_calendar_required')
            return review_replacement(action, source, self._path, self._token(db))

    def replace_reviewed(self, review):
        """After producers and executor stop, keep the directory lease through recovery."""
        from .time_backup import restore_locked, time_source
        with self._lock:
            with self._transaction() as db:
                require(self._authority is not None and not self._uncertain
                        and self._token(db) == review.revision, 'profile_changed_since_review')
                review.check(review.path, self._path)
            self.close()
            active = restore_locked(self._manager, self._lease, review.path, review.source.sha256, review=review)
            time_source(self._manager, active)  # Verify the published authority before acknowledging.

    def commit_memo(self, method, params):
        from .time_backup import validate_contents
        with self._transaction(write=True) as db:
            if params['session'] != self._session or params['epoch'] != self._epoch:
                raise quick_memos.MemoError('memo_stale_session')
            doc = self._memo_document(db)
            rec, replayed = quick_memos.apply(doc, method, params)
            if not replayed:
                data = encoded(doc)
                reserve = (quick_memos.HISTORY - len(doc['recent_operations'])) * 256
                if len(data.encode('utf8')) + reserve > quick_memos.MAX_BYTES:
                    raise quick_memos.MemoError('memo_limit')
                db.execute('INSERT INTO preferences VALUES(?,?,?,?) ON CONFLICT(calendar_id,key) '
                           'DO UPDATE SET value_json=excluded.value_json',
                           (self._calendar, preference_scope(quick_memos.KEY), quick_memos.KEY, data))
                validate_contents(db)
                require(self._memo_document(db) == doc, 'memo_invalid_document')
                self._guard()
                try:
                    self._commit(db)
                except Exception as exc:
                    if db.in_transaction:
                        raise
                    self._uncertain = True
                    try:
                        doc = self.read_memos()
                    except Exception as error:
                        raise quick_memos.MemoError('execution_uncertain') from error
                    if rec not in doc['recent_operations']:
                        raise quick_memos.MemoError('execution_uncertain') from exc
                    self._uncertain = False
            return dict(id=rec['id'], committedRevision=rec['revision'],
                        revision=doc['revision'], replayed=replayed)

    def read_calendar_snapshot(self, *, scheduling=False):
        with self._transaction(range_read=scheduling) as db:
            raw = SqliteCalendarRepository._document(None,db,public_settings=True,include_events=False)
            ctx = Context(db)
            records = ctx.read()
            result = dict(revision=self._token(db),events=[s.value for s in records.values()],
                          date_states=raw['date_states'])
            if scheduling:
                from .time_series import read_series
                result['series'] = read_series(ctx, records)
                prefs = {k:v for k,v in raw['settings'].items() if k in DISPLAY_KEYS | LAYOUT_KEYS | LEGACY_GEOMETRY}
                result.update(config=ctx.config, ledger=self._ledger(db), notified=set(raw['notified']),
                              preferences=prefs)
            for table,model in (('routines',RoutineItem),('categories',EventCategory)):
                result[table] = [model.from_dict(row) for row in raw[table]]
                require([asdict(item) for item in result[table]]==raw[table],'invalid_auxiliary_rows')
            return result

    def read_time_changes(self, keys, revision):
        """After a local event-only commit, re-read the exact committed rows."""
        with self._transaction() as db:
            _match(self._token(db)==revision, 'stale_revision')
            ctx = Context(db)
            updated = {}
            for key in keys:
                record = ctx.read(key).get(key)
                if record:
                    updated[key] = record.value
            return updated, ctx.config, self._ledger(db)

    @staticmethod
    def _ledger(db):
        row = db.execute("SELECT value_json FROM preferences WHERE key='native_reminder_state'").fetchone()
        ledger = json.loads(row[0], object_pairs_hook=unique) if row else {'version':1}
        require(type(ledger) is dict and type(ledger.get('version',1)) is int and
                ledger.get('version',1)==1 and all(type(ledger.get(k,{})) is dict
                for k in ('deliveries','snoozes','batches','handled','timeSnoozes')), 'delivery_review_required')
        from ..reminders.reminder_rules import valid_trigger_links
        require(valid_trigger_links(ledger.get('legacyTriggers', {})), 'delivery_review_required')
        return ledger

    def _write_ledger(self, db, state):
        db.execute("INSERT INTO preferences VALUES(?, 'reminder', 'native_reminder_state', ?) "
                   "ON CONFLICT(calendar_id,key) DO UPDATE SET value_json=excluded.value_json",
                   (self._calendar,encoded(state)))
        _match(self._ledger(db)==state, 'delivery_changed')

    def _link_reminders(self, db, ctx, before, after, target, reminder_edit):
        from datetime import datetime, timezone
        from ..reminders.time_plans import conversion_identity, protect_rule_edit
        from ..time_projection import DayPolicy
        state = self._ledger(db)
        policy = DayPolicy(dict(db.execute('SELECT day,state FROM date_states')))
        for key in target:
            old = before[key].value
            require(not old.fields['snooze_until'] and key not in state.get('snoozes', {}),
                    'snooze_review_required')
            if (after[key].value.rule or {}).get('mode') != 'zoned':
                continue
            if reminder_edit:
                from calendar_core import Event
                from ..reminders.reminder_rules import effective_mode
                if effective_mode(Event.from_dict(old.fields.copy()),old.rule)=='disabled':
                    # A disabled v1 rule has no trigger to associate.
                    continue
            instant, pair = conversion_identity(old, policy, ctx.config, self.calendar_zone)
            # Claims are durable facts outside reversible event history. Never
            # discard or overwrite a competing identity on a new history branch.
            times = state.setdefault('legacyTriggers', {}).setdefault(key, {})
            require(times.setdefault(instant, pair)==pair, 'reminder_review_required')
        if reminder_edit:
            for key, record in after.items():
                protect_rule_edit(before[key].value if before[key] else None,record.value,policy,
                                  ctx.config,state,self.calendar_zone,datetime.now(timezone.utc))
        if state != self._ledger(db):
            self._write_ledger(db, state)

    def record_briefs(self, batches, *, expected_revision, expected_ledger):
        """Merge only brief batches. An event claim may not advance the calendar revision."""
        with self._transaction(write=True) as db:
            _match(self._token(db)==expected_revision, 'stale_revision')
            state = self._ledger(db)
            _match(state==expected_ledger, 'delivery_changed')
            current = state.setdefault('batches', {})
            for key, batch in batches.items():
                _match(batch['kind']=='brief' and current.get(key,batch)['kind']=='brief', 'wrong_batch')
                current[key] = deepcopy(batch)
            self._write_ledger(db,state)
            self._guard()
            db.commit()
            return state

    def update_snooze(self, trigger, minutes, now, *, expected_revision, expected_ledger):
        """Compare the live plan and its delivery proof inside the ledger transaction."""
        from ..reminders.time_actions import stage_snooze
        from ..time_projection import DayPolicy, decode_item
        from ..reminders.time_plans import plan
        with self._transaction(write=True) as db:
            _match(self._token(db)==expected_revision, 'stale_revision')
            state = self._ledger(db)
            _match(state==expected_ledger, 'delivery_changed')
            ctx = Context(db)
            stored = ctx.read(trigger.event_id).get(trigger.event_id)
            _match(stored is not None, 'stale_plan')
            doc = SqliteCalendarRepository._document(None,db,public_settings=True,include_events=False)
            policy = DayPolicy(doc['date_states'])
            snap = dict(config=ctx.config, ledger=state, notified=set(doc['notified']))
            current = plan(*decode_item(stored.value, policy), policy, snap, self.calendar_zone)
            _match(current == trigger, 'stale_plan')
            stage_snooze(state, current, minutes, now)
            self._write_ledger(db, state)
            self._guard()
            db.commit()
            return state

    def current_notice_members(self, members, observed, *, expected_revision):
        """An edit and its undo advance the row revision even if the content is identical."""
        _match(0 < len(members) <= 500 and type(observed) is int
               and 0 <= observed <= expected_revision.generation, 'invalid_grant')
        with self._transaction() as db:
            _match(self._token(db) == expected_revision, 'stale_revision')
            keys = [key for key, _ in members]
            marks = ','.join('?' for _ in keys)
            return {row[0] for row in db.execute(
                f'SELECT id FROM events WHERE calendar_id=? AND revision<=? AND id IN ({marks})',
                (self._calendar, observed, *keys))}

    def change_instances(self, triggers, action, now, until, operation, *, expected_revision, expected_ledger):
        """Atomically verify the original decisions, update plans and record their receipt."""
        from ..reminders.time_actions import stage_instances
        from ..time_projection import DayPolicy, decode_item
        from ..reminders.time_plans import plan
        keys = {t.event_id for t in triggers}
        _match(operation and 0 < len(keys) == len(triggers) <= 500, 'invalid_targets')
        with self._transaction(write=True) as db:
            _match(self._token(db) == expected_revision, 'stale_revision')
            state = self._ledger(db)
            _match(state == expected_ledger, 'delivery_changed')
            ctx = Context(db)
            doc = SqliteCalendarRepository._document(None, db, public_settings=True, include_events=False)
            policy = DayPolicy(doc['date_states'])
            snap = dict(config=ctx.config, ledger=state, notified=set(doc['notified']))
            for trigger in triggers:
                stored = ctx.read(trigger.event_id).get(trigger.event_id)
                _match(stored is not None, 'stale_plan')
                current = plan(*decode_item(stored.value, policy), policy, snap, self.calendar_zone)
                _match(current == trigger, 'stale_plan')
            stage_instances(state, triggers, action, now, until, operation)
            self._write_ledger(db, state)
            self._guard()
            db.commit()
            return state

    def record_qq_events(self, batches, *, cutover, expected_revision, expected_ledger):
        """QQ-only claims share the ledger but never replace a Windows receipt."""
        from ..reminders.notification_model import batch_identity
        with self._transaction(write=True) as db:
            _match(self._token(db)==expected_revision, 'stale_revision')
            state = self._ledger(db)
            _match(state==expected_ledger, 'delivery_changed')
            current = state.setdefault('batches', {})
            for key, batch in batches.items():
                old = current.get(key)
                _match(batch['kind'] in ('ddl','event') and batch.get('timeQQ') is True
                       and batch['members'] and key == batch_identity(batch['kind'], batch['members']),
                       'wrong_batch')
                if old is None:
                    _match(set(batch['channels']) == {'qq'} and all(
                        k not in state.get('deliveries', {}) for _,k in batch['members']), 'wrong_batch')
                else:
                    _match('qq' in old['channels'] and dict(old,timeQQ=True,
                           channels=dict(old['channels'],qq=batch['channels']['qq'])) == batch, 'wrong_batch')
                current[key] = deepcopy(batch)
            if cutover:
                state['qq_cutover'] = dict(cutover)
            self._write_ledger(db,state)
            self._guard()
            db.commit()
            return state

    def record_trigger(self, trigger, at, *, expected_revision, expected_ledger, attempt, outcome=None):
        """Durably claim as unknown before handing off. Never retry an uncertain send."""
        from datetime import datetime
        from ..reminders.time_retry import next_attempt
        key = trigger.key
        with self._transaction(write=True) as db:
            _match(self._token(db)==expected_revision, 'stale_revision')
            state = self._ledger(db)
            _match(state==expected_ledger, 'delivery_changed')
            entries = state.setdefault('deliveries', {})
            proof = dict(status='unknown', at=at, attempts=attempt)
            if outcome is not None:
                current = entries[key] if attempt == 1 else entries[key]['windowsRetries'][-1]
                _match(current==proof and outcome in ('accepted','failed'), 'delivery_changed')
                current['status'] = outcome
            else:
                _match(type(attempt) is int and attempt > 0 and
                       next_attempt(state,trigger,datetime.fromisoformat(at),self.calendar_zone)==attempt,
                       'already_claimed')
                if attempt == 1:
                    entries[key] = proof
                else:
                    entries[key].setdefault('windowsRetries', []).append(proof)
            self._write_ledger(db, state)
            self._guard()
            db.commit()
            return state

    def list_events(self):
        with self._transaction() as db:
            return [s.value for s in Context(db).read().values()]

    def get_event(self, key):
        require(type(key) is str and key.strip())
        with self._transaction() as db:
            item = Context(db).read(key).get(key)
            return item.value if item else None

    def _proof(self, db, operation):
        row = db.execute('SELECT * FROM operation_receipts WHERE operation_id=?',(operation,)).fetchone()
        return dict(row) if row else None

    def receipt(self, operation):
        with self._transaction() as db:
            row = self._proof(db,operation)
            if row and row['operation_type'].startswith(self._scope):
                return row
            return None

    def close(self):
        with self._lock:
            self._closed = True
            self._undo.clear()
            self._redo.clear()

    def apply_changes(self, changes, *, expected_revision, operation_id, convert_ids=(), reminder_edit=False):
        """Full target values keyed by event ID. A None target explicitly deletes that ID."""
        require(type(changes) is dict and changes and all(type(k) is str and k.strip() for k in changes))
        require(all(v is None or type(v) is Aggregate for v in changes.values()))
        require(type(convert_ids) in (list,tuple) and len(set(convert_ids))==len(convert_ids)
                and set(convert_ids)<=changes.keys())
        require(type(reminder_edit) is bool and (not reminder_edit or len(changes)==1 and
                all(v and v.timing and v.rule for v in changes.values())), 'invalid_reminder_mode')
        return self._execute('apply',operation_id,expected_revision,deepcopy(changes),sorted(convert_ids),
                             reminder_edit=reminder_edit)

    def set_day_status(self, start, end, status, *, expected_revision, operation_id):
        from calendar_core import DATE_STATUSES
        from ..time_contract import _day
        require(_day(start) <= _day(end) and status in DATE_STATUSES, 'invalid_date_status')
        return self._execute('day_status', operation_id, expected_revision, None, (start, end, status))

    def save_layout(self, values, *, expected_revision):
        # Private presentation state, independent of event history and editor cursors.
        with self._transaction(write=True) as db:
            _match(self._token(db)==expected_revision,'stale_revision')
            self._stage_settings(db,'layout',values)
            self._guard()
            db.commit()

    def save_settings(self, kind, values, *, expected_revision, operation_id, route=None):
        require(kind in ('appearance','reminders') and type(values) is dict and values,
                'invalid_settings')
        target = (kind, deepcopy(values))
        if route is not None:
            require(kind=='reminders' and route in ('verified','disable_only'), 'invalid_settings')
            target += (route,)
        return self._execute('settings',operation_id,expected_revision,None,target)

    def _stage_settings(self, db, kind, values, route=None):
        from .time_backup import validate_contents
        from ..reminders.reminder_rules import CONFIG_KEY
        from ..reminders.time_settings import prepare
        if kind=='reminders':
            records, document = validate_contents(db)
            ledger = self._ledger(db)
            config = prepare(Context(db).config,ledger,values,records,document,self.calendar_zone,route=route)
            if config is None:
                return False
            self._write_ledger(db,ledger)
            values = {CONFIG_KEY:config}
        else:
            require(values.keys() <= (DISPLAY_KEYS if kind=='appearance' else LAYOUT_KEYS),'invalid_settings')
        changed = False
        for key,value in values.items():
            row = db.execute('SELECT value_json FROM preferences WHERE calendar_id=? AND key=?',
                             (self._calendar,key)).fetchone()
            if row and row[0]==encoded(value):
                continue
            db.execute('INSERT INTO preferences VALUES(?,?,?,?) ON CONFLICT(calendar_id,key) '
                       'DO UPDATE SET value_json=excluded.value_json',
                       (self._calendar,preference_scope(key),key,encoded(value)))
            changed = True
        if changed:
            if kind=='reminders':
                validate_contents(db)
            for key,value in values.items():
                check = db.execute('SELECT value_json FROM preferences WHERE calendar_id=? AND key=?',
                                   (self._calendar,key)).fetchone()
                _match(check and check[0]==encoded(value),'settings_mismatch')
        return changed

    def save_routine(self, item, *, expected_revision, operation_id):
        return self._execute('routine',operation_id,expected_revision,None,asdict(item))

    def _stage_routine(self, db, generation, op, candidate, history, undo):
        rows = SqliteCalendarRepository._document(None,db,include_events=False)['routines']
        identifier = history.after['id'] if history else candidate['id']
        index = next((i for i,r in enumerate(rows) if r['id']==identifier),len(rows))
        current = rows[index] if index<len(rows) else None
        if history:
            expected, candidate = (history.after,history.before) if undo else (history.before,history.after)
            _match(current==expected,'routine_history_conflict')
        if candidate is None:
            _match(not current['habit_done'] and not current['completed_on'],'routine_has_completions')
            rows.pop(index)
        else:
            rows[index:index+1] = [candidate]
        changed, _ = self._stage_auxiliary(db,generation,'routines',rows)
        return changed, history or _RoutineCommand(op,current,candidate)

    def apply_auxiliary(self, table, items, *, expected_revision, operation_id):
        require(table in ('categories','routines'), 'invalid_auxiliary_table')
        rows = [asdict(item) for item in items]
        return self._execute('auxiliary', operation_id, expected_revision, None, (table, rows))

    def _stage_auxiliary(self, db, generation, table, rows):
        from .time_backup import validate_contents
        model = RoutineItem if table == 'routines' else EventCategory
        raw = SqliteCalendarRepository._document(None,db,include_events=False)
        previous = [model.from_dict(row.copy()) for row in raw[table]]
        items = [model.from_dict(row.copy()) for row in rows]
        require([asdict(x) for x in items] == rows and len({x.id for x in items}) == len(items),
                'invalid_auxiliary_rows')
        if items == previous:
            return False, []
        # Unlink removed categories before FK deletion. Update inherited colors
        # after the new palette is visible, retaining block identities and rules.
        ctx = Context(db)
        expected = ctx.read()
        updates = {}
        if table == 'categories':
            colors = {c.id:c.color for c in items}
            for key, stored in expected.items():
                fields = stored.value.fields
                cid = fields['category_id']
                if cid is None:
                    continue
                if cid not in colors:
                    fields = dict(fields, category_id=None, color_mode='override')
                elif fields['color_mode']=='inherit' and fields['color']!=colors[cid]:
                    fields = dict(fields, color=colors[cid])
                else:
                    continue
                new = replace(stored, value=replace(stored.value, fields=fields))
                updates[key] = new
                if cid not in colors:
                    ctx.write(self._calendar,key,stored,new,generation)
        SqliteCalendarRepository._sync_rows(db,table,previous,items,self._calendar,generation,preserve_order=True)
        check = Context(db)
        for key, new in updates.items():
            if new.value.fields['category_id'] is not None:
                check.write(self._calendar,key,expected[key],new,generation)
        raw[table] = rows
        records, auxiliary = validate_contents(db)
        _match(records == {**expected, **updates} and auxiliary == raw, 'auxiliary_mismatch')
        return True, sorted(updates)

    def _stage_days(self, db, start, end, status):
        from datetime import date, timedelta
        from ..time_projection import DayPolicy, decode_item
        from ..reminders.time_plans import plan
        from .time_backup import validate_contents
        first, last = date.fromisoformat(start), date.fromisoformat(end)
        days = dict(db.execute('SELECT day,state FROM date_states'))
        for offset in range((last-first).days+1):
            key = (first + timedelta(days=offset)).isoformat()
            if status == 'normal':
                days.pop(key, None)
            else:
                days[key] = status
        if not SqliteCalendarRepository._sync_pairs(None, db, 'date_states', 'day', 'state',
                                                    days, self._calendar):
            return False
        # Re-decode with the staged policy. A shifted deadline or a relative
        # reminder may fall into a DST gap or fold even for a valid date range.
        records, raw = validate_contents(db)
        _match(raw['date_states'] == days, 'date_status_mismatch')
        policy = DayPolicy(days)
        snapshot = dict(ledger=self._ledger(db), config=Context(db).config,
                        notified=set(raw['notified']))
        for record in records.values():
            item, legacy = decode_item(record.value, policy)
            if legacy is not None and legacy.skip_non_working_days:
                require(self.calendar_zone, 'missing_calendar_zone')
                plan(item, legacy, policy, snapshot, self.calendar_zone)
        return True

    def history_target(self, action, revision):
        require(action in ('undo','redo'),'invalid_history_action')
        with self._lock:
            stack = self._undo if action=='undo' else self._redo
            return stack[-1].operation if stack and self._head==revision.generation else None

    def undo(self, *, expected_revision, operation_id, expected_operation):
        return self._execute('undo',operation_id,expected_revision,None,expected_operation)

    def redo(self, *, expected_revision, operation_id, expected_operation):
        return self._execute('redo',operation_id,expected_revision,None,expected_operation)

    def _prepare(self, db, ctx, action, changes, target, command):
        if action!='apply':
            before, after = command.before,command.after
            if action=='undo':
                before, after = after,before
            for key,expected in before.items():
                _match(ctx.read(key).get(key)==expected,'aggregate_changed')
            return before,after
        before,after = {},{}
        next_order = None
        for key in sorted(changes):
            old = ctx.read(key).get(key)
            value = changes[key]
            if value is None:
                _match(old is not None and key not in target,'missing_event')
                new = None
            else:
                decoded = ctx.validate(key,value)
                if old:
                    require(old.value.timing is None or decoded is not None,'native_downgrade')
                    require(old.value.fields['created_at']==value.fields['created_at'],'changed_creation')
                converting = bool(old and old.value.timing is None and decoded is not None)
                require(converting==(key in target),'explicit_conversion_required')
                if decoded:
                    for raw,b in zip(value.timing['blocks'],decoded.blocks):
                        raw.pop('busy',None)
                        raw['availability'] = b.availability
                if old is None:
                    if next_order is None:
                        next_order = db.execute('SELECT coalesce(max(order_key),-1)+1 FROM events').fetchone()[0]
                    order = next_order
                    next_order += 1
                else:
                    order = old.order
                new = Stored(value,order)
            if old!=new:
                before[key],after[key] = old,new
        return before,after

    def _commit(self, db):
        db.commit()

    def _execute(self, action, op, token, changes, target, *, reminder_edit=False):
        require(type(op) is str and op.strip() and len(op)<=200,'invalid_operation')
        if action in ('undo','redo'):
            require(type(target) is str and target.strip(),'invalid_history_target')
        _match(type(token) is TimeRevision and type(token.generation) is int
               and token==self._revision(token.generation),'wrong_session')
        request = None if changes is None else {k:asdict(v) if v else None for k,v in changes.items()}
        intent = _hash([self._scope,self._calendar,action,token.generation,target,request]
                       + (['reminder_edit'] if reminder_edit else []))
        with self._transaction(write=True) as db:
            actual = self._token(db)
            previous = self._proof(db,op)
            if previous:
                _match(previous['operation_type']==self._scope+action and previous['request_hash']==intent,
                       'operation_conflict')
                historical = self._revision(previous['committed_revision'])
                return RepositoryCommit(bool(previous['changed']),historical,op,True)
            _match(actual==token,'stale_revision')
            history = None
            if action in ('undo','redo'):
                stack = self._undo if action=='undo' else self._redo
                _match(self._head==actual.generation and stack and stack[-1].operation==target,'history_conflict')
                history = stack[-1]
            if action == 'settings':
                changed = self._stage_settings(db,*target)
                affected = dict(events=[],table='preferences',kind=target[0])
            elif action == 'routine' or isinstance(history,_RoutineCommand):
                changed, command = self._stage_routine(db,actual.generation+1,op,target,history,action=='undo')
                affected = dict(events=[],table='routines',routines=[command.after['id']])
            elif action == 'auxiliary':
                changed, ids = self._stage_auxiliary(db,actual.generation+1,*target)
                affected = dict(events=ids, table=target[0])
            elif action == 'day_status':
                changed = self._stage_days(db, *target)
                affected = dict(events=[], dateRange=list(target[:2]))
            else:
                ctx = Context(db)
                before,after = self._prepare(db,ctx,action,changes,target,history)
                if action=='apply' and (target or reminder_edit):
                    self._link_reminders(db, ctx, before, after, target, reminder_edit)
                for key,item in after.items():
                    ctx.write(self._calendar,key,before[key],item,actual.generation+1)
                if after:
                    ctx.write_rules(self._calendar,after)
                    check = Context(db)
                    for key,item in after.items():
                        _match(check.read(key).get(key)==item,'aggregate_mismatch')
                changed = bool(after)
                affected = dict(events=sorted(after))
            generation = actual.generation + int(changed)
            if changed:
                db.execute('UPDATE calendars SET revision=? WHERE id=?',(generation,self._calendar))
            db.execute('''INSERT INTO operation_receipts(operation_id,request_hash,committed_revision,
                       changed,operation_type,affected_ids) VALUES(?,?,?,?,?,?)''',
                       (op,intent,generation,int(changed),self._scope+action,encoded(affected)))
            self._guard()
            try:
                self._commit(db)
            except BaseException:
                if db.in_transaction:
                    # Closing the connection rolls back; no history has been published.
                    raise
                self._uncertain = True
                try:
                    proof = self.receipt(op)
                    if not proof or proof['request_hash']!=intent or proof['committed_revision']!=generation:
                        raise MutationUncertainError('receipt_review_required')
                except Exception as exc:
                    raise MutationUncertainError('receipt_review_required') from exc
                self._uncertain = False
            if changed and action not in ('day_status','auxiliary'):
                if self._head!=actual.generation:
                    self._undo.clear()
                    self._redo.clear()
                if action in ('apply','routine'):
                    self._undo.append(command if action=='routine' else _Command(op,before,after))
                    del self._undo[:-100]
                    self._redo.clear()
                elif action=='settings':
                    pass  # Settings have no event history entry.
                elif action=='undo':
                    self._redo.append(self._undo.pop())
                else:
                    self._undo.append(self._redo.pop())
                self._head = generation
            return RepositoryCommit(changed,self._revision(generation),op)
