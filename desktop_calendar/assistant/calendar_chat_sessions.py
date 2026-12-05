"""Bounded durable chat/operation journal; separate from calendar JSON.

Every payload is protected for the current Windows user. SQLite FULL-sync WAL
is the intent/result journal; it is never an alternative calendar database.
"""
import json
from heapq import nlargest
import secrets
import sqlite3
import threading
import time
from contextlib import closing, contextmanager
from pathlib import Path
import stat
import re

from desktop_calendar.assistant.calendar_chat_protocol import ChatError


def _retired_record(kind, value):
    """Use terminal states understood by the shipped v0.14 confirmation path."""
    if kind == 'session':
        # Keep the transcript, discard executable plans and referents from the
        # previous calendar, including unfinished multi-turn disambiguation.
        return {key: value[key] for key in ('session_id', 'created_at', 'messages')} | dict(
            selected=None, candidates=[], pending=None, clarification=None)
    if kind in ('operation', 'task') and value['status'] in ('pending', 'ready', 'needs_clarification'):
        updated = dict(value, status='cancelled', error_code='operation_conflict',
                       error_message='日历档案已恢复，请重新预览。')
        if value.get('preview', {}).get('object_type') == 'batch_delete':
            updated['stage'] = 'cancelled'
        return updated
    if kind == 'request':
        response = value.get('response') or {}
        pending = response.get('pending_operation') or {}
        task = response.get('task') or {}
        if (not response.get('operation_result') and
                (response.get('status') in ('pending','ready','confirmation_required','clarification_required')
                 or pending.get('status') in ('pending','ready') or task.get('status') in ('ready','needs_clarification'))):
            from desktop_calendar.assistant.calendar_chat_protocol import envelope
            return dict(value, response=envelope(response.get('session_id'), response.get('request_id'),
                        status='cancelled', assistant_message='日历档案已恢复，请重新预览。'))
    return value


def retire_profile_journals(root):
    """Under the profile lease, revoke authority before publishing a restore.

    Each committed retirement is monotonic even if a later journal or the
    calendar replacement fails. Never restore executable rights on rollback.
    """
    from desktop_calendar.assistant.llm_provider import UserProtection
    folder = Path(root) / 'ai-assistant'
    def safe(path, directory=False):
        try:
            info = path.lstat()
        except FileNotFoundError:
            return False
        if (getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT or
                (not directory and info.st_nlink > 1) or
                not (stat.S_ISDIR if directory else stat.S_ISREG)(info.st_mode)):
            raise ValueError('聊天记录路径不安全，档案恢复已停止。')
        return True
    if not safe(folder, True):
        return
    folders = [folder] + [p for p in folder.iterdir() if re.fullmatch('epoch-[0-9a-f]{32}',p.name)]
    for parent in folders:
        safe(parent, True)
        path = parent / 'sessions.sqlite3'
        sidecars = [safe(path.with_name(path.name + suffix)) for suffix in ('-wal','-shm','-journal')]
        if not safe(path):
            if any(sidecars):
                raise ValueError('聊天记录缺少主数据库，请先核对档案。')
            continue
        protector = UserProtection()
        with closing(sqlite3.connect(path.as_uri()+'?mode=rw', uri=True)) as db, db:
            db.execute('PRAGMA synchronous=FULL')
            db.execute('BEGIN IMMEDIATE')
            if db.execute('PRAGMA user_version').fetchone() != (1,):
                raise ValueError('聊天记录格式不兼容，档案恢复已停止。')
            rows = db.execute("SELECT rowid,kind,payload FROM records WHERE kind IN ('session','task','operation','request') ORDER BY rowid")
            for rowid, kind, blob in rows:
                value = json.loads(protector.decrypt(blob))
                updated = _retired_record(kind, value)
                if updated != value:
                    encoded = json.dumps(updated, ensure_ascii=False, separators=(',',':')).encode()
                    db.execute('UPDATE records SET payload=? WHERE rowid=?',(protector.encrypt(encoded),rowid))


