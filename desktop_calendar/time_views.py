"""Bounded, display-only views of one isolated time session."""
from calendar import Calendar, monthrange
from collections import defaultdict
from copy import deepcopy
from datetime import timedelta
import json

from calendar_core import EVENT_TYPE_RANK, Store, normalize_date_status
from calendar_flow_layout import build_calendar_flow_layout
from timeline_model import TimelineItem, TimelineMonth, _segments_for, timeline_sort_key
from .bridge_projection import day_state, dot_ids, CalendarProjection
from .bridge_workspace import encode_item, encode_week
from .time_contract import DAY, Moment, _check, _day, _zone
from .time_projection import DayPolicy, calculate_range, decode_item, display_events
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


def _period(day, mode):
    date = _day(day)
    _check(mode in ('compact','flow','timeline'), 'invalid_view')
    first = date.replace(day=1)
    length = monthrange(date.year,date.month)[1]
    if mode=='compact':
        first = Calendar().monthdatescalendar(date.year,date.month)[0][0]
        length = 42
    return [first+i*DAY for i in range(length)]


def _display(snapshot, cursor, mode, dates, rows, issues, warnings, previous=None, touched=None):
    date = dates[0]
    policy = DayPolicy(snapshot['date_states'])
    states = [day_state(policy,d) for d in dates]
    for state in states:
        state['custom'] = normalize_date_status(state['custom'])
    active = [r for r in rows if not r['done']]
    data = dict(cursor=cursor, days=list(map(str,dates)), total=len(rows), unfinished=len(active),
                deadlines=sum(r['deadline']>=0 for r in active), incomplete=bool(issues),
                warnings=warnings, issues=list(issues), entries=rows)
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
    model = TimelineMonth(date.year,date.month,date,dates[-1],(),items)
    weeks = {w['index']:w for w in previous or ()}
    if touched is None or touched:
        for w in build_calendar_flow_layout(model,week_indexes=touched).weeks:
            weeks[w.index] = dict(encode_week(w),version=cursor['seq'])
    return dict(data, weeks=[weeks[i] for i in sorted(weeks)])


def _fields(record):
    return record.fields if hasattr(record,'fields') else vars(record)


class ViewCache:
    """One visible range per serial owner. No recomputation while hidden."""
    def __init__(self):
        self.data = None
        self.changed = set()
        self.index = None

    def search_index(self, snapshot, cursor, zone):
        if self.index is None or self.search_key != (cursor, zone):
            self.index = _search_index(snapshot, zone)
            self.search_key = (cursor, zone)
        return self.index

    def search(self, snapshot, cursor, zone, text, page):
        _check(type(text) is str and 0<len(text.strip())<=200 and type(page) is int and
               0<=page<=1000000, 'invalid_search')
        index = self.search_index(snapshot, cursor, zone)
        start = page*32
        hits = [r.document for r in index.query(text,limit=start+33) if r.document]
        return dict(cursor=deepcopy(cursor), more=len(hits)>start+32, rows=[
            dict(eventId=d.event_id,title=d.title,date=str(d.start),done=d.completed,
                 series=d.event_id in snapshot.get('series',{})) for d in hits[start:start+32]])

    def invalidate(self, ids=None):
        self.index = None
        if ids is None:
            self.data = None
            self.changed.clear()
        elif self.data:
            self.changed.update(ids)

    def read(self, snapshot, cursor, day, mode, zone, page=0, *, desktop=False, selection=None):
        _check(type(page) is int and 0<=page<=1000000, 'invalid_page')
        dates = _period(day, mode)
        key = (mode, dates[0], zone, cursor['session'], cursor['epoch'], desktop, selection)
        old = self.data if self.data and self.key==key else None
        if not old or old['cursor']!=cursor:
            # Desktop rows are complete even when pair enumeration was capped.
            # Keep that warning until the next full calculation.
            partial = bool(old and self.changed and not snapshot.get('series') and not old['warnings']
                           and (not old['incomplete'] or desktop and old['issues']==['conflict_limit']))
            first, stop = str(dates[0]), str(dates[-1]+DAY)
            records = snapshot['events'] if partial else display_events(snapshot, first, stop, zone)
            if desktop:
                # Never substitute a parent event ID for a recurrence instance.
                _check(not snapshot.get('series'), 'series_read_only')
            if selection is not None:
                categories, reveal = selection
                records = [v for v in records if _fields(v)['category_id'] in categories
                           or _fields(v)['id']==reveal]
            if partial:
                records = [v for v in records if _fields(v)['id'] in self.changed]
            result, sources, warnings = calculate_range(dict(snapshot,events=records), first, stop, zone)
            rows = _rows(result.days, sources, _zone(zone))
            if desktop:
                # Pair enumeration can be capped without losing any day rows.
                _check(not set(result.issues)-{'conflict_limit'} and not warnings, 'incomplete_projection')
                for row in rows:
                    _check(row['occurrenceId'] is None, 'series_read_only')
                    row['id'] = row['eventId']
            touched = None
            if partial:
                previous = [r for r in old['entries'] if 'eventId' in r]
                offsets = {i for r in previous+rows if r['eventId'] in self.changed for i in r['days']}
                touched = {(i+dates[0].weekday())//7 for i in offsets}
                rows.extend(r for r in previous if r['eventId'] not in self.changed)
                order = {_fields(v)['id']:i for i,v in enumerate(snapshot['events'])}
                rows.sort(key=lambda r:(r['days'][0],order[r['eventId']]))
                rows = [dict(r,order=i) for i,r in enumerate(rows)]
            issues = old['issues'] if partial and old['issues'] else result.issues
            self.data = _display(snapshot, cursor, mode, dates, rows, issues, warnings,
                                 old.get('weeks') if partial else None, touched)
            self.last_partial = bool(partial)
            self.key = key
            self.changed.clear()
        if desktop:
            return self.data
        start = page*64
        data = self.data
        result = dict(data, entries=data['entries'][start:start+64],
                      next=page+1 if start+64<len(data['entries']) else None)
        if 'rows' in data:
            result['rows'] = data['rows'][start:start+64]
        if page:
            for field in ('weeks','dayStates','dots','dayLabels','warnings','issues'):
                result.pop(field,None)
        return deepcopy(result)


def _search_index(snapshot, zone):
    from event_search import EventSearchIndex, SearchDocument
    policy = DayPolicy(snapshot['date_states'])
    categories = {c.id:c.name for c in snapshot['categories']}
    tz = _zone(zone)
    docs = []
    for record in snapshot['events']:
        fields = _fields(record)
        item, _ = decode_item(record, policy)
        t = item.timing
        days = []
        if t.anchor:
            days.append(_on(t.anchor.start,tz))
            if t.anchor.last_day:
                days.append(t.anchor.last_day)
        for block in t.blocks:
            days.extend((_on(block.start,tz),(block.end.instant-timedelta(microseconds=1)).astimezone(tz).date()))
        deadline = _on(t.deadline,tz) if t.deadline else None
        if deadline:
            days.append(deadline)
        docs.append(SearchDocument(item.event_id,fields['title'],fields['notes'],
            categories.get(fields['category_id'],'未分类'),fields['color'],min(days),max(days),deadline,item.completed))
    return EventSearchIndex(tuple(docs))
