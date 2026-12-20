"""TE-1B offline examples. Resource snapshots, not HTTP request bodies or sync code."""
from datetime import date, datetime, timedelta
import unittest

from calendar_core import Event, Store
from desktop_calendar.time_contract import decode_timing, TimeContractError
from test_time_contract import timing, slot, at


SPAN = dict(kind='date', startDate='2028-02-28', endDate='2028-02-29')
LINK = dict(mode='linked_end', time='18:00', zone='Asia/Shanghai')
SHOW = dict(free='free', busy='busy', tentative='tentative', out_of_office='oof',
            working_elsewhere='workingElsewhere', unknown='unknown')


class DeadlineTests(unittest.TestCase):
    def test_span_and_blocks_move_independently(self):
        later = dict(SPAN, endDate='2028-03-01')
        for rule in (LINK, dict(LINK, mode='fixed', date='2028-02-29')):
            def parse(anchor, block):
                return decode_timing(timing(anchor=anchor, deadline=rule, blocks=[block]))
            first = parse(SPAN, slot())
            moved = parse(SPAN, slot(start=at('2027-01-06T14:30')))
            self.assertEqual(first.deadline, moved.deadline)
            self.assertEqual(first.deadline_time.isoformat(), '18:00:00')
            self.assertEqual(parse(later, slot()).deadline_date,
                             date(2028, 3, 1) if rule == LINK else date(2028, 2, 29))
        self.assertIsNone(decode_timing(timing(anchor=SPAN, deadline=dict(mode='none'))).deadline)
        self.assertIsNone(decode_timing(timing(deadline=dict(mode='fixed', date='2028-02-29'))).deadline_time)

    def test_no_linked_date_input_or_inferred_block_end(self):
        for rule in (dict(LINK, date=SPAN['endDate']), dict(LINK, deadline_date='2028-02-29'),
                     dict(mode='fixed'), dict(mode='none', time='15:00'), dict(mode='linked_end', zone='UTC'),
                     dict(LINK, time='24:00'), dict(mode='linked_end', time='18:00')):
            with self.assertRaises(TimeContractError):
                decode_timing(timing(anchor=SPAN, deadline=rule))
        for anchor in (None, dict(kind='point', at=at('2028-02-28T00:00'))):
            with self.assertRaisesRegex(TimeContractError, 'missing_date_span'):
                decode_timing(timing(anchor=anchor, blocks=[slot()], deadline=LINK))

    def test_effective_days_follow_store(self):
        raw = timing(anchor=dict(kind='date', startDate='2026-12-18', workdayCount=3),
                     deadline=dict(mode='linked_end'))
        with self.assertRaisesRegex(TimeContractError, 'missing_workday'):
            decode_timing(raw)
        statuses = {}

        class Policy:
            is_workday = Store.is_workday
            date_status = staticmethod(statuses.get)

        policy = Policy()
        event = Event(id='legacy', title='test', created_at='2026-01-01T00:00:00',
                      duration_days=3, due='2026-12-18T14:00', end_as_ddl=True,
                      skip_non_working_days=True)
        for status, day in ((None, 0), ('leave', 21), ('holiday', 22)):
            if status:
                statuses[date(2026, 12, day)] = status
            value = decode_timing(raw, is_workday=policy.is_workday)
            self.assertEqual(value.anchor.workdays, Store.event_dates(policy, event))
            self.assertEqual(value.deadline, Store.event_end_date(policy, event))
        self.assertEqual(value.deadline, date(2026, 12, 24))

    def test_dst_after_link_resolution(self):
        def parse(day, clock, **kw):
            return decode_timing(timing(anchor=dict(kind='date', date=day), deadline=dict(
                mode='linked_end', time=clock, zone='America/New_York', **kw)))
        with self.assertRaisesRegex(TimeContractError, 'nonexistent_time'):
            parse('2026-03-08', '02:30')
        with self.assertRaisesRegex(TimeContractError, 'ambiguous_time'):
            parse('2026-11-01', '01:30')
        self.assertEqual(parse('2026-11-01', '01:30', fold=1).deadline.instant.hour, 6)

    def test_availability_and_overlap(self):
        for state in SHOW:
            pair = decode_timing(timing(blocks=[slot(availability=state), slot('second')]))
            self.assertEqual(pair.blocks[0].busy, state != 'free')
            self.assertEqual(pair.blocks[0].availability, state)
        for block in (slot(availability='bad'), slot(busy=True, availability='free')):
            with self.assertRaises(TimeContractError):
                decode_timing(timing(blocks=[block]))
        for bad in (dict(SPAN, availability='busy'), dict(SPAN, endDateExclusive='2028-03-01'),
                    dict(SPAN, endDate='2028-02-27')):
            with self.assertRaises(TimeContractError):
                decode_timing(timing(anchor=bad))


