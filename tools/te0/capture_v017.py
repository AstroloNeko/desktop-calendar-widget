"""Capture to build/ only. Never rewrite the reviewed fixture from current source."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
from zipfile import ZipFile

from PyInstaller.archive.readers import CArchiveReader

repo = Path(__file__).resolve().parents[2]
out = repo / 'build/te1'
out.mkdir(exist_ok=True, parents=True)
archive = Path(sys.argv[1]).resolve(strict=True)
with archive.open('rb') as stream:
    if hashlib.file_digest(stream, 'sha256').hexdigest() != '2ce7bc1a8755647e5aef945f8a9138b1dd43dec21f1073aa8d8c7dcb7ae4b9fa':
        raise ValueError("Not the approved v0.17.0 ZIP")
    stream.seek(0)
    with ZipFile(stream) as package:
        binary = package.read('DesktopCalendar/_internal/CalendarRuntime/CalendarRuntime.exe')

with tempfile.TemporaryDirectory(dir=out) as root:
    for key in ('APPDATA', 'LOCALAPPDATA', 'TEMP', 'TMP', 'USERPROFILE'):
        folder = Path(root) / key
        folder.mkdir()
        os.environ[key] = str(folder)
    tempfile.tempdir = os.environ['TEMP']
    exe = Path(root) / 'CalendarRuntime.exe'
    exe.write_bytes(binary)
    pyz = CArchiveReader(str(exe)).open_embedded_archive('PYZ.pyz')

    class Frozen:
        def find_spec(self, name, path=None, target=None):
            if name in pyz.toc and (name.startswith("desktop_calendar") or (repo / (name + ".py")).is_file()):
                return importlib.util.spec_from_loader(name, self, is_package=pyz.toc[name][0] == 1)

        def create_module(self, spec):
            return None

        def exec_module(self, module):
            module.__file__ = str(exe.parent / (module.__name__ + '.py'))
            exec(pyz.extract(module.__name__), module.__dict__)

    loader = Frozen()
    sys.meta_path.insert(0, loader)
    sys.path.insert(0, str(repo / "tests"))
    from time_v017_reference import sample
    data = sample()
    for name in ('calendar_core', 'desktop_calendar.bridge_projection', 'desktop_calendar.reminders.reminder_engine',
                 'desktop_calendar.storage.sqlite_calendar_repository', 'holiday_data'):
        if sys.modules[name].__loader__ is not loader:
            raise RuntimeError(name)
    (out / 'time_v017.json').write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    print('Frozen reference cases:', len(data))
    if sys.argv[2:] == ['--handoff']:
        from handoff_v017 import rehearse
        rehearse(loader, root)
