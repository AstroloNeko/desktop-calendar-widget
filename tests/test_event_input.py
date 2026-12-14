"""Shared explicit input parity, isolated store, no live model/user data."""
from dataclasses import asdict
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from event_input import parse_event_due
from desktop_calendar.bridge_editor import command
import json
from storage_fixture import seed
from calendar_core import Event, EventCategory, Store, COLORS
from desktop_calendar.assistant.calendar_action_gateway import CalendarActionGateway
from desktop_calendar.assistant.calendar_chat_tools import ChatError
from event_commands import EventCommandHistory
from event_input import build_event_candidate, EventInputError


class EventInputTests(TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name)/'calendar.sqlite3')
        self.store.categories = [EventCategory('lab', '实验', COLORS['薄荷绿'])]
        seed(self.store)
        self.history = EventCommandHistory(self.store)
        self.gateway = CalendarActionGateway(self.store, self.history)

    def build(self, values, current=None):
        return build_event_candidate(values, current=current, identifier='one', context=self.store)

    def gui(self, values):
        """Capture the real Web adapter's candidate at the service boundary."""
        service = Mock()
        service.commit.return_value = SimpleNamespace(changed=False, event_ids=[])
        runtime = SimpleNamespace(_store=self.store, _core=SimpleNamespace(events=service, mutations=None))
        rule = (dict(mode='relative', minutes=values['reminder'], explicit=True)
                if 'reminder' in values else dict(mode='default'))
        command(runtime, 'saveEvent', dict(id='new', payload=json.dumps(dict(values=values, rule=rule))))
        service.preview_upsert.assert_called_once()
        return service.preview_upsert.call_args.args[0], service.preview_upsert.call_args.kwargs['reminder_rule']

    def test_gui_ai_create_parity(self):
        for extra in ({}, dict(category_id='lab', color=COLORS['鸢尾紫'], color_mode='override'),
                      dict(category_id='lab', color_mode='inherit'),
                      dict(time='09:30', reminder=30, event_type='urgent')):
            with self.subTest(extra=extra):
                values = dict(title='WB 实验', date='2026-11-23', **extra)
                event, rule = self.gui(values)
                gui = asdict(event)
                self.assertEqual(rule, {"mode":"relative", "minutes":30, "explicit":True}
                                 if "reminder" in values else {"mode":"default"})
                ai = self.gateway.preview('preview_create', values, 'one')['after']
                for key in ('id', 'created_at'):
                    gui.pop(key); ai.pop(key)
                self.assertEqual(gui, ai)

    def test_title_patch_preserves_every_other_field(self):
        item = Event('one', '原名', '2026-11-23T09:30:15+08:00', category_id='lab',
            color=COLORS['鸢尾紫'], color_mode='override', duration_days=5, end_as_ddl=True,
            reminder=30, notes='完整备注', done=True, snooze_until='2026-11-24T10:00')
        before = asdict(item)
        candidate = self.build({'title':'动物实验'}, item)
        self.assertEqual(asdict(candidate), {**before, 'title':'动物实验'})
        self.assertEqual(asdict(item), before)

    def test_null_missing_and_explicit_values(self):
        item = self.build(dict(title='a', date='2026-11-23', time='10:00', reminder=30, category_id='lab'))
        self.assertEqual(self.build({'notes':''}, item).reminder, 30)
        self.assertIsNone(self.build({'reminder':None}, item).reminder)
        cleared = self.build({'category_id':None}, item)
        self.assertEqual((cleared.category_id, cleared.color_mode, cleared.color), (None, 'override', item.color))
        for name in ('title','date','color','duration_days','notes','done','event_type'):
            with self.subTest(name=name), self.assertRaises(EventInputError):
                self.build({name:None}, item)

    def test_date_only_preserves_exact_old_clock(self):
        item = Event('one','a','2026-11-23T09:30:15+08:00')
        self.assertEqual(self.build({'date':'2026-11-24'}, item).due, '2026-11-24T09:30:15+08:00')

    def test_no_time_ddl_preserves_boundary(self):
        item = self.build(dict(title='a', date='2026-11-23', event_type='ddl', duration_days=4))
        for values in ({'title':'b'}, {'color':COLORS['鸢尾紫']}, {'category_id':'lab'}):
            candidate = self.build(values,item)
            self.assertFalse(candidate.has_time)
            self.assertIsNone(candidate.reminder)
            self.assertEqual(self.store.event_ends_at(candidate), self.store.event_ends_at(item))
            self.assertTrue(candidate.due.endswith('23:59'))

    def test_invalid_explicit_inputs(self):
        base = dict(title='a', date='2026-11-23')
        invalid = ({'title':' '}, {'date':'2026-02-30'}, {'time':'25:00'}, {'event_type':'low'},
            {'duration_days':0}, {'duration_days':366}, {'duration_days':True}, {'category_id':'missing'},
            {'color':'purple'}, {'color_mode':'inherit'}, {'reminder':-1}, {'reminder':True},
            {'skip_non_working_days':1}, {'end_as_ddl':True}, {'id':'overwrite'}, {'notes':[]})
        for values in invalid:
            with self.subTest(values=values), self.assertRaises(EventInputError):
                self.build({**base, **values})

    def test_ai_create_inherit_tolerance_stays_in_adapter(self):
        values = dict(title='a', date='2026-11-23', color_mode='inherit')
        self.assertEqual(self.gateway.preview('preview_create', values, 'one')['after']['color_mode'], 'override')
        with self.assertRaises(EventInputError):
            self.build(values)
        item = self.build(dict(title='a', date='2026-11-23'))
        with self.assertRaises(ChatError):
            self.gateway._patch(item, {'color_mode':'inherit'})

    def test_inherit_with_swatch_retains_current_gui_semantics(self):
        # Existing GUI submits its swatch even in inherit mode: category wins.
        item = self.build(dict(title='a', date='2026-11-23', category_id='lab',
            color_mode='inherit', color=COLORS['鸢尾紫']))
        self.assertEqual(item.color, self.store.categories[0].color)
        override = self.build({'color':COLORS['鸢尾紫']}, item)
        self.store.categories[0].color = COLORS['珊瑚红']
        self.assertEqual(self.store.effective_event_color(override), COLORS['鸢尾紫'])

    def test_skip_days_and_endpoint_use_existing_rules(self):
        self.store.set_date_status(date(2026,10,9), 'leave')
        values = dict(title='a', date='2026-10-01', duration_days=4, skip_non_working_days=True, end_as_ddl=True)
        candidate = self.build(values)
        old = Event('old','a','2026-10-01T23:59', has_time=False, duration_days=4,
            skip_non_working_days=True, end_as_ddl=True)
        self.assertEqual(self.store.event_dates(candidate), self.store.event_dates(old))
        end = self.store.event_end_date(old)
        endpoint = self.build({**values, 'end_date':end.isoformat()})
        self.assertEqual(endpoint.duration_days, 4)
        self.assertEqual(self.store.event_end_date(endpoint), end)

    def test_preview_has_no_side_effects(self):
        disk = self.store.data_file.read_bytes()
        with patch.object(self.store.repository, '_commit') as save:
            self.build(dict(title='a', date='2026-12-31', duration_days=3))
            self.gateway.preview('preview_create', dict(title='a', date='2026-12-31'), 'one')
        save.assert_not_called()
        self.assertEqual(self.store.events, [])
        self.assertEqual(self.history.undo_count, 0)
        self.assertEqual(self.store.data_file.read_bytes(), disk)

    def test_quick_and_parser_compatibility(self):
        item = Store.make_quick_event('  a  ', date(2026,11,23))
        self.assertEqual((item.title, item.event_type, item.has_time, item.reminder), ('a','general',False,None))
        self.assertEqual(parse_event_due('2026-11-23','')[0].isoformat(), '2026-11-23T23:59:00')
        self.assertTrue(parse_event_due('2026-11-23','9:30')[1])

    def test_quick_event_category_inherit_override_and_invalid(self):
        inherited = Store.make_quick_event(
            '组会',
            date(2026, 11, 23),
            event_type='ddl',
            category_id='lab',
            color_mode='inherit',
            context=self.store,
        )
        self.assertEqual((inherited.category_id, inherited.color_mode, inherited.color, inherited.event_type),
                         ('lab', 'inherit', COLORS['薄荷绿'], 'ddl'))

        overridden = Store.make_quick_event(
            '临时汇报',
            date(2026, 11, 23),
            color='#EB7C4D',
            event_type='general',
            category_id='lab',
            color_mode='override',
            context=self.store,
        )
        self.assertEqual((overridden.category_id, overridden.color_mode, overridden.color),
                         ('lab', 'override', '#EB7C4D'))

        uncat_custom = Store.make_quick_event('私人事项', date(2026, 11, 23), color='#8B70D6')
        self.assertEqual((uncat_custom.category_id, uncat_custom.color_mode, uncat_custom.color),
                         (None, 'override', '#8B70D6'))

        with self.assertRaises(EventInputError):
            Store.make_quick_event('无效', date(2026, 11, 23), category_id='deleted', context=self.store)
        with self.assertRaises(EventInputError):
            Store.make_quick_event('无分类继承', date(2026, 11, 23), color_mode='inherit', context=self.store)

    def test_commit_undo_redo_still_use_existing_history(self):
        candidate = self.build(dict(title='a',date='2026-11-23'))
        self.history.upsert(candidate)
        self.history.upsert(self.build({'title':'b'}, candidate))
        self.history.undo()
        self.assertEqual(self.store.events[0].title,'a')
        self.history.redo()
        self.assertEqual(Store(self.store.data_file).events[0].title,'b')
