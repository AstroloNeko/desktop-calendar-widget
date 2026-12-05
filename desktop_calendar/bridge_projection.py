"""One cursor-bound six-week display projection for the experimental bridge."""
from calendar import Calendar
from bisect import bisect_left
from datetime import timedelta
from itertools import islice
from time import perf_counter

from calendar_core import EVENT_TYPE_RANK
from holiday_data import holiday_for


def day_state(store, day):
    holiday = holiday_for(day)
    return dict(custom=store.date_status(day),weekend=day.weekday()>=5,
                holidayKind=holiday.kind if holiday else None,
                holidayLabel=holiday.short_name if holiday else '')


def dot_ids(cell):
    return [r['id'] for r in islice((r for r in cell if r['kind'] not in ('habit','todo')),3)]


class CalendarProjection:
    def __init__(self):
        self.rows = {}
        self.cursor = self.first = None

    def _event(self, store, event, order):
        first, last = self.first, self.days[-1]
        if event.due_date > last or (not event.skip_non_working_days
                and (first - event.due_date).days >= event.duration_days):
            return
        self.stats['expansions'] += 1
        dates = store.event_dates(event)
        offsets = [(d-first).days for d in dates if first <= d <= last]
        if offsets:
            first_number = dates.index(first + timedelta(days=offsets[0])) + 1
            return dict(id=event.id, title=event.title, color=store.effective_event_color(event),
                        kind=event.event_type, category=event.category_id, rank=EVENT_TYPE_RANK[event.event_type], order=order,
                        timeLabel=event.due_at.strftime('%H:%M') if event.has_time else None,
                        progress={offset: f'第{first_number + index}/{len(dates)}天'
                                  for index,offset in enumerate(offsets)} if len(dates)>1 else {},
                        days=offsets, done=offsets if event.done else [], span=len(dates)>1,
                        deadline=(dates[-1]-first).days if store.event_has_deadline(event) and not event.done else -1)

    def query(self, store, day, cursor, *, page=0, identifier=None, change=None):
        started = perf_counter()
        first = Calendar().monthdatescalendar(day.year, day.month)[0][0]
        self.stats = dict(scans=0, expansions=0, projections=0)
        if identifier is None:
            result = self._month(store, first, cursor, page)
        else:
            result = self._patch(store, first, cursor, identifier, change)
        return dict(cursor=cursor, **result, metrics={**self.stats, 'backendMs':(perf_counter()-started)*1000})

    def _patch(self, store, first, cursor, identifier, change):
        old = self.cursor
        compatible = (old and self.first == first and cursor['session'] == old['session']
                      and cursor['epoch'] == old['epoch'] and cursor['seq'] == old['seq']+1
                      and cursor['revision']['session'] == old['revision']['session'])
        if not compatible or getattr(change, 'event_id', None) != identifier:
            return dict(reload=True)
        before, after = change.before.index, change.after.index
        if after is not None and (after >= len(store.events) or store.events[after].id != identifier):
            return dict(reload=True)
        previous = self.rows.pop(identifier, None)
        if previous:
            for offset in previous['days']:
                self.cells[offset].remove(previous)
        # Insertion/deletion inside the list shifts tie-break ranks. Appends and
        # normal edits preserve the ranks of every other visible event.
        if before != after and any(i is not None and i < len(store.events)-int(after is not None)
                                   for i in (before, after)):
            for other in self.rows.values():
                if other['kind'] not in ('habit', 'todo'):
                    if before is not None and other['order'] > before:
                        other['order'] -= 1
                    if after is not None and other['order'] >= after:
                        other['order'] += 1
        row = self._event(store, store.events[after], after) if after is not None else None
        positions = {}
        if row:
            self.rows[identifier] = row
            for offset in row['days']:
                cell = self.cells[offset]
                index = bisect_left(cell, self._key(row, offset), key=lambda r: self._key(r, offset))
                cell.insert(index, row)
                positions[offset] = index
        self.cursor = cursor
        affected=set(previous['days'] if previous else ()) | set(positions)
        return dict(row=row, positions=positions,dots={i:dot_ids(self.cells[i]) for i in affected})

    def _month(self, store, first, cursor, page):
        if first != self.first or cursor != self.cursor:
            self.first = first
            self.days = [first + timedelta(days=i) for i in range(42)]
            self.rows = {}
            self.stats.update(scans=1, projections=1)
            for order, event in enumerate(store.events):
                row = self._event(store, event, order)
                if row:
                    self.rows[row['id']] = row
            routines = sorted(store.routines, key=lambda r: (r.kind == 'todo', r.created_on, r.title))
            for order, routine in enumerate(routines):
                offsets = [i for i,d in enumerate(self.days) if store.routine_planned_on(routine, d)]
                if offsets:
                    self.rows[('routine', routine.id)] = dict(id=routine.id, title=routine.title, color=routine.color,
                        kind=routine.kind, rank=EVENT_TYPE_RANK['general'], order=order, days=offsets,
                        done=[i for i in offsets if routine.is_done_on(self.days[i])], span=False, deadline=-1)
            self.cells = [[] for _ in self.days]
            for row in self.rows.values():
                for offset in row['days']:
                    self.cells[offset].append(row)
            for offset, cell in enumerate(self.cells):
                cell.sort(key=lambda r: self._key(r, offset))
            self.cursor = cursor
        meta = {} if page else dict(dayStates=[day_state(store,d) for d in self.days],
                                    dots=[dot_ids(cell) for cell in self.cells])
        return dict(**meta,days=[d.isoformat() for d in self.days],
                      rows=list(islice(self.rows.values(), page, page+128)),
                      next=str(page+128) if page+128 < len(self.rows) else None)

    @staticmethod
    def _key(row, offset):
        return (offset in row['done'], row['rank'], row['kind'] in ('habit','todo'), row['order'])

