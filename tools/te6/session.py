"""Disposable editor session. Never takes a profile, migration source or credentials."""
from pathlib import Path
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(root), str(root/'experiments'/'windows-shell')]
from backend import serve
from desktop_calendar.storage.calendar_storage_lifecycle import StorageLifecycle

if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='calendar-editor-') as tmp:
        directory = Path(tmp)/'synthetic'
        manager = StorageLifecycle(directory, isolated=True)
        with manager.lease():
            manager._initialize_desktop()
        serve(directory, sys.stdin.buffer, sys.stdout.buffer,
              time_session=dict(confirm=lambda _:True, zone='Asia/Shanghai'))
