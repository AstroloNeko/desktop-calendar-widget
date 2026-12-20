import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from random import Random
from unittest.mock import patch

from desktop_calendar.time_contract import TimeContractError, decode_timing
from desktop_calendar.time_recurrence import Rule, ExceptionChange, expand
from desktop_calendar.time_service import Item, Span, Target, calculate, overdue, past_deadline

NY = 'America/New_York'
D = '2027-01-04'
NEXT = '2027-01-05'


def at(s, zone='UTC', **kw):
    return dict(local=s if 'T' in s else D + 'T' + s, zone=zone, **kw)


def utc(s):
    return datetime.fromisoformat(at(s)['local']).replace(tzinfo=timezone.utc)


def span(a, b):
    return Span(utc(a), utc(b))


def block(key, start, end, availability='busy', zone='UTC'):
    return dict(blockId=key, start=at(start, zone), end=at(end, zone), availability=availability)


def value(*blocks, anchor=None, deadline=None, policy=None):
    return decode_timing(dict(contract=2, anchor=anchor, deadline=deadline,
                              estimateMinutes=30, blocks=list(blocks)), is_workday=policy)


def view(*items, first=D, stop=NEXT, zone='UTC', complete=True, **kw):
    return calculate(items, first, stop, zone, complete=complete, **kw)


