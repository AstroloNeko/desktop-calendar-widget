"""Fail closed before launching a payload updater on managed SQLite profiles."""
import json
import os
import re
from pathlib import Path
import zipfile
from desktop_calendar.storage.authority_state import LifecycleError


def profile_root():
    return Path(os.getenv('APPDATA', str(Path.home()))) / 'DesktopCalendar'


def capabilities(version):
    return dict(format=1, application_version=version, sqlite_schemas=[1], storage_lifecycle=1, restore_epochs=True)


def uses_time_storage(version):
    """The compiled application version selects the owner, never a profile or environment flag."""
    if not isinstance(version, str) or not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', version):
        raise LifecycleError('invalid_application_version')
    return tuple(map(int, version.split('.'))) >= (0, 18, 0)


def release_metadata(version):
    """Preserve the exact v1 updater contract and add the separate transition declaration."""
    files = {'app-version.txt': version, 'storage-capabilities.json': json.dumps(capabilities(version))}
    if uses_time_storage(version):
        files['storage-transition.json'] = json.dumps(transition(version))
    return files


def validate_capabilities(data, version):
    try:
        value = json.loads(data)
        if not re.fullmatch(r'\d+\.\d+\.\d+', version.strip()) or not isinstance(value, dict) or type(value.get('format')) is not int or type(value.get('storage_lifecycle')) is not int or value != capabilities(version.strip()):
            raise ValueError()
    except (ValueError, TypeError):
        raise LifecycleError('更新包不具备当前 SQLite 生命周期兼容能力，已拒绝安装旧版。') from None


def managed_state(root):
    try:
        Path(root).stat()
    except FileNotFoundError:
        return False
    from desktop_calendar.storage.calendar_storage_lifecycle import StorageLifecycle
    _, sqlite = StorageLifecycle(root, existing_only=True).update_source()
    return sqlite


def transition(version):
    return dict(format=1,application_version=version,readable=[1,2],writable=[2],
                transitions=[[1,2]],lifecycle=1,backup=3,restore=[1,2,3])


def _transition(raw,version):
    try:
        version = version.strip()
        expected = json.dumps(transition(version),sort_keys=True)
        if (len(raw)>4096 or not uses_time_storage(version)
                or json.dumps(json.loads(raw),sort_keys=True) != expected):
            raise ValueError
    except (TypeError,ValueError):
        raise LifecycleError('storage_transition_invalid') from None


def check_archive(archive, root=None):
    root = root if root is not None else profile_root()
    if not managed_state(root): return
    from desktop_calendar.storage.authority_state import read_authority_state
    time_schema = read_authority_state(root).get('operation') == 'time_upgrade'
    try:
        with zipfile.ZipFile(archive) as package:
            cap = 'DesktopCalendar/storage-capabilities.json'
            ver = 'DesktopCalendar/app-version.txt'
            if any(package.namelist().count(name) != 1 or package.getinfo(name).file_size > 4096 for name in (cap, ver)):
                raise ValueError()
            version = package.read(ver).decode('ascii')
            validate_capabilities(package.read(cap), version)
            key = 'DesktopCalendar/storage-transition.json'
            if time_schema or key in package.namelist() or uses_time_storage(version.strip()):
                if package.namelist().count(key)!=1 or package.getinfo(key).file_size>4096:
                    raise LifecycleError('storage_transition_required')
                _transition(package.read(key),version)
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as exc:
        raise LifecycleError('无法确认更新包支持 SQLite，未启动更新器；请勿回退旧版。') from exc


def check_directory(source, *, time_schema=False):
    try:
        version = (source/'app-version.txt').read_text(encoding='ascii')
        validate_capabilities((source/'storage-capabilities.json').read_bytes(),version)
        marker = source/'storage-transition.json'
        if time_schema or marker.exists() or uses_time_storage(version.strip()):
            _transition(marker.read_bytes(),version)
        return version.strip()
    except OSError as exc:
        raise LifecycleError('更新包缺少 SQLite 兼容声明，已拒绝安装。') from exc
