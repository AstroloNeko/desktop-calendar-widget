"""Strict Schema 2 backup validation without loading a v1 Store."""
from contextlib import closing
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sqlite3

from desktop_calendar import quick_memos
from . import time_conversion as c, sqlite_schema_v2 as schema
from .calendar_repository import SnapshotToken
from .calendar_storage_lifecycle import digest, LifecycleError
from .time_activation import _sealed
from .time_records import Context
from .upgrade_snapshot import _exists


def validate_contents(db):
    """Validate the same transaction snapshot for auxiliary writes and backups."""
    records = Context(db).read()
    from .calendar_migration_validation import ValidationResult, _validate_document
    from .sqlite_calendar_repository import SqliteCalendarRepository
    auxiliary = SqliteCalendarRepository._document(None,db,include_events=False)
    validation = ValidationResult()
    _validate_document(dict(auxiliary,events=[]),validation)
    c._require(validation.valid,'time_auxiliary_invalid')
    for key,raw in db.execute('SELECT key,value_json FROM preferences'):
        if key==quick_memos.KEY:
            quick_memos.decode(raw)
        else:
            json.loads(raw)
    return records, auxiliary


def inspect_time(path, state=None):
    c._require(_exists(path) and path.stat().st_nlink==1,'time_backup_path')
    try:
        with closing(c._open(path)) as db:
            c._check_layout(db,2)
            (cid,rev), = db.execute('SELECT id,revision FROM calendars').fetchall()
            proof, = db.execute('SELECT * FROM conversion_proof').fetchall()
            c._require(proof[:4]==(2,schema.MAPPING,schema.TZ_RULES,cid) and 0<=proof[4]<=rev
                       and re.fullmatch('[0-9a-f]{32}',proof[5])
                       and all(re.fullmatch('[0-9a-f]{64}',v) for v in proof[6:]), 'time_backup_proof')
            if state is not None:
                body = {k:v for k,v in state.items() if k!='seal'}
                c._require(_sealed(body)==state and state['state']=='ACTIVE'
                           and state['operation']=='time_upgrade' and state['epoch']!=proof[5]
                           and re.fullmatch('[0-9a-f]{32}',state['epoch'])
                           and state['database']==path.name==f"calendar-{state['epoch']}.sqlite3"
                           and state['identity']==dict(schema=2,calendar_id=cid,revision=proof[4])
                           and proof[5:]==(state['source_epoch'],state['source_hash'],
                                            state['proof_seal'] if 'restore_hash' in state else
                                            state['upgrade_snapshot'].rsplit('-',1)[1])
                           and digest(path.parent/'.storage-managed')==state['witness'],'time_backup_authority')
            c._require(not any(db.execute('SELECT 1 FROM '+t+' LIMIT 1').fetchone()
                               for t in ('time_series','time_exceptions')),'series_codec_required')
            db.row_factory=sqlite3.Row
            validate_contents(db)
            return dict(schema=2,calendar_id=cid,revision=rev)
    except (sqlite3.Error,KeyError,ValueError,TypeError,IndexError) as exc:
        raise LifecycleError('time_backup_invalid') from exc


def time_source(manager,state):
    path = manager._path(state['database'])
    inspect_time(path,state)
    info = path.stat()
    c._require(state['target_file']==[info.st_dev,info.st_ino] and manager._read()==state,
               'time_source_replaced')
    return path


def _retain_evidence(db, live):
    # Preserve old IDs as collision barriers, never reissue a successful receipt
    # in the restored generation. Keep both sets of delivery keys.
    for row in live.execute('SELECT * FROM operation_receipts'):
        previous = db.execute('SELECT * FROM operation_receipts WHERE operation_id=?',(row[0],)).fetchone()
        if previous is None:
            db.execute('INSERT INTO operation_receipts VALUES(?,?,?,?,?,?,?)',row)
        else:
            c._require(previous==row,'time_receipt_conflict')
    db.executemany('INSERT OR IGNORE INTO reminder_delivery_state SELECT id,? FROM calendars',
                   live.execute('SELECT plan_key FROM reminder_delivery_state'))
    sql = "SELECT value_json FROM preferences WHERE key='native_reminder_state'"
    c._require(db.execute(sql).fetchone()==live.execute(sql).fetchone(),'delivery_review_required')


@dataclass(frozen=True)
class FileStamp:
    device: int
    file_id: int
    sha256: str


@dataclass(frozen=True)
class Replacement:
    """Private to the live owner. No serialized or renderer-supplied tickets."""
    action: str
    path: Path
    source: FileStamp
    target: FileStamp
    revision: SnapshotToken

    def check(self, path, active):
        c._require(path == self.path and _stamp(path) == self.source,
                   'backup_changed_since_review')
        c._require(_active_stamp(active) == self.target, 'profile_changed_since_review')


def _stamp(path):
    c._require(path.is_absolute() and path.resolve() == path and _exists(path), 'invalid_backup_path')
    info = path.stat()
    c._require(info.st_nlink == 1, 'invalid_backup_path')
    return FileStamp(info.st_dev, info.st_ino, digest(path))


def _active_stamp(path):
    # No writer or pending SQLite journal may be ignored when binding a review.
    c._require(not any(_exists(path.with_name(path.name + suffix))
                       for suffix in ('-wal', '-shm', '-journal')), 'time_restore_sidecar')
    return _stamp(path)


