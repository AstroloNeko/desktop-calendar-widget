"""Only synthetic QQ jobs and the isolated time-owner repository are used here."""
from datetime import timedelta
import unittest
from unittest.mock import patch

from desktop_calendar.reminders.reminder_engine import normalize_config
import test_ir2_interaction as ir
import test_ir3_notice as n


def config(**changes):
    return ir.tool('propose_reminder_config', dict(changes=changes))


def handle(action, target, **options):
    return ir.tool('propose_reminder_action', dict(action=action, target=target, **options))


def receipt(row):
    return ir.wire(row)['business_receipt']


class ReminderPlanTests(n.NoticeFixture, unittest.TestCase):
    def preferences(self):
        return self.owner.executor(lambda:normalize_config(
            self.owner.repo.read_calendar_snapshot(scheduling=True)['config']))

    def before_due(self):
        self.now = n.DUE - timedelta(minutes=1)
        self.driver.tick()
        self.qq.send.assert_not_called()
        self.now = n.DUE

    def disable_qq(self):
        self.post('关闭 QQ 提醒', config(qq=False))
        self.post('确认')
        self.assertFalse(self.preferences()['qq'])

    def test_preferences_query_confirm_save_and_replay(self):
        self.setup_notices(auto=False)
        self.assertIn('默认提醒时间', ir.wire(self.post('查看提醒设置'))['reply_text'])
        before = self.preferences()
        rev = self.owner.desktop.settings_version
        preview = self.post('把默认提醒调到 08:15', config(time='08:15'))
        self.assertEqual(self.preferences(), before)
        self.assertFalse(receipt(preview)['config_diff']['requires_remote_authorization'])
        self.assertIn('08:15', ir.wire(preview)['reply_text'])
        done = self.post(context=ir.button(preview))
        self.assertEqual(receipt(done)['result_type'], 'config_update')
        self.assertTrue(receipt(done)['outcome']['goal_satisfied'])
        self.assertEqual(dict(before, time='08:15'), self.preferences())
        self.assertNotEqual(self.owner.desktop.settings_version, rev)
        self.assertEqual(self.state()['config_versions']['time'], 1)
        self.post(context=ir.button(preview), ok=False)
        self.post('撤销', ok=False)
        self.assertEqual(self.state()['config_versions']['time'], 1)

    def test_private_authorization_no_model_no_confirm_button(self):
        self.setup_notices(private=True)
        self.service.inference_enabled = lambda:False
        prompt = self.post('关闭隐私保护')
        reply = receipt(prompt)
        self.assertEqual(reply['pending_confirmation']['stage'], 'awaiting_remote_authorization')
        self.assertTrue(reply['config_diff']['requires_remote_authorization'])
        self.assertEqual([a['kind'] for a in reply['available_actions']], ['cancel'])
        self.post('确认', ok=False)
        self.post('授权确认并删除', ok=False)
        self.post('授权确认', context=ir.ref(prompt), ok=False)
        self.assertTrue(self.preferences()['private'])
        self.assertEqual(receipt(self.post('授权确认'))['result_type'], 'config_update')
        self.assertFalse(self.preferences()['private'])
        self.post('授权确认', ok=False)
        self.assertEqual(len(self.provider.messages), 0)
        self.assertNotIn('合成事项', prompt['receipt'])

    def test_remote_authorization_not_transferable(self):
        self.setup_notices(auto=False)
        self.disable_qq()
        prompt = self.post('打开QQ通知', config(qq=True))
        self.assertIn('授权确认', ir.wire(prompt)['reply_text'])
        self.post('确认', ok=False)
        self.post(context=ir.button(prompt, 'cancel'))
        self.post('授权确认', ok=False)
        self.assertFalse(self.preferences()['qq'])
        self.post('打开QQ通知', config(qq=True))
        self.now += timedelta(minutes=16)
        self.post('授权确认', ok=False)
        self.assertFalse(self.preferences()['qq'])
        self.post('打开QQ通知', config(qq=True))
        self.settings(time='07:17')
        self.post('授权确认', ok=False)
        self.assertFalse(self.preferences()['qq'])

    def test_remote_authorization_requires_current_channel_and_subscription(self):
        self.setup_notices(auto=False)
        self.disable_qq()
        self.post('打开 QQ 通知', config(qq=True))
        self.worker.proactive_enabled = False
        self.post('授权确认', ok=False)
        self.assertFalse(self.preferences()['qq'])

    def test_turning_on_privacy_updates_pending_queue_and_invalidates_old_actions(self):
        self.setup_notices()
        self.post('开启隐私保护')
        self.post('确认')
        self.assertTrue(self.qq.private)
        self.ask('view_items', ok=False)
        self.assertTrue(self.preferences()['private'])

    def test_settings_reply_loss_recovers_by_sqlite_proof(self):
        self.setup_notices(auto=False)
        self.post('修改简报时间', config(brief=dict(time='07:17')))
        original = self.owner._commit
        def lost(*args, **kwargs):
            original(*args, **kwargs)
            raise OSError('synthetic response lost')
        with patch.object(self.owner, '_commit', side_effect=lost) as commit:
            self.assertTrue(receipt(self.post('确认'))['outcome']['goal_satisfied'])
        self.assertEqual(commit.call_count, 1)
        self.assertEqual(self.preferences()['brief']['time'], '07:17')

    def test_query_index_snooze_and_cancel_preserves_event(self):
        self.setup_notices(2)
        original = self.values()
        row = self.post('/reminders', context=ir.read.shortcut('reminders', '2027-01-01'))
        shown = ir.wire(row)['reply_text']
        self.assertIn('合成事项0', shown)
        first = shown.split('1. ')[1].split('\n')[0]
        key = '0' if '合成事项0' in first else '1'
        self.post('将第 1 个提醒推迟十分钟', handle('snooze', dict(index=2), minutes=10), ok=False)
        preview = self.post('将第 1 个提醒推迟十分钟', handle('snooze', dict(index=1), minutes=10))
        self.assertIn('合成事项'+key, ir.wire(preview)['reply_text'])
        expected = self.now+timedelta(minutes=10)
        self.assertIsNone(self.owner.plans[key].base_key)
        self.assertEqual(receipt(self.post('确认'))['result_type'], 'reminder_action')
        self.assertEqual(self.owner.plans[key].instant, expected)
        title = '合成事项'+key
        self.post('取消'+title+'的稍后提醒', handle('cancel_snooze', dict(title=title)))
        self.post('确认')
        self.assertFalse(self.owner.plans.get(key) and self.owner.plans[key].base_key)
        self.assertEqual(self.values(), original)
        self.assertEqual(len(self.state()['runtime_actions']), 2)
        self.driver.tick()
        self.assertEqual(self.qq.send.call_count, 1)

    def test_acknowledge_does_not_complete_and_does_not_resend(self):
        self.setup_notices(auto=False)
        self.before_due()
        row = self.post('查今天的QQ提醒', ir.tool('query_reminders', dict(channel='qq')))
        self.assertIn('合成事项0', ir.wire(row)['reply_text'])
        original = self.value('0')
        self.post('处理合成事项0提醒', handle('acknowledge', dict(title='合成事项0')))
        self.post('确认')
        self.assertEqual(self.value('0'), original)
        self.assertEqual(len(self.state()['handled']), 1)
        self.driver.tick()
        self.qq.send.assert_not_called()

    def test_plan_change_and_delivery_change_invalidate_preview(self):
        self.setup_notices(auto=False)
        self.before_due()
        self.post('将合成事项0延后', handle('snooze', dict(title='合成事项0'), minutes=10))
        self.deliver()
        self.post('确认', ok=False)
        self.assertFalse(self.state().get('timeSnoozes'))
        self.post('忽略合成事项0提醒', handle('acknowledge', dict(title='合成事项0')))
        self.owner.apply({'0': None}, cursor=self.owner.request('subscribe', {})['cursor'],
                         operation='remove-in-another-window')
        self.post('确认', ok=False)
        self.assertFalse(self.state().get('handled'))

    def test_no_guessed_id_index_title_or_snooze_time(self):
        self.setup_notices()
        before = self.state()
        for target in [dict(key=self.notice.key), dict(index=1), dict(title='合成事项0'),
                       dict(context='last_notification')]:
            self.post('过会提醒我', handle('snooze', target, minutes=5), ok=False)
        for options in [{},dict(until='2026-12-31T03:00'),dict(minutes=10,until='2027-01-02T00:15')]:
            self.post('合成事项0稍后提醒', handle('snooze', dict(title='合成事项0'), **options), ok=False)
        self.assertEqual(self.state(), before)

    def test_reads_never_touch_delivery(self):
        self.setup_notices(auto=False)
        before = self.state()
        row = self.post('今天的晚报', ir.tool('query_brief',dict(slot='evening',date='2027-01-01')))
        self.assertEqual(receipt(row)['result_type'], 'brief')
        row = self.post('查看通知通道', ir.tool('query_reminder_config',dict(scope='channels')))
        self.assertIn('QQ', ir.wire(row)['reply_text'])
        row = self.post('查合成事项0在23:30的提醒',
                        ir.tool('query_reminders', dict(title='合成事项0',at='2027-01-01T23:30')))
        self.assertIn('合成事项0', ir.wire(row)['reply_text'])
        self.assertEqual(self.state(),before)
        self.qq.send.assert_not_called()

    def test_relative_block_identity_rule_preview_and_undo(self):
        self.setup_notices(auto=False)
        before = self.values()
        proposal = ir.create('演示', time='22:00', end_time='23:00',
                             reminder_rule=dict(mode='relative',minutes=35,anchor='start'))
        preview = self.post('28号晚十点演示，提前35分钟提醒',proposal)
        self.assertIn('21:25',ir.wire(preview)['reply_text'])
        self.assertIn('35 分钟',ir.wire(preview)['reply_text'])
        self.assertEqual(before,self.values())
        saved = self.post('确认')
        created, = [v for v in self.owner.records.values() if v.fields['title']=='演示']
        self.assertEqual(created.rule,dict(mode='zoned',minutes=35,anchor='block',
                         blockId=created.timing['blocks'][0]['blockId']))
        self.post(context=ir.button(saved,'undo'))
        self.assertEqual(before,self.values())

    def test_legacy_relative_conversion_replacement_and_disable(self):
        self.setup_notices(auto=False)
        old = self.value('old')
        review = self.post('Legacy在截止前一天上午七点提醒',
            ir.change('Legacy',reminder_rule=dict(mode='relative',days=1,time='07:00',anchor='deadline')))
        self.assertIn('旧事项',ir.wire(review)['reply_text'])
        self.post('确认')
        self.assertEqual(self.value('old').rule,dict(mode='zoned',anchor='deadline',days=1,
                         time='07:00',zone='Asia/Shanghai'))
        self.post('Legacy不提醒',ir.change('Legacy',reminder_rule=dict(mode='disabled')))
        self.post('确认')
        self.assertEqual(self.value('old').rule,dict(mode='off'))
        self.assertNotIn('old',self.owner.plans)
        self.assertNotEqual(old,self.value('old'))

    def test_absolute_rule_original_zone_and_default_snapshot(self):
        self.setup_notices(auto=False)
        rule = dict(mode='absolute',at='2027-01-02T12:30',zone='Asia/Tokyo')
        review = self.post('合成事项0固定东京时间提醒',ir.change('合成事项0',reminder_rule=rule))
        self.assertIn('11:30',ir.wire(review)['reply_text'])
        self.assertIn('Asia/Tokyo',ir.wire(review)['reply_text'])
        self.post('确认')
        self.assertEqual(self.value('0').rule['at']['local'],rule['at'])
        review = self.post('合成事项0使用当前默认',ir.change('合成事项0',reminder_rule=dict(mode='default')))
        self.assertIn('之后不随全局设置变化',ir.wire(review)['reply_text'])
        self.post('确认')
        self.assertEqual(self.value('0').rule['time'],self.preferences()['time'])

    def test_ambiguous_or_forged_rules_do_not_modify(self):
        self.setup_notices(auto=False)
        before = self.value('0')
        for request in [dict(mode='relative',anchor='deadline',minutes=10),
                        dict(mode='absolute',at='2027-03-14T02:10',zone='America/New_York'),
                        dict(mode='relative',anchor='start',blockId='forged',minutes=5),
                        dict(mode='relative',minutes=10,days=1), dict(mode='disabled',minutes=0)]:
            self.post('合成事项0设置提醒',ir.change('合成事项0',reminder_rule=request),ok=False)
        self.assertEqual(before,self.value('0'))
