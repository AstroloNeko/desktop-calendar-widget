"""C5-B chat / HTTP compatibility on disposable, locally activated time profiles."""
from contextlib import closing
from dataclasses import replace
from datetime import timedelta
from http.client import HTTPConnection
from queue import Queue
import json
import secrets
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from desktop_calendar.assistant.calendar_chat_protocol import ChatError
from desktop_calendar.assistant.calendar_reminder_tools import query_brief
from desktop_calendar.assistant.time_chat import TimeChat
from desktop_calendar.bridge_chat import AgentPanel
from desktop_calendar.reminders.reminder_engine import notification_arguments
from desktop_calendar.reminders.time_delivery import TimeDelivery
from desktop_calendar.time_runtime import TimeRuntime
from desktop_storage_startup import StartupOptions
from test_calendar_chat import tool
from test_time_desktop_owner import product_backend
import test_time_runtime as fixtures
import test_time_delivery as delivery


class TimeChatTests(unittest.TestCase):
    setUp = fixtures.RuntimeTests.setUp
    add = fixtures.RuntimeTests.add

    def open(self):
        return TimeRuntime.open(StartupOptions(self.root), lambda _:True, zone="Asia/Shanghai",
                                notify=self.changes.append)

    def chat(self, replies=(), *, http=False):
        return TimeChat(fixtures.ScriptedProvider(replies), clock=lambda:self.now,
                        http_token=secrets.token_urlsafe(32) if http else None)

    def http(self, chat, path, data=None, expected=200):
        with closing(HTTPConnection("127.0.0.1", chat.http.port, timeout=5)) as client:
            client.request("GET" if data is None else "POST", "/v1/" + path,
                None if data is None else json.dumps(data),
                {"Content-Type":"application/json","Authorization":"Bearer " + chat.http_token})
            response = client.getresponse()
            result = json.loads(response.read())
        self.assertEqual(response.status, expected, result)
        return result

    def test_mixed_query_uses_complete_intervals_and_deadlines_without_note_leak(self):
        with self.open() as owner:
            self.add(owner)
            canonical = owner.repo.get_event("task")
            self.assertEqual(fixtures.decode_timing(canonical.timing),fixtures.decode_timing(fixtures.native().timing))
            self.assertEqual(canonical.rule,fixtures.alarm().rule)
            with self.chat().running(owner,fixtures.EphemeralProtection(),lambda:True) as service:
                gateway = service.gateway
                def query(day, **args):
                    return gateway.query(dict(start=day,end=day,**args))["events"]
                for day in ("2027-01-01","2027-01-02"):
                    events = {e["id"]:e for e in query(day)}
                    self.assertEqual(set(events), {"old","task"})
                    self.assertNotIn("notes",events["old"])
                    self.assertEqual(events["task"]["timing"],canonical.timing)
                    self.assertTrue(events["task"]["read_only"])
                self.assertEqual([r["id"] for r in query("2027-01-02",ddl_only=True)],["old"])
                self.assertEqual([r["id"] for r in query("2027-01-03",ddl_only=True)],["task"])
                self.assertFalse(query("2027-01-04"))
                self.assertEqual(gateway.detail("old")["notes"],"secret")
                self.assertEqual(gateway.query({"keyword":"draft"})["total"],1)
                self.assertEqual(gateway.query({"keyword":"secret"})["total"],1)
                single = gateway.detail("task")
                single["timing"]["blocks"].clear()
                self.assertEqual(len(gateway.detail("task")["timing"]["blocks"]),2)
                with self.assertRaisesRegex(ChatError,"只能查询"):
                    gateway.preview("preview_complete",dict(event_id="task",done=True),"task")
                with self.assertRaisesRegex(ChatError,"只能查询"):
                    gateway.target_candidates(dict(start="2027-01-01",end="2027-01-02"),None)
                result = gateway.dispatch(lambda: query_brief(gateway,dict(date="2027-01-02"),"desktop"))
                self.assertIn("draft",result["text"])
                self.assertIn("00:15",result["text"])
                self.assertEqual(owner.repo.get_event("task"),canonical)

    def test_deterministic_shortcuts_use_current_schedule_without_model_calls(self):
        from desktop_calendar.assistant.calendar_reminder_tools import query_reminders, reminder_engine
        chat = self.chat(http=True)
        with self.open() as owner, chat.running(owner,fixtures.EphemeralProtection(),lambda:True) as service:
            cursor = self.add(owner)
            sid = service.new_session()["session_id"]
            def send(message):
                return service.send_message(sid,message,uuid4().hex,reference_now=self.now.astimezone(owner.zone))
            result = send("/reminders")
            self.assertIn("不含历史记录",result["assistant_message"])
            rows = result["reminder_query"]["rows"]
            row, = [r for r in rows if r["event_id"]=="task"]
            self.assertEqual(row["instant"],self.now.isoformat())
            self.assertEqual(row["when"],"2027-01-01T23:30:00")
            self.assertNotIn("secret",str(result))
            settings = send("/reminder-settings")["reminder_config"]
            self.assertTrue(settings["settings"]["enabled"])
            self.assertEqual(settings["qq_status"],"unbound")
            self.assertNotIn("events",settings["settings"])
            self.assertIn("draft",send("/brief")["assistant_message"])
            other = self.http(chat,"chat/messages",dict(session_id=sid,request_id=uuid4().hex,
                                                       message="/reminders"))
            self.assertEqual(other["reminder_query"]["rows"],rows)
            gateway = service.gateway
            with self.assertRaises(ChatError):
                gateway.dispatch(lambda: reminder_engine(gateway))
            with self.assertRaises(ChatError):
                gateway.dispatch(lambda: query_reminders(gateway,dict(filter="last_notification"),"desktop"))
            self.assertEqual(len(chat.provider.messages),0)
            self.assertEqual(owner.request("health",{})["cursor"],cursor)
            self.assertEqual(len(self.changes),1)

    def test_loopback_create_confirm_only_once_history_and_recovery(self):
        protection = fixtures.EphemeralProtection()
        chat = self.chat([tool("propose_events",dict(action="create",items=[
            dict(fields=dict(title="验收会议",date="2027-01-02",time="14:00",reminder=30))]))],http=True)
        with self.open() as owner, chat.running(owner,protection,lambda:True) as service:
            with closing(AgentPanel(owner,time_service=service)) as panel:
                state = panel.request("agentState", dict(sid="latest",page="0"))
                sid = state["sid"]
                result = self.http(chat,"chat/messages",dict(session_id=sid,request_id=uuid4().hex,
                    message="新增事项，2027-01-02 14:00 验收会议，提前30分钟提醒"))
                self.assertEqual(result["status"],"confirmation_required",result)
                op = result["pending_operation"]
                route = "operations/" + op["operation_id"] + "/confirm"
                self.assertEqual(len(owner.records),1)
                self.http(chat,route,dict(session_id=sid,revision="outdated"),400)
                self.assertFalse(self.changes)
                for _ in range(2):
                    response = self.http(chat,route,dict(session_id=sid,revision=op["revision"]))
                    self.assertEqual(response["status"],"succeeded",response)
                    self.assertTrue(response["operation_result"]["goal_satisfied"])
                self.assertEqual(len(self.changes),1)
                key, = self.changes[0]["ids"]
                self.assertEqual(owner.repo.get_event(key).fields["title"],"验收会议")
                self.assertEqual(owner.plans[key].instant,self.now + timedelta(hours=14))
                self.assertTrue(owner.repo.receipt(op["operation_id"])["changed"])
                self.assertTrue(panel.request("agentResult",dict(sid=sid,epoch=state["epoch"],
                    kind="operation",ref=op["operation_id"]))["known"])
                cursor = owner.request("subscribe",{})["cursor"]
                owner.request("undo",dict(cursor=cursor,operation="undoChat01"))
                self.assertNotIn(key,owner.records)
                owner.request("redo",dict(cursor=owner.request("subscribe",{})["cursor"],operation="redoChat01"))
                self.assertIn(key,owner.records)
        self.assertIsNone(chat.http.server)
        with self.open() as owner, self.chat().running(owner,protection,lambda:True) as service:
            result = service.get_operation_result(sid,op["operation_id"])
            self.assertEqual(result["status"],"succeeded")
            self.assertEqual(len(owner.records),2)
            self.assertEqual(owner.sequence,0)

    def test_native_disjoint_periods_never_fabricate_intermediate_days(self):
        event = fixtures.native()
        event.timing["blocks"][0]["end"]["local"] = "2027-01-02T00:00"
        for k in ("start","end"):
            b = event.timing["blocks"][1][k]
            b["local"] = b["local"].replace("01-02","01-05")
        with self.open() as owner, self.chat().running(owner,fixtures.EphemeralProtection(),lambda:True) as service:
            self.add(owner,event)
            for day, total in ((1,1),(2,0),(3,1),(4,0),(5,1)):
                query = service.gateway.query(dict(keyword="draft",start=f"2027-01-0{day}",end=f"2027-01-0{day}"))
                self.assertEqual(query["total"],total,day)

    def test_edit_stale_after_undo_and_no_native_overwrite(self):
        def propose():
            return tool("propose_events",dict(action="update",
                target=dict(start="2027-01-01",end="2027-01-02",titles=["Legacy"],quantity="one"),
                fields=dict(title="Updated")))
        chat = self.chat([propose(),propose()])
        with self.open() as owner, chat.running(owner,fixtures.EphemeralProtection(),lambda:True) as service:
            def preview():
                sid = service.new_session()["session_id"]
                result = service.send_message(sid,"将2027年1月1日至2日的 Legacy 标题改为 Updated",uuid4().hex)
                self.assertEqual(result["status"],"confirmation_required",result)
                return sid,result["pending_operation"]
            sid, op = preview()
            old = owner.records["old"]
            edited = replace(old,fields=dict(old.fields,title="Interim"))
            cursor = owner.request("subscribe",{})["cursor"]
            new = owner.apply({"old":edited},cursor=cursor,operation="interim-edit")
            owner.request("undo",dict(operation="interim-undo",cursor=new["cursor"]))
            self.assertEqual(owner.records["old"],old)
            result = service.confirm_operation(sid,op["operation_id"],revision=op["revision"])
            self.assertEqual(result["error_code"],"operation_conflict",result)
            self.assertIsNone(owner.repo.receipt(op["operation_id"]))
            sid, op = preview()
            result = service.confirm_operation(sid,op["operation_id"],revision=op["revision"])
            self.assertEqual(result["status"],"succeeded",result)
            self.assertEqual(owner.repo.get_event("old"),replace(old,fields=dict(old.fields,title="Updated")))

    def test_confirmed_habit_uses_owner_receipt_and_undo(self):
        chat = self.chat([tool("preview_create_habit",dict(title="背单词",frequency="daily"))])
        with self.open() as owner, chat.running(owner,fixtures.EphemeralProtection(),lambda:True) as service:
            sid = service.new_session()["session_id"]
            result = service.send_message(sid,"每天背单词",uuid4().hex)
            self.assertEqual(result["status"],"confirmation_required",result)
            op = result["pending_operation"]
            self.assertFalse(owner.snapshot["routines"])
            result = service.confirm_operation(sid,op["operation_id"],revision=op["revision"])
            self.assertEqual(result["status"],"succeeded",result)
            self.assertTrue(owner.repo.receipt(op["operation_id"])["changed"])
            self.assertEqual(service.gateway.query_habits({})["total"],1)
            self.assertEqual(len(owner.records),1)
            owner.request("undo",dict(cursor=owner.request("subscribe",{})["cursor"],operation="habitUndo01"))
            self.assertEqual(service.gateway.query_habits({})["total"],0)

    def test_agent_publication_error_recovers_from_receipt_without_resubmission(self):
        chat = self.chat([tool("preview_create",dict(title="Check",date="2027-01-02"))])
        with self.open() as owner, chat.running(owner,fixtures.EphemeralProtection(),lambda:True) as service:
            sid = service.new_session()["session_id"]
            result = service.send_message(sid,"新增 2027-01-02 Check",uuid4().hex)
            op = result["pending_operation"]
            with patch.object(owner,"notify",side_effect=OSError("lost response")):
                result = service.confirm_operation(sid,op["operation_id"],revision=op["revision"])
            recovered = service.get_operation_result(sid,op["operation_id"])
            self.assertEqual(recovered["status"],"succeeded",recovered)
            self.assertTrue(recovered["operation_result"]["recovered"])
            service.confirm_operation(sid,op["operation_id"],revision=op["revision"])
            self.assertEqual(owner.sequence,1)
            self.assertEqual(len(owner.repo.list_events()),2)

    def test_combined_product_owner_desktop_http_tools_and_channels(self):
        qq = delivery.DeliveryTests.event_channels(self)
        driver = TimeDelivery(Mock(events=Queue()),clock=lambda:self.now,qq=qq)
        chat = self.chat([tool("query_events",dict(start="2027-01-02",end="2027-01-02")),
                          {"content":"已查询。"},
                          tool("propose_events",dict(action="create",items=[
                                dict(fields=dict(title="小组会议",date="2027-01-04"))]))],http=True)
        with self.open() as owner:
            self.add(owner)
        received = Queue()
        stream = Mock()
        stream.write.side_effect = lambda data:received.put(json.loads(data))
        signals = []
        def read(rid):
            while True:
                frame = received.get(timeout=6)
                if frame.get("id") == rid:
                    self.assertNotIn("error",frame)
                    return frame["result"]
                self.assertIn("method",frame)
                signals.append(frame)
        def frame(rid, method, **params):
            return (json.dumps(dict(jsonrpc="2.0",id=rid,method=method,params=params))+"\n").encode()
        def frames():
            yield frame(1,"hello",version=1)
            self.assertEqual(read(1)["contract"],2)
            yield frame(2,"subscribe")
            cursor = read(2)["cursor"]
            self.assertIs(driver.owner,chat.service.gateway.owner)
            driver.tick()
            win = driver.windows.send.call_args.args[0]
            self.assertEqual(win.key,qq.send.call_args.args[0].key)
            driver.windows.events.put(("notice_delivery",(win.key,1,"submitted","")))
            qq.events.put((win.key,1,"sent",""))
            driver.windows.events.put(("native",(1,notification_arguments(win))))
            driver.tick()
            yield frame(3,"agentState",sid="latest",page="0")
            view = read(3)
            self.assertEqual(view["epoch"],cursor["epoch"])
            self.assertEqual([s["params"]["id"] for s in signals if s["method"]=="notification.open"],["task"])
            yield frame(4,"agentSend",sid=view["sid"],version=view["version"],message="查询2027年1月2日的事项",request=uuid4().hex)
            result = read(4)
            self.assertEqual({c["id"] for c in result["candidates"]},{"old","task"},result)
            item = next(c for c in result["candidates"] if c["id"]=="task")
            self.assertIn("23:30",item["schedule"])
            self.assertIn("另 1 个时段",item["schedule"])
            self.assertIn("17:45",item["schedule"])
            self.assertNotIn("secret",str(result))
            yield frame(5,"toolsAgent",enabled=False)
            read(5)
            count = len(chat.provider.messages)
            message = dict(session_id=view["sid"],message="查询今天",request_id=uuid4().hex)
            self.assertEqual(self.http(chat,"chat/messages",message,400)["error_code"],"model_unavailable")
            yield frame(6,"toolsGrant",kind="cli",label="offline",scopes=["events.read"])
            grant = read(6)["id"]
            yield frame(7,"toolsState")
            tools = read(7)
            self.assertFalse(tools["agent"])
            self.assertTrue(tools["listening"])
            self.assertEqual(len(chat.provider.messages),count)
            yield frame(8,"toolsRevoke",id=grant)
            read(8)
            yield frame(9,"toolsAgent",enabled=True)
            read(9)
            yield frame(10,"agentNew",sid=result["sid"],version=result["version"])
            view = read(10)
            yield frame(11,"agentSend",sid=view["sid"],version=view["version"],message="新增2027年1月4日小组会议",request=uuid4().hex)
            pending = read(11)
            self.assertEqual(pending["status"],"confirmation_required",pending)
            card = pending["card"]
            yield frame(12,"agentConfirm",sid=pending["sid"],version=pending["version"],
                        operation=card["operation_id"],revision=str(card["revision"]))
            self.assertTrue(read(12)["result"]["goal_satisfied"])
            path = "operations/"+card["operation_id"]+"?session_id="+pending["sid"]
            self.assertTrue(self.http(chat,path)["operation_result"]["goal_satisfied"])
            yield frame(13,"subscribe")
            self.assertEqual(read(13)["cursor"]["seq"],cursor["seq"]+1)
            yield frame(14,"shutdown")
        source = Mock()
        source.readline.side_effect = frames()
        product_backend.serve_desktop(source,stream,isolated_directory=self.root,zone="Asia/Shanghai",
            time_delivery=driver,time_protection=fixtures.EphemeralProtection(),time_chat=chat)
        self.assertTrue(read(14)["stopped"])
        self.assertEqual(sum(s["method"]=="calendar.changed" for s in signals),1)
        self.assertTrue(chat.service.stopped)
        self.assertIsNone(chat.http.server)
        self.assertTrue(driver.stop.is_set())
        with self.open() as owner:
            self.assertEqual(len(owner.records),3)
            key = owner.plans["task"].key
            self.assertEqual(owner.snapshot["ledger"]["deliveries"][key]["status"],"accepted")
            self.assertEqual(owner.snapshot["ledger"]["batches"][key]["channels"]["qq"]["status"],"sent")
