"""Schema-9 JSON adapter. Store is the ONLY authoritative collection owner."""
from copy import deepcopy
from dataclasses import asdict
import hashlib
import json
import uuid

from desktop_calendar.storage.calendar_repository import SnapshotToken, RepositoryCommit, RepositoryConflictError
from desktop_calendar.storage.store_repository_model import StoreRepositoryModel
from data_compat import DataCompatibilityError, decode_calendar_data


class JsonCalendarRepository(StoreRepositoryModel):
    def __init__(self, store):
        super().__init__(store)
        self._session = uuid.uuid4().hex
        self._generation = 0

    def revision(self):
        return SnapshotToken(self._session, self._generation)

    def invalidate_snapshots(self):
        self._generation += 1

    def read_document(self):
        raw = decode_calendar_data(self.legacy_store.data_file.read_bytes(),
                                   supported=self.legacy_store.supported_schema, app_version=self.legacy_store.application_version)
        self._generation += 1  # Reload invalidates session snapshots, including restore.
        return raw

    def write_current(self):
        store = self.legacy_store
        if store.load_error:
            raise DataCompatibilityError(f'当前数据未能安全加载，已拒绝保存：{store.load_error}')
        try:
            disk = store.data_file.read_bytes()
        except FileNotFoundError:
            pass
        else:
            decode_calendar_data(disk, supported=store.supported_schema, app_version=store.application_version)
        if store._migration_backup_pending and store.data_file.exists():
            from data_backup import automatic_backup
            automatic_backup(store.data_file, reason='before-migration', force=True)
            store._migration_backup_pending = False
        store.data_file.parent.mkdir(parents=True, exist_ok=True)
        notifications = sorted(store.notified, key=lambda item: item[-16:])[-600:]
        payload = dict(version=store.supported_schema, events=[asdict(e) for e in store.events],
            categories=[asdict(c) for c in store.sorted_categories()], routines=[asdict(r) for r in store.routines],
            date_states=store.date_states, settings=store.settings, notified=notifications)
        temporary = store.data_file.with_suffix(store.data_file.suffix + '.tmp')
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
        temporary.replace(store.data_file)
        store.notified = set(notifications)
        self._generation += 1

    def _disk_digest(self):
        try:
            with self.legacy_store.data_file.open('rb') as stream:
                return hashlib.file_digest(stream, 'sha256').digest()
        except FileNotFoundError:
            return None

    def apply_changes(self, changes, *, expected_revision=None, preference_updates=None):
        from calendar_core import MutationUncertainError
        store = self.legacy_store
        if store.load_error:
            raise DataCompatibilityError(store.load_error)
        if expected_revision is not None and expected_revision != self.revision():
            raise RepositoryConflictError('快照已变化，请重新读取后提交。')
        candidates = self._prepare_changes(changes)
        if preference_updates:
            candidates['settings'] = {**store.settings, **deepcopy(preference_updates)}
        if all(getattr(store,key) == value for key,value in candidates.items()):
            return RepositoryCommit(False,self.revision())
        original_digest = self._disk_digest()
        before = {key:getattr(store,key) for key in candidates}
        before.setdefault('notified',store.notified)
        for key,value in candidates.items(): setattr(store,key,value)
        try:
            store.save()  # Legacy hook; delegates back to write_current exactly once.
        except BaseException as exc:
            try: unchanged = self._disk_digest() == original_digest
            except OSError: unchanged = False
            if not unchanged:
                store.load_error = '保存结果待核查，已停止继续写入；请重新加载并核对数据，不要重复操作。'
                raise MutationUncertainError(store.load_error) from exc
            for key,value in before.items(): setattr(store,key,value)
            raise
        return RepositoryCommit(True,self.revision())

    def write_preferences(self, updates):
        """Update selected settings keys via Store.save when values change."""
        store = self.legacy_store
        updated = deepcopy(dict(updates))
        if all(key in store.settings and store.settings[key] == value for key, value in updated.items()):
            return RepositoryCommit(False, self.revision())
        previous = {key: (key in store.settings, store.settings.get(key)) for key in updated}
        store.settings.update(updated)
        try:
            store.save()
        except BaseException:
            for key, (existed, value) in previous.items():
                if existed:
                    store.settings[key] = value
                else:
                    store.settings.pop(key, None)
            raise
        return RepositoryCommit(True, self.revision())

    def close(self):
        """JSON owns no persistent connection."""
