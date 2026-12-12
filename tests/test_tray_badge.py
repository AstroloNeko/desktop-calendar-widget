import unittest

from desktop_calendar.remote_presentation import RemoteTrayConfig
from desktop_calendar.remote_service import RemoteCompletion, RemoteStatus
import test_remote_service as fixture


class TrayBadgePresentationTests(unittest.TestCase):
    def test_connection_colors_and_processing_preserves_badge(self):
        configured = RemoteTrayConfig(True, True, True, True, True)
        for connection, color in (
                ('live', 'green'), ('verifying', 'yellow'), ('connecting', 'yellow'), ('reconnecting', 'yellow'),
                ('backup', 'yellow'), ('invalid', 'red'), ('mismatch', 'red'), ('unavailable', 'red'), ('disabled', 'gray')):
            with self.subTest(connection=connection):
                status = configured.tray_status(RemoteStatus(connection))
                self.assertEqual(status[0], color)
                self.assertEqual(configured.tray_status(RemoteStatus(connection, processing_id='in-flight')), status)
        self.assertEqual(configured.tray_status(RemoteStatus('live', request_failed=True))[0], 'red')
        self.assertIn('绑定账号不符，请重新绑定', configured.tray_status(RemoteStatus('mismatch'))[1])
        self.assertTrue(configured.tray_status(RemoteStatus('live'))[1].startswith('远程服务：'))

    def test_model_configuration_and_saved_binding_precedence(self):
        for config, color in (
                (RemoteTrayConfig(), None),
                (RemoteTrayConfig(configured=True), 'gray'),
                (RemoteTrayConfig(True, True, True, False, True), 'red'),
                (RemoteTrayConfig(True, True, True, True, False), 'red')):
            self.assertEqual(config.tray_status(RemoteStatus('live'))[0], color)
        configured = RemoteTrayConfig(True, True, True, True, True)
        status = RemoteStatus('live', completion=RemoteCompletion(1795500000, '处理失败', True))
        badge, tooltip = configured.tray_status(status)
        self.assertEqual(badge, 'red')
        self.assertIn('最近一次模型请求失败', tooltip)
        self.assertIn('最近处理', tooltip)

    def test_successful_check_adds_tooltip_time_without_changing_color_or_completion(self):
        configured = RemoteTrayConfig(True, True, True, True, True)
        completion = RemoteCompletion(1795500000, '已创建 1 项', False)
        badge, tooltip = configured.tray_status(RemoteStatus(
            'live', completion=completion, last_checked_at=1795500010, check_result='empty'))
        self.assertEqual(badge, 'green')
        self.assertIn('最近成功检查', tooltip)
        self.assertIn('已创建 1 项', tooltip)


class TrayHistorySettingTests(unittest.TestCase):
    setUp = fixture.RemoteServiceTests.setUp
    worker_for_steps = fixture.RemoteServiceTests.worker_for_steps

    def test_previous_binding_leaves_sticky_config_flag_after_clear(self):
        config = self.configuration.load()
        self.assertFalse(config['remote_was_configured'])
        self.configuration.save({**config, **fixture.CONFIG})
        self.runtime.clear_remote_binding()
        saved = self.configuration.load()
        self.assertEqual(saved['remote_url'], '')
        self.assertTrue(saved['remote_was_configured'])
        self.assertEqual(self.runtime.remote_tray_status()[0], 'gray')
