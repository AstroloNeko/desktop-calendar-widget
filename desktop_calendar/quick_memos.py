"""Local Global-sidebar content. Never include this document in UI settings or Agent context."""
from datetime import datetime, timezone
import hashlib
import json
import re
import uuid


KEY = 'quick_memos_v1'
MAX_BYTES = 256 * 1024
MAX_REVISION = 2**53 - 1
HISTORY = 32
WRITES = {'memoCreate': {'content'}, 'memoUpdate': {'id', 'content'}, 'memoDelete': {'id'}}
METHODS = {*WRITES, 'memoState', 'memoReceipt'}


class MemoError(ValueError):
    """Stable wire code only. Never interpolate a draft, raw JSON or a DB exception."""


def _id(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{32}', value)


def _content(value):
    return (isinstance(value, str) and 0 < len(value) <= 2000 and value.strip()
            and '\x00' not in value and not re.search(r'[\ud800-\udfff]', value))


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise MemoError('memo_invalid_document')
    return result


def decode(raw):
    if raw is None:
        return dict(format=1, revision=0, items=[], recent_operations=[])
    try:
        if not isinstance(raw, str) or len(raw.encode('utf8')) > MAX_BYTES:
            raise MemoError('memo_invalid_document')
        doc = json.loads(raw, object_pairs_hook=_unique)
        if (not isinstance(doc, dict) or set(doc) != {'format','revision','items','recent_operations'}
                or type(doc['format']) is not int or doc['format'] != 1
                or type(doc['revision']) is not int or not 1 <= doc['revision'] <= MAX_REVISION
                or not isinstance(doc['items'], list) or len(doc['items']) > 200
                or not isinstance(doc['recent_operations'], list)
                or len(doc['recent_operations']) != min(HISTORY, doc['revision'])):
            raise MemoError('memo_invalid_document')
        ids = set()
        for item in doc['items']:
            if (not isinstance(item, dict) or set(item) != {'id','content','created_at','updated_at'}
                    or not _id(item['id']) or item['id'] in ids or not _content(item['content'])):
                raise MemoError('memo_invalid_document')
            ids.add(item['id'])
            for field in ('created_at', 'updated_at'):
                if datetime.fromisoformat(item[field]).tzinfo is None:
                    raise MemoError('memo_invalid_document')
        operations = set()
        for i, rec in enumerate(reversed(doc['recent_operations'])):
            if (not isinstance(rec, dict) or set(rec) != {'operation','hash','revision','id','epoch'}
                    or not _id(rec['operation']) or rec['operation'] in operations
                    or not _id(rec['id']) or not _id(rec['epoch'])
                    or not re.fullmatch('[0-9a-f]{64}', rec['hash'])
                    or type(rec['revision']) is not int or rec['revision'] != doc['revision'] - i):
                raise MemoError('memo_invalid_document')
            operations.add(rec['operation'])
        return doc
    except (TypeError, ValueError, RecursionError, OverflowError):
        raise MemoError('memo_invalid_document') from None


def apply(doc, method, p):
    """Called inside BEGIN IMMEDIATE. Evicted receipts cannot authorize a stale revision."""
    digest = hashlib.sha256(json.dumps([method, p], sort_keys=True).encode()).hexdigest()
    for rec in doc['recent_operations']:
        if rec['operation'] == p['operation']:
            if rec['hash'] != digest:
                raise MemoError('memo_operation_conflict')
            return rec, True
    if doc['revision'] != p['expectedRevision']:
        raise MemoError('memo_conflict')
    if doc['revision'] == MAX_REVISION:
        raise MemoError('memo_limit')
    now = datetime.now(timezone.utc).isoformat()
    items = doc['items']
    if method == 'memoCreate':
        if len(items) >= 200:
            raise MemoError('memo_limit')
        item = dict(id=uuid.uuid4().hex, content=p['content'], created_at=now, updated_at=now)
        items.insert(0, item)
    else:
        item = next((v for v in items if v['id'] == p['id']), None)
        if item is None:
            raise MemoError('memo_not_found')
        if method == 'memoDelete':
            items.remove(item)
        else:
            item.update(content=p['content'], updated_at=now)
    doc['revision'] += 1
    rec = dict(operation=p['operation'], hash=digest, revision=doc['revision'],
               id=item['id'], epoch=p['epoch'])
    doc['recent_operations'] = (doc['recent_operations'] + [rec])[-HISTORY:]
    return rec, False


def request(runtime, method, p):
    """Serialized by CalendarRuntime. The session/epoch fence is independent of calendar edits."""
    return request_for(runtime._store.repository, runtime.cursor(), method, p)


def request_for(repo, cursor, method, p):
    session, epoch = cursor['session'], cursor['epoch']
    if method == 'memoState' and p == {}:
        doc = repo.read_memos()
        return dict(session=session, epoch=epoch, revision=doc['revision'], items=doc['items'])
    if not isinstance(p, dict) or not _id(p.get('operation')):
        raise MemoError('memo_invalid')
    if not _id(epoch) or p.get('epoch') != epoch or p.get('session') != session:
        raise MemoError('memo_stale_session')
    base = {'session','epoch','operation'}
    if method == 'memoReceipt' and set(p) == base:
        doc = repo.read_memos()
        rec = next((r for r in doc['recent_operations']
                    if r['operation'] == p['operation'] and r['epoch'] == epoch), None)
        return dict(revision=doc['revision'], committedRevision=rec and rec['revision'], id=rec and rec['id'])
    if (method not in WRITES or set(p) != base | {'expectedRevision'} | WRITES[method]
            or type(p['expectedRevision']) is not int or not 0 <= p['expectedRevision'] <= MAX_REVISION
            or ('content' in p and not _content(p['content'])) or ('id' in p and not _id(p['id']))):
        raise MemoError('memo_invalid')
    return repo.commit_memo(method, p)
