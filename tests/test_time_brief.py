import ast
from contextlib import closing
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from calendar_core import Event, Store
import desktop_calendar.reminders.time_brief as time_brief_mod
from desktop_calendar.reminders.time_brief import (
    build_qq_payload,
    build_time_brief,
    render_preview_text,
    render_qq_text,
    render_windows_notice,
    render_windows_summary,
    to_preview_dict,
)
from desktop_calendar.reminders.notification_model import Notice
from desktop_calendar.reminders.qq_reminders import QQReminderBackend, VerifiedBinding, notice_payload
from desktop_calendar.storage.sqlite_calendar_repository import SqliteCalendarRepository
from desktop_calendar.time_contract import decode_timing
from desktop_calendar.time_recurrence import ExceptionChange, Rule
from desktop_calendar.time_service import Item, calculate


SH = "Asia/Shanghai"
NY = "America/New_York"
PROACTIVE_SCHEMA = json.loads(
    (Path(__file__).resolve().parents[1] / "docs/proactive-notifications-v1.schema.json").read_text(encoding="utf-8")
)


def _validate_proactive_request(payload: dict) -> bool:
    defs = PROACTIVE_SCHEMA["$defs"]
    req_schema = {"$ref": "#/$defs/proactiveNotificationRequest"}

    def check(val, node) -> bool:
        if "$ref" in node:
            name = node["$ref"].split("/")[-1]
            return check(val, defs[name])
        if "type" in node:
            t = node["type"]
            if t == "object" and not isinstance(val, dict):
                return False
            if t == "array" and not isinstance(val, list):
                return False
            if t == "string" and not isinstance(val, str):
                return False
            if t == "boolean" and type(val) is not bool:
                return False
            if t == "integer" and (type(val) is bool or not isinstance(val, int)):
                return False
        if "const" in node and (type(val) is not type(node["const"]) or val != node["const"]):
            return False
        if "enum" in node and not any(type(val) is type(opt) and val == opt for opt in node["enum"]):
            return False
        if isinstance(val, str):
            if "minLength" in node and len(val) < node["minLength"]:
                return False
            if "maxLength" in node and len(val) > node["maxLength"]:
                return False
            if "pattern" in node and re.search(node["pattern"], val) is None:
                return False
        if type(val) is int:
            if "minimum" in node and val < node["minimum"]:
                return False
            if "maximum" in node and val > node["maximum"]:
                return False
        if isinstance(val, list):
            if "maxItems" in node and len(val) > node["maxItems"]:
                return False
            if "items" in node and not all(check(item, node["items"]) for item in val):
                return False
        if isinstance(val, dict):
            if "required" in node and not all(k in val for k in node["required"]):
                return False
            props = node.get("properties", {})
            if node.get("additionalProperties") is False and any(k not in props for k in val):
                return False
            for k, sub in props.items():
                if k in val and not check(val[k], sub):
                    return False
        if "not" in node and check(val, node["not"]):
            return False
        if "allOf" in node and not all(check(val, sub) for sub in node["allOf"]):
            return False
        if "anyOf" in node and not any(check(val, sub) for sub in node["anyOf"]):
            return False
        if "oneOf" in node and sum(1 for sub in node["oneOf"] if check(val, sub)) != 1:
            return False
        if "if" in node:
            if check(val, node["if"]):
                if "then" in node and not check(val, node["then"]):
                    return False
            elif "else" in node and not check(val, node["else"]):
                return False
        return True

    if not check(payload, req_schema):
        return False
    if "brief_counts" in payload:
        if sum(payload["brief_counts"].values()) != payload["count"]:
            return False
    return True


def _native_record(
    event_id: str,
    title: str,
    *,
    anchor=None,
    deadline=None,
    blocks=(),
    estimate=None,
    done: bool = False,
    event_type: str = "general",
    notes: str = "",
    category_id: str | None = None,
):
    return SimpleNamespace(
        fields={
            "id": event_id,
            "title": title,
            "due": "",
            "color": "#6687F2",
            "event_type": event_type,
            "reminder": None,
            "notes": notes,
            "done": done,
            "created_at": "2027-01-01T08:00:00",
            "snooze_until": None,
            "category_id": category_id,
            "color_mode": "override",
        },
        timing={
            "contract": 2,
            "anchor": anchor,
            "deadline": deadline,
            "estimateMinutes": estimate,
            "blocks": list(blocks),
        },
    )


def _moment(local: str, zone: str = SH, fold: int | None = None) -> dict:
    obj = {"local": local, "zone": zone}
    if fold is not None:
        obj["fold"] = fold
    return obj


def _block(block_id: str, start: str, end: str, *, zone: str = SH, availability: str = "busy",
           start_fold: int | None = None, end_fold: int | None = None) -> dict:
    return {
        "blockId": block_id,
        "start": _moment(start, zone, start_fold),
        "end": _moment(end, zone, end_fold),
        "availability": availability,
    }


def _snap(*events, date_states=None, series=None) -> dict:
    return {
        "events": list(events),
        "date_states": dict(date_states or {}),
        "series": dict(series or {}),
    }


def _binding(*, ctx_ver: int = 1, actions=("view_today", "view_week", "view_ddl")) -> VerifiedBinding:
    return VerifiedBinding(
        object(),
        1,
        "https://example.test",
        "worker-token",
        "qq-account-1",
        actions,
        ctx_ver,
    )


