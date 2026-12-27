"""Disposable editor session. Never takes a profile, migration source or credentials."""
from pathlib import Path
import sys
import tempfile
from contextlib import closing

root = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(root), str(root/'experiments'/'windows-shell')]
from datetime import datetime, timedelta
from product_backend import serve_desktop
from calendar_core import Event, Store
from desktop_calendar.time_runtime import TimeRuntime
from desktop_calendar.time_editor import prepare
from desktop_calendar.time_contract import _zone
from desktop_storage_startup import StartupOptions
from desktop_calendar.storage.calendar_storage_lifecycle import StorageLifecycle

def sample_week(runtime):
    zone = 'Asia/Shanghai'
    today = datetime.now(_zone(zone)).date()
    monday = today - timedelta(days=today.weekday())
    changes = {}

    def day(i):
        return (monday + timedelta(days=i)).isoformat()

    blue, purple, green, ochre, pink = '#467CD9','#8961D2','#269780','#CC8126','#D25B83'

    def add(title, color, first, last=None, *, busy=False, start=None, end=None, urgent=False, ddl=False):
        last = first if last is None else last
        place = dict(kind='date', startDate=day(first), endDate=day(last))
        if start:
            place = dict(kind='timed', availability='busy',
                         start=dict(local=day(first)+'T'+start,zone=zone),
                         end=dict(local=day(last)+'T'+end,zone=zone))
        elif busy:
            place.update(kind='allDay', availability='busy')
        data = dict(title=title, placement=place, estimateMinutes=None,
                    priority='urgent' if urgent else 'general',
                    deadline=dict(mode='linked_end' if ddl else 'none'))
        record = prepare(None, data, runtime.policy)
        record.fields['color'] = color
        changes[record.fields['id']] = record

    add('实验报告 · 整理与撰写', purple, 0, 4, ddl=True)
    add('深圳 · 学术交流', blue, 2, 3, busy=True)
    add('户外徒步', green, 5, busy=True)
    add('寄送样品', ochre, 1, urgent=True)
    add('提交摘要', pink, 4, urgent=True, ddl=True)
    add('整理发票', green, 4)
    add('项目周会', blue, 0, start='09:00', end='10:15')
    add('文献精读', purple, 0, start='14:00', end='15:30')
    add('样品制备', green, 1, start='09:30', end='11:45')
    add('回电', ochre, 1, start='10:30', end='11:15', urgent=True)
    add('开幕报告', blue, 2, start='09:00', end='10:30')
    add('海报交流', purple, 2, start='14:30', end='16:00')
    add('圆桌讨论', green, 3, start='10:00', end='11:30')
    add('返程高铁', blue, 3, start='15:00', end='16:45')
    add('组内复盘', pink, 4, start='13:00', end='14:30')
    add('夜间观测', purple, 5, 6, start='23:00', end='01:00')
    add('午餐约会', ochre, 6, start='11:30', end='13:00')
    runtime.apply(changes,cursor=runtime.request('subscribe',{})['cursor'],operation='te6-demo-week')


def offline_channels():
    """Only for the offscreen review fixture. Never construct native or cloud senders."""
    from queue import Queue
    from unittest.mock import Mock
    from desktop_calendar.time_host import DesktopChannels
    sys.path.insert(0, str(root/'tests'))
    from test_calendar_runtime import EphemeralProtection, ScriptedProvider
    def unavailable(*args, **kwargs):
        raise AssertionError('offline only')
    windows = Mock(events=Queue())
    def accept(notice, title, text, actions):
        windows.events.put(('notice_delivery', (notice.key, notice.attempt, 'submitted', '')))
    windows.send.side_effect = accept
    return DesktopChannels(protection=EphemeralProtection(), windows=windows, provider=lambda _:ScriptedProvider([]),
                           client=unavailable, notifications=unavailable, weather=unavailable,
                           check_update=unavailable, bind=unavailable, remote_health=unavailable)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='calendar-editor-') as tmp:
        directory = Path(tmp)/'synthetic'
        manager = StorageLifecycle(directory, isolated=True)
        with manager.lease():
            state = manager._initialize_desktop()
            store = Store(directory/state['database'])
            with closing(store.repository):
                store.create_category('学习', '#5282D2')
                store.create_category('生活', '#36A181')
                today = datetime.now(_zone('Asia/Shanghai')).date()
                friday = today + timedelta(days=4-today.weekday())
                store.upsert(Event('legacy-book','图书馆还书',friday.isoformat()+'T00:00',
                                   has_time=False, color='#5282D2'))
        host = sys.argv[1:] == ['--host-smoke']
        if host or sys.argv[1:] == ['--upgrade-smoke']:
            # Only the disposable v1 fixture above is eligible. The real desktop
            # admission protocol must finish before either window can read it.
            serve_desktop(sys.stdin.buffer, sys.stdout.buffer, isolated_directory=directory,
                          zone='Asia/Shanghai', review_upgrade=True, time_channels=offline_channels() if host else None)
            sys.exit(0)
        # Finish and release the synthetic writer before starting the interactive owner.
        with TimeRuntime.open(StartupOptions(directory), confirm=lambda _:True,
                              zone='Asia/Shanghai', notify=lambda *_:None) as runtime:
            sample_week(runtime)
        serve_desktop(sys.stdin.buffer, sys.stdout.buffer, isolated_directory=directory, zone='Asia/Shanghai')
