"""Local upgrade evidence, separate from portable calendar backup formats.

Caller has drained producers and holds the profile lease through the operation.
SQLite writer reservations overlap across all databases. Separate read handles
feed backup(), including committed WAL pages, without copying live sidecars.
"""
from contextlib import ExitStack, closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import sys
import uuid

from desktop_calendar.storage.authority_state import LifecycleError, read_authority_state
from desktop_calendar.storage.calendar_storage_lifecycle import digest, durable_new, inspect_database
from desktop_preferences import SQLITE_UPGRADE_DECLINED
from version import __version__

FOLDER = 'upgrade-snapshots'
_HEX = r'[a-f0-9]{32}'
_SHA = r'[a-f0-9]{64}'
_DB = rf'(?:calendar|before-restore)-{_HEX}\.sqlite3'
_AI = rf'(?:ai-assistant|runtime-(?:json|{_HEX}))'
_ALLOWED = re.compile(
    rf'profile/(?:calendar_data\.json|storage-state\.json|\.storage-managed|{re.escape(SQLITE_UPGRADE_DECLINED)}'
    rf'|{_DB}|original-{_HEX}\.json|stage-{_HEX}/migration-report\.json'
    rf'|{_AI}/(?:configuration\.dpapi|wechat-jobs\.sqlite3|(?:epoch-{_HEX}/)?sessions\.sqlite3))'
    r'|shell/compact-window\.json'
)


def _require(condition):
    if not condition:
        raise LifecycleError('升级快照校验失败，已停止操作。')


def _exists(path, directory=False):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    _require(not getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
             and (stat.S_ISDIR if directory else stat.S_ISREG)(info.st_mode))
    return True


def _profile_id(root):
    info = root.stat()
    return hashlib.sha256(os.fsencode(os.path.normcase(str(root.resolve()))) +
                          f'/{info.st_dev}/{info.st_ino}'.encode()).hexdigest()


def release_identity(install=None, archive=None, payload=None):
    """An installed tree is not the original ZIP. Preserve the distinction."""
    if install is None:
        if not getattr(sys, 'frozen', False):
            return dict(version=__version__, kind='source', sha256=digest(Path(__file__)))
        install = Path(sys.executable).resolve().parents[2]
    if archive is not None:
        version = (payload / 'app-version.txt').read_text(encoding='ascii').strip()
        _require(re.fullmatch(r'\d+\.\d+\.\d+', version))
        return dict(version=version, kind='zip', sha256=digest(archive))
    marker = install / 'app-version.txt'
    version = marker.read_text(encoding='ascii').strip() if _exists(marker) else None
    if not version or not re.fullmatch(r'\d+\.\d+\.\d+', version):
        version = None  # Damaged/legacy install: never infer a rollback version.
    for filename in ('DesktopCalendar.exe', 'DesktopCalendarUpdater.exe'):
        if _exists(install / filename):
            from desktop_calendar.storage.release_evidence import components
            files = components(install,version)
            return dict(version=version, kind=filename, sha256=files[filename], components=files)
    raise LifecycleError('无法确认升级来源程序。')


def _inventory(root, state):
    files = {}

    def include(path, required=False):
        present = _exists(path)
        if path.suffix == '.sqlite3':
            for suffix in ('-wal', '-shm', '-journal'):
                if _exists(path.with_name(path.name + suffix)):
                    _require(present)
        if present:
            key = 'profile/' + path.relative_to(root).as_posix()
            _require(_ALLOWED.fullmatch(key))
            files[key] = path
        elif required:
            raise LifecycleError('升级快照缺少必要文件。')

    for name in ('storage-state.json', '.storage-managed', SQLITE_UPGRADE_DECLINED, 'calendar_data.json'):
        include(root / name)
    for path in root.iterdir():
        if re.fullmatch(_DB + rf'|original-{_HEX}\.json', path.name):
            include(path)
        elif re.fullmatch(_AI, path.name):
            _require(_exists(path, True))
            for name in ('configuration.dpapi', 'sessions.sqlite3', 'wechat-jobs.sqlite3'):
                include(path / name)
            for child in path.iterdir():
                if re.fullmatch('epoch-' + _HEX, child.name):
                    _require(_exists(child, True))
                    include(child / 'sessions.sqlite3')
    if state.get('operation') == 'migration':
        token = state['epoch']
        _require(state['protection'] == f'original-{token}.json' and state['report'] == f'stage-{token}')
        original = root / state['protection']
        report = root / state['report'] / 'migration-report.json'
        _require(_exists(report.parent, True))
        include(original, True)
        include(report, True)
        _require(digest(original) == state['source_hash'] and digest(report) == state['report_hash'])
    if state.get('operation') in ('restore', 'import_json') and state['state'] == 'ACTIVE':
        for field in ('protection', 'previous_database'):
            _require(re.fullmatch(_DB, state[field]))
            include(root / state[field], True)
    if root.name == 'DesktopCalendar':
        shell = root.parent / 'DesktopCalendar-Web'
        if _exists(shell, True) and _exists(shell / 'compact-window.json'):
            files['shell/compact-window.json'] = shell / 'compact-window.json'
    return files


