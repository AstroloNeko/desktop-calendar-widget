"""Create a fresh, paired PERF-002 run directory without starting either UI."""
import argparse
import hashlib
import json
from pathlib import Path
import runpy
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from desktop_storage_startup import StartupOptions, open_desktop_storage


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('count', type=int, choices=(100, 300, 1000, 10000))
    parser.add_argument('run', help='New directory name under build/perf002/runs')
    args = parser.parse_args()
    if not args.run.isascii() or not args.run.replace('-', '').isalnum():
        parser.error('use an ASCII run name containing letters, digits or hyphens')
    run = ROOT / 'build' / 'perf002' / 'runs' / args.run
    run.mkdir(parents=True, exist_ok=False)
    fixture = runpy.run_path(str(ROOT / 'experiments/windows-shell/calendar/seed.py'))['fixture']
    seed = run / 'seed'
    session = open_desktop_storage(StartupOptions(isolated_directory=seed))
    try:
        store = session.store
        prefs = dict(store.settings, theme='slate', global_view_hotkey='', assistant_hotkey='',
                     opacity=1.0, agenda_open=True, global_display_mode='flow',
                     web_global_view='flow', native_reminders={
                         'windows': False, 'qq': False,
                         'brief': {'enabled': False, 'evening_enabled': False},
                     })
        store._commit_fields(preference_updates=prefs, **fixture(args.count))
    finally:
        session.close()

    lab = run / 'electron-temp' / f'DesktopCalendarShellLab-Agent-Render-{args.count}'
    shutil.copytree(seed, run / 'tk-profile')
    shutil.copytree(seed, lab / 'bridge-profile')
    database = next(seed.glob('calendar-*.sqlite3'))
    with database.open('rb') as source:
        digest = hashlib.file_digest(source, 'sha256').hexdigest()
    (run / 'fixture.json').write_text(json.dumps(dict(
        count=args.count, month='2026-08', theme='slate', database=database.name,
        sha256=digest,
    ), indent=2), encoding='utf-8')
    print(run)


if __name__ == '__main__':
    main()
