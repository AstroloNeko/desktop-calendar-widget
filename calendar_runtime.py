"""Composition roots shared by desktop and isolated/headless callers.

Importing this module creates no root, thread, Win32 handle, file or server.
Production credentials default to DPAPI; alternative protectors must be explicit.
"""
from copy import deepcopy
from contextlib import nullcontext
from datetime import datetime
from pathlib import Path
import sqlite3
import time
import threading

from calendar_core import Store
from event_commands import EventCommandHistory
from calendar_event_service import CalendarEventService
from calendar_mutation_service import CalendarMutationService
from desktop_calendar.assistant.calendar_action_gateway import CalendarActionGateway
from desktop_calendar.assistant.calendar_chat_service import CalendarChatService
from desktop_calendar.assistant.calendar_chat_sessions import ChatJournal
from desktop_calendar.assistant.calendar_chat_http import LocalChatHTTP
from desktop_calendar.assistant.calendar_chat_tools import ChatError
from calendar_executor import SerialExecutor
from desktop_calendar.assistant.llm_provider import AIConfiguration, DeepSeekProvider
from desktop_calendar.remote_cloud import NOTIFICATION_CONTRACT, Binding, activate_binding, remote_scope
from desktop_calendar.remote_history import describe_history
from desktop_calendar.remote_presentation import RemoteTrayConfig
from desktop_calendar.remote_service import JOBS, RemoteStatus, RemoteWorker
from desktop_calendar.remote_transport import normalize_url, valid_token


class DesktopServices:
    """Account, local API and worker lifecycle shared by the two desktop owners."""
    def _remote_worker(self, ledger):
        return RemoteWorker(self.service, ledger, contract=self.remote_contract,
                            on_status_change=self.on_remote_status_change, pin_account=self._pin_remote_account)

    def apply_http(self, *, wait_requests=False, timeout=10):
        if self.state != 'running':
            raise ChatError('service_stopped', '运行时已停止。')
        config = self.configuration.load()
        if self.http:
            self.http.stop(wait_requests=wait_requests, timeout=timeout)
            self.http = None
        if config.get('http_enabled'):
            server = LocalChatHTTP(self.service, config['token'], config['port'])
            try:
                server.start()
            except OSError:
                raise ChatError('service_unavailable', '本机API端口不可用；请更换端口或关闭API。桌面聊天仍可使用。') from None
            self.http = server

    def stop(self, *, wait=False, timeout=10):
        if self.state == 'stopped':
            return
        self.state = 'stopping'
        if self.remote:
            self.remote.stop()
        self.service.stopped = True
        if self.http:
            self.http.stop(wait_requests=wait, timeout=timeout)
            self.http = None
        if wait:
            if self.remote:
                for producer in (self.remote, getattr(self.remote, 'notifications', None)):
                    thread = getattr(producer, 'thread', None)
                    if thread:
                        thread.join(timeout)
                        if thread.is_alive():
                            raise ChatError('service_unavailable', '远程任务仍在退出。')
            if not self.service.lock.acquire(timeout=-1 if timeout is None else timeout):
                raise ChatError('service_unavailable', '模型请求尚未结束，关闭未完成。')
            self.service.lock.release()
        # Journal opens/closes a SQLite connection per operation; no retained handle.
        self.state = 'stopped'

    def apply_remote(self):
        if self.state != 'running':
            raise ChatError('service_stopped', '运行时已停止。')
        config = self.configuration.load()
        self.remote_tray_config = RemoteTrayConfig.from_settings(config)
        if self.remote is None and config.get('remote_enabled') is True:
            # Keep MsgId deduplication across calendar restore epochs.
            try:
                ledger = ChatJournal(self.configuration.folder / 'wechat-jobs.sqlite3', self.configuration.protector)
            except sqlite3.Error:
                raise ChatError('service_unavailable', '远程服务台账暂不可用，请检查本机配置目录。') from None
            self.remote = self._remote_worker(ledger)
        if self.remote:
            self.remote.configure(config)
        if self.on_remote_status_change:
            self.on_remote_status_change()

    def save_settings(self, config):
        # The desktop settings write and the Worker generation change share a boundary.
        with self.remote.condition if self.remote else nullcontext():
            if self.state != 'running' and config.get('remote_enabled'):
                raise ChatError('service_stopped', '运行时已停止。')
            previous = self.configuration.load()
            if (not config.get('remote_account') and config.get('remote_token') and previous['remote_account']
                    and config.get('remote_url') and previous['remote_url']
                    and normalize_url(config['remote_url']) == normalize_url(previous['remote_url'])):
                config = {**config, 'remote_account': previous['remote_account']}
            self.configuration.save(config)
            if self.state == 'running':
                try:
                    self.apply_remote()
                except Exception:
                    if self.remote:
                        self.remote.configure({'remote_enabled': False})
                    raise

    def _pin_remote_account(self, generation, url, token, account):
        def persist():
            worker = self.remote
            with worker.condition:
                if not worker._configured(generation) or worker.config[:2] != (url, token) or worker.config[3]:
                    return
                config = self.configuration.load()
                if (not config['remote_enabled'] or config['remote_account'] or config['remote_token'] != token
                        or not config['remote_url'] or normalize_url(config['remote_url']) != url):
                    return
                self.save_settings({**config, 'remote_account': account})
        self.dispatch(persist)

    def remote_tray_status(self):
        config = self.remote_tray_config
        state = self.remote.snapshot() if self.remote else RemoteStatus('unavailable' if config.enabled else 'disabled')
        return config.tray_status(state)

    def request_remote_binding(self, url, code):
        if self.state != 'running':
            raise ChatError('service_stopped', '运行时已停止。')
        return activate_binding(url, code)

    def recent_remote_history(self, config, processing_id=''):
        url, token = config.get('remote_url'), config.get('remote_token')
        if not url or not valid_token(token) or not config.get('remote_account'):
            return ()
        scope = remote_scope(normalize_url(url), token, config.get('remote_account', ''),
                             config.get('remote_legacy_credential', ''))
        records = ChatJournal.read_recent(self.configuration.folder / 'wechat-jobs.sqlite3',
                                          self.configuration.protector, JOBS, scope, 20, time_field='received_at')
        return describe_history(records, self.journal, processing_id, scope)

    def save_remote_binding(self, url, binding):
        if not isinstance(binding, Binding):
            raise ValueError('绑定响应格式无效。')
        config = {**self.configuration.load(), 'remote_url': normalize_url(url), 'remote_token': binding.worker_token,
                  'remote_account': binding.account_id, 'remote_display_name': binding.display_name, 'remote_enabled': False}
        # The activated code may already be consumed even if the window is closing.
        return self._save_remote_disabled(config)

    def clear_remote_binding(self):
        config = {**self.configuration.load(), 'remote_url': '', 'remote_token': '',
                  'remote_account': '', 'remote_display_name': '', 'remote_enabled': False}
        return self._save_remote_disabled(config)

    def clear_ai_settings(self):
        config = self.configuration.load()
        defaults = self.configuration.defaults()
        for key in ('endpoint', 'model', 'api_key', 'timeout', 'temperature', 'consent', 'http_enabled', 'port', 'token'):
            config[key] = defaults[key]
        config['remote_enabled'] = False
        self._save_remote_disabled(config)
        self.apply_http()
        return self.configuration.load()

    def _save_remote_disabled(self, config):
        self.save_settings(config)
        return self.configuration.load()


