"""Private child entry point. stdout is reserved for JSON-RPC frames."""
import argparse
from collections import deque
from contextlib import closing, ExitStack
import json
import os
from pathlib import Path
import sys
from threading import Condition, Lock, Thread
from concurrent.futures import ThreadPoolExecutor
from queue import SimpleQueue

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from desktop_calendar import bridge_binding
from desktop_calendar.tools_http import Endpoint
from desktop_calendar.weather import WeatherService
from desktop_calendar.bridge_runtime import BridgeRuntime
from desktop_calendar.bridge_chat import AgentPanel, FIELDS as CHAT_FIELDS
from global_hotkey import saved_global_shortcuts

LIMIT = 1024 * 1024


def invalid_number(value):
    raise ValueError('invalid_json_number')


class LabNotifications:
    def __init__(self):
        self.submissions = SimpleQueue()

    def remove(self, tag):
        pass

    def send(self, notice, title, text, actions):
        self.submissions.put((notice.key, notice.attempt))


class ChangeOutput:
    """Keep pipe backpressure off the business owner. A gap invalidates the visible projection."""
    def __init__(self, emit):
        self.emit = emit
        self.pending = deque()
        self.condition = Condition()
        self.closed = False
        self.thread = Thread(target=self._write, daemon=True, name='bridge-change-output')

    def put(self, change):
        with self.condition:
            if self.closed:
                return
            if len(self.pending) >= 32:
                self.pending.clear()
                change = {**change, 'type':'invalidate', 'ids':[], 'first':None, 'last':None}
            self.pending.append(change)
            self.condition.notify()

    def _write(self):
        try:
            while True:
                with self.condition:
                    self.condition.wait_for(lambda: self.pending or self.closed)
                    if not self.pending:
                        return
                    change = self.pending.popleft()
                self.emit(dict(method='calendar.changed', params=change))
        except OSError:
            pass  # Parent closed the pipe; EOF on stdin ends the runtime.

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *args):
        with self.condition:
            self.closed = True
            self.condition.notify()
        self.thread.join(timeout=2)


def _valid_envelope(req):
    return (type(req) is dict and req.get('jsonrpc') == '2.0'
            and type(req.get('id')) is int and 0 < req['id'] <= 2**53-1
            and isinstance(req.get('method'), str))


def _desktop_owner(directory, notify, provider, notification_backend, time_session):
    """Choose exactly one owner before accepting frames. Never fall back on failure."""
    if time_session is None:
        return BridgeRuntime(directory, notify, notification_backend=notification_backend or LabNotifications(),
                             provider=provider)
    if provider is not None or (directory is not None and notification_backend is not None):
        raise ValueError('isolated_copy_required')
    from desktop_calendar.time_runtime import TimeRuntime
    from desktop_storage_startup import StartupOptions
    options = StartupOptions(Path(directory)) if directory is not None else StartupOptions()
    return TimeRuntime.open(options, notify=notify, **time_session)


def _geometry(settings):
    return settings.get('web_window_geometry') or {
        mode:settings[k] for mode,k in [('compact','compact_geometry'),('global','global_geometry')]
        if isinstance(settings.get(k),dict)}


