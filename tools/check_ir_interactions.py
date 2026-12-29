"""Opt-in offline IR integration. Run from the client with --cloud-repo PATH.

The cloud fixture provides the in-memory Firestore, QQ recorder and HTTP adapter.
Use the real worker, protected temporary conversation ledgers and Schema 2 runtime.
"""
from __future__ import annotations

import argparse
from dataclasses import replace
from datetime import timedelta
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cloud-repo", type=Path, required=True)
    options, filters = parser.parse_known_args()
    client = Path(__file__).resolve().parents[1]
    cloud = options.cloud_repo.resolve(strict=True)
    if not (cloud / "tests/test_v0181_ir4_interaction_restoration.py").is_file():
        parser.error("IR-4 cloud fixtures are required")
    sys.path[:0] = [str(client), str(client / "tests"), str(cloud / "tests")]
    root = client / "build/ir-joint"
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as profile:
        os.environ.update({name: profile for name in ("APPDATA", "LOCALAPPDATA", "TMP", "TEMP", "TMPDIR")})
        os.environ["CALENDAR_QA_CLIENT_REPO"] = str(client)
        tempfile.tempdir = profile
        with patch("socket.socket.connect", side_effect=AssertionError("offline only")):
            import test_ir2_interaction as ir
            import test_v0181_ir4_interaction_restoration as cloud_ir
            suite = build_suite(ir, cloud_ir)
            loader = unittest.TestLoader()
            tests = (loader.loadTestsFromNames(filters, suite) if filters
                     else loader.loadTestsFromTestCase(suite))
            result = unittest.TextTestRunner(verbosity=2).run(tests)
            return 0 if result.wasSuccessful() and not result.skipped and result.testsRun else 1


