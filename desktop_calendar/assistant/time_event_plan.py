"""QQ event proposals compiled on the serial time owner, never on the model thread."""
from copy import deepcopy
from dataclasses import asdict, replace
from datetime import date, datetime, timedelta

from .calendar_chat_protocol import fail, fingerprint
from ..reminders.reminder_engine import normalize_config
from ..reminders.time_plans import plan as reminder_plan
from ..time_contract import DAY, Moment, _day, _moment, _zone
from ..time_editor import draft, prepare, preview
from ..time_editor_fields import editor_options, with_details, with_reminder
from ..time_legacy_edit import legacy_draft, prepare_legacy
from ..time_projection import decode_item
from ..remote_time_queries import _agenda_line, _title


def bind_target(owner, key):
    old = owner.records.get(key)
    if not old or owner.snapshot['series'] or key in owner.review:
        return None
    try:
        if old.timing:
            draft(old)  # Reject exceptions, special availability, or multiple allocations.
    except ValueError:
        return None
    return dict(id=key, blocks=[b['blockId'] for b in (old.timing or {}).get('blocks', [])],
                revision=owner.snapshot['revision'].generation, digest=fingerprint(asdict(old)))


def require_target(owner, target):
    if not target or bind_target(owner, target['id']) != target:
        fail('事项已变化或不支持远程编辑，请重新查询或在桌面月历处理。','operation_conflict')
    return target['id']


def match(owner, target):
    """Never discard a noneditable homonym when selecting a single event."""
    from .time_gateway import _periods, _on
    titles = {v.strip() for v in target['titles']}
    dates = 'start' in target
    if dates:
        first, last = _day(target['start']), _day(target['end'])
        if not 0 <= (last-first).days <= 366:
            fail('请指定一年内的有效查询范围。')
    elif not titles:
        fail('请指定完整标题、日期或引用查询结果。','clarification_required')
    matches = []
    for key, row in owner.records.items():
        if titles and row.fields['title'].strip() not in titles:
            continue
        item, _ = decode_item(row, owner.policy)
        times = list(_periods(item.timing, owner.zone))
        if item.timing.deadline:
            day = _on(item.timing.deadline,owner.zone)
            times.append((day,day))
        if dates and not any(a<=last and b>=first for a,b in times):
            continue
        matches.append((min(times)[0], key))
        if len(matches)>10:
            fail('匹配项过多，请缩小日期范围或补充完整标题。','clarification_required')
    ids = [k for _,k in sorted(matches)]
    if not ids or titles - {owner.records[k].fields['title'].strip() for k in ids}:
        fail('未找到所有指定事项，请核对原题或引用查询结果。','clarification_required')
    return ids


def _wall(day, clock, zone):
    return dict(local=str(day)+'T'+clock, zone=zone)


def _local(instant, zone):
    at = instant.astimezone(_zone(zone))
    out = dict(local=at.replace(tzinfo=None).isoformat(timespec='minutes'),zone=zone)
    if at.utcoffset()!=at.replace(fold=1-at.fold).utcoffset():
        out['fold'] = at.fold
    return out


