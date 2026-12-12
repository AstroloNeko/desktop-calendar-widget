"""Legacy Tk command line, application construction and ordered shutdown."""
from pathlib import Path

from desktop_storage_startup import StartupOptions, open_desktop_storage

# Retain ownership if native shutdown fails; never unlock beneath live producers.
_QUARANTINED_DESKTOPS = []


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