def build_suite(ir, cloud):
    from desktop_calendar.remote_cloud import FirebaseNotificationContract, remote_scope

    import test_ir3_notice as notice
    import test_ir3_settings as setting

    class Joint(notice.NoticeFixture, unittest.TestCase, cloud.te6_mod._TE6CloudHarnessMixin):
        def boot(self, *, reminders=False, count=1, deadline=False, private=False, long_titles=False):
            if reminders:
                notice.delivery.DeliveryTests.event_channels(self, False)
            self.start()
            if reminders:
                self.now = notice.DUE
                if private:
                    self.settings(private=True)
                items = {str(n):notice.timed(str(n), deadline) for n in range(count)}
                if long_titles:
                    for key, item in items.items():
                        items[key] = replace(item,fields=dict(item.fields,
                            title="第"+key+"号🧪"+("*_[样品]#"*27)))
                self.apply(items)
            else:
                self.apply(ir.read.sample())
            self._boot_te6(now_utc=self.now)
            self.enterContext(self._patch_clocks())
            self.scope = remote_scope("https://cloud.test", self.u1_token, "user_1")
            self.worker.config = "https://cloud.test", self.u1_token, self.scope, "user_1"
            if reminders:
                self.upgrade()
            contract = FirebaseNotificationContract(time_interactions=not reminders)

            def session(path, token, body):
                self.assertEqual(path, "/api/notifications/session")
                data, status = self._post_session(token, json.loads(body))
                self.assertEqual(status, 200)
                return data

            # Parse the actual synthetic server response through the desktop
            # contract. Do not infer a capability from the client's request.
            auth = contract.notification_session(Mock(request=session), self.u1_token, "user_1")
            self.profile = ir.VerifiedAccount(auth.account_id, auth.display_name, auth.interaction_version,
                auth.interaction_capabilities, auth.proactive_enabled, auth.proactive_actions,
                auth.brief_context_version)
            self.assertTrue(self.worker._notification(0, self.profile))
            self.caps = list(self.worker.interaction_capabilities)
            self.assertEqual(self.caps, list(ir.CAPABILITIES if reminders else ir.TIME_INTERACTIONS))
            if reminders:
                self.attach_delivery()
            self.assertIsNone(self._claim_job(self.u1_token, caps=self.caps).get("job"))

        def push(self):
            self.driver.tick()
            self.notice, self.binding, private = self.qq.send.call_args.args
            payload = notice.notice_payload(self.notice, self.binding, private)
            response, status = self._post_proactive(self.u1_token, payload)
            self.assertEqual((status, response.get("status")), (200, "sent"), response)
            self.qq.events.put((self.notice.key, self.notice.attempt, response["status"], ""))
            self.driver.tick()
            call = self.qq_rec.markdown_calls[-1]
            self.proactive_ref = f"R_TE5_{len(self.qq_rec.markdown_calls)}"
            self.proactive_buttons = {b["render_data"]["label"]: b for b in cloud._kb_buttons(call["keyboard"])}
            return call["markdown"]

        def send(self, text="", intent=None, *, ref=None, button=None, ok=True, delay=0):
            self.number += 1
            self.now = self.now_utc = self.now + timedelta(seconds=1)
            msg_id = f"joint-{self.number}"
            if button is not None:
                self._send_button_click(self.u1_qq, msg_id, button["action"]["data"])
            elif ref:
                self._send_quoted_c2c(self.u1_qq, text, msg_id, ref)
            else:
                self._send_c2c(self.u1_qq, text, msg_id)
            # The incoming QQ timestamp predates desktop receipt even on a healthy link.
            self.now = self.now_utc = self.now + timedelta(seconds=delay)
            job = self._claim_job(self.u1_token, caps=self.caps).get("job")
            self.assertTrue(job, self.qq_rec.text_calls[-1:])
            self.last_job = job
            self.provider.replies = [] if intent is None else [intent]
            record = self.worker._intake(job, self.scope)
            before = len(self.qq_rec.markdown_calls)
            self.worker._handle(record, self.cloud_client, self.u1_token, self.scope, 0)
            record = self.ledger.get(ir.JOBS, record["id"], self.scope)
            self.assertEqual(record["state"], "submitted", record)
            wire = ir.wire(record)
            self.assertIs(wire["ok"], ok, wire)
            self.assertEqual(len(self.qq_rec.markdown_calls), before + 1, wire)
            call = self.qq_rec.markdown_calls[-1]
            self.buttons = cloud._kb_buttons(call["keyboard"])
            self.ref = f"R_TE5_{len(self.qq_rec.markdown_calls)}"
            self.markdown = call["markdown"]
            return wire

        def test_numbered_query_to_confirm_and_undo(self):
            self.boot()
            original = self.value("night")
            self.send("/tomorrow")
            for value in ("22:00", "06:00", "17:45"):
                self.assertIn(value, self.markdown)
            self.send("把第 2 个推迟半小时", ir.change(shift_minutes=30), ref=self.ref)
            self.assertEqual(self.last_job["interaction"]["index"], 2)
            self.assertIn("06:30", self.markdown)
            self.assertEqual(original, self.value("night"))
            self.assertEqual(len(self.buttons), 2)
            self.send(button=self.buttons[0])
            self.assertEqual(self.value("night").timing["blocks"][0]["start"]["local"], ir.DAY + "T22:30")
            self.assertEqual(self.value("night").timing["deadline"], original.timing["deadline"])
            self.assertEqual(len(self.buttons), 1, self.markdown)
            self.send(button=self.buttons[0], delay=3)
            self.assertEqual(self.value("night"), original)
            self.assertEqual(len(self.provider.messages), 1)

        def test_candidate_delete_specific_and_reference_undo(self):
            self.boot()
            original = self.values()
            self.send("删除同名值班", ir.change("同名值班", action="delete"))
            self.assertEqual(len(self.buttons), 2, self.markdown)
            self.send(button=self.buttons[1])
            self.assertIn("删除 1 项", self.markdown)
            self.assertEqual(self.buttons[0]["render_data"]["label"], "确认删除")
            self.assertEqual(self.values(), original)
            self.send(button=self.buttons[0])
            self.assertEqual(len(self.values()), len(original) - 1)
            self.send("撤销", ref=self.ref, delay=3)
            self.assertEqual(self.values(), original)
            self.assertEqual(len(self.provider.messages), 1)

        def test_high_risk_delete_independent_buttons(self):
            self.boot()
            original = self.values()
            self.send("删除全部同名值班", ir.change("同名值班", action="delete", many=True))
            first_button = self.buttons[0]
            self.assertIn("第 1/2 步", self.markdown)
            self.assertEqual(self.buttons[0]["render_data"]["label"], "删除这批")
            self.send(button=first_button)
            self.assertIn("最后一步", self.markdown)
            self.assertEqual(self.buttons[0]["render_data"]["label"], "最终确认删除")
            self.assertEqual(self.values(), original)
            self.assertNotEqual(first_button["action"]["data"], self.buttons[0]["action"]["data"])
            self.send(button=self.buttons[0])
            self.assertEqual(len(self.values()), len(original) - 2)
            self.send("撤销", ref=self.ref)
            self.assertEqual(self.values(), original)
            self.assertEqual(len(self.provider.messages), 1)

        def test_cancel_before_writing(self):
            self.boot()
            original = self.values()
            self.send("新建组会", ir.create())
            self.send(button=self.buttons[1])
            self.assertIn("取消", self.markdown)
            self.assertEqual(self.values(), original)
            self.assertEqual(len(self.provider.messages), 1)

        def test_event_delivery_receipt_to_button_to_snooze(self):
            self.boot(reminders=True)
            self.assertIn("合成事项0", self.push())
            self.assertEqual(set(self.proactive_buttons), {"知道了", "10分钟后提醒", "查看事项"})
            self.send(button=self.proactive_buttons["查看事项"])
            self.assertIn("合成事项0", self.markdown)
            self.send(button=self.proactive_buttons["10分钟后提醒"])
            self.assertIn("23:40", self.markdown)
            self.assertEqual(self.owner.plans["0"].instant, self.now + timedelta(minutes=10))
            self.assertFalse(self.provider.messages)

        def test_ddl_notification_quoted_member(self):
            self.boot(reminders=True, count=2, deadline=True)
            text = self.push()
            self.assertEqual(self.notice.kind,"ddl")
            member = self.payload_member(1)
            self.assertIn("合成事项" + member, text)
            self.send("第 2 个延后15分钟", ref=self.proactive_ref)
            self.assertIn("23:45", self.markdown)
            self.assertEqual(self.owner.plans[member].instant, self.now+timedelta(minutes=15))
            self.assertEqual(len(self.state()['timeSnoozes']), 1)
            self.assertFalse(self.provider.messages)

        def payload_member(self, index):
            return self.state()["batches"][self.notice.key]["channels"]["qq"]["members"][index][0]

        def test_private_notification_and_explicit_authorization(self):
            self.boot(reminders=True, private=True)
            self.assertNotIn("合成事项", self.push())
            self.assertEqual(set(self.proactive_buttons), {"知道了"})
            self.send(button=self.proactive_buttons["知道了"])
            self.assertEqual(len(self.state()['handled']),1)
            self.send("关闭隐私保护")
            self.assertIn("授权确认",self.markdown)
            self.assertNotIn("确认", [b["render_data"]["label"] for b in self.buttons])
            self.send("确认", ok=False)
            self.assertTrue(self.owner.snapshot["config"]["private"])
            self.send("授权确认")
            self.assertFalse(self.owner.snapshot["config"]["private"])
            self.assertFalse(self.provider.messages)

        def test_config_and_reminder_query_real_preview(self):
            self.boot(reminders=True)
            self.push()
            self.send("/reminders today qq")
            self.assertIn("合成事项0", self.markdown)
            self.send("第 1 个稍后提醒",setting.handle("snooze",dict(index=1),minutes=10))
            self.assertIn("23:40",self.markdown)
            self.send(button=self.buttons[0])
            self.assertEqual(len(self.state()['timeSnoozes']), 1)
            self.send("把默认时间改为08:25", setting.config(time="08:25"))
            self.assertIn("08:25", self.markdown)
            self.send(button=self.buttons[0])
            self.assertEqual(self.owner.snapshot["config"]["time"], "08:25")
            self.assertEqual(len(self.provider.messages),2)

        def test_full_worker_advertises_all_queries_without_inference(self):
            self.boot(reminders=True)
            self.service.inference_enabled = lambda:False
            self._send_c2c(self.u1_qq, "/help", "help-1")
            help_text = str(self.qq_rec.text_calls[-1:]) + str(self.qq_rec.markdown_calls[-1:])
            before = self.state()
            for command in ("/today", "/tomorrow", "/week", "/ddl", "/reminders", "/brief"):
                self.assertIn(command,help_text)
                self.send(command)
                self.assertEqual(self.last_job["interaction"]["command"], command[1:])
            self.assertEqual(self.state(),before)
            self.assertFalse(self.provider.messages)

        def test_long_twenty_items_all_numbers_remain_visible(self):
            self.boot(reminders=True,count=20,long_titles=True)
            markdown = self.push()
            self.assertLessEqual(len(markdown.encode()),3500)
            self.assertIn("10分钟后提醒", self.proactive_buttons)
            for index in range(1,21):
                self.assertIn(f"\n{index}. **第{self.payload_member(index-1)}号",markdown)

        def test_large_batch_only_visible_index_can_snooze(self):
            self.boot(reminders=True,count=25)
            text = self.push()
            self.assertIn("已展示前 20 项", text)
            self.assertNotIn("10分钟后提醒", self.proactive_buttons)
            self.send("全部10分钟后提醒",ref=self.proactive_ref,ok=False)
            self.assertFalse(self.state().get("timeSnoozes"))
            self.send("第20个10分钟后提醒",ref=self.proactive_ref)
            self.assertEqual(len(self.state()["timeSnoozes"]),1)
            self.assertEqual(self.owner.plans[self.payload_member(19)].instant, self.now+timedelta(minutes=10))

        def check_brief(self, slot):
            self.boot(reminders=True,deadline=True)
            self.now = self.now_utc = self.now.replace(hour=0 if slot=="morning" else 12,minute=0)
            values = dict(brief=dict(windows=False,qq=True,enabled=True,time="08:00",
                                     evening_enabled=True,evening_time="20:00",send_empty=True))
            from datetime import datetime
            class Clock(datetime):
                @classmethod
                def now(cls, tz=None):
                    return (self.now-timedelta(hours=1)).astimezone(tz)
            with patch("desktop_calendar.reminders.time_settings.datetime", Clock):
                self.owner.executor(lambda:self.owner._commit(
                    "save_settings","synthetic-"+slot,self.owner._cursor(),"reminders",values,route="verified"))
            text = self.push()
            self.assertEqual(self.notice.brief_slot,slot)
            self.assertIn("合成事项0",text)
            self.assertEqual(set(self.proactive_buttons),{"查看今天","查看本周","查看DDL"})
            self.send("查看简报",ref=self.proactive_ref)
            self.assertIn("合成事项0",self.markdown)
            self.send("查看DDL",ref=self.proactive_ref)
            self.assertIn("23:30",self.markdown)
            self.assertFalse(self.provider.messages)

        def test_scheduled_morning_brief_actions_and_reference(self):
            self.check_brief("morning")

        def test_scheduled_evening_brief_actions_and_reference(self):
            self.check_brief("evening")

    return Joint


if __name__ == "__main__":
    sys.exit(main())
