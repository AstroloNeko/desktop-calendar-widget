from datetime import date
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from calendar_core import Event, Store
from desktop_calendar.bridge_projection import CalendarProjection


class ProjectionTests(unittest.TestCase):
    def test_agenda_labels_follow_effective_days_after_edit(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(Path(folder)/'fixture.sqlite3')
            event = Event(id='timed', title='多日', due='2026-07-30T14:00', has_time=True,
                          duration_days=9, skip_non_working_days=True)
            store._commit_fields(events=[event])
            store.set_date_status(date(2026,8,3),'leave')
            event = store.events[0]
            view = CalendarProjection()
            month = date(2026,8,1)
            cursor = dict(session='s',epoch='e',seq=0,revision=dict(session='r',generation=0))
            row = view.query(store,month,cursor)['rows'][0]
            def check(row):
                for offset in row['days']:
                    number = store.event_day_number(event,view.days[offset])
                    self.assertEqual(row['progress'][offset],f'第{number}/{event.duration_days}天')
            self.assertEqual(row['timeLabel'],'14:00')
            self.assertNotIn(date(2026,8,3),[view.days[i] for i in row['days']])
            check(row)
            event.due='2026-08-05T23:59'
            event.duration_days=3
            event.skip_non_working_days=False
            event.has_time=False
            hint=SimpleNamespace(event_id=event.id,before=SimpleNamespace(index=0),after=SimpleNamespace(index=0))
            patch=view.query(store,month,{**cursor,'seq':1},identifier=event.id,change=hint)
            self.assertIsNone(patch['row']['timeLabel'])
            self.assertEqual(patch['metrics']['projections'],0)
            check(patch['row'])
            store.repository.close()

    def test_all_cells_match_core_and_edit_is_bounded(self):
        spec = spec_from_file_location('render_seed', Path(__file__).resolve().parents[1] /
                                      'experiments/windows-shell/calendar/seed.py')
        fixture = module_from_spec(spec)
        spec.loader.exec_module(fixture)
        with tempfile.TemporaryDirectory() as folder:
            store = Store(Path(folder)/'synthetic.sqlite3')
            store._commit_fields(**fixture.fixture(300))
            view = CalendarProjection()
            day = date(2026, 8, 1)
            store.set_date_status(day,'leave')
            cursor = dict(session='test', epoch='test', seq=0, revision=dict(session='r', generation=1))
            page = view.query(store, day, cursor)
            dots = page['dots']
            self.assertEqual(page['dayStates'][page['days'].index(str(day))]['custom'], 'leave')
            buckets,_ = store.month_grid_events(view.days[0],view.days[-1])
            self.assertEqual(dots, [[e.id for e in buckets.get(d, [])[:3]] for d in view.days])
            rows = list(page['rows'])
            while page['next']:
                page = view.query(store, day, cursor, page=int(page['next']))
                self.assertNotIn('dots',page)
                self.assertNotIn('dayStates',page)
                self.assertEqual(page['metrics']['projections'], 0)
                rows.extend(page['rows'])
            for i, iso in enumerate(page['days']):
                d = date.fromisoformat(iso)
                expected = store.agenda_items_on(d)
                actual = sorted((r for r in rows if i in r['days']), key=lambda r: view._key(r, i))
                self.assertEqual([r['id'] for r in actual], [r.id for r in expected])
                self.assertEqual(any(r['deadline']==i for r in actual),store.has_ddl_on(d))
                for r,item in zip(actual,expected):
                    self.assertEqual(i in r['done'],item.is_done_on(d) if r['kind']=='habit' else item.done)
                    self.assertEqual(r['color'],item.color if r['kind']=='habit' else store.effective_event_color(item))
            event = store.events[1]
            event.title = '修改'
            later = {**cursor, 'seq':1,'revision':dict(session='r',generation=2)}
            hint = SimpleNamespace(event_id=event.id,before=SimpleNamespace(index=1),after=SimpleNamespace(index=1))
            patch = view.query(store, day, later, identifier=event.id,change=hint)
            self.assertEqual(patch['metrics']['expansions'],1)
            self.assertEqual(patch['metrics']['projections'],0)
            for i,position in patch['positions'].items():
                self.assertEqual(store.agenda_items_on(view.days[i])[position].id,event.id)
            event.due = '2026-09-03T15:00'
            moved = {**later, 'seq':2, 'revision':dict(session='r',generation=3)}
            moved_patch=view.query(store,day,moved,identifier=event.id,change=hint)
            self.assertEqual(set(moved_patch['dots']),set(patch['positions']) | set(moved_patch['positions']))
            buckets,_=store.month_grid_events(view.days[0],view.days[-1])
            for offset,ids in moved_patch['dots'].items():
                self.assertEqual(ids,[e.id for e in buckets.get(view.days[offset],[])[:3]])
            for d, cell in zip(view.days,view.cells):
                self.assertEqual([r['id'] for r in cell],[r.id for r in store.agenda_items_on(d)])
            self.assertTrue(view.query(store,day,{**later,'epoch':'restored'},identifier=event.id)['reload'])
            store.repository.close()

