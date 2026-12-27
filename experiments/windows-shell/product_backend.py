"""Packaged stdio entry. Storage authority is selected by desktop startup."""
import json
import os
from pathlib import Path
import sys

from backend import serve
from calendar_core import DATA_FILE
from notification_backend import WindowsNotificationBackend
from desktop_storage_startup import prepare_product_storage


def _send(protocol, **message):
    protocol.write(json.dumps(dict(jsonrpc='2.0', **message)).encode() + b'\n')
    protocol.flush()


def _review_json(source, protocol, path):
    _send(protocol, method='storage.review', params={'source': str(path)})
    return source.readline(32) == b'upgrade-sqlite\n'


def _startup_error(protocol, exc):
    code = getattr(exc, 'code', None)
    if code not in ('migration_cancelled', 'directory_busy', 'invalid_source', 'source_changed',
                    'conversion_changed', 'conversion_space', 'recovery_required', 'time_authority'):
        code = 'storage_review_failed'
    _send(protocol, id=0, error={'code': -32000, 'message': code})


def prepare(source, protocol):
    """Private JSON startup exchange with Main. No renderer RPC or path input."""
    try:
        prepare_product_storage(lambda path: _review_json(source, protocol, path))
    except Exception as exc:
        _startup_error(protocol, exc)
        return False
    _send(protocol, id=0, result=True)
    return True


def serve_desktop(source, protocol, *, executable=None, isolated_directory=None, zone=None,
                  time_delivery=None, time_protection=None, time_chat=None, review_upgrade=False,
                  time_channels=None):
    """Select the owner once, before reading any renderer requests."""
    frozen = getattr(sys, 'frozen', False)
    if isolated_directory is not None:
        # Only in-process source fixtures may opt into upgrade review.
        if frozen or executable is not None or not zone:
            raise ValueError('isolated_copy_required')
        def confirm(info):
            _send(protocol, method='storage.timeReview', params=dict(source=str(info.path),
                                                                    revision=info.revision))
            return source.readline(32) == b'upgrade-time-v2\n'

        admitted = False
        def ready():
            nonlocal admitted
            admitted = True
            _send(protocol, id=0, result=True)

        session = dict(confirm=None, zone=zone)
        if review_upgrade is True:
            session.update(confirm=confirm, review_json=lambda path: _review_json(source, protocol, path))
        try:
            return serve(isolated_directory, source, protocol, time_session=session,
                         time_delivery=time_delivery, time_protection=time_protection, time_chat=time_chat,
                         on_ready=ready if review_upgrade is True else None, time_channels=time_channels)
        except Exception as exc:
            if admitted or review_upgrade is not True:
                raise
            _startup_error(protocol, exc)
            return
    if (not frozen or executable is None or zone is not None or time_delivery is not None or review_upgrade is not False
            or time_protection is not None or time_chat is not None or time_channels is not None):
        raise ValueError('invalid_desktop_startup')
    native = WindowsNotificationBackend(Path(sys._MEIPASS), DATA_FILE, executable=executable)
    try:
        return serve(None, source, protocol, notification_backend=native)
    finally:
        native.close()


if __name__ == '__main__':
    if sys.argv[1:] not in (['--stdio'], ['--desktop-stdio']) or not getattr(sys, 'frozen', False) or sys.stdin.isatty():
        raise SystemExit(2)
    install = Path(sys.executable).resolve().parents[2]
    window = install / 'DesktopCalendar.exe'
    if not window.is_file():
        raise SystemExit('找不到配套的桌面月历程序。')
    with os.fdopen(os.dup(1), 'wb') as protocol:
        os.dup2(2, 1)
        if sys.argv[1] == '--desktop-stdio' and not prepare(sys.stdin.buffer, protocol):
            raise SystemExit(0)
        serve_desktop(sys.stdin.buffer, protocol, executable=window)
