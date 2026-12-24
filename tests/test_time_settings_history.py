"""Default clock edits must respect pre-Schema-2 notification markers."""
from dataclasses import asdict
from datetime import datetime
import unittest
from unittest.mock import patch

from calendar_core import Event
from desktop_calendar.reminders.time_settings import prepare
from desktop_calendar.storage.time_records import Aggregate, Stored


class LegacyClockTests(unittest.TestCase):
    def stage(self, clock, ledger):
        event = Event('dated','Synthetic','2027-01-01T00:00',has_time=False)
        records = {'dated':Stored(Aggregate(asdict(event),None),1)}
        document = dict(date_states={},notified=['dated:reminder:2027-01-01T09:00'])
        with patch('desktop_calendar.reminders.time_settings.datetime') as frozen:
            frozen.now.return_value = datetime.fromisoformat('2027-01-01T01:15:00+00:00')
            prepare(dict(enabled=True),ledger,dict(time=clock),records,document,'Asia/Shanghai')
        self.assertEqual(document['notified'],['dated:reminder:2027-01-01T09:00'])

    def test_past_replacement_expires_without_overwriting_claims(self):
        ledger = {}
        self.stage('09:10',ledger)
        self.assertEqual(len(ledger.get('deliveries',{})),1)
        key, = ledger['deliveries']
        self.assertEqual(ledger['deliveries'][key]['status'],'expired')
        for status in ('unknown','failed','accepted'):
            ledger = dict(deliveries={key:dict(status=status,attempts=1)})
            self.stage('09:10',ledger)
            self.assertEqual(ledger['deliveries'],{key:dict(status=status,attempts=1)})

    def test_future_clock_still_eligible(self):
        ledger = {}
        self.stage('09:30',ledger)
        self.assertFalse(ledger.get('deliveries'))
