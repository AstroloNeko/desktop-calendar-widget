import json
import unittest

import test_time_runtime as fixture
from test_time_editor import timed


class ViewTests(unittest.TestCase):
    setUp = fixture.RuntimeTests.setUp
    runtime = fixture.RuntimeTests.runtime

    def test_isolated_brief_preview_is_private_and_read_only(self):
        from unittest.mock import patch
        from datetime import datetime
        with self.runtime() as rt:
            before = rt.repo.read_calendar_snapshot(scheduling=True)
            state = rt.request('settingsState', {})
            self.assertNotIn('events', state['reminders'])
            self.assertEqual(state['provider'], {})
            self.assertEqual(state['remote'], {})
            def preview(private):
                draft = dict(brief={'time':'08:30'}, private=private, zone='America/New_York')
                return rt.request('briefPreview', dict(slot='morning', payload=json.dumps(draft)))
            with patch('desktop_calendar.time_desktop.datetime', wraps=datetime) as clock:
                clock.now.return_value = datetime(2027, 1, 1, 9, tzinfo=rt.zone)
                public = preview(False)
                self.assertEqual(public['at'], '2027-01-01T08:30')
                self.assertIn('Legacy', str(public['titles']))
                self.assertEqual(preview(True)['titles'], [])
                with patch.dict(rt.snapshot['config'], private=True):
                    self.assertEqual(preview(False)['titles'], [])
                clock.now.assert_called_with(rt.zone)
            self.assertEqual(before, rt.repo.read_calendar_snapshot(scheduling=True))
            self.assertFalse(self.sent or self.changes)

    def test_desktop_quick_history_and_native_completion(self):
        with self.runtime() as rt:
            def write(method,operation,**params):
                return rt.request(method, dict(cursor=rt.request('health',{})['cursor'],
                                              operation=operation,**params))
            created = write('create','quick-add',title='Synthetic',date='2027-01-01',kind='ddl')
            key, = created['ids']
            def command(group,text=''):
                return rt.request('commandSearch',dict(group=group,text=text,page='0'))['rows']
            for text in ('', '日周', '时间表', 'week', 'day'):
                self.assertIn('week', [r['id'] for r in command('search',text) if r['kind']=='command'])
            self.assertIn(key,[r['id'] for r in command('search','Synthetic')])
            self.assertEqual(next(r['date'] for r in command('ddl') if r['id']==key),'2027-01-01')
            self.assertIsInstance(command('week'),list)
            self.assertIn(key,[r['id'] for group in ('regular','pinned')
                               for r in rt.request('compactInfo',{})[group]['rows']])
            self.assertEqual(rt.records[key].fields['event_type'],'ddl')
            self.assertEqual(rt.request('receipt',dict(operation='quick-add'))['committedRevision'],
                             created['committedRevision'])
            self.assertTrue(write('undo','undo-quick')['changed'])
            self.assertNotIn(key,rt.records)
            self.assertTrue(write('redo','redo-quick')['changed'])
            self.assertIn(key,rt.records)
            fixture.RuntimeTests.add(self,rt)
            timing = rt.records['task'].timing
            payload = json.dumps(dict(ids=['task'],action='complete',done=True))
            with self.assertRaisesRegex(ValueError,'unsupported_bulk'):
                write('bulkEvents','wrong-id',id='old',payload=payload)
            write('bulkEvents','mark-done',id='task',payload=payload)
            self.assertTrue(rt.records['task'].fields['done'])
            self.assertEqual(rt.records['task'].timing,timing)
            write('undo','undo-done')
            self.assertFalse(rt.records['task'].fields['done'])

    def test_desktop_identity_and_paging(self):
        with self.runtime() as rt:
            date = '2027-01-01'
            cur = rt.request('subscribe', {})['cursor']
            changes = {str(i):fixture.native(str(i)) for i in range(129)}
            cur = rt.apply(changes,cursor=cur,operation='desktop-seed')['cursor']
            first = rt.request('renderMonth',dict(date=date,page='0'))
            self.assertIn('conflict_limit',first['issues'])
            second = rt.request('renderMonth',dict(date=date,page=first['next']))
            self.assertEqual(second['metrics']['projections'],0)
            rows = first['rows'] + second['rows']
            self.assertEqual({r['id'] for r in rows},set(changes)|{'old'})
            self.assertTrue(all(r['id']==r['eventId'] for r in rows))
            query = dict(date=date,page='0',mode='timeline',filter='null')
            timeline = rt.request('workspace',query)
            self.assertEqual(len(timeline['rows']),32)
            self.assertEqual(rt.request('workspace',dict(query,filter='[]'))['total'],0)
            flow = rt.request('workspace',dict(query,mode='flow',filter='[]',focus='old'))
            self.assertEqual(flow['total'],1)
            self.assertEqual(flow['weeks'][0]['blocks'][0]['item']['id'],'old')
            rt.request('timePatch',dict(eventId='old',fields=dict(title='edited'),cursor=cur,operation='edit'))
            patch = rt.request('renderEvent',dict(id='old',date=date))
            self.assertEqual(patch['row']['title'],'edited')
            self.assertEqual(patch['metrics']['expansions'],1)
            self.assertEqual(patch['metrics']['scans'],0)
            self.assertIn('conflict_limit',patch['issues'])
            self.assertEqual(rt.request('workspaceSearch',dict(text='edited'))['rows'][0]['id'],'old')

    def read(self, rt, mode, day='2027-01-01'):
        cursor = rt.request('subscribe', {})['cursor']
        result = rt.request('timeViews',dict(cursor=cursor, date=day, mode=mode))
        self.assertEqual(result['cursor'],cursor)
        self.assertNotIn('secret', json.dumps(result))
        return result

    def test_desktop_calls_share_the_same_calendar(self):
        with self.runtime() as rt:
            date = '2027-01-01'
            cursor = rt.request('dayStatus',dict(date=date))['cursor']
            updated = rt.request('setDayStatus',dict(date=date,end=date,status='leave',
                                                     cursor=cursor,operation='leave'))
            self.assertEqual(rt.request('holidayLabels',dict(date=date))[date],'请假')
            params = dict(cursor=updated['cursor'],zone='America/New_York',page=0)
            for mode in ('compact','flow','timeline'):
                result = rt.request('timeViews', dict(params,date=date,mode=mode))
                self.assertEqual(result['cursor'],updated['cursor'])
            self.assertEqual(rt.request('timeSearch',dict(params,text='Legacy'))['rows'][0]['eventId'],'old')
            with self.assertRaisesRegex(ValueError,'stale_cursor'):
                rt.request('timeSearch',dict(params,text='Legacy',cursor=cursor))
            with self.assertRaisesRegex(ValueError,'unknown_zone'):
                rt.request('timeSearch',dict(params,text='Legacy',zone='Invalid'))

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

    def test_visible_window_skips_unrelated_history_without_changing_results(self):
        from unittest.mock import patch
        from desktop_calendar.time_projection import decode_item, project
        from desktop_calendar.time_views import ViewCache
        with self.runtime() as rt:
            def cursor():
                return rt.request('subscribe', {})['cursor']

            def compare(first, stop, zone='Asia/Shanghai'):
                params = dict(fromDate=first, toDateExclusive=stop, zone=zone, working=[], cursor=cursor())
                expected = project(rt.snapshot, params, params['cursor'])
                with patch('desktop_calendar.time_projection.decode_item', wraps=decode_item) as decode:
                    self.assertEqual(rt.request('timeRange', params), expected)
                return [call.args[0].fields['id'] for call in decode.call_args_list]

            changes = {str(i):fixture.native(str(i)) for i in range(12)}
            rt.apply(changes, cursor=cursor(), operation='january')
            data = timed('2027-02-28T23:40', '2027-03-01T00:10')
            data['deadline']['date'] = '2027-04-02'
            saved = rt.request('timeEditorSave', dict(cursor=cursor(), eventId=None, operation='later', draft=data))
            key = saved['eventId']
            self.assertEqual(compare('2027-03-01','2027-03-02'), [key])
            self.assertEqual(compare('2027-04-02','2027-04-03'), [key])
            self.assertEqual(compare('2027-05-01','2027-05-02'), [])
            # 18:05 Shanghai is the next day in UTC+14, outside the owner's span.
            compare('2027-04-03','2027-04-04','Pacific/Kiritimati')
            for mode in ('compact','flow','timeline'):
                expected = ViewCache().read(rt.snapshot, cursor(), '2027-03-01', mode, rt.zone_id)
                with patch('desktop_calendar.time_projection.decode_item', wraps=decode_item) as decode:
                    self.assertEqual(self.read(rt,mode,'2027-03-01'), expected)
                self.assertEqual(decode.call_count, 1)
            self.assertEqual(len(rt.request('workspaceSearch',dict(text='draft'))['rows']), 12)
            rt.request('timeEditorSave', dict(cursor=cursor(), eventId=key, operation='earlier', draft=timed()))
            self.assertEqual(compare('2027-03-01','2027-03-02'), [])
            self.assertEqual(self.read(rt,'timeline','2027-03-01')['total'], 0)
            rt.request('undo', dict(cursor=cursor(), operation='restore-span'))
            self.assertEqual(compare('2027-03-01','2027-03-02'), [key])
            self.assertEqual(self.read(rt,'timeline','2027-03-01')['total'], 1)