class CalendarRuntime(DesktopServices):
    """Caller supplies ownership, refresh ports and existing desktop history."""
    def __init__(self, store, history, dispatch, *, configuration=None, journal=None,
                 provider=None, clock=time.time, refresh=lambda change: None,
                 habit_refresh=lambda: None, writable=lambda: True, repository=None,
                 remote_contract=NOTIFICATION_CONTRACT, on_remote_status_change=None, reminders=None):
        self.state = 'starting'
        self.http = None
        self.remote = None
        self.remote_contract = remote_contract
        self.remote_tray_config = RemoteTrayConfig()
        self.on_remote_status_change = on_remote_status_change
        self.dispatch = dispatch
        if repository is not None and repository is not store.repository:
            raise ValueError('Repository must be the Store-owned adapter; inject its factory when creating Store.')
        self.repository = store.repository
        self.configuration = configuration or AIConfiguration(store.data_file.parent / 'ai-assistant')
        self.journal = journal or ChatJournal(self.configuration.folder / 'sessions.sqlite3', self.configuration.protector)
        self.gateway = CalendarActionGateway(store, history, dispatch, refresh,
            lambda: self.state == 'running' and not store.load_error and writable(), habit_refresh,
            reminders=reminders, reminder_now=lambda: datetime.fromtimestamp(clock()))
        self.events = CalendarEventService(history)
        self.mutations = CalendarMutationService(history)
        self.service = CalendarChatService(self.gateway, self.journal,
            provider if provider is not None else DeepSeekProvider(self.configuration), clock=clock)
        self.state = 'running'

class _OwnedService:
    """Trusted in-process facade; arguments/results cannot leak canonical objects."""
    def __init__(self, runtime, service):
        self._runtime, self._service = runtime, service

    def __getattr__(self, name):
        if name.startswith('_'):
            raise AttributeError(name)
        target = getattr(self._service, name)
        if not callable(target):
            raise AttributeError(name)
        def invoke(*args, **kwargs):
            args, kwargs = deepcopy(args), deepcopy(kwargs)
            return self._runtime._call(lambda: target(*args, **kwargs))
        return invoke


