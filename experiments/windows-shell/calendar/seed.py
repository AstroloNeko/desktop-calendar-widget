"""Create a new disposable Phase 3 SQLite profile, never open an existing one."""
from datetime import date, timedelta
from pathlib import Path
import argparse
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from calendar_core import Event, EventCategory, RoutineItem
from desktop_storage_startup import StartupOptions, open_desktop_storage


def fixture(count):
    base = date(2026, 8, 1)
    events = []
    categories = [EventCategory('cat-work', '实验项目', '#6273D9')]
    for i in range(count):
        day = base + timedelta(days=i%28 if i < max(12,count//3) else -(i%180+1))
        events.append(Event(id=f'perf-evt-{i}', title=f'合成事项 {i:04d} · 方案评审与对齐',
            due=f'{day}T{8+i%10:02}:{i*15%60:02}', event_type='ddl' if i%7==0 else 'urgent' if i%11==0 else 'general',
            duration_days=i%4+1, skip_non_working_days=i%5==0, end_as_ddl=i%7!=0 and i%9==0 and i%4!=0,
            done=i%6==0, reminder=None, color='#6273D9', category_id='cat-work' if i%4!=3 else None,
            color_mode='inherit' if i%4!=3 else 'override'))
    routines = [RoutineItem(id='perf-habit',title='实验习惯',created_on=str(base),workdays_only=True,
                            habit_done=['2026-08-04'])]
    return dict(events=events, routines=routines, categories=categories)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('count',type=int,choices=(100,300,1000,10000))
    parser.add_argument('--temporary-parent',type=Path)
    args = parser.parse_args()
    profile = ((args.temporary_parent or Path(tempfile.gettempdir()) /
                f'DesktopCalendarShellLab-Render-{args.count}') / 'bridge-profile')
    profile.mkdir(parents=True, exist_ok=False)
    session = open_desktop_storage(StartupOptions(isolated_directory=profile))
    try:
        session.store._commit_fields(**fixture(args.count))
    finally:
        session.close()
    print(profile)