class ChatJournal:
    def __init__(self, path, protector):
        self.path, self.protector = Path(path), protector
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        with self.connect() as db:
            if db.execute('PRAGMA user_version').fetchone()[0] not in (0, 1):
                raise ChatError('incompatible_chat_data', 'AI会话数据版本过新；日历数据未修改。')
            db.execute('PRAGMA user_version=1')
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('CREATE TABLE IF NOT EXISTS records (kind TEXT, id TEXT, owner TEXT, payload BLOB, PRIMARY KEY(kind,id))')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        try:
            db.execute('PRAGMA synchronous=FULL')
            with db:
                yield db
        finally:
            db.close()

    def get(self, kind, identifier, owner):
        with self.lock, self.connect() as db:
            row = db.execute('SELECT owner,payload FROM records WHERE kind=? AND id=?', (kind, identifier)).fetchone()
        if not row or row[0] != owner:
            raise ChatError('authentication_failed', '记录不存在或不属于当前身份。')
        return json.loads(self.protector.decrypt(row[1]).decode('utf-8'))

    def put(self, kind, identifier, owner, payload):
        raw = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode('utf-8')
        if len(raw) > 512_000:
            raise ChatError('capacity_exceeded', '会话内容过长，请新建会话。')
        encrypted = self.protector.encrypt(raw)
        with self.lock, self.connect() as db:
            # Never overwrite another principal's row, even on a caller-supplied ID collision.
            db.execute('INSERT INTO records VALUES(?,?,?,?) ON CONFLICT(kind,id) DO UPDATE SET payload=excluded.payload WHERE owner=excluded.owner',
                       (kind, identifier, owner, encrypted))

    def transition(self, kind, identifier, owner, before, after):
        """Compare state and preview revision inside a single SQLite write transaction."""
        with self.lock, self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT payload FROM records WHERE kind=? AND id=? AND owner=?',
                             (kind, identifier, owner)).fetchone()
            current = json.loads(self.protector.decrypt(row[0])) if row else {}
            if not row or any(current.get(key) != value for key, value in before.items()):
                raise ChatError('operation_conflict', '操作已更新，请查看当前结果。')
            raw = json.dumps(after, ensure_ascii=False, allow_nan=False).encode()
            if len(raw) > 512_000:
                raise ChatError('capacity_exceeded', '操作记录过长。')
            db.execute('UPDATE records SET payload=? WHERE kind=? AND id=? AND owner=?',
                       (self.protector.encrypt(raw), kind, identifier, owner))

    def all(self, kind, owner):
        with self.lock, self.connect() as db:
            rows = db.execute('SELECT id FROM records WHERE kind=? AND owner=?', (kind, owner)).fetchall()
        return [self.get(kind, row[0], owner) for row in rows]

    @staticmethod
    def read_recent(path, protector, kind, owner, limit, *, time_field):
        path = Path(path)
        if not path.is_file():
            return []
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=2)) as db:
            rows = db.execute('SELECT payload FROM records WHERE kind=? AND owner=? ORDER BY rowid DESC',
                              (kind, owner))
            decoded = (json.loads(protector.decrypt(row[0]).decode('utf-8')) for row in rows)
            return nlargest(limit, decoded, key=lambda record: record[time_field])

    def create_session(self, owner):
        if len(self.all('session', owner)) >= 50:
            raise ChatError('capacity_exceeded', '最多保留50个会话，请先清除旧会话。')
        identifier = secrets.token_urlsafe(24)
        session = dict(session_id=identifier, created_at=time.time(), messages=[], selected=None, candidates=[], pending=None, clarification=None)
        self.put('session', identifier, owner, session)
        return session

    def clear_session(self, owner, identifier):
        session = self.get('session', identifier, owner)
        if session['pending']:
            operation = self.get('operation', session['pending'], owner)
            if operation['status'] == 'pending':
                operation['status'] = 'cancelled'
                self.put('operation', operation['operation_id'], owner, operation)
        # Keep terminal operation/request receipts for deduplication, not chat messages.
        with self.lock, self.connect() as db:
            db.execute('DELETE FROM records WHERE kind=? AND id=? AND owner=?', ('session', identifier, owner))

    def check_capacity(self):
        # Fail closed rather than prune safety receipts and allow duplicate execution.
        with self.connect() as db:
            count = db.execute('SELECT count(*) FROM records').fetchone()[0]
        if count >= 10000 or self.path.stat().st_size > 64*1024*1024:
            raise ChatError('capacity_exceeded', 'AI本地记录已达到容量上限，已停止新增操作；日历不受影响。')
