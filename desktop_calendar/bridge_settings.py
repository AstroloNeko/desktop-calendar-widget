"""Settings projections for the isolated desktop client. Execute on the calendar owner."""
from datetime import date, datetime, timedelta
from hashlib import sha256
from hmac import new as sign
import json

from desktop_preferences import (
    APPEARANCE_MODES,
    COMPACT_DENSITIES,
    MATERIALS,
    normalize_appearance_mode,
    normalize_compact_density,
    normalize_material,
    normalize_theme_name,
)
from global_hotkey import saved_global_shortcuts
from keyboard_shortcuts import saved_local_shortcuts, validate_shortcuts
from holiday_data import holiday_for


SHELL_KEYS = frozenset(('web_window_geometry','global_geometry','compact_geometry',
                        'assistant_hotkey','global_view_hotkey','weather_v1'))


def appearance(store):
    saved = store.settings
    keys = saved_global_shortcuts(saved)
    return dict(keyboard_hotkeys=saved_local_shortcuts(saved),theme=normalize_theme_name(saved.get('theme')),
                appearance_mode=normalize_appearance_mode(saved.get('appearance_mode')),
                compact_density=normalize_compact_density(saved.get('compact_density')),
                material=normalize_material(saved.get('material')),
                opacity=saved.get('opacity', 1.0),
                agenda_open=saved.get('agenda_open', True), show_holidays=saved.get('show_holidays', True),
                window_mode=saved.get('window_mode', 'desktop'), global_pinned=saved.get('global_pinned', False),
                assistant_hotkey=keys['assistant'], global_view_hotkey=keys['global'])


AI = ('endpoint', 'model', 'timeout', 'consent', 'port', 'http_enabled')
REMINDERS = ('enabled', 'private', 'windows', 'qq', 'aggregate', 'merge_backlog', 'time', 'general_days', 'ddl_days')


def release_history(version):
    from pathlib import Path
    from .updates.release_notes import load_history, release_note_blocks
    from version import __version__
    entries = load_history(Path(__file__).resolve().parents[1]/'CHANGELOG.md', __version__)
    selected = next((e for e in entries if e.version == version), entries[0])
    return dict(versions=[e.version for e in entries], current=selected.version,
                notes='\n'.join(b.text for b in release_note_blocks(selected.notes)))


def remote_history(core):
    from dataclasses import asdict
    processing = core.remote.snapshot().processing_id if core.remote else ''
    return [asdict(r) for r in core.recent_remote_history(core.configuration.load(), processing)]


def snapshot(runtime):
    core = runtime._core
    config = core.configuration.load()
    from .time_runtime import TimeRuntime
    if isinstance(runtime, TimeRuntime):
        runtime._ensure()
        engine = runtime.briefs
        reminder = engine.config()
        prefs = runtime.desktop.presentation(runtime, runtime._cursor(), 'appearanceState', {})
    else:
        engine = runtime._reminders
        reminder = engine.config() if engine else {}
        prefs = appearance(runtime._store)
    provider = {key: config[key] for key in AI}
    remote = {key: config[key] for key in ('remote_url','remote_enabled','remote_display_name','remote_safety_check_minutes')}
    if isinstance(runtime, TimeRuntime):
        from .remote_time_interaction import enabled
        worker = core.remote
        remote['qqQueryOnly'] = bool(worker and worker.account_verified and not enabled(worker))
    payload = [prefs, config, reminder, engine.delivery.qq_status()[1] if engine else None]
    version = sign(runtime.settings_nonce, json.dumps(payload, sort_keys=True).encode(), sha256).hexdigest()
    from version import __version__
    return dict(productVersion=__version__, appearance=prefs, version=version, provider=dict(provider, hasKey=bool(config['api_key']), httpRunning=bool(core.http)),
                remote=dict(remote, pendingSave=runtime.pending_binding[3] if runtime.pending_binding else "",
                            pendingUrl=runtime.pending_binding[1] if runtime.pending_binding else "",
                            bound=bool(config['remote_token']), status=core.remote_tray_status()[1]),
                reminders={k:reminder[k] for k in (*REMINDERS,'brief') if k in reminder},
                storage='SQLite')


