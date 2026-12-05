"""Desktop authority selection, before Tk services can read or write a Store.

New profiles initialize SQLite directly. Existing JSON migration is opt-in.
The session owns the repository and directory lease for the desktop lifetime.
"""
from dataclasses import dataclass
from pathlib import Path
import re

from calendar_core import DATA_DIR, Store, DataCompatibilityError
from desktop_calendar.storage.calendar_storage_lifecycle import StorageLifecycle, LifecycleError, digest

# Retain ownership if native shutdown fails; never unlock beneath live producers.
_QUARANTINED_DESKTOPS = []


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
                original = digest(source)
                if confirm():
                    if digest(source) != original:
                        raise LifecycleError('source_changed')
                    # migrate() owns its own exclusive lease and revalidates
                    # the reviewed source after acquiring it.
                    lease.__exit__(None, None, None)
                    notify('migrating')
                    manager.migrate(expected_source_hash=original)
                    lease.__enter__()
                    notify('activated')
        state, path, factory = manager._select()
        if factory is not None and not re.fullmatch(r'[0-9a-f]{32}', str(state.get('epoch', ''))):
            raise LifecycleError('invalid_storage_epoch')
        # Legacy/offline restores without explicit replay review remain blocked.
        if state.get('operation') in ('restore', 'disaster_restore', 'import_json') and state.get('reminder_replay_reviewed') is not True:
            raise LifecycleError('restored_desktop_requires_review_c2')
        store = Store(path, repository_factory=factory)
        if store.load_error:
            raise DataCompatibilityError(store.load_error)
        return DesktopStorageSession(manager, lease, state, store)
    except BaseException:
        if store is not None:
            store.repository.close()
        lease.__exit__(None, None, None)
        raise


def parse_startup_options(arguments):
    import argparse
    parser = argparse.ArgumentParser(description='Desktop Calendar')
    parser.add_argument('--isolated-data-dir', type=Path)
    parser.add_argument('--offer-storage-migration', action='store_true')
    parser.add_argument('--recover-storage', action='store_true')
    parser.add_argument('--upgrade-storage', action='store_true', help='Explicit consent wizard for production SQLite upgrade')
    args = parser.parse_args(arguments)
    if args.offer_storage_migration and args.isolated_data_dir is None:
        parser.error('--offer-storage-migration requires --isolated-data-dir')
    return StartupOptions(args.isolated_data_dir, args.offer_storage_migration, args.recover_storage, args.upgrade_storage)


def stop_desktop_storage(app):
    session = getattr(app, 'storage_session', None)
    if session is None or session.closed:
        return
    try:
        state = getattr(app, 'lifecycle', None)
        if state is not None:
            state.exiting = state.stopped = True
        chat = getattr(app, 'chat_runtime', None)
        if chat is not None:
            chat.stop()
        app.stop_native_reminders()
        tray = getattr(app, 'tray_icon', None)
        if tray is not None:
            tray.stop()
            app.tray_icon = None
        # All business writes are owner-thread dispatched. Exiting cancels late
        # queued writes; stopping HTTP/model admission does not wait on Tk itself.
        session.close()
    except BaseException:
        _QUARANTINED_DESKTOPS.append(app)
        raise


def create_desktop_app(options, app_class, *, instance=None, startup_complete=lambda: None, **callbacks):
    session = open_desktop_storage(options, **callbacks)
    try:
        startup_complete()
    except BaseException:
        session.close()
        raise
    app = app_class.__new__(app_class)
    app.tk = None  # Tk.__getattr__ must be safe even if Tcl initialization fails.
    app.storage_session = session
    try:
        app_class.__init__(app, store=session.store, instance=instance)
        return app
    except BaseException:
        stop_desktop_storage(app)
        # Constructor failures must not leave a hidden Tk root and timers alive.
        if getattr(app, 'tk', None) is not None:
            try:
                for job in app.tk.call('after', 'info'):
                    app.after_cancel(job)
                app.destroy()
            except Exception:
                pass  # Preserve the startup exception; authority is already closed.
        raise