def serve(directory, source, output, *, provider=None, notification_backend=None,
          time_session=None, time_protection=None, weather_transport=None, time_delivery=None, time_chat=None,
          on_ready=None, time_channels=None):
    lock = Lock()
    subscribed = False

    def emit(message):
        data = json.dumps(dict(jsonrpc='2.0', **message), ensure_ascii=False,
                          separators=(',', ':'), allow_nan=False).encode('utf8')
        if len(data) > LIMIT:
            raise ValueError('响应过大，请缩小查询范围')
        with lock:
            output.write(data + b'\n')
            output.flush()

    def notify(change):
        if subscribed:
            changes.put(change)

    def weather_changed():
        if subscribed:
            emit(dict(method='weather.changed', params={}))

    timed = time_session is not None
    maintenance = (timed and callable(time_session.get('review_json'))
                   and callable(time_session.get('confirm')))
    installed_time = timed and directory is None
    if installed_time:
        if (not getattr(sys, 'frozen', False) or not maintenance or not callable(on_ready)
                or notification_backend is None or provider is not None
                or any(v is not None for v in (time_chat, time_delivery, time_protection,
                                                time_channels, weather_transport))):
            raise ValueError('isolated_copy_required')
    elif time_channels is not None:
        from desktop_calendar.time_host import DesktopChannels
        if (not maintenance or directory is None or not isinstance(time_channels, DesktopChannels)
                or any(v is not None for v in (time_chat, time_delivery, time_protection, weather_transport))
                or time_channels.protection is None or getattr(sys, 'frozen', False)):
            raise ValueError('isolated_channels_required')
    if time_chat is not None and (not timed or time_protection is None or getattr(sys, 'frozen', False)):
        raise ValueError('isolated_chat_required')
    if time_delivery is not None and not timed:
        raise ValueError('isolated_delivery_required')
    with ChangeOutput(emit) as changes, ExitStack() as owners:
        runtime = owners.enter_context(_desktop_owner(directory, notify, provider, notification_backend, time_session))
        services = owners.enter_context(ExitStack())
        if installed_time:
            from desktop_calendar.time_host import DesktopChannels
            time_channels = DesktopChannels.installed(notification_backend)
        if time_channels is not None:
            time_protection, weather_transport = time_channels.protection, time_channels.weather

        def emit_remote():
            if subscribed:
                badge, status = core.remote_tray_status()
                emit(dict(method='remote.changed',params={'badge':badge,'status':status}))

        tools = weather = None
        if not timed or (time_protection is not None and time_channels is None):
            tools = services.enter_context(closing(Endpoint(runtime, emit, time_protection=time_protection)))
        if time_channels is not None:
            from desktop_calendar.time_host import TimeDesktopServices
            core = TimeDesktopServices(runtime, time_channels, lambda: tools is not None and tools.tools.agent,
                                       emit_remote)
            time_delivery = core.delivery
        if time_delivery is not None:
            time_delivery.on_open = lambda action: emit(dict(method='notification.open', params=action))
            services.enter_context(time_delivery.running(runtime))
        if time_channels is not None:
            services.callback(core.stop, wait=True, timeout=None)
        if not timed or weather_transport is not None:
            options = {} if weather_transport is None else {'transport': weather_transport}
            weather = services.enter_context(closing(WeatherService(
                runtime, weather_changed, isolated=directory is not None, **options)))
        check_lock = Lock()
        chat = None
        if time_chat is not None:
            service = services.enter_context(time_chat.running(runtime, time_protection, lambda: tools.tools.agent))
            chat = services.enter_context(closing(AgentPanel(runtime, time_service=service)))
        if time_channels is not None:
            chat = services.enter_context(closing(AgentPanel(runtime, time_service=core.service)))
            # Existing grants can open a listener immediately. Attach the owner and
            # both delivery queues first, then close admission before draining them.
            tools = services.enter_context(closing(Endpoint(runtime, emit, time_protection=time_protection)))
            runtime.executor(core.apply_remote)
        if not timed:
            chat = services.enter_context(closing(AgentPanel(runtime)))
            core = runtime._core
            runtime.on_notification = lambda action: emit(dict(method='notification.open',params=action))
            if getattr(provider, 'install_remote_fixture', None):
                provider.install_remote_fixture(core)
            core.on_remote_status_change = emit_remote
            from desktop_calendar.reminders.qq_reminders import QQReminderBackend
            from desktop_calendar.remote_transport import Client
            transport = core.remote.client_factory if core.remote else Client
            runtime.attach_delivery(QQReminderBackend(lambda: core.remote,client_factory=transport), getattr(runtime._reminders.backend,'submissions',None))
            runtime.start_producers(remote=True)
        if not timed or time_channels is not None:
            checks = services.enter_context(ThreadPoolExecutor(max_workers=1))
            if core.configuration.load()['http_enabled']:
                from desktop_calendar.assistant.calendar_chat_protocol import ChatError
                try:
                    core.apply_http()
                except ChatError:
                    pass  # Keep the settings center reachable if the saved port is occupied.
        if on_ready is not None:
            on_ready()
        reviewed = None
        hello = False
        while line := source.readline(LIMIT + 2):
            rid = None
            method = None
            code = -32700
            try:
                if len(line) > LIMIT + 1 or not line.endswith(b'\n'):
                    emit(dict(id=None,error=dict(code=-32600,message='invalid_frame')))
                    return
                req = json.loads(line.decode('utf8'), parse_constant=invalid_number)
                code = -32600
                if not _valid_envelope(req):
                    raise ValueError('invalid_request')
                rid, method, params = req['id'], req['method'], req.get('params', {})
                if maintenance and method in ('hello', 'storageReview'):
                    reviewed = None
                code = -32602
                if type(params) is not dict:
                    raise ValueError('invalid_params')
                if method == 'hello':
                    hello = subscribed = False
                    if type(params.get('version')) is not int or params != {'version':1}:
                        raise ValueError('incompatible_protocol')
                    result = dict(version=1, **runtime.request('subscribe' if timed else 'health', {}))
                    result['assistantHotkey'] = saved_global_shortcuts(runtime.shell_preferences())['assistant']
                    if timed:
                        result.update(storage='sqlite', zone=runtime.zone_id)
                    hello = True
                elif not hello:
                    raise ValueError('handshake_required')
                elif method == 'shutdown' and not params:
                    subscribed = False
                    try:
                        owners.close()
                    except Exception:
                        emit(dict(id=rid, error=dict(code=-32603, message='shutdown_failed')))
                        return
                    emit(dict(id=rid, result={'stopped':True}))
                    return
                elif method == 'subscribe' and not params:
                    subscribed = True
                    try:
                        result = runtime.request(method, params)
                    except Exception:
                        subscribed = False
                        raise
                elif tools is not None and method in ('toolsState','toolsGrant','toolsRevoke','toolsDecision','toolsAgent'):
                    if timed and chat is None and method == 'toolsAgent':
                        raise ValueError('unsupported_method')
                    result = tools.desktop(method,params)
                elif weather is not None and method in ('weatherState','weatherSearch','weatherRefresh','saveWeather'):
                    def weather_reply(result, error, request_id=rid):
                        emit(dict(id=request_id,error=dict(code=-32000,message=error)) if error else
                             dict(id=request_id,result=result))
                    weather.submit(method, params, weather_reply)
                    continue
                elif method == 'checkAppearance' and set(params)=={'version','payload'}:
                    from desktop_calendar.bridge_settings import validated_appearance
                    current = runtime.request('settingsState',{})
                    if current['version']!=params['version']:
                        raise ValueError('设置已变化')
                    result = validated_appearance(current['appearance'],json.loads(params['payload']))
                elif method == 'windowGeometry' and not params:
                    result = _geometry(runtime.shell_preferences())
                elif method == 'saveGeometry' and set(params)=={'geometry'}:
                    geometry = params['geometry']
                    if type(geometry) is not dict or set(geometry)!={'compact','global'}:
                        raise ValueError('窗口位置无效')
                    for bounds in geometry.values():
                        if (type(bounds) is not dict or set(bounds)!={'x','y','width','height'} or
                                any(type(n) is not int or abs(n)>100000 for n in bounds.values()) or
                                not 320<=bounds['width']<=6000 or not 315<=bounds['height']<=4000):
                            raise ValueError('窗口位置无效')
                    runtime.save_shell_preference('web_window_geometry', geometry)
                    result = True
                elif chat is not None and method in CHAT_FIELDS:
                    def reply(result, error, request_id=rid):
                        emit(dict(id=request_id,error=dict(code=-32000,message=error)) if error else
                             dict(id=request_id,result=result))
                    chat.submit(method,params,reply,lambda: emit(dict(method='agent.changed',params={})))
                    continue
                elif maintenance and method == 'backupTo' and set(params) == {'path'}:
                    runtime.executor(lambda: runtime.repo.export_backup(Path(params['path'])))
                    result = True
                elif maintenance and method == 'storageReview' and set(params) == {'action','path'}:
                    reviewed = runtime.executor(lambda: runtime.repo.review_replacement(
                        params['action'], Path(params['path'])))
                    result = dict(source=str(reviewed.path), profile=str(runtime.profile_root),
                                  storage='SQLite', timeSchema=2)
                elif maintenance and method == 'storageApply':
                    ticket, reviewed = reviewed, None
                    if check_lock.locked():
                        raise ValueError('连接操作进行中')
                    if params or ticket is None:
                        raise ValueError('storage_review_required')
                    subscribed = False
                    try:
                        # Drain every producer first. The outer owner keeps its original lease.
                        services.close()
                        runtime.stop()
                        runtime.repo.replace_reviewed(ticket)
                    except Exception as exc:
                        if str(exc) in ('backup_changed_since_review', 'profile_changed_since_review',
                                       'delivery_review_required', 'time_receipt_conflict'):
                            emit(dict(id=rid, error=dict(code=-32000, message=str(exc))))
                        else:
                            emit(dict(id=rid, error=dict(code=-32603, message='execution_uncertain')))
                    else:
                        emit(dict(id=rid, result=True))
                    return  # The retired owner must never accept another command.
                elif timed and (time_channels is None or method not in (
                        'resources', 'remoteBind', 'providerCheck', 'remoteHealth', 'checkUpdate', 'stageUpdate',
                        'localToken', 'clearProvider', 'remoteUnbind', 'retryRemoteSave', 'remoteCheck')):
                    # Store-only operations never reach the time owner.
                    result = runtime.request(method, params)
                elif method == 'resources' and not params:
                    import ctypes
                    import time
                    from ctypes import wintypes
                    class Memory(ctypes.Structure):
                        _fields_ = [('cb', wintypes.DWORD), ('faults', wintypes.DWORD)] + [
                            (name, ctypes.c_size_t) for name in ('peak', 'rss', 'pagedPeak', 'paged',
                            'nonPagedPeak', 'nonPaged', 'pagefile', 'pagefilePeak')]
                    memory = Memory()
                    memory.cb = ctypes.sizeof(memory)
                    if not ctypes.windll.psapi.GetProcessMemoryInfo(
                            ctypes.c_void_p(-1), ctypes.byref(memory), memory.cb):
                        raise ctypes.WinError()
                    result = dict(pid=os.getpid(), workingSetKiB=memory.rss//1024,
                                  cpuSeconds=time.process_time())
                elif method in ('remoteBind','providerCheck','remoteHealth','checkUpdate','stageUpdate'):
                    if not check_lock.acquire(blocking=False):
                        raise ValueError('连接操作进行中')
                    expected = ({'url','code','version'} if method=='remoteBind'
                                else {'url'} if method=='remoteHealth'
                                else {'tag'} if method=='stageUpdate'
                                else set())
                    if set(params)!=expected:
                        check_lock.release()
                        raise ValueError('字段无效')
                    def check(action=method,p=params,request_id=rid):
                        from desktop_calendar.updates.update_manager import UpdateError
                        from desktop_calendar.updates.update_payload import PayloadError
                        from desktop_calendar.storage.authority_state import LifecycleError
                        response = None
                        try:
                            if action=='remoteHealth':
                                from desktop_calendar.remote_transport import normalize_url
                                from desktop_calendar.remote_service import test_connection
                                url=normalize_url(p['url'])
                                if time_channels is not None:
                                    result = time_channels.remote_health(url)
                                else:
                                    result = True if getattr(provider,'install_remote_fixture',None) else test_connection(url)
                            elif action=='providerCheck':
                                core.service.provider.complete([{'role':'user','content':'连接测试'}], [])
                                result = True
                            elif action=='checkUpdate':
                                from desktop_calendar.updates.update_manager import check_for_update, is_newer_version
                                from version import __version__
                                check_fn = (time_channels.check_update if time_channels is not None else
                                            getattr(provider,'check_update',check_for_update))
                                info = check_fn()
                                newer = is_newer_version(info.version, __version__)
                                runtime.executor(lambda: setattr(runtime,'checked_update',info if newer else None))
                                result = dict(current=__version__,latest=info.version,tag=info.tag,
                                              name=info.name,notes=info.notes,releaseUrl=info.release_url,newer=newer)
                            elif action=='stageUpdate':
                                from desktop_calendar.updates.update_manager import download_update, is_newer_version, running_as_packaged_app
                                from desktop_calendar.updates.update_payload import stage_verified_updater
                                info = runtime.executor(lambda: getattr(runtime,'checked_update',None))
                                if not info or info.tag != p['tag'] or not is_newer_version(info.version):
                                    raise ValueError('请先检查更新并确认目标版本。')
                                can_install = installed_time if timed else runtime.storage_session.manager.existing_only
                                if not can_install:
                                    raise ValueError('此隔离存储测试会话不允许覆盖安装正式程序。')
                                if not running_as_packaged_app():
                                    raise ValueError('源码运行模式不能自动覆盖安装；请在 GitHub Release 中下载发布版。')
                                last_pct = -1
                                def on_progress(pct):
                                    nonlocal last_pct
                                    pct = int(pct)
                                    if pct != last_pct:
                                        last_pct = pct
                                        emit(dict(method='update.progress',params=dict(percent=pct)))
                                download_fn = getattr(provider,'download_update',download_update)
                                archive = download_fn(info,on_progress)
                                updater = stage_verified_updater(archive)
                                runtime.executor(lambda: setattr(runtime,'checked_update',None))
                                result = dict(updater=str(updater),archive=str(archive))
                            else:
                                original,url = runtime.executor(lambda: bridge_binding.begin(runtime,p))
                                bind = getattr(provider,'bind',core.request_remote_binding)
                                try:
                                    binding = bind(url,p['code'])
                                except ValueError as exc:
                                    message = str(exc)
                                    known = ('激活码无效、已使用或已过期。请在微信公众号获取新的激活码。',
                                             '该微信账户已停用。','绑定尝试次数过多，请稍后再试。')
                                    connection = message.startswith('未收到有效')
                                    result = runtime.executor(lambda: bridge_binding.reply(runtime,
                                        'connection' if connection else 'activation',
                                        message if message in known else '连接失败，请核对绑定状态。' if connection else '激活失败，请核对服务器和激活码。'))
                                else:
                                    result = runtime.executor(lambda: bridge_binding.finish(runtime,original,url,binding))
                            response = dict(id=request_id,result=result)
                        except Exception as exc:
                            if action=='remoteBind':
                                print('remoteBind: '+type(exc).__name__,file=sys.stderr)
                                result = runtime.executor(lambda: bridge_binding.reply(runtime,'conflict','无法开始绑定，请刷新设置并核对服务器地址。'))
                                response = dict(id=request_id,result=result)
                            elif action in ('checkUpdate','stageUpdate'):
                                msg = str(exc) if isinstance(exc,(UpdateError,PayloadError,LifecycleError,ValueError)) else '检查或准备更新未完成，请稍后重试。'
                                response = dict(id=request_id,error=dict(code=-32000,message=msg))
                            else:
                                response = dict(id=request_id,error=dict(code=-32000,message='连接测试未完成，请核对配置。'))
                        finally:
                            check_lock.release()
                        if response is not None:
                            emit(response)
                    try:
                        checks.submit(check)
                    except Exception:
                        check_lock.release()
                        raise
                    continue
                elif method == 'localToken' and not params:
                    result = core.configuration.load()['token']
                elif method == 'clearProvider' and set(params)=={'version'}:
                    def clear_provider():
                        from desktop_calendar.bridge_settings import snapshot
                        if snapshot(runtime)['version'] != params['version']:
                            raise ValueError('设置已变化')
                        core.clear_ai_settings()
                    runtime.executor(clear_provider)
                    result = runtime.request('settingsState',{})
                elif method == 'remoteUnbind' and set(params) == {'version'}:
                    result = runtime.executor(lambda: bridge_binding.unbind(runtime,params['version']))
                elif method == 'retryRemoteSave' and set(params)=={'ticket'}:
                    result = runtime.executor(lambda: bridge_binding.retry(runtime,params['ticket']))
                elif method == 'remoteCheck' and not params:
                    result = bool(core.remote and core.remote.request_check())
                elif method == 'storageReview' and set(params) == {'action','path'}:
                    from desktop_calendar.storage.calendar_storage_lifecycle import digest, empty_calendar
                    from desktop_calendar.storage.calendar_sqlite_backup import read_container
                    from desktop_calendar.storage.calendar_migration_validation import validate_source
                    reviewed = None
                    action = params['action']
                    path = Path(params['path'])
                    reviewed_identity = path.stat()
                    fingerprint = digest(path)
                    if action == 'restore':
                        read_container(path)
                    elif action == "import":
                        if not validate_source(path).valid:
                            raise ValueError('旧 JSON 未通过校验')
                        if not runtime.executor(lambda: empty_calendar(runtime._store)):
                            raise ValueError('导入旧 JSON 需要空的 SQLite 档案')
                    else:
                        raise ValueError('无效文件操作')
                    # Memo edits intentionally leave the calendar cursor unchanged.
                    memo_revision = runtime.request('memoState', {})['revision']
                    reviewed = (action,path,fingerprint,reviewed_identity,runtime.request('health',{})['cursor'],memo_revision)
                    result = dict(source=str(path.resolve()), profile=str(runtime.storage_session.manager.root),
                                  storage='SQLite')
                elif method == 'storageApply' and not params:
                    if not check_lock.acquire(blocking=False):
                        raise ValueError('连接操作进行中')
                    try:
                        if not reviewed:
                            raise ValueError('请先检查数据文件')
                        action,path,fingerprint,reviewed_identity,cursor,memo_revision = reviewed
                        reviewed = None
                        tools.fence_restore(memo_revision)
                        weather.close()
                        chat.close()
                        manager = runtime.storage_session.manager
                        try:
                            if cursor != runtime.request('health',{})['cursor']:
                                raise ValueError('档案已变化，请重新核对')
                            if action == 'restore':
                                runtime.stop_and_restore(path, fingerprint, cursor)
                                emit(dict(id=rid,result=True))
                                return
                            runtime.stop()
                            if runtime.final_cursor != cursor:
                                raise ValueError('停止服务期间档案已变化，请重新核对')
                            manager.import_legacy_json(path, authorize_import=True, expected_source_hash=fingerprint,
                                                       expected_identity=reviewed_identity)
                            emit(dict(id=rid,result=True))
                        except Exception as exc:
                            emit(dict(id=rid,error=dict(code=-32000,message=str(exc)[:200])))
                        return
                    finally:
                        check_lock.release()
                elif method == 'backupTo' and set(params) == {'path'}:
                    from desktop_backup import export_sqlite
                    runtime.executor(lambda: export_sqlite(runtime._store, Path(params["path"])))
                    result = True
                else:
                    result = runtime.request(method, params)
                emit(dict(id=rid,result=result))
                if not timed and method == 'subscribe' and not params:
                    emit_remote()
            except BrokenPipeError:
                raise
            except OSError as exc:
                if timed:
                    if maintenance and method == 'backupTo' and isinstance(exc, FileExistsError):
                        emit(dict(id=rid,error=dict(code=-32000,message='请选择新的备份文件名，原文件未覆盖。')))
                        continue
                    emit(dict(id=rid,error=dict(code=-32603,message='internal_error')))
                    continue
                if method not in ('storageReview', 'backupTo'):
                    raise
                emit(dict(id=rid, error=dict(code=-32000, message=f'数据文件操作失败：{exc}'[:200])))
            except Exception as exc:
                if timed:
                    reason = str(exc)
                    if maintenance and method == 'storageReview':
                        message = ('导入旧 JSON 需要空的 SQLite 档案。' if reason == 'empty_calendar_required'
                                   else '无法核实所选文件或当前档案，请保留原件并检查文件。')
                        emit(dict(id=rid,error=dict(code=-32000,message=message)))
                        continue
                    valid = isinstance(exc, ValueError) and reason.isascii() and reason.isidentifier() and len(reason)<64
                    emit(dict(id=rid,error=dict(code=-32602 if valid else -32603,
                                               message=reason if valid else 'internal_error')))
                    continue
                kind = getattr(exc, 'code', None)
                if kind == 'unknown_method':
                    code = -32601
                elif kind:
                    code = -32000
                elif not isinstance(exc, (ValueError, RecursionError)):
                    code = -32603
                emit(dict(id=rid, error=dict(code=code, message=kind or (
                    'internal_error' if code == -32603 else str(exc)[:200]))))


if __name__ == '__main__':
    cli = argparse.ArgumentParser()
    cli.add_argument('--profile', type=Path, required=True)
    cli.add_argument('--agent-fixture',action='store_true')
    args = cli.parse_args()
    provider = None
    if args.agent_fixture:
        sys.path.insert(0,str(Path(__file__).resolve().parent))
        from agent_fixture import AcceptanceProvider
        provider = AcceptanceProvider()
    # Includes accidental writes to fd 1 by libraries, not only Python print().
    with os.fdopen(os.dup(1), 'wb') as protocol:
        os.dup2(2, 1)
        serve(args.profile, sys.stdin.buffer, protocol,provider=provider)