def _placement(previous, fields, default_zone):
    keys = set(fields) & {'date','time','end_date','end_time','zone','all_day','availability',
                          'shift_days','shift_minutes'}
    if not keys and previous:
        return previous
    prior = previous or {}
    kind = prior.get('kind')
    point = prior.get('start') or prior.get('at') or prior.get('startAt')
    zone = fields.get('zone',point['zone'] if point else default_zone)
    start = _moment(point) if point else None
    end = _moment(prior['end']) if kind=='timed' else None
    shift = 'shift_minutes' in keys or 'shift_days' in keys
    if shift and (not previous or len(keys)!=1):
        fail('请只给出一种平移方式。')
    if 'shift_minutes' in keys:
        if not start or 'startAt' in prior:
            fail('这个事项没有唯一的开始时刻，请指定日期或时段。','clarification_required')
        delta = timedelta(minutes=fields['shift_minutes'])
        changed = deepcopy(prior)
        changed['start' if end else 'at'] = _local(start.instant+delta,start.zone)
        if end:
            changed['end'] = _local(end.instant+delta,end.zone)
        return changed
    original = (start.instant.astimezone(_zone(zone)).date() if start else
                _day(prior['startDate']) if prior else None)
    first = _day(fields['date']) if 'date' in fields else original
    if first is None:
        fail('请补充安排日期。','clarification_required')
    first += timedelta(days=fields.get('shift_days',0))
    if 'workdayCount' in prior or 'startAt' in prior:
        if keys - {'date','shift_days'}:
            fail('这项跨工作日安排请在桌面月历调整。','unsupported_placement')
        out = dict(prior,startDate=str(first))
        if 'startAt' in out:
            out['startAt'] = _wall(first, point['local'][11:],zone)
        return out
    if fields.get('all_day') and {'time','end_time','zone'} & keys:
        fail('全天与具体时段不能同时指定。')
    clock = fields.get('time')
    if clock or start and not fields.get('all_day') or 'end_time' in keys:
        if not clock and not start:
            fail('请补充开始时刻。','clarification_required')
        if clock is None and start and not keys & {'date','shift_days','zone'}:
            at = point
        else:
            at = _wall(first,clock or start.instant.astimezone(_zone(zone)).strftime('%H:%M'),zone)
        if 'end_time' in keys:
            until = _wall(_day(fields.get('end_date',str(first))),fields['end_time'],zone)
        elif end:
            if 'end_date' in fields:
                fail('请同时给出结束时刻。','clarification_required')
            # A moved block keeps its elapsed duration, including across DST.
            until = _local(_moment(at).instant+(end.instant-start.instant),end.zone)
        else:
            if keys & {'end_date','availability'} or prior.get('endDate',prior.get('startDate'))!=prior.get('startDate'):
                fail('请说明完整的起止日期和时刻。','clarification_required')
            return dict(kind='point', at=at)
        return dict(kind='timed', start=at, end=until,
                    availability=fields.get('availability',prior.get('availability','busy')))
    if 'zone' in keys:
        fail('仅有日期的事项无需时区。')
    span = _day(prior['endDate'])-original if 'endDate' in prior else timedelta()
    last = _day(fields['end_date']) if 'end_date' in fields else first+span
    if last<first or (last-first).days>=366:
        fail('请核对日期范围。')
    if fields.get('all_day',kind=='allDay' or fields.get('availability')=='busy'):
        return dict(kind='allDay', startDate=str(first), endDate=str(last),
                    availability=fields.get('availability',prior.get('availability','busy')))
    if fields.get('availability')=='busy':
        fail('忙碌事项需指定全天或时段。')
    return dict(kind='date',startDate=str(first),endDate=str(last))


def _reminder(owner, value, request):
    """Compile a rule in the same representation as TimeEditor. Never infer a block ID."""
    if request is None:
        return None
    if request == {'mode':'disabled'}:
        return dict(mode='off')
    if request['mode']=='absolute' and set(request)<={'mode','at','zone'} and request.get('at'):
        return dict(mode='zoned', anchor='absolute', at=dict(local=request['at'],
                    zone=request.get('zone', owner.zone_id)))
    timing = decode_item(value, owner.policy)[0].timing
    anchor = request.get('anchor', 'deadline' if timing.deadline else 'start')
    rule = dict(mode='zoned', anchor=anchor)
    if request == {'mode':'default'}:
        config = normalize_config(owner.snapshot['config'])
        return dict(rule, days=config['ddl_days' if anchor=='deadline' else 'general_days'],
                    time=config['time'], zone=owner.zone_id)
    if request['mode']=='relative':
        if 'minutes' in request and set(request)<={'mode','anchor','minutes'}:
            return dict(rule, minutes=request['minutes'])
        if 'days' in request and set(request)<={'mode','anchor','days','time','zone'}:
            if 'time' in request:
                return dict(rule, days=request['days'], time=request['time'], zone=request.get('zone',owner.zone_id))
            if 'zone' not in request:
                return dict(rule, days=request['days'])
    fail('请指定固定提醒时刻，或明确按开始还是截止提前多久提醒。')