def resource(provider, key, item):
    # Restricted to contiguous dates or a single UTC example block.
    if item.anchor:
        a = item.anchor
        if a.workdays or a.kind == 'point' or item.blocks:
            raise ValueError('needs_explicit_mapping')
        start, end, state = a.start, a.end_exclusive, a.availability
    else:
        block, = item.blocks
        start, end, state = block.start.instant, block.end.instant, block.availability
    all_day = type(start) is date
    if provider == 'google':
        def stamp(v):
            return {'date': v.isoformat()} if all_day else {'dateTime': v.isoformat()}
        return dict(id=key, start=stamp(start), end=stamp(end),
                    transparency='transparent' if state == 'free' else 'opaque',
                    extendedProperties={'private': {'availability': state}})
    def midnight_or_utc(v):
        clock = datetime.combine(v, datetime.min.time()) if all_day else v.replace(tzinfo=None)
        return dict(dateTime=clock.isoformat(), timeZone='UTC')
    return dict(id=key, start=midnight_or_utc(start), end=midnight_or_utc(end),
                isAllDay=all_day, showAs=SHOW[state])


def check_transition(provider, before, after):
    if before['id'] != after['id']:
        raise ValueError('identity')
    for row in (before, after):
        if provider == 'google':
            start, end = row['start'], row['end']
            if set(start) not in ({'date'}, {'dateTime'}) or start.keys() != end.keys():
                raise ValueError('mixed_shape')
            parse = date.fromisoformat if 'date' in start else datetime.fromisoformat
            left, right = (parse(next(iter(x.values()))) for x in (start, end))
        else:
            left, right = (datetime.fromisoformat(row[k]['dateTime']) for k in ('start', 'end'))
            if row['isAllDay'] and (left.time() != datetime.min.time() or right.time() != datetime.min.time()
                                    or row['start']['timeZone'] != row['end']['timeZone']):
                raise ValueError('invalid_midnight')
        if left >= right:
            raise ValueError('invalid_order')


def google_example(item, title, *, enabled=False, suppressed=False, rebuild=False):
    """One synthetic primary, optional marker. No network, no persistence."""
    primary = resource('google', 'abc123', item)
    primary['summary'] = title
    metadata = primary['extendedProperties']['private']
    metadata.update(mode=item.deadline_mode, completed='false')
    if item.deadline is not None:
        metadata['day'] = item.deadline_date.isoformat()
        primary['description'] = 'DDL ' + metadata['day']
    if item.deadline_time is not None:
        metadata.update(time=item.deadline_time.isoformat(timespec='minutes'), zone=item.deadline.zone)
        primary['description'] += ' ' + metadata['time'] + ' ' + metadata['zone']
        separate = (item.anchor.last_day != item.anchor.start or item.deadline_date != item.anchor.start
                    if item.anchor else item.blocks[0].end.instant != item.deadline.instant)
        if separate and enabled and (not suppressed or rebuild):
            end = item.deadline.instant
            marker = dict(id='abc124', summary='◆ ' + title, transparency='transparent',
                          reminders=dict(useDefault=False, overrides=[]),
                          start=dict(dateTime=(end - timedelta(minutes=5)).isoformat()),
                          end=dict(dateTime=end.isoformat()),
                          extendedProperties={'private': dict(role='deadline', parent=primary['id'])})
            return [primary, marker]
    return [primary]


def review_remote(baseline, remote):
    if baseline['id'] != remote['id'] or baseline['extendedProperties'] != remote.get('extendedProperties'):
        return 'review'
    return 'keep_semantics'


