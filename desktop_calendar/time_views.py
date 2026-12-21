"""Bounded, display-only views of one isolated time session."""
from calendar import Calendar, monthrange
from collections import defaultdict
import json

from calendar_core import EVENT_TYPE_RANK, Store, normalize_date_status
from calendar_flow_layout import build_calendar_flow_layout
from timeline_model import TimelineItem, TimelineMonth, _segments_for, timeline_sort_key
from .bridge_projection import day_state, dot_ids, CalendarProjection
from .bridge_workspace import encode_item, encode_week
from .time_contract import DAY, Moment, _check, _day, _zone
from .time_projection import DayPolicy, calculate_range
from .time_service import _boundary, _on


def _clock(value, zone):
    return value.astimezone(zone).strftime('%H:%M')


def _labels(day, zone):
    labels = defaultdict(list)
    for part in day.slices:
        key = part.target.event_id, part.target.occurrence_id
        end = '24:00' if part.end_minute == day.minutes else _clock(part.span.end, zone)
        labels[key].append(f'{_clock(part.span.start, zone)}–{end}')
    for item in day.points:
        anchor = item.timing.anchor
        labels[item.key].append(_clock((anchor.start_marker or anchor.start).instant, zone))
    for item in day.deadlines:
        deadline = item.timing.deadline
        if isinstance(deadline, Moment):
            labels[item.key].append('截止 '+_clock(deadline.instant, zone))
    return labels


def _rows(days, sources, zone):
    rows = {}
    left = _boundary(days[0].day, zone)
    right = _boundary(days[-1].day+DAY, zone)
    for index, day in enumerate(days):
        labels = _labels(day, zone)
        scheduled = {(s.target.event_id,s.target.occurrence_id) for s in day.slices}
        scheduled.update(i.key for i in day.points)
        for item in day.items:
            src = sources[item.event_id]
            anchor = item.timing.anchor
            if item.key not in rows:
                _check(len(rows)<128, 'view_page_required')
                before = any(b.start.instant < left < b.end.instant for b in item.timing.blocks)
                after = any(b.start.instant < right < b.end.instant for b in item.timing.blocks)
                if anchor and anchor.end_exclusive:
                    before |= anchor.start < days[0].day < anchor.end_exclusive
                    after |= anchor.start <= days[-1].day < anchor.end_exclusive-DAY
                # The display key cannot be used as an event mutation target.
                kind = src['eventType']
                rows[item.key] = dict(id=json.dumps(item.key, separators=(',',':')),
                    eventId=item.event_id, occurrenceId=item.occurrence_id,
                    title=src['title'], color=src['color'], category=src['categoryId'],
                    kind=kind, rank=EVENT_TYPE_RANK[kind], order=len(rows),
                    days=[], done=[], times={}, progress={}, deadline=-1, detached=False,
                    before=before, after=after, span=before or after)
            row = rows[item.key]
            row['days'].append(index)
            if item.completed:
                row['done'].append(index)
            if item.timing.deadline and _on(item.timing.deadline, zone)==day.day:
                row['deadline'] = index
                anchored = anchor and anchor.end_exclusive and anchor.start <= day.day < anchor.end_exclusive
                row['detached'] = item.key not in scheduled and not (
                    anchored and (not anchor.workdays or day.day in anchor.workdays))
            parts = labels[item.key]
            if src['floatingTime'] and src['floatingDate']==str(day.day):
                parts.append(src['floatingTime'])
            if anchor and anchor.end_exclusive and anchor.start <= day.day < anchor.end_exclusive:
                if anchor.kind=='allDay':
                    parts.insert(0, '全天')
                if anchor.workdays:
                    count = len(anchor.workdays)
                    pos = anchor.workdays.index(day.day)+1 if day.day in anchor.workdays else None
                else:
                    count = (anchor.end_exclusive-anchor.start).days
                    pos = (day.day-anchor.start).days+1
                if count>1 and pos:
                    row['progress'][index] = f'第{pos}/{count}天'
            if parts:
                row['times'][index] = ' · '.join(parts)
            row['span'] |= len(row['days'])>1 or bool(row['progress'])
    return list(rows.values())