class TimeServiceTests(unittest.TestCase):
    def test_midnight_clipping_and_membership(self):
        t = value(block('a', '23:40', NEXT+'T00:25'), block('b', '23:00', NEXT+'T00:00'),
                  deadline=dict(date=D), anchor=dict(kind='date', date=D))
        item = Item('x', t)
        a, b = view(item, stop='2027-01-06').days
        self.assertEqual(a.items, (item,))
        self.assertEqual(a.deadlines, (item,))
        self.assertEqual([(s.start_minute, s.end_minute) for s in a.slices],
                         [(1380, 1440), (1420, 1440)])
        self.assertEqual(b.slices[0].target, a.slices[1].target)
        self.assertEqual(len(b.slices), 1)
        self.assertEqual(b.slices[0].end_minute, 25)
        self.assertEqual(view(item, first=NEXT, stop='2027-01-06').busy,
                         (span(NEXT+'T00:00', NEXT+'T00:25'),))

    def test_day_lengths(self):
        for zone, day, minutes in [(NY, '2026-03-08', 1380), (NY, '2026-11-01', 1500),
                                   ('Australia/Lord_Howe', '2026-04-05', 1470),
                                   ('America/Sao_Paulo', '2018-11-04', 1380),
                                   ('America/Havana', '2020-11-01', 1500)]:
            stop = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
            t = value(anchor=dict(kind='allDay', startDate=day, endDate=day, busy=True))
            r = view(Item('x', t), first=day, stop=stop, zone=zone)
            self.assertEqual(r.days[0].minutes, minutes, zone)
            self.assertEqual(r.busy[0].end-r.busy[0].start, timedelta(minutes=minutes))

    def test_missing_day(self):
        r = view(first='2011-12-30', stop='2011-12-31', zone='Pacific/Apia')
        self.assertEqual(r.days[0].minutes, 0)
        self.assertTrue(r.incomplete)
        self.assertIsNone(r.gaps)

    def test_historical_midnight_returns_to_previous_date(self):
        with self.assertRaisesRegex(TimeContractError, 'discontinuous_day'):
            view(first='2009-10-31', stop='2009-11-02', zone='America/St_Johns')

    def test_fold_same_wall_clock_distinct_instants(self):
        day = '2026-11-01'
        t = value(dict(blockId='a', start=at(day+'T01:30', NY, fold=0),
                       end=at(day+'T01:30', NY, fold=1)))
        r = view(Item('x', t), first=day, stop='2026-11-02', zone=NY)
        s, = r.days[0].slices
        self.assertEqual((s.start_minute, s.end_minute), (90, 150))

    def test_display_zone_does_not_shift_floating_dates(self):
        t = value(anchor=dict(kind='date', date=D), deadline=at('23:00'))
        a, b = view(Item('x', t), stop='2027-01-06', zone='Asia/Shanghai').days
        self.assertEqual((len(a.items), len(a.deadlines), len(b.deadlines)), (1, 0, 1))

    def test_cross_zone_and_point(self):
        t = value(dict(blockId='a', start=at('10:00', 'Asia/Shanghai'), end=at('03:00')),
                  anchor=dict(kind='point', at=at('11:22')))
        r = view(Item('x', t))
        self.assertEqual(r.busy, (span('02:00','03:00'),))
        self.assertEqual(len(r.days[0].points), 1)

    def test_workday_end_and_fixed(self):
        anchor = dict(kind='date', startDate=D, workdayCount=2)
        for mode, expected in [('linked_end', 6), ('fixed', 5)]:
            deadline = dict(mode=mode)
            if mode == 'fixed':
                deadline.update(date=NEXT)
            t = value(anchor=anchor, deadline=deadline, policy=lambda d: d.day != 5)
            r = view(Item('x', t), stop='2027-01-07')
            self.assertEqual([d.day.day for d in r.days if d.deadlines], [expected])
            self.assertEqual(len(r.days[1].items), int(mode == 'fixed'))
            self.assertFalse(r.busy)

    def test_deadline_clock_and_done(self):
        t = value(block('a','10:00','11:00'), block('b','11:00','11:01'), deadline=at('11:00'))
        self.assertEqual(past_deadline(t, 'UTC'), ('b',))
        self.assertFalse(overdue(Item('x', t), utc('11:00'), 'UTC'))
        self.assertTrue(overdue(Item('x', t), utc('11:01'), 'UTC'))
        done = Item('x', t, completed=True)
        self.assertFalse(overdue(done, utc('11:01'), 'UTC'))
        self.assertEqual(view(done).busy, (span('10:00','11:01'),))
        d = Item('x', value(deadline=dict(date=D)))
        self.assertFalse(overdue(d, utc('15:59'), 'Asia/Shanghai'))
        self.assertTrue(overdue(d, utc('16:00'), 'Asia/Shanghai'))

    def test_busy_union(self):
        t = value(block('a','09:00','10:00'), block('b','10:00','11:00'),
                  block('c','10:45','11:15'), block('d','11:15','12:00','free'),
                  block('e','12:00','12:30'))
        r = view(Item('x', t), working=[span('09:00','12:45'), span('12:30','13:00')])
        pair, = r.conflicts
        self.assertEqual(pair.overlap, span('10:45','11:00'))
        self.assertEqual(r.gaps, (span('11:15','12:00'), span('12:30','13:00')))
        self.assertEqual(len(r.days[0].slices), 5)

    def test_all_day_and_non_free(self):
        for state in ('unknown','out_of_office','tentative','working_elsewhere'):
            t = value(block('a','10:00','11:00',state),
                      anchor=dict(kind='allDay', startDate=D, endDate=D, busy=True))
            r = view(Item('x', t))
            self.assertEqual(len(r.conflicts), 1)
            self.assertEqual(r.days[0].slices[0].availability, state)

    def test_move_exact_target_and_candidates(self):
        t = value(block('a','09:00','10:00'), block('b','11:00','12:00'))
        original = Item('x', t, 'first')
        moves = {Target('x', 'first', 'a'): value(block('a','11:45','12:15')).blocks[0]}
        r = view(original, moves=moves)
        self.assertEqual(len(r.conflicts), 1)
        self.assertEqual(r.busy, (span('11:00','12:15'),))
        self.assertEqual(original.timing.blocks[0].start.instant, utc('09:00'))
        with self.assertRaisesRegex(TimeContractError, 'unknown_target'):
            view(Item('x', t, 'second'), moves=moves)

    def test_incomplete_and_capacity(self):
        t = value(block('a','09:00','10:00'))
        for r in (view(complete=False), view(*(Item(str(i), t) for i in range(3)), conflict_limit=2)):
            self.assertTrue(r.incomplete)
            self.assertIsNone(r.conflicts)
            self.assertIsNone(r.gaps)
        with self.assertRaisesRegex(TimeContractError, 'duplicate_instance'):
            view(Item('x', t), Item('x', t))

    def test_multiple_replacements_and_range_guard(self):
        t = value(block('a','09:00','10:00'), block('b','11:00','12:00'))
        item = Item('事项 1', t)
        a, b = Target(item.event_id,None,'a'), Target(item.event_id,None,'b')
        moves = {a: value(block('a','13:00','14:00')).blocks[0],
                 b: value(block('b','13:30','14:30')).blocks[0]}
        r = view(item, moves=moves)
        self.assertEqual(r.conflicts[0].overlap, span('13:30','14:00'))
        moves[b] = value(block('b','23:30',NEXT+'T00:30')).blocks[0]
        with self.assertRaisesRegex(TimeContractError, 'preview_outside_window'):
            view(item, moves=moves)

    def test_unknown_zone_no_fallback(self):
        with self.assertRaisesRegex(TimeContractError, 'unknown_zone'):
            view(zone='UTC+99')
        with patch('desktop_calendar.time_service._zone', side_effect=TimeContractError('timezone_data_unavailable')):
            with self.assertRaisesRegex(TimeContractError, 'timezone_data_unavailable'):
                view()

    def test_synthetic_reference(self):
        rng = Random(901)
        windows = [span('08:00','12:00'), span('13:00','18:00')]
        origin = utc('00:00')
        def clock(i):
            return (origin + timedelta(minutes=i)).strftime('%H:%M')
        def minutes(s):
            return set(range(int((s.start-origin).total_seconds()/60),
                             int((s.end-origin).total_seconds()/60)))
        for _ in range(40):
            parts = [sorted(rng.sample(range(1440), 2)) for _ in range(8)]
            t = value(*(block(str(i),clock(a),clock(b)) for i,(a,b) in enumerate(parts)))
            r = view(Item('x', t), working=windows)
            expected = set.union(*(minutes(w) for w in windows))
            for a, b in parts:
                expected.difference_update(range(a,b))
            self.assertEqual(expected, set().union(*(minutes(s) for s in r.gaps)))
            self.assertEqual(len(r.conflicts), sum(max(a,c)<min(b,d) for i,(a,b) in enumerate(parts)
                                                   for c,d in parts[:i]))


