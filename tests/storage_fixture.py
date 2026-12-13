"""Synthetic legacy payloads and real, isolated SQLite restore targets."""
from pathlib import Path
import json
from uuid import uuid4

from calendar_core import Store
from desktop_calendar.storage.calendar_migration import _raw_snapshot, read_legacy_calendar
from desktop_storage_startup import StartupOptions, open_desktop_storage


def legacy_bytes(store):
    return json.dumps(dict(_raw_snapshot(store), settings=store.settings,
                           notified=sorted(store.notified)), ensure_ascii=False).encode()


def seed(store):
    """Publish test setup through an independent SQLite model, never Store.save()."""
    target = Store(store.data_file)
    try:
        target.repository.apply_changes(dict(events=store.events, routines=store.routines,
            categories=store.categories, date_states=store.date_states, notified=store.notified),
            preference_updates=store.settings)
    finally:
        target.repository.close()
    store.load()


def model_fixture(path):
    database = path.with_suffix('.sqlite3')
    if database.exists() or not path.exists():
        return Store(database)
    view = read_legacy_calendar(path)
    if view.load_error:
        raise ValueError(view.load_error)
    result = Store(database)
    for name in ('events', 'routines', 'categories', 'date_states', 'settings', 'notified'):
        setattr(result, name, getattr(view, name))
    seed(result)
    return result


def restore_fixture(backup):
    root = Path(backup).parent / uuid4().hex
    root.mkdir()
    options = StartupOptions(root)
    open_desktop_storage(options).close()
    state = options.manager().restore(backup, authorize_replacement=True, reminder_replay_reviewed=True)
    assert (root / state['protection']).is_file()
    return Store(root / state['database'])
