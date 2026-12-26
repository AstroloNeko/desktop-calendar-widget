"""Leased, isolated composition for the Electron experiment. No GUI imports."""
from calendar import Calendar
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
import logging
from pathlib import Path
import re
import threading
from uuid import uuid4

from calendar_core import Event
from desktop_preferences import normalize_theme_name
from desktop_calendar import bridge_editor, bridge_settings, quick_memos
from desktop_calendar.bridge_projection import CalendarProjection
from desktop_calendar.bridge_workspace import WorkspaceProjection
from calendar_runtime import HeadlessRuntime
from calendar_flow_layout import build_calendar_flow_layout
from timeline_model import build_month_timeline
from desktop_storage_startup import StartupOptions, open_desktop_storage
from desktop_calendar.assistant.calendar_chat_tools import ChatError


class BridgeRuntime(HeadlessRuntime):
    def __init__(self, directory, notify, **options):
        startup = StartupOptions(isolated_directory=Path(directory)) if directory is not None else StartupOptions()
        self.session_id = uuid4().hex
        self.pending_binding = None
        self.settings_nonce = uuid4().bytes
        self.sequence = 0
        self.render_view = CalendarProjection()
        self.workspace = WorkspaceProjection()
        self.search_index = None
        from .time_views import ViewCache
        self.time_views = ViewCache()
        self.last_event_change = None
        self.notify = notify
        self._observing = False
        self._wake = threading.Event()
        self._reschedule = threading.Event()
        self._timer = None
        self._reviewed_restore = None
        self.restore_error = None
        self.notice_submissions = None
        self._activation_times = {}
        self.on_notification = lambda action: None
        self.delivery_tests = {}
        self._operation = None
        super().__init__(None, session_factory=lambda: open_desktop_storage(startup), queue_capacity=32, **options)

        import os
        zone = os.environ.get('DESKTOP_CALENDAR_BRIEF_ZONE')
        if zone and self._reminders:
            from .reminders.time_summary import desktop_summary
            self._reminders.delivery.time_brief = lambda at, prefs, slot, private: desktop_summary(
                self._store, at, slot, zone, prefs, private)

    def shell_preferences(self):
        from .bridge_settings import SHELL_KEYS
        return self._call(lambda: {k:v for k,v in self._store.settings.items() if k in SHELL_KEYS})

    def weather_profile(self):
        session = self.storage_session
        return session.manager.root, session.state['epoch'], self.shell_preferences().get('weather_v1')

    def save_shell_preference(self, key, value):
        if key not in ('web_window_geometry','weather_v1'):
            raise ValueError('invalid_settings')
        def persist():
            self._presentation = True
            self._store.save_preferences({key:value})
        self._call(persist)

    def attach_delivery(self, qq, submissions):
        self.notice_submissions = submissions
        self._reminders.delivery.qq = qq

    def reminder_tick(self, now):
        from queue import Empty
        def tick():
            self._presentation = True
            engine = self._reminders
            qq = engine.delivery.qq
            native_events = getattr(engine.backend, 'events', None)
            if native_events is not None:
                for _ in range(32):
                    try:
                        kind, value = native_events.get_nowait()
                    except Empty:
                        break
                    if kind == 'notice_delivery':
                        key, attempt, status, reason = value
                        if key in self.delivery_tests:
                            self.delivery_tests[key] = dict(channel='windows', status=status, detail=reason)
                        else:
                            engine.delivery.acknowledge(key, 'windows', attempt, status, now, reason)
                    elif kind == 'delivery':
                        key, success = value
                        engine.acknowledge(key, success, now)
                    elif kind in ('error', 'status'):
                        engine.error = value if kind == 'error' else ''
                    elif kind == 'native':
                        self._native_activation(value, now)
            for source in ('windows','qq'):
                events = self.notice_submissions if source=='windows' else getattr(qq,'events',None)
                qq_observed = False
                for _ in range(32):
                    if events is None:
                        break
                    try:
                        entry = events.get_nowait()
                    except Empty:
                        break
                    key, attempt, status, reason = (*entry,'submitted','') if source=='windows' else entry
                    if source=='qq':
                        qq_observed = True
                        key=key.removeprefix('brief-test:')
                    if key in self.delivery_tests:
                        self.delivery_tests[key] = {'channel':source,'status':status,'detail':str(reason)}
                    else:
                        engine.delivery.acknowledge(key,source,attempt,status,now,reason)
                if qq_observed:
                    try:
                        engine.remember_qq_capability()
                    except (OSError, ValueError, RuntimeError) as error:
                        engine.error = str(error)
            delay=engine.tick(now)
            return min(delay,1000) if any(v['status']=='pending' for v in self.delivery_tests.values()) else delay
        return self._call(tick)

    def _native_activation(self, value, now):
        from desktop_calendar.reminders.reminder_engine import parse_activation
        from time import monotonic
        kind, arguments = value
        engine = self._reminders
        if kind == 2:
            engine.delivery.acknowledge_tag(arguments.split(':', 1)[0], now, 'Windows 报告通知失败')
            return
        if kind != 1:
            return
        moment = monotonic()
        self._activation_times = {k:t for k,t in self._activation_times.items() if moment-t < 2}
        if arguments in self._activation_times:
            return
        if re.fullmatch(r'batch=[0-9a-f]{64}', arguments):
            if engine.batch_record(arguments[6:]) is not None:
                self._activation_times[arguments] = moment
                self.on_notification(dict(kind='batch', key=arguments[6:]))
            return
        action = parse_activation(arguments)
        if action is None:
            return
        event = self._store.event_by_id(action['event'])
        if event is None or not engine.activation_is_current(event.id, action['plan']):
            return
        self._activation_times[arguments] = moment
        if action['action'] == 'open':
            self.on_notification(dict(kind='event', id=event.id, date=self._store.event_start_date(event).isoformat()))
        else:
            engine.snooze(event.id, action['plan'], int(action['action']), now)

    def start_producers(self, *, remote=False):
        with self._stop_lock:
            if self.state != 'running':
                raise ChatError('service_stopped', '运行时已停止')
            if remote:
                self._core.apply_remote()
            if self._reminders is not None and self._timer is None:
                self._timer = threading.Thread(target=self._schedule, name='bridge-reminders', daemon=True)
                self._timer.start()

    def _schedule(self):
        delay = 0
        while not self._wake.is_set():
            self._reschedule.wait(delay)
            self._reschedule.clear()
            if self._wake.is_set():
                return
            try:
                delay = max(.1, self.reminder_tick(datetime.now()) / 1000)
            except Exception:
                if self._wake.is_set():
                    return
                logging.exception('Reminder tick failed')
                delay = 2

    def stop(self, timeout=10):
        with self._stop_lock:
            if self.state == 'stopped':
                return
            self.state = 'stopping'
            self._wake.set()
            self._reschedule.set()
        if self._timer:
            self._timer.join(timeout)
            if self._timer.is_alive():
                raise ChatError('service_unavailable', '提醒任务尚未退出')
        if self._reminders and self._reminders.delivery.qq:
            qq=self._reminders.delivery.qq
            qq.close()
            if qq.thread:
                qq.thread.join(timeout)
                if qq.thread.is_alive():
                    raise ChatError('service_unavailable','远程提醒仍在退出')
        super().stop(timeout)

    def _close_repository(self):
        """Run on the serial executor after producers drain, still under lease.

        Compare the final cursor before closing the adapter. The session keeps
        the lease through replacement, including journal retirement. Return any
        restore error to the caller only after the normal shutdown path runs.
        """
        if self.storage_session is not None and hasattr(self,'_store'):
            self.final_cursor = self.cursor()
            if self._reviewed_restore is not None:
                backup, fingerprint, cursor = self._reviewed_restore
                self._reviewed_restore = None
                try:
                    if self.final_cursor != cursor:
                        raise ValueError('停止服务期间档案已变化，请重新核对')
                    session = self.storage_session
                    session.store.repository.close()
                    session.manager._restore_locked(backup, True, True, fingerprint)
                except Exception as exc:
                    self.restore_error = exc
        super()._close_repository()

    def stop_and_restore(self, backup, fingerprint, cursor):
        self._reviewed_restore = (backup, fingerprint, cursor)
        self.stop()
        if self.restore_error is not None:
            raise self.restore_error

    def cursor(self):
        return dict(session=self.session_id, seq=self.sequence,
                    revision=asdict(self._store.repository.revision()),
                    epoch=self.storage_session.state.get('epoch'))

    def _event_changed(self, change):
        if change is not None:
            self._hint = change
        super()._event_changed(change)

    def _dispatch(self, function):
        def observe():
            if self._observing:
                return function()
            self._observing = True
            self._hint = self._operation = None
            self._presentation = False
            before = self._store.repository.revision()
            try:
                result = function()
                if isinstance(result, dict) and not self._operation:
                    self._operation = result.get('operation_id')
                return result
            finally:
                self._observing = False
                if not self._store.load_error and self._store.repository.revision() != before:
                    previous = dict(self.cursor(),revision=asdict(before))
                    self.sequence += 1
                    if self._presentation:
                        for cache in (self.workspace,self.render_view):
                            if cache.cursor==previous:
                                cache.cursor=self.cursor()
                    if not self._presentation:
                        self.search_index = None
                    changes = getattr(self._hint, 'changes', (self._hint,))
                    self.last_event_change = changes[0] if len(changes) == 1 and hasattr(changes[0], 'event_id') else None
                    ids = [c.event_id for c in changes if hasattr(c, 'event_id')]
                    self.time_views.invalidate(ids if ids and len(ids)==len(changes) else None)
                    dates = getattr(self._hint, 'affected_dates', ())
                    self.notify(dict(cursor=self.cursor(), type='presentation' if self._presentation else 'events' if ids else 'invalidate',
                                     ids=ids[:100], visibleInvalidated=True, operation=self._operation,
                                     first=min(dates).isoformat() if dates else None,
                                     last=max(dates).isoformat() if dates else None))
        return self.executor(observe)

    def _summary(self, item, day):
        if isinstance(item, Event):
            return dict(id=item.id, title=item.title, type=item.event_type, done=item.done,
                        color=self._store.effective_event_color(item))
        return dict(id=item.id, title=item.title, type='habit', done=item.is_done_on(day))

    def _month(self, day):
        first = Calendar().monthdatescalendar(day.year, day.month)[0][0]
        buckets, ddl = self._store.month_grid_events(first, first + timedelta(days=41))
        model = build_month_timeline(self._store, day.year, day.month)
        layout = build_calendar_flow_layout(model)
        return dict(days={d.isoformat(): [e.id for e in items] for d, items in buckets.items()},
                    deadlines=sorted(d.isoformat() for d in ddl),
                    events={e.id: self._summary(e, d) for d, items in buckets.items() for e in items},
                    blocks=[dict(id=b.item.id, start=b.start_date.isoformat(), end=b.end_date.isoformat(),
                                 lane=b.lane) for week in layout.weeks for b in week.blocks])

    def request(self, method, params):
        return self._call(lambda: self._request(method, params))

    def _request(self, method, p):
        if method in ('timeRange','timeViews','timeSearch'):
            from .time_projection import project
            snapshot = self._store.repository.read_calendar_snapshot()
            cursor = self.cursor()
            if asdict(snapshot['revision']) != cursor['revision']:
                raise ValueError('stale_cursor')
            if method!='timeRange':
                from .time_contract import _check, _shape
                _shape(p, ('cursor','zone','page','text') if method=='timeSearch'
                       else ('cursor','zone','page','date','mode'))
                _check(p['cursor']==cursor,'stale_cursor')
                if method=='timeSearch':
                    return self.time_views.search(snapshot,cursor,p['zone'],p['text'],p['page'])
                return self.time_views.read(snapshot,cursor,p['date'],p['mode'],p['zone'],p['page'])
            return project(snapshot, p, cursor)
        if method in quick_memos.METHODS:
            import sqlite3
            try:
                return quick_memos.request(self, method, p)
            except (sqlite3.Error, OSError):
                raise quick_memos.MemoError('memo_storage_error') from None
        fields = {'health': (), 'subscribe': (), 'month': ('date',), 'day': ('date',),
                  'workspace': ('date','mode','filter','page'), 'workspaceState': (), 'setDisplay': ('mode','cursor'),
                  'setSidebar': ('width','open','cursor'),
                  'workspaceSearch': ('text',),
                  'renderMonth': ('date','page'), 'renderEvent': ('date','id'), 'compactInfo': (),
                  'receipt': ('operation',), 'create': ('date','title'), 'edit': ('id','title'),
                  'delete': ('id',), 'undo': ()}
        fields.update(releaseHistory=('version',),appearanceState=(),settingsState=(), commandSearch=('text','group','page'), holidayLabels=('date',), reminderStatus=('page',), briefPreview=('slot','payload'),testDelivery=('slot','payload','channel','version'),deliveryTests=(),
                      cancelSnooze=('id','plan','cursor'), remoteHistory=(),
                      dayStatus=('date',),setDayStatus=('date','end','status','cursor'),saveAppearance=('payload','version'), saveReminders=('payload','version'),
                      saveRemote=('payload','version'), saveProvider=('payload','version'))
        fields.update(bridge_editor.FIELDS)
        if method not in fields:
            raise ChatError('unknown_method', '未知方法')
        write = method in ('create','edit','delete','undo') or method in bridge_editor.WRITES
        expected = set(fields[method])
        if method=='reminderStatus' and 'batch' in p:
            expected.add('batch')
        if method=='workspace' and 'focus' in p:
            expected.add('focus')
        if method == 'create':
            for opt in ('kind', 'color', 'categoryId', 'colorMode'):
                if opt in p:
                    expected.add(opt)
        if write:
            expected.update(('cursor','operation'))
        if set(p) != expected:
            raise ValueError('字段无效')
        for key in expected - {'cursor'}:
            if method=='commandSearch' and key=='text' and p[key]=='':
                continue
            if not isinstance(p[key], str) or not 1 <= len(p[key].strip()) <= (65536 if key=='payload' else 8192 if key=='filter' else 200):
                raise ValueError('字段无效')
        if 'date' in p:
            day = date.fromisoformat(p['date'])
            if not 1900 <= day.year <= 2200:
                raise ValueError('日期超出实验范围')
        if 'operation' in p:
            if not re.fullmatch(r'[a-zA-Z0-9_-]{8,64}', p['operation']):
                raise ValueError('操作标识无效')
            key = 'bridge:' + str(self.cursor()['epoch']) + ':' + p['operation']
        if method == 'receipt':
            row = self._store.repository.receipt(key)
            return dict(persistent=True, committedRevision=row['committed_revision'] if row else None)
        if method in ('health','subscribe'):
            return dict(cursor=self.cursor(), storage='sqlite',
                        authority=self.storage_session.state['state'])
        if method=='releaseHistory':
            from desktop_calendar.updates.release_notes import load_history,release_note_blocks
            from version import __version__
            entries=load_history(Path(__file__).resolve().parents[1]/'CHANGELOG.md',__version__)
            selected=next((e for e in entries if e.version==p['version']),entries[0])
            return dict(versions=[e.version for e in entries],current=selected.version,
                        notes='\n'.join(b.text for b in release_note_blocks(selected.notes)))
        if method == 'appearanceState':
            return bridge_settings.appearance(self._store)
        if method == 'settingsState':
            return bridge_settings.snapshot(self)
        if method in ('saveAppearance','saveReminders','saveRemote','saveProvider'):
            return bridge_settings.save(self,method,p)
        if method == 'dayStatus':
            return dict(status=self._store.date_status(day),cursor=self.cursor())
        if method == 'setDayStatus':
            if self.cursor()!=p['cursor']:
                raise ValueError('日历已变化，请重新读取')
            end = date.fromisoformat(p['end'])
            if not day<=end<=date(2200,12,31):
                raise ValueError('日期范围无效')
            result=self._core.mutations.set_date_status(day,p['status'],end)
            if result.changed:
                self._invalidate_reminders()
            return result.changed
        if method == 'holidayLabels':
            return bridge_settings.holidays(self._store,day)
        if method == 'reminderStatus':
            if not p['page'].isascii() or not p['page'].isdigit():
                raise ValueError('提醒页码无效')
            overview = self._reminders.overview(datetime.now())
            rows = overview.rows
            if 'batch' in p:
                if not re.fullmatch(r'[0-9a-f]{64}',p['batch']):
                    raise ValueError('提醒批次无效')
                members = set(self._reminders.batch_members(p['batch']))
                rows = [row for row in rows if (row.event_id,row.plan_key) in members]
            start = int(p['page'])*50
            return dict(cursor=self.cursor(),total=len(rows),rows=[dict(id=row.event_id,plan=row.plan_key,
                snoozed=row.snoozed,title=row.title, when=row.when.isoformat(timespec='minutes'),status=row.status,
                detail=row.detail,qq=row.qq,windows=row.windows) for row in rows[start:start+50]])
        if method == 'cancelSnooze':
            if self.cursor()!=p['cursor']:
                raise ValueError('提醒已变化，请重新读取')
            self._presentation = True
            return self._reminders.cancel_snooze(p['id'],key=p['plan'],now=datetime.now())
        if method == 'remoteHistory':
            worker = self._core.remote
            processing = worker.snapshot().processing_id if worker else ''
            return [asdict(r) for r in self._core.recent_remote_history(self._core.configuration.load(),processing)]
        if method == 'deliveryTests':
            return list(self.delivery_tests.values())
        if method in ('briefPreview','testDelivery'):
            from desktop_calendar.reminders.notification_model import BRIEF_CLOCKS,brief_content,brief_settings
            import json
            if p['slot'] not in BRIEF_CLOCKS and not (method=='testDelivery' and p['slot']=='test'):
                raise ValueError('简报类型无效')
            draft = json.loads(p['payload'])
            config = brief_settings(draft['brief'])
            private = self._reminders.config()['private'] or draft['private'] is not False
            if method=='briefPreview' and 'zone' in draft:
                from .reminders.time_summary import preview
                from .time_contract import _zone
                zone = draft['zone']
                day = datetime.now(_zone(zone)).date().isoformat()
                return preview(self._store, day, p['slot'], zone, config, private)
            hour,minute = map(int,config[BRIEF_CLOCKS.get(p['slot'],'time')].split(':'))
            at = datetime.now().replace(hour=hour,minute=minute,second=0,microsecond=0)
            builder = self._reminders.delivery.time_brief
            summary = builder(at, config, p['slot'], private) if builder and p['slot']!='test' else None
            items,progress = ((),None) if p['slot']=='test' or summary else brief_content(self._store,at,config,slot=p['slot'])
            if method=='testDelivery':
                from desktop_calendar.reminders.notification_model import Notice
                if p['version']!=bridge_settings.snapshot(self)['version'] or p['channel'] not in ('windows','qq'):
                    raise ValueError('设置已变化或通道无效')
                if any(row['status']=='pending' and row['channel']==p['channel'] for row in self.delivery_tests.values()):
                    raise ValueError('上一条试发仍在处理中')
                now=datetime.now(timezone.utc) if summary is not None and p['channel']=='qq' else datetime.now()
                is_channel_test = p['slot']=='test'
                notice_key = uuid4().hex if is_channel_test else uuid4().hex+uuid4().hex
                notice=Notice(notice_key,'test' if is_channel_test else 'brief',now,now+timedelta(minutes=2),
                    () if is_channel_test else (tuple({} for _ in items) if private else items),
                    manual_test=not is_channel_test,brief_slot='morning' if is_channel_test else p['slot'],
                    progress=None if (private or is_channel_test) else progress,
                    brief_date=None if is_channel_test else at.date(), time_brief=summary)
                if p['channel']=='qq':
                    qq=self._reminders.delivery.qq
                    binding=qq.binding() if qq else None
                    if not binding:
                        raise ValueError('请先启用并核验远程绑定')
                    qq.send(notice,binding,True if is_channel_test else private)
                else:
                    win_title = '桌面月历 · 测试通知' if is_channel_test else f'桌面月历 · {notice.title}（测试）'
                    self._reminders.backend.send(notice,win_title,notice.windows_summary(),[])
                if len(self.delivery_tests)>=8:
                    oldest=next(k for k,v in self.delivery_tests.items() if v['status']!='pending')
                    del self.delivery_tests[oldest]
                self.delivery_tests[notice.key] = {'channel':p['channel'],'status':'pending','detail':''}
                self._reschedule.set()
                return True
            return dict(at=at.isoformat(timespec='minutes'),count=len(items),
                titles=[] if private else [item['title'] for item in items[:20]],
                progress=progress.summary() if progress and not private else '')
        if method == 'editorRead':
            return dict(cursor=self.cursor(), **bridge_editor.read(self._store,p,day))
        if method == 'workspace':
            return self.workspace.query(self._store,day,p,self.cursor(),self.last_event_change)
        if method=='workspaceSearch':
            from event_search import EventSearchIndex
            results=EventSearchIndex.from_store(self._store).query(p['text'],limit=20)
            return dict(cursor=self.cursor(),rows=[
                dict(id=r.key if r.document else '',title=r.title,date=str(r.document.start if r.document else r.target_date))
                for r in results if r.document or r.target_date])
        if method == 'commandSearch':
            group = p['group']
            if group == 'search':
                from event_search import EventSearchIndex
                if self.search_index is None:
                    self.search_index = EventSearchIndex.from_store(self._store)
                if not p['page'].isascii() or not p['page'].isdigit() or len(p['page'])>7:
                    raise ValueError('invalid_page')
                start = int(p['page'])*20
                rows = self.search_index.query(p['text'].strip(),limit=start+21)
                return dict(cursor=self.cursor(),more=len(rows)>start+20,rows=[dict(id=r.key,title=r.title,kind=r.kind,
                    date=str(r.document.start if r.document else r.target_date or '')) for r in rows[start:start+20]])
            if group not in ('ddl','week') or not p['page'].isascii() or not p['page'].isdigit():
                raise ValueError('列表页码无效')
            if group=='ddl':
                groups=self._store.complete_ddl_groups()
                index=int(p['page'])*32
                rows=[]
                for tier in ('overdue','due_soon','future','completed'):
                    items=getattr(groups,tier)
                    for event in items[index:index+32-len(rows)]:
                        rows.append(dict(id=event.id,title=event.title,kind='event',tier=tier,
                                         date=self._store.event_start_date(event).isoformat()))
                    index=max(0,index-len(items))
                return dict(cursor=self.cursor(),more=(int(p['page'])+1)*32<groups.total,rows=rows)
            events = self._store.upcoming(7,include_overdue=True)
            index = int(p['page'])*32
            return dict(cursor=self.cursor(),more=index+32<len(events),rows=[dict(id=e.id,title=e.title,kind='event',
                date=self._store.event_dates(e)[0].isoformat()) for e in events[index:index+32]])
        if method == 'workspaceState':
            return dict(mode=self._store.settings.get('web_global_view',self._store.settings.get('global_display_mode','timeline')),
                        theme=normalize_theme_name(self._store.settings.get('theme')),
                        width=self._store.settings.get('web_sidebar_width',280),
                        opened=self._store.settings.get('web_sidebar_open',True),
                        categories=[dict(id=c.id,name=c.name,color=c.color) for c in self._store.categories])
        if method in ('setDisplay','setSidebar'):
            if p['cursor'] != self.cursor():
                raise ChatError('stale_snapshot','视图快照已过期')
            if method=='setSidebar':
                if p['open'] not in ('yes','no') or not re.fullmatch(r'[0-9]{3}',p['width']) or not 200<=int(p['width'])<=540:
                    raise ValueError('侧栏尺寸无效')
                prefs=dict(web_sidebar_width=int(p['width']),web_sidebar_open=p['open']=='yes')
            else:
                if p['mode'] not in ('flow','timeline','calendar'):
                    raise ValueError('视图无效')
                prefs=dict(web_global_view=p['mode'])
                if p['mode']!='calendar':
                    prefs['global_display_mode']=p['mode']
            self._presentation=True
            self._store.save_preferences(prefs)
            return {}
        if method == 'compactInfo':
            now = datetime.now()
            pinned, regular = self._store.grouped_ddl_events(now)
            def group(events,soon):
                return dict(total=len(events), rows=[
                    dict(id=e.id,title=e.title,color=self._store.effective_event_color(e),
                         tier=('overdue' if self._store.is_event_overdue(e,now) else 'due_soon') if soon else 'future',
                         end=self._store.event_ends_at(e).isoformat(timespec='minutes')) for e in events[:4]])
            boundaries=[self._store.event_ends_at(e) for e in pinned[:4] if not self._store.is_event_overdue(e,now)]
            if regular:
                boundaries.append(self._store.event_ends_at(regular[0])-timedelta(hours=24))
            return dict(theme=normalize_theme_name(self._store.settings.get('theme')),
                        agendaOpen=self._store.settings.get('agenda_open',True),
                        categories=[dict(id=c.id,name=c.name,color=c.color) for c in self._store.categories],
                        pinned=group(pinned,True),regular=group(regular,False),cursor=self.cursor(),
                        nextBoundary=min(boundaries).timestamp()*1000 if boundaries else None)
        if method == 'month':
            return dict(cursor=self.cursor(), **self._month(day))
        if method == 'renderMonth':
            if not re.fullmatch(r'[0-9]{1,8}', p['page']):
                raise ValueError('页码无效')
            return self.render_view.query(self._store, day, self.cursor(), page=int(p['page']))
        if method == 'renderEvent':
            change = self.last_event_change
            patch = self.render_view.query(self._store, day, self.cursor(), identifier=p['id'], change=change)
            if not patch.get('reload'):
                patch['ddlChanged'] = any(e and self._store.event_has_deadline(e)
                                          for e in (change.before.event(), change.after.event()))
            return patch
        if method == 'day':
            return dict(cursor=self.cursor(), items=[self._summary(x, day) for x in self._store.agenda_items_on(day)])
        if p['cursor'] != self.cursor():
            raise ChatError('stale_snapshot', '会话或版本已变化，请重新查询')
        if method == 'previewSchedule':
            return bridge_editor.command(self,method,p)
        if self._store.repository.receipt(key):
            raise ChatError('already_committed', '操作已有回执，请重新查询')
        self._operation = p['operation']
        if method == 'redo':
            return dict(changed=self.redo(operation_id=key) is not None)
        if method in bridge_editor.WRITES:
            result = bridge_editor.command(self,method,p,key)
            if result['changed'] and method in ('saveRoutine','deleteRoutine','completeRoutine','saveCategory','deleteCategory'):
                self._invalidate_reminders()
            return result
        if method == 'undo':
            change = self.undo(operation_id=key)
            return dict(changed=change is not None)
        if method == 'create':
            kind = p.get('kind', 'general')
            if 'kind' in p and kind not in ('general', 'urgent', 'ddl'):
                raise ValueError('快速添加选项无效')
            color = p.get('color')
            if 'color' in p and not re.fullmatch(r'#[0-9a-fA-F]{6}', color):
                raise ValueError('快速添加选项无效')
            category_id = p.get('categoryId', '')
            if 'categoryId' in p:
                category_id = category_id.strip()
                if not category_id:
                    raise ValueError('快速添加选项无效')
            color_mode = p.get('colorMode')
            if 'colorMode' in p and color_mode not in ('inherit', 'override'):
                raise ValueError('快速添加选项无效')
            if color_mode == 'inherit' and not category_id:
                raise ValueError('继承分类颜色时必须选择分类')
            if color_mode == 'override' and color is None:
                raise ValueError('自定义颜色缺少颜色值')
            candidate = self._store.make_quick_event(
                p['title'],
                day,
                color=color,
                event_type=kind,
                category_id=category_id,
                color_mode=color_mode,
                context=self._store,
            )
            preview = self._core.events.preview_upsert(candidate)
        elif method == 'edit':
            preview = self._core.events.preview_patch(p['id'], {'title':p['title']})
        else:
            preview = self._core.events.preview_bulk([p['id']], 'delete')
        result = self._core.events.commit(preview, operation_id=key)
        if result.changed:
            self._event_changed(result.change)
        return dict(ids=list(result.event_ids), changed=result.changed)
