"""Offline profile handoff to a separately installed, pinned historical client."""
from contextlib import closing
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import uuid

from desktop_calendar.assistant.llm_provider import UserProtection
from desktop_calendar.storage.calendar_storage_lifecycle import StorageLifecycle, digest, inspect_database
from desktop_calendar.storage.downgrade_safety import check_auxiliary, prepare_database
from desktop_calendar.storage.release_evidence import authenticate, require, verify_package
from desktop_calendar.storage.upgrade_snapshot import (
    FOLDER, _exists, _profile_id, create_snapshot, verify_snapshot, external_history_clear,
)
from desktop_calendar.updates.update_state import reserve_installation
from desktop_calendar.updates.update_storage_guard import profile_root


def _target(profile, relative):
    if relative == 'shell/compact-window.json':
        require(profile.name == 'DesktopCalendar')
        parent = profile.parent / 'DesktopCalendar-Web'
        parent.mkdir(exist_ok=True)
        require(_exists(parent, True))
        return parent / 'compact-window.json'
    parent = profile
    parts = Path(relative).parts
    require(parts[0] == 'profile' and '..' not in parts)
    for part in parts[1:-1]:
        parent = parent / part
        parent.mkdir(exist_ok=True)
        require(_exists(parent, True))
    return parent / parts[-1]


def _publish(source, target):
    # The only active authority pointer is still RECOVERY_REQUIRED. Replacing
    # a database without removing old WAL/SHM first could resurrect old pages.
    if target.suffix == '.sqlite3':
        for suffix in ('-wal','-shm','-journal'):
            sidecar = target.with_name(target.name + suffix)
            if _exists(sidecar):
                sidecar.unlink()
    _exists(target)
    temp = tempfile.NamedTemporaryFile(dir=target.parent, delete=False)
    path = Path(temp.name)
    try:
        with temp:
            with source.open('rb') as stream:
                shutil.copyfileobj(stream, temp)
            temp.flush()
            os.fsync(temp.fileno())
        require(digest(path) == digest(source))
        os.replace(path, target)
    finally:
        path.unlink(missing_ok=True)


def _prepare(stage, historic, current, plan, protector):
    old, live = historic/'profile', current/'profile'
    old_state = json.loads((old/'storage-state.json').read_bytes())
    live_state = json.loads((live/'storage-state.json').read_bytes())
    require(old_state['state'] == live_state['state'] == 'ACTIVE', 'sqlite_required')
    require(old_state['epoch'] != plan['epoch'] and live_state['epoch'] != plan['epoch'])
    # Current credentials, remote deduplication and transcripts take precedence.
    # Never bring a retired binding, old HTTP token or old ledger back online.
    old_jobs = check_auxiliary(old, protector)
    check_auxiliary(live, protector)
    out = stage/'profile'
    out.mkdir()
    for file in live.rglob('*'):
        if file.name in ('configuration.dpapi','sessions.sqlite3','wechat-jobs.sqlite3'):
            dest = out/file.relative_to(live)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file,dest)
    # Preserve historical transcripts in inactive, separately retired generations.
    for file in old.rglob('sessions.sqlite3'):
        key = hashlib.sha256((historic.name + file.relative_to(old).as_posix()).encode()).hexdigest()[:32]
        dest = out/'ai-assistant'/('epoch-'+key)/file.name
        if not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file,dest)
    require(old_jobs <= check_auxiliary(out, protector, retire=True), 'remote_evidence_missing')
    epoch = plan['epoch']
    require(not (out/'ai-assistant'/('epoch-'+epoch)).exists())
    candidate = out/('calendar-'+epoch+'.sqlite3')
    shutil.copyfile(old/old_state['database'],candidate)
    prepare_database(candidate, live/live_state['database'], epoch)
    with closing(sqlite3.connect(candidate)) as db:
        require(db.execute('PRAGMA journal_mode=DELETE').fetchone()[0] == 'delete')
    shell = historic/'shell/compact-window.json'
    if shell.exists():
        (stage/'shell').mkdir()
        shutil.copyfile(shell,stage/'shell'/shell.name)
    return dict(format=1,state='ACTIVE',operation='downgrade',epoch=epoch,
                journal_epoch=epoch,database=candidate.name,identity=inspect_database(candidate),
                previous_epoch=live_state['epoch'],protection_snapshot=current.name,
                restored_from=historic.name)


def _external_guard(root, historic, *protections):
    # 0.17 can accept the same external ID under a newly paired grant.
    # Missing historical observations cannot be inferred from today's folder.
    if historic['source'].get('version') != '0.17.0':
        return
    require(external_history_clear(root) and all(
        doc.get('external_history_clear') is True for doc in (historic, *protections)),
        'external_history_rescue_only')


