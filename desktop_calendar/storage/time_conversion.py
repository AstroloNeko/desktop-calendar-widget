"""Offline v1 -> v2 candidate builder. No activation, runtime, IPC or recovery authority."""
from contextlib import closing
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import uuid

from . import sqlite_schema_v2 as schema
from .calendar_storage_lifecycle import DirectoryLease, LifecycleError, digest, inspect_database
from .sqlite_calendar_schema import APPLICATION_ID
from .upgrade_snapshot import create_snapshot, verify_snapshot, _exists


@dataclass(frozen=True)
class Source:
    path: Path
    file_id: tuple[int, int]
    epoch: str
    calendar_id: str
    revision: int
    logical_sha256: str
    authority: tuple[str, str]


@dataclass(frozen=True)
class Candidate:
    path: Path
    file_id: tuple[int, int]
    sha256: str
    snapshot: Path
    source: Source


def _require(ok, code):
    if not ok:
        raise LifecycleError(code)


def _lease(manager, lease):
    _require(isinstance(lease, DirectoryLease) and lease.path == manager.root / '.calendar-lease'
             and lease.stream and not lease.stream.closed and _exists(lease.path)
             and os.path.samestat(os.fstat(lease.stream.fileno()), lease.path.stat()), 'conversion_lease')


def _open(path):
    db = sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, timeout=1)
    try:
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('BEGIN')
    except BaseException:
        db.close()
        raise
    return db


def _check_layout(db, version):
    _require(db.execute('PRAGMA application_id').fetchone() == (APPLICATION_ID,)
             and db.execute('PRAGMA user_version').fetchone() == (version,)
             and schema.objects(db) == schema.layout(version), 'conversion_schema')
    _require(db.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
             and not db.execute('PRAGMA foreign_key_check').fetchone(), 'conversion_integrity')
    _require(db.execute('SELECT version FROM schema_migrations ORDER BY version').fetchall()
             == [(i,) for i in range(1, version+1)], 'conversion_history')


def _rows(db, name, converted=False):
    fields = ','.join(schema.EVENT_COLUMNS) if name == 'events' else '*'
    where = ' WHERE version=1' if converted and name == 'schema_migrations' else ''
    # Copy in rowid order, including equal order_key ties. Physical rowids are not identities.
    return db.execute(f'SELECT {fields} FROM {name}{where} ORDER BY rowid')


def _logical(db, converted=False):
    h = hashlib.sha256()
    for name in schema.TABLES:
        h.update(name.encode()+b'\n')
        for row in _rows(db, name, converted):
            h.update(json.dumps(row, allow_nan=False, separators=(',', ':')).encode()+b'\n')
    return h.hexdigest()


def preview(manager, lease):
    """Capture under lease. The caller must retain the approved value across confirmation."""
    _lease(manager, lease)
    state = manager._read()
    _require(state['state']=='ACTIVE' and re.fullmatch(r'calendar-[0-9a-f]{32}\.sqlite3',
                                                       str(state.get('database'))), 'conversion_source')
    path = manager._path(state['database'])
    _require(_exists(path) and path.stat().st_nlink == 1, 'conversion_path')
    info = path.stat()
    with closing(_open(path)) as db:
        _check_layout(db, 1)
        _require(manager.update_source() == (path, True), 'conversion_source')
        identity = inspect_database(path, validate_memos=True)
        cid, rev = db.execute('SELECT id,revision FROM calendars').fetchone()
        _require(identity == dict(calendar_id=cid, revision=rev, schema=1)
                 and type(rev) is int and isinstance(cid,str) and cid, 'conversion_identity')
        logical = _logical(db)
    _require(manager._read()==state and os.path.samestat(info,path.stat()), 'conversion_changed')
    return Source(path, (info.st_dev,info.st_ino), state['epoch'], cid, rev, logical,
                  (digest(manager.state_path),digest(manager.witness)))


def _proof(source, snapshot):
    return (schema.VERSION, schema.MAPPING, schema.TZ_RULES, source.calendar_id,
            source.revision, source.epoch, source.logical_sha256, snapshot.name.rsplit('-',1)[1])


