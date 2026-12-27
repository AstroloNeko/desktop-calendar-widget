"""Explicit, lease-owned SQLite 1 -> 2 cutover. No automatic startup migration."""
from contextlib import closing
from hashlib import sha256
from itertools import zip_longest
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import uuid

from calendar_core import DATA_DIR
from . import time_conversion as conversion
from .calendar_storage_lifecycle import StorageLifecycle, digest
from .time_conversion import _lease, _require
from .time_records import Context
from .upgrade_snapshot import FOLDER, _exists, _inventory


class InstalledTimeStorage(StorageLifecycle):
    """Only the installed Runtime may admit its fixed profile for a reviewed transition."""
    def __init__(self):
        from version import __version__
        from ..updates.update_storage_guard import check_directory, uses_time_storage
        _require(getattr(sys, 'frozen', False) and uses_time_storage(__version__),
                 'time_activation_not_enabled')
        executable = Path(sys.executable).resolve(strict=True)
        _require(executable.name == 'CalendarRuntime.exe' and executable.parent.name == 'CalendarRuntime'
                 and executable.parent.parent.name == '_internal', 'invalid_time_installation')
        install = executable.parents[2]
        _require((install/'DesktopCalendar.exe').is_file(), 'invalid_time_installation')
        _require((install/'storage-transition.json').is_file(), 'storage_transition_invalid')
        _require(check_directory(install, time_schema=True) == __version__, 'invalid_time_installation')
        super().__init__(DATA_DIR, migration_authorized=True)


def _scope(manager, lease):
    _lease(manager, lease)
    profile = DATA_DIR.resolve()
    if isinstance(manager, InstalledTimeStorage):
        allowed = type(manager) is InstalledTimeStorage and manager.root == profile
    else:
        allowed = not manager.root.is_relative_to(profile)
    _require(not manager.existing_only and allowed, 'time_activation_not_enabled')


def _sealed(state):
    raw = json.dumps(state, sort_keys=True, allow_nan=False).encode()
    return dict(state, seal=sha256(raw).hexdigest())


def _check(manager, lease, state, expected):
    _scope(manager, lease)
    body = state.copy()
    body.pop('seal', None)
    _require(state.get('operation') == 'time_upgrade' and state.get('state') == expected
             and state == _sealed(body) and manager._read() == state, 'time_authority')
    token = state['epoch']
    _require(re.fullmatch('[0-9a-f]{32}',token) and token != state['source_epoch']
             and state['database'] == f'calendar-{token}.sqlite3'
             and digest(manager.witness) == state['witness'], 'time_identity')
    return manager._path(state['database'])


def _integration(root, epoch, *, retire=False, verify=False):
    """Bind the same denial set before and after irreversible grant retirement."""
    from desktop_calendar.open_tools import _ledger, _fingerprint, atomic, encode, load_integration
    from desktop_calendar.user_protection import UserProtection
    folder = root/'ai-assistant'
    path = folder/'integration.dpapi'
    ledger = folder/'retired-operations.dpapi'
    if not _exists(folder, True):
        return None
    for item in (path, ledger):
        if _exists(item):
            _require(item.stat().st_nlink == 1, 'time_integration_path')
    if not path.exists() and not ledger.exists():
        return None
    protector = UserProtection()
    retired = _ledger(ledger, protector)
    agent = True
    if path.exists():
        data = json.loads(protector.decrypt(path.read_bytes()))
        _require(data['version'] == 1 and type(data['agent']) is bool
                 and (not data.get('hasRetired') or retired), 'time_integration')
        agent = data['agent']
        retired.update(_fingerprint(op) for g in data['grants'].values() for op in g['records'])
        identity = [str(path.resolve()),epoch]
        if verify:
            _require(data['profile'] == identity and not data['grants'], 'time_retirement')
        if retire:
            _require(data['profile'] != identity or not data['grants'], 'time_new_grant')
            _, grants, saved = load_integration(folder, protector, epoch)
            _require(not grants and retired == saved, 'time_retirement')
            if data['profile'] != identity:
                cleared = dict(version=1, profile=identity, grants={}, agent=agent, hasRetired=bool(retired))
                atomic(path, protector.encrypt(encode(cleared)))
                _require(json.loads(protector.decrypt(path.read_bytes())) == cleared, 'time_retirement')
    return sha256(encode([path.exists(), agent, sorted(retired)])).hexdigest()


