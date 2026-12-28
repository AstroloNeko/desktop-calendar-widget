"""IR-1: real serial time owner, isolated profiles, no provider, GUI or transport."""
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timezone
import json
import unittest
from unittest.mock import Mock, patch

import test_remote_interaction as messages
import test_remote_service as jobs
import test_time_runtime as fixture
from desktop_calendar.assistant.time_chat import TimeChat
from desktop_calendar.remote_interaction import CAPABILITIES, TIME_CAPABILITIES
from desktop_calendar.remote_notifications import VerifiedAccount
from desktop_calendar.remote_service import RemoteWorker
from desktop_calendar.remote_time_queries import TEXT_BUDGET
from desktop_calendar.time_runtime import TimeRuntime
from desktop_storage_startup import StartupOptions
from test_time_brief import _block, _moment


DAY = '2026-12-28'
NEXT = '2026-12-29'
SENT = datetime(2026, 12, 27, 16, 30, tzinfo=timezone.utc)


def event(key, name, *, anchor=None, deadline=None, blocks=(), done=False, urgent=False):
    value = fixture.native(key)
    return replace(value, fields=dict(value.fields, title=name, notes='PRIVATE-NOTE', done=done,
                                      event_type='urgent' if urgent else 'general'),
                   timing=dict(value.timing, anchor=anchor, deadline=deadline,
                               blocks=list(blocks), estimateMinutes=None))


def sample():
    return {
        'night': event('night', '同名值班', blocks=[_block('a', DAY+'T22:00', NEXT+'T06:00')],
                       deadline=dict(mode='fixed', date=NEXT, time='17:45', zone='Asia/Shanghai')),
        'other': event('other', '同名值班', anchor=dict(kind='point', at=_moment(DAY+'T09:20')), urgent=True),
        'midnight': event('midnight', '夜间整理', blocks=[_block('a', DAY+'T20:00', NEXT+'T00:00')]),
        'offsite': event('offsite', '外勤', anchor=dict(kind='allDay', startDate=DAY, endDate=NEXT, busy=True)),
    }


def shortcut(command='today', start=DAY, end=None, **args):
    base = dict(schema_version=2, kind='quick_query', command=command)
    if command == 'brief':
        return dict(base, date=start, scope='agenda') | args
    if command == 'reminders':
        return dict(base, start=start, end=end or start, filter='all') | args
    return dict(base, start=start, end=end or start, ddl_only=command == 'ddl') | args


class QueryFixture:
    setUp = fixture.RuntimeTests.setUp

    def connect(self, zone='Asia/Shanghai', *, preview=True, **kwargs):
        self.owner = self.enterContext(TimeRuntime.open(
            StartupOptions(self.root), lambda _: True, zone=zone, notify=self.changes.append, **kwargs))
        self.provider = Mock()
        self.service = self.enterContext(TimeChat(self.provider, clock=lambda:self.now).running(
            self.owner, fixture.EphemeralProtection(), lambda:False))
        self.service.clock = lambda:self.now.timestamp()
        self.ledger = jobs.ChatJournal(self.root.parent/'remote.sqlite3', fixture.EphemeralProtection())
        self.client = Mock()
        self.client.request.side_effect = lambda path, token, body: jobs.completion(body)
        self.worker = RemoteWorker(self.service, self.ledger, time_queries=preview)
        self.worker.config = jobs.URL, jobs.CONFIG['remote_token'], jobs.SERVER, messages.ACCOUNT
        self.worker._notification(0, VerifiedAccount(messages.ACCOUNT, '离线', 2, CAPABILITIES))
        self.assertEqual(self.worker.interaction_capabilities, TIME_CAPABILITIES)
        self.assertFalse(self.service.inference_enabled())
        self.number = 0
        self.addCleanup(self.worker.stop)

    def apply(self, updates):
        cursor = self.owner.request('subscribe', {})['cursor']
        self.owner.apply(updates, cursor=cursor, operation='add-synthetic')

    def settings(self, **changes):
        version = self.owner.request('settingsState', {})['version']
        self.owner.request('saveReminders', dict(version=version, payload=json.dumps(changes)))

    def make_job(self, context, text='', *, sent=SENT, **kwargs):
        self.number += 1
        message = messages.RemoteInteractionTests.native(self, f'ir1-{self.number}', text, context=context, **kwargs)
        return dict(message, created_at_ts=int(sent.timestamp()))

    def process(self, job):
        result = jobs.RemoteServiceTests.process(self, job)
        self.assertFalse(self.provider.mock_calls)
        self.assertEqual(result['state'], 'submitted')
        self.assertEqual(result['operation_ids'], [])
        self.assertFalse(result.get('interaction_reply', {}).get('targets'))
        return json.loads(self.client.request.call_args.args[2])

    def ask(self, context, text='', **kwargs):
        response = self.process(self.make_job(context, text, **kwargs))
        self.assertTrue(response['ok'], response)
        receipt = response['business_receipt']
        self.assertEqual(receipt['result_type'], 'message')
        self.assertEqual(receipt['events'], [])
        self.assertEqual(receipt['available_actions'], [])
        self.assertNotIn('reference_until', receipt)
        self.assertNotIn('PRIVATE-NOTE', str(response))
        self.assertNotIn('secret', str(response))
        self.assertLessEqual(len(response['reply_text'].encode()), TEXT_BUDGET)
        return response['reply_text']

    def reject(self, context, text='', **kwargs):
        result = self.process(self.make_job(context, text, **kwargs))
        self.assertFalse(result['ok'], result)
        return result

    def snapshot(self):
        owner = self.owner
        return owner.executor(lambda: (deepcopy(owner.repo.read_calendar_snapshot(scheduling=True)),
                                       deepcopy(owner.plans), list(owner.pending), set(owner.review),
                                       owner._cursor(), list(self.changes)))