def restore(manager, snapshot, archive, installation, *, confirmed=False, resume=False):
    """No program copying or launch. Resume re-derives all output from sealed inputs."""
    require(confirmed, 'explicit_confirmation_required')
    root = manager.root
    installation = Path(installation).resolve(strict=True)
    require(root != installation and root not in installation.parents and installation not in root.parents)
    require(snapshot == Path(snapshot).name, 'invalid_snapshot')
    historic = root/FOLDER/snapshot
    protector = UserProtection()
    with reserve_installation(), manager.lease() as lease:
        original = manager._read()
        doc = verify_snapshot(historic, root)
        require(doc['storage']['engine'] == 'sqlite', 'json_rescue_only')
        require(doc['storage']['schema']==1,'historical_schema_required')
        authenticate(doc, protector)
        _external_guard(root,doc)
        verify_package(archive, doc['source'], installation)
        if resume:
            require(original.get('operation') == 'downgrade' and original['state'] == 'RECOVERY_REQUIRED')
            plan = json.loads(protector.decrypt(bytes.fromhex(original['sealed_plan'])))
            require(plan['profile'] == _profile_id(root) and plan['snapshot'] == snapshot)
            current = root/FOLDER/plan['protection']
            guard = original
        else:
            require(original['state'] == 'ACTIVE' and manager.update_source()[1], 'active_sqlite_required')
            require(original.get('restored_from') != snapshot, 'already_restored')
            current = create_snapshot(manager,lease,'before-downgrade')
            plan = dict(snapshot=snapshot, protection=current.name, profile=_profile_id(root), epoch=uuid.uuid4().hex)
            guard = dict(format=1, state='RECOVERY_REQUIRED', operation='downgrade',
                         sealed_plan=protector.encrypt(json.dumps(plan).encode()).hex())
        protection = verify_snapshot(current,root)
        if protection['storage']['schema']==2:
            require(doc['source']['version']=='0.17.0','time_downgrade_target')
        _external_guard(root,doc,protection)
        require(protection['purpose']=='before-downgrade')
        size = sum(f['size'] for d in (doc,protection) for f in d['files'].values())
        require(shutil.disk_usage(root).free >= size*3 + 16*1024**2, 'insufficient_recovery_space')
        with tempfile.TemporaryDirectory(prefix='.offline-',dir=root) as temp:
            stage = Path(temp)
            final = _prepare(stage,historic,current,plan,protector)
            manager.checkpoint('prepared')
            _external_guard(root,doc,protection)
            verify_snapshot(current,root)
            verify_snapshot(historic,root)
            require(manager._read() == original)
            if not resume:
                require(not manager._path(final['database']).exists())
                manager._write(guard)
            # Never unlink, relocate or clear the guard or the existing witness.
            files = {}
            for source in sorted(stage.rglob('*')):
                if not source.is_file():
                    continue
                name = source.relative_to(stage).as_posix()
                require(not name.endswith(('-wal','-shm','-journal')))
                require(manager._read() == guard)
                dest = _target(root,name)
                files[dest] = digest(source)
                _publish(source,dest)
                manager.checkpoint('placed:'+name)
            require(all(digest(path)==value for path,value in files.items()))
            require(inspect_database(root/final['database']) == final['identity'])
            manager.validate_desktop_state(final,sqlite=True)
            verify_package(archive,doc['source'],installation)
            manager.checkpoint('verified')
            _external_guard(root,doc,protection)
            require(manager._read() == guard)
            manager._write(final)
            return current


def main():
    parser = argparse.ArgumentParser(description='离线恢复到已独立解压并核验的历史版本。不会安装或启动程序。')
    parser.add_argument('--snapshot', required=True, help='当前档案下的快照目录名')
    parser.add_argument('--archive', required=True, type=Path)
    parser.add_argument('--installation', required=True, type=Path)
    parser.add_argument('--resume', action='store_true')
    args = parser.parse_args()
    root = profile_root()
    print('档案',root,'历史快照',args.snapshot,'历史安装',args.installation)
    print('快照后的新增及修改将不再显示，删除项可能重新出现。保留当前保护副本，不合并数据。')
    print('请退出所有客户端。恢复后远程、HTTP、提醒和简报暂停，必须人工复核后再启用。')
    require(args.snapshot == Path(args.snapshot).name, 'invalid_snapshot')
    version = verify_snapshot(root/FOLDER/args.snapshot,root)['source']['version']
    require(version in ('0.15.0','0.17.0'),'unverified_release_identity')
    if input(f'确认请键入 RESTORE {version} > ') != f'RESTORE {version}':
        return
    require(root.is_dir())
    saved = restore(StorageLifecycle(root,existing_only=True),args.snapshot,args.archive,args.installation,
                    confirmed=True,resume=args.resume)
    print('已完成档案交接，请仅使用上述已核验的历史安装。保护点',saved)


if __name__ == '__main__':
    main()
