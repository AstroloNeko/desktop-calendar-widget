"""No notification DLL, remote account, desktop or live HTTP transport."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import io
import json
from queue import Queue
import unittest
from unittest.mock import Mock, patch
from desktop_calendar.storage.calendar_storage_lifecycle import LifecycleError

import test_time_runtime as fixture
from test_time_desktop_owner import product_backend
from desktop_calendar.reminders.qq_reminders import VerifiedBinding
from desktop_calendar.reminders.time_delivery import TimeDelivery
from desktop_calendar.time_runtime import TimeRuntime
from desktop_storage_startup import StartupOptions


class DeliveryTests(unittest.TestCase):
    setUp = fixture.RuntimeTests.setUp
    add = fixture.RuntimeTests.add

    def open(self):
        return TimeRuntime.open(StartupOptions(self.root), lambda _:True,
                                zone="Asia/Shanghai", notify=self.changes.append)

    def channel(self, qq=None):
        windows = Mock(events=Queue())
        return TimeDelivery(windows, clock=lambda:self.now, qq=qq)

    def receipt(self, driver, notice, status, attempt=None):
        driver.windows.events.put(("notice_delivery", (notice.key, attempt or notice.attempt, status, "")))
        driver.tick()

    def test_receipts_only_settle_matching_attempt(self):
        driver = self.channel()
        with self.open() as owner:
            cursor = self.add(owner)
            with driver.running(owner):
                driver.tick()
                notices = lambda:[c.args[0] for c in driver.windows.send.call_args_list if c.args[0].event_id=="task"]
                first, = notices()
                state = lambda:owner.snapshot["ledger"]["deliveries"][first.key]
                self.receipt(driver, first, "submitted", 2)
                self.assertEqual(state()["status"], "unknown")
                self.receipt(driver, first, "failed")
                self.assertEqual(state()["status"], "failed")
                self.now += timedelta(minutes=3)
                driver.tick()
                _, second = notices()
                self.assertEqual(second.attempt, 2)
                self.receipt(driver, first, "failed")
                self.receipt(driver, second, "submitted")
                self.assertEqual(state()["windowsRetries"][-1]["status"], "accepted")
                self.assertEqual(owner.request("health", {})["cursor"], cursor)
        driver.windows.close.assert_called_once()
        other = self.channel()
        with self.open() as owner, other.running(owner):
            driver = other
            driver.tick()
            self.assertEqual(notices(), [])

    def test_pending_event_redacted_on_settings_change(self):
        driver = self.channel()
        with self.open() as owner:
            self.add(owner)
            with driver.running(owner):
                driver.tick()
                notice, = [c.args[0] for c in driver.windows.send.call_args_list if c.args[0].event_id=="task"]
                prefs = owner.request("settingsState", {})
                owner.request("saveReminders", dict(version=prefs["version"], payload='{"private":true}'))
                driver.windows.remove.assert_any_call(notice.tag)
                self.receipt(driver, notice, "cancelled")
                self.assertEqual(owner.snapshot["ledger"]["deliveries"][notice.key]["status"], "unknown")
                self.assertEqual(sum(c.args[0].key == notice.key for c in driver.windows.send.call_args_list), 1)

    def test_shutdown_collects_returned_receipt_without_new_dispatch(self):
        driver = self.channel()
        with self.open() as owner:
            self.add(owner)
            with driver.running(owner):
                driver.tick()
                notice, = [c.args[0] for c in driver.windows.send.call_args_list if c.args[0].event_id=="task"]
                def close_with_backlog():
                    for _ in range(35):
                        driver.windows.events.put(("status", "test"))
                    driver.windows.events.put(("notice_delivery", (notice.key, notice.attempt, "submitted", "")))
                driver.windows.close.side_effect = close_with_backlog
        with self.open() as owner:
            self.assertEqual(owner.snapshot["ledger"]["deliveries"][notice.key]["status"], "accepted")

    def test_remote_reads_same_snapshot_and_policy(self):
        from types import SimpleNamespace
        from desktop_calendar.remote_interaction import execute_interaction, ChatError
        with self.open() as owner:
            cursor = self.add(owner)
            def query(command, **values):
                job = dict(kind="quick_query", schema_version=2, command=command, **values)
                record = dict(session_id="synthetic", request_id="read", interaction=job)
                return execute_interaction(SimpleNamespace(gateway=owner), None, None, record, self.now)
            day = "2027-01-01"
            today = dict(start=day, end=day, ddl_only=False)
            self.assertIn("draft", str(query("today", **today)))
            self.assertIn("draft", str(query("brief", scope="agenda", date=day)))
            with self.assertRaises(ChatError):
                query("week", **today)
            self.assertEqual(owner.request("health", {})["cursor"], cursor)
            owner.request("saveReminders", dict(version=owner.request("settingsState", {})["version"],
                                                 payload='{"private":true}'))
            private = query("today", **today)
            self.assertEqual(private["candidates"], [])
            self.assertNotIn("draft", str(private))
            self.assertNotIn("draft", str(query("brief", scope="agenda", date=day)))

    def test_remote_worker_receipt_is_read_only_and_never_calls_provider(self):
        from desktop_calendar.assistant.calendar_chat_service import CalendarChatService
        from desktop_calendar.assistant.calendar_chat_sessions import ChatJournal
        import test_remote_interaction as remote
        import test_remote_service as jobs
        self.ledger = ChatJournal(self.root.parent/"remote.sqlite3", fixture.EphemeralProtection())
        self.client = Mock()
        self.client.request.side_effect = lambda path, token, body: jobs.completion(body)
        self.provider = Mock()
        with self.open() as owner:
            cursor = self.add(owner)
            self.service = CalendarChatService(owner, ChatJournal(
                self.root.parent/"sessions.sqlite3", fixture.EphemeralProtection()), self.provider)
            self.worker = jobs.RemoteServiceTests.worker_for_steps(self)
            remote.RemoteInteractionTests.enable(self)
            query = remote.RemoteInteractionTests.quick_query(self, start="2027-01-01", end="2027-01-01")
            def run(identifier, context):
                message = remote.RemoteInteractionTests.native(self, identifier, text="synthetic", context=context)
                record = jobs.RemoteServiceTests.process(self, message)
                self.assertEqual(record["state"], "submitted")
                return record["receipt"]
            result = run("today-one", query)
            self.assertIn("draft", result)
            self.assertNotIn("reference_until", result)
            # A repeated claim uploads the immutable receipt again but must not
            # run the underlying query a second time.
            with patch("desktop_calendar.remote_service.execute_interaction") as execute:
                self.assertEqual(run("today-one", query), result)
                execute.assert_not_called()
            self.assertEqual(self.client.request.call_count, 2)
            self.assertEqual(*self.client.request.call_args_list)
            self.assertNotIn("draft", run("text-one", None))
            self.assertNotIn("draft", run("week-one", dict(query,command="week")))
            self.assertFalse(self.provider.mock_calls)
            self.assertEqual(owner.request("health", {})["cursor"], cursor)

    def test_uncertain_send_not_reissued_after_restart(self):
        driver = self.channel()
        with self.open() as owner:
            self.add(owner)
            with driver.running(owner):
                driver.tick()
                notice, = [c.args[0] for c in driver.windows.send.call_args_list if c.args[0].event_id=="task"]
                self.receipt(driver, notice, "unknown")
                self.receipt(driver, notice, "failed")
        self.now += timedelta(minutes=5)
        other = self.channel()
        with self.open() as owner, other.running(owner):
            other.tick()
            self.assertEqual(owner.snapshot["ledger"]["deliveries"][notice.key]["status"], "unknown")
            self.assertNotIn(notice.key, [c.args[0].key for c in other.windows.send.call_args_list])

    def test_native_click_snooze_and_restart(self):
        from desktop_calendar.reminders.reminder_engine import notification_arguments
        self.now += timedelta(seconds=53, microseconds=123456)
        driver = self.channel()
        driver.on_open = Mock()
        with self.open() as owner:
            cursor = self.add(owner)
            with driver.running(owner):
                driver.tick()
                notice, _, _, actions = driver.windows.send.call_args.args
                self.assertEqual([a[1] for a in actions],
                                 [notification_arguments(notice,str(m)) for m in (10,30,60)])
                def click(args):
                    driver.windows.events.put(("native",(1,args)))
                    driver.tick()
                click(actions[0][1])
                self.assertNotIn("timeSnoozes", owner.snapshot["ledger"])
                self.receipt(driver, notice, "submitted")
                click(notification_arguments(notice))
                driver.on_open.assert_called_once_with(dict(kind="event",id="task",date="2027-01-01"))
                click(actions[0][1])
                trigger = owner.plans["task"]
                self.assertEqual(trigger.instant, self.now + timedelta(minutes=10))
                self.assertEqual(trigger.base_key, notice.key)
                self.assertEqual(owner.snapshot["ledger"]["deliveries"][notice.key]["status"],"accepted")
                self.assertEqual(owner.request("health", {})["cursor"], cursor)
                click(actions[2][1])
                self.assertEqual(owner.plans["task"],trigger)
                driver.windows.remove.assert_any_call(notice.tag)
        self.now += timedelta(minutes=10)-timedelta(microseconds=1)
        with self.open() as owner, self.channel().running(owner) as other:
            self.assertEqual(owner.plans["task"],trigger)
            other.tick()
            other.windows.send.assert_not_called()
            self.now += timedelta(microseconds=1)
            other.tick()
            follow = other.windows.send.call_args.args[0]
            self.assertEqual(follow.key,trigger.key)
            self.receipt(other,follow,"submitted")
            other.tick()
            other.windows.send.assert_called_once()

    def test_cancel_snooze_does_not_replay_original(self):
        with self.open() as owner:
            self.add(owner)
            with self.channel().running(owner) as driver:
                driver.tick()
                notice, _, _, actions = driver.windows.send.call_args.args
                self.receipt(driver,notice,"submitted")
                driver.windows.events.put(("native",(1,actions[1][1])))
                driver.tick()
                page = owner.request("reminderStatus",dict(page="0"))
                row, = [r for r in page["rows"] if r["id"]=="task"]
                self.assertTrue(row["snoozed"])
                params = dict(cursor=page["cursor"],id="task",plan=row["plan"])
                self.assertTrue(owner.request("cancelSnooze",params))
                self.assertFalse(owner.request("cancelSnooze",params))
                self.now += timedelta(minutes=31)
                driver.tick()
                driver.windows.send.assert_called_once()
        with self.open() as owner, self.channel().running(owner) as other:
            other.tick()
            other.windows.send.assert_not_called()

    def test_lost_snooze_ack_reloads_without_replaying(self):
        with self.open() as owner:
            cursor = self.add(owner)
            driver = self.channel()
            with patch.object(driver, "_run"), driver.running(owner):
                driver.tick()
                notice, _, _, actions = driver.windows.send.call_args.args
                self.receipt(driver, notice, "submitted")
                update = owner.repo.update_snooze
                def lost(*args, **kw):
                    update(*args, **kw)
                    raise OSError("lost acknowledgement")
                with patch.object(owner.repo, "update_snooze", side_effect=lost) as write:
                    driver.windows.events.put(("native",(1,actions[0][1])))
                    with self.assertRaises(OSError):
                        driver.tick()
                    driver.windows.events.put(("native",(1,actions[2][1])))
                    driver.tick()
                    write.assert_called_once()
                self.assertEqual(owner.request("health",{})["cursor"],cursor)
                self.assertEqual(owner.plans["task"].instant,self.now+timedelta(minutes=10))
                driver.windows.send.assert_called_once()

    def test_stale_notification_cannot_snooze_or_open(self):
        from desktop_calendar.reminders.reminder_engine import notification_arguments
        driver = self.channel()
        driver.on_open = Mock()
        with self.open() as owner:
            cursor = self.add(owner)
            with driver.running(owner):
                driver.tick()
                notice, _, _, actions = driver.windows.send.call_args.args
                self.receipt(driver,notice,"submitted")
                owner.request("timePatch",dict(cursor=cursor,eventId="task",
                                              fields={"done":True},operation="done"))
                for arguments in (actions[0][1],notification_arguments(notice),"bad"):
                    driver.windows.events.put(("native",(1,arguments)))
                driver.tick()
                self.assertNotIn("timeSnoozes",owner.snapshot["ledger"])
                driver.on_open.assert_not_called()

    def event_channels(self, windows=True):
        manager = StartupOptions(self.root).manager()
        with manager.lease():
            store = fixture.Store(self.root/manager._read()["database"])
            with closing(store.repository):
                store.repository.write_reminder_preference("native_reminders",
                    dict(enabled=True, windows=windows, qq=True))
        qq = Mock(events=Queue())
        qq.binding.return_value = VerifiedBinding(None,1,"https://example.invalid","fake","test")
        qq.proactive_capability.return_value = True
        return qq

    def test_public_event_protocol_and_worker_receipt(self):
        self.check_worker(False)

    def test_private_event_protocol_and_worker_receipt(self):
        self.check_worker(True)

    def check_worker(self, private):
        from threading import Event
        from desktop_calendar.remote_service import RemoteWorker
        from desktop_calendar.reminders.qq_reminders import PATH, QQReminderBackend

        self.event_channels(False)
        worker = RemoteWorker(Mock(), Mock(), notification_factory=lambda *_:None)
        worker.config = ("https://example.invalid","fake","scope","qa")
        worker.account_verified = worker.proactive_enabled = True
        worker.proactive_actions = ("acknowledge","view_items","snooze_10m")
        handed_off, release = Event(), Event()

        def request(path, token, body):
            payload = json.loads(body)
            handed_off.set()
            if not release.wait(4):
                raise TimeoutError("closing signal missing")
            return dict(channel="qq",account_id="qa",notification_id=payload["notification_id"],
                        status="sent",outcome="sent",attempt=payload["attempt"])

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return self.now.astimezone(tz) if tz else self.now.replace(tzinfo=None)

        transport = Mock()
        transport.request.side_effect = request
        qq = QQReminderBackend(lambda:worker, client_factory=lambda _:transport)
        close = qq.close
        def close_and_release():
            close()
            release.set()
        qq.close = close_and_release
        with self.open() as owner, patch("desktop_calendar.reminders.qq_reminders.datetime",Clock):
            self.add(owner)
            key = owner.plans["task"].key
            if private:
                owner.request("saveReminders",dict(version=owner.request("settingsState", {})["version"],
                                                   payload='{"private":true}'))
            with self.channel(qq).running(owner) as driver:
                driver.tick()
                self.assertTrue(handed_off.wait(3))
                driver.windows.send.assert_not_called()
            transport.request.assert_called_once()
            path,token,body = transport.request.call_args.args
            self.assertEqual((path,token),(PATH,"fake"))
            data = json.loads(body)
            self.assertEqual(data["notification_id"],key)
            self.assertEqual(datetime.fromisoformat(data["triggered_at"]),self.now)
            self.assertEqual(data["actions"],[])
            self.assertEqual(data["count"],1)
            self.assertEqual(data["type"],"event")
            self.assertEqual(data["private"],private)
            self.assertNotIn("secret",str(data))
            self.assertEqual(data["items"],[] if private else [dict(index=1,title="draft")])
            self.assertEqual("draft" in str(data),not private)
            self.assertFalse(qq.thread.is_alive())
        with self.open() as owner:
            proof = owner.snapshot["ledger"]["batches"][key]["channels"]["qq"]
            self.assertEqual((proof["status"],proof["attempts"]),("sent",1))

    def test_qq_retry_is_independent_of_windows(self):
        from desktop_calendar.reminders.qq_reminders import DeliveryDetail
        qq = self.event_channels()
        driver = self.channel(qq)
        with self.open() as owner:
            self.add(owner)
            with driver.running(owner):
                driver.tick()
                notice = qq.send.call_args.args[0]
                self.assertEqual(notice.event_id, "task")
                self.assertEqual(notice.key, driver.windows.send.call_args.args[0].key)
                qq.events.put((notice.key, 1, "failed", DeliveryDetail("offline", retryable=True)))
                self.receipt(driver,notice,"submitted")
                self.now += timedelta(minutes=3)
                driver.tick()
                self.assertEqual(qq.send.call_count,2)
                self.assertEqual(qq.send.call_args.args[0].attempt,2)
                driver.windows.send.assert_called_once()
                qq.events.put((notice.key,2,"sent",""))
                driver.tick()
                self.assertEqual(owner.snapshot["ledger"]["batches"][notice.key]["channels"]["qq"]["status"],"sent")
        with self.open() as owner, self.channel(qq).running(owner) as second:
            second.tick()
            self.assertEqual(qq.send.call_count,2)
            second.windows.send.assert_not_called()

    def test_missed_qq_claim_reply_recovers_other_channel_without_resending(self):
        qq = self.event_channels()
        driver = self.channel(qq)
        with self.open() as owner:
            self.add(owner)
            key = owner.plans["task"].key
            write = owner.repo.record_qq_events
            def lost(*args, **kwargs):
                write(*args, **kwargs)
                raise OSError("lost QQ claim")
            with patch.object(driver,"_run"), driver.running(owner):
                with patch.object(owner.repo,"record_qq_events",side_effect=lost):
                    with self.assertRaisesRegex(OSError,"lost QQ claim"):
                        driver.tick()
                driver.tick()
                self.assertEqual(owner.snapshot["ledger"]["batches"][key]["channels"]["qq"]["status"],
                                 "unknown")
                driver.windows.send.assert_called_once()
                qq.send.assert_not_called()
        with self.open() as owner, self.channel(qq).running(owner) as other:
            other.tick()
            qq.send.assert_not_called()
            other.windows.send.assert_not_called()

    def test_qq_only_unknown_does_not_replay(self):
        qq = self.event_channels(False)
        with self.open() as owner:
            self.add(owner)
            with self.channel(qq).running(owner) as driver:
                driver.tick()
                qq.send.assert_called_once()
                driver.windows.send.assert_not_called()
        with self.open() as owner, self.channel(qq).running(owner) as second:
            second.tick()
            qq.send.assert_called_once()
            second.windows.send.assert_not_called()

    def test_qq_timeout_is_terminal_even_when_capability_drops_and_failure_arrives_late(self):
        from desktop_calendar.reminders.qq_reminders import DeliveryDetail
        qq = self.event_channels(False)
        with self.open() as owner:
            self.add(owner)
            with self.channel(qq).running(owner) as driver:
                driver.tick()
                key = qq.send.call_args.args[0].key
                qq.proactive_capability.return_value = False
                self.now += timedelta(minutes=1)
                driver.tick()
                qq.events.put((key, 1, "failed", DeliveryDetail("late", retryable=True)))
                qq.proactive_capability.return_value = True
                driver.tick()
                self.now += timedelta(minutes=3)
                driver.tick()
                self.assertEqual(owner.snapshot["ledger"]["batches"][key]["channels"]["qq"]["status"], "unknown")
                self.assertFalse(driver.outbox.waiting)
                self.assertFalse(owner.briefs.delivery.qq_notices)
                qq.send.assert_called_once()

    def _legacy_dual_batch(self):
        from desktop_calendar.reminders.reminder_engine import ReminderEngine
        from desktop_calendar.reminders.qq_reminders import DeliveryDetail
        qq = self.event_channels()
        manager = StartupOptions(self.root).manager()
        wall = datetime(2026,12,21,9)
        self.now = datetime(2026,12,21,1,3,tzinfo=timezone.utc)
        with manager.lease():
            with closing((store := fixture.Store(manager.update_source()[0])).repository):
                for key in ("one","two"):
                    store.upsert(fixture.Event(key,"Synthetic "+key,"2026-12-21T10:00",reminder=60))
                engine = ReminderEngine(store,Mock(),qq)
                engine.tick(wall - timedelta(minutes=1))
                engine.tick(wall)
                key = qq.send.call_args.args[0].key
                engine.acknowledge(key,True,wall)
                engine.delivery.acknowledge(key,"qq",1,"failed",wall,
                                              DeliveryDetail("offline",retryable=True))
                batch = engine.batch_record(key)
                self.assertEqual(len(batch["members"]),2)
        qq.send.reset_mock()
        return qq,key,batch

    def test_legacy_aggregate_retry_preserves_id_and_other_receipt(self):
        qq,key,old = self._legacy_dual_batch()
        with self.open() as owner, self.channel(qq).running(owner) as driver:
            driver.tick()
            qq.send.assert_called_once()
            notice = qq.send.call_args.args[0]
            self.assertEqual((notice.key,notice.attempt,len(notice.items)),(key,2,2))
            qq.events.put((key,1,"failed",""))
            qq.events.put((key,2,"sent",""))
            driver.tick()
            batch = owner.snapshot["ledger"]["batches"][key]
            self.assertEqual(batch["channels"]["windows"],old["channels"]["windows"])
            self.assertEqual(batch["channels"]["qq"]["status"],"sent")
            driver.windows.send.assert_not_called()
        with self.open() as owner, self.channel(qq).running(owner) as other:
            other.tick()
            qq.send.assert_called_once()
            other.windows.send.assert_not_called()

    def test_legacy_retry_does_not_follow_new_binding(self):
        qq,key,old = self._legacy_dual_batch()
        qq.binding.return_value = VerifiedBinding(None,2,"https://example.invalid","other","other")
        with self.open() as owner, self.channel(qq).running(owner) as driver:
            driver.tick()
            self.assertEqual(owner.snapshot["ledger"]["batches"][key],old)
            qq.send.assert_not_called()
            driver.windows.send.assert_not_called()

    def test_qq_aggregate_privacy_and_unknown(self):
        from desktop_calendar.reminders.qq_reminders import notice_payload
        from dataclasses import replace
        qq = self.event_channels(False)
        with self.open() as owner:
            self.add(owner)
            item = fixture.alarm()
            item = replace(item,fields=dict(item.fields,id="second",title="Synthetic"))
            owner.apply({"second":item},cursor=owner.request("health",{})["cursor"],operation="second")
            prefs = owner.request("settingsState", {})
            owner.request("saveReminders",dict(version=prefs["version"],payload='{"private":true}'))
            with self.channel(qq).running(owner) as driver:
                driver.tick()
                qq.send.assert_called_once()
                notice,binding,private = qq.send.call_args.args
                payload = notice_payload(notice,binding,private)
                self.assertEqual(payload["count"],2)
                self.assertTrue(payload["private"])
                self.assertFalse(payload["items"])
                self.assertNotIn("Synthetic",str(payload))
                self.assertNotIn("draft",str(payload))
                self.assertEqual(payload["actions"],[])
                qq.events.put((notice.key,1,"unknown",""))
                driver.tick()
                self.now += timedelta(minutes=5)
                driver.tick()
                qq.send.assert_called_once()
                page = owner.request("reminderStatus",dict(batch=notice.key,page="0"))
                self.assertEqual(page["total"],2)
                self.assertEqual({row["qq"] for row in page["rows"]},{"结果不确定"})

    def test_brief_shortcuts_match_time_owner_for_both_protocols(self):
        from dataclasses import replace
        from desktop_calendar.reminders.qq_reminders import notice_payload
        self.now = datetime(2027,1,1,0,tzinfo=timezone.utc)
        manager = StartupOptions(self.root).manager()
        with manager.lease():
            store = fixture.Store(self.root/manager._read()["database"])
            with closing(store.repository):
                store.repository.write_reminder_preference("native_reminders",dict(
                    enabled=True, private=False, brief=dict(enabled=True, qq=True, send_empty=True)))
        qq = Mock(events=Queue())
        actions = ("view_today", "view_week", "view_ddl")
        original = VerifiedBinding(None,1,"https://example.invalid","fake","test",actions,2)
        qq.binding.return_value = original
        qq.proactive_capability.return_value = True
        driver = self.channel(qq)
        with self.open() as owner, driver.running(owner):
            driver.tick()
            notice, binding, private = qq.send.call_args.args
            self.assertEqual(original.supported_actions, actions)
            self.assertEqual(binding.scope, original.scope)
            for version in (2, 1):
                payload = notice_payload(notice, replace(binding, brief_context_version=version), private)
                self.assertEqual([a["action"] for a in payload["actions"]], ["view_today"])
                self.assertEqual(payload["notification_id"], notice.key)

    def test_private_brief_ack_and_qq_on_same_ledger(self):
        self.now = datetime(2027,1,1,0,tzinfo=timezone.utc)
        manager = StartupOptions(self.root).manager()
        with manager.lease():
            store = fixture.Store(self.root/manager._read()["database"])
            with closing(store.repository):
                store.repository.write_reminder_preference("native_reminders",dict(
                    enabled=True, private=True, brief=dict(enabled=True, windows=True, qq=True, send_empty=True)))
        qq = Mock(events=Queue())
        qq.binding.return_value = VerifiedBinding(None,1,"https://example.invalid","fake","test")
        qq.proactive_capability.return_value = True
        driver = self.channel(qq)
        with self.open() as owner, driver.running(owner):
            driver.tick()
            notice = driver.windows.send.call_args.args[0]
            remote = qq.send.call_args.args[0]
            self.assertTrue(remote.time_brief.private)
            self.assertNotIn("Legacy", str(driver.windows.send.call_args))
            qq.events.put((remote.key, remote.attempt, "sent", ""))
            self.receipt(driver, notice, "submitted")
            batches = owner.snapshot["ledger"]["batches"]
            self.assertEqual(batches[notice.key]["channels"]["windows"]["status"], "submitted")
            self.assertEqual(batches[remote.key]["channels"]["qq"]["status"], "sent")
            self.assertNotIn("Legacy", str(batches))
            driver.windows.send.assert_called_once()
            qq.send.assert_called_once()
        qq.close.assert_called_once()

    def test_product_entry_stops_producer_before_releasing_lease(self):
        with self.open() as owner:
            self.add(owner)
        driver = self.channel()
        source = Mock()
        output = io.BytesIO()
        def frames():
            yield b'{"jsonrpc":"2.0","id":1,"method":"hello","params":{"version":1}}\n'
            driver.tick()
            yield b'{"jsonrpc":"2.0","id":2,"method":"toolsGrant","params":{"label":"QA","kind":"cli","scopes":["events.read"]}}\n'
            grant = json.loads(output.getvalue().splitlines()[-1])["result"]["id"]
            yield b'{"jsonrpc":"2.0","id":3,"method":"toolsState"}\n'
            state = json.loads(output.getvalue().splitlines()[-1])["result"]
            self.assertTrue(state["listening"])
            self.assertEqual(state["grants"][0]["id"],grant)
            yield (json.dumps(dict(jsonrpc="2.0",id=4,method="toolsRevoke",params=dict(id=grant)))+"\n").encode()
            self.assertEqual(json.loads(output.getvalue().splitlines()[-1])["result"], {"ok":True})
            yield b'{"jsonrpc":"2.0","id":5,"method":"toolsState"}\n'
            state = json.loads(output.getvalue().splitlines()[-1])["result"]
            self.assertEqual(state["grants"], [])
            self.assertFalse(state["listening"])
            yield b'{"jsonrpc":"2.0","id":6,"method":"shutdown"}\n'
        source.readline.side_effect = frames()
        def closing_probe():
            with self.assertRaisesRegex(LifecycleError, "directory_busy"), StartupOptions(self.root).manager().lease():
                self.fail("early lease release")
        driver.windows.close.side_effect = closing_probe
        product_backend.serve_desktop(source, output, isolated_directory=self.root, zone="Asia/Shanghai",
                                      time_delivery=driver, time_protection=fixture.EphemeralProtection())
        self.assertTrue(driver.stop.is_set())
        self.assertIn(b'"stopped":true', output.getvalue())
        with self.open() as owner:
            self.assertEqual(owner.snapshot["ledger"]["deliveries"][owner.plans["task"].key]["status"], "unknown")
