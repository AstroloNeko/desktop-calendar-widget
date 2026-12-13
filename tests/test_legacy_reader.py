from datetime import date
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from calendar_core import Store
from desktop_calendar.storage.sqlite_calendar_repository import SqliteCalendarRepository
from desktop_calendar.storage.calendar_migration import read_legacy_calendar
from calendar_runtime import HeadlessRuntime
from data_compat import DataCompatibilityError


class LegacyReaderTests(TestCase):
    def setUp(self):
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path=Path(folder.name)/'data.json'
        self.store=Store(self.path.with_suffix(".sqlite3"))
        self.store.save()

    def test_synthetic_versions_one_to_nine(self):
        # Synthetic compatibility gate coverage, NOT archived authentic releases.
        for version in range(1,10):
            self.path.write_text(json.dumps({'version':version,'events':[{'id':'old-id','title':'test',
                'due':'2026-11-20T23:59','has_time':False}], 'settings':{'future_field':{'x':1}}}),encoding='utf8')
            loaded=read_legacy_calendar(self.path)
            self.assertIsNone(loaded.load_error)
            self.assertEqual(loaded.repository.get_event('old-id').id,'old-id')
            self.assertFalse(loaded.repository.get_event('old-id').has_time)
            self.assertEqual(loaded.settings['future_field'],{'x':1})

    def test_incompatible_and_corrupt_refused(self):
        for raw in (b'not json',b'{"version":10}',b'[]'):
            self.path.write_bytes(raw)
            store=read_legacy_calendar(self.path)
            self.assertTrue(store.load_error)
            with self.assertRaises(DataCompatibilityError): store.save()
            self.assertEqual(self.path.read_bytes(),raw)

    def test_duplicate_legacy_read_not_silent_merge(self):
        row={'id':'duplicate','title':'same','due':'2026-11-20T10:00'}
        self.path.write_text(json.dumps({'version':9,'events':[row,row,{'bad':'record'}]}),encoding='utf8')
        store=read_legacy_calendar(self.path)
        self.assertEqual(len(store.repository.list_events()),2)
        with self.assertRaises(ValueError): store.repository.get_event('duplicate')

    def test_search_snapshot_has_no_writer(self):
        from event_search import capture_search_store
        snapshot=capture_search_store(self.store)
        self.assertIsNone(snapshot.repository)
        with self.assertRaises(AttributeError): snapshot.save()

    def test_headless_injected_adapter(self):
        instances=[]
        def factory(store):
            adapter=SqliteCalendarRepository(store)
            instances.append(adapter)
            return adapter
        with HeadlessRuntime(self.store.data_file,repository_factory=factory) as runtime:
            runtime.events.create_quick('test',date(2026,11,20))
            self.assertIs(runtime._core.repository,instances[0])
            self.assertIs(runtime._core.events.repository,instances[0])
            self.assertIs(runtime._core.mutations.repository,instances[0])
            self.assertEqual(len(runtime.snapshot()['events']),1)
