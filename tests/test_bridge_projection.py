from datetime import date
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from calendar_core import Store
from desktop_calendar.bridge_projection import CalendarProjection


class ProjectionTests(unittest.TestCase):
    def test_all_cells_match_core_and_edit_is_bounded(self):
        spec = spec_from_file_location('render_seed', Path(__file__).resolve().parents[1] /
                                      'experiments/windows-shell/calendar/seed.py')
        fixture = module_from_spec(spec)
        spec.loader.exec_module(fixture)
        with tempfile.TemporaryDirectory() as folder:
            store = Store(Path(folder)/'synthetic.json')
            store._commit_fields(**fixture.fixture(300))
            view = CalendarProjection()
            day = date(2026, 8, 1)
            cursor = dict(session='test', epoch='test', seq=0, revision=dict(session='r', generation=1))
            page = view.query(store, day, cursor)
            rows = list(page['rows'])
            while page['next']:
                page = view.query(store, day, cursor, page=int(page['next']))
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
            view.query(store,day,moved,identifier=event.id,change=hint)
            for d, cell in zip(view.days,view.cells):
                self.assertEqual([r['id'] for r in cell],[r.id for r in store.agenda_items_on(d)])
            self.assertTrue(view.query(store,day,{**later,'epoch':'restored'},identifier=event.id)['reload'])
            store.repository.close()

