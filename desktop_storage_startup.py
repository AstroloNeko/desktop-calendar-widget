"""Desktop authority selection, before desktop services can read or write a Store.

Production opens SQLite only. Legacy JSON requires a separate, confirmed upgrade.
The session owns the repository and directory lease for the desktop lifetime.
"""
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
import re

from calendar_core import DATA_DIR, Store, DataCompatibilityError
from desktop_calendar.storage.calendar_storage_lifecycle import StorageLifecycle, LifecycleError


@dataclass(frozen=True)
class StartupOptions:
    isolated_directory: Path | None = None

    def manager(self):
        if self.isolated_directory is None:
            return StorageLifecycle(DATA_DIR, existing_only=True)
        return StorageLifecycle(self.isolated_directory, isolated=True)


class DesktopStorageSession:
    def __init__(self, manager, lease, state, store):
        self.manager, self.lease, self.state, self.store = manager, lease, state, store
        self.closed = False

    @property
    def journal_path(self):
        folder = self.manager.root / 'ai-assistant'
        epoch = self.state.get('journal_epoch')
        if self.state.get('operation') in ('restore', 'disaster_restore', 'import_json'):
            epoch = self.state['epoch']
        if epoch is not None:
            if not re.fullmatch(r'[0-9a-f]{32}', str(epoch)):
                raise LifecycleError('invalid_journal_epoch')
            folder = folder / ('epoch-' + epoch)
        return folder / 'sessions.sqlite3'

    def close(self):
        # Caller must stop producers before closing.
        # If close fails, retain the lease rather than allow a competing writer.
        if not self.closed:
            self.store.repository.close()
            self.lease.__exit__(None, None, None)
            self.closed = True


def prepare_product_storage(confirm):
    """Run before the Runtime, with no Store, Agent, Worker or reminder producers.

    Consent applies to a validated file in this profile, never a path supplied
    by the UI. migrate() rechecks the identity and hash under its own lease.
    """
    _review_json(StorageLifecycle(DATA_DIR, migration_authorized=True), confirm)


def _review_json(manager, confirm):
    """Return the state to recheck when the caller next acquires the lease."""
    with manager.lease():
        state = manager._read()
        if state['state'] != 'NOT_STARTED':
            return state  # Normal startup owns ACTIVE validation and crash recovery.
        if any(p.name.casefold().startswith('time-stage-') for p in manager.root.iterdir()):
            raise LifecycleError('recovery_required')
        source, _ = manager.update_source()
        if source is None:
            return state
        from desktop_calendar.storage.calendar_migration_validation import validate_source
        identity = source.stat()
        validation = validate_source(source)
        if not validation.valid:
            raise LifecycleError('invalid_source')
        if confirm(source) is not True:
            raise LifecycleError('migration_cancelled')
    return manager.migrate(expected_source_hash=validation.source['sha256'], expected_identity=identity)


def _time_start(manager, expected, confirm):
    """Desktop-only admission. An existing database always needs its own review."""
    state = manager._read()
    if state != expected:
        raise LifecycleError('source_changed')
    if state['state'] == 'NOT_STARTED':
        # Only an empty profile proven under this same lease is a new install.
        fresh = manager._initialize_desktop()
        return lambda source: (source.epoch == fresh['epoch'] and
                               source.calendar_id == fresh['identity']['calendar_id'] and
                               source.revision == fresh['identity']['revision'])
    pending = state['state'] in ('STAGED','ACTIVATING')
    # A v1 crash can leave ACTIVE durable just before removing the publication
    # link. Never replay activation, re-retire journals or accept an extra link.
    published = (state['state']=='ACTIVE' and state.get('operation')!='time_upgrade'
                 and state.get('candidate') and manager._path(state['candidate']).exists())
    if pending or published:
        # Finish only the v1 lifecycle's own verified, already approved step.
        manager.validate_desktop_state(state, sqlite=True)
        if state.get('operation') in ('migration','import_json') and not state.get('upgrade_snapshot'):
            raise LifecycleError('conversion_snapshot_required')
        if state.get('operation') not in ('initialize','migration','import_json','restore','disaster_restore'):
            raise LifecycleError('recovery_required')
        if pending:
            manager._select()
        else:
            manager._publication_link(state)
            manager._verify_publication_source(state)
            manager._verify_candidate(state, manager._path(state['database']))
            manager._retire_publication_link(state)
    return confirm


@contextmanager
def open_time_storage(options, confirm, *, series_reader=False, review_json=None):
    """Open Schema 2 with one lease from time review through repository shutdown.

    A plain opener cannot initialize a profile or resume a cutover. The full
    desktop sequence needs both review callbacks. A production opener must
    additionally prove installation identity before touching the profile.
    """
    from desktop_calendar.storage.time_activation import InstalledTimeStorage, prepare_locked
    from desktop_calendar.storage.time_repository import TimeRepository
    if options.isolated_directory is None:
        if not callable(review_json) or not callable(confirm):
            raise LifecycleError('time_activation_not_enabled')
        manager = InstalledTimeStorage()
    else:
        manager = options.manager()
    if review_json is not None:
        if not callable(review_json) or not callable(confirm):
            raise LifecycleError('storage_review_required')
        expected = _review_json(manager, review_json)
    with manager.lease() as lease:
        if review_json is not None:
            confirm = _time_start(manager, expected, confirm)
        # Opening an already activated synthetic session is not migration approval.
        # With no coordinator callback, even an interrupted upgrade stays gated.
        if confirm is not None:
            prepare_locked(manager,lease,confirm)
        with closing(TimeRepository.open_active(manager,lease,caller='desktop',
                                                series_reader=series_reader)) as repo:
            yield repo


def open_desktop_storage(options=StartupOptions()):
    manager = options.manager()
    lease = manager.lease()
    lease.__enter__()
    store = None
    try:
        state = manager._read()
        if state['state'] == 'NOT_STARTED':
            source = manager.uninitialized_desktop_source()
            if source is None:
                manager._initialize_desktop()
            else:
                raise LifecycleError("sqlite_upgrade_required")
        # Older staged conversions can predate complete snapshots. Never
        # publish those candidates on behalf of a different client version.
        if (options.isolated_directory is None and state['state'] in ('STAGED','ACTIVATING')
                and state.get('operation') in ('migration','import_json') and not state.get('upgrade_snapshot')):
            raise LifecycleError('conversion_snapshot_required')
        state, path = manager._select()
        manager.validate_desktop_state(state, sqlite=True)
        store = Store(path)
        if store.load_error:
            raise DataCompatibilityError(store.load_error)
        return DesktopStorageSession(manager, lease, state, store)
    except BaseException:
        if store is not None:
            store.repository.close()
        lease.__exit__(None, None, None)
        raise