def _rule_label(rule):
    if rule['mode']=='off':
        return '本事项不提醒'
    if rule['anchor']=='absolute':
        return '固定提醒 '+rule['at']['local']+' '+rule['at']['zone']+'，改期时不移动'
    anchor = '截止' if rule['anchor']=='deadline' else '开始'
    if 'minutes' in rule:
        return f"按{anchor}时刻提前 {rule['minutes']} 分钟"
    clock = ' '+rule['time']+' '+rule['zone'] if 'time' in rule else '，沿用原时刻'
    return f"按{anchor}日期提前 {rule['days']} 天"+clock


def candidate(owner, old, fields):
    legacy = old is not None and old.timing is None
    data = (legacy_draft(old,owner.policy,owner.zone_id) if legacy else draft(old) if old else
            dict(priority='general',estimateMinutes=None,deadline=dict(mode='none')))
    if not old and 'title' not in fields:
        fail('请补充事项标题。','clarification_required')
    for name in ('priority','title'):
        if name in fields:
            data[name] = fields[name]
    if legacy and fields.keys()=={'shift_minutes'} and data['placement']['kind']=='point':
        # Preserve a floating legacy point and its original reminder convention.
        due = datetime.fromisoformat(old.fields['due'])+timedelta(minutes=fields['shift_minutes'])
        at = due.isoformat(timespec='minutes')
        _moment(dict(local=at,zone=owner.zone_id))
        return replace(old,fields=dict(old.fields,due=at))
    data['placement'] = _placement(data.get('placement'), fields, owner.zone_id)
    if 'deadline' in fields:
        due = fields['deadline'].copy()
        if due=={'mode':'linked_end'} and data['placement']['kind']=='timed':
            due['source']='blockEnd'
        if 'time' in due:
            due.setdefault('zone', fields.get('zone',owner.zone_id))
        data['deadline'] = due
    if legacy and not (set(fields)-{'date','title','notes','category','color','shift_days'}):
        # Preserve the original floating representation and notification identity.
        due = old.fields['due']
        day = _day(fields.get('date',due[:10]))+timedelta(days=fields.get('shift_days',0))
        new = replace(old, fields=dict(old.fields,title=data['title'],due=str(day)+due[10:]))
    elif legacy:
        new = prepare_legacy(old,data,owner.policy,owner.zone_id,owner.snapshot['config'],convert=True,
                             replace_rule='reminder_rule' in fields)
    else:
        new = prepare(old,data,owner.policy)
    if {'notes','category','color'} & fields.keys():
        details = editor_options(new, owner.snapshot)['details']
        if 'notes' in fields:
            details['notes']=fields['notes']
        if 'category' in fields:
            cats=[v for v in owner.snapshot['categories'] if v.name==fields['category']]
            if len(cats)!=1:
                fail('分类不存在或同名，请核对分类。')
            details.update(categoryId=cats[0].id,color=cats[0].color,colorMode='inherit')
        if 'color' in fields:
            details.update(color=fields['color'],colorMode='override')
        new = with_details(new,details,owner.snapshot['categories'])
    return with_reminder(new, _reminder(owner,new,fields.get('reminder_rule')), owner.policy)


def describe(owner, value, *, alarm=True):
    """Review exact placement and effective rule without including hidden notes."""
    item, legacy = decode_item(value,owner.policy)
    fields = value.fields
    if _title(fields['title'])!=fields['title']:
        fail('完整标题无法在 QQ 卡片中安全显示，请在桌面月历核对。','preview_too_long')
    source = dict(title=fields['title'],eventType=fields['event_type'],
                  floatingTime=legacy.due_at.strftime('%H:%M') if legacy and legacy.has_time else None)
    timing = item.timing
    line = _agenda_line(item,source,owner.zone,date.min,date.max,[b.block_id for b in timing.blocks],False)
    if timing.deadline:
        line += '（随结束）' if timing.deadline_mode=='linked_end' else '（固定）'
    moments = [m for b in timing.blocks for m in (b.start,b.end)]
    if timing.anchor:
        moments.extend([timing.anchor.start,timing.anchor.start_marker])
    for moment in [*moments,timing.deadline]:
        if isinstance(moment,Moment) and moment.zone!=owner.zone_id:
            line += f' · 原时区 {moment.zone} {moment.instant.astimezone(_zone(moment.zone)).isoformat(timespec="minutes")}'
    if alarm:
        snapshot = owner.snapshot
        if not legacy:
            config = snapshot['config']
            snapshot = dict(snapshot,config=dict(config,events={**config.get('events',{}),item.event_id:value.rule}))
        trigger = reminder_plan(item,legacy,owner.policy,snapshot,owner.zone_id)
        if trigger:
            line += ' · 提醒 '+trigger.instant.astimezone(owner.zone).isoformat(timespec='minutes')
        elif item.completed:
            line += ' · 已完成，停止提醒'
        elif snapshot['config'].get('enabled') is not True:
            line += ' · 全局提醒已关闭'
        else:
            line += ' · 无待排提醒'
    return line


