"""Offline preflight only. Called by capture_v017 with the verified PYZ loader."""
import hashlib
import io
import json
from pathlib import Path
import sys
from unittest.mock import patch
from zipfile import ZipFile


def rehearse(loader, root):
    from calendar_core import DATA_DIR, Event, Store
    from desktop_calendar.storage.calendar_storage_lifecycle import StorageLifecycle, inspect_database
    from desktop_calendar.updates import update_manager as u, update_storage_guard as guard
    from desktop_calendar.updates.update_payload import PayloadError

    if not __debug__ or DATA_DIR != Path(root) / 'APPDATA/DesktopCalendar':
        raise RuntimeError('isolation required')
    for module in (u, guard, sys.modules[StorageLifecycle.__module__],
                   sys.modules[u.stage_verified_updater.__module__]):
        assert module.__loader__ is loader
    assert u.__version__ == '0.17.0'
    manager = StorageLifecycle(DATA_DIR, existing_only=True)
    epoch = '1' * 32
    db = DATA_DIR / ('calendar-' + epoch + '.sqlite3')
    with manager.lease():
        store = Store(db)
        try:
            store._commit_fields(events=[Event('test', 'Test', '2027-01-01T00:00')])
        finally:
            store.repository.close()
        manager.witness.write_bytes(b'Native SQLite profile initialization v1\n')
        state = dict(format=1, state='ACTIVE', epoch=epoch, operation='initialize',
                     database=db.name, identity=inspect_database(db))
        manager._write(state)

    def files():
        return {p.name: hashlib.sha256(p.read_bytes()).digest() for p in DATA_DIR.iterdir()}

    def offline(url, *args):
        stream = io.BytesIO(responses[url])
        stream.headers = {}
        return stream

    assert manager.update_source() == (db, True)
    baseline = files()
    version = '0.18.0'
    # Inert bytes satisfy the released stager's magic check. Never run a payload.
    stub = b'MZ TE-1 synthetic, not an executable'
    for case in ('handoff', 'bad_hash', 'new_list', 'extra_field', 'state_changed'):
        cap = guard.capabilities(version)
        if case == 'new_list':
            cap['sqlite_schemas'] = [1, 2]
        if case == 'extra_field':
            cap['target'] = 2
        data = io.BytesIO()
        with ZipFile(data, 'w') as z:
            for name, content in {
                'DesktopCalendar.exe': b'test', '_internal/fixture': b'test',
                'app-version.txt': version, 'DesktopCalendarUpdater.exe': stub,
                'storage-capabilities.json': json.dumps(cap),
                'storage-transition.json': json.dumps(dict(format=1, application_version=version,
                    readable=[1, 2], writable=[2], transitions=[[1, 2]], lifecycle=1))
            }.items():
                z.writestr('DesktopCalendar/' + name, content)
        payload = data.getvalue()
        sha = '0'*64 if case == 'bad_hash' else hashlib.sha256(payload).hexdigest()
        responses = {u.LATEST_RELEASE_API: json.dumps(dict(tag_name='v'+version,
                     assets=[dict(name=n, browser_download_url='offline:'+n)
                             for n in (u.RELEASE_ASSET_NAME, u.CHECKSUM_ASSET_NAME)])).encode(),
                     'offline:'+u.RELEASE_ASSET_NAME: payload,
                     'offline:'+u.CHECKSUM_ASSET_NAME: (sha+'  '+u.RELEASE_ASSET_NAME).encode()}
        with patch.object(u, '_request', offline):
            info = u.check_for_update()
            assert info.version == version and u.is_newer_version(version)
            try:
                archive = u.download_update(info)
            except u.UpdateError:
                assert case == 'bad_hash' and files() == baseline
                print(case, 'download rejected')
                continue
        assert case != 'bad_hash' and archive.read_bytes() == payload
        if case == 'state_changed':
            with manager.lease():
                manager._write(dict(state, state='RECOVERY_REQUIRED'))
        before = files()
        try:
            result = u.stage_verified_updater(archive)
        except PayloadError as exc:
            assert case in ('new_list','extra_field','state_changed'), exc
            print(case, 'staging rejected')
        else:
            assert case == 'handoff' and result.read_bytes() == stub
            print(case, 'staged inert bytes')
        assert files() == before
        if case == 'state_changed':
            with manager.lease():
                manager._write(state)
        assert files() == baseline
