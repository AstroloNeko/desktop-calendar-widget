"""Isolated time owner and queued notifications. No real Windows or QQ sends."""
from datetime import datetime, timezone
from threading import Condition
from unittest.mock import Mock, patch
from contextlib import closing
import unittest

import test_time_runtime as fixture
from desktop_calendar.reminders.qq_reminders import QQReminderBackend
from desktop_calendar.time_runtime import TimeRuntime
from desktop_storage_startup import StartupOptions

class QueuePrivacy(unittest.TestCase):
    setUp=fixture.RuntimeTests.setUp
    def test_binding_at_transport_handoff(self):
        from desktop_calendar.remote_service import RemoteWorker
        from desktop_calendar.reminders.notification_model import Notice
        from datetime import timedelta
        for change in ('disable', 'account', 'generation', 'capability', 'unchanged'):
            with self.subTest(change=change):
                worker = RemoteWorker(Mock(), Mock(), notification_factory=lambda *_:None)
                worker.config = ('https://example.invalid', 'fake', 'scope', 'qa')
                worker.account_verified = worker.proactive_enabled = True
                transport = Mock()
                transport.request.return_value = {}
                def factory(_):
                    if change == 'disable':
                        worker.configure({'remote_enabled':False})
                    elif change == 'account':
                        worker.config = (*worker.config[:3], 'other')
                    elif change == 'generation':
                        worker.generation += 1
                    elif change == 'capability':
                        worker.proactive_enabled = False
                    return transport
                qq = QQReminderBackend(lambda:worker, client_factory=factory)
                now = datetime.now()
                notice = Notice('a'*64, 'event', now, now+timedelta(hours=1), ({'title':'synthetic'},))
                qq.thread = Mock()
                qq.send(notice, qq.binding(), False)
                qq.jobs.put(None)
                qq.run()
                status = qq.events.get_nowait()[2]
                if change == 'unchanged':
                    transport.request.assert_called_once()
                    self.assertIn(b'synthetic', transport.request.call_args.args[2])
                    self.assertEqual(status, 'unknown')
                else:
                    transport.request.assert_not_called()
                    self.assertEqual(status, 'cancelled')

    def test_policy_at_dispatch(self):
        self.check_policy(False)

    def test_lost_commit_ack_does_not_release_old_payload(self):
        self.check_policy(True)

    def check_policy(self, lost_ack):
        manager = StartupOptions(self.root).manager()
        with manager.lease():
            store = fixture.Store(self.root/manager._read()["database"])
            with closing(store.repository):
                store.repository.write_reminder_preference("native_reminders",dict(
                    enabled=True, private=False, brief=dict(enabled=True, windows=True, qq=True, send_empty=True)))
        now=datetime(2027,1,1,0,tzinfo=timezone.utc)
        worker=Mock(condition=Condition(), generation=1, proactive_enabled=True, proactive_actions=(),
                    config=("https://example.invalid","fake","scope","test"),brief_context_version=2)
        worker._current.return_value=True
        transport=Mock()
        transport.request.return_value={}
        qq=QQReminderBackend(lambda:worker,client_factory=lambda _:transport)
        qq.thread=Mock() # hold a queued job until after save
        native=Mock()
        with TimeRuntime.open(StartupOptions(self.root),lambda _:True, zone="Asia/Shanghai",
                              notify=self.changes.append,brief_backend=native,brief_qq=qq) as owner:
            owner.reminder_tick(now)
            notice, binding, private, payload=qq.jobs.get_nowait()
            self.assertFalse(private)
            self.assertIn(b"Legacy",payload)
            tag = native.send.call_args.args[0].tag
            params = dict(version=owner.request("settingsState",{})["version"], payload='{"private":true}')
            if lost_ack:
                save = owner.repo.save_settings
                def lose(*args, **kwargs):
                    save(*args, **kwargs)
                    raise OSError("lost ack")
                with patch.object(owner.repo, "save_settings", side_effect=lose) as attempt:
                    with self.assertRaisesRegex(OSError, "lost ack"):
                        owner.request("saveReminders", params)
                    attempt.assert_called_once()
            else:
                owner.request("saveReminders", params)
            self.assertTrue(owner.request("settingsState", {})["reminders"]["private"])
            with patch("desktop_calendar.reminders.qq_reminders.datetime",wraps=datetime) as clock:
                clock.now.return_value=now
                status, _ = qq.submit(notice,binding,payload,private=private)
                self.assertEqual(status, "cancelled")
                self.assertTrue(qq.private)
                self.assertIn((notice.key, notice.attempt), qq.cancelled)
                native.remove.assert_called_once_with(tag)
                transport.request.assert_not_called()
                # Only a proven cancellation may replace the queued notice.
                self.assertTrue(owner.executor(lambda: owner.briefs.delivery.acknowledge(
                    notice.key, "qq", notice.attempt, "cancelled", now.replace(tzinfo=None))))
                owner.reminder_tick(now)
                replacement, _, redacted, encoded = qq.jobs.get_nowait()
                self.assertTrue(redacted)
                self.assertEqual(replacement.key, notice.key)
                self.assertNotIn(b"Legacy", encoded)
                self.assertEqual(replacement.attempt, notice.attempt + 1)
                # Simulate a privacy switch while preparing the transport.
                qq.cancelled.clear()
                qq.set_privacy(False)
                def create_client(_):
                    qq.set_privacy(True)
                    return transport
                qq.client_factory = create_client
                self.assertEqual(qq.submit(notice,binding,payload,private=False)[0], "cancelled")
                transport.request.assert_not_called()
