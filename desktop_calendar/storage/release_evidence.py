"""Trusted package evidence for offline downgrade. Never trust a digest from the profile."""
import hashlib
import json
from pathlib import Path
import stat
import zipfile

from desktop_calendar.storage.authority_state import LifecycleError

# Release record docs/releases/v0.15.0.md, independent of the caller and snapshot.
RELEASE = '0.15.0'
TIME_BASE = '0.17.0'
TIME_SHA256 = '2ce7bc1a8755647e5aef945f8a9138b1dd43dec21f1073aa8d8c7dcb7ae4b9fa'
EXTRA = ('dcal/', 'resources/helpers/', 'DesktopCalendarRepair.exe')
ZIP_SHA256 = 'b17fa661da8b5a4c244cc232f383521d16a042f7fbd1701ec4ee548bed7eacdf'
CORE = ('DesktopCalendar.exe', 'DesktopCalendarUpdater.exe',
        '_internal/CalendarRuntime/CalendarRuntime.exe')
APP = 'resources/app/'


def require(value, error='unverified_release_identity'):
    if not value:
        raise LifecycleError(error)


def _hash(stream):
    return hashlib.file_digest(stream, 'sha256').hexdigest()


def components(root, version=None):
    """Include all unpacked application resources, even unexpected entry overrides."""
    result = {}
    def collect(path):
        try:
            info = path.lstat()
        except FileNotFoundError:
            return
        require(not getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
        if stat.S_ISDIR(info.st_mode):
            for item in path.iterdir():
                collect(item)
        else:
            require(stat.S_ISREG(info.st_mode))
            with path.open('rb') as stream:
                result[path.relative_to(root).as_posix()] = _hash(stream)
    extra = EXTRA if version==TIME_BASE else ()
    for name in (*CORE, APP, 'resources/app.asar', 'resources/app.asar.unpacked', *extra):
        path = root / name
        require(path.parent.resolve() == path.parent.absolute())
        collect(path)
    return result


def _selected(name):
    return name in CORE or name.startswith(APP) or name == 'resources/app.asar' or name.startswith('resources/app.asar.unpacked/')


def verify_package(archive, source, installation=None):
    """Optionally require a clean, separately extracted target tree before activation."""
    version = source.get('version')
    require(version in (RELEASE,TIME_BASE) and source.get('kind') == CORE[0] and source.get('components'))
    expected = {}
    with Path(archive).open('rb') as stream:
        require(_hash(stream) == (TIME_SHA256 if version==TIME_BASE else ZIP_SHA256))
        stream.seek(0)
        with zipfile.ZipFile(stream) as package:
            for item in package.infolist():
                if item.is_dir():
                    continue
                require(item.filename.startswith('DesktopCalendar/'))
                name = item.filename[len('DesktopCalendar/'):]
                with package.open(item) as entry:
                    expected[name] = _hash(entry)
    require(source['components'] == {k:v for k,v in expected.items() if _selected(k) or
            (version==TIME_BASE and k.startswith(EXTRA))}
            and source['sha256'] == expected[CORE[0]])
    if installation is not None:
        # No stale native code, injected JS or partially extracted files.
        actual = {}
        def walk(directory):
            for path in directory.iterdir():
                info = path.lstat()
                require(not getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
                if stat.S_ISDIR(info.st_mode):
                    walk(path)
                else:
                    require(stat.S_ISREG(info.st_mode))
                    with path.open('rb') as stream:
                        actual[path.relative_to(installation).as_posix()] = _hash(stream)
        walk(installation)
        require(actual == expected, 'historical_install_mismatch')


def attest(manifest):
    """Additional local origin evidence, not a substitute for the pinned release."""
    data = json.dumps(manifest, sort_keys=True, allow_nan=False).encode()
    return b'DesktopCalendar/upgrade-origin/1\0' + hashlib.sha256(data).digest()


def authenticate(manifest, protector):
    body = dict(manifest)
    proof = body.pop('origin_dpapi', None)
    require(proof and protector.decrypt(bytes.fromhex(proof)) == attest(body),
            'missing_or_invalid_snapshot_origin')
