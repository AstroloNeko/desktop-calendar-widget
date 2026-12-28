"""IR-1 reminder lookups use current plans and proofs, never a second scheduler."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import test_remote_service as jobs
import test_time_delivery as delivery
import test_time_runtime as fixture
from desktop_calendar.reminders.notification_model import batch_identity
from desktop_calendar.reminders.qq_reminders import DeliveryDetail, VerifiedBinding
from desktop_calendar.reminders.reminder_engine import CATCHUP, RETRY, normalize_config
from desktop_calendar.reminders.time_plans import Trigger
from desktop_calendar.reminders.time_query import reminder_query
from desktop_calendar.time_contract import _zone
from test_ir1_time_queries import QueryFixture, shortcut


DAY = '2027-01-01'


class WorkerReminders(QueryFixture, unittest.TestCase):
    def channels(self):
        self.qq = delivery.DeliveryTests.event_channels(self)
        self.connect()
        self.qq.binding.return_value = VerifiedBinding(self.worker, 0, *self.worker.config[:2], self.worker.config[3])
        self.apply({'task':fixture.alarm()})
        self.driver = delivery.DeliveryTests.channel(self, self.qq)
        # Use the real queues and receipts with a controlled clock and no background ticks.
        self.driver._run = lambda:None
        self.enterContext(self.driver.running(self.owner))
        self.now -= timedelta(minutes=1)
        self.driver.tick()

    def query(self, kind='all', name=None, *, start=DAY, end=DAY):
        channel = dict(channel=name) if name else {}
        context = shortcut('reminders', start, end, filter=kind, **channel)
        date = start if start == end else start+'..'+end
        return self.ask(context, f"/reminders {date} {kind} {name or ''}")

    def settle(self, local, cloud):
        self.now += timedelta(minutes=1)
        self.driver.tick()
        notice = self.qq.send.call_args.args[0]
        self.assertEqual(notice.key, self.owner.plans['task'].key)
        self.qq.events.put((notice.key, 1, cloud, DeliveryDetail('offline', retryable=True)))
        delivery.DeliveryTests.receipt(self, self.driver, notice, local)
        return notice

    def test_failure_and_retry_are_channel_specific_and_observational(self):
        self.channels()
        notice = self.settle('submitted', 'failed')
        before = self.snapshot()
        desktop = self.owner.request('reminderStatus', dict(page='0'))
        task = next(r for r in desktop['rows'] if r['plan'] == notice.key)
        self.assertEqual((task['windows'], task['qq']), ('已提交', '发送失败'))
        self.assertNotIn('draft', self.query('failed', 'windows'))
        text = self.query('failed', 'qq')
        self.assertIn('QQ 发送失败', text)
        self.assertIn('draft', text)
        self.assertNotIn('Windows ', text)
        self.assertIn('预计重试 2027-01-01 23:32', self.query('next', 'qq'))
        self.assertNotIn('draft', self.query('next', 'windows'))
        self.assertIn('draft', self.query('attention', 'qq'))
        self.assertIn('Windows 已提交 · QQ 发送失败', self.query())
        self.assertNotIn('draft', self.query('unknown'))
        self.assertEqual(before, self.snapshot())
        self.qq.send.assert_called_once()
        self.assertEqual(sum(c.args[0].key==notice.key for c in self.driver.windows.send.call_args_list), 1)

    def test_other_direction_and_no_retry_after_unknown(self):
        self.channels()
        self.settle('failed', 'unknown')
        before = self.snapshot()
        self.assertIn('draft', self.query('failed', 'windows'))
        self.assertIn('预计重试 2027-01-01 23:32', self.query('next', 'windows'))
        self.assertIn('QQ 结果不确定', self.query('unknown', 'qq'))
        self.assertNotIn('draft', self.query('unknown', 'windows'))
        self.assertNotIn('draft', self.query('failed', 'qq'))
        self.assertNotIn('draft', self.query('next', 'qq'))
        self.assertEqual(before, self.snapshot())

    def test_next_and_unavailable_route(self):
        self.channels()
        self.assertIn('23:30', self.query('next', 'qq'))
        self.assertIn('23:30', self.query('next', 'windows'))
        self.qq.proactive_capability.return_value = False
        offline = self.query('next', 'qq')
        self.assertIn('投递暂不可用', offline)
        self.assertNotIn('draft', offline)
        self.assertIn('draft', self.query('next'))
        self.assertIn('匹配 0 项', self.query('all', start='2027-01-08', end='2027-01-08'))
        self.assertFalse(self.qq.send.called)

    def test_snooze_follows_plan_not_old_instance(self):
        self.channels()
        self.settle('submitted', 'sent')
        actions = self.driver.windows.send.call_args.args[-1]
        self.driver.windows.events.put(('native', (1, actions[0][1])))
        self.driver.tick()
        before = self.snapshot()
        text = self.query('snoozed', 'windows')
        self.assertIn('稍后提醒', text)
        self.assertIn('23:40', text)
        self.assertNotIn('23:30', text)
        self.assertIn('23:40', self.query('next', 'qq'))
        self.assertIn('历史记录', self.query('all', 'qq'))
        self.assertEqual(before, self.snapshot())

    def test_config_off_is_not_empty_or_a_delivery_promise(self):
        self.channels()
        self.settle('submitted', 'failed')
        self.settings(enabled=False)
        before = self.snapshot()
        reply = self.query('next', 'windows')
        self.assertIn('提醒已关闭', reply)
        self.assertIn('匹配 0 项', reply)
        history = self.query('failed', 'qq')
        self.assertIn('历史记录', history)
        self.assertNotIn('预计重试', history)
        self.assertIn('QQ 发送失败', history)
        self.assertEqual(before, self.snapshot())

    def test_privacy_and_verified_channel_scope(self):
        self.channels()
        self.settle('submitted', 'failed')
        self.assertIn('draft', self.query('failed', 'qq'))
        first = self.qq.binding.return_value
        self.qq.binding.return_value = VerifiedBinding(None, 1, jobs.URL, 'other', 'other')
        result = self.query('failed', 'qq')
        self.assertNotIn('draft', result)
        self.assertIn('无法核实', result)
        self.qq.binding.return_value = first
        self.settings(private=True)
        text = self.query('failed', 'qq')
        self.assertIn('匹配 1 项', text)
        for detail in ('draft', DAY, '23:30', '失败', 'Asia/', 'offline'):
            self.assertNotIn(detail, self.client.request.call_args.args[2].decode())

    def test_range_absolute_and_relative_offsets(self):
        self.connect('America/Los_Angeles', submit=Mock())
        self.apply({'task':fixture.alarm()})
        queried = self.ask(shortcut('reminders', '2026-12-28','2027-01-03', channel='windows'),
                           '/reminders week all windows')
        self.assertIn('2026-12-21 至 2026-12-27', queried)
        self.assertNotIn('draft', queried)
        fixed = self.query('all', 'windows', start='2026-12-28', end='2027-01-03')
        self.assertIn('draft', fixed)
        self.assertIn('2027-01-01 07:30-08:00', fixed)
        self.reject(shortcut('reminders', DAY), '/reminders 2027-01-02')
        self.reject(shortcut('reminders', DAY, channel='qq'), '/reminders 2027-01-01 windows')
        self.reject(shortcut('reminders', DAY, filter='next'), '/reminders 2027-01-01 unknown')
        self.owner.submit.assert_not_called()

    def test_incomplete_evidence_and_read_error_are_not_empty_results(self):
        self.connect()
        self.owner.executor(lambda: self.owner.review.add('old'))
        partial = self.query('missed')
        self.assertIn('无法核实', partial)
        with patch('desktop_calendar.reminders.time_query.plan_rows', side_effect=ValueError('PRIVATE-NOTE')):
            problem = self.reject(shortcut('reminders', DAY), '/reminders 2027-01-01')
        self.assertEqual(problem['error'], 'query_failed')
        self.assertNotIn('PRIVATE-NOTE', str(problem))
        self.assertNotIn('匹配 0 项', str(problem))


class ReminderEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026,12,28,12,tzinfo=timezone.utc)
        self.ledger = dict(deliveries={}, batches={}, handled={})
        self.config = normalize_config(dict(enabled=True, windows=True, qq=True))
        self.queue = Mock(inflight=set())
        self.queue.binding.return_value = SimpleNamespace(scope='synthetic')
        self.queue.qq.proactive_capability.return_value = True
        self.owner = SimpleNamespace(
            plans={}, records={}, zone=_zone('Asia/Shanghai'), zone_id='Asia/Shanghai', review=set(),
            submit=Mock(), briefs=SimpleNamespace(delivery=self.queue),
            snapshot=dict(ledger=self.ledger, config=self.config, notified=set()))

    def add(self, name, when, status=None, **values):
        key = 'k-'+name
        self.owner.records[name] = SimpleNamespace(fields=dict(title=name))
        self.owner.plans[name] = Trigger(name,key,when,'block')
        if status:
            self.ledger['deliveries'][key] = dict(status=status, attempts=1, at=when.isoformat()) | values
        return key

    def names(self, kind, channel='windows'):
        result = reminder_query(self.owner, self.config, self.now.date()-timedelta(days=3),
                                self.now.date()+timedelta(days=3), kind, channel, self.now)
        return {row.title for row in result.rows}

    def test_missed_needs_evidence_and_attention_excludes_handled(self):
        then = self.now - CATCHUP
        self.add('expired', then, 'expired')
        self.add('failed', then, 'failed')
        self.add('uncertain', then, 'unknown')
        self.add('accepted', then, 'accepted')
        self.add('absent', then)
        self.add('due', self.now)
        key = self.add('handled', self.now, 'failed')
        self.ledger['handled'][key] = self.now.isoformat()
        self.assertEqual(self.names('missed'), {'expired','failed'})
        self.assertEqual(self.names('unknown'), {'uncertain'})
        self.assertEqual(self.names('attention'), {'expired','failed','uncertain','due'})
        self.assertEqual(self.names('failed'), {'handled','failed'})
        self.assertFalse(self.names('next'))

    def test_future_only_with_eligible_channel_and_real_retry_budget(self):
        self.add('cutover',self.now+timedelta(seconds=30))
        self.ledger['config_cutovers'] = {'event.windows':(self.now+timedelta(minutes=1)).isoformat()}
        self.add('next', self.now+timedelta(minutes=3))
        self.add('later', self.now+timedelta(minutes=4))
        self.assertEqual(self.names('next'), {'next'})
        self.ledger.pop('config_cutovers')
        self.owner.plans.pop('cutover')
        self.add('failed', self.now, 'failed')
        self.assertEqual(self.names('next'), {'failed'})
        for changes in (dict(attempts=3),dict(retryable=False),dict(retry_at=(self.now+CATCHUP).isoformat())):
            self.add('failed',self.now,'failed',**changes)
            self.assertEqual(self.names('next'), {'next'})
        self.now += RETRY
        self.assertNotIn('failed',self.names('next'))

    def test_batch_does_not_invent_members_and_uses_planned_time(self):
        when = self.now - CATCHUP
        pairs = [[name, self.add(name,when)] for name in ('left','right')]
        identifier = batch_identity('event',pairs)
        self.ledger['batches'][identifier] = dict(
            kind='event', members=pairs, scope='synthetic', timeQQ=True,
            planned_at={k:when.isoformat() for _,k in pairs},
            channels=dict(qq=dict(status='expired',attempts=1,members=pairs[:1])))
        self.assertEqual(self.names('missed','qq'), {'left'})
        self.ledger['batches'][identifier]['planned_at'] = {}
        self.assertFalse(self.names('missed','qq'))

    def test_filters_before_pagination(self):
        for index in range(60):
            self.add(str(index), self.now+timedelta(minutes=index), 'unknown' if index==58 else None)
        self.assertEqual(self.names('unknown'), {'58'})
        self.assertEqual(len(self.names('all')), 60)