def _protected(source, snapshot):
    manifest = verify_snapshot(snapshot, source.path.parent)
    _require(manifest['purpose']=='migration' and manifest['storage']==dict(engine='sqlite',schema=1,
             epoch=source.epoch,calendar_id=source.calendar_id,revision=source.revision), 'conversion_snapshot')
    root = snapshot/'profile'
    _require((digest(root/'storage-state.json'),digest(root/'.storage-managed'))==source.authority,
             'conversion_snapshot')
    return root/source.path.name


def _copy(src, db, proof, checkpoint):
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('PRAGMA synchronous=FULL')
    with db:
        db.execute('BEGIN IMMEDIATE')
        for sql in schema.statements():
            db.execute(sql)
        checkpoint('schema')
        for name in schema.TABLES:
            cursor = _rows(src,name)
            values = ','.join('?' for _ in cursor.description)
            if name=='events':
                values += ',1,NULL,NULL'
            db.executemany(f'INSERT INTO {name} VALUES({values})',cursor)
            if name=='events':
                checkpoint('events')
        db.execute('INSERT INTO conversion_proof VALUES(?,?,?,?,?,?,?,?)',proof)
        db.execute('INSERT INTO schema_migrations(version) VALUES(2)')
        db.execute(f'PRAGMA application_id={APPLICATION_ID}')
        db.execute(f'PRAGMA user_version={schema.VERSION}')
        _check_layout(db, schema.VERSION)
        checkpoint('before_commit')


def _verify(path, proof, file_id):
    _require(_exists(path) and path.stat().st_nlink==1 and
             not any(os.path.lexists(str(path)+suffix) for suffix in ('-journal','-shm','-wal')),
             'conversion_candidate_path')
    info = path.stat()
    _require((info.st_dev,info.st_ino)==file_id, 'conversion_candidate_changed')
    with closing(_open(path)) as db:
        _check_layout(db, schema.VERSION)
        _require(db.execute('SELECT * FROM conversion_proof').fetchall()==[proof]
                 and _logical(db, converted=True)==proof[6]
                 and not db.execute('SELECT 1 FROM events WHERE time_version!=1').fetchone()
                 and all(not db.execute(f'SELECT 1 FROM {name}').fetchone()
                         for name in ('time_blocks','time_series','time_exceptions')), 'conversion_mismatch')
    _require(os.path.samestat(info,path.stat()), 'conversion_candidate_changed')


def verify_candidate(manager, lease, candidate):
    """Only validates a conversion result while the original v1 authority is still active."""
    source, path = candidate.source, candidate.path
    _require(preview(manager,lease)==source, 'conversion_changed')
    _require(path.parent.parent==manager.root and path.name=='candidate.sqlite3'
             and re.fullmatch(r'time-stage-[0-9a-f]{32}',path.parent.name)
             and _exists(path.parent,True), 'conversion_candidate_path')
    _protected(source,candidate.snapshot)
    _verify(path,_proof(source,candidate.snapshot),candidate.file_id)
    _require(digest(path)==candidate.sha256, 'conversion_candidate_changed')


def convert(manager, lease, *, approved_source):
    """Build only in an exclusive new directory. An orphan is never auto-discovered."""
    source = preview(manager,lease)
    _require(type(approved_source) is Source and approved_source==source, 'conversion_changed')
    snapshot = create_snapshot(manager,lease,'migration')
    manager.checkpoint('snapshot')
    protected = _protected(source,snapshot)
    _require(preview(manager,lease)==source, 'conversion_changed')
    _require(shutil.disk_usage(manager.root).free >= protected.stat().st_size*3+16*1024*1024,
             'conversion_space')
    folder = manager.root/('time-stage-'+uuid.uuid4().hex)
    folder.mkdir(mode=0o700)
    path = folder/'candidate.sqlite3'
    with closing(_open(protected)) as src:
        _check_layout(src,1)
        _require(_logical(src)==source.logical_sha256,'conversion_snapshot')
        with path.open('xb') as empty:
            info = os.fstat(empty.fileno())
        _require(_exists(path) and os.path.samestat(info,path.stat()) and path.stat().st_nlink==1,
                 'conversion_candidate_path')
        with closing(sqlite3.connect(path.as_uri()+'?mode=rw',uri=True)) as db:
            _copy(src, db, _proof(source,snapshot), manager.checkpoint)
    result = Candidate(path,(info.st_dev,info.st_ino),digest(path),snapshot,source)
    manager.checkpoint('reopen')
    verify_candidate(manager,lease,result)
    return result
