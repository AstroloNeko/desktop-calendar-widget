import json
from pathlib import Path
import tempfile
import unittest
from uuid import uuid4

from desktop_calendar.bridge_runtime import BridgeRuntime
from test_calendar_chat import ScriptedProvider
from test_calendar_runtime import EphemeralProtection


class EditorContract(unittest.TestCase):
    day = '2026-12-03'

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.changes = []
        self.runtime = BridgeRuntime(Path(temp.name)/'profile', self.changes.append,
                                     provider=ScriptedProvider([]), protector=EphemeralProtection())
        self.addCleanup(self.runtime.stop)

    def cursor(self):
        return self.runtime.request('health', {})['cursor']

    def read(self, kind, identifier='new'):
        return self.runtime.request('editorRead', dict(kind=kind,id=identifier,date=self.day,page='0'))

    def write(self, method, identifier='new', data=None, cursor=None):
        op = uuid4().hex
        p = dict(cursor=cursor or self.cursor(),operation=op)
        if data is not None:
            p.update(id=identifier,payload=json.dumps(data))
        result = self.runtime.request(method,p)
        if result['changed']:
            self.assertIsNotNone(self.runtime.request('receipt',dict(operation=op))['committedRevision'])
        return result

    def event(self,title='事项',**changes):
        values = self.read('event')['values']
        values.update(title=title,**changes)
        return self.write('saveEvent',data=dict(values=values,rule=None))['ids'][0]

    def test_fields_rules_and_category_references(self):
        category = self.write('saveCategory',data=dict(name='项目',color='#112233'))['id']
        values = self.read('event')['values']
        values.update(title='排期',date=self.day,time='09:10',end_date='2026-12-07',
                      skip_non_working_days=True,end_as_ddl=True,notes='说明',category_id=category,
                      color_mode='inherit',event_type='urgent',done=True,reminder=15)
        rule = dict(mode='relative',minutes=15,explicit=True)
        identifier = self.write('saveEvent',data=dict(values=values,rule=rule))['ids'][0]
        draft = self.read('event',identifier)
        self.assertEqual(draft['values'],dict({k:v for k,v in values.items() if k!='end_date'},
                                              duration_days=3,color='#112233'))
        self.assertEqual((draft['end'],draft['rule']),('2026-12-07',rule))
        self.write('deleteCategory',category,{})
        self.assertIsNone(self.read('event',identifier)['values']['category_id'])
        deadline = self.event('截止', event_type='ddl')
        self.assertIn(deadline, self.changes[-1]['ids'])

    def test_copy_deadline_and_batch_category_completion_deletion(self):
        original = self.event('交付',event_type='ddl',time='17:00',notes='说明')
        draft = self.read('event',original)
        copy = self.write('saveEvent',data=dict(values=draft['values'],rule=draft['rule']))['ids'][0]
        self.assertNotEqual(copy,original)
        self.assertEqual(self.read('event',copy)['values'],draft['values'])
        ids = [original,copy]
        category = self.write('saveCategory',data=dict(name='初稿',color='#112233'))['id']
        self.write('saveCategory',category,dict(name='交付',color='#334455'))
        self.assertEqual(self.read('category',category)['values'],dict(name='交付',color='#334455'))
        self.write('bulkEvents',data=dict(ids=ids,action='category',category_id=category))
        self.write('bulkEvents',data=dict(ids=ids,action='complete',done=True))
        for identifier in ids:
            values = self.read('event',identifier)['values']
            self.assertEqual((values['event_type'],values['done'],values['category_id']),('ddl',True,category))
        self.write('bulkEvents',data=dict(ids=ids,action='delete'))
        self.assertEqual(self.runtime.request('day',dict(date=self.day))['items'],[])
        self.write('undo')
        self.assertEqual({r['id'] for r in self.runtime.request('day',dict(date=self.day))['items']},set(ids))
        self.write('redo')
        self.assertEqual(self.runtime.request('day',dict(date=self.day))['items'],[])

    def test_habit_schedule_completion_and_mixed_history(self):
        values = self.read('routine')['values']
        values.update(title='每周记录',frequency='weekly',weekdays=[3],reminder_enabled=True,reminder_time='09:00')
        identifier = self.write('saveRoutine',data=values)['id']
        self.assertEqual(self.read('routine',identifier)['values'],values)
        self.write('completeRoutine',identifier,dict(day=self.day,done=True))
        self.assertTrue(self.read('routine',identifier)['done'])
        self.assertEqual(self.read('completions',identifier)['days'],[self.day])
        self.write('saveRoutine',identifier,dict(values,title='改名'))
        self.write('undo')
        self.assertEqual(self.read('routine',identifier)['values']['title'],'每周记录')
        self.write('redo')
        self.assertTrue(self.read('routine',identifier)['done'])
        self.assertEqual(self.read('completions',identifier)['days'],[self.day])
        self.write('deleteRoutine',identifier,{})
        self.assertEqual(self.read('routines')['rows'],[])

    def test_batch_is_atomic_conflict_and_history(self):
        a,b = self.event(),self.event()
        original = self.cursor()
        with self.assertRaises(ValueError):
            self.write('bulkEvents',data=dict(ids=[a,'missing'],action='delete'))
        self.assertEqual(self.cursor(),original)
        self.assertEqual(self.read('event',a)['values']['date'],self.day)
        self.write('bulkEvents',data=dict(ids=[a,b],action='shift',days=3))
        self.assertEqual(set(self.changes[-1]['ids']),{a,b})
        with self.assertRaises(ValueError):
            self.write('bulkEvents',data=dict(ids=[a,b],action='delete'),cursor=original)
        self.write('undo')
        self.assertEqual(self.read('event',b)['values']['date'],self.day)
        self.write('redo')
        self.assertEqual(self.read('event',a)['values']['date'],'2026-12-06')

    def test_drag_preview_cancel_commit_and_external_change(self):
        identifier = self.event(duration_days=2)
        for edge in ('move','start','end'):
            with self.subTest(edge=edge):
                source=self.cursor()
                target='2026-12-02' if edge=='start' else '2026-12-09'
                data=dict(edge=edge,anchor=self.day,target=target)
                response=self.runtime.request('previewSchedule',dict(id=identifier,cursor=source,payload=json.dumps(data)))
                self.assertTrue(response['changed'])
                self.assertEqual(self.cursor(),source)
                self.write('commitSchedule',identifier,data,source)
                self.write('undo')
        stale=self.cursor()
        self.event('并发变更')
        with self.assertRaises(ValueError):
            self.write('commitSchedule',identifier,data,stale)
        self.assertEqual(self.read('event',identifier)['values']['date'],self.day)
