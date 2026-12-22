"""Single-block proposals. Only the serial calendar owner may invoke this module."""
from copy import deepcopy
from dataclasses import asdict
from datetime import timedelta
from hashlib import sha256
from tzdata import IANA_VERSION
import json
import secrets
import time

from .open_tools import SCOPES, check, encode
from .time_contract import _shape, _zone, decode_timing, Moment
from .time_editor import draft, prepare
from .time_projection import decode_item
from .time_service import calculate, past_deadline


def _candidate(owner, method, args):
    check(not owner.snapshot['series'], 'unsupported_version')
    if method == 'time_create':
        _shape(args, ('title','start','end','availability'), ('deadlineAtEnd',))
        linked = args.get('deadlineAtEnd',False)
        check(type(linked) is bool)
        old = None
        data = dict(title=args['title'], estimateMinutes=None,
                    deadline=dict(mode='linked_end',source='blockEnd') if linked else dict(mode='none'),
                    placement=dict(kind='timed', availability=args['availability']))
    else:
        _shape(args, ('id','blockId','expectedRevision','start','end'))
        old = owner.records.get(args['id'])
        check(old is not None,'not_found')
        check(old.timing and not old.timing['anchor'] and len(old.timing['blocks'])==1
              and old.timing['blocks'][0]['blockId']==args['blockId']
              and not old.fields['done'] and old.fields.get('reminder') is None
              and (old.rule is None or old.rule=={'mode':'off'})
              and args['id'] not in owner.snapshot['ledger'].get('snoozes',{}),'unsupported_version')
        data = draft(old)
    data['placement'].update(start=args['start'],end=args['end'])
    candidate = prepare(old, data, owner.policy)
    check(candidate != old,'unchanged_request')
    return old, candidate


def _clock(moment):
    if not isinstance(moment,Moment):
        return str(moment) if moment else '无'
    local = moment.instant.astimezone(_zone(moment.zone))
    return f"{local.isoformat(timespec='minutes')} · {moment.zone}"


def _fields(record):
    timing = decode_timing(record.timing)
    block, = timing.blocks
    minutes = int((block.end.instant-block.start.instant).total_seconds()/60)
    mode = '随结束' if timing.follows_block else '固定' if timing.deadline else ''
    return {'开始':_clock(block.start), '结束':_clock(block.end), '实际时长':f'{minutes} 分钟',
            '忙闲':'忙碌' if block.busy else '空闲', '截止':(mode+' '+_clock(timing.deadline)).strip()}


def _review(owner, old, candidate):
    item, _ = decode_item(candidate,owner.policy)
    block, = item.timing.blocks
    start = block.start.instant.astimezone(owner.zone).date()
    stop = (block.end.instant-timedelta(microseconds=1)).astimezone(owner.zone).date()+timedelta(days=1)
    check(0<(stop-start).days<=366)
    others = [decode_item(r,owner.policy)[0] for k,r in owner.records.items() if k!=item.event_id]
    result = calculate([item,*others],str(start),str(stop),owner.zone_id,complete=True)
    check(not result.incomplete,'conflict')
    overlaps = [asdict(c) for c in result.conflicts
                if item.event_id in (c.first.event_id,c.second.event_id)]
    warnings = []
    if overlaps:
        warnings.append(f'与其他安排有 {len(overlaps)} 处重叠')
    if past_deadline(item.timing,owner.zone_id):
        warnings.append('时段结束晚于固定截止时间')
    before, after = _fields(old) if old else {}, _fields(candidate)
    rows = [dict(field=k,before=before.get(k,'无'),after=v) for k,v in after.items()]
    stamp = sha256(encode([IANA_VERSION,owner.zone_id, asdict(candidate), rows, warnings,
                           json.dumps(overlaps,sort_keys=True,default=str)])).hexdigest()
    return rows, warnings, stamp


def propose(tools, client, op, method, args, digest):
    check(len(tools.pending)<8,'busy')
    revision = tools.revision()
    if method=='time_move':
        check(args.get('expectedRevision')==revision,'conflict')
    owner = tools.r
    old, candidate = _candidate(owner,method,args)
    key = candidate.fields['id']
    check(old is not None or key not in owner.records,'conflict')
    rows, warnings, stamp = _review(owner,old,candidate)
    grant = tools.grants[client]
    tools.reserve(grant,op,method,digest,target=key)
    ticket = secrets.token_hex(24)
    tools.pending[ticket] = (client,op,time.monotonic()+120,revision,key,(old,candidate,stamp))
    summary = dict(contract=2,scope=SCOPES[method],operation=op,rows=rows,warnings=warnings)
    tools.emit(dict(method='tools.review',params=dict(ticket=ticket,client=client,label=grant['label'],
        kind=grant['kind'],target=dict(id=key,title=candidate.fields['title'],revision=revision),
        patch=deepcopy(args),summary=summary,expiresAt=int((time.time()+120)*1000))))
    return dict(status='pending')


def proof(owner, rec):
    data = owner.repo.receipt('te8:'+rec['key'])
    if data and data['changed'] and json.loads(data['affected_ids'])['events']==[rec['target']]:
        return dict(status='committed',data=dict(id=rec['target'],committedRevision=data['committed_revision']))
    return dict(status='unknown')


def commit(tools, rec, values, revision, expires, accepted):
    owner = tools.r
    old,candidate,stamp = values
    key = rec['target']
    check(owner.records.get(key)==old and not owner.snapshot['series'],'conflict')
    _,warnings,current = _review(owner,old,candidate)
    check(current==stamp,'conflict')
    if warnings and accepted is not True:
        rec['cancelled'] = True
        tools.save()
        raise ValueError('denied')
    check(tools.revision()==revision and time.monotonic()<expires,'expired')
    result = owner._commit('apply_changes','te8:'+rec['key'],tools.cursor(),{key:candidate})
    if not result['changed'] or owner.records.get(key) != candidate:
        return dict(status='unknown')
    return proof(owner,rec)
