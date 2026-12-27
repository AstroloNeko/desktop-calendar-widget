"""Deterministic external tools. All grant checks and writes run on the calendar owner."""
from datetime import date
from dataclasses import asdict
from hashlib import sha256
import json
import os
import re
import secrets
import time

from desktop_calendar import quick_memos
from desktop_calendar.reminders.reminder_rules import stored_event_rule
from event_input import build_event_candidate

TIME_WRITES = ('time_create','time_move')
SCOPES = dict(time_create='events.create', time_move='events.update', time_capabilities='events.read', time_range='events.read',
              events_list='events.read', events_get='events.read', ddl_list='events.read',
              categories_list='categories.read', events_create='events.create',
              events_update='events.update', events_complete='events.complete', memos_create='memos.create')
FIELDS = {'title', 'date', 'time', 'category_id', 'event_type'}
ID = re.compile('[0-9a-f]{32}')


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def check(condition, code='invalid_arguments'):
    if not condition:
        raise ValueError(code)


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.' + secrets.token_hex(16) + '.tmp')
    with tmp.open('xb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)


def _fingerprint(op):
    check(ID.fullmatch(op))
    return sha256(op.encode('ascii')).hexdigest()


def _ledger(path, protection):
    if not path.exists():
        return set()
    data = json.loads(protection.decrypt(path.read_bytes()))
    check(data['version'] == 1 and isinstance(data['ids'], list)
          and all(re.fullmatch('[0-9a-f]{64}', item) for item in data['ids']))
    return set(data['ids'])


def _retire(path, protection, retired, grants):
    # Retain even uncertain reservations. Never export a prior caller's receipt.
    merged = retired.union(_fingerprint(op) for g in grants.values() for op in g['records'])
    if merged != retired:
        atomic(path, protection.encrypt(encode(dict(version=1, ids=sorted(merged)))))
        check(_ledger(path, protection) == merged, 'configuration_unavailable')
    return merged


def load_integration(folder, protection, epoch):
    """Retire before a new epoch can overwrite the last usable grant ledger."""
    path = folder / 'integration.dpapi'
    ledger = folder / 'retired-operations.dpapi'
    retired = _ledger(ledger, protection)
    identity = [str(path.resolve()), epoch]
    if not path.exists():
        return True, {}, retired
    data = json.loads(protection.decrypt(path.read_bytes()))
    check(data['version'] == 1 and type(data['agent']) is bool)
    check(not data.get('hasRetired') or retired)
    if data['profile'] == identity:
        return data['agent'], data['grants'], retired
    return data['agent'], {}, _retire(ledger, protection, retired, data['grants'])


class Tools:
    def __init__(self, runtime, emit, *, time_protection=None):
        self.r = runtime
        self.emit = emit
        self.timed = time_protection is not None
        if self.timed:
            from .time_runtime import TimeRuntime
            check(isinstance(runtime,TimeRuntime) and runtime.isolated_root is not None, 'denied')
            folder = runtime.isolated_root / 'ai-assistant'
            self.protection = time_protection
        else:
            config = runtime._core.configuration
            folder = config.folder
            self.protection = config.protector
        self.path = folder / 'integration.dpapi'
        self.identity = [str(self.path.resolve()), self.cursor()['epoch']]
        self.pending = {}
        self.enabled = True
        self.grants = {}
        self.agent = True
        self.broken = False
        try:
            self.agent, self.grants, self.retired = load_integration(
                folder, self.protection, self.identity[1])
        except Exception:
            self.broken = True
            self.agent = False

    def credential(self, key):
        return self.path.with_name('tools-' + key + '.dpapi')

    def save(self):
        data = dict(version=1, profile=self.identity, grants=self.grants, agent=self.agent,
                    hasRetired=bool(self.retired))
        atomic(self.path, self.protection.encrypt(encode(data)))

    def control(self, command, p):
        """Private desktop pipe only. Secrets never travel to the renderer."""
        check(not self.broken, 'configuration_unavailable')
        if command == 'toolsState':
            state = dict(agent=self.agent, grants=[dict(id=k, kind=g['kind'], label=g['label'],
                         scopes=g['scopes']) for k,g in self.grants.items()])
            if self.timed:
                state['timeAccess'] = 'read' if self.r.snapshot['series'] else 'readWrite'
            return state
        if command == 'toolsDecision':
            return self.decide(p['ticket'], p['approve'], p.get('warningsAccepted',False))
        old = self.grants.copy(), self.agent
        if command == 'toolsGrant':
            if self.timed:
                allowed = {'events.read', 'categories.read'}
                if not self.r.snapshot['series']:
                    allowed.update(('events.create', 'events.update', 'memos.create'))
                check(isinstance(p['scopes'], list) and set(p['scopes']) <= allowed)
            check(p['kind'] in ('cli','mcp') and re.fullmatch(r'[\w .-]{1,48}', p['label']))
            check(isinstance(p['scopes'], list) and p['scopes'] and set(p['scopes']) <= set(SCOPES.values()))
            if {'events.update','events.complete'}.intersection(p['scopes']):
                check('events.read' in p['scopes'])
            check(len(self.grants)<16)
            key = secrets.token_hex(16)
            self.grants[key] = dict(kind=p['kind'], label=p['label'], scopes=sorted(set(p['scopes'])),
                                    secret=secrets.token_hex(32), records={})
        elif command == 'toolsRevoke':
            key = p['id']
            check(key in self.grants)
            self.retired = _retire(self.path.with_name('retired-operations.dpapi'),
                                   self.protection, self.retired, {key:self.grants[key]})
            del self.grants[key]
        elif command == 'toolsAgent':
            check(type(p['enabled']) is bool)
            self.agent = p['enabled']
        else:
            raise ValueError('unknown_method')
        try:
            if command == 'toolsGrant':
                # The CLI reads only its own bootstrap secret, never the server ledger.
                grant = self.grants[key]
                data = dict(version=1, client=key, kind=grant['kind'], secret=grant['secret'])
                atomic(self.credential(key), self.protection.encrypt(encode(data)))
            self.save()
        except Exception:
            self.grants, self.agent = old
            raise
        if command == 'toolsRevoke':
            self.pending = {k:v for k,v in self.pending.items() if v[0]!=key}
            try:
                self.credential(key).unlink(missing_ok=True)
            except OSError:
                return dict(id=key, revoked=True, cleanupRequired=True)
        return dict(id=key) if command=='toolsGrant' else dict(ok=True)

    def cursor(self):
        return self.r._cursor() if self.timed else self.r.cursor()

    def revision(self):
        return sha256(encode(self.cursor())).hexdigest()

    def read(self, method, a, client):
        revision = self.revision()

        if method == 'time_capabilities':
            check(not a)
            return dict(transport=1, readContracts=[2] if self.timed else [1,2],
                        writeContracts=([2] if not self.r.snapshot['series'] else []) if self.timed else [1],
                        rangeDays=31, endExclusive=True)
        if method == 'time_range':
            from .open_time import time_range
            snapshot = self.r.snapshot if self.timed else self.r._store.repository.read_calendar_snapshot()
            check(asdict(snapshot['revision']) == self.cursor()['revision'], 'stale_cursor')
            return time_range(snapshot, revision, client, a)

        if self.timed:
            # Category identity survives conversion. A v1 event row cannot
            # represent the complete time contract, even on a mixed profile.
            check(method=='categories_list','unsupported_version')
            from .time_desktop import QuickContext
            store = QuickContext(self.r.snapshot)
        else:
            store = self.r._store

        def row(e):
            check(e is not None, 'not_found')
            return dict(id=e.id,title=e.title,date=str(e.due_date),time=e.due[11:16] if e.has_time else None,
                        end=str(store.event_end_date(e)),event_type=e.event_type,done=e.done,
                        category_id=e.category_id,revision=revision)

        if method=='events_get':
            check(set(a)=={'id'} and isinstance(a['id'],str))
            return row(store.event_by_id(a['id']))
        categories = method=='categories_list'
        check(set(a) <= ({'cursor','limit'} if categories else {'start','end','cursor','limit','done'}))
        size = a.get('limit',50)
        check(type(size) is int and 1<=size<=100)
        signature = sha256(encode([client,method,revision,{k:v for k,v in a.items() if k!='cursor'}])).hexdigest()
        offset = 0
        if 'cursor' in a:
            stamp, n = a['cursor'].split('.')
            check(stamp==signature and re.fullmatch('[0-9]{1,9}',n),'stale_cursor')
            offset = int(n)
        if categories:
            rows = [dict(id=c.id,name=c.name) for c in store.sorted_categories()]
        else:
            start,end = date.fromisoformat(a['start']),date.fromisoformat(a['end'])
            check(0 <= (end-start).days <= 365 and 1900<=start.year<=end.year<=2200)
            check('done' not in a or type(a['done']) is bool)
            rows = []
            for e in store.events:
                if e.due_date>end or ('done' in a and e.done!=a['done']):
                    continue
                if method=='ddl_list':
                    if not store.event_has_deadline(e) or not start<=store.event_end_date(e)<=end:
                        continue
                elif not any(start<=d<=end for d in store.event_dates(e)):
                    continue
                rows.append(e)
            rows.sort(key=lambda e:(e.due,e.id))
        page = rows[offset:offset+size]
        return dict(items=page if categories else [row(e) for e in page],
                    nextCursor=f'{signature}.{offset+size}' if len(rows)>offset+size else None)

    def proof(self, rec):
        if rec['method'] in TIME_WRITES:
            if self.timed:
                from .time_external import proof
                return proof(self.r,rec)
            return dict(status='unknown')
        if rec['method']=='memos_create':
            c = self.cursor()
            proof = self.r._request('memoReceipt',dict(session=c['session'],epoch=c['epoch'],operation=rec['key']))
            if proof['committedRevision'] is not None:
                return dict(status='committed',data=dict(id=proof['id'],undo=False))
        elif not self.timed:
            key = 'bridge:'+str(self.identity[1])+':'+rec['key']
            proof = self.r._store.repository.receipt(key)
            if proof and proof['changed']:
                ids = json.loads(proof['affected_ids'])['events']
                if len(ids)==1:
                    return dict(status='committed',data=dict(id=ids[0],committedRevision=proof['committed_revision']))
        return dict(status='unknown')

    def expire(self):
        for ticket, entry in list(self.pending.items()):
            if entry[2]<=time.monotonic() or entry[3]!=self.revision():
                del self.pending[ticket]
                rec = self.grants[entry[0]]['records'][entry[1]]
                rec['expired'] = True

    def invoke(self, client, req):
        check(self.enabled and client in self.grants,'denied')
        g = self.grants[client]
        check(type(req['version']) is int and req['version']==1,'unsupported_version')
        method,a = req['method'],req['args']
        check(isinstance(a,dict) and isinstance(req['requestId'],str) and 1<=len(req['requestId'])<=80)
        fields = {'version','method','args','requestId'}
        self.expire()
        if method in ('operations_get','operations_cancel'):
            check(set(req)==fields and set(a)=={'operationId'})
            op = a['operationId']
            rec = g['records'].get(op)
            check(rec and SCOPES[rec['method']] in g['scopes'],'not_found')
            return self.status(client,op,rec,method=='operations_cancel')
        check(method in SCOPES and SCOPES[method] in g['scopes'],'denied')
        if SCOPES[method].endswith('.read'):
            check(set(req)==fields)
            return dict(status='ok',data=self.read(method,a,client))
        check(set(req)==fields|{'operationId'} and ID.fullmatch(req['operationId']))
        op = req['operationId']
        digest = sha256(encode([method,a])).hexdigest()
        rec = g['records'].get(op)
        if rec:
            check(rec['hash']==digest,'operation_conflict')
            return self.status(client,op,rec,False)
        check(_fingerprint(op) not in self.retired, 'operation_conflict')
        check(len(g['records'])<4096,'grant_full')
        if method in TIME_WRITES:
            check(self.timed,'unsupported_version')
            from .time_external import propose
            return propose(self,client,op,method,a,digest)
        if method=='memos_create':
            check(not self.timed or not self.r.snapshot['series'],'series_read_only')
            check(set(a)=={'content'})
            check(quick_memos._content(a['content']))
        else:
            check(not self.timed,'unsupported_version')
            new = method=='events_create'
            if new:
                check(set(a)<=FIELDS and {'title','date'}<=set(a))
                values,current = a,None
            else:
                complete = method=='events_complete'
                check(set(a)==({'id','expectedRevision'} if complete else {'id','expectedRevision','patch'}))
                check(a['expectedRevision']==self.revision(),'conflict')
                check(isinstance(a['id'],str) and a['id']!='new')
                current = self.r._store.event_by_id(a['id'])
                check(current is not None,'not_found')
                values = dict(done=True) if complete else a['patch']
                check(complete or (isinstance(values,dict) and values and set(values)<=FIELDS))
            candidate = build_event_candidate(
                dict(values), current=current, identifier='preview' if new else current.id,
                context=self.r._store)
            if not new:
                check(len(self.pending)<8,'busy')
                review = self._review(current, candidate, method, op)
        rec = self.reserve(g,op,method,digest)
        if method=='memos_create':
            c = self.cursor()
            repo = self.r.repo if self.timed else self.r._store.repository
            self.r._request('memoCreate',dict(content=a['content'],session=c['session'],epoch=c['epoch'],
                expectedRevision=repo.read_memos()['revision'],operation=rec['key']))
            self.emit(dict(method='tools.memo',params={}))
            return self.proof(rec)
        if new:
            return self.commit(rec,'new',values)
        ticket = secrets.token_hex(24)
        self.pending[ticket]=(client,op,time.monotonic()+120,self.revision(),current.id,values)
        self.emit(dict(method='tools.review',params=dict(ticket=ticket,client=client,label=g['label'],
            kind=g['kind'],target=self.read('events_get',{'id':current.id},client),patch=values,
            summary=review,expiresAt=int((time.time()+120)*1000))))
        return dict(status='pending')

    def reserve(self,g,op,method,digest,**extra):
        # Persist a non-reusable reservation before dispatch. A crash or an evicted
        # memo receipt leaves unknown, never a fresh opportunity to run this ID.
        rec = dict(method=method,hash=digest,key=secrets.token_hex(16), **extra)
        g['records'][op] = rec
        try:
            self.save()
        except Exception:
            del g['records'][op]
            raise
        return rec

    def _review(self, current, candidate, method, op):
        # Desktop-only projection. The ticket still owns the original patch and revision.
        store = self.r._store

        def fields(e):
            category = store.category_by_id(e.category_id) if e.category_id else None
            dates = store.event_dates(e)
            return {
                '标题': e.title,
                '类型': {'ddl': 'DDL', 'general': '普通', 'urgent': '紧急'}[e.event_type],
                '开始日期': str(e.due_date),
                '首个有效日': str(dates[0]),
                '结束日期': str(dates[-1]),
                '时刻': e.due[11:16] if e.has_time else '未设置',
                '分类': f'{category.name if category else "未知"} ({e.category_id})' if e.category_id else '无分类',
                '颜色': f'{e.color} · ' + ('跟随分类' if e.color_mode == 'inherit' else '自定义'),
                '提醒': '无' if e.reminder is None else f'提前 {e.reminder} 分钟',
                '状态': '已完成' if e.done else '未完成',
            }

        before, after = fields(current), fields(candidate)
        # A single-day move should read as one change, not three identical rows.
        for key in ('首个有效日', '结束日期'):
            if all(item[key] == item['开始日期'] for item in (before, after)):
                del before[key], after[key]
        return dict(scope=SCOPES[method], operation=op, rows=[
            dict(field=k, before=v, after=after[k]) for k, v in before.items()
        ])

    def status(self,client,op,rec,cancel):
        for ticket,entry in self.pending.items():
            if entry[:2]==(client,op):
                if not cancel:
                    return dict(status='pending')
                del self.pending[ticket]
                rec['cancelled']=True
                self.save()
                self.emit(dict(method='tools.reviewClosed', params=dict(ticket=ticket)))
                break
        if rec.get('unchanged'):
            return dict(status='unchanged')
        if rec.get('expired'):
            return dict(status='expired')
        return dict(status='cancelled') if rec.get('cancelled') else self.proof(rec)

    def decide(self,ticket,approve,warnings=False):
        self.expire()
        check(type(approve) is bool and self.enabled and ticket in self.pending,'expired')
        client,op,expires,revision,target,values = self.pending.pop(ticket)
        grant = self.grants[client]
        rec = grant['records'][op]
        check(SCOPES[rec['method']] in grant['scopes'],'denied')
        if not approve:
            rec['cancelled']=True
            self.save()
            return dict(status='cancelled')
        if rec['method'] in TIME_WRITES:
            from .time_external import commit
            return commit(self,rec,values,revision,expires,warnings)
        return self.commit(rec,target,values)

    def commit(self,rec,target,values):
        rule = None if target=='new' else stored_event_rule(self.r._store.settings,target)
        result = self.r._request('saveEvent',dict(cursor=self.r.cursor(),operation=rec['key'],id=target,
                                                  payload=json.dumps(dict(values=values,rule=rule))))
        if not result['changed']:
            rec['unchanged'] = True
            self.save()
            return dict(status='unchanged')
        return self.proof(rec)