def _timeline(row, dates, categories):
    # Coverage is clipped to this display month. Never fill holes between
    # separate blocks, skipped dates or a detached deadline and its work.
    visible = tuple(dates[i] for i in row['days'])
    start, end = visible[0], visible[-1]
    deadline = dates[row['deadline']] if row['deadline']>=0 else None
    segments = _segments_for(visible)
    if row['detached']:
        # Even a deadline immediately following work is a separate marker.
        segments = tuple(sorted((*_segments_for(tuple(d for d in visible if d!=deadline)),
                                 *_segments_for((deadline,))), key=lambda s:s.start_date))
    return TimelineItem(id=row['id'], title=row['title'], color=row['color'], task_type=row['kind'],
        completed=bool(row['done']), start_date=start, end_date=end, visible_start=start, visible_end=end,
        effective_dates=visible, visible_effective_dates=visible, skipped_dates=(),
        segments=segments, ddl_date=deadline, is_urgent=row['kind']=='urgent',
        native_ddl=row['kind']=='ddl', end_as_ddl=False, continues_from_previous_period=row['before'],
        continues_to_next_period=row['after'], source_task_ids=(row['eventId'],),
        calendar_span_days=(end-start).days+1, effective_days_count=len(visible),
        created_at='', notes='', category_id=row['category'], category_name=categories.get(row['category']))


def month_views(snapshot, cursor, day, mode, zone):
    date = _day(day)
    _check(mode in ('compact','flow','timeline'), 'invalid_view')
    first = date.replace(day=1)
    length = monthrange(date.year,date.month)[1]
    if mode=='compact':
        first = Calendar().monthdatescalendar(date.year,date.month)[0][0]
        length = 42
    result, sources, warnings = calculate_range(snapshot, str(first), str(first+length*DAY), zone)
    dates = [d.day for d in result.days]
    rows = _rows(result.days, sources, _zone(zone))
    policy = DayPolicy(snapshot['date_states'])
    states = [day_state(policy,d) for d in dates]
    for state in states:
        state['custom'] = normalize_date_status(state['custom'])
    active = [r for r in rows if not r['done']]
    data = dict(cursor=cursor, days=list(map(str,dates)), total=len(rows), unfinished=len(active),
                deadlines=sum(r['deadline']>=0 for r in active), incomplete=result.incomplete,
                warnings=warnings, issues=list(result.issues), entries=rows)
    if mode=='compact':
        cells = [[] for _ in dates]
        for row in rows:
            if row['done']:
                row['deadline'] = -1
            for i in row['days']:
                cells[i].append(row)
        dots = [dot_ids(sorted(cell, key=lambda r: CalendarProjection._key(r,i))) for i,cell in enumerate(cells)]
        for i,r in enumerate(snapshot['routines']):
            offsets = [j for j,d in enumerate(dates) if Store.routine_planned_on(policy,r,d)]
            if offsets:
                rows.append(dict(id=r.id, title=r.title, kind=r.kind, color=r.color, order=i,
                    rank=EVENT_TYPE_RANK['general'], days=offsets, span=False, deadline=-1,
                    done=[j for j in offsets if r.is_done_on(dates[j])], times={}, progress={}))
        return dict(data, dayStates=states, dots=dots)
    categories = {c.id:c.name for c in snapshot['categories']}
    items = tuple(sorted((_timeline(r,dates,categories) for r in rows),key=timeline_sort_key))
    data['dayLabels'] = {str(d):s['holidayLabel'] or ('工作日' if policy.is_workday(d) else '休息日')
                         for d,s in zip(dates,states)}
    if mode=='timeline':
        return dict(data, rows=[encode_item(item) for item in items])
    model = TimelineMonth(date.year,date.month,first,dates[-1],(),items)
    return dict(data, weeks=[dict(encode_week(w),version=cursor['seq'])
                             for w in build_calendar_flow_layout(model).weeks])
