import json
import unittest

import test_time_runtime as fixture
from test_time_editor import timed


class ViewTests(unittest.TestCase):
    setUp = fixture.RuntimeTests.setUp
    runtime = fixture.RuntimeTests.runtime

    def read(self, rt, mode, day='2027-01-01'):
        cursor = rt.request('subscribe', {})['cursor']
        result = rt.request('timeViews',dict(cursor=cursor, date=day, mode=mode))
        self.assertEqual(result['cursor'],cursor)
        self.assertNotIn('secret', json.dumps(result))
        return result

    def test_paging_and_patch(self):
        from unittest.mock import patch
        from desktop_calendar.time_views import calculate_range, ViewCache
        with self.runtime() as rt:
            cur = rt.request('subscribe', {})['cursor']
            changes = {str(i):fixture.native(str(i)) for i in range(132)}
            for item in changes.values():
                item.timing['blocks'][0]['busy'] = False
            cur = rt.apply(changes,cursor=cur,operation='bulk')['cursor']
            def pages(cursor):
                return [rt.request('timeViews',dict(date='2027-01-01',mode='flow',cursor=cursor,page=i)) for i in range(3)]
            first = pages(cur)
            self.assertEqual([len(r['entries']) for r in first],[64,64,5])
            self.assertEqual(len({v['eventId'] for r in first for v in r['entries']}),133)
            self.assertEqual([r['next'] for r in first],[1,2,None])
            self.assertNotIn('weeks',first[1])
            found = rt.request('timeSearch',dict(cursor=cur,text='secret',page=0))
            self.assertEqual(found['rows'][0]['eventId'],'old')
            self.assertNotIn('secret',json.dumps(found))
            self.assertEqual(len(rt.request('timeSearch',dict(cursor=cur,text='draft',page=4))['rows']),4)
            new = rt.apply({'1':None},cursor=cur,operation='remove')['cursor']
            with self.assertRaises(ValueError):
                pages(cur)
            with patch('desktop_calendar.time_views.calculate_range', wraps=calculate_range) as calc:
                result = pages(new)
                self.assertEqual(calc.call_count,1)
                self.assertEqual(len(calc.call_args.args[0]['events']),0)
            rebuilt = ViewCache().read(rt.snapshot,new,'2027-01-01','flow',rt.zone_id)
            for view in (rebuilt,result[0]):
                for week in view['weeks']:
                    week.pop('version')
            self.assertTrue(result[0]==rebuilt)

    def test_mixed(self):
        with self.runtime() as rt:
            fixture.RuntimeTests.add(self, rt, fixture.native())
            before = rt.request('subscribe', {})
            for mode in ('compact','flow','timeline'):
                result = self.read(rt,mode)
                self.assertEqual((result['total'],result['deadlines']), (2,2))
                i = result['days'].index('2027-01-01')
                rows = {r['eventId']:r for r in result['entries']}
                self.assertEqual(rows['old']['progress'][i+1], '第2/2天')
                self.assertEqual(rows['old']['times'], {i+1:'09:00'})
                row = rows['task']
                self.assertEqual(row['days'],[i,i+1,i+2])
                self.assertEqual(row['times'][i], '23:30–24:00')
                self.assertEqual(row['times'][i+1], '00:00–00:15 · 11:10–12:10')
                self.assertEqual(row['times'][i+2], '截止 17:45')
                if mode=='compact':
                    self.assertEqual(len(result['days']),42)
                    self.assertEqual(result['dots'][i+1].count(row['id']),1)
                elif mode=='timeline':
                    self.assertEqual(len(result['rows']),2)
                    target = next(r for r in result['rows'] if r['id']==row['id'])
                    self.assertEqual(target['segments'],[['2027-01-01','2027-01-02'],['2027-01-03']*2])
                else:
                    self.assertTrue(result['weeks'][0]['blocks'])
            self.assertEqual(rt.request('subscribe',{}),before)
            self.assertEqual(len(self.changes),1)

    def test_detached_and_midnight(self):
        with self.runtime() as rt:
            cursor = rt.request('subscribe',{})['cursor']
            data = timed(end='2027-01-02T00:00')
            data['deadline']['date'] = '2027-01-06'
            saved = rt.request('timeEditorSave',dict(cursor=cursor,eventId=None,operation='save',draft=data))
            with self.assertRaisesRegex(ValueError,'stale_cursor'):
                rt.request('timeViews',dict(cursor=cursor,date='2027-01-01',mode='compact'))
            result = self.read(rt,'timeline')
            entry = next(r for r in result['rows'] if r['title']=='Test')
            self.assertEqual(entry['segments'],[['2027-01-01']*2,['2027-01-06']*2])
            rt.request('timePatch',dict(cursor=saved['cursor'],eventId=saved['eventId'],
                                        fields=dict(done=True),operation='done'))
            self.assertEqual(self.read(rt,'compact')['deadlines'],1)

    def test_cross_month_and_zone(self):
        with self.runtime() as rt:
            cursor = rt.request('subscribe',{})['cursor']
            data = timed('2027-01-31T15:45','2027-01-31T16:30','UTC')
            data['deadline'] = dict(mode='none')
            rt.request('timeEditorSave',dict(cursor=cursor,eventId=None,operation='save',draft=data))
            result = self.read(rt,'timeline','2027-02-02')
            self.assertEqual(result['entries'][0]['times'],{0:'00:00–00:30'})
            self.assertEqual(result['total'],1)
            flow = self.read(rt,'flow','2027-02-02')
            self.assertTrue(flow['weeks'][0]['blocks'][0]['before'])
            with self.assertRaisesRegex(ValueError,'invalid_view'):
                self.read(rt,'unsupported')