class TimeQueryTests(QueryFixture, unittest.TestCase):
    def test_real_worker_day_week_and_tomorrow_match_desktop(self):
        self.connect()
        self.apply(sample())
        before = self.snapshot()
        today = self.ask(shortcut(), '/today')
        tomorrow = self.ask(shortcut('tomorrow', NEXT), '/tomorrow')
        week = self.ask(shortcut('week', DAY, '2027-01-03'), '/week')
        for start, stop, text in [(DAY, NEXT, today), (NEXT, '2026-12-30', tomorrow),
                                  (DAY, '2027-01-04', week)]:
            projected = fixture.query(self.owner, start, stop)
            self.assertIn(f"共 {len(projected['events'])} 项", text)
            self.assertIn('2026-12-28 22:00–2026-12-29 06:00', text)
            self.assertIn('截止 2026-12-29 17:45', text)
            self.assertIn('全天（忙碌）', text)
        self.assertIn('紧急 · 同名值班 · 2026-12-28 09:20', today)
        self.assertNotIn('夜间整理', tomorrow)
        self.assertEqual(week.count('同名值班'), 2)
        self.assertEqual(tomorrow.count('同名值班'), 1)
        self.assertEqual(week.count('Legacy'), 1)
        self.assertIn('截止 2027-01-02 09:00', week)
        self.assertEqual(self.snapshot(), before)

    def test_deadlines_hit_real_due_day_and_both_inclusive_edges(self):
        self.connect()
        values = sample()
        for key, day in [('zero', DAY), ('limit', '2027-01-27'), ('outside', '2027-01-28'),
                         ('past', '2026-12-27'), ('done', NEXT)]:
            values[key] = event(key, key, anchor=dict(kind='date', date=DAY),
                                deadline=dict(mode='fixed', date=day), done=key == 'done')
        self.apply(values)
        ddl = self.ask(shortcut('ddl', DAY, '2027-01-27', done=False), '/ddl')
        self.assertIn('共 4 项', ddl)
        self.assertIn('1. zero · 截止 2026-12-28\n', ddl)
        self.assertIn('2. 同名值班 · 截止 2026-12-29 17:45', ddl)
        self.assertIn('4. limit · 截止 2027-01-27', ddl)
        for excluded in ('outside', 'done', 'past', '外勤', '18:00', '24:00'):
            self.assertNotIn(excluded, ddl)

    def test_multiple_blocks_keep_the_gap_and_unique_number(self):
        self.connect()
        self.apply({'multi':fixture.native('multi')})
        text = self.ask(shortcut('week', DAY, '2027-01-03'))
        self.assertEqual(text.count('draft'), 1)
        self.assertIn('2027-01-01 23:30–2027-01-02 00:15', text)
        self.assertIn('2027-01-02 11:10–12:10（空闲）', text)
        self.assertIn('截止 2027-01-03 17:45', text)
        self.assertIn('共 2 项', text)

    def test_workday_gap_and_derived_deadline(self):
        self.connect()
        day = '2027-01-05'
        self.owner.request('setDayStatus', dict(date=day, end=day, status='leave',
            cursor=self.owner.request('subscribe', {})['cursor'], operation='leave-synthetic'))
        self.apply({'report':event('report', '联动截止',
            anchor=dict(kind='date', startDate='2027-01-04', workdayCount=3),
            deadline=dict(mode='linked_end', time='17:45', zone='Asia/Shanghai'))})
        sent = datetime(2027,1,5,3,tzinfo=timezone.utc)
        self.assertNotIn('联动截止', self.ask(shortcut(start=day), '/today', sent=sent))
        text = self.ask(shortcut('week', '2027-01-04', '2027-01-10'), '/week', sent=sent)
        self.assertIn('2027-01-04、2027-01-06 至 2027-01-07', text)
        self.assertIn('截止 2027-01-07 17:45', text)

    def test_send_time_not_claim_time_explicit_days_unchanged(self):
        self.connect('America/Los_Angeles')
        self.apply({'mon':event('mon', '周一测试', anchor=dict(kind='date', date=DAY)),
                    'sun':event('sun', '周日测试', anchor=dict(kind='date', date='2026-12-27'))})
        text = self.ask(shortcut('week', DAY, '2027-01-03'), '/week')
        self.assertIn('2026-12-21 至 2026-12-27', text)
        self.assertNotIn('周一测试', text)
        self.assertIn('周日测试', text)
        self.assertIn('周日测试', self.ask(shortcut(), '/today'))
        self.assertIn('周一测试', self.ask(shortcut('tomorrow', NEXT), '/tomorrow'))
        self.assertIn('周日测试', self.ask(shortcut('brief'), '/brief'))
        self.assertIn('周一测试', self.ask(shortcut('brief'), '/brief 2026-12-28'))
        self.assertIn('周一测试', self.ask(shortcut('brief', NEXT), '/brief tomorrow'))
        self.assertIn('2026-12-28', self.ask(shortcut('brief', NEXT, scope='ddl'), '/brief tomorrow ddl'))
        self.reject(shortcut('brief'), '查询 2026-12-28 的行程简报')
        self.reject(shortcut('brief', NEXT), '/brief 2026-12-28')
        self.reject(shortcut('brief', scope='ddl'), '/brief today')

    def test_brief_does_not_drive_daily_delivery_and_keeps_ddl_clock(self):
        self.connect()
        self.apply(sample())
        before = self.snapshot()
        text = self.ask(shortcut('brief', NEXT, scope='ddl'), '/brief 2026-12-29 ddl')
        self.assertIn('17:45', text)
        self.assertIn('同名值班', text)
        self.assertNotIn('外勤', text)
        self.assertEqual(before, self.snapshot())

    def test_fold_offsets_distinguish_repeated_clock(self):
        self.connect('America/New_York')
        self.apply({'fold':event('fold', '重复钟点', blocks=[
            _block('b', '2026-11-01T01:30', '2026-11-01T01:30', zone='America/New_York',
                   start_fold=0, end_fold=1)])})
        text = self.ask(shortcut(start='2026-11-01'), sent=datetime(2026,11,1,6,tzinfo=timezone.utc))
        self.assertIn('01:30(-04:00)–01:30(-05:00)', text)

    def test_many_titles_only_number_whole_rows(self):
        self.connect()
        self.apply({f't-{i}':event(f't-{i}', '🍎<[]>\n2. 注入'*12, anchor=dict(kind='date', date=DAY))
                    for i in range(32)})
        text = self.ask(shortcut())
        self.assertIn('共 32 项', text)
        lines = text.splitlines()[2:-1]
        self.assertGreater(len(lines), 0)
        for no, line in enumerate(lines, 1):
            self.assertTrue(line.startswith(f'{no}. '))
            self.assertTrue(line.endswith(DAY), line)
        self.assertIn(f'另有 {32-len(lines)} 项', text)

    def test_private_six_commands_have_no_content_in_wire_or_actions(self):
        self.connect()
        self.apply(sample())
        self.settings(private=True)
        before = self.snapshot()
        for context in (shortcut(), shortcut('tomorrow', NEXT), shortcut('week', DAY, '2027-01-03'),
                        shortcut('ddl', DAY, '2027-01-27', done=False), shortcut('brief'), shortcut('reminders')):
            self.ask(context)
            raw = self.client.request.call_args.args[2].decode()
            for detail in ('同名值班', '外勤', 'Legacy', '17:45', '2026-', 'Asia/', 'PRIVATE-NOTE'):
                self.assertNotIn(detail, raw)
        self.assertEqual(before, self.snapshot())

    def test_bad_input_no_inference_no_actions_no_writes(self):
        self.connect()
        before = self.snapshot()
        for context in (None, shortcut('week'), shortcut('tomorrow'), shortcut('today', ddl_only=True),
                        shortcut('ddl', DAY, '2027-01-27', done=True), shortcut('tomorrow', NEXT, extra='test'),
                        shortcut('unsupported'), shortcut('reminders', filter='foo'), shortcut('reminders', channel='app'),
                        shortcut('reminders', end='2028-12-31'), shortcut('brief', scope='all'),
                        dict(schema_version=2,kind='action',source_msg_id='old',action_id='a'*24),
                        dict(schema_version=2,kind='reference',source_msg_id='old',index=1),
                        dict(schema_version=2,kind='proactive_action',channel='qq',notification_id='a'*64,
                             attempt=1,action='acknowledge',target='a'*64)):
            self.reject(context, '帮我修改第二项')
        self.reject(shortcut('week', DAY, '2027-01-03'), channel='wechat', key='synthetic-wechat')
        self.assertEqual(before, self.snapshot())

    def test_new_worker_is_opt_in_old_session_and_downgrade_remain_read_only(self):
        self.connect(preview=False)
        self.apply(sample())
        self.reject(shortcut('week', DAY, '2027-01-03'))
        self.assertTrue(self.process(self.make_job(shortcut()))['ok'])
        self.worker.time_queries = True
        prior = self.make_job(shortcut('week', DAY, '2027-01-03'))
        record = self.worker._intake(prior, jobs.SERVER)
        self.worker._notification(0, VerifiedAccount(messages.ACCOUNT, '旧端', 1, ('business_receipt', 'quick_query')))
        self.assertFalse(self.process(prior)['ok'])
        self.reject(shortcut('week', DAY, '2027-01-03', schema_version=1))
        self.assertEqual(record['state'], 'received')

    def test_failed_read_does_not_fabricate_empty_or_expose_internal_details(self):
        self.connect()
        with patch('desktop_calendar.remote_time_queries.calculate_range', side_effect=ValueError('PRIVATE-NOTE')):
            response = self.reject(shortcut())
        self.assertEqual(response['error'], 'query_failed')
        self.assertNotIn('PRIVATE-NOTE', str(response))
        self.assertNotIn('0 项', str(response))

    def test_replay_after_timeout_checks_privacy_without_requery(self):
        self.connect()
        self.apply(sample())
        job = self.make_job(shortcut())
        self.client.request.side_effect = jobs.Unavailable('offline')
        record = self.worker._intake(job, jobs.SERVER)
        self.assertFalse(self.worker._handle(record, self.client, 'test', jobs.SERVER, 0))
        self.assertIn('同名值班', self.client.request.call_args.args[2].decode())
        self.settings(private=True)
        self.client.request.side_effect = lambda path, token, body: jobs.completion(body)
        with patch('desktop_calendar.remote_service.execute_interaction') as execute:
            closed = self.process(job)
            self.assertNotIn('同名值班', str(closed))
            self.assertIn('重新查询', closed['reply_text'])
            self.settings(private=False)
            self.assertEqual(self.process(job), closed)
            execute.assert_not_called()

    def test_queued_reply_cannot_outlive_privacy_cycle_or_profile_epoch(self):
        self.connect()
        self.apply(sample())
        for change in ('policy', 'epoch', 'capability'):
            job = self.make_job(shortcut())
            record = self.worker._intake(job, jobs.SERVER)
            with patch.object(self.worker, '_upload', return_value=False):
                self.worker._handle(record, self.client, 'test', jobs.SERVER, 0)
            stored = self.ledger.get(jobs.JOBS, record['id'], jobs.SERVER)
            self.assertIn('同名值班', stored['receipt'])
            if change == 'policy':
                self.settings(private=True)
                self.settings(private=False)
            elif change == 'epoch':
                stored['time_query_guard']['epoch'] = 'prior-synthetic-epoch'
                self.worker._save(jobs.SERVER, stored)
            else:
                self.worker._notification(0, VerifiedAccount(messages.ACCOUNT, '旧端', 1, ('quick_query',)))
            response = self.process(job)
            self.assertNotIn('同名值班', str(response))
            self.assertIn('重新查询', response['reply_text'])