class SyntheticCalendarTests(unittest.TestCase):
    def test_minute_toggle_delete_suppression_and_explicit_rebuild(self):
        day = decode_timing(timing(anchor=SPAN, deadline=dict(mode='linked_end')))
        exact = decode_timing(timing(anchor=SPAN, deadline=LINK))
        self.assertEqual(len(google_example(exact, 'report')), 1)
        rows = [google_example(v, 'report', enabled=True) for v in (day, exact, day)]
        self.assertEqual([len(r) for r in rows], [1, 2, 1])
        self.assertEqual([r[0]['id'] for r in rows], ['abc123'] * 3)
        primary, marker = rows[1]
        self.assertEqual(primary['summary'], 'report')
        self.assertIn('18:00', primary['description'])
        self.assertEqual(marker['end']['dateTime'], '2028-02-29T10:00:00+00:00')
        self.assertEqual(marker['transparency'], 'transparent')
        self.assertEqual(marker['reminders'], dict(useDefault=False, overrides=[]))
        for v in (day, exact):
            kept, = google_example(v, 'renamed', enabled=True, suppressed=True)
            self.assertEqual(kept['id'], primary['id'])
        self.assertEqual(len(google_example(exact, 'renamed', enabled=True, suppressed=True, rebuild=True)), 2)
        self.assertEqual(review_remote(primary, dict(primary, summary='[Done] report')), 'keep_semantics')
        self.assertEqual(review_remote(primary, dict(primary, extendedProperties={})), 'review')

    def test_only_separate_or_multiday_deadline_can_add_marker(self):
        single = decode_timing(timing(anchor=dict(kind='date', date='2028-02-28'), deadline=LINK))
        self.assertEqual(len(google_example(single, 'single', enabled=True)), 1)
        for clock, size in [('15:00', 1), ('16:00', 2)]:
            v = decode_timing(timing(blocks=[slot()], deadline=at('2027-01-06T' + clock)))
            self.assertEqual(len(google_example(v, 'block', enabled=True)), size)

    def test_same_id_date_to_timed_and_back(self):
        timed = decode_timing(timing(blocks=[slot()]))
        for kind in ('date', 'allDay'):
            for first, last, exclusive in [('2028-02-28','2028-02-29','2028-03-01'),
                                           ('2027-12-31','2027-12-31','2028-01-01')]:
                a = decode_timing(timing(anchor=dict(kind=kind, startDate=first, endDate=last)))
                self.assertEqual(a.anchor.last_day, date.fromisoformat(last))
                for provider in ('google','outlook'):
                    day = resource(provider, 'abc123', a)
                    hour = resource(provider, day['id'], timed)
                    end_key = 'date' if provider == 'google' else 'dateTime'
                    self.assertEqual(day['end'][end_key][:10], exclusive)
                    self.assertEqual(hour['start']['dateTime'][:19], '2027-01-06T06:00:00')
                    check_transition(provider, day, hour)
                    check_transition(provider, hour, day)
                    with self.assertRaisesRegex(ValueError, 'identity'):
                        check_transition(provider, day, dict(hour, id='changed'))
                    broken = dict(hour, start=dict(hour['start'], date=first)) if provider == 'google' else dict(hour, isAllDay=True)
                    with self.assertRaises(ValueError):
                        check_transition(provider, day, broken)

    def test_lossy_states_need_metadata(self):
        for state, show in SHOW.items():
            v = decode_timing(timing(anchor=dict(SPAN, kind='allDay', availability=state)))
            self.assertEqual(resource('outlook', 'abc123', v)['showAs'], show)
            g = resource('google', 'abc123', v)
            self.assertEqual(g['extendedProperties']['private']['availability'], state)
            self.assertEqual(g['transparency'], 'transparent' if state == 'free' else 'opaque')

    def test_discontinuous_work_is_not_exported_as_continuous(self):
        raw = timing(anchor=dict(kind='date', startDate='2026-12-18', workdayCount=3))
        v = decode_timing(raw, is_workday=lambda d: d.weekday() < 5)
        with self.assertRaisesRegex(ValueError, 'needs_explicit_mapping'):
            resource('google', 'abc123', v)
