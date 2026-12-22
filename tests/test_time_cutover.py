"""Synthetic upgrade from the old reminder settings owner to TimeRuntime."""
from contextlib import closing
from datetime import datetime
import unittest
from unittest.mock import Mock

import test_time_runtime as fixture
from desktop_calendar.reminders.reminder_engine import ReminderEngine
from desktop_calendar.reminders.reminder_config import config_plan


class Cutovers(unittest.TestCase):
    setUp = fixture.RuntimeTests.setUp
    runtime = fixture.RuntimeTests.runtime

    def upgrade(self, field, boundary):
        manager = fixture.StorageLifecycle(self.root, isolated=True)
        with manager.lease():
            store = fixture.Store(manager.update_source()[0])
            with closing(store.repository):
                for key, hour in [('early',10),('equal',11),('late',12),('explicit',10)]:
                    store.upsert(fixture.Event(key,'Synthetic',f'2027-01-01T{hour}:00',reminder=60))
                engine = ReminderEngine(store, Mock())
                engine.configure(dict(enabled=True, events=dict(
                    explicit=dict(mode='relative',minutes=60,explicit=True))))
                for enabled, when in [(False,datetime(2027,1,1,8)),(True,boundary)]:
                    engine.apply_configuration(config_plan(engine.configuration_snapshot(),
                                                           {field:enabled}), when)

    def check_delivery(self, expected):
        now = datetime.fromisoformat('2027-01-01T11:01:00+08:00')
        with self.runtime() as rt:
            rt.reminder_tick(now)
            self.assertCountEqual([t.event_id for t in self.sent],expected)
            self.assertNotIn(rt.plans['early'].key,rt.snapshot['ledger']['deliveries'])
        with self.runtime() as rt:
            self.assertEqual(rt.reminder_tick(now),())

    def test_channel_includes_explicit(self):
        self.upgrade('windows', datetime(2027,1,1,10))
        self.check_delivery(['equal','late'])

    def test_default_exempts_explicit(self):
        self.upgrade('enabled', datetime(2027,1,1,10))
        self.check_delivery(['equal','late','explicit'])

    def test_preserve_fractional_seconds(self):
        self.upgrade('windows', datetime(2027,1,1,10,0,0,1))
        self.check_delivery(['late'])

    def test_native_after_conversion(self):
        self.upgrade('enabled',datetime(2027,1,1,10))
        with self.runtime() as rt:
            cursor = rt.request('subscribe',{})['cursor']
            draft = rt.request('timeEditorRead',dict(eventId='early',cursor=cursor))['draft']
            draft['priority'] = 'urgent'
            rt.request('timeEditorSave',dict(eventId='early',cursor=cursor,operation='convert',
                                             draft=draft,convertLegacy=True))
            self.assertNotEqual(rt.plans['early'].anchor,'legacy')
        self.check_delivery(['equal','late','explicit'])