def review_replacement(action, path, active, revision):
    from .calendar_sqlite_backup import read_container, LIMIT
    from .calendar_migration_validation import validate_source, MAX_SOURCE_BYTES
    c._require(action in ('import', 'restore'), 'invalid_storage_action')
    size = MAX_SOURCE_BYTES if action == 'import' else LIMIT + 1024 * 1024
    c._require(path.is_absolute() and _exists(path) and path.stat().st_size <= size,
               'invalid_backup_path')
    review = Replacement(action, path, _stamp(path), _active_stamp(active), revision)
    if action == 'import':
        c._require(validate_source(path).valid, 'invalid_source')
    else:
        read_container(path, allow_time=True, expected_sha256=review.source.sha256)
    review.check(path, active)
    return review


def restore_locked(manager,lease,backup,expected, *, review=None):
    from uuid import uuid4
    from .calendar_sqlite_backup import read_container, _secret_keys
    from .calendar_storage_lifecycle import durable_new, inspect_database
    from .calendar_disaster_recovery import candidate_from_container
    from .upgrade_snapshot import create_snapshot
    from .time_activation import _scope, _integration, _finish, _check_auxiliary
    _scope(manager,lease)
    c._require(expected and digest(backup)==expected,'backup_changed_since_review')
    old = manager._read()
    original = time_source(manager,old)
    if review is not None:
        review.check(backup, original)
    importing = review is not None and review.action == 'import'
    if importing:
        from .calendar_disaster_recovery import read_reviewed_json, candidate_from_legacy_json
        data = read_reviewed_json(backup, expected)
    else:
        manifest,data,backend = read_container(backup,allow_time=True,expected_sha256=expected)
    epoch = uuid4().hex
    snap = create_snapshot(manager,lease,'before-time-restore')
    folder = manager.root/('time-stage-'+epoch)
    folder.mkdir()
    target = folder/'candidate.sqlite3'
    if not importing and manifest['format_version']==3:
        durable_new(target,data)
        c._require(inspect_time(target)==manifest['identity'],'backup_identity')
    else:
        if importing:
            legacy,identity = candidate_from_legacy_json(manager,data,epoch)
        else:
            legacy,identity = candidate_from_container(manager,epoch,manifest,data,backend)
        inspect_database(legacy,validate_memos=True)
        with closing(c._open(legacy)) as src, closing(sqlite3.connect(target)) as db:
            c._check_layout(src,1)
            proof = (2,schema.MAPPING,schema.TZ_RULES,identity['calendar_id'],identity['revision'],
                     old['epoch'],c._logical(src),snap.name.rsplit('-',1)[1])
            c._copy(src,db,proof,manager.checkpoint)
    with closing(c._open(snap/'profile'/original.name)) as live, closing(sqlite3.connect(target)) as db, db:
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('PRAGMA synchronous=FULL')
        db.execute('BEGIN IMMEDIATE')
        c._require(not _secret_keys({k:json.loads(v) for k,v in db.execute(
            'SELECT key,value_json FROM preferences')}),'credential_preferences_not_exportable')
        _retain_evidence(db,live)
        proof, = db.execute('SELECT * FROM conversion_proof').fetchall()
    inspect_time(target)
    info = target.stat()
    gate = _sealed(dict(format=1,state='RECOVERY_REQUIRED',operation='time_upgrade',epoch=epoch,
        database='calendar-'+epoch+'.sqlite3',journal_epoch=epoch,restore_hash=expected,
        previous_database=original.name,previous_state=digest(manager.state_path),
        protection_snapshot=snap.name,source_epoch=proof[5],source_hash=proof[6],
        proof_seal=proof[7],witness=digest(manager.witness),
        identity=dict(schema=2,calendar_id=proof[3],revision=proof[4]),stage=folder.name,
        target_file=[info.st_dev,info.st_ino],target_hash=digest(target),
        integration=_integration(manager.root,epoch)))
    c._require(digest(backup)==expected and time_source(manager,old)==original,'backup_changed_since_review')
    _check_auxiliary(manager.root,snap,retired=False)
    if review is not None:
        review.check(backup, original)
    manager._write(gate)
    return _finish(manager,lease,gate)


def verify_restore(manager,gate,target,retired):
    from .upgrade_snapshot import FOLDER, verify_snapshot
    from .time_activation import _check_auxiliary, _integration
    snap = manager.root/FOLDER/gate['protection_snapshot']
    manifest = verify_snapshot(snap,manager.root)
    previous = snap/'profile/storage-state.json'
    c._require(manifest['purpose']=='before-time-restore' and digest(previous)==gate['previous_state'],
               'time_protection_changed')
    old = json.loads(previous.read_bytes())
    source = manager._path(old['database'])
    original = source.stat()
    c._require(old['target_file']==[original.st_dev,original.st_ino] and
               source.name==gate['previous_database'],'time_original_changed')
    with closing(c._open(source)) as live, closing(c._open(snap/'profile'/source.name)) as saved:
        from itertools import zip_longest
        c._require(all(a==b for a,b in zip_longest(live.iterdump(),saved.iterdump())),'time_original_changed')
    _check_auxiliary(manager.root,snap,retired=retired)
    c._require(_integration(manager.root,gate['epoch'],verify=retired)==gate['integration'],
               'time_integration_changed')
    c._require(_exists(target) and not any(_exists(target.with_name(target.name+s))
               for s in ('-wal','-shm','-journal')), 'time_restore_sidecar')
    info = target.stat()
    c._require(gate['target_file']==[info.st_dev,info.st_ino] and digest(target)==gate['target_hash'],
               'time_target_changed')
    inspect_time(target)
