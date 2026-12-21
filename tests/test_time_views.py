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
