"""Round-trip a converted reminder through a detached synthetic delivery owner."""
from contextlib import closing
from copy import deepcopy
from datetime import datetime
import unittest
from unittest.mock import Mock

import test_time_runtime as fixture
from calendar_core import Store
from desktop_calendar.storage.sqlite_calendar_repository import SqliteCalendarRepository
from desktop_calendar.reminders.reminder_engine import ReminderEngine, STATE_KEY, CONFIG_KEY, ReminderError
from desktop_calendar.reminders.reminder_config import config_plan


class LedgerTests(unittest.TestCase):
    setUp = fixture.RuntimeTests.setUp
    runtime = fixture.RuntimeTests.runtime
    convert = fixture.RuntimeTests.convert

    def queue(self, state, send):
        store = Store(self.root.parent/'queue.sqlite3', repository_factory=SqliteCalendarRepository)
        with closing(store.repository):
            store.repository.write_reminder_preference(STATE_KEY, deepcopy(state))
            store.repository.write_reminder_preference(CONFIG_KEY, dict(
                brief=dict(enabled=True, evening_enabled=True, send_empty=send)))
            engine = ReminderEngine(store, Mock())
            for hour in (8,18):
                engine.delivery.tick(datetime(2027,1,2,hour))
            self.assertEqual(len(engine._state()['batches']), 2)
            self.assertEqual(engine.backend.send.call_count, 2 if send else 0)
            engine.apply_configuration(config_plan(engine.configuration_snapshot(), {'enabled':True}),
                                       datetime(2027,1,2,19))
            updated = engine._state()
            self.assertEqual(updated['legacyTriggers'], state['legacyTriggers'])
            return updated

    def roundtrip(self, accepted):
        with self.runtime(lambda t:self.sent.append(t) or accepted) as rt:
            first = rt.plans['old']
            rt.reminder_tick(first.instant)
            self.convert(rt)
            state = self.queue(rt.repo.read_calendar_snapshot(scheduling=True)['ledger'], accepted)
            with rt.repo._transaction(write=True) as db:
                rt.repo._write_ledger(db,state)
                db.commit()
        with self.runtime() as rt:
            self.assertEqual(rt.plans['old'].key, first.key)
            self.assertEqual(rt.reminder_tick(first.instant), ())
            self.assertEqual(len(self.sent),1)

    def test_accepted(self):
        self.roundtrip(True)

    def test_unknown(self):
        self.roundtrip(False)

    def test_handled_and_corrupt(self):
        with self.runtime() as rt:
            key = rt.plans['old'].key
            self.convert(rt)
            state = rt.repo.read_calendar_snapshot(scheduling=True)['ledger']
            state['handled'] = {key:True}
            self.assertEqual(self.queue(state, False)['handled'], {key:True})
            store = Mock(settings={STATE_KEY:state}, events=[])
            engine = ReminderEngine(store, Mock())
            stale = engine._state()
            stale.pop('legacyTriggers')
            with self.assertRaises(ReminderError):
                engine._save(STATE_KEY, stale)
            for broken in (None, [], {'old':{}}, {'old':{'bad':['x'*64,'old:reminder:bad']}}):
                store.settings[STATE_KEY] = dict(state, legacyTriggers=broken)
                with self.assertRaises(ReminderError):
                    engine.delivery.tick(datetime(2027,1,2,8))
            store.repository.write_reminder_preference.assert_not_called()
