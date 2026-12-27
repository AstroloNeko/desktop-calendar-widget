"""Storage authority, initialization, explicit migration and recovery.

Cooperating runtimes hold an exclusive OS lease for their entire lifetime.
The installer also coordinates application and update mutexes. A lease alone
cannot prevent an incompatible historical executable from starting.
"""
from contextlib import contextmanager, closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import uuid

# Keep lease handles alive if a slow model prevents complete runtime shutdown.
_QUARANTINED = {}

from calendar_core import DATA_DIR, Store
from desktop_calendar.storage.authority_state import LifecycleError, read_authority_state
from desktop_calendar.storage.calendar_migration import dry_run_migration
from desktop_calendar.storage.calendar_migration_validation import validate_source, ValidationResult, _validate_document
from desktop_calendar.storage.sqlite_calendar_repository import SqliteCalendarRepository
from desktop_calendar.storage.sqlite_calendar_schema import APPLICATION_ID, SCHEMA_VERSION


def digest(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def durable_new(path, data):
    with Path(path).open('xb') as stream:
        stream.write(data);stream.flush();os.fsync(stream.fileno())


def inspect_database(path, *, validate_memos=False):
    """Read-only, never initializes a missing database or changes journal mode."""
    path=Path(path)
    if not path.is_file():raise LifecycleError('database_missing')
    try:
        with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
            if db.execute('PRAGMA application_id').fetchone()[0]!=APPLICATION_ID or db.execute('PRAGMA user_version').fetchone()[0]!=SCHEMA_VERSION:
                raise LifecycleError('database_schema')
            if db.execute('PRAGMA quick_check').fetchall()!=[('ok',)] or db.execute('PRAGMA foreign_key_check').fetchone():
                raise LifecycleError('database_integrity')
            rows=db.execute('SELECT id,revision FROM calendars').fetchall()
            if len(rows)!=1:raise LifecycleError('database_identity')
            expected={'schema_migrations','calendars','events','categories','routines','routine_weekdays',
                'habit_completions','habit_schedule_history','date_states','preferences','reminder_delivery_state','operation_receipts'}
            tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if tables!=expected:raise LifecycleError('unexpected_database_tables')
            if validate_memos:
                from desktop_calendar import quick_memos
                row = db.execute('SELECT value_json FROM preferences WHERE key=?', (quick_memos.KEY,)).fetchone()
                if row:
                    try:
                        quick_memos.decode(row[0])
                    except quick_memos.MemoError:
                        raise LifecycleError('memo_invalid_document') from None
            db.row_factory=sqlite3.Row
            raw=SqliteCalendarRepository._document(None,db)
            validation=ValidationResult();_validate_document(raw,validation)
            if not validation.valid:raise LifecycleError('invalid_database_business_snapshot')
            return dict(calendar_id=rows[0][0],revision=rows[0][1],schema=SCHEMA_VERSION)
    except sqlite3.Error as exc:raise LifecycleError('database_unreadable') from exc


def empty_calendar(store):
    """Preferences do not make a fresh calendar nonempty; user data does."""
    return not (store.load_error or store.events or store.categories or store.routines
                or store.date_states or store.notified or store.repository.read_memos()['items'])


class DirectoryLease:
    def __init__(self, root):self.path=Path(root)/'.calendar-lease';self.stream=None
    def __enter__(self):
        if self.path.is_symlink():raise LifecycleError('unsafe_lease_path')
        self.stream=self.path.open('a+b')
        try:
            if os.name=='nt':
                import msvcrt
                self.stream.seek(0);msvcrt.locking(self.stream.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(self.stream.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as exc:
            self.stream.close();self.stream=None
            raise LifecycleError('directory_busy') from exc
        return self
    def __exit__(self,*args):
        if self.stream:
            # OS releases locks on close and on process termination.
            self.stream.close();self.stream=None


class StorageLifecycle:
    def __init__(self, directory, *, isolated=False, existing_only=False, migration_authorized=False, checkpoint=lambda name:None):
        self.root=Path(directory).resolve()
        actual=DATA_DIR.resolve()
        if not existing_only and not migration_authorized and (not isolated or self.root==actual or actual in self.root.parents):
            raise LifecycleError('explicit_isolated_directory_required')
        self.existing_only = existing_only
        self.root.mkdir(parents=True,exist_ok=True)
        self.state_path=self.root/'storage-state.json'
        self.witness=self.root/'.storage-managed'
        self.checkpoint=checkpoint

    def lease(self):return DirectoryLease(self.root)

    def migrate_time(self, confirm):
        from .time_activation import migrate
        return migrate(self, confirm)

    def resume_time_migration(self):
        from .time_activation import resume
        return resume(self)

    def _path(self,name):
        if not isinstance(name,str) or Path(name).name!=name or name in ('','.','..'):
            raise LifecycleError('unsafe_state_path')
        path=self.root/name
        if path.is_symlink() or path.resolve().parent!=self.root:raise LifecycleError('unsafe_state_path')
        return path

    def _read(self):
        return read_authority_state(self.root)

    def uninitialized_desktop_source(self):
        """Under the desktop lease, recognize JSON or prove the profile is new."""
        from data_backup import BackupError, MAX_DATA_BYTES, validate_data
        entries = {path.name.casefold(): path for path in self.root.iterdir()}
        source = entries.get('calendar_data.json')
        # A database without its authority metadata is never evidence of fresh
        # storage, even if an old JSON archive still sits beside it.
        if any(name == 'calendar_data.json.tmp' or name.endswith(('.sqlite', '.sqlite3', '.db', '-wal', '-shm', '-journal'))
               or name.startswith(('.state-', 'candidate-', 'before-restore-', 'disaster-original-'))
               for name in entries):
            raise LifecycleError('unrecognized_storage_recovery_required：发现未能确认权威状态的数据库或写入残留，未打开或覆盖原文件。')
        if source is None:
            nondata = {'.calendar-lease', 'calendar.log'}
            if entries.keys() - nondata or any(path.is_symlink() or not path.is_file() for path in entries.values()):
                raise LifecycleError('unrecognized_history_recovery_required：目录中有未识别的历史文件，未初始化空日历，请保留原目录并核对。')
            return None
        source = self._path(source.name)
        if source != self.root / 'calendar_data.json':
            raise LifecycleError('unrecognized_calendar_filename')
        try:
            with source.open('rb') as stream:
                data = stream.read(MAX_DATA_BYTES + 1)
            raw = validate_data(data)
            if 'events' not in raw:
                raise BackupError('缺少可识别的事项集合。')
        except (OSError, BackupError) as exc:
            raise LifecycleError(f'invalid_source: {exc}') from exc
        return source

    def _initialize_desktop(self):
        """Caller holds the desktop lease; never serializes a JSON authority."""
        if self._read()['state'] != 'NOT_STARTED' or self.uninitialized_desktop_source() is not None:
            raise LifecycleError('initialization_requires_fresh_profile')
        token = uuid.uuid4().hex
        candidate = self._path('candidate-' + token + '.sqlite3')
        state = dict(format=1, state='PREPARING', operation='initialize', epoch=token,
                     candidate=candidate.name, database='calendar-' + token + '.sqlite3',
                     created_at=datetime.now(timezone.utc).isoformat())
        durable_new(self.witness, b'Native SQLite profile initialization v1\n')
        self._write(state)
        # Reserve only our unique candidate. PREPARING failures retain evidence
        # for diagnosis; STAGED and later use the standard recovery protocol.
        durable_new(candidate, b'')
        store = Store(candidate, repository_factory=SqliteCalendarRepository)
        try:
            if not empty_calendar(store):
                raise LifecycleError('invalid_initial_database')
            from desktop_preferences import INITIAL_DESKTOP_PREFERENCES
            store.repository.seed_initial_preferences(INITIAL_DESKTOP_PREFERENCES)
        finally:
            store.repository.close()
        state.update(state='STAGED', database_hash=digest(candidate), identity=inspect_database(candidate))
        self._write(state)
        return self._finish(state)

    def retire_journals(self):
        from desktop_calendar.assistant.calendar_chat_sessions import retire_profile_journals
        retire_profile_journals(self.root)
        self.checkpoint('JOURNALS_RETIRED')

    def _write(self,state):
        if state['state']=='STAGED' and state.get('operation') in ('restore','import_json','disaster_restore'):
            self.retire_journals()
            state['journals_retired'] = True
        temporary=self.root/('.state-'+uuid.uuid4().hex)
        durable_new(temporary,json.dumps(state,sort_keys=True).encode('utf8'))
        try:os.replace(temporary,self.state_path)
        finally:temporary.unlink(missing_ok=True)
        # File fsync + same-volume replace; directory fsync not portable on Windows.
        self.checkpoint(state['state'])

    def _verify_candidate(self,state,path):
        if digest(path)!=state['database_hash']:raise LifecycleError('candidate_changed')
        if inspect_database(path)!=state['identity']:raise LifecycleError('candidate_identity')
        if state['operation']=='migration':
            stat=self._path(state['source']).stat()
            if [stat.st_dev,stat.st_ino]!=state['source_identity']:raise LifecycleError('source_identity_changed')
            with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
                row=db.execute('SELECT committed_revision FROM operation_receipts WHERE operation_id=?',('migration:'+state['source_hash'],)).fetchone()
                if row!=(state['identity']['revision'],):raise LifecycleError('migration_receipt_missing')

    def _verify_source(self,state):
        if state['operation']=='initialize':
            epoch = state.get('epoch')
            if (not isinstance(epoch, str) or re.fullmatch(r'[0-9a-f]{32}', epoch) is None
                    or state.get('candidate') != 'candidate-' + epoch + '.sqlite3'
                    or state.get('database') != 'calendar-' + epoch + '.sqlite3'):
                raise LifecycleError('invalid_initialization_state')
            try:
                (self.root / 'calendar_data.json').lstat()
            except FileNotFoundError:
                pass
            else:
                raise LifecycleError('json_appeared_during_initialization')
        elif state['operation']=='disaster_restore':
            from desktop_calendar.storage.calendar_disaster_recovery import verify_archive
            verify_archive(self, state)
        elif state['operation']=='migration':
            if digest(self._path(state['source']))!=state['source_hash']:raise LifecycleError('source_changed')
            if digest(self._path(state['protection']))!=state['source_hash']:raise LifecycleError('protection_changed')
            if 'report_hash' in state:
                report_path=self._path(state['report'])/'migration-report.json'
                if digest(report_path)!=state['report_hash']:raise LifecycleError('migration_report_changed')
        else:
            if inspect_database(self._path(state['previous_database']))!=state['previous_identity']:
                raise LifecycleError('restore_source_changed')
            if digest(self._path(state['protection']))!=state['protection_hash']:
                raise LifecycleError('restore_protection_changed')

    def _verify_publication_source(self,state):
        self._verify_source(state)
        if 'upgrade_snapshot' in state:
            from desktop_calendar.storage.upgrade_snapshot import FOLDER, verify_snapshot
            saved = verify_snapshot(self.root / FOLDER / state['upgrade_snapshot'], self.root)
            if state['operation'] == 'import_json':
                if saved['purpose'] != 'import' or saved['storage']['epoch'] != state['previous_epoch']:
                    raise LifecycleError('import_snapshot_mismatch')
            elif saved['purpose'] != 'migration' or saved['files']['profile/calendar_data.json']['sha256'] != state['source_hash']:
                raise LifecycleError('migration_snapshot_mismatch')

    def _publication_link(self, state):
        """Only the v1 publication pair may share an inode. Never remove a replacement."""
        from .upgrade_snapshot import _exists
        token = state['epoch']
        if (not re.fullmatch('[0-9a-f]{32}',token)
                or state.get('candidate') != 'candidate-'+token+'.sqlite3'
                or state.get('database') != 'calendar-'+token+'.sqlite3'):
            raise LifecycleError('invalid_publication_names')
        candidate = self._path(state['candidate'])
        final = self._path(state['database'])
        if not _exists(final):
            raise LifecycleError('missing_publication_target')
        if not _exists(candidate):
            if final.stat().st_nlink != 1:
                raise LifecycleError('ambiguous_publication_links')
            return None
        info = final.stat()
        if info.st_nlink != 2 or not os.path.samestat(info,candidate.stat()):
            raise LifecycleError('ambiguous_publication_links')
        # A read-only WAL inspection may leave a zero-byte log and its shared
        # index. Neither holds changes. Never unlink a name with pending pages.
        for path in (candidate, final):
            for suffix in ('-wal','-journal'):
                sidecar = path.with_name(path.name+suffix)
                if _exists(sidecar) and sidecar.stat().st_size:
                    raise LifecycleError('publication_log_requires_review')
        return candidate

    def _retire_publication_link(self, state):
        if state['state'] != 'ACTIVE' or self._read() != state:
            raise LifecycleError('source_changed')
        link = self._publication_link(state)
        if link is not None:
            link.unlink()

    def _finish(self,state):
        self._verify_publication_source(state)
        if state.get('operation') in ('restore','import_json','disaster_restore') and not state.get('journals_retired'):
            self.retire_journals()
            state = dict(state, journals_retired=True)
        candidate=self._path(state['candidate']);final=self._path(state['database'])
        if state['state']=='STAGED':
            self._verify_candidate(state,candidate)
            state=dict(state,state='ACTIVATING');self._write(state)
        if final.exists():self._verify_candidate(state,final)
        else:
            self._verify_candidate(state,candidate)
            # Hard-link publication is same-volume and refuses an existing target.
            os.link(candidate,final)
            self.checkpoint('PLACED')
            self._verify_candidate(state,final)
        if state['operation']=='initialize':
            self._verify_source(state)
        self._publication_link(state)
        state=dict(state,state='ACTIVE');self._write(state)
        self._retire_publication_link(state)
        return state

    def migrate(self, *, expected_source_hash=None, expected_identity=None):
        if self.existing_only:raise LifecycleError('production_migration_disabled')
        with self.lease() as lease:
            state=self._read()
            if expected_identity and not os.path.samestat(expected_identity, self._path('calendar_data.json').stat()):
                raise LifecycleError('source_changed')
            if state['state']=='ACTIVE':raise LifecycleError('already_active')
            if expected_source_hash is not None and state['state'] in ('STAGED','ACTIVATING') and state.get('source_hash') != expected_source_hash:
                raise LifecycleError('source_changed')
            if state['state'] in ('STAGED','ACTIVATING'):return self._finish(state)
            if state['state']!='NOT_STARTED':raise LifecycleError('preparation_requires_review')
            source=self._path('calendar_data.json');validation=validate_source(source)
            if not validation.valid:raise LifecycleError('invalid_source')
            if expected_source_hash is not None and validation.source['sha256'] != expected_source_hash:
                raise LifecycleError('source_changed')
            from desktop_calendar.storage.upgrade_snapshot import create_snapshot
            reviewed = expected_identity or source.stat()
            snapshot = create_snapshot(self, lease, 'migration', expected_json=validation.source['sha256'])
            if not os.path.samestat(reviewed, source.stat()):
                raise LifecycleError('source_changed')
            token=uuid.uuid4().hex
            if not self.witness.exists():durable_new(self.witness,b'Explicit isolated storage lifecycle v1\n')
            previous_journal = state.get('journal_epoch')
            state=dict(format=1,state='PREPARING',operation='migration',epoch=token,upgrade_snapshot=snapshot.name,source=source.name,
                source_identity=[source.stat().st_dev,source.stat().st_ino],
                source_hash=validation.source['sha256'],source_schema=validation.source['json_schema'],
                protection='original-'+token+'.json',database='calendar-'+token+'.sqlite3',
                created_at=datetime.now(timezone.utc).isoformat())
            if previous_journal is not None:
                state['journal_epoch'] = previous_journal
            self._write(state)
            durable_new(self._path(state['protection']),source.read_bytes());self._verify_source(state)
            self.checkpoint('PROTECTED')
            report=dry_run_migration(source,self.root/('stage-'+token),managed_directory=self.root)
            if not report['candidate_ready']:raise LifecycleError('staging_failed')
            # Use backup API to produce a closed, standalone, WAL-independent candidate.
            store=Store(Path(report['candidate_path']),repository_factory=SqliteCalendarRepository)
            candidate=self._path('candidate-'+token+'.sqlite3')
            try:store.repository.backup_to(candidate)
            finally:store.repository.close()
            state.update(candidate=candidate.name,database_hash=digest(candidate),identity=inspect_database(candidate),report='stage-'+token,
                report_hash=digest(self.root/('stage-'+token)/'migration-report.json'))
            state['state']='STAGED';self._write(state)
            return self._finish(state)

    def _select(self):
        """Select an active SQLite database while holding the profile lease.

        This may finish a staged activation. Installer preflight must instead
        call update_source(), which can inspect an unmigrated JSON profile
        without opening a writable Store or publishing a recovery candidate.
        """
        state=self._read()
        if state['state']=='NOT_STARTED':raise LifecycleError('sqlite_not_active')
        if state['state'] in ('STAGED','ACTIVATING'):state=self._finish(state)
        if state['state']=='PREPARING' and state.get('operation')=='initialize':
            raise LifecycleError('initialization_recovery_required：首次初始化未完成，保留存储状态及候选文件，不会再建空库。')
        if state['state']!='ACTIVE':raise LifecycleError('recovery_required')
        return self._active_source(state)

    def _active_source(self, state):
        path=self._path(state['database']);identity=inspect_database(path)
        if identity['calendar_id']!=state['identity']['calendar_id'] or identity['revision']<state['identity']['revision']:
            raise LifecycleError('active_database_identity')
        return state, path

    def update_source(self):
        """Read-only selection; an installer must never advance recovery."""
        state = self._read()
        if state['state'] == 'NOT_STARTED':
            self.validate_desktop_state(state, sqlite=False)
            return self.uninitialized_desktop_source(), False
        if state['state'] != 'ACTIVE':
            raise LifecycleError('存储迁移或恢复尚未完成，已拒绝更新。')
        if state.get('operation') == 'time_upgrade':
            from .time_backup import time_source
            return time_source(self,state), True
        _, path = self._active_source(state)
        self.validate_desktop_state(state, sqlite=True)
        return path, True

    @staticmethod
    def validate_desktop_state(state, *, sqlite):
        if sqlite and not re.fullmatch(r'[0-9a-f]{32}', str(state.get('epoch', ''))):
            raise LifecycleError('invalid_storage_epoch')
        if state.get('operation') in ('restore', 'disaster_restore', 'import_json') and state.get('reminder_replay_reviewed') is not True:
            raise LifecycleError('restored_desktop_requires_review_c2')

    def backup(self,destination):
        from desktop_calendar.storage.calendar_sqlite_backup import create_sqlite_backup
        with self.lease():
            if self._read().get('operation') == 'time_upgrade':
                path,_ = self.update_source()
                return create_sqlite_backup(path,destination,time_schema=True)
            _, path = self._select()
            return create_sqlite_backup(path,destination)

    def abandon_preparation(self):
        """Explicit retry gate before activation only; retain all forensic files."""
        if self.existing_only:raise LifecycleError('production_migration_disabled')
        with self.lease():
            state=self._read()
            if state['state']!='PREPARING' or state['operation']!='migration':
                raise LifecycleError('cannot_abandon_activation')
            source=self._path(state['source'])
            if digest(source)!=state['source_hash']:raise LifecycleError('source_changed')
            if self._path(state['database']).exists():raise LifecycleError('unexpected_final_database')
            durable_new(self.root/('abandoned-'+uuid.uuid4().hex+'.json'),json.dumps(state).encode())
            previous = dict(format=1,state='NOT_STARTED')
            if 'journal_epoch' in state:
                previous.update(epoch=state['journal_epoch'], journal_epoch=state['journal_epoch'])
            self._write(previous)

    def restore(self,backup,*,authorize_replacement=False,reminder_replay_reviewed=False,expected_backup_hash=None):
        """Offline only. Explicit consent required even for a same-revision backup.

        Every restore changes the persistent epoch and starts a fresh journal/Undo
        context. Prior database and original AI history remain retained.
        """
        with self.lease() as lease:
            if self._read().get('operation') == 'time_upgrade':
                if authorize_replacement is not True or reminder_replay_reviewed is not True:
                    raise LifecycleError('time_restore_requires_explicit_review')
                from .time_backup import restore_locked
                return restore_locked(self,lease,backup,expected_backup_hash)
            return self._restore_locked(backup, authorize_replacement, reminder_replay_reviewed, expected_backup_hash)

    def _restore_locked(self, backup, authorize_replacement, reminder_replay_reviewed, expected_backup_hash):
        if expected_backup_hash is not None and digest(backup) != expected_backup_hash:
            raise LifecycleError('backup_changed_since_review')
        previous, path = self._select()
        if not authorize_replacement:raise LifecycleError('restore_requires_explicit_authorization')
        from desktop_calendar.storage.calendar_disaster_recovery import candidate_from_backup
        token=uuid.uuid4().hex
        candidate,identity=candidate_from_backup(self,backup,token)
        if expected_backup_hash is not None and digest(backup) != expected_backup_hash:
            raise LifecycleError('backup_changed_since_review')
        return self._replace_sqlite(previous, path, token, candidate, identity,
            operation='restore', reminder_replay_reviewed=reminder_replay_reviewed)

    def import_legacy_json(self, source, *, authorize_import=False, expected_source_hash=None, expected_identity=None):
        """Import a complete legacy snapshot into a genuinely empty SQLite calendar."""
        if not authorize_import or not expected_source_hash:
            raise LifecycleError('json_import_requires_explicit_review')
        from desktop_calendar.storage.calendar_disaster_recovery import candidate_from_legacy_json, read_reviewed_json
        with self.lease() as lease:
            previous, path = self._select()
            store = Store(path)
            try:
                if not empty_calendar(store):
                    raise LifecycleError('json_import_requires_empty_sqlite')
            finally:
                store.repository.close()
            if expected_identity and not os.path.samestat(expected_identity, Path(source).stat()):
                raise LifecycleError('source_changed')
            data = read_reviewed_json(source, expected_source_hash)
            from desktop_calendar.storage.upgrade_snapshot import create_snapshot
            snapshot = create_snapshot(self, lease, 'import')
            token = uuid.uuid4().hex
            candidate,identity = candidate_from_legacy_json(self, data, token)
            return self._replace_sqlite(previous, path, token, candidate, identity,
                operation='import_json', reminder_replay_reviewed=True, snapshot=snapshot)

    def _replace_sqlite(self, previous, path, token, candidate, identity, *, operation, reminder_replay_reviewed, snapshot=None):
        protection=self._path('before-restore-'+token+'.sqlite3')
        store=Store(path,repository_factory=SqliteCalendarRepository)
        try:store.repository.backup_to(protection)
        finally:store.repository.close()
        old_identity=inspect_database(path)
        if inspect_database(protection)!=old_identity:raise LifecycleError('restore_protection_identity')
        state=dict(format=1,state='STAGED',operation=operation,epoch=token,
            previous_epoch=previous['epoch'],previous_database=path.name,previous_identity=old_identity,
            protection=protection.name,protection_hash=digest(protection),candidate=candidate.name,
            database='calendar-'+token+'.sqlite3',database_hash=digest(candidate),identity=identity,
            reminder_replay_warning=True,reminder_replay_reviewed=reminder_replay_reviewed)
        if snapshot is not None:
            state['upgrade_snapshot'] = snapshot.name
        self._write(state)
        return self._finish(state)

    @contextmanager
    def runtime(self, *, acknowledge_reminder_replay=False, **options):
        """Lifetime lease prevents restoration while Store/Undo/HTTP are alive.

        Epoch-specific configuration/journal directories invalidate all previous
        pending requests without modifying the ChatJournal schema or old history.
        """
        from calendar_runtime import HeadlessRuntime
        from desktop_calendar.assistant.llm_provider import AIConfiguration
        if any(key in options for key in ('journal','configuration','repository_factory')):
            raise LifecycleError('lifecycle_owned_runtime_options')
        lease=self.lease();lease.__enter__()
        runtime=None
        try:
            state, path = self._select()
            if (state.get('operation') in ('restore', 'import_json') and options.get('notification_backend') is not None
                    and not acknowledge_reminder_replay):
                raise LifecycleError('restored_reminder_ledger_requires_review')
            config=AIConfiguration(self.root/('runtime-'+state['epoch']),options.get('protector'))
            runtime=HeadlessRuntime(path,configuration=config,**options)
            yield runtime
        finally:
            try:
                if runtime is not None:runtime.stop()
            except BaseException:
                _QUARANTINED[str(self.root)]=(runtime,lease)
                raise
            else:lease.__exit__(None,None,None)

    def retry_shutdown(self):
        item=_QUARANTINED.get(str(self.root))
        if item:
            runtime,lease=item;runtime.stop();lease.__exit__(None,None,None)
            del _QUARANTINED[str(self.root)]
