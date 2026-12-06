"""Identify a portable Desktop Calendar installation without executing it."""
import hashlib
from pathlib import Path
import stat


# Shipped with the Tk installer since 3b4c909 and in the Electron runtime.
_ICON_SHA256 = '4be7b37d6cddcd86d507956169f2f5caa1e0e331c3d333b15ab58167c75b7ec5'
_ICONS = ('_internal/assets/calendar.ico',
          '_internal/CalendarRuntime/_internal/assets/calendar.ico')


def _local_file(root, relative):
    path = root / relative
    try:
        for part in (path, *path.parents):
            info = part.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                return False
            if part == root:
                break
        return path.is_file()
    except FileNotFoundError:
        return False


def installation_target(directory):
    root = Path(directory).absolute()
    if any(_local_file(root, filename) for filename in ('DesktopCalendar.exe','DesktopCalendarUpdater.exe')):
        for relative in _ICONS:
            if _local_file(root, relative):
                with (root / relative).open('rb') as stream:
                    content = stream.read(17320)
                if hashlib.sha256(content).hexdigest() == _ICON_SHA256:
                    return root.resolve()
    raise ValueError('无法确认该目录属于桌面月历。请选择原月历安装目录，或在新的空目录解压发行包。')