def external_history_clear(root):
    """Only a negative observation, never a copy of grants or caller data."""
    folder = root/'ai-assistant'
    if not _exists(folder, True):
        return True
    return not any(p.name.lower().startswith(('integration.', 'tools-', 'retired-operations.'))
                   for p in folder.iterdir())


def _storage(folder, state):
    if state['state'] == 'ACTIVE':
        _require(re.fullmatch(_HEX, state['epoch']))
        _require(re.fullmatch('calendar-' + _HEX + r'\.sqlite3', state['database']))
        if state.get('operation') == 'time_upgrade':
            from .time_backup import inspect_time
            info = inspect_time(folder / state['database'],state)
        else:
            info = inspect_database(folder / state['database'])
        _require(info['calendar_id'] == state['identity']['calendar_id']
                 and info['revision'] >= state['identity']['revision'])
        return dict(engine='sqlite', epoch=state['epoch'], **info)
    from data_backup import validate_data
    _require(state['state'] == 'NOT_STARTED')
    data = validate_data((folder / 'calendar_data.json').read_bytes())
    return dict(engine='json', epoch=state.get('epoch'), schema=data.get('version'))


def _backup(source, target):
    with closing(sqlite3.connect(source.as_uri() + '?mode=ro', uri=True, timeout=1)) as db, \
            closing(sqlite3.connect(target)) as out:
        def progress(status, remaining, total):
            if status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise LifecycleError('快照数据库忙，请关闭写入程序后重试。')
        db.backup(out, pages=512, progress=progress)
        out.execute('PRAGMA journal_mode=DELETE')


def _check_db(path):
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        _require(db.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
                 and not db.execute('PRAGMA foreign_key_check').fetchone())
        if path.name in ('sessions.sqlite3', 'wechat-jobs.sqlite3'):
            _require(db.execute('PRAGMA user_version').fetchone() == (1,))
            _require([r[1] for r in db.execute('PRAGMA table_info(records)')] == ['kind','id','owner','payload'])


def _record(path):
    return dict(size=path.stat().st_size, sha256=digest(path))


def _verify(folder, profile, seal):
    _require(_exists(folder, True) and _exists(folder / 'manifest.json')
             and (folder / 'manifest.json').stat().st_nlink == 1)
    raw = (folder / 'manifest.json').read_bytes()
    _require(hashlib.sha256(raw).hexdigest() == seal)
    manifest = json.loads(raw)
    _require(type(manifest['format']) is int and manifest['format'] == 1
             and manifest['profile'] == _profile_id(profile) and manifest['verified'] is True
             and manifest['purpose'] in ('update', 'migration', 'import', 'before-downgrade','before-time-restore'))
    for role in ('source', 'target'):
        release = manifest[role]
        _require(release['kind'] in ('source', 'zip', 'DesktopCalendar.exe', 'DesktopCalendarUpdater.exe')
                 and (release['version'] is None or re.fullmatch(r'\d+\.\d+\.\d+', release['version']))
                 and re.fullmatch(_SHA, release['sha256']))
    # Enumerate actual entries. Never interpolate a manifest-supplied destination.
    found = {}
    def walk(parent):
        for path in parent.iterdir():
            if path == folder / 'manifest.json':
                continue
            if stat.S_ISDIR(path.lstat().st_mode):
                _require(_exists(path, True) and any(path.iterdir()))
                walk(path)
            else:
                name = path.relative_to(folder).as_posix()
                _require(_ALLOWED.fullmatch(name) and _exists(path) and path.stat().st_nlink == 1)
                if path.suffix == '.sqlite3':
                    _check_db(path)
                found[name] = _record(path)
    walk(folder)
    _require(found == manifest['files'])
    base = folder / 'profile'
    state = read_authority_state(base)
    _require(_storage(base, state) == manifest['storage'])
    # Re-check references in the copied authority, including original and report.
    _require(set(_inventory(base, state)) == {name for name in found if name.startswith('profile/')})
    return manifest


