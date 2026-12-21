"""Synthetic Schema 2 projections, without starting an external server."""
import json
import unittest

import test_time_runtime as fixture
from desktop_calendar.open_time import time_range


class TimeReads(unittest.TestCase):
    setUp = fixture.RuntimeTests.setUp
    runtime = fixture.RuntimeTests.runtime

    def test_mixed(self):
        with self.runtime() as owner:
            cur = owner.request('subscribe',{})['cursor']
            owner.apply({k:fixture.native(k) for k in ('a','b')},cursor=cur,operation='seed-pair')
            before = owner.request('subscribe',{})
            def read(start,stop):
                return owner.executor(lambda: time_range(owner.snapshot,'rev','synthetic',
                    dict(start=start,stop=stop,zone='Asia/Shanghai')))
            data = read('2027-01-01','2027-01-04')
            self.assertNotIn('secret',json.dumps(data))
            rows = {r['eventId']:r for r in data['items']}
            self.assertEqual(len(rows),3)
            self.assertEqual(rows['old']['floatingTime'],'09:00')
            self.assertEqual(rows['old']['deadlineMode'],'linked_end')
            row = rows['a']
            self.assertEqual(row['conflictCount'],1)
            self.assertEqual(row['blocks'][0]['elapsedMinutes'],45)
            self.assertEqual(row['deadline']['clock'],'17:45')
            self.assertEqual(row['visibleDates'],['2027-01-01','2027-01-02','2027-01-03'])
            self.assertEqual(len(read('2027-01-03','2027-01-04')['items']),2)
            self.assertEqual(before,owner.request('subscribe',{}))
