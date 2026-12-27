"""Owner-thread binding state. Credentials never enter a renderer projection."""
from uuid import uuid4

from desktop_calendar import bridge_settings
from desktop_calendar.remote_transport import normalize_url


def scope(runtime):
    config = runtime._core.configuration.load()
    from .time_runtime import TimeRuntime
    if isinstance(runtime, TimeRuntime):
        token = runtime.repo.revision()
        session, epoch = token.handle, token.epoch
    else:
        session, epoch = runtime.session_id, runtime.storage_session.state.get('epoch')
    return session, epoch, config['remote_url'], config['remote_account'], config['remote_token']


def reply(runtime, code='', message=''):
    try:
        state = bridge_settings.snapshot(runtime)
    except (OSError, ValueError):
        state = {}
    return {**state, 'bindingResult': {'code': code, 'message': message}}


def begin(runtime, params):
    url = normalize_url(params['url'])
    if runtime.pending_binding or bridge_settings.snapshot(runtime)['version'] != params['version']:
        raise ValueError('绑定状态已变化，请刷新设置。')
    return scope(runtime), url


def finish(runtime, original, url, binding):
    runtime.pending_binding = (original, url, binding, uuid4().hex)
    return retry(runtime, runtime.pending_binding[3])


def retry(runtime, ticket):
    pending = runtime.pending_binding
    if not pending or ticket != pending[3]:
        return reply(runtime, 'conflict', '绑定目标已变化，请刷新设置。')
    original, url, binding, _ = pending
    core = runtime._core
    try:
        actual = scope(runtime)
        if actual == (*original[:2], url, binding.account_id, binding.worker_token):
            core.apply_remote()
            runtime.pending_binding = None
            return reply(runtime)
        if actual != original:
            runtime.pending_binding = None
            return reply(runtime, 'conflict', '设备配置已变化；未覆盖现有绑定。')
        core.save_remote_binding(url, binding)
    except (OSError, ValueError, RuntimeError):
        try:
            actual = scope(runtime)
            core.apply_remote()
        except (OSError, ValueError, RuntimeError):
            if core.remote:
                core.remote.configure({'remote_enabled': False})
            return reply(runtime, 'unknown', '服务器已激活，本机状态待核对。请保留当前会话。')
        if actual == original:
            return reply(runtime, 'local_save', '服务器已激活，请重试本地保存。')
        if actual != (*original[:2], url, binding.account_id, binding.worker_token):
            runtime.pending_binding = None
            return reply(runtime, 'conflict', '本机设备绑定已变化，请核对。')
    runtime.pending_binding = None
    return reply(runtime)


def unbind(runtime, version):
    core = runtime._core
    had_bound = False
    try:
        if bridge_settings.snapshot(runtime)['version'] != version:
            return reply(runtime, 'conflict', '设备配置已变化，请重新核对。')
        had_bound = any(scope(runtime)[2:])
        core.clear_remote_binding()
        runtime.pending_binding = None
    except (OSError, ValueError, RuntimeError):
        try:
            actual = scope(runtime)
            core.apply_remote()
        except (OSError, ValueError, RuntimeError):
            if core.remote:
                core.remote.configure({'remote_enabled': False})
            return reply(runtime, 'unknown', '无法核对持久化状态；请检查配置目录。')
        if any(actual[2:]) or (runtime.pending_binding and not had_bound):
            return reply(runtime, 'local_save', '解绑未完成，已重新读取当前绑定。')
        runtime.pending_binding = None
    return reply(runtime)
