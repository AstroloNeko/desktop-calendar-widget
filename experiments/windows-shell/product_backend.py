"""Packaged stdio entry. Storage authority is selected by desktop startup."""
import os
from pathlib import Path
import sys

from backend import serve
from calendar_core import DATA_FILE
from notification_backend import WindowsNotificationBackend


if __name__ == '__main__':
    if sys.argv[1:] != ['--stdio'] or not getattr(sys, 'frozen', False) or sys.stdin.isatty():
        raise SystemExit(2)
    install = Path(sys.executable).resolve().parents[2]
    window = install / 'DesktopCalendar.exe'
    if not window.is_file():
        raise SystemExit('找不到配套的桌面月历程序。')
    native = WindowsNotificationBackend(Path(sys._MEIPASS), DATA_FILE, executable=window)
    with os.fdopen(os.dup(1), 'wb') as protocol:
        os.dup2(2, 1)
        try:
            serve(None, sys.stdin.buffer, protocol, notification_backend=native)
        finally:
            native.close()
