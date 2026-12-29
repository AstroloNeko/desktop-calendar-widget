"""End-to-end time reminder actions, with isolated files and no transport or UI."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from queue import Queue
import unittest
from unittest.mock import Mock, patch

from desktop_calendar.reminders.qq_reminders import QQReminderBackend, DeliveryDetail, notice_payload
from desktop_calendar.reminders.time_delivery import TimeDelivery
from desktop_calendar.remote_notifications import VerifiedAccount
from desktop_calendar.remote_service import RemoteWorker
import test_ir2_interaction as ir
import test_time_delivery as delivery

ACTIONS = ('acknowledge', 'view_items', 'snooze_10m', 'view_today', 'view_week', 'view_ddl')
DUE = datetime(2027, 1, 1, 15, 30, tzinfo=timezone.utc)


def timed(key, deadline=False):
    day = '2027-01-01'
    item = ir.read.event(key, '合成事项' + key,
        anchor=dict(kind='point', at=ir.read._moment(day + 'T23:30')),
        deadline=dict(mode='fixed', date=day, time='23:30', zone='Asia/Shanghai') if deadline else None)
    return replace(item, rule=dict(mode='zoned', anchor='deadline' if deadline else 'start', minutes=0))


def interaction(notice, action=None):
    base = dict(schema_version=2, channel='qq', notification_id=notice.key, attempt=notice.attempt)
    if action:
        return dict(base, kind='proactive_action', action=action, target=notice.key)
    return dict(base, kind='proactive_reference', notification_type=notice.kind)


class NoticeFixture(ir.InteractionFixture):
    def setup_notices(self, count=1, *, windows=False, private=False, deadline=False, auto=True):
        delivery.DeliveryTests.event_channels(self, windows)
        self.start()
        self.now = DUE
        if private:
            self.settings(private=True)
        self.upgrade()
        self.apply({str(n): timed(str(n), deadline) for n in range(count)})
        self.attach_delivery()
        if auto:
            self.deliver()

    def upgrade(self):
        config = self.worker.config
        self.worker.stop()
        self.worker = RemoteWorker(self.service, self.ledger, time_reminders=True)
        self.worker.config = config
        self.profile = VerifiedAccount(config[3], '离线', 2, ir.CAPABILITIES, True, ACTIONS, 2)
        self.worker._notification(0, self.profile)
        self.addCleanup(self.worker.stop)
        self.assertEqual(self.worker.interaction_capabilities, ir.CAPABILITIES)

    def attach_delivery(self):
        self.qq = QQReminderBackend(lambda: self.worker, client_factory=Mock(side_effect=AssertionError))
        self.qq.send = Mock()
        self.windows = Mock(events=Queue())
        self.driver = TimeDelivery(self.windows, clock=lambda: self.now, qq=self.qq)
        self.driver._run = lambda: None  # The test drives the owner clock explicitly.
        self.enterContext(self.driver.running(self.owner))

    def deliver(self, status='sent', reason=''):
        self.driver.tick()
        self.notice, self.binding, private = self.qq.send.call_args.args
        self.payload = notice_payload(self.notice, self.binding, private)
        self.buttons = [a['action'] for a in self.payload['actions']]
        if status:
            self.qq.events.put((self.notice.key, self.notice.attempt, status, reason))
            self.driver.tick()

    def state(self):
        return self.owner.executor(lambda: self.owner.repo.read_calendar_snapshot(scheduling=True)['ledger'])

    def ask(self, action=None, text='', *, ok=True, **changes):
        ctx = dict(interaction(self.notice, action), **changes)
        return ir.wire(self.post(text, context=ctx, ok=ok))['reply_text']


class NoticeTests(NoticeFixture, unittest.TestCase):
    def test_renewed_session_does_not_reactivate_old_notification(self):
        self.setup_notices()
        before = self.state()
        self.worker._notification(0, replace(self.profile, proactive_actions=('view_today',)))
        self.upgrade()
        self.ask('snooze_10m', ok=False)
        self.ask(text='稍后提醒 20 分钟', ok=False)
        self.assertEqual(self.state(), before)

    def test_qq_only_snooze_once_and_due_again(self):
        self.setup_notices()
        self.assertEqual(self.buttons, ['acknowledge', 'view_items', 'snooze_10m'])
        before = self.state()
        self.assertIn('合成事项0', self.ask('view_items'))
        self.assertEqual(before, self.state())
        self.assertIn('已将 1 项', self.ask('snooze_10m'))
        plan = self.owner.plans['0']
        self.assertEqual(plan.instant, self.now + timedelta(minutes=10))
        self.assertEqual(plan.base_key, self.notice.key)
        state = self.state()
        self.ask('snooze_10m', ok=False)
        self.ask(text='30分钟后提醒', ok=False)
        self.assertEqual(state, self.state())
        self.assertFalse(state.get('deliveries'))
        self.assertEqual(len(state['runtime_actions']), 1)
        self.now = plan.instant
        self.deliver()
        self.assertEqual(self.notice.key, plan.key)
        self.assertEqual(self.qq.send.call_count, 2)
        self.assertIn('已处理 1 项', self.ask('acknowledge'))
        self.assertFalse(self.value('0').fields['done'])
        self.assertEqual(self.provider.messages, [])

    def test_ddl_both_channels_one_receipt_each(self):
        self.setup_notices(windows=True, deadline=True)
        self.assertEqual(self.notice.kind, 'ddl')
        self.windows.events.put(('notice_delivery', (self.notice.key, 1, 'submitted', '')))
        self.driver.tick()
        state = self.state()
        self.assertEqual(state['deliveries'][self.notice.key]['status'], 'accepted')
        self.ask(text='推迟半小时')
        after = self.state()
        self.assertEqual(self.owner.plans['0'].instant, self.now + timedelta(minutes=30))
        for field in ('batches', 'deliveries'):
            self.assertEqual(after[field], state[field])
        self.assertEqual(self.windows.send.call_count, 1)
        self.assertEqual(self.qq.send.call_count, 1)

    def test_aggregate_identity_per_row_order_and_timeout(self):
        self.setup_notices(3)
        keys = [i['title'][-1] for i in self.payload['items']]
        self.ask(text='10分钟后提醒', ok=False)
        self.ask(text='第1个全部延后10分钟', ok=False)
        self.ask(text='第2个0分钟后提醒', ok=False)
        self.ask(text='第2个1441分钟后提醒', ok=False)
        prev = self.value(keys[0])
        self.owner.apply({keys[0]: replace(prev, fields=dict(prev.fields, title='刚修改'))},
                         cursor=self.owner.request('subscribe', {})['cursor'], operation='local-edit')
        self.ask(text='第1项推迟30分钟', ok=False)
        body = self.ask('view_items')
        self.assertNotIn('刚修改', body)
        self.assertIn('2. 合成事项' + keys[1], body)
        self.ask(text='第 2 个 延后 1440 分钟')
        self.assertEqual(self.owner.plans[keys[1]].instant, self.now + timedelta(days=1))
        self.assertIn('已处理 1 项', self.ask(text='全部知道了'))
        self.assertEqual(len(self.state()['handled']), 1)
        self.assertIn(self.owner.plans[keys[2]].key, self.state()['handled'])
        self.now += timedelta(hours=3)
        self.ask('view_items', ok=False)

    def test_hidden_member_never_snoozed(self):
        self.setup_notices(25)
        self.ask('snooze_10m', ok=False)
        self.ask(text='全部延后30分钟', ok=False)
        self.ask(text='第21项延后10分钟', ok=False)
        self.ask(text='第二十个延后1分钟')
        self.assertEqual(len(self.state()['timeSnoozes']), 1)
        self.assertIn('已处理 24 项', self.ask('acknowledge'))

    def test_private_ack_only(self):
        self.setup_notices(private=True)
        self.assertEqual(self.buttons, ['acknowledge'])
        self.assertNotIn('合成事项', str(self.payload))
        self.ask('view_items', ok=False)
        self.ask(text='第1项知道了', ok=False)
        self.ask('snooze_10m', ok=False)
        self.assertNotIn('合成事项', self.ask('acknowledge'))
        self.assertIn(self.notice.key, self.state()['handled'])

    def test_expiry_binding_change_policy_change_or_attempt_mismatch(self):
        self.setup_notices()
        self.ask('acknowledge', attempt=2, ok=False)
        self.ask(text='知道了', notification_type='ddl', ok=False)
        with patch.object(self.qq, 'binding', return_value=replace(self.binding, token='other')):
            self.ask('acknowledge', ok=False)
        self.settings(private=True)
        self.ask('view_items', ok=False)
        # Simulate the user explicitly re-authorizing the old visibility at the
        # desktop boundary. The two policy transitions must invalidate the grant.
        self.assertEqual(self.owner.briefs.delivery.qq_status()[0], 'available')
        self.owner.executor(lambda: self.owner._commit(
            'save_settings', 'authorize-at-desktop', self.owner._cursor(), 'reminders',
            {'private': False}, route='verified'))
        self.ask('snooze_10m', ok=False)
        self.assertFalse(self.state().get('runtime_actions'))

    def test_unknown_delivery_never_authorizes(self):
        self.setup_notices(auto=False)
        self.deliver('unknown')
        self.ask('acknowledge', ok=False)
        self.ask(text='推迟半小时', ok=False)
        self.assertFalse(self.state().get('runtime_actions'))

    def test_retried_delivery_only_latest_success_qualifies(self):
        self.setup_notices(auto=False)
        self.deliver('failed', DeliveryDetail('offline', retryable=True))
        self.now += timedelta(minutes=3)
        self.deliver()
        self.assertEqual(self.notice.attempt, 2)
        self.ask('acknowledge', attempt=1, ok=False)
        self.ask('acknowledge')

    def test_receipt_lost_after_commit_never_repeats(self):
        self.setup_notices()
        write = self.owner.repo.change_instances

        def lost(*args, **kwargs):
            write(*args, **kwargs)
            raise OSError('simulated return lost')

        with patch.object(self.owner.repo, 'change_instances', side_effect=lost) as method:
            self.ask('snooze_10m')
            self.assertEqual(method.call_count, 1)
        self.assertEqual(len(self.state()['runtime_actions']), 1)
        self.assertEqual(self.owner.plans['0'].instant, self.now + timedelta(minutes=10))