class RecurrenceTests(unittest.TestCase):
    def setUp(self):
        self.item = Item('x', value(anchor=dict(kind='date', date=D)))

    def test_month_end_skips_invalid_and_cancel_counts(self):
        item = Item('x', value(anchor=dict(kind='allDay', startDate='2027-01-31',
                                           endDate='2027-01-31')))
        pages = list(expand(item, Rule('s','monthly', count=3), D, '2027-07-01',
                            exceptions={date(2027,3,31): ExceptionChange(None)}))
        self.assertEqual([i.timing.anchor.start.month for i in pages[0].items], [1,5])

    def test_weekly_and_until(self):
        rule = Rule('s','weekly', interval=2, weekdays=(2,0), until=date(2027,1,18))
        page, = expand(self.item, rule, D, '2027-02-01')
        self.assertEqual([i.timing.anchor.start.day for i in page.items], [4,6,18])

    def test_moved_in_out_cancel_and_same_day(self):
        rule = Rule('s','daily', count=14)
        old, = expand(self.item, rule, D, '2027-01-20')
        moved, = expand(self.item, rule, D, '2027-01-07', exceptions={
            date(2027,1,5): ExceptionChange(None),
            date(2027,1,6): ExceptionChange(value(anchor=dict(kind='date', date='2027-02-01'))),
            date(2027,1,17): ExceptionChange(self.item.timing, True)})
        a, b, c = view(*moved.items, stop='2027-01-07').days
        self.assertEqual(len(a.items), 2)
        self.assertFalse(b.items or c.items)
        self.assertTrue(a.items[1].completed)
        self.assertEqual(a.items[1].occurrence_id, old.items[-1].occurrence_id)
        with self.assertRaisesRegex(TimeContractError, 'unmatched_exception'):
            list(expand(self.item, rule, D, NEXT,
                        exceptions={date(2027,1,18): ExceptionChange(None)}))

    def test_spring_skip_and_local_clock(self):
        t = value(block('a','2026-03-07T02:30','2026-03-07T03:30',zone=NY))
        page, = expand(Item('x',t), Rule('s','daily',count=2),'2026-03-07','2026-03-11')
        self.assertEqual(page.skipped, (date(2026,3,8),))
        self.assertEqual([i.timing.blocks[0].start.instant.hour for i in page.items], [7,6])

    def test_fold_needs_choice(self):
        item = Item('x', value(anchor=dict(kind='point', at=at('2026-10-31T01:20',NY))))
        def run(fold):
            return next(expand(item, Rule('s','daily', count=2, fold=fold),'2026-10-31','2026-11-02'))
        with self.assertRaisesRegex(TimeContractError, 'ambiguous_time'):
            run(None)
        a, b = run(0).items[-1], run(1).items[-1]
        self.assertNotEqual(a.occurrence_id, b.occurrence_id)
        self.assertEqual(b.timing.anchor.start.instant-a.timing.anchor.start.instant, timedelta(hours=1))

    def test_continuation_and_carry_in(self):
        item = Item('x', value(block('a','2026-12-20T22:00','2026-12-24T01:00')))
        rule = Rule('s','daily',count=100000000)
        pages = expand(item, rule, D, NEXT, budget=3)
        first = next(pages)
        self.assertTrue(first.incomplete)
        self.assertIsNone(view(*first.items, complete=not first.incomplete).gaps)
        tail = list(pages)
        self.assertFalse(tail[-1].incomplete)
        r = view(*(i for page in [first]+tail for i in page.items))
        self.assertEqual(len(r.days[0].slices), 5)

    def test_concurrent_results(self):
        def run(_):
            pages = expand(self.item, Rule('s','daily'), D, '2027-02-01', budget=4)
            return view(*(i for page in pages for i in page.items), stop='2027-02-01', zone=NY)
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(list(pool.map(run, range(20))), [run(0)] * 20)
