"""Packaged stdio entry. Storage authority is selected by desktop startup."""
import json
import os
from pathlib import Path
import sys

from backend import serve
from calendar_core import DATA_FILE
from notification_backend import WindowsNotificationBackend
from desktop_storage_startup import prepare_product_storage


def prepare(source, protocol):
    """One private startup exchange with Main. No renderer RPC or path input."""
    def send(**message):
        protocol.write(json.dumps(dict(jsonrpc='2.0', **message)).encode() + b'\n')
        protocol.flush()

    def confirm(path):
        send(method='storage.review', params={'source': str(path)})
        return source.readline(32) == b'upgrade-sqlite\n'

    try:
        prepare_product_storage(confirm)
    except Exception as exc:
        code = getattr(exc, 'code', None)
        if code not in ('migration_cancelled', 'directory_busy', 'invalid_source', 'source_changed'):
            code = 'storage_review_failed'
        send(id=0, error={'code': -32000, 'message': code})
        return False
    send(id=0, result=True)
    return True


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
        native = WindowsNotificationBackend(Path(sys._MEIPASS), DATA_FILE, executable=window)
        try:
            serve(None, sys.stdin.buffer, protocol, notification_backend=native)
        finally:
            native.close()
