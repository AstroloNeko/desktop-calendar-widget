from pathlib import Path
import shutil


def portable_install(directory):
    directory = Path(directory)
    assets = directory / '_internal' / 'assets'
    assets.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(Path(__file__).resolve().parents[1]/'assets/calendar.ico', assets/'calendar.ico')
    (directory/'DesktopCalendarUpdater.exe').write_bytes(b'synthetic updater')
    return directory