def validated_appearance(current,values):
    if values.keys() - current.keys():
        raise ValueError('外观字段无效')
    prefs = {**current, **values}
    if (prefs['theme'] not in ('modern','slate') or prefs['appearance_mode'] not in APPEARANCE_MODES
            or prefs['compact_density'] not in COMPACT_DENSITIES
            or prefs['material'] not in MATERIALS
            or prefs['window_mode'] not in ('desktop','pinned')
            or type(prefs['opacity']) not in (float,int) or not .5 <= prefs['opacity'] <= 1
            or any(type(prefs[k]) is not bool for k in ('agenda_open','show_holidays','global_pinned'))):
        raise ValueError('外观设置无效')
    local = prefs['keyboard_hotkeys']
    if not isinstance(local,dict) or local.keys() != current['keyboard_hotkeys'].keys():
        raise ValueError('本地快捷键字段无效')
    global_keys, local = validate_shortcuts({'assistant':prefs['assistant_hotkey'],'global':prefs['global_view_hotkey']},local)
    prefs.update(assistant_hotkey=global_keys['assistant'],global_view_hotkey=global_keys['global'],keyboard_hotkeys=local)
    return prefs


def save(runtime, method, params):
    current = snapshot(runtime)
    if params['version'] != current['version']:
        raise ValueError('设置已变化，请重新读取后保存。')
    values = json.loads(params['payload'])
    if not isinstance(values, dict) or not values:
        raise ValueError('设置字段无效')
    core = runtime._core
    if method == 'saveAppearance':
        prefs = validated_appearance(current['appearance'],values)
        runtime._presentation = True
        runtime._store.save_preferences({k:prefs[k] for k in values})
    elif method == 'saveReminders':
        from desktop_calendar.reminders.reminder_config import config_plan
        authorized = values.pop('authorized',False) is True
        engine = runtime._reminders
        plan = config_plan(engine.configuration_snapshot(),values)
        if plan['remote_authorization']:
            _,plan['binding_scope'] = engine.delivery.qq_status()
        runtime._presentation = True
        engine.apply_configuration(plan,datetime.now(),authorized=authorized)
        runtime._reschedule.set()
    elif method == 'saveProvider':
        if values.keys() - set((*AI,'api_key')):
            raise ValueError('模型配置字段无效')
        config = core.configuration.load()
        if config['api_key'] and values.get('endpoint',config['endpoint']).rstrip('/') != config['endpoint'].rstrip('/') and 'api_key' not in values:
            raise ValueError('更改模型地址时请重新输入密钥，或先移除旧密钥。')
        core.save_settings({**config, **values})
        if (any(k in values and config[k]!=values[k] for k in ('http_enabled','port'))
                or config['http_enabled'] and core.http is None):
            core.apply_http()
    elif method == 'saveRemote':
        if values.keys() - {'remote_enabled','remote_safety_check_minutes','remote_url','remote_token'}:
            raise ValueError('远程设置字段无效')
        old = core.configuration.load()
        changing_target = any(k in values and values[k]!=old[k] for k in ('remote_url','remote_token'))
        if runtime.pending_binding and (changing_target or ('remote_enabled' in values and values['remote_enabled']!=old['remote_enabled'])):
            raise ValueError('当前有待保存的已激活绑定，请先点击“重试本地保存”。')
        if changing_target:
            values.update(remote_account='',remote_display_name='')
            if 'remote_token' not in values:
                values['remote_token'] = ''
        core.save_settings({**old, **values})
        if changing_target:
            runtime.pending_binding = None
    return snapshot(runtime)


def holidays(store,start):
    days = (start + timedelta(days=i) for i in range(42))
    labels = {}
    for day in days:
        custom = {'leave':'请假','holiday':'假日'}.get(store.date_status(day))
        holiday = holiday_for(day)
        if custom or holiday:
            labels[day.isoformat()] = custom or holiday.short_name
    return labels
