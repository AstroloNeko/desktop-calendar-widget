"""Schema 2 event transactions. Not a replacement for Store's v1 document loader.

The caller owns the isolated lease and passes a trusted epoch and caller scope.
No activation, file creation, model call or external authorization happens here.
"""
from contextlib import contextmanager, closing
from copy import deepcopy
from dataclasses import asdict, dataclass
import hashlib
import os
import sqlite3
from threading import RLock
import uuid

from calendar_core import DATA_DIR, EventCategory, MutationUncertainError, RoutineItem
from . import sqlite_schema_v2 as schema
from .calendar_repository import RepositoryCommit, RepositoryConflictError, SnapshotToken
from .sqlite_calendar_repository import SqliteCalendarRepository, encoded
from .sqlite_calendar_schema import APPLICATION_ID
from .time_conversion import _check_layout, _lease
from .time_records import Aggregate, Context, Stored, require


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


def _hash(value):
    return hashlib.sha256(encoded(value).encode()).hexdigest()


def _match(ok, reason):
    if not ok:
        raise RepositoryConflictError(reason)


class TimeRepository:
    """Open a disposable copy or bind a verified ACTIVE generation, never staging."""
    @classmethod
    def open_active(cls, manager, lease, *, caller):
        state = manager._read()
        from .time_activation import active_path
        active_path(manager,lease,state)
        return cls(manager,lease,epoch=state['epoch'],caller=caller,_authority=state)

    def __init__(self, manager, lease, *, epoch, caller, _authority=None):
        require(type(epoch) is str and epoch.strip() and type(caller) is str and caller.strip())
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
        with self._transaction() as db:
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
    def _transaction(self, write=False):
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
                # Until TE-3 supplies rule validation, never omit or overwrite a series.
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
        with self._transaction() as db:
            return self._token(db)

    def read_calendar_snapshot(self):
        with self._transaction() as db:
            raw = SqliteCalendarRepository._document(None,db,public_settings=True,include_events=False)
            result = dict(revision=self._token(db),events=[s.value for s in Context(db).read().values()],
                          date_states=raw['date_states'])
            for table,model in (('routines',RoutineItem),('categories',EventCategory)):
                result[table] = [model.from_dict(row) for row in raw[table]]
                require([asdict(item) for item in result[table]]==raw[table],'invalid_auxiliary_rows')
            return result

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

    def apply_changes(self, changes, *, expected_revision, operation_id, convert_ids=()):
        """Full target values keyed by event ID. A None target explicitly deletes that ID."""
        require(type(changes) is dict and changes and all(type(k) is str and k.strip() for k in changes))
        require(all(v is None or type(v) is Aggregate for v in changes.values()))
        require(type(convert_ids) in (list,tuple) and len(set(convert_ids))==len(convert_ids)
                and set(convert_ids)<=changes.keys())
        return self._execute('apply',operation_id,expected_revision,deepcopy(changes),sorted(convert_ids))

    def undo(self, *, expected_revision, operation_id, expected_operation):
        return self._execute('undo',operation_id,expected_revision,None,expected_operation)

    def redo(self, *, expected_revision, operation_id, expected_operation):
        return self._execute('redo',operation_id,expected_revision,None,expected_operation)

    def _prepare(self, db, ctx, action, changes, target, generation):
        if action!='apply':
            stack = self._undo if action=='undo' else self._redo
            _match(self._head==generation and stack and stack[-1].operation==target,'history_conflict')
            command = stack[-1]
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

    def _execute(self, action, op, token, changes, target):
        require(type(op) is str and op.strip() and len(op)<=200,'invalid_operation')
        if action!='apply':
            require(type(target) is str and target.strip(),'invalid_history_target')
        _match(type(token) is TimeRevision and type(token.generation) is int
               and token==self._revision(token.generation),'wrong_session')
        request = None if changes is None else {k:asdict(v) if v else None for k,v in changes.items()}
        intent = _hash([self._scope,self._calendar,action,token.generation,target,request])
        with self._transaction(write=True) as db:
            actual = self._token(db)
            previous = self._proof(db,op)
            if previous:
                _match(previous['operation_type']==self._scope+action and previous['request_hash']==intent,
                       'operation_conflict')
                historical = self._revision(previous['committed_revision'])
                return RepositoryCommit(bool(previous['changed']),historical,op,True)
            _match(actual==token,'stale_revision')
            ctx = Context(db)
            before,after = self._prepare(db,ctx,action,changes,target,actual.generation)
            generation = actual.generation + int(bool(after))
            for key,item in after.items():
                ctx.write(self._calendar,key,before[key],item,generation)
            if after:
                ctx.write_rules(self._calendar,after)
                check = Context(db)
                for key,item in after.items():
                    _match(check.read(key).get(key)==item,'aggregate_mismatch')
                db.execute('UPDATE calendars SET revision=? WHERE id=?',(generation,self._calendar))
            db.execute('''INSERT INTO operation_receipts(operation_id,request_hash,committed_revision,
                       changed,operation_type,affected_ids) VALUES(?,?,?,?,?,?)''',
                       (op,intent,generation,int(bool(after)),self._scope+action,encoded(dict(events=sorted(after)))))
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
            if after:
                if self._head!=actual.generation:
                    self._undo.clear()
                    self._redo.clear()
                if action=='apply':
                    self._undo.append(_Command(op,before,after))
                    del self._undo[:-100]
                    self._redo.clear()
                elif action=='undo':
                    self._redo.append(self._undo.pop())
                else:
                    self._undo.append(self._redo.pop())
                self._head = generation
            return RepositoryCommit(bool(after),self._revision(generation),op)