def verify_snapshot(folder, profile):
    """Only sealed names are eligible, never staging directories or raw backups."""
    folder = Path(folder).absolute()
    profile = Path(profile).resolve()
    _require(folder.parent == profile / FOLDER and _exists(folder.parent, True))
    match = re.fullmatch(r'v1-\d{8}T\d{6}Z-(' + _SHA + ')', folder.name)
    _require(match)
    return _verify(folder, profile, match[1])


def create_snapshot(manager, lease, purpose, *, source=None, target=None, expected_json=None):
    from desktop_calendar.storage.calendar_storage_lifecycle import DirectoryLease
    root = manager.root
    _require(isinstance(lease, DirectoryLease) and lease.stream and not lease.stream.closed
             and lease.path == root / '.calendar-lease'
             and os.path.samestat(os.fstat(lease.stream.fileno()), lease.path.stat()))
    authority, sqlite = manager.update_source()
    _require(authority is not None)
    state = manager._read()
    profile = _profile_id(root)
    files = _inventory(root, state)
    external_clear = external_history_clear(root)
    _require(authority in files.values())
    if expected_json is not None:
        _require(not sqlite and digest(authority) == expected_json)
    size = sum(path.stat().st_size for path in files.values())
    databases = sorted(p for p in files.values() if p.suffix == '.sqlite3')
    for path in databases:
        wal = path.with_name(path.name + '-wal')
        if _exists(wal):
            size += wal.stat().st_size
    if shutil.disk_usage(root).free < 2 * size + 16 * 1024**2:
        raise LifecycleError('完整升级快照空间不足，请释放磁盘空间后重试。')
    parent = root / FOLDER
    parent.mkdir(exist_ok=True)
    _require(_exists(parent, True))
    scratch = parent / ('.partial-' + uuid.uuid4().hex)
    scratch.mkdir(mode=0o700)
    try:
        with ExitStack() as locks:
            for path in databases:
                lock = locks.enter_context(closing(sqlite3.connect(path.as_uri() + '?mode=rw', uri=True, timeout=1)))
                if hasattr(sqlite3, 'SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE'):
                    lock.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
                lock.execute('BEGIN IMMEDIATE')
            storage = _storage(root, state)
            fingerprints = {k: (v.stat().st_dev, v.stat().st_ino, None if v in databases else digest(v))
                            for k, v in files.items()}
            if expected_json is not None:
                _require(fingerprints['profile/calendar_data.json'][2] == expected_json)
            records = {}
            for name, path in files.items():
                dest = scratch / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                if path in databases:
                    _backup(path, dest)
                else:
                    with path.open('rb') as src, dest.open('xb') as out:
                        shutil.copyfileobj(src, out)
                        out.flush()
                        os.fsync(out.fileno())
                records[name] = _record(dest)
            now = datetime.now(timezone.utc)
            source = source or release_identity()
            manifest = dict(format=1, created=now.isoformat(), purpose=purpose, profile=profile,
                            source=source, target=target or source, storage=storage, files=records,
                            verified=True, external_history_clear=external_clear)
            if source.get('components') and os.name == 'nt':
                from desktop_calendar.assistant.llm_provider import UserProtection
                from desktop_calendar.storage.release_evidence import attest
                manifest['origin_dpapi'] = UserProtection().encrypt(attest(manifest)).hex()
            raw = json.dumps(manifest, sort_keys=True, allow_nan=False).encode()
            seal = hashlib.sha256(raw).hexdigest()
            durable_new(scratch / 'manifest.json', raw)
            _verify(scratch, root, seal)
            _require(external_history_clear(root) == external_clear
                     and _profile_id(root) == profile and manager._read() == state
                     and manager.update_source() == (authority, sqlite) and _inventory(root, state) == files)
            for name, path in files.items():
                dev, ino, expected = fingerprints[name]
                _require((path.stat().st_dev, path.stat().st_ino) == (dev, ino))
                if expected is not None:
                    _require(digest(path) == records[name]['sha256'] == expected)
            final = parent / (now.strftime('v1-%Y%m%dT%H%M%SZ-') + seal)
            scratch.rename(final)
            return final
    finally:
        if scratch.exists():
            shutil.rmtree(scratch)
