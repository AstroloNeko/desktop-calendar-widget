from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from calendar_core import Event, Store
from calendar_flow_layout import build_calendar_flow_layout
from desktop_calendar.bridge_workspace import WorkspaceProjection
from timeline_model import build_month_timeline


class WorkspaceTests(unittest.TestCase):
    def test_visible_blocks_timeline_pages_and_changed_weeks(self):
        with TemporaryDirectory() as root:
            store=Store(Path(root)/'synthetic.sqlite3')
            self.addCleanup(store.repository.close)
            events=[Event(id=str(i),title=f'任务 {i}',due='2026-08-07T12:00',
                          duration_days=6,skip_non_working_days=i%2==0,end_as_ddl=True)
                    for i in range(41)]
            events.append(Event(id='cross',title='跨月',due='2026-07-30T12:00',duration_days=7))
            store._commit_fields(events=events)
            cache=WorkspaceProjection()
            day=date(2026,8,1)
            cursor=dict(session='s',epoch='e',seq=1,revision=dict(session='r',generation=1))
            def query(mode,page=0,change=None):
                return cache.query(store,day,dict(mode=mode,page=str(page),filter='null'),cursor,change)
            def reference(weeks):
                expected=build_calendar_flow_layout(build_month_timeline(store,2026,8)).weeks
                self.assertEqual(len(expected),len(weeks))
                for actual, old in zip(weeks,expected):
                    self.assertEqual(actual['hidden'],old.hidden_counts)
                    self.assertEqual(actual['risk'],sorted(map(str,old.folded_risk_dates)))
                    self.assertEqual([(b['before'],b['after']) for b in actual['blocks']],
                                     [(b.continues_before,b.continues_after) for b in old.blocks if b.visible])
                    self.assertEqual([(b['item']['id'],b['left'],b['right'],b['lane'],b['ddl']) for b in actual['blocks']],
                        [(b.item.id,b.start_column,b.end_column,b.lane,str(b.ddl_date) if b.ddl_date else None)
                         for b in old.blocks if b.visible])
            timeline=build_month_timeline(store,2026,8)
            rows=query('timeline')['rows']+query('timeline',1)['rows']
            self.assertEqual([i.id for i in timeline.items],[r['id'] for r in rows])
            for r,i in zip(rows,timeline.items):
                self.assertEqual(r['effectiveDays'],i.effective_days_count)
                self.assertEqual(r['segments'],[[str(s.start_date),str(s.end_date)] for s in i.segments])
            reference(query('flow')['weeks'])
            self.assertEqual(query('flow')['metrics'],dict(monthBuilds=0,weeksPacked=0))
            event=store.events[0]
            event.done=True
            event.due='2026-08-20T12:00'
            cursor={**cursor,'seq':2,'revision':dict(session='r',generation=2)}
            hint=SimpleNamespace(event_id=event.id,after=SimpleNamespace(event=lambda:event))
            result=query('flow',change=hint)
            reference(result['weeks'])
            expected=build_month_timeline(store,day.year,day.month).items
            self.assertEqual((result['total'],result['unfinished'],result['deadlines']),
                             (len(expected),sum(not i.completed for i in expected),
                              sum(not i.completed and i.ddl_date is not None for i in expected)))
            self.assertEqual(result['metrics']['monthBuilds'],0)
            self.assertTrue(0<result['metrics']['weeksPacked']<len(result['weeks']))
            cursor={**cursor,'seq':5}
            self.assertEqual(query('flow',change=hint)['metrics']['monthBuilds'],1)