class HeadlessRuntime:
    """Explicit path required; one Store, one history, one business owner thread.

    Chat/LLM runs on the caller (or existing HTTP handler), never on the business
    executor. Use events/mutations/query/snapshot/undo/redo instead of raw Store.
    """
    def __init__(self, data_file, *, provider=None, protector=None, configuration=None,
                 journal=None, clock=time.time, notification_backend=None, timeout=10, repository_factory=None,
                 session_factory=None, queue_capacity=0):
        if session_factory and (data_file is not None or repository_factory is not None):
            raise ValueError('A storage session owns the Store and Repository.')
        self.storage_session = None
        self.state = 'starting'
        self._stop_lock = threading.Lock()
        # A leased opener must finish transferring ownership before cleanup can run.
        self.executor = SerialExecutor(None if session_factory else timeout, capacity=queue_capacity)
        self._core = None
        self._repository_closed = False
        try:
            def compose():
                self.storage_session = session_factory() if session_factory else None
                self._store = self.storage_session.store if self.storage_session else Store(
                    Path(data_file), repository_factory=repository_factory)
                self._history = EventCommandHistory(self._store)
                self._reminders = None
                if notification_backend is not None:
                    from desktop_calendar.reminders.reminder_engine import ReminderEngine
                    self._reminders = ReminderEngine(self._store, notification_backend)
                config = configuration or AIConfiguration(self._store.data_file.parent / 'ai-assistant', protector)
                active_journal = journal
                if self.storage_session and active_journal is None:
                    active_journal = ChatJournal(self.storage_session.journal_path, config.protector)
                self._core = CalendarRuntime(self._store, self._history, self._dispatch,
                    configuration=config, journal=active_journal, provider=provider, clock=clock,
                    writable=lambda: self.state == 'running',
                    refresh=self._event_changed, habit_refresh=self._invalidate_reminders,
                    reminders=self._reminders)
            self.executor(compose)
            self.executor.timeout = timeout
            self.events = _OwnedService(self, self._core.events)
            self.mutations = _OwnedService(self, self._core.mutations)
            self.service = self._core.service
            self.state = 'running'
        except BaseException:
            self.state = 'failed'
            if hasattr(self, '_store'):
                self.executor(self._close_repository)
            self.executor.stop()
            raise

    def _call(self, function):
        if self.state != 'running':
            raise ChatError('service_stopped', '运行时未运行。')
        def owned():
            if self.state != 'running' or self._store.load_error:
                raise ChatError('service_unavailable', self._store.load_error or '运行时正在关闭。')
            result = function()
            if getattr(result, 'changed', False):
                self._event_changed(getattr(result, 'change', None))
            return deepcopy(result)
        return self._dispatch(owned)

    def _dispatch(self, function):
        return self.executor(function)

    def _event_changed(self, change):
        self._invalidate_reminders()

    def query(self, arguments):
        return self._call(lambda: self._core.gateway.query(deepcopy(arguments)))

    def snapshot(self):
        from dataclasses import asdict
        def read():
            snapshot = self._core.repository.read_calendar_snapshot()
            return dict(events=[asdict(e) for e in snapshot['events']],
                routines=[asdict(r) for r in snapshot['routines']],
                categories=[asdict(c) for c in snapshot['categories']], date_states=snapshot['date_states'])
        return self._call(read)

    def undo(self, *, operation_id=None):
        return self._call(lambda: self._history_change(lambda: self._history.undo(operation_id=operation_id)))

    def redo(self, *, operation_id=None):
        return self._call(lambda: self._history_change(lambda: self._history.redo(operation_id=operation_id)))

    def _history_change(self, operation):
        result = operation()
        if result is not None:
            self._event_changed(result)
        return result

    def _invalidate_reminders(self):
        if self._reminders is not None:
            self._reminders.invalidate()

    def reminder_tick(self, now):
        if self._reminders is None:
            raise ValueError('No notification backend was supplied.')
        return self._call(lambda: self._reminders.tick(now))

    def apply_http(self):
        with self._stop_lock:
            if self.state != 'running':
                raise ChatError('service_stopped', '运行时未运行。')
            self._core.apply_http(wait_requests=True)
            return self._core.http

    def stop(self, timeout=10):
        """Drain producers before closing the Store on its owner thread.

        Keep the executor and lease available if a producer fails to stop.
        A subsequent shutdown attempt must finish before a replacement opens.
        """
        with self._stop_lock:
            if self.state == 'stopped':
                return
            self.state = 'stopping'
            self._core.stop(wait=True, timeout=timeout)
            if not self._repository_closed:
                self.executor(self._close_repository)
            self.executor.stop(timeout)
            self.state = 'stopped'

    def _close_repository(self):
        if self.storage_session:
            self.storage_session.close()
        else:
            self._store.repository.close()
        self._repository_closed = True

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.stop()
