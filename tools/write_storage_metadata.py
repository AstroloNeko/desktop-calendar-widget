"""Write and verify release declarations in a newly assembled application tree."""
from pathlib import Path
import sys

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from desktop_calendar.updates.update_storage_guard import check_directory, release_metadata
from version import __version__


def write(folder, version):
    files = release_metadata(version)
    if not (folder / 'DesktopCalendar.exe').is_file() or not (
            folder / '_internal/CalendarRuntime/CalendarRuntime.exe').is_file():
        raise ValueError('incomplete application tree')
    for name, value in files.items():
        with (folder / name).open('x', encoding='ascii') as stream:
            stream.write(value + '\n')
    if check_directory(folder) != version:
        raise ValueError('inconsistent application version')


if __name__ == '__main__':
    if len(sys.argv) != 3 or sys.argv[2] != __version__:
        raise SystemExit('build version changed')
    write(Path(sys.argv[1]), __version__)
