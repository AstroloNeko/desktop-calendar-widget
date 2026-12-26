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
