import json
from datetime import date, timedelta
from pathlib import Path
import unittest
from unittest.mock import patch

from desktop_calendar import time_contract
from desktop_calendar.time_contract import TimeContractError, decode_block_target, decode_timing
from time_v017_reference import sample


def timing(**changes):
    return dict({"contract": 2, "anchor": None, "deadline": None,
                 "estimateMinutes": None, "blocks": []}, **changes)


def at(local, zone='Asia/Shanghai', **changes):
    return dict(local=local, zone=zone, **changes)


def slot(key='a', **changes):
    return dict({"blockId": key, "start": at('2027-01-06T14:00'),
                 "end": at('2027-01-06T15:00')}, **changes)


class TimeContractTests(unittest.TestCase):
    def reject(self, code, **changes):
        with self.assertRaises(TimeContractError) as raised:
            decode_timing(timing(**changes))
        self.assertEqual(str(raised.exception), code)

    def test_reviewed_v017_contract(self):
        fixture = Path(__file__).with_name('fixtures') / 'time_v017.json'
        reference = json.loads(fixture.read_text(encoding='utf8'))
        self.assertEqual(len(reference), 10)
        self.assertEqual(sample(), reference)

    def test_dates_and_points_never_imply_an_hour(self):
        for anchor in (dict(kind='point', at=at('2026-12-18T23:59')),
                       dict(kind='date', date='2026-12-18')):
            value = decode_timing(timing(anchor=anchor))
            self.assertFalse(value.anchor.busy)
            self.assertEqual(value.blocks, ())
            self.assertIsNone(value.estimate_minutes)
        self.reject('invalid_fields', anchor=dict(kind='date', date='2026-12-18', busy=True))

    def test_all_day_half_open_optional_busy(self):
        a = dict(kind='allDay', startDate='2028-02-29', endDateExclusive='2028-03-01')
        value = decode_timing(timing(anchor=a)).anchor
        self.assertEqual(value.end_exclusive-value.start, timedelta(days=1))
        self.assertFalse(value.busy)
        self.assertTrue(decode_timing(timing(anchor=dict(a, busy=True))).anchor.busy)
        self.reject('invalid_range', anchor=dict(a, endDateExclusive=a['startDate']))
        self.reject('invalid_busy', anchor=dict(a, busy=1))

    def test_deadline_is_independent_of_placement(self):
        end = at('2027-01-08T18:00')
        b = slot('b', start=at('2027-01-07T09:00'), end=at('2027-01-07T11:00'), busy=False)
        first = decode_timing(timing(deadline=end, estimateMinutes=180, blocks=[slot(), b]))
        moved = decode_timing(timing(deadline=end, estimateMinutes=180, blocks=[
            slot(start=at('2027-01-06T14:11')), b]))
        self.assertNotEqual(first.blocks[0], moved.blocks[0])
        self.assertEqual(first.deadline, moved.deadline)
        self.assertEqual(moved.estimate_minutes, 180)
        self.assertEqual(first.blocks[1], moved.blocks[1])
        self.assertTrue(first.blocks[0].busy)
        self.assertFalse(first.blocks[1].busy)
        self.assertEqual(decode_timing(timing(deadline={'date':'2027-01-08'})).deadline,
                         date(2027, 1, 8))
        self.reject('missing_placement', estimateMinutes=180)

    def test_valid_overlap_is_not_invalid_input(self):
        self.assertEqual(len(decode_timing(timing(blocks=[slot(),slot('b')])).blocks), 2)
        self.reject('duplicate_block_id', blocks=[slot(),slot()])
        self.reject('invalid_block_id', blocks=[slot(' ')])
        self.reject('invalid_busy', blocks=[slot(busy=0)])
        for hour in (13, 14):
            self.reject('invalid_range', blocks=[slot(end=at(f'2027-01-06T{hour}:00'))])

    def test_fall_fold_instant_order_not_wall_order(self):
        zone = 'America/New_York'
        self.reject('ambiguous_time', deadline=at('2026-11-01T01:30',zone))
        a = at('2026-11-01T01:45', zone, fold=0)
        b = at('2026-11-01T01:15', zone, fold=1)
        item = decode_timing(timing(blocks=[slot(start=a, end=b)])).blocks[0]
        self.assertEqual(item.end.instant-item.start.instant, timedelta(minutes=30))
        self.assertEqual(item.end.local.fold, 1)
        self.reject('invalid_range', blocks=[slot(start=b, end=a)])
        self.reject('invalid_fold', deadline=dict(a, fold=True))

    def test_no_implicit_wall_adjustment(self):
        self.reject('nonexistent_time', deadline=at('2026-03-08T02:30','America/New_York'))
        self.reject('invalid_fold', deadline=at('2027-01-06T14:15',fold=1))
        self.reject('unknown_zone', deadline=at('2027-01-06T14:15','../UTC'))
        self.reject('unknown_zone', deadline=at('2027-01-06T14:15','Asia/shanghai'))
        self.reject('invalid_date', deadline={'date':'2027-02-29'})
        self.reject('invalid_local', deadline=at('2027-01-06T14:15Z'))
        self.reject('invalid_local', deadline=at('2027-01-06 14:15'))

    def test_cross_zone_and_midnight(self):
        b = slot(start=at('2027-01-06T23:57'),end=at('2027-01-06T16:00','UTC'))
        s = decode_timing(timing(blocks=[b])).blocks[0]
        self.assertEqual(s.end.instant-s.start.instant, timedelta(minutes=3))

    def test_no_system_zone_fallback_on_missing_package(self):
        time_contract._zone.cache_clear()
        with patch('desktop_calendar.time_contract._names', side_effect=ImportError):
            self.reject('timezone_data_unavailable', deadline=at('2027-01-06T14:15','Asia/Kathmandu'))

    def test_explicit_scope_no_segment_or_future(self):
        item = dict(eventId="e", blockId="b", scope="event", occurrenceId=None)
        self.assertEqual(decode_block_target(item, recurring=False).scope, "event")
        series = dict(item, scope="series")
        self.assertEqual(decode_block_target(series, recurring=True).scope, "series")
        one = dict(item, scope="occurrence", occurrenceId="original")
        self.assertEqual(decode_block_target(one, recurring=True).occurrence_id, "original")
        for invalid in [item, dict(one, occurrenceId=None), dict(series, occurrenceId="x"),
                        dict(one, scope="following"), dict(one, segmentId="piece"), dict(one, approved=True)]:
            with self.assertRaises(TimeContractError):
                decode_block_target(invalid, recurring=True)
        with self.assertRaises(TimeContractError):
            decode_block_target(series, recurring=False)

    def test_strict_wire_shape(self):
        for key in ['approved','done','calendarId','tzOffset','role','force','eventId']:
            self.reject('invalid_fields', **{key:True})
        for version in [True, 2.0, 1, 3]:
            self.reject('unsupported_version', contract=version)
        for estimate in [0, -1, True, 2.5, 2**31]:
            self.reject('invalid_estimate', estimateMinutes=estimate)
        self.reject('invalid_fields', deadline={'date':'2027-01-08','zone':'UTC'})
        self.reject('invalid_fields', blocks=[slot(approved=True)])
        self.reject('invalid_blocks', blocks=None)
