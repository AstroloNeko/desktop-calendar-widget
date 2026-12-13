"""Desktop authority selection, before desktop services can read or write a Store.

Production opens SQLite only. Legacy JSON requires a separate, confirmed upgrade.
Isolated compatibility fixtures can still exercise the historical JSON adapter.
The session owns the repository and directory lease for the desktop lifetime.
"""
from dataclasses import dataclass
from pathlib import Path
import re

from calendar_core import DATA_DIR, Store, DataCompatibilityError
from desktop_calendar.storage.calendar_storage_lifecycle import StorageLifecycle, LifecycleError, digest


@dataclass(frozen=True)
class StartupOptions:
    isolated_directory: Path | None = None
    offer_migration: bool = False
    recover_storage: bool = False
    upgrade_storage: bool = False

    def manager(self):
        if self.isolated_directory is None:
            if self.offer_migration:
                raise LifecycleError('explicit_isolated_directory_required')
            return StorageLifecycle(DATA_DIR, existing_only=not self.upgrade_storage,
                                    migration_authorized=self.upgrade_storage)
        return StorageLifecycle(self.isolated_directory, isolated=True)


class DesktopStorageSession:
    def __init__(self, manager, lease, state, store):
        self.manager, self.lease, self.state, self.store = manager, lease, state, store
        self.closed = False

    @property
    def sqlite(self):
        return self.state['state'] == 'ACTIVE'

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

    def restore_json(self, backup, fingerprint):
        """Caller has drained producers and still holds this session's lease."""
        from uuid import uuid4
        from data_backup import restore_store
        if self.closed or self.sqlite or self.manager._read() != self.state:
            raise LifecycleError('storage_authority_changed')
        if self.manager.uninitialized_desktop_source() != self.store.data_file:
            raise LifecycleError('legacy_source_changed')
        epoch = uuid4().hex
        state = dict(self.state, epoch=epoch, journal_epoch=epoch, operation='restore',
                     reminder_replay_reviewed=True)
        # Retire the previous journal before publishing new calendar bytes.
        # Even process death between the two replaces cannot revive old Pending.
        def retire_journal():
            self.manager.retire_journals()
            self.manager._write(state)
            return lambda: self.manager._write(self.state)
        return restore_store(self.store, backup, committed=True, expected_backup_hash=fingerprint,
                             before_replace=retire_journal)

    def close(self):
        # Caller must stop producers and the Tk dispatcher before closing.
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
    manager = StartupOptions(upgrade_storage=True).manager()
    with manager.lease():
        state = manager._read()
        if state['state'] != 'NOT_STARTED':
            return  # Normal startup owns ACTIVE validation and crash recovery.
        source, _ = manager.update_source()
        if source is None:
            return
        from desktop_calendar.storage.calendar_migration_validation import validate_source
        identity = source.stat()
        validation = validate_source(source)
        if not validation.valid:
            raise LifecycleError('invalid_source')
        if confirm(source) is not True:
            raise LifecycleError('migration_cancelled')
    manager.migrate(expected_source_hash=validation.source['sha256'], expected_identity=identity)


def open_desktop_storage(options=StartupOptions(), *, confirm=lambda: False,
                         notify=lambda state: None):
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
            elif options.offer_migration or options.upgrade_storage:
                reviewed_identity = source.stat()
                original = digest(source)
                if confirm():
                    if digest(source) != original:
                        raise LifecycleError('source_changed')
                    # migrate() owns its own exclusive lease and revalidates
                    # the reviewed source after acquiring it.
                    lease.__exit__(None, None, None)
                    notify('migrating')
                    manager.migrate(expected_source_hash=original, expected_identity=reviewed_identity)
                    lease.__enter__()
                    notify('activated')
        # Older staged conversions can predate complete snapshots. Never
        # publish those candidates on behalf of a different client version.
        if (options.isolated_directory is None and state['state'] in ('STAGED','ACTIVATING')
                and state.get('operation') in ('migration','import_json') and not state.get('upgrade_snapshot')):
            raise LifecycleError('conversion_snapshot_required')
        state, path, factory = manager._select()
        # Also covers direct stdio, cancelled upgrades and a JSON file that
        # appeared between the desktop review and acquiring the session lease.
        if options.isolated_directory is None and factory is None:
            raise LifecycleError('sqlite_upgrade_required')
        manager.validate_desktop_state(state, sqlite=factory is not None)
        store = Store(path, repository_factory=factory)
        if store.load_error:
            raise DataCompatibilityError(store.load_error)
        return DesktopStorageSession(manager, lease, state, store)
    except BaseException:
        if store is not None:
            store.repository.close()
        lease.__exit__(None, None, None)
        raise