class TimeBriefTests(unittest.TestCase):
    def test_qq_expiry_uses_first_cutoff_and_never_extends_elapsed_window(self):
        for day, cutoff, expected in (
            ("2027-03-14", "02:30", "07:00"),
            ("2027-11-07", "01:30", "05:30"),
            ("2027-11-07", "04:00", "08:00"),
            ("2027-01-01", "04:00", "09:00"),
        ):
            with self.subTest(day=day, cutoff=cutoff):
                start = datetime.fromisoformat(day)
                utc = datetime.fromisoformat(day + ("T04:00Z" if day == "2027-11-07" else "T05:00Z"))
                brief = build_time_brief(_snap(), utc, NY)
                notice = Notice("a"*64, "brief", start, datetime.fromisoformat(day+"T"+cutoff),
                                (), time_brief=brief)
                payload = notice_payload(notice, _binding(), False)
                expiry = datetime.fromisoformat(day+"T"+expected+"Z")
                self.assertEqual(datetime.fromisoformat(payload["expires_at"]), expiry)
                self.assertEqual(datetime.fromisoformat(payload["triggered_at"]), utc)
                with patch("desktop_calendar.reminders.qq_reminders.datetime", wraps=datetime) as clock:
                    clock.now.return_value = expiry
                    backend = QQReminderBackend(lambda: None)
                    self.assertEqual(backend.submit(notice, _binding(), b"")[0], "expired")
                    clock.now.assert_called_once_with(timezone.utc)

    def test_qq_manual_test_uses_actual_instant_across_fall_back(self):
        now = datetime.fromisoformat("2027-11-07T05:59:00+00:00")
        brief = build_time_brief(_snap(), now + timedelta(hours=7), NY)
        notice = Notice("b"*64, "brief", now, now+timedelta(minutes=2), (),
                        time_brief=brief, manual_test=True)
        payload = notice_payload(notice, _binding(), False)
        self.assertEqual(payload["triggered_at"], "2027-11-07T01:59:00-04:00")
        self.assertEqual(payload["expires_at"], "2027-11-07T01:01:00-05:00")

    def test_plain_date_and_point_items_never_create_busy_time(self):
        day = "2027-01-06"
        now = datetime(2027, 1, 6, 8, 0, tzinfo=timezone(timedelta(hours=8)))
        snap = _snap(
            _native_record("plain-1", "提交月度总结", anchor={"kind": "date", "date": day}, estimate=45),
            _native_record("point-1", "电话同步", anchor={"kind": "point", "at": _moment(f"{day}T15:00")}),
            Event(id="legacy-point", title="旧版单点事项", due=f"{day}T11:30", has_time=True, event_type="general"),
        )
        brief = build_time_brief(snap, now, SH, slot="morning")
        self.assertEqual(brief.stats.today_total, 3)
        self.assertEqual(brief.stats.busy_minutes, 0)
        self.assertEqual(brief.stats.conflict_count, 0)
        self.assertEqual(brief.stats.scheduled_block_count, 0)
        self.assertEqual([e.event_id for e in brief.sections["todos"]], ["plain-1"])
        self.assertEqual([(e.event_id, e.time_label) for e in brief.sections["points"]],
                         [("legacy-point", "11:30"), ("point-1", "15:00")])
        preview = render_preview_text(brief)
        self.assertIn("预计 45 分钟", preview)
        self.assertNotIn("已安排忙碌", preview)

    def test_timed_blocks_estimate_and_busy_union(self):
        day = "2027-01-06"
        now = datetime(2027, 1, 6, 8, 0, tzinfo=timezone(timedelta(hours=8)))
        snap = _snap(
            _native_record("ev-a", "课题组周会", blocks=[_block("a", f"{day}T09:00", f"{day}T10:30")], estimate=240),
            _native_record("ev-b", "仪器校准", blocks=[_block("b", f"{day}T10:00", f"{day}T11:00")]),
            _native_record("ev-adj", "午间衔接", blocks=[_block("c", f"{day}T11:00", f"{day}T11:30")]),
            _native_record("ev-free", "自由阅读时段", blocks=[_block("d", f"{day}T10:00", f"{day}T12:00", availability="free")]),
        )
        brief = build_time_brief(snap, now, SH, slot="morning")
        # Busy union: [09:00, 11:30) = 150 min. Estimate 240 and free block do NOT add to busy_minutes.
        self.assertEqual(brief.stats.busy_minutes, 150)
        self.assertEqual(brief.stats.scheduled_block_count, 4)
        self.assertEqual(brief.stats.conflict_count, 1)
        conflict = brief.conflicts[0]
        self.assertEqual((conflict.first.event_id, conflict.second.event_id), ("ev-a", "ev-b"))
        self.assertEqual((conflict.start_clock, conflict.end_clock, conflict.overlap_minutes), ("10:00", "10:30", 30))
        self.assertFalse(conflict.same_item)

        # Verify exact match against authoritative time_service.calculate
        items = [Item(r.fields["id"], decode_timing(r.timing)) for r in snap["events"]]
        calc = calculate(items, day, "2027-01-07", SH, complete=True)
        expected_busy = round(sum((s.end - s.start).total_seconds() for s in calc.busy) / 60)
        self.assertEqual(brief.stats.busy_minutes, expected_busy)
        self.assertEqual(brief.stats.conflict_count, len(calc.conflicts))

    def test_all_day_free_vs_busy_and_availability_states(self):
        day = "2027-01-06"
        now = datetime(2027, 1, 6, 8, 0, tzinfo=timezone(timedelta(hours=8)))
        free_snap = _snap(
            _native_record("ad-free", "全天空闲会议", anchor={"kind": "allDay", "startDate": day, "endDate": day, "availability": "free"})
        )
        free_brief = build_time_brief(free_snap, now, SH)
        self.assertEqual(free_brief.stats.busy_minutes, 0)
        self.assertEqual(free_brief.sections["all_day"][0].time_label, "全天")

        busy_snap = _snap(
            _native_record("ad-busy", "全天封闭评审", anchor={"kind": "allDay", "startDate": day, "endDate": day, "availability": "out_of_office"}),
            _native_record("blk-1", "插空沟通", blocks=[_block("b1", f"{day}T10:00", f"{day}T10:45")]),
        )
        busy_brief = build_time_brief(busy_snap, now, SH)
        self.assertEqual(busy_brief.stats.busy_minutes, 1440)
        self.assertEqual(busy_brief.stats.conflict_count, 1)
        self.assertEqual(busy_brief.sections["all_day"][0].time_label, "全天（外出）")
        self.assertEqual(busy_brief.conflicts[0].overlap_minutes, 45)

    def test_cross_day_and_cross_midnight_single_count_and_boundaries(self):
        day = "2027-01-06"
        morning = datetime(2027, 1, 6, 8, 0, tzinfo=timezone(timedelta(hours=8)))
        evening = datetime(2027, 1, 6, 20, 0, tzinfo=timezone(timedelta(hours=8)))
        snap = _snap(
            _native_record("multi-span", "五日专项冲刺", anchor={"kind": "date", "startDate": "2027-01-04", "endDate": "2027-01-08"}),
            _native_record("from-yday", "昨日跨午夜实验", blocks=[_block("b1", "2027-01-05T22:00", "2027-01-06T02:00")]),
            _native_record("to-tmr", "今日跨午夜实验", blocks=[_block("b2", "2027-01-06T22:00", "2027-01-07T02:00")]),
            _native_record("until-midnight", "到零点为止", blocks=[_block("b3", "2027-01-06T20:00", "2027-01-07T00:00")]),
        )
        mb = build_time_brief(snap, morning, SH, slot="morning")
        eb = build_time_brief(snap, evening, SH, slot="evening")
        self.assertEqual(mb.stats.today_total, 4)
        self.assertEqual(eb.stats.today_total, 4)
        self.assertEqual(eb.total_listed_items, 4)
        # Clipped to 2027-01-06: 00:00-02:00 (120) + 20:00-24:00 (240, includes 22:00-24:00) = 360 min
        self.assertEqual(mb.stats.busy_minutes, 360)
        self.assertEqual(mb.stats.conflict_count, 1)  # 22:00-24:00 overlap between b2 & b3

        blocks_by_id = {e.event_id: e for e in mb.sections["timed_blocks"]}
        self.assertEqual(blocks_by_id["from-yday"].time_label, "昨日 22:00–今日 02:00")
        self.assertEqual(blocks_by_id["from-yday"].start_clock, "00:00")
        self.assertEqual(blocks_by_id["from-yday"].cross_midnight, "from_yesterday")
        self.assertEqual(blocks_by_id["to-tmr"].time_label, "今日 22:00–明日 02:00")
        self.assertEqual(blocks_by_id["to-tmr"].start_clock, "22:00")
        self.assertEqual(blocks_by_id["to-tmr"].cross_midnight, "to_tomorrow")
        self.assertEqual(blocks_by_id["until-midnight"].time_label, "20:00–24:00")
        self.assertIsNone(blocks_by_id["until-midnight"].cross_midnight)
        self.assertEqual((mb.sections["todos"][0].day_index, mb.sections["todos"][0].day_total), (3, 5))
        self.assertIn("第 3/5 天", render_preview_text(mb))
        # Exact midnight end does NOT leak into tomorrow
        self.assertEqual([e.event_id for e in eb.tomorrow], ["to-tmr"])

    def test_workday_cycle_and_skip_non_working_days(self):
        # 2027-01-04 (Mon), 2027-01-05 (Tue, leave -> skipped), 2027-01-06 (Wed, workday 2/3), 2027-01-07 (Thu, workday 3/3)
        states = {"2027-01-05": "leave"}
        snap = _snap(
            _native_record(
                "wd-native",
                "整理实验数据",
                anchor={"kind": "date", "startDate": "2027-01-04", "workdayCount": 3},
                deadline={"mode": "linked_end", "time": "18:00", "zone": SH},
            ),
            Event(
                id="wd-legacy",
                title="旧版工作日任务",
                due="2027-01-04T09:00",
                has_time=False,
                duration_days=3,
                skip_non_working_days=True,
                end_as_ddl=False,
            ),
            date_states=states,
        )
        # On skipped leave day 2027-01-05: neither appears in today's schedule; native shows upcoming DDL
        leave_brief = build_time_brief(snap, datetime(2027, 1, 5, 9, 0, tzinfo=timezone(timedelta(hours=8))), SH)
        self.assertEqual(leave_brief.stats.today_total, 0)
        self.assertEqual([e.event_id for e in leave_brief.sections["upcoming_deadlines"]], ["wd-native"])

        # On 2027-01-06: both at day 2/3 workdays
        wed_brief = build_time_brief(snap, datetime(2027, 1, 6, 9, 0, tzinfo=timezone(timedelta(hours=8))), SH)
        self.assertEqual(wed_brief.stats.today_total, 2)
        self.assertEqual([(e.event_id, e.day_index, e.day_total, e.workday_span) for e in wed_brief.sections["todos"]],
                         [("wd-native", 2, 3, True), ("wd-legacy", 2, 3, True)])
        self.assertIn("第 2/3 工作日", render_preview_text(wed_brief))

        # On 2027-01-07: linked_end deadline hits 3rd workday
        thu_brief = build_time_brief(snap, datetime(2027, 1, 7, 9, 0, tzinfo=timezone(timedelta(hours=8))), SH)
        self.assertEqual(thu_brief.sections["today_deadlines"][0].event_id, "wd-native")
        self.assertIn("第 3/3 工作日", thu_brief.sections["today_deadlines"][0].detail_label)

    def test_deadlines_fixed_linked_date_only_minute_overdue_and_past_deadline(self):
        day = "2027-01-06"
        snap = _snap(
            _native_record(
                "fixed-min",
                "分钟级截止",
                blocks=[_block("late-blk", f"{day}T18:00", f"{day}T19:00")],
                deadline={"mode": "fixed", "date": day, "time": "18:00", "zone": SH},
            ),
            _native_record(
                "linked-date",
                "仅日期末日截止",
                anchor={"kind": "date", "startDate": "2027-01-05", "endDate": day},
                deadline={"mode": "linked_end"},
            ),
            _native_record(
                "past-date-only",
                "昨日仅日期截止",
                deadline={"mode": "fixed", "date": "2027-01-05"},
            ),
        )
        # Exactly at 18:00 -> fixed-min is NOT overdue yet, date-only today is NOT overdue
        at_cutoff = build_time_brief(snap, datetime(2027, 1, 6, 18, 0, tzinfo=timezone(timedelta(hours=8))), SH, slot="evening")
        by_id = {e.event_id: e for e in at_cutoff.sections["today_deadlines"]}
        self.assertFalse(by_id["fixed-min"].overdue)
        self.assertFalse(by_id["linked-date"].overdue)
        self.assertTrue(by_id["fixed-min"].past_deadline)
        self.assertIn("晚于截止时间", by_id["fixed-min"].detail_label)
        self.assertEqual(at_cutoff.stats.today_total, 2)  # fixed-min + linked-date (NOT past-date-only)
        self.assertEqual([e.event_id for e in at_cutoff.sections["overdue_deadlines"]], ["past-date-only"])

        # At 18:01 -> fixed-min IS overdue, linked-date (date-only for 2027-01-06) is STILL NOT overdue
        after_cutoff = build_time_brief(snap, datetime(2027, 1, 6, 18, 1, tzinfo=timezone(timedelta(hours=8))), SH, slot="evening")
        by_id2 = {e.event_id: e for e in after_cutoff.sections["today_deadlines"]}
        self.assertTrue(by_id2["fixed-min"].overdue)
        self.assertFalse(by_id2["linked-date"].overdue)
        for brief,expected in ((at_cutoff,"upcoming"),(after_cutoff,"overdue")):
            groups = {r["title"]:r["group"] for r in brief._wire_items}
            self.assertEqual(groups["分钟级截止"],expected)
            self.assertEqual(groups["仅日期末日截止"],"upcoming")
            self.assertEqual(brief._wire_counts["overdue"],1 + int(expected=="overdue"))
            self.assertEqual(sum(brief._wire_counts.values()),3)

    def test_multi_block_same_item_dedup_and_self_overlap(self):
        day = "2027-01-06"
        now = datetime(2027, 1, 6, 8, 0, tzinfo=timezone(timedelta(hours=8)))
        snap = _snap(
            _native_record(
                "multi-blk",
                "多时段论文修订",
                blocks=[
                    _block("b1", f"{day}T09:00", f"{day}T10:30"),
                    _block("b2", f"{day}T10:00", f"{day}T11:30"),
                    _block("b3", f"{day}T15:00", f"{day}T16:00"),
                ],
                deadline={"mode": "fixed", "date": day, "time": "20:00", "zone": SH},
                done=False,
            ),
            _native_record("done-single", "已完成单块", blocks=[_block("d1", f"{day}T08:00", f"{day}T08:30")], done=True),
        )
        eb = build_time_brief(snap, now.replace(hour=21), SH, slot="evening")
        # 2 unique items today (multi-blk + done-single), 50% completion, NOT inflated by 3 blocks or DDL
        self.assertEqual((eb.stats.today_total, eb.stats.today_completed, eb.stats.today_remaining, eb.stats.completion_percent),
                         (2, 1, 1, 50))
        self.assertEqual([e.block_id for e in eb.sections["timed_blocks"]], ["b1", "b2", "b3"])
        self.assertEqual(eb.stats.conflict_count, 1)
        self.assertTrue(eb.conflicts[0].same_item)
        self.assertIn("同事项时段重叠", render_preview_text(eb))
        self.assertEqual(eb.total_listed_items, 1)

    def test_evening_brief_completion_no_inferred_done_tomorrow_and_no_mutation(self):
        day = "2027-01-06"
        snap = _snap(
            _native_record("past-unfinished", "上午未勾选会议", blocks=[_block("p1", f"{day}T09:00", f"{day}T10:00")], done=False),
            _native_record("done-item", "已完成核对", anchor={"kind": "date", "date": day}, done=True),
            _native_record("tmr-urgent", "明日加急待办", anchor={"kind": "date", "date": "2027-01-07"}, event_type="urgent"),
            _native_record("tmr-normal", "明日普通待办", anchor={"kind": "date", "date": "2027-01-07"}, event_type="general"),
            _native_record("tmr-blk", "明日评审", blocks=[_block("tb1", "2027-01-07T10:00", "2027-01-07T11:00")]),
        )
        before = deepcopy(snap)
        eb = build_time_brief(snap, datetime(2027, 1, 6, 19, 0, tzinfo=timezone(timedelta(hours=8))), SH, slot="evening")
        # Past block with done=False MUST remain unfinished!
        self.assertEqual((eb.stats.today_total, eb.stats.today_completed, eb.stats.today_remaining, eb.stats.completion_percent),
                         (2, 1, 1, 50))
        self.assertEqual([e.event_id for e in eb.sections["timed_blocks"]], ["past-unfinished"])
        self.assertEqual([e.event_id for e in eb.tomorrow], ["tmr-blk", "tmr-urgent"])
        self.assertEqual(snap, before)

    def test_recurring_instances_distinct_identity_and_incomplete_expansion(self):
        day = "2027-01-06"
        now = datetime(2027, 1, 6, 19, 0, tzinfo=timezone(timedelta(hours=8)))
        template = _native_record("standup", "团队站会", blocks=[_block("s1", "2027-01-04T09:30", "2027-01-04T09:45")])
        # Move Jan 5 instance onto Jan 6 and mark Jan 6 original instance completed
        moved_timing = decode_timing({
            "contract": 2,
            "anchor": None,
            "deadline": None,
            "estimateMinutes": None,
            "blocks": [_block("s1", f"{day}T16:00", f"{day}T16:15")],
        })
        rule = Rule(series_id="ser-standup", frequency="daily")
        exceptions = {
            date(2027, 1, 5): ExceptionChange(timing=moved_timing, completed=False),
            date(2027, 1, 6): ExceptionChange(timing=decode_timing(template.timing), completed=True),
        }
        # Note: adjust Jan 6 exception block to Jan 6 09:30-09:45 so both fall on Jan 6
        exceptions[date(2027, 1, 6)] = ExceptionChange(
            timing=decode_timing({
                "contract": 2, "anchor": None, "deadline": None, "estimateMinutes": None,
                "blocks": [_block("s1", f"{day}T09:30", f"{day}T09:45")],
            }),
            completed=True,
        )
        snap = _snap(template, series={"standup": (rule, exceptions)})
        eb = build_time_brief(snap, now, SH, slot="evening")
        self.assertFalse(eb.stats.incomplete)
        # Same event_id, TWO distinct occurrence_ids on Jan 6: one done, one not done!
        self.assertEqual((eb.stats.today_total, eb.stats.today_completed, eb.stats.today_remaining, eb.stats.completion_percent),
                         (2, 1, 1, 50))
        self.assertEqual(len(eb.sections["timed_blocks"]), 1)
        self.assertIsNotNone(eb.sections["timed_blocks"][0].occurrence_id)

        # Now exhaust page_budget -> incomplete=True, no misleading complete statistics
        incomplete_eb = build_time_brief(
            _snap(template, series={"standup": (Rule(series_id="ser-long", frequency="daily", count=50), {})}),
            now,
            SH,
            slot="evening",
            page_budget=1,
            expand_budget=5,
        )
        self.assertTrue(incomplete_eb.stats.incomplete)
        self.assertIn("incomplete_source", incomplete_eb.stats.issues)
        self.assertIsNone(incomplete_eb.stats.today_total)
        self.assertIsNone(incomplete_eb.stats.completion_percent)
        self.assertIsNone(incomplete_eb.stats.busy_minutes)
        self.assertIsNone(incomplete_eb.stats.conflict_count)
        self.assertIn("暂不计算完整完成率", render_preview_text(incomplete_eb))
        payload = build_qq_payload(
            incomplete_eb,
            _binding(ctx_ver=1),
            notification_id="a" * 64,
            triggered_at=now,
            expires_at=now + timedelta(hours=2),
        )
        self.assertEqual(payload["brief_context"], {"slot": "evening"})
        self.assertNotIn("completion", payload["brief_context"])
        self.assertTrue(_validate_proactive_request(payload))

    def test_dst_spring_forward_fall_back_and_cross_timezone(self):
        # 1. Spring forward in New York (2026-03-08: 02:00 jumps to 03:00 -> 23h day)
        spring_day = "2026-03-08"
        spring_snap = _snap(
            _native_record("ny-spring", "跨跳跃窗口值守", blocks=[_block("sp1", f"{spring_day}T01:30", f"{spring_day}T03:30", zone=NY)]),
            _native_record("ny-allday-busy", "全天占用", anchor={"kind": "allDay", "startDate": spring_day, "endDate": spring_day, "availability": "busy"}),
        )
        sb = build_time_brief(spring_snap, datetime(2026, 3, 8, 8, 0, tzinfo=timezone(timedelta(hours=-4))), NY)
        self.assertEqual(sb.stats.busy_minutes, 1380)
        self.assertIn("01:30(-05:00)–03:30(-04:00)", sb.sections["timed_blocks"][0].time_label)

        # 2. Fall back in New York (2026-11-01: 01:30 fold=0 -> 01:30 fold=1 = 60 min; 25h day)
        fall_day = "2026-11-01"
        fall_snap = _snap(
            _native_record(
                "ny-fold",
                "折返小时操作",
                blocks=[_block("fb1", f"{fall_day}T01:30", f"{fall_day}T01:30", zone=NY, start_fold=0, end_fold=1)],
            ),
            _native_record(
                "ny-fold-pt",
                "第二次 01:30 提醒点",
                anchor={"kind": "point", "at": _moment(f"{fall_day}T01:30", NY, fold=1)},
            ),
        )
        fb = build_time_brief(fall_snap, datetime(2026, 11, 1, 7, 0, tzinfo=timezone(timedelta(hours=-5))), NY)
        self.assertEqual(fb.stats.busy_minutes, 60)
        self.assertEqual(fb.sections["timed_blocks"][0].time_label, "01:30(-04:00)–01:30(-05:00)")
        self.assertEqual(fb.sections["points"][0].time_label, "01:30(-05:00)")

        # 3. Cross-timezone projection (UTC block & NY deadline displayed in Asia/Shanghai; floating date unshifted)
        cross_snap = _snap(
            _native_record(
                "utc-blk",
                "国际同步会议",
                blocks=[_block("u1", "2027-01-06T01:00", "2027-01-06T02:30", zone="UTC")],
            ),
            _native_record(
                "ny-ddl",
                "纽约截止提交",
                deadline={"mode": "fixed", "date": "2027-01-05", "time": "23:00", "zone": NY},
            ),
            _native_record(
                "floating-date",
                "本地日期事项",
                anchor={"kind": "date", "date": "2027-01-06"},
            ),
        )
        cb = build_time_brief(cross_snap, datetime(2027, 1, 6, 8, 0, tzinfo=timezone(timedelta(hours=8))), SH)
        self.assertEqual(cb.sections["timed_blocks"][0].time_label, "09:00–10:30")
        # 2027-01-05 23:00 EST (-05:00) == 2027-01-06 12:00 Asia/Shanghai (+08:00)
        self.assertEqual(cb.sections["today_deadlines"][0].time_label, "12:00 截止")
        self.assertEqual(cb.sections["todos"][0].event_id, "floating-date")

    def test_empty_schedule_morning_and_evening(self):
        now = datetime(2027, 1, 6, 8, 0, tzinfo=timezone(timedelta(hours=8)))
        for slot in ("morning", "evening"):
            with self.subTest(slot=slot):
                brief = build_time_brief(_snap(), now, SH, slot=slot)
                self.assertFalse(brief.has_content)
                self.assertEqual(brief.total_listed_items, 0)
                self.assertEqual(brief.stats.today_total, 0)
                self.assertIsNone(brief.stats.completion_percent)
                expected_empty = "没有需要列入简报的事项" if slot == "morning" else "没有可统计的事项"
                self.assertIn(expected_empty, render_windows_summary(brief))
                payload = build_qq_payload(
                    brief,
                    _binding(ctx_ver=1),
                    notification_id="b" * 64,
                    triggered_at=now,
                    expires_at=now + timedelta(hours=2),
                )
                self.assertTrue(_validate_proactive_request(payload))
                self.assertEqual(payload["count"], 0)

    def test_v1_deadline_preview_reserves_one_future_row_only_if_needed(self):
        now = datetime(2027, 1, 6, 0, tzinfo=timezone.utc)
        for future in (False, True):
            dates = ["2027-01-06"]*5 + (["2027-01-07"] if future else [])
            events = [_native_record(f"d{i}", f"Deadline {i}", deadline={
                "mode":"fixed", "date":day, "time":"17:00", "zone":SH,
            }) for i, day in enumerate(dates)]
            brief = build_time_brief(_snap(*events), now, SH)
            payload = build_qq_payload(brief, _binding(), notification_id="a"*64,
                                       triggered_at=now, expires_at=now+timedelta(hours=4))
            self.assertEqual([r["date"] for r in payload["items"]], dates[:3]+dates[-1:])
            self.assertEqual(payload["brief_counts"]["upcoming"], len(dates))
            self.assertTrue(_validate_proactive_request(payload))

    def test_large_volume_truncation_and_qq_v1_schema_compliance(self):
        day = "2027-01-06"
        now = datetime(2027, 1, 6, 8, 0, tzinfo=timezone(timedelta(hours=8)))
        long_suffix = "超长实验详情\n带换行符" + "测" * 220
        events = []
        for idx in range(60):
            events.append(_native_record(
                f"blk-{idx:02d}",
                f"定时安排-{idx:02d} {long_suffix}",
                blocks=[_block(f"b{idx}", f"{day}T{8 + (idx % 12):02d}:00", f"{day}T{8 + (idx % 12):02d}:30")],
            ))
        for idx in range(15):
            events.append(_native_record(f"todo-{idx:02d}", f"待办-{idx:02d} {long_suffix}", anchor={"kind": "date", "date": day}))
        for idx in range(10):
            events.append(_native_record(f"ddl-{idx:02d}", f"近期DDL-{idx:02d} {long_suffix}",
                                       deadline={"mode": "fixed", "date": "2027-01-07", "time": "17:00", "zone": SH}))

        brief = build_time_brief(_snap(*events), now, SH, slot="morning")
        self.assertEqual(brief.total_listed_items, 85)
        win_text = render_windows_summary(brief)
        self.assertIn("共 85 项", win_text)
        self.assertLessEqual(len(win_text.splitlines()), 5)

        qq_text = render_qq_text(brief)
        self.assertLessEqual(len(qq_text.encode("utf-8")), 1900)
        self.assertNotIn("\0", qq_text)

        payload = build_qq_payload(
            brief,
            _binding(ctx_ver=1),
            notification_id="c" * 64,
            triggered_at=now,
            expires_at=now + timedelta(hours=4),
        )
        self.assertEqual(payload["count"], 85)
        self.assertLessEqual(len(payload["items"]), 50)
        self.assertLessEqual(len(payload["fallback_text"].encode("utf-8")), 1900)
        self.assertTrue(_validate_proactive_request(payload))

        # Protocol v1 rejects >500 items on QQ proactive payload while preview still works
        huge = _snap(*(_native_record(f"h-{i}", f"事项-{i}", anchor={"kind": "date", "date": day}) for i in range(505)))
        huge_brief = build_time_brief(huge, now, SH)
        self.assertEqual(huge_brief.total_listed_items, 505)
        self.assertLessEqual(len(render_qq_text(huge_brief).encode("utf-8")), 1900)
        with self.assertRaises(ValueError):
            build_qq_payload(
                huge_brief,
                _binding(ctx_ver=1),
                notification_id="d" * 64,
                triggered_at=now,
                expires_at=now + timedelta(hours=2),
            )

    def test_privacy_mode_zero_leakage_across_all_channels(self):
        day = "2027-01-06"
        now = datetime(2027, 1, 6, 18, 30, tzinfo=timezone(timedelta(hours=8)))
        secrets_tokens = (
            "绝密课题名称",
            "机密会议A",
            "敏感备忘内容",
            "cat-secret-id",
            "secret-event-01",
            "secret-blk-01",
            "冲突",
            "逾期",
            "09:15",
            "10:45",
            "50%",
        )
        snap = _snap(
            _native_record(
                "secret-event-01",
                "绝密课题名称",
                blocks=[_block("secret-blk-01", f"{day}T09:15", f"{day}T10:45")],
                notes="敏感备忘内容",
                category_id="cat-secret-id",
            ),
            _native_record(
                "secret-event-02",
                "机密会议A",
                blocks=[_block("secret-blk-02", f"{day}T10:00", f"{day}T11:00")],
                deadline={"mode": "fixed", "date": day, "time": "17:00", "zone": SH},
            ),
            _native_record("secret-done", "保密已完成项", anchor={"kind": "date", "date": day}, done=True),
            _native_record("secret-tmr", "明日保密安排", blocks=[_block("tb", "2027-01-07T09:00", "2027-01-07T10:00")]),
        )
        for slot in ("morning", "evening"):
            for ctx_ver in (0, 1):
                with self.subTest(slot=slot, ctx_ver=ctx_ver):
                    brief = build_time_brief(snap, now, SH, slot=slot, private=True)
                    self.assertTrue(brief.private)
                    self.assertEqual(brief.sections, {})
                    self.assertEqual(brief.conflicts, ())
                    self.assertEqual(brief.tomorrow, ())
                    self.assertIsNone(brief.stats.today_total)
                    self.assertIsNone(brief.stats.completion_percent)

                    notice = render_windows_notice(brief)
                    qq_text = render_qq_text(brief)
                    preview_text = render_preview_text(brief)
                    preview_dict = to_preview_dict(brief)
                    payload = build_qq_payload(
                        brief,
                        _binding(ctx_ver=ctx_ver),
                        notification_id="e" * 64,
                        triggered_at=now,
                        expires_at=now + timedelta(hours=2),
                    )
                    self.assertTrue(_validate_proactive_request(payload))
                    self.assertEqual(payload["items"], [])
                    self.assertEqual(payload["actions"], [])
                    self.assertNotIn("brief_counts", payload)
                    if ctx_ver == 1:
                        self.assertEqual(payload["brief_context"], {"slot": slot})
                    else:
                        self.assertNotIn("brief_context", payload)

                    blob = json.dumps(
                        {
                            "notice": notice,
                            "qq_text": qq_text,
                            "preview_text": preview_text,
                            "preview_dict": preview_dict,
                            "payload": payload,
                        },
                        ensure_ascii=False,
                    )
                    for token in secrets_tokens:
                        self.assertNotIn(token, blob)

    def test_legacy_store_compatibility_config_toggles_and_scopes(self):
        # Verify time_brief.py never calls datetime.now() or date.today()
        source_tree = ast.parse(Path(time_brief_mod.__file__).read_text(encoding="utf-8"))
        for node in ast.walk(source_tree):
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                self.assertFalse(
                    node.value.id in ("datetime", "date") and node.attr in ("now", "today"),
                    f"Ambient clock call forbidden: {node.value.id}.{node.attr}",
                )

        with TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "legacy.sqlite3", repository_factory=SqliteCalendarRepository)
            with closing(store.repository):
                store.upsert(Event(id="l-timed", title="旧版定时", due="2027-01-06T10:00", has_time=True))
                store.upsert(Event(id="l-untimed", title="旧版待办", due="2027-01-06T00:00", has_time=False))
                store.upsert(Event(id="l-ddl-today", title="旧版今日DDL", due="2027-01-06T18:00", has_time=True, event_type="ddl"))
                store.upsert(Event(id="l-ddl-dateonly", title="旧版纯日期DDL", due="2027-01-06T00:00", has_time=False, event_type="ddl"))
                store.upsert(Event(id="l-ddl-future", title="旧版未来DDL", due="2027-01-08T09:00", has_time=True, event_type="ddl"))
                store.upsert(Event(id="l-ddl-past", title="旧版逾期DDL", due="2027-01-05T09:00", has_time=True, event_type="ddl"))
                store.upsert(Event(id="l-done", title="旧版已完成", due="2027-01-06T08:00", has_time=True, done=True))

                now = datetime(2027, 1, 6, 12, 0, tzinfo=timezone(timedelta(hours=8)))
                # Default config
                brief = build_time_brief(store, now, SH, {})
                self.assertEqual(brief.stats.today_total, 5)
                self.assertEqual(brief.stats.today_completed, 1)
                self.assertEqual([e.event_id for e in brief.sections["points"]], ["l-timed"])
                self.assertEqual([e.event_id for e in brief.sections["todos"]], ["l-untimed"])
                self.assertEqual([e.event_id for e in brief.sections["today_deadlines"]], ["l-ddl-today", "l-ddl-dateonly"])
                # Date-only legacy DDL is NOT overdue at noon on its due date
                self.assertFalse(brief.sections["today_deadlines"][1].overdue)
                self.assertEqual([e.event_id for e in brief.sections["overdue_deadlines"]], ["l-ddl-past"])
                self.assertEqual([e.event_id for e in brief.sections["upcoming_deadlines"]], ["l-ddl-future"])

                # Toggling timed=False moves timed item into unfinished fallback
                no_timed = build_time_brief(store, now, SH, {"timed": False, "unfinished": True})
                self.assertEqual(no_timed.sections["points"], ())
                self.assertEqual([e.event_id for e in no_timed.sections["unfinished"]], ["l-timed"])

                # scope="ddl" and scope="remaining"
                ddl_only = build_time_brief(store, now, SH, {}, scope="ddl")
                self.assertEqual(ddl_only.sections["points"], ())
                self.assertEqual(ddl_only.sections["todos"], ())
                self.assertEqual(len(ddl_only.sections["today_deadlines"]), 2)
                self.assertEqual(len(ddl_only.sections["overdue_deadlines"]), 1)
                self.assertEqual(len(ddl_only.sections["upcoming_deadlines"]), 1)

                remaining = build_time_brief(store, now, SH, {"timed": False, "untimed": False}, scope="remaining")
                self.assertEqual(remaining.sections["overdue_deadlines"], ())
                self.assertEqual(remaining.sections["upcoming_deadlines"], ())
                self.assertEqual([e.event_id for e in remaining.sections["points"]], ["l-timed"])
                self.assertEqual([e.event_id for e in remaining.sections["todos"]], ["l-untimed"])

                # Backward-compatible preview dict keys
                pdict = to_preview_dict(build_time_brief(store, now, SH, {}, slot="evening"))
                self.assertEqual(set(pdict) >= {"at", "count", "titles", "progress", "sections", "stats"}, True)
                self.assertEqual(pdict["at"], "2027-01-06T12:00")
                self.assertEqual(pdict["count"], 6)
                self.assertIn("完成率 20%", pdict["progress"])

    def test_fixture_te7a_matches_live_generation(self):
        fixture_path = Path(__file__).resolve().parents[1] / "tests/fixtures/te7a-time-brief.json"
        data = json.loads(fixture_path.read_text(encoding="utf-8"))
        snap = {
            "date_states": data["snapshot"]["date_states"],
            "events": [SimpleNamespace(fields=e["fields"], timing=e["timing"]) for e in data["snapshot"]["events"]],
            "series": {},
        }
        morning_now = datetime.fromisoformat(data["morningNow"])
        evening_now = datetime.fromisoformat(data["eveningNow"])

        mb = build_time_brief(snap, morning_now, data["zone"], data["config"], slot="morning")
        eb = build_time_brief(snap, evening_now, data["zone"], data["config"], slot="evening")

        exp_m = data["expected"]["morning"]
        self.assertEqual(mb.stats.today_total, exp_m["todayTotal"])
        self.assertEqual(mb.stats.today_completed, exp_m["todayCompleted"])
        self.assertEqual(mb.stats.today_remaining, exp_m["todayRemaining"])
        self.assertEqual(mb.stats.busy_minutes, exp_m["busyMinutes"])
        self.assertEqual(mb.stats.scheduled_block_count, exp_m["scheduledBlockCount"])
        self.assertEqual(mb.stats.conflict_count, exp_m["conflictCount"])
        self.assertEqual(mb.stats.today_ddl_count, exp_m["todayDdlCount"])
        self.assertEqual(mb.stats.overdue_ddl_count, exp_m["overdueDdlCount"])
        self.assertEqual(mb.stats.upcoming_ddl_count, exp_m["upcomingDdlCount"])
        self.assertEqual(mb.total_listed_items, exp_m["totalListedItems"])

        exp_e = data["expected"]["evening"]
        self.assertEqual(eb.stats.today_total, exp_e["todayTotal"])
        self.assertEqual(eb.stats.today_completed, exp_e["todayCompleted"])
        self.assertEqual(eb.stats.today_remaining, exp_e["todayRemaining"])
        self.assertEqual(eb.stats.completion_percent, exp_e["completionPercent"])
        self.assertEqual(eb.stats.busy_minutes, exp_e["busyMinutes"])
        self.assertEqual(eb.stats.scheduled_block_count, exp_e["scheduledBlockCount"])
        self.assertEqual(eb.stats.conflict_count, exp_e["conflictCount"])
        self.assertEqual(eb.stats.tomorrow_count, exp_e["tomorrowCount"])
        self.assertEqual(eb.total_listed_items, exp_e["totalListedItems"])

        # Both morning and evening QQ payloads pass authoritative JSON Schema check
        for slot_brief, at in ((mb, morning_now), (eb, evening_now)):
            payload = build_qq_payload(
                slot_brief,
                _binding(ctx_ver=1),
                notification_id="f" * 64,
                triggered_at=at,
                expires_at=at + timedelta(hours=4),
            )
            self.assertTrue(_validate_proactive_request(payload))
            self.assertLessEqual(len(payload["fallback_text"].encode("utf-8")), 1900)

    def test_aggregate_and_projection_parity(self):
        from dataclasses import asdict
        from desktop_calendar.storage.time_records import Aggregate, COMMON
        from desktop_calendar.time_projection import project

        with TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "mixed.sqlite3", repository_factory=SqliteCalendarRepository)
            with closing(store.repository):
                legacy = Event(
                    id="legacy-end-ddl",
                    title="旧版工作日末日DDL",
                    due="2027-01-05T17:30",
                    has_time=True,
                    duration_days=2,
                    skip_non_working_days=True,
                    end_as_ddl=True,
                )
                store.upsert(legacy)
                fields = asdict(Event("native-blk", "原生时段日程", "", reminder=None))
                agg = Aggregate(
                    {k: fields[k] for k in COMMON},
                    {
                        "contract": 2,
                        "anchor": None,
                        "deadline": None,
                        "estimateMinutes": 60,
                        "blocks": [_block("b1", "2027-01-06T09:00", "2027-01-06T10:30")],
                    },
                    {"mode": "off"},
                )
                snap = {
                    "events": [store.events[0], agg],
                    "date_states": dict(store.date_states),
                    "series": {},
                }
                now = datetime(2027, 1, 6, 8, 0, tzinfo=timezone(timedelta(hours=8)))
                brief = build_time_brief(snap, now, SH, slot="morning")
                proj = project(
                    snap,
                    {
                        "fromDate": "2027-01-06",
                        "toDateExclusive": "2027-01-07",
                        "zone": SH,
                        "working": [],
                        "cursor": "c1",
                    },
                    "c1",
                )
                self.assertEqual(brief.stats.today_total, len(proj["days"][0]["items"]))
                self.assertEqual(brief.stats.scheduled_block_count, len(proj["days"][0]["slices"]))
                self.assertEqual(brief.stats.today_ddl_count, len(proj["days"][0]["deadlines"]))
                self.assertEqual(brief.stats.busy_minutes, 90)
                self.assertEqual([e.event_id for e in brief.sections["timed_blocks"]], ["native-blk"])
                self.assertEqual([e.event_id for e in brief.sections["today_deadlines"]], ["legacy-end-ddl"])
                self.assertEqual(brief.sections["today_deadlines"][0].day_index, 2)
                self.assertEqual(brief.sections["today_deadlines"][0].day_total, 2)
                self.assertTrue(brief.sections["today_deadlines"][0].workday_span)