def _check_auxiliary(root, snapshot, *, retired):
    """Compare logical rows, not WAL bytes. Only journal retirement may change a row."""
    from desktop_calendar.assistant.calendar_chat_sessions import _retired_record
    from desktop_calendar.user_protection import UserProtection
    saved = snapshot/'profile'
    previous = json.loads((saved/'storage-state.json').read_bytes())
    def records(base):
        return {name:path for name,path in _inventory(base,previous).items()
                if name.startswith('profile/ai-assistant/')}
    before, live = records(saved), records(root)
    _require(before.keys() == live.keys(), 'time_auxiliary_inventory')
    for name, path in live.items():
        _require(path.stat().st_nlink == 1, 'time_auxiliary_link')
        if path.suffix != '.sqlite3':
            _require(digest(path) == digest(before[name]), 'time_configuration_changed')
            continue
        with closing(conversion._open(before[name])) as old, closing(conversion._open(path)) as db:
            _require(db.execute('PRAGMA quick_check').fetchall() == [('ok',)]
                     and db.execute('PRAGMA user_version').fetchone() == (1,), 'time_journal_integrity')
            sql = 'SELECT kind,id,owner,payload FROM records ORDER BY kind,id,owner'
            protector = UserProtection()
            for a,b in zip_longest(old.execute(sql), db.execute(sql)):
                _require(a and b and a[:3] == b[:3], 'time_journal_changed')
                if path.name != 'sessions.sqlite3' or a[0] not in ('operation','request','session','task'):
                    _require(a == b, 'time_delivery_changed')
                    continue
                original = json.loads(protector.decrypt(a[3]))
                expected = _retired_record(a[0],original)
                actual = json.loads(protector.decrypt(b[3]))
                _require(actual == expected or (not retired and actual == original), 'time_journal_changed')


def prepare_locked(manager, lease, confirm):
    _scope(manager, lease)
    state = manager._read()
    if state['state'] == 'RECOVERY_REQUIRED':
        _finish(manager,lease,state)
    elif state['state'] == 'ACTIVE' and state.get('operation') != 'time_upgrade':
        _begin(manager,lease,confirm)
    else:
        active_path(manager,lease,state)


def migrate(manager, confirm):
    """Consent is scoped to the inspected v1 identity. Recovery never asks twice."""
    with manager.lease() as lease:
        return _begin(manager, lease, confirm)


def _begin(manager, lease, confirm):
    _scope(manager, lease)
    _require(os.name == 'nt', 'time_windows_required')
    source = conversion.preview(manager, lease)
    old = manager._read()
    epoch = uuid.uuid4().hex
    evidence = _integration(manager.root, epoch)
    _require(confirm(source) is True, 'migration_cancelled')
    candidate = conversion.convert(manager, lease, approved_source=source)
    journal = old.get('journal_epoch')
    if old.get('operation') in ('restore','disaster_restore','import_json'):
        journal = source.epoch
    _require(journal is None or re.fullmatch('[0-9a-f]{32}',journal), 'time_journal')
    gate = _sealed(dict(format=1, operation='time_upgrade', state='RECOVERY_REQUIRED',
        epoch=epoch, database=f'calendar-{epoch}.sqlite3', journal_epoch=journal,
        identity=dict(calendar_id=source.calendar_id, revision=source.revision, schema=2),
        previous_database=source.path.name, source_epoch=source.epoch,
        source_file=list(source.file_id), source_hash=source.logical_sha256,
        previous_state=source.authority[0], witness=source.authority[1],
        stage=candidate.path.parent.name, target_file=list(candidate.file_id),
        target_hash=candidate.sha256, upgrade_snapshot=candidate.snapshot.name,
        integration=evidence))
    _require(_integration(manager.root, epoch) == evidence, 'time_integration_changed')
    _check_auxiliary(manager.root,candidate.snapshot,retired=False)
    conversion.verify_candidate(manager,lease,candidate)
    _require(not os.path.lexists(manager.root/gate['database']), 'time_target_exists')
    manager._write(gate)
    return _finish(manager,lease,gate)


