"""TE-7A time-aware morning & evening brief generator.

Pure, read-only projection over decoded TE timings and legacy Store events.
Reuses authoritative time calculations from time_contract, time_service,
time_recurrence, and time_projection without mutating calendar state, calling
system clocks, accessing private memos/journals/credentials, or calling LLMs.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import re
from typing import Any

from calendar_core import Store, WEEKDAYS
from desktop_calendar.reminders.notification_model import (
    BRIEF_GROUP_QUOTAS,
    BRIEF_SLOTS,
    BRIEF_TITLES,
    brief_settings,
    compact_brief_line,
)
from desktop_calendar.reminders.qq_reminders import ACTIONS, MAX_BRIEF_COMPLETION_TOTAL
from desktop_calendar.time_contract import (
    DAY,
    Moment,
    TimeContractError,
    _check,
    _day,
    _zone,
)
from desktop_calendar.time_projection import DayPolicy, decode_item
from desktop_calendar.time_recurrence import expand
from desktop_calendar.time_service import (
    Conflict,
    Item,
    Target,
    _boundary,
    calculate,
    overdue,
    past_deadline,
)


BRIEF_SCOPES = ("agenda", "ddl", "remaining")

SECTION_ORDER = (
    "today_deadlines",
    "timed_blocks",
    "points",
    "all_day",
    "todos",
    "unfinished",
    "overdue_deadlines",
    "upcoming_deadlines",
)

MORNING_SECTION_LABELS = {
    "today_deadlines": "今日截止",
    "timed_blocks": "今日日程",
    "points": "时间点",
    "all_day": "全天事项",
    "todos": "今日待办",
    "unfinished": "当天未完成",
    "overdue_deadlines": "已逾期 DDL",
    "upcoming_deadlines": "近期 DDL",
    "tomorrow": "明日重要安排",
}

EVENING_SECTION_LABELS = {
    "today_deadlines": "今日未完成截止",
    "timed_blocks": "未完成定时安排",
    "points": "未完成时间点",
    "all_day": "未完成全天事项",
    "todos": "未完成待办",
    "unfinished": "尚未完成事项",
    "overdue_deadlines": "已逾期 DDL",
    "upcoming_deadlines": "近期 DDL",
    "tomorrow": "明日重要安排",
}

AVAILABILITY_LABELS = {
    "free": "空闲",
    "busy": "忙碌",
    "tentative": "暂定",
    "out_of_office": "外出",
    "working_elsewhere": "异地办公",
    "unknown": "状态未知",
}

QQ_SECTION_QUOTAS = {
    "overdue_deadlines": 3,
    "today_deadlines": 4,
    "timed_blocks": 5,
    "points": 3,
    "all_day": 2,
    "todos": 3,
    "unfinished": 3,
    "upcoming_deadlines": 3,
    "tomorrow": 4,
}

QQ_MAX_CONFLICTS = 2
WINDOWS_MAX_ITEMS = 3
DEFAULT_QQ_MAX_BYTES = 1900

_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")

_WIRE_GROUP_ORDER = (
    ("today_deadlines", "upcoming"),
    ("overdue_deadlines", "overdue"),
    ("upcoming_deadlines", "upcoming"),
    ("timed_blocks", "timed"),
    ("points", "timed"),
    ("all_day", "untimed"),
    ("todos", "untimed"),
    ("unfinished", "unfinished"),
)

_WINDOWS_PRIORITY = (
    "overdue_deadlines",
    "today_deadlines",
    "timed_blocks",
    "points",
    "all_day",
    "todos",
    "unfinished",
    "upcoming_deadlines",
    "tomorrow",
)


@dataclass(frozen=True)
class BriefEntry:
    section: str
    event_id: str
    occurrence_id: str | None
    block_id: str | None
    title: str
    date: str
    time_label: str
    detail_label: str = ""
    start_clock: str = ""
    end_clock: str = ""
    legacy: bool = False
    completed: bool = False
    availability: str | None = None
    deadline_mode: str = "none"
    overdue: bool = False
    days_remaining: int | None = None
    day_index: int | None = None
    day_total: int | None = None
    workday_span: bool = False
    cross_midnight: str | None = None
    estimate_minutes: int | None = None
    past_deadline: bool = False
    subkind: str = ""


@dataclass(frozen=True)
class BriefConflict:
    first: Target
    second: Target
    first_title: str
    second_title: str
    start_clock: str
    end_clock: str
    overlap_minutes: int
    same_item: bool


@dataclass(frozen=True)
class BriefStats:
    today_total: int | None
    today_completed: int | None
    today_remaining: int | None
    completion_percent: int | None
    busy_minutes: int | None
    scheduled_block_count: int | None
    conflict_count: int | None
    today_ddl_count: int | None
    overdue_ddl_count: int | None
    upcoming_ddl_count: int | None
    tomorrow_count: int | None
    incomplete: bool
    issues: tuple[str, ...] = ()
    warnings: tuple[dict[str, str], ...] = ()


@dataclass(frozen=True)
class TimeBrief:
    slot: str
    scope: str
    brief_date: date
    generated_at: datetime
    zone: str
    private: bool
    has_content: bool
    total_listed_items: int
    headline: str
    completion_line: str
    stats: BriefStats
    sections: dict[str, tuple[BriefEntry, ...]]
    conflicts: tuple[BriefConflict, ...] = ()
    tomorrow: tuple[BriefEntry, ...] = ()
    tomorrow_conflicts: tuple[BriefConflict, ...] = ()
    _wire_items: tuple[dict[str, Any], ...] = ()
    _wire_counts: dict[str, int] | None = None
    _completion_enabled: bool = False


def snapshot_from_store(store: Store) -> dict[str, Any]:
    """Read-only adapter extracting events and date states from a legacy Store."""
    return {
        "events": list(store.events),
        "date_states": dict(store.date_states),
        "series": {},
    }


def _sanitize_title(raw: Any) -> str:
    cleaned = " ".join(str("" if raw is None else raw).replace("\0", " ").split())
    if not cleaned:
        return "未命名事项"
    return cleaned[:200]


def format_duration_zh(minutes: int) -> str:
    """Format a non-negative integer minute duration naturally in Chinese."""
    if minutes <= 0:
        return "0 分钟"
    hours, rem = divmod(minutes, 60)
    if hours and rem:
        return f"{hours} 小时 {rem} 分钟"
    if hours:
        return f"{hours} 小时"
    return f"{rem} 分钟"


def _greeting_zh(when: datetime) -> str:
    hour = when.hour
    if hour < 5:
        return "凌晨好"
    if hour < 11:
        return "早上好"
    if hour < 13:
        return "中午好"
    if hour < 18:
        return "下午好"
    return "晚上好"


def _date_heading_zh(day: date) -> str:
    return f"{day:%Y-%m-%d}（{WEEKDAYS[day.weekday()]}）"


def _relative_day_zh(day: date, ref_date: date) -> str:
    delta = (day - ref_date).days
    if delta == -1:
        return "昨日"
    if delta == 0:
        return "今日"
    if delta == 1:
        return "明日"
    if day.year == ref_date.year:
        return f"{day:%m-%d}"
    return day.isoformat()


def _is_fold_ambiguous(instant: datetime, tz: Any) -> bool:
    local_wall = instant.astimezone(tz).replace(tzinfo=None)
    resolved = set()
    for fold in (0, 1):
        candidate = local_wall.replace(tzinfo=tz, fold=fold).astimezone(timezone.utc)
        back = candidate.astimezone(tz)
        if back.replace(tzinfo=None) == local_wall and back.fold == fold:
            resolved.add(candidate)
    return len(resolved) == 2


def _format_offset(dt: datetime) -> str:
    offset = dt.utcoffset()
    if offset is None:
        return ""
    total_minutes = round(offset.total_seconds() / 60)
    sign = "+" if total_minutes >= 0 else "-"
    total_minutes = abs(total_minutes)
    hours, mins = divmod(total_minutes, 60)
    return f"{sign}{hours:02d}:{mins:02d}"


def _format_clock(instant: datetime, tz: Any, *, include_offset: bool = False) -> str:
    local_dt = instant.astimezone(tz)
    clock = local_dt.strftime("%H:%M")
    if include_offset:
        return f"{clock}({_format_offset(local_dt)})"
    return clock


def _format_block_range(
    start_instant: datetime,
    end_instant: datetime,
    ref_date: date,
    display_day: date,
    tz: Any,
) -> tuple[str, str, str, str | None]:
    start_dt = start_instant.astimezone(tz)
    end_dt = end_instant.astimezone(tz)
    start_amb = _is_fold_ambiguous(start_instant, tz)
    end_amb = _is_fold_ambiguous(end_instant, tz)
    cross_offset = start_dt.utcoffset() != end_dt.utcoffset()
    include_offset = start_amb or end_amb or cross_offset

    day_start = _boundary(display_day, tz)
    start_clock = "00:00" if start_instant < day_start else start_dt.strftime("%H:%M")
    end_clock = end_dt.strftime("%H:%M")
    s_text = _format_clock(start_instant, tz, include_offset=include_offset)

    next_boundary = _boundary(display_day + DAY, tz)
    if end_instant == next_boundary:
        end_clock = "24:00"
        e_text = f"24:00({_format_offset(end_dt)})" if include_offset else "24:00"
        if start_dt.date() == display_day:
            return f"{s_text}–{e_text}", start_clock, end_clock, None
        s_day_label = _relative_day_zh(start_dt.date(), ref_date)
        e_day_label = _relative_day_zh(display_day, ref_date)
        cross = "from_yesterday" if (display_day - start_dt.date()).days == 1 else "multi_day"
        return f"{s_day_label} {s_text}–{e_day_label} {e_text}", start_clock, end_clock, cross

    e_text = _format_clock(end_instant, tz, include_offset=include_offset)
    s_date = start_dt.date()
    e_date = end_dt.date()
    if s_date == display_day and e_date == display_day:
        return f"{s_text}–{e_text}", start_clock, end_clock, None

    s_day_label = _relative_day_zh(s_date, ref_date)
    e_day_label = _relative_day_zh(e_date, ref_date)
    if s_date == display_day - DAY and e_date == display_day:
        cross = "from_yesterday"
    elif s_date == display_day and e_date == display_day + DAY:
        cross = "to_tomorrow"
    else:
        cross = "multi_day"
    return f"{s_day_label} {s_text}–{e_day_label} {e_text}", start_clock, end_clock, cross


def _span_progress(item: Item, day: date, legacy: bool, legacy_skip: bool) -> tuple[int | None, int | None, bool]:
    anchor = item.timing.anchor
    if not anchor or anchor.kind == "point":
        return None, None, False
    if anchor.workdays:
        total = len(anchor.workdays)
        if total > 1 and day in anchor.workdays:
            workday_span = legacy_skip if legacy else True
            return anchor.workdays.index(day) + 1, total, workday_span
        return None, None, False
    if anchor.end_exclusive:
        total = (anchor.end_exclusive - anchor.start).days
        if total > 1 and anchor.start <= day < anchor.end_exclusive:
            return (day - anchor.start).days + 1, total, False
    return None, None, False


def _progress_tag(day_index: int | None, day_total: int | None, workday_span: bool) -> str:
    if day_index is None or day_total is None:
        return ""
    unit = "工作日" if workday_span else "天"
    return f"第 {day_index}/{day_total} {unit}"


def _join_details(*parts: str) -> str:
    return " · ".join(part for part in parts if part)


def _deadline_date_and_clock(item: Item, meta: dict[str, Any], tz: Any) -> tuple[date | None, str, str]:
    """Return (local_deadline_date, hhmm_clock, display_clock_with_optional_offset)."""
    ddl = item.timing.deadline
    if ddl is None:
        return None, "", ""
    if isinstance(ddl, Moment):
        local_dt = ddl.instant.astimezone(tz)
        hhmm = local_dt.strftime("%H:%M")
        ambiguous = _is_fold_ambiguous(ddl.instant, tz)
        display_clock = _format_clock(ddl.instant, tz, include_offset=ambiguous)
        return local_dt.date(), hhmm, display_clock
    floating = meta.get("floating_time")
    if meta.get("legacy") and floating is not None:
        hhmm = floating.strftime("%H:%M")
        return ddl, hhmm, hhmm
    return ddl, "", ""


def _is_item_overdue(item: Item, meta: dict[str, Any], now: datetime, zone: str, tz: Any) -> bool:
    if item.completed or item.timing.deadline is None:
        return False
    if meta.get("legacy") and meta.get("floating_time") is not None:
        now_local = now.astimezone(tz).replace(tzinfo=None)
        due_local = datetime.combine(item.timing.deadline, meta["floating_time"])
        return now_local > due_local
    return overdue(item, now, zone)


def _build_conflicts(
    raw_conflicts: tuple[Conflict, ...] | None,
    meta_map: dict[str, dict[str, Any]],
    tz: Any,
) -> tuple[BriefConflict, ...]:
    if not raw_conflicts:
        return ()
    result = []
    for conflict in raw_conflicts:
        s_dt = conflict.overlap.start.astimezone(tz)
        e_dt = conflict.overlap.end.astimezone(tz)
        include_offset = (
            _is_fold_ambiguous(conflict.overlap.start, tz)
            or _is_fold_ambiguous(conflict.overlap.end, tz)
            or s_dt.utcoffset() != e_dt.utcoffset()
        )
        s_clock = _format_clock(conflict.overlap.start, tz, include_offset=include_offset)
        e_clock = (
            f"24:00({_format_offset(e_dt)})"
            if include_offset and e_dt.hour == 0 and e_dt.minute == 0 and e_dt.date() > s_dt.date()
            else ("24:00" if e_dt.hour == 0 and e_dt.minute == 0 and e_dt.date() > s_dt.date()
                  else _format_clock(conflict.overlap.end, tz, include_offset=include_offset))
        )
        minutes = max(1, round((conflict.overlap.end - conflict.overlap.start).total_seconds() / 60))
        same = (conflict.first.event_id, conflict.first.occurrence_id) == (
            conflict.second.event_id,
            conflict.second.occurrence_id,
        )
        result.append(
            BriefConflict(
                first=conflict.first,
                second=conflict.second,
                first_title=meta_map[conflict.first.event_id]["title"],
                second_title=meta_map[conflict.second.event_id]["title"],
                start_clock=s_clock,
                end_clock=e_clock,
                overlap_minutes=minutes,
                same_item=same,
            )
        )
    return tuple(result)


def _compute_wire_projection(
    sections: dict[str, tuple[BriefEntry, ...]],
) -> tuple[tuple[dict[str, Any], ...], dict[str, int]]:
    seen_keys: set[tuple[str, str | None]] = set()
    items: list[dict[str, Any]] = []
    counts = {"timed": 0, "untimed": 0, "unfinished": 0, "upcoming": 0, "overdue": 0}
    for section_name, wire_group in _WIRE_GROUP_ORDER:
        for entry in sections.get(section_name, ()):
            instance_key = (entry.event_id, entry.occurrence_id)
            if instance_key in seen_keys:
                continue
            seen_keys.add(instance_key)
            # Today's minute-level deadline can already have elapsed. Keep
            # its section for local display, but use the correct v1 QQ tier.
            group = "overdue" if section_name == "today_deadlines" and entry.overdue else wire_group
            counts[group] += 1
            items.append(
                {
                    "group": group,
                    "title": entry.title[:200],
                    "date": entry.date,
                    "time": entry.start_clock,
                }
            )
    return tuple(items), counts


def _decode_and_expand(
    snapshot: dict[str, Any],
    first_date: date,
    stop_date: date,
    *,
    page_budget: int,
    expand_budget: int,
) -> tuple[list[Item], dict[str, dict[str, Any]], bool, tuple[dict[str, str], ...]]:
    policy = DayPolicy(snapshot.get("date_states", {}))
    series_map = snapshot.get("series") or {}
    meta_map: dict[str, dict[str, Any]] = {}
    items: list[Item] = []
    warnings: list[dict[str, str]] = []
    complete = True
    remaining_pages = page_budget

    first_iso = first_date.isoformat()
    stop_iso = stop_date.isoformat()

    for raw_event in snapshot.get("events", ()):
        item, legacy = decode_item(raw_event, policy)
        fields = vars(legacy) if legacy is not None else raw_event.fields
        meta_map[item.event_id] = {
            "title": _sanitize_title(fields.get("title")),
            "event_type": fields.get("event_type", "general"),
            "legacy": legacy is not None,
            "floating_time": legacy.due_at.time() if legacy is not None and legacy.has_time else None,
            "legacy_skip": bool(legacy.skip_non_working_days) if legacy is not None else False,
        }
        series = series_map.get(item.event_id)
        if series is None:
            items.append(item)
            continue
        rule, exceptions = series
        if remaining_pages <= 0:
            complete = False
            continue
        for page in expand(item, rule, first_iso, stop_iso, exceptions=exceptions, budget=expand_budget):
            items.extend(page.items)
            warnings.extend(
                {"eventId": item.event_id, "skipped": skipped_day.isoformat()}
                for skipped_day in page.skipped
            )
            remaining_pages -= 1
            if remaining_pages <= 0 and page.incomplete:
                complete = False
                break

    deduped: list[Item] = []
    seen_instances: set[tuple[str, str | None]] = set()
    for item in items:
        if item.key in seen_instances:
            continue
        seen_instances.add(item.key)
        deduped.append(item)
    return deduped, meta_map, complete, tuple(warnings)


def _collect_day_sections(
    day_obj: Any,
    display_day: date,
    ref_date: date,
    now: datetime,
    zone: str,
    tz: Any,
    prefs: dict[str, Any],
    scope: str,
    meta_map: dict[str, dict[str, Any]],
) -> tuple[dict[str, list[BriefEntry]], set[tuple[str, str | None]], int]:
    sections: dict[str, list[BriefEntry]] = {name: [] for name in SECTION_ORDER}
    placed: set[tuple[str, str | None]] = set()

    item_by_key = {item.key: item for item in day_obj.items}
    slices_by_key: dict[tuple[str, str | None], list[Any]] = {}
    for slc in day_obj.slices:
        slices_by_key.setdefault((slc.target.event_id, slc.target.occurrence_id), []).append(slc)
    deadline_keys = {item.key for item in day_obj.deadlines}
    point_keys = {item.key for item in day_obj.points}
    past_ddl_by_key = {
        item.key: frozenset(past_deadline(item.timing, zone))
        for item in day_obj.items
    }

    if scope != "ddl":
        # 1. Timed blocks (slices ordered chronologically by calculate)
        for slc in day_obj.slices:
            key = (slc.target.event_id, slc.target.occurrence_id)
            item = item_by_key.get(key)
            if item is None or item.completed:
                continue
            meta = meta_map[item.event_id]
            if not prefs["timed"]:
                continue
            block = next((b for b in item.timing.blocks if b.block_id == slc.target.block_id), None)
            if block is None:
                continue
            time_label, start_clock, end_clock, cross = _format_block_range(
                block.start.instant, block.end.instant, ref_date, display_day, tz
            )
            idx, tot, w_span = _span_progress(item, display_day, meta["legacy"], meta["legacy_skip"])
            avail_tag = "" if block.availability == "busy" else AVAILABILITY_LABELS[block.availability]
            late = block.block_id in past_ddl_by_key.get(key, ())
            detail_label = _join_details(
                avail_tag,
                _progress_tag(idx, tot, w_span),
                "晚于截止时间" if late else "",
            )
            sections["timed_blocks"].append(
                BriefEntry(
                    section="timed_blocks",
                    event_id=item.event_id,
                    occurrence_id=item.occurrence_id,
                    block_id=block.block_id,
                    title=meta["title"],
                    date=display_day.isoformat(),
                    time_label=time_label,
                    detail_label=detail_label,
                    start_clock=start_clock,
                    end_clock=end_clock,
                    legacy=meta["legacy"],
                    completed=False,
                    availability=block.availability,
                    deadline_mode=item.timing.deadline_mode,
                    day_index=idx,
                    day_total=tot,
                    workday_span=w_span,
                    cross_midnight=cross,
                    estimate_minutes=item.timing.estimate_minutes,
                    past_deadline=late,
                )
            )
            placed.add(key)

        # 2. Time points (native point anchors + legacy timed non-DDL items without blocks)
        point_candidates: list[tuple[tuple[str, str, str, str], BriefEntry]] = []
        for item in day_obj.items:
            if item.completed:
                continue
            meta = meta_map[item.event_id]
            is_native_point = item.key in point_keys
            is_legacy_point = (
                meta["legacy"]
                and meta["floating_time"] is not None
                and item.key not in deadline_keys
                and item.key not in slices_by_key
            )
            if not (is_native_point or is_legacy_point):
                continue
            if not prefs["timed"]:
                continue
            if is_native_point:
                instant = item.timing.anchor.start.instant
                hhmm = instant.astimezone(tz).strftime("%H:%M")
                display_clock = _format_clock(instant, tz, include_offset=_is_fold_ambiguous(instant, tz))
            else:
                hhmm = meta["floating_time"].strftime("%H:%M")
                display_clock = hhmm
            est_tag = f"预计 {format_duration_zh(item.timing.estimate_minutes)}" if item.timing.estimate_minutes else ""
            entry = BriefEntry(
                section="points",
                event_id=item.event_id,
                occurrence_id=item.occurrence_id,
                block_id=None,
                title=meta["title"],
                date=display_day.isoformat(),
                time_label=display_clock,
                detail_label=est_tag,
                start_clock=hhmm,
                legacy=meta["legacy"],
                completed=False,
                availability="free",
                deadline_mode=item.timing.deadline_mode,
                estimate_minutes=item.timing.estimate_minutes,
            )
            point_candidates.append(((hhmm, meta["title"], item.event_id, item.occurrence_id or ""), entry))
            placed.add(item.key)
        point_candidates.sort(key=lambda row: row[0])
        sections["points"].extend(entry for _, entry in point_candidates)

        # 3. All-day events
        all_day_candidates: list[tuple[tuple[int, str, str, str], BriefEntry]] = []
        for item in day_obj.items:
            if item.completed:
                continue
            anchor = item.timing.anchor
            if not (anchor and anchor.kind == "allDay"):
                continue
            if not prefs["untimed"]:
                continue
            meta = meta_map[item.event_id]
            idx, tot, w_span = _span_progress(item, display_day, meta["legacy"], meta["legacy_skip"])
            avail = anchor.availability
            time_label = "全天" if avail == "free" else f"全天（{AVAILABILITY_LABELS[avail]}）"
            est_tag = f"预计 {format_duration_zh(item.timing.estimate_minutes)}" if item.timing.estimate_minutes else ""
            detail_label = _join_details(_progress_tag(idx, tot, w_span), est_tag)
            entry = BriefEntry(
                section="all_day",
                event_id=item.event_id,
                occurrence_id=item.occurrence_id,
                block_id=None,
                title=meta["title"],
                date=display_day.isoformat(),
                time_label=time_label,
                detail_label=detail_label,
                legacy=meta["legacy"],
                completed=False,
                availability=avail,
                deadline_mode=item.timing.deadline_mode,
                day_index=idx,
                day_total=tot,
                workday_span=w_span,
                estimate_minutes=item.timing.estimate_minutes,
            )
            all_day_candidates.append((
                (0 if avail != "free" else 1, meta["title"], item.event_id, item.occurrence_id or ""),
                entry,
            ))
            placed.add(item.key)
        all_day_candidates.sort(key=lambda row: row[0])
        sections["all_day"].extend(entry for _, entry in all_day_candidates)

    # 4. Today deadlines (included across agenda / ddl / remaining)
    ddl_candidates: list[tuple[tuple[int, str, str, str, str], BriefEntry]] = []
    for item in day_obj.deadlines:
        if item.completed:
            continue
        meta = meta_map[item.event_id]
        ddl_date, hhmm, display_clock = _deadline_date_and_clock(item, meta, tz)
        is_over = _is_item_overdue(item, meta, now, zone, tz)
        if display_clock:
            time_label = f"{display_clock} 已逾期" if is_over else f"{display_clock} 截止"
        else:
            time_label = "今日已逾期" if is_over else "今日截止"
        idx, tot, w_span = _span_progress(item, display_day, meta["legacy"], meta["legacy_skip"])
        est_tag = f"预计 {format_duration_zh(item.timing.estimate_minutes)}" if item.timing.estimate_minutes else ""
        has_late_blocks = bool(past_ddl_by_key.get(item.key))
        detail_label = _join_details(
            _progress_tag(idx, tot, w_span),
            est_tag,
            "有安排晚于截止时间" if has_late_blocks else "",
        )
        entry = BriefEntry(
            section="today_deadlines",
            event_id=item.event_id,
            occurrence_id=item.occurrence_id,
            block_id=None,
            title=meta["title"],
            date=(ddl_date or display_day).isoformat(),
            time_label=time_label,
            detail_label=detail_label,
            start_clock=hhmm,
            legacy=meta["legacy"],
            completed=False,
            deadline_mode=item.timing.deadline_mode,
            overdue=is_over,
            days_remaining=0,
            day_index=idx,
            day_total=tot,
            workday_span=w_span,
            estimate_minutes=item.timing.estimate_minutes,
            past_deadline=has_late_blocks,
        )
        ddl_candidates.append((
            (0 if is_over else 1, hhmm or "99:99", meta["title"], item.event_id, item.occurrence_id or ""),
            entry,
        ))
        placed.add(item.key)
    ddl_candidates.sort(key=lambda row: row[0])
    sections["today_deadlines"].extend(entry for _, entry in ddl_candidates)

    if scope != "ddl":
        # 5. Todos (date-anchored items without blocks today, not points, not today deadlines)
        todo_candidates: list[tuple[tuple[int, str, str, str], BriefEntry]] = []
        for item in day_obj.items:
            if item.completed or item.key in placed or item.key in slices_by_key or item.key in deadline_keys:
                continue
            meta = meta_map[item.event_id]
            if item.key in point_keys or (meta["legacy"] and meta["floating_time"] is not None):
                continue
            anchor = item.timing.anchor
            if not (anchor and anchor.kind == "date"):
                continue
            if not prefs["untimed"]:
                continue
            idx, tot, w_span = _span_progress(item, display_day, meta["legacy"], meta["legacy_skip"])
            est_tag = f"预计 {format_duration_zh(item.timing.estimate_minutes)}" if item.timing.estimate_minutes else ""
            prog_tag = _progress_tag(idx, tot, w_span)
            time_label = prog_tag or "待办"
            entry = BriefEntry(
                section="todos",
                event_id=item.event_id,
                occurrence_id=item.occurrence_id,
                block_id=None,
                title=meta["title"],
                date=display_day.isoformat(),
                time_label=time_label,
                detail_label=est_tag,
                legacy=meta["legacy"],
                completed=False,
                availability=anchor.availability,
                deadline_mode=item.timing.deadline_mode,
                day_index=idx,
                day_total=tot,
                workday_span=w_span,
                estimate_minutes=item.timing.estimate_minutes,
            )
            todo_candidates.append((
                (0 if meta["event_type"] == "urgent" else 1, meta["title"], item.event_id, item.occurrence_id or ""),
                entry,
            ))
            placed.add(item.key)
        todo_candidates.sort(key=lambda row: row[0])
        sections["todos"].extend(entry for _, entry in todo_candidates)

        # 6. Fallback unfinished bucket when timed/untimed toggles hid items
        if prefs["unfinished"]:
            unfinished_candidates: list[tuple[tuple[str, str, str, str], BriefEntry]] = []
            for item in day_obj.items:
                if item.completed or item.key in placed:
                    continue
                meta = meta_map[item.event_id]
                anchor = item.timing.anchor
                idx, tot, w_span = _span_progress(item, display_day, meta["legacy"], meta["legacy_skip"])
                start_clock = ""
                time_label = "未完成"
                slcs = slices_by_key.get(item.key)
                if slcs:
                    first_slc = min(slcs, key=lambda s: s.span)
                    block = next((b for b in item.timing.blocks if b.block_id == first_slc.target.block_id), None)
                    if block is not None:
                        time_label, start_clock, _, _ = _format_block_range(
                            block.start.instant, block.end.instant, ref_date, display_day, tz
                        )
                elif item.key in point_keys:
                    instant = anchor.start.instant
                    start_clock = instant.astimezone(tz).strftime("%H:%M")
                    time_label = _format_clock(instant, tz, include_offset=_is_fold_ambiguous(instant, tz))
                elif meta["legacy"] and meta["floating_time"] is not None:
                    start_clock = meta["floating_time"].strftime("%H:%M")
                    time_label = start_clock
                elif anchor and anchor.kind == "allDay":
                    time_label = "全天" if anchor.availability == "free" else f"全天（{AVAILABILITY_LABELS[anchor.availability]}）"
                est_tag = f"预计 {format_duration_zh(item.timing.estimate_minutes)}" if item.timing.estimate_minutes else ""
                detail_label = _join_details(_progress_tag(idx, tot, w_span), est_tag)
                entry = BriefEntry(
                    section="unfinished",
                    event_id=item.event_id,
                    occurrence_id=item.occurrence_id,
                    block_id=None,
                    title=meta["title"],
                    date=display_day.isoformat(),
                    time_label=time_label,
                    detail_label=detail_label,
                    start_clock=start_clock,
                    legacy=meta["legacy"],
                    completed=False,
                    deadline_mode=item.timing.deadline_mode,
                    day_index=idx,
                    day_total=tot,
                    workday_span=w_span,
                    estimate_minutes=item.timing.estimate_minutes,
                )
                unfinished_candidates.append((
                    (start_clock or "99:99", meta["title"], item.event_id, item.occurrence_id or ""),
                    entry,
                ))
                placed.add(item.key)
            unfinished_candidates.sort(key=lambda row: row[0])
            sections["unfinished"].extend(entry for _, entry in unfinished_candidates)

    scheduled_block_count = len(day_obj.slices)
    return sections, placed, scheduled_block_count


def _collect_external_deadlines(
    items: list[Item],
    target_day: date,
    now: datetime,
    zone: str,
    tz: Any,
    prefs: dict[str, Any],
    meta_map: dict[str, dict[str, Any]],
) -> tuple[list[BriefEntry], list[BriefEntry]]:
    overdue_candidates: list[tuple[tuple[date, str, str, str, str], BriefEntry]] = []
    upcoming_candidates: list[tuple[tuple[date, str, str, str, str], BriefEntry]] = []
    horizon = target_day + DAY * prefs["days"]

    for item in items:
        if item.completed or item.timing.deadline is None:
            continue
        meta = meta_map[item.event_id]
        ddl_date, hhmm, display_clock = _deadline_date_and_clock(item, meta, tz)
        if ddl_date is None or ddl_date == target_day:
            continue
        is_over = _is_item_overdue(item, meta, now, zone, tz)
        if is_over:
            if not prefs["overdue"]:
                continue
            overdue_days = (target_day - ddl_date).days
            if overdue_days > 0:
                time_label = f"逾期 {overdue_days} 天"
                detail_prefix = f"{ddl_date:%m-%d} {display_clock} 截止" if display_clock else f"{ddl_date:%m-%d} 截止"
            else:
                time_label = f"{display_clock} 已逾期" if display_clock else "已逾期"
                detail_prefix = ""
            est_tag = f"预计 {format_duration_zh(item.timing.estimate_minutes)}" if item.timing.estimate_minutes else ""
            entry = BriefEntry(
                section="overdue_deadlines",
                event_id=item.event_id,
                occurrence_id=item.occurrence_id,
                block_id=None,
                title=meta["title"],
                date=ddl_date.isoformat(),
                time_label=time_label,
                detail_label=_join_details(detail_prefix, est_tag),
                start_clock=hhmm,
                legacy=meta["legacy"],
                completed=False,
                deadline_mode=item.timing.deadline_mode,
                overdue=True,
                days_remaining=-overdue_days,
                estimate_minutes=item.timing.estimate_minutes,
            )
            overdue_candidates.append((
                (ddl_date, hhmm or "99:99", meta["title"], item.event_id, item.occurrence_id or ""),
                entry,
            ))
        elif target_day < ddl_date <= horizon and prefs["upcoming"]:
            rem = (ddl_date - target_day).days
            if rem == 1:
                time_label = f"明日 {display_clock} 截止" if display_clock else "明日截止"
                detail_prefix = ""
            else:
                time_label = f"{rem} 天后截止"
                detail_prefix = f"{ddl_date:%m-%d} {display_clock} 截止" if display_clock else f"{ddl_date:%m-%d} 截止"
            est_tag = f"预计 {format_duration_zh(item.timing.estimate_minutes)}" if item.timing.estimate_minutes else ""
            entry = BriefEntry(
                section="upcoming_deadlines",
                event_id=item.event_id,
                occurrence_id=item.occurrence_id,
                block_id=None,
                title=meta["title"],
                date=ddl_date.isoformat(),
                time_label=time_label,
                detail_label=_join_details(detail_prefix, est_tag),
                start_clock=hhmm,
                legacy=meta["legacy"],
                completed=False,
                deadline_mode=item.timing.deadline_mode,
                overdue=False,
                days_remaining=rem,
                estimate_minutes=item.timing.estimate_minutes,
            )
            upcoming_candidates.append((
                (ddl_date, hhmm or "99:99", meta["title"], item.event_id, item.occurrence_id or ""),
                entry,
            ))

    overdue_candidates.sort(key=lambda row: row[0])
    upcoming_candidates.sort(key=lambda row: row[0])
    return [row[1] for row in overdue_candidates], [row[1] for row in upcoming_candidates]


def _collect_tomorrow_schedule(
    tomorrow_day_obj: Any,
    tomorrow_date: date,
    ref_date: date,
    zone: str,
    tz: Any,
    prefs: dict[str, Any],
    meta_map: dict[str, dict[str, Any]],
) -> tuple[tuple[BriefEntry, ...], int]:
    entries: list[BriefEntry] = []
    seen_tomorrow_items: set[tuple[str, str | None]] = set()
    item_by_key = {item.key: item for item in tomorrow_day_obj.items}
    deadline_keys = {item.key for item in tomorrow_day_obj.deadlines}
    point_keys = {item.key for item in tomorrow_day_obj.points}
    slices_by_key: set[tuple[str, str | None]] = set()
    for slc in tomorrow_day_obj.slices:
        slices_by_key.add((slc.target.event_id, slc.target.occurrence_id))

    # 1. Tomorrow deadlines
    ddl_rows: list[tuple[tuple[str, str, str, str], BriefEntry]] = []
    for item in tomorrow_day_obj.deadlines:
        if item.completed:
            continue
        meta = meta_map[item.event_id]
        ddl_date, hhmm, display_clock = _deadline_date_and_clock(item, meta, tz)
        time_label = f"明日 {display_clock} 截止" if display_clock else "明日截止"
        entry = BriefEntry(
            section="tomorrow",
            event_id=item.event_id,
            occurrence_id=item.occurrence_id,
            block_id=None,
            title=meta["title"],
            date=(ddl_date or tomorrow_date).isoformat(),
            time_label=time_label,
            start_clock=hhmm,
            legacy=meta["legacy"],
            completed=False,
            deadline_mode=item.timing.deadline_mode,
            days_remaining=1,
            estimate_minutes=item.timing.estimate_minutes,
            subkind="deadline",
        )
        ddl_rows.append(((hhmm or "99:99", meta["title"], item.event_id, item.occurrence_id or ""), entry))
        seen_tomorrow_items.add(item.key)
    ddl_rows.sort(key=lambda row: row[0])
    entries.extend(row[1] for row in ddl_rows)

    # 2. Tomorrow timed blocks
    if prefs["timed"]:
        for slc in tomorrow_day_obj.slices:
            key = (slc.target.event_id, slc.target.occurrence_id)
            item = item_by_key.get(key)
            if item is None or item.completed:
                continue
            block = next((b for b in item.timing.blocks if b.block_id == slc.target.block_id), None)
            if block is None:
                continue
            meta = meta_map[item.event_id]
            time_label, start_clock, end_clock, cross = _format_block_range(
                block.start.instant, block.end.instant, ref_date, tomorrow_date, tz
            )
            avail_tag = "" if block.availability == "busy" else AVAILABILITY_LABELS[block.availability]
            entries.append(
                BriefEntry(
                    section="tomorrow",
                    event_id=item.event_id,
                    occurrence_id=item.occurrence_id,
                    block_id=block.block_id,
                    title=meta["title"],
                    date=tomorrow_date.isoformat(),
                    time_label=time_label,
                    detail_label=avail_tag,
                    start_clock=start_clock,
                    end_clock=end_clock,
                    legacy=meta["legacy"],
                    completed=False,
                    availability=block.availability,
                    deadline_mode=item.timing.deadline_mode,
                    cross_midnight=cross,
                    estimate_minutes=item.timing.estimate_minutes,
                    subkind="timed_block",
                )
            )
            seen_tomorrow_items.add(key)

        # 3. Tomorrow points
        pt_rows: list[tuple[tuple[str, str, str, str], BriefEntry]] = []
        for item in tomorrow_day_obj.items:
            if item.completed:
                continue
            meta = meta_map[item.event_id]
            is_native_pt = item.key in point_keys
            is_legacy_pt = (
                meta["legacy"]
                and meta["floating_time"] is not None
                and item.key not in deadline_keys
                and item.key not in slices_by_key
            )
            if not (is_native_pt or is_legacy_pt):
                continue
            if is_native_pt:
                instant = item.timing.anchor.start.instant
                hhmm = instant.astimezone(tz).strftime("%H:%M")
                display_clock = _format_clock(instant, tz, include_offset=_is_fold_ambiguous(instant, tz))
            else:
                hhmm = meta["floating_time"].strftime("%H:%M")
                display_clock = hhmm
            pt_rows.append((
                (hhmm, meta["title"], item.event_id, item.occurrence_id or ""),
                BriefEntry(
                    section="tomorrow",
                    event_id=item.event_id,
                    occurrence_id=item.occurrence_id,
                    block_id=None,
                    title=meta["title"],
                    date=tomorrow_date.isoformat(),
                    time_label=display_clock,
                    start_clock=hhmm,
                    legacy=meta["legacy"],
                    completed=False,
                    availability="free",
                    deadline_mode=item.timing.deadline_mode,
                    estimate_minutes=item.timing.estimate_minutes,
                    subkind="point",
                ),
            ))
            seen_tomorrow_items.add(item.key)
        pt_rows.sort(key=lambda row: row[0])
        entries.extend(row[1] for row in pt_rows)

    # 4. Tomorrow all-day events + urgent untimed todos
    if prefs["untimed"]:
        ad_rows: list[tuple[tuple[int, str, str, str], BriefEntry]] = []
        urgent_rows: list[tuple[tuple[str, str, str], BriefEntry]] = []
        for item in tomorrow_day_obj.items:
            if item.completed:
                continue
            anchor = item.timing.anchor
            meta = meta_map[item.event_id]
            if anchor and anchor.kind == "allDay":
                avail = anchor.availability
                time_label = "全天" if avail == "free" else f"全天（{AVAILABILITY_LABELS[avail]}）"
                idx, tot, w_span = _span_progress(item, tomorrow_date, meta["legacy"], meta["legacy_skip"])
                ad_rows.append((
                    (0 if avail != "free" else 1, meta["title"], item.event_id, item.occurrence_id or ""),
                    BriefEntry(
                        section="tomorrow",
                        event_id=item.event_id,
                        occurrence_id=item.occurrence_id,
                        block_id=None,
                        title=meta["title"],
                        date=tomorrow_date.isoformat(),
                        time_label=time_label,
                        detail_label=_progress_tag(idx, tot, w_span),
                        legacy=meta["legacy"],
                        completed=False,
                        availability=avail,
                        deadline_mode=item.timing.deadline_mode,
                        day_index=idx,
                        day_total=tot,
                        workday_span=w_span,
                        subkind="all_day",
                    ),
                ))
                seen_tomorrow_items.add(item.key)
            elif (
                anchor
                and anchor.kind == "date"
                and meta["event_type"] == "urgent"
                and item.key not in seen_tomorrow_items
                and item.key not in slices_by_key
                and item.key not in deadline_keys
            ):
                idx, tot, w_span = _span_progress(item, tomorrow_date, meta["legacy"], meta["legacy_skip"])
                prog_tag = _progress_tag(idx, tot, w_span)
                urgent_rows.append((
                    (meta["title"], item.event_id, item.occurrence_id or ""),
                    BriefEntry(
                        section="tomorrow",
                        event_id=item.event_id,
                        occurrence_id=item.occurrence_id,
                        block_id=None,
                        title=meta["title"],
                        date=tomorrow_date.isoformat(),
                        time_label="紧急待办",
                        detail_label=prog_tag,
                        legacy=meta["legacy"],
                        completed=False,
                        deadline_mode=item.timing.deadline_mode,
                        day_index=idx,
                        day_total=tot,
                        workday_span=w_span,
                        subkind="urgent_todo",
                    ),
                ))
                seen_tomorrow_items.add(item.key)
        ad_rows.sort(key=lambda row: row[0])
        urgent_rows.sort(key=lambda row: row[0])
        entries.extend(row[1] for row in ad_rows)
        entries.extend(row[1] for row in urgent_rows)

    return tuple(entries), len(seen_tomorrow_items)


def build_time_brief(
    source: Store | dict[str, Any],
    now: datetime,
    zone: str,
    config: dict[str, Any] | None = None,
    *,
    slot: str = "morning",
    scope: str = "agenda",
    brief_date: date | str | None = None,
    private: bool = False,
    page_budget: int = 8,
    expand_budget: int = 512,
) -> TimeBrief:
    """Compute a deterministic, time-aware morning or evening brief.

    `now` must carry an explicit UTC offset (no ambient system clock calls).
    """
    _check(isinstance(now, datetime) and now.utcoffset() is not None, "missing_offset")
    tz = _zone(zone)
    if slot not in BRIEF_SLOTS:
        raise ValueError("invalid_brief_slot")
    if scope not in BRIEF_SCOPES:
        raise ValueError("invalid_brief_scope")
    if type(private) is not bool:
        raise ValueError("invalid_privacy")
    if type(page_budget) is not int or page_budget < 0:
        raise ValueError("invalid_budget")
    if type(expand_budget) is not int or not 1 <= expand_budget <= 4096:
        raise ValueError("invalid_budget")

    generated_at = now.astimezone(tz)
    if brief_date is None:
        target_day = generated_at.date()
    elif isinstance(brief_date, str):
        target_day = _day(brief_date)
    elif type(brief_date) is date:
        _day(brief_date.isoformat())
        target_day = brief_date
    else:
        raise TimeContractError("invalid_date")

    if isinstance(source, Store):
        snapshot = snapshot_from_store(source)
    elif type(source) is dict:
        snapshot = source
    else:
        raise ValueError("invalid_brief_source")

    prefs = brief_settings(config)
    if scope == "remaining":
        prefs = {
            **prefs,
            "timed": True,
            "untimed": True,
            "unfinished": True,
            "upcoming": False,
            "overdue": False,
        }

    expand_stop = min(target_day + DAY * max(2, prefs["days"] + 1), date(2201, 1, 1))
    items, meta_map, complete, warnings = _decode_and_expand(
        snapshot,
        target_day,
        expand_stop,
        page_budget=page_budget,
        expand_budget=expand_budget,
    )

    today_stop = target_day + DAY
    today_result = calculate(items, target_day.isoformat(), today_stop.isoformat(), zone, complete=complete)
    today_day = today_result.days[0]

    today_total = len(today_day.items)
    today_completed = sum(1 for item in today_day.items if item.completed)
    today_remaining = today_total - today_completed
    counts_incomplete = (
        "incomplete_source" in today_result.issues
        or "skipped_day" in today_result.issues
    )
    completion_percent = (
        None if (today_total == 0 or counts_incomplete)
        else round(100 * today_completed / today_total)
    )
    busy_minutes = (
        None if counts_incomplete
        else round(sum((span.end - span.start).total_seconds() for span in today_result.busy) / 60)
    )
    conflict_count = None if today_result.conflicts is None else len(today_result.conflicts)

    sections_mut, _placed, scheduled_block_count = _collect_day_sections(
        today_day, target_day, target_day, now, zone, tz, prefs, scope, meta_map
    )

    if scope != "remaining":
        overdue_list, upcoming_list = _collect_external_deadlines(
            items, target_day, now, zone, tz, prefs, meta_map
        )
        sections_mut["overdue_deadlines"].extend(overdue_list)
        sections_mut["upcoming_deadlines"].extend(upcoming_list)

    conflicts = (
        _build_conflicts(today_result.conflicts, meta_map, tz)
        if scope == "agenda"
        else ()
    )

    tomorrow_entries: tuple[BriefEntry, ...] = ()
    tomorrow_conflicts: tuple[BriefConflict, ...] = ()
    tomorrow_count = 0
    all_issues = list(today_result.issues)
    if slot == "evening" and scope == "agenda" and target_day < date(2200, 12, 31):
        tomorrow_date = target_day + DAY
        tomorrow_result = calculate(
            items,
            tomorrow_date.isoformat(),
            (tomorrow_date + DAY).isoformat(),
            zone,
            complete=complete,
        )
        for issue in tomorrow_result.issues:
            if issue not in all_issues:
                all_issues.append(issue)
        tomorrow_day = tomorrow_result.days[0]
        tomorrow_entries, tomorrow_count = _collect_tomorrow_schedule(
            tomorrow_day, tomorrow_date, target_day, zone, tz, prefs, meta_map
        )
        tomorrow_conflicts = _build_conflicts(tomorrow_result.conflicts, meta_map, tz)

    sections = {name: tuple(entries) for name, entries in sections_mut.items()}
    wire_items, wire_counts = _compute_wire_projection(sections)
    total_listed = len(wire_items)

    completion_enabled = slot == "evening" and scope == "agenda" and prefs["completion"]
    has_content = bool(
        total_listed > 0
        or (completion_enabled and today_total > 0)
        or len(tomorrow_entries) > 0
    )

    if private:
        if total_listed > 0:
            headline = f"共 {total_listed} 项，打开桌面月历查看。"
        elif has_content:
            headline = "今日日程简报已生成，打开桌面月历查看。"
        else:
            headline = "今天没有需要列入简报的事项。"
        redacted_stats = BriefStats(
            today_total=None,
            today_completed=None,
            today_remaining=None,
            completion_percent=None,
            busy_minutes=None,
            scheduled_block_count=None,
            conflict_count=None,
            today_ddl_count=None,
            overdue_ddl_count=None,
            upcoming_ddl_count=None,
            tomorrow_count=None,
            incomplete=bool(all_issues),
            issues=tuple(all_issues),
            warnings=(),
        )
        return TimeBrief(
            slot=slot,
            scope=scope,
            brief_date=target_day,
            generated_at=generated_at,
            zone=zone,
            private=True,
            has_content=has_content,
            total_listed_items=total_listed,
            headline=headline,
            completion_line="",
            stats=redacted_stats,
            sections={},
            conflicts=(),
            tomorrow=(),
            tomorrow_conflicts=(),
            _wire_items=(),
            _wire_counts=None,
            _completion_enabled=False,
        )

    # Non-private headline & completion summary
    day_head = _date_heading_zh(target_day)
    if scope == "ddl":
        headline = f"{day_head} · 今日截止 {len(sections['today_deadlines'])} 项 · 近期 {len(sections['upcoming_deadlines'])} 项 · 逾期 {len(sections['overdue_deadlines'])} 项"
    elif scope == "remaining":
        headline = f"{day_head} · 今日尚未完成 {today_remaining} 项" if today_remaining else f"{day_head} · 今日事项已全部完成"
    elif slot == "morning":
        greeting = _greeting_zh(generated_at)
        if counts_incomplete:
            headline = f"{greeting}，{day_head} · 部分重复系列未完全展开，以下为当前可见安排"
        elif today_total == 0 and total_listed == 0:
            headline = f"{greeting}，{day_head} · 今天暂无安排"
        elif today_total == 0:
            headline = f"{greeting}，{day_head} · 今日暂无待办（另有 {total_listed} 项 DDL 提醒）"
        else:
            parts = [f"{greeting}，{day_head}", f"今日共 {today_total} 项"]
            if busy_minutes:
                parts.append(f"已安排忙碌 {format_duration_zh(busy_minutes)}")
            if len(sections["today_deadlines"]) > 0:
                parts.append(f"今日截止 {len(sections['today_deadlines'])} 项")
            headline = " · ".join(parts)
    else:
        if counts_incomplete:
            headline = f"晚上好，{day_head} · 部分重复系列未完全展开，统计暂不完整"
        else:
            headline = f"晚上好，{day_head} · 今天辛苦了！"

    completion_line = ""
    if completion_enabled:
        if counts_incomplete:
            completion_line = "今日重复事项展开不完整，暂不计算完整完成率与忙碌总时长。"
        elif today_total == 0:
            completion_line = "今天没有可统计的事项。"
        else:
            completion_line = (
                f"今日 {today_total} 项 · 已完成 {today_completed} 项"
                f" · 尚未完成 {today_remaining} 项 · 完成率 {completion_percent}%"
            )

    stats = BriefStats(
        today_total=None if counts_incomplete else today_total,
        today_completed=None if counts_incomplete else today_completed,
        today_remaining=None if counts_incomplete else today_remaining,
        completion_percent=completion_percent,
        busy_minutes=busy_minutes,
        scheduled_block_count=scheduled_block_count,
        conflict_count=conflict_count,
        today_ddl_count=len(sections["today_deadlines"]),
        overdue_ddl_count=len(sections["overdue_deadlines"]),
        upcoming_ddl_count=len(sections["upcoming_deadlines"]),
        tomorrow_count=tomorrow_count,
        incomplete=bool(all_issues),
        issues=tuple(all_issues),
        warnings=warnings,
    )

    return TimeBrief(
        slot=slot,
        scope=scope,
        brief_date=target_day,
        generated_at=generated_at,
        zone=zone,
        private=False,
        has_content=has_content,
        total_listed_items=total_listed,
        headline=headline,
        completion_line=completion_line,
        stats=stats,
        sections=sections,
        conflicts=conflicts,
        tomorrow=tomorrow_entries,
        tomorrow_conflicts=tomorrow_conflicts,
        _wire_items=wire_items,
        _wire_counts=wire_counts,
        _completion_enabled=completion_enabled,
    )


def format_entry_line(entry: BriefEntry) -> str:
    """Format one brief entry consistently while keeping visual hierarchy clear."""
    if entry.section in ("today_deadlines", "overdue_deadlines", "upcoming_deadlines") or entry.subkind == "deadline":
        head = " · ".join(part for part in (entry.time_label, entry.title) if part)
        return " · ".join(part for part in (head, entry.detail_label) if part)
    if entry.section in ("timed_blocks", "points") or entry.subkind in ("timed_block", "point"):
        head = f"{entry.time_label}  {entry.title}" if entry.time_label else entry.title
        return f"{head} · {entry.detail_label}" if entry.detail_label else head
    if entry.section == "all_day" or entry.subkind == "all_day":
        head = f"{entry.time_label} · {entry.title}" if entry.time_label else entry.title
        return f"{head} · {entry.detail_label}" if entry.detail_label else head
    if entry.section == "todos":
        prog = _progress_tag(entry.day_index, entry.day_total, entry.workday_span)
        parts = [entry.title]
        if prog:
            parts.append(prog)
        if entry.detail_label:
            parts.append(entry.detail_label)
        return " · ".join(parts)
    if entry.subkind == "urgent_todo":
        return " · ".join(part for part in (entry.time_label, entry.title, entry.detail_label) if part)
    head = " · ".join(part for part in (entry.time_label, entry.title) if part and part != "未完成") or entry.title
    return f"{head} · {entry.detail_label}" if entry.detail_label else head


def format_conflict_line(conflict: BriefConflict) -> str:
    if conflict.same_item:
        return (
            f"{conflict.start_clock}–{conflict.end_clock}  "
            f"{conflict.first_title} 存在同事项时段重叠（{format_duration_zh(conflict.overlap_minutes)}）"
        )
    return (
        f"{conflict.start_clock}–{conflict.end_clock}  "
        f"{conflict.first_title} 与 {conflict.second_title} 重叠（{format_duration_zh(conflict.overlap_minutes)}）"
    )


def _section_labels(brief: TimeBrief) -> dict[str, str]:
    if brief.slot == "evening" or brief.scope == "remaining":
        return EVENING_SECTION_LABELS
    return MORNING_SECTION_LABELS


def render_windows_summary(brief: TimeBrief, *, max_items: int = WINDOWS_MAX_ITEMS) -> str:
    """Render a compact Windows toast body without leaking protected details."""
    if brief.private:
        if brief.total_listed_items > 0:
            return f"共 {brief.total_listed_items} 项，打开桌面月历查看。"
        if brief.has_content:
            return "今日日程简报已生成，打开桌面月历查看。"
        return "今天没有需要列入简报的事项。"

    lines: list[str] = []
    if brief.completion_line:
        lines.append(compact_brief_line(brief.completion_line))
    elif brief.stats.incomplete:
        lines.append("部分重复系列未完全展开，请打开桌面月历核对完整日程。")
    elif brief.slot == "morning" and brief.stats.today_total:
        summary = f"今日 {brief.stats.today_total} 项"
        if brief.stats.busy_minutes:
            summary += f" · 忙碌 {format_duration_zh(brief.stats.busy_minutes)}"
        if brief.stats.conflict_count:
            summary += f" · {brief.stats.conflict_count} 处冲突"
        lines.append(summary)

    candidates: list[BriefEntry] = []
    for name in _WINDOWS_PRIORITY:
        if name == "tomorrow":
            candidates.extend(brief.tomorrow)
        else:
            candidates.extend(brief.sections.get(name, ()))

    if not candidates:
        if brief.slot == "morning" and brief.stats.today_total and not brief.stats.today_remaining:
            return f"今日 {brief.stats.today_total} 项已全部完成，暂无待处理事项。"
        if not lines:
            return "今天没有需要列入简报的事项。"
        return "\n".join(lines)

    shown = candidates[:max(1, max_items)]
    for entry in shown:
        lines.append(compact_brief_line(format_entry_line(entry)))

    remaining_entries = max(0, len(candidates) - len(shown))
    if brief.total_listed_items > len(shown):
        lines.append(f"共 {brief.total_listed_items} 项，打开桌面月历查看")
    elif remaining_entries > 0:
        lines.append(f"另有 {remaining_entries} 项，打开桌面月历查看")
    return "\n".join(lines)


def render_windows_notice(brief: TimeBrief, *, manual_test: bool = False) -> dict[str, str]:
    """Return title/body pair ready for Windows toast submission."""
    base_title = BRIEF_TITLES[brief.slot]
    title = f"桌面月历 · {base_title}（测试）" if manual_test else f"桌面月历 · {base_title}"
    return {"title": title, "body": render_windows_summary(brief)}


def _fit_utf8(lines: list[str], max_bytes: int) -> str:
    text = "\n".join(lines)
    if len(text.encode("utf-8")) <= max_bytes:
        return text
    kept: list[str] = []
    used = 0
    for line in lines:
        sep = 1 if kept else 0
        encoded = line.encode("utf-8")
        if used + sep + len(encoded) <= max_bytes:
            kept.append(line)
            used += sep + len(encoded)
        else:
            break
    if kept:
        return "\n".join(kept)
    raw = text.encode("utf-8")
    if max_bytes <= 3:
        return raw[:max_bytes].decode("utf-8", errors="ignore")
    return raw[: max_bytes - 3].decode("utf-8", errors="ignore") + "…"


def render_qq_text(
    brief: TimeBrief,
    *,
    max_bytes: int = DEFAULT_QQ_MAX_BYTES,
    quotas: dict[str, int] | None = None,
) -> str:
    """Render hierarchical plain text for QQ within UTF-8 byte limits."""
    if brief.private:
        if brief.total_listed_items > 0:
            text = f"共 {brief.total_listed_items} 项，打开桌面月历查看。"
        elif brief.has_content:
            text = "今日日程简报已生成，打开桌面月历查看。"
        else:
            text = "本次简报没有事项。"
        return _fit_utf8([text], max_bytes)

    limits = {**QQ_SECTION_QUOTAS, **(quotas or {})}
    labels = _section_labels(brief)
    lines: list[str] = []
    if len(brief.headline.encode("utf-8")) > 80 and " · " in brief.headline:
        head_first, head_rest = brief.headline.split(" · ", 1)
        lines.append(compact_brief_line(head_first))
        lines.append(compact_brief_line(head_rest))
    else:
        lines.append(compact_brief_line(brief.headline))
    if brief.completion_line:
        lines.append(compact_brief_line(brief.completion_line))

    shown_entries = 0
    total_entries = 0
    rendered_sections = 0

    for name in SECTION_ORDER:
        entries = brief.sections.get(name, ())
        if not entries:
            continue
        total_entries += len(entries)
        quota = limits.get(name, 3)
        if quota <= 0:
            continue
        slice_entries = entries[:quota]
        candidate_lines = [labels[name]]
        for entry in slice_entries:
            candidate_lines.append("· " + compact_brief_line(format_entry_line(entry)))
        if len(entries) > len(slice_entries):
            candidate_lines.append(f"（本组共 {len(entries)} 项）")
        prospective = "\n".join([*lines, *candidate_lines])
        if len(prospective.encode("utf-8")) <= max(0, max_bytes - 48):
            lines.extend(candidate_lines)
            shown_entries += len(slice_entries)
            rendered_sections += 1

    if brief.conflicts:
        conflict_lines = ["冲突提示"]
        for conflict in brief.conflicts[:QQ_MAX_CONFLICTS]:
            conflict_lines.append("· " + compact_brief_line(format_conflict_line(conflict)))
        if len(brief.conflicts) > QQ_MAX_CONFLICTS:
            conflict_lines.append(f"（共 {len(brief.conflicts)} 处冲突）")
        if len("\n".join([*lines, *conflict_lines]).encode("utf-8")) <= max(0, max_bytes - 48):
            lines.extend(conflict_lines)

    if brief.tomorrow:
        quota = limits.get("tomorrow", 4)
        slice_entries = brief.tomorrow[:quota] if quota > 0 else ()
        if slice_entries:
            tm_lines = [labels["tomorrow"]]
            for entry in slice_entries:
                tm_lines.append("· " + compact_brief_line(format_entry_line(entry)))
            if len(brief.tomorrow) > len(slice_entries):
                tm_lines.append(f"（明日共 {len(brief.tomorrow)} 条安排）")
            if len("\n".join([*lines, *tm_lines]).encode("utf-8")) <= max(0, max_bytes - 48):
                lines.extend(tm_lines)
                rendered_sections += 1

    if not brief.has_content and rendered_sections == 0 and not brief.completion_line:
        lines.append("今天没有需要列入简报的事项。")
    elif total_entries > shown_entries or brief.total_listed_items > shown_entries:
        footer = f"共 {brief.total_listed_items} 项，查看完整列表"
        if len("\n".join([*lines, footer]).encode("utf-8")) <= max_bytes:
            lines.append(footer)

    return _fit_utf8(lines, max_bytes)


def build_qq_payload(
    brief: TimeBrief,
    binding: Any,
    *,
    notification_id: str,
    triggered_at: datetime,
    expires_at: datetime,
    attempt: int = 1,
    manual_test: bool = False,
) -> dict[str, Any]:
    """Build a QQ proactive-notification payload compatible with Protocol v1."""
    if not isinstance(notification_id, str) or not _HEX64_RE.fullmatch(notification_id):
        raise ValueError("invalid_notification_id")
    if type(attempt) is not int or not 1 <= attempt <= 10:
        raise ValueError("invalid_attempt")
    _check(isinstance(triggered_at, datetime) and triggered_at.utcoffset() is not None, "missing_offset")
    _check(isinstance(expires_at, datetime) and expires_at.utcoffset() is not None, "missing_offset")
    if brief.total_listed_items > 500:
        raise ValueError("提醒批次超过主动通知协议上限")

    tz = _zone(brief.zone)
    private = brief.private
    wire_items: list[dict[str, Any]] = []
    brief_counts: dict[str, int] | None = None

    if not private:
        brief_counts = dict(brief._wire_counts or {"timed": 0, "untimed": 0, "unfinished": 0, "upcoming": 0, "overdue": 0})
        used = dict.fromkeys(BRIEF_GROUP_QUOTAS, 0)
        selected: list[dict[str, Any]] = []
        # v1 combines today's and later deadlines in one tier. Reserve one
        # preview row only when a later deadline actually survives dedup.
        today = brief.brief_date.isoformat()
        reserve = any(i["group"] == "upcoming" and i["date"] > today for i in brief._wire_items)
        for item in brief._wire_items:
            group = item["group"]
            limit = BRIEF_GROUP_QUOTAS[group]
            if reserve and group == "upcoming" and item["date"] == today:
                limit -= 1
            if used[group] < limit:
                used[group] += 1
                selected.append(item)
        wire_items = [
            {**item, "index": idx}
            for idx, item in enumerate(selected[:50], 1)
        ]

    prefix = f"【测试{BRIEF_TITLES[brief.slot]}】\n" if manual_test else ""
    prefix_bytes = len(prefix.encode("utf-8"))
    fallback_body = render_qq_text(brief, max_bytes=max(200, DEFAULT_QQ_MAX_BYTES - prefix_bytes))
    fallback_text = (prefix + fallback_body)[:4000]

    context: dict[str, Any] = {}
    if getattr(binding, "brief_context_version", 0) == 1 and brief.slot in BRIEF_SLOTS:
        context["slot"] = brief.slot
        if (
            not private
            and brief.slot == "evening"
            and brief._completion_enabled
            and not brief.stats.incomplete
            and brief.stats.today_total is not None
            and brief.stats.today_completed is not None
            and 0 <= brief.stats.today_completed <= brief.stats.today_total <= MAX_BRIEF_COMPLETION_TOTAL
        ):
            context["completion"] = {
                "total": brief.stats.today_total,
                "completed": brief.stats.today_completed,
            }

    supported = getattr(binding, "supported_actions", ())
    actions = (
        []
        if (private or manual_test)
        else [{"action": action, "target": notification_id} for action in ACTIONS["brief"] if action in supported]
    )

    payload: dict[str, Any] = {
        "protocol_version": 1,
        "notification_id": notification_id,
        "type": "brief",
        "attempt": attempt,
        "account_id": binding.account,
        "channel": "qq",
        "triggered_at": triggered_at.astimezone(tz).isoformat(),
        "expires_at": expires_at.astimezone(tz).isoformat(),
        "private": private,
        "count": brief.total_listed_items,
        "items": wire_items,
        "fallback_text": fallback_text,
        "actions": actions,
    }
    if brief_counts is not None:
        payload["brief_counts"] = brief_counts
    if context:
        payload["brief_context"] = context
    if manual_test:
        payload["is_test"] = True
    return payload


def render_preview_text(brief: TimeBrief, *, section_limit: int | None = None) -> str:
    """Render full human-readable brief for Settings preview and internal Agent tools."""
    if brief.private:
        return render_windows_summary(brief)

    labels = _section_labels(brief)
    lines = [brief.headline]
    if brief.completion_line:
        lines.append(brief.completion_line)

    if brief.stats.warnings:
        lines.append(f"提示：本次有 {len(brief.stats.warnings)} 个不存在的夏令时实例已跳过。")

    for name in SECTION_ORDER:
        entries = brief.sections.get(name, ())
        if not entries:
            continue
        lines.append("")
        lines.append(f"【{labels[name]}】（{len(entries)}）")
        shown = entries if section_limit is None else entries[:section_limit]
        for entry in shown:
            lines.append("- " + format_entry_line(entry))
        if len(entries) > len(shown):
            lines.append(f"  … 其余 {len(entries) - len(shown)} 项")

    if brief.conflicts:
        lines.append("")
        lines.append(f"【时段冲突提示】（{len(brief.conflicts)}）")
        shown_conflicts = brief.conflicts if section_limit is None else brief.conflicts[:section_limit]
        for conflict in shown_conflicts:
            lines.append("- " + format_conflict_line(conflict))
        if len(brief.conflicts) > len(shown_conflicts):
            lines.append(f"  … 其余 {len(brief.conflicts) - len(shown_conflicts)} 处冲突")

    if brief.tomorrow:
        lines.append("")
        lines.append(f"【{labels['tomorrow']}】（{brief.stats.tomorrow_count} 项）")
        shown_tm = brief.tomorrow if section_limit is None else brief.tomorrow[:section_limit]
        for entry in shown_tm:
            lines.append("- " + format_entry_line(entry))
        if len(brief.tomorrow) > len(shown_tm):
            lines.append(f"  … 其余 {len(brief.tomorrow) - len(shown_tm)} 条")
        if brief.tomorrow_conflicts:
            lines.append(f"（明日另有 {len(brief.tomorrow_conflicts)} 处时段冲突）")

    if not brief.has_content and not brief.completion_line:
        lines.append("今天没有需要列入简报的事项。")

    return "\n".join(lines)


def _entry_to_dict(entry: BriefEntry) -> dict[str, Any]:
    return {
        "section": entry.section,
        "eventId": entry.event_id,
        "occurrenceId": entry.occurrence_id,
        "blockId": entry.block_id,
        "title": entry.title,
        "date": entry.date,
        "timeLabel": entry.time_label,
        "detailLabel": entry.detail_label,
        "startClock": entry.start_clock,
        "endClock": entry.end_clock,
        "legacy": entry.legacy,
        "completed": entry.completed,
        "availability": entry.availability,
        "deadlineMode": entry.deadline_mode,
        "overdue": entry.overdue,
        "daysRemaining": entry.days_remaining,
        "dayIndex": entry.day_index,
        "dayTotal": entry.day_total,
        "workdaySpan": entry.workday_span,
        "crossMidnight": entry.cross_midnight,
        "estimateMinutes": entry.estimate_minutes,
        "pastDeadline": entry.past_deadline,
        "subkind": entry.subkind,
        "line": format_entry_line(entry),
    }


def _conflict_to_dict(conflict: BriefConflict) -> dict[str, Any]:
    return {
        "first": {
            "eventId": conflict.first.event_id,
            "occurrenceId": conflict.first.occurrence_id,
            "blockId": conflict.first.block_id,
        },
        "second": {
            "eventId": conflict.second.event_id,
            "occurrenceId": conflict.second.occurrence_id,
            "blockId": conflict.second.block_id,
        },
        "firstTitle": conflict.first_title,
        "secondTitle": conflict.second_title,
        "startClock": conflict.start_clock,
        "endClock": conflict.end_clock,
        "overlapMinutes": conflict.overlap_minutes,
        "sameItem": conflict.same_item,
        "line": format_conflict_line(conflict),
    }


def to_preview_dict(
    brief: TimeBrief,
    *,
    title_limit: int = 20,
    section_limit: int | None = None,
) -> dict[str, Any]:
    """Serialize TimeBrief for Settings preview, Agent tools, and fixtures.

    Preserves legacy `at`, `count`, `titles`, and `progress` keys while adding
    structured time-aware fields (`sections`, `conflicts`, `tomorrow`, `stats`).
    """
    if brief.private:
        return {
            "slot": brief.slot,
            "scope": brief.scope,
            "date": brief.brief_date.isoformat(),
            "zone": brief.zone,
            "private": True,
            "at": brief.generated_at.replace(tzinfo=None).isoformat(timespec="minutes"),
            "count": brief.total_listed_items,
            "titles": [],
            "progress": "",
            "headline": brief.headline,
            "hasContent": brief.has_content,
            "incomplete": brief.stats.incomplete,
            "issues": list(brief.stats.issues),
            "sections": {},
            "conflicts": [],
            "tomorrow": [],
            "tomorrowConflicts": [],
            "text": render_windows_summary(brief),
        }

    flat_lines: list[str] = []
    for name in SECTION_ORDER:
        for entry in brief.sections.get(name, ()):
            flat_lines.append(format_entry_line(entry))
            if len(flat_lines) >= title_limit:
                break
        if len(flat_lines) >= title_limit:
            break

    sections_out = {
        name: [
            _entry_to_dict(entry)
            for entry in (entries if section_limit is None else entries[:section_limit])
        ]
        for name, entries in brief.sections.items()
        if entries
    }
    tomorrow_out = [
        _entry_to_dict(entry)
        for entry in (brief.tomorrow if section_limit is None else brief.tomorrow[:section_limit])
    ]

    return {
        "slot": brief.slot,
        "scope": brief.scope,
        "date": brief.brief_date.isoformat(),
        "zone": brief.zone,
        "private": False,
        "at": brief.generated_at.replace(tzinfo=None).isoformat(timespec="minutes"),
        "count": brief.total_listed_items,
        "titles": flat_lines,
        "progress": brief.completion_line,
        "headline": brief.headline,
        "hasContent": brief.has_content,
        "stats": {
            "todayTotal": brief.stats.today_total,
            "todayCompleted": brief.stats.today_completed,
            "todayRemaining": brief.stats.today_remaining,
            "completionPercent": brief.stats.completion_percent,
            "busyMinutes": brief.stats.busy_minutes,
            "scheduledBlockCount": brief.stats.scheduled_block_count,
            "conflictCount": brief.stats.conflict_count,
            "todayDdlCount": brief.stats.today_ddl_count,
            "overdueDdlCount": brief.stats.overdue_ddl_count,
            "upcomingDdlCount": brief.stats.upcoming_ddl_count,
            "tomorrowCount": brief.stats.tomorrow_count,
            "incomplete": brief.stats.incomplete,
            "issues": list(brief.stats.issues),
            "warnings": list(brief.stats.warnings),
        },
        "sections": sections_out,
        "conflicts": [_conflict_to_dict(c) for c in brief.conflicts],
        "tomorrow": tomorrow_out,
        "tomorrowConflicts": [_conflict_to_dict(c) for c in brief.tomorrow_conflicts],
        "text": render_preview_text(brief, section_limit=section_limit),
    }