def build_preview(owner, proposal, targets):
    """Compile immutable before/after images. Never trust a remote identity or revision."""
    if owner.snapshot['series']:
        fail('档案含循环安排，请在桌面端编辑。','unsupported_placement')
    action = proposal['action']
    ids = [require_target(owner,t) for t in targets]
    if (action=='create') != (not ids) or len(ids)>1 and action!='delete':
        fail('请每次只修改一个事项。')
    before, after, lines, converted = {}, {}, [], []
    fields = proposal.get('fields',{})
    for key in ids or [None]:
        old = owner.records[key] if key else None
        if old:
            check_snooze(owner,key)
        if action=='delete':
            new = None
        elif action=='complete':
            new = replace(old,fields=dict(old.fields,done=proposal['done']))
        else:
            new = candidate(owner,old,fields)
            if not old:
                key = new.fields['id']
                if key in owner.records:
                    fail('请重新预览。','operation_conflict')
        if old==new:
            fail('事项已经符合要求，无需修改。','unchanged_request')
        before[key] = asdict(old) if old else None
        after[key] = asdict(new) if new else None
        if old:
            lines.append(('原安排' if new else f'{len(before)}.')+' '+describe(owner,old))
        if new:
            lines.append('新安排 '+describe(owner,new))
        if old and new and not old.timing and new.timing:
            converted.append(key)
            lines.append('将旧事项转换为精确时间事项，保留既有投递记录。')
        if 'reminder_rule' in fields:
            if fields['reminder_rule']['mode']=='default':
                lines.append('采用当前默认值，之后不随全局设置变化。')
            lines.append(_rule_label(new.rule))
        if 'notes' in fields:
            value = fields['notes']
            if '\n' in value or '\r' in value or '\0' in value:
                fail('长备注请在桌面端核对。')
            lines.append('备注改为 '+(value or '空')+('（覆盖原备注）' if old and old.fields['notes'] else ''))
        for name,label in [('category','分类'),('color','颜色')]:
            if name in fields:
                lines.append(label+'改为 '+fields[name])
        if new and new.timing and not new.fields['done']:
            report = preview(owner.records,old,dict(title=new.fields['title']),owner.policy,
                             owner.zone_id,candidate=new)
            if report['incomplete']:
                fail('无法完整核实冲突，请在桌面月历查看。','incomplete')
            if report['conflicts']:
                lines.append(f"与其他安排有 {report['count']} 处重叠，仍可保存。")
            if report['late']:
                lines.append('安排结束晚于固定截止时间。')
    verb = dict(create='新增',update='修改',delete='删除',complete='标记完成' if proposal.get('done') else '取消完成')[action]
    text = '\n'.join([f'{verb} {len(after)} 项 · {owner.zone_id}',*lines])
    return dict(object_type='time_event',description=verb,event_id=next(iter(after)),action=action,
                before=before,after=after,convert=converted,proposal=proposal,targets=targets,
                cursor=owner._cursor(),summary=text,reminder_edit='reminder_rule' in fields)


def check_snooze(owner,key):
    old = owner.records.get(key)
    if (old and old.fields['snooze_until'] or key in owner.snapshot['ledger'].get('snoozes',{}) or
            key in owner.plans and owner.plans[key].base_key):
        fail('事项正在稍后提醒，请先在桌面月历核对。','snooze_review_required')