def resume(manager):
    with manager.lease() as lease:
        return _finish(manager,lease,manager._read())


def _verify_gate(manager, lease, gate, *, retired):
    final = _check(manager,lease,gate,'RECOVERY_REQUIRED')
    name = gate['previous_database']
    _require(re.fullmatch(r'calendar-[0-9a-f]{32}\.sqlite3', name)
             and re.fullmatch('time-stage-[0-9a-f]{32}',gate['stage']), 'time_path')
    folder = manager._path(gate['stage'])
    _require(_exists(folder,True), 'time_stage')
    staged = folder/'candidate.sqlite3'
    _require(os.path.lexists(staged) != os.path.lexists(final), 'time_ambiguous_target')
    target = final if os.path.lexists(final) else staged
    if 'restore_hash' in gate:
        from .time_backup import verify_restore
        verify_restore(manager,gate,target,retired)
        return target,final
    snapshot = manager.root/FOLDER/gate['upgrade_snapshot']
    identity = gate['identity']
    source = conversion.Source(manager._path(name),tuple(gate['source_file']),gate['source_epoch'],
        identity['calendar_id'],identity['revision'],gate['source_hash'],(gate['previous_state'],gate['witness']))
    conversion._protected(source,snapshot)
    _check_auxiliary(manager.root,snapshot,retired=retired)
    _require(_exists(source.path) and source.path.stat().st_nlink == 1, 'time_source')
    info = source.path.stat()
    with closing(conversion._open(source.path)) as db:
        conversion._check_layout(db,1)
        _require((info.st_dev,info.st_ino) == source.file_id and
                 conversion._logical(db) == source.logical_sha256, 'time_source_changed')
    conversion._verify(target,conversion._proof(source,snapshot),tuple(gate['target_file']))
    _require(digest(target) == gate['target_hash'], 'time_target_changed')
    with closing(conversion._open(target)) as db:
        db.row_factory = sqlite3.Row
        Context(db).read()
    _require(_integration(manager.root,gate['epoch'],verify=retired) == gate['integration'],
             'time_integration_changed')
    return target, final


def _finish(manager, lease, gate):
    # The only durable intermediate state is the gate. Retirement is monotonic
    # and repeatable. The bound file identity disambiguates a crash after rename.
    _verify_gate(manager,lease,gate,retired=False)
    manager.retire_journals()
    _require(_integration(manager.root,gate['epoch'],retire=True) == gate['integration'], 'time_retirement')
    manager.checkpoint('TOOLS_RETIRED')
    target, final = _verify_gate(manager,lease,gate,retired=True)
    if target != final:
        # Windows rename is same-volume and never replaces an existing target.
        _require(os.name == 'nt', 'time_windows_required')
        target.rename(final)
        manager.checkpoint('TIME_PLACED')
    target, final = _verify_gate(manager,lease,gate,retired=True)
    _require(target == final, 'time_not_placed')
    _check(manager,lease,gate,'RECOVERY_REQUIRED')
    active = _sealed({**{k:v for k,v in gate.items() if k != 'seal'}, 'state':'ACTIVE'})
    manager._write(active)
    return active


def active_path(manager, lease, state):
    path = _check(manager,lease,state,'ACTIVE')
    _require(_exists(path) and path.stat().st_nlink == 1, 'time_active_path')
    info = path.stat()
    _require([info.st_dev,info.st_ino] == state['target_file'], 'time_active_replaced')
    return path
