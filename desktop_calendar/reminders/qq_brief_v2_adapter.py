"""Client Adapter for QQ Brief Protocol v2 & Time-Aware Remote Queries.

Architectural boundaries:
- Client Python (`TimeBrief` / `time_projection` / `CalendarRuntime`) stays the SOLE
  calendar authority. This module performs ZERO independent schedule/DST/busy math
  and performs ZERO SQLite writes, ledger mutations, or LLM/network calls.
- All outputs strictly conform to `docs/proactive-brief-v2.schema.json`,
  `docs/proactive-notifications-v1.schema.json`, and `docs/remote-interaction-v2.schema.json`.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from types import SimpleNamespace
from typing import Any

SUPPORTED_BRIEF_CONTEXT_VERSIONS: tuple[int, ...] = (1, 2)

V2_SECTION_ORDER: tuple[str, ...] = (
    "overdue_deadlines",
    "today_deadlines",
    "timed",
    "all_day",
    "todos",
    "unfinished",
    "upcoming_deadlines",
)

# DDL sections receive quota priority so dense ordinary schedules never starve deadlines.
V2_QUOTA_ALLOCATION_ORDER: tuple[str, ...] = (
    "overdue_deadlines",
    "today_deadlines",
    "upcoming_deadlines",
    "timed",
    "all_day",
    "todos",
    "unfinished",
)

V2_DEFAULT_SECTION_QUOTAS: dict[str, int] = {
    "overdue_deadlines": 4,
    "today_deadlines": 4,
    "timed": 5,
    "all_day": 3,
    "todos": 3,
    "unfinished": 3,
    "upcoming_deadlines": 4,
}

V2_AVAILABILITY_STATES = frozenset(
    {"free", "busy", "tentative", "out_of_office", "working_elsewhere", "unknown"}
)
V2_CROSS_MIDNIGHT_KINDS = frozenset({"from_yesterday", "to_tomorrow", "multi_day"})

V2_MAX_SECTION_ITEMS = 10
V2_MAX_COMBINED_ITEMS = 30
V2_MAX_CONFLICT_ITEMS = 3
V2_MAX_TOMORROW_ITEMS = 5
V2_MAX_SECTION_TOTAL = 500
V2_MAX_TODAY_TOTAL = 5000
V2_MAX_BUSY_MINUTES = 2880
MAX_PROACTIVE_COUNT = 500
MAX_PROACTIVE_TTL_SECONDS = 48 * 3600

BRIEF_ACTIONS: tuple[str, ...] = ("view_today", "view_week", "view_ddl")
DEFAULT_QQ_MAX_BYTES = 1900

_AVAILABILITY_LABELS = {
    "free": "空闲",
    "busy": "忙碌",
    "tentative": "暂定",
    "out_of_office": "外出",
    "working_elsewhere": "异地办公",
    "unknown": "状态未知",
}

_AVAILABILITY_PRIORITY = {
    "out_of_office": 0,
    "busy": 1,
    "working_elsewhere": 2,
    "tentative": 3,
    "free": 4,
    "unknown": 5,
}

_VALID_EVENT_TYPES = frozenset({"general", "urgent", "ddl"})
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_HHMM_RE = re.compile(r"^[0-9]{2}:[0-9]{2}$")
_ISO_DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_REBUILD_ALLOWED_STATUSES = frozenset({None, "pending"})


@dataclass(frozen=True)
class BriefDowngradeDecision:
    """Advisory protocol-downgrade classification after a preflight brief failure.

    IMPORTANT: This value object is strictly a protocol-level recommendation. It MUST NOT
    be used to trigger re-delivery directly while bypassing `DeliveryQueue` /
    `QQReminderBackend` ledger, attempt, expiry, cancellation, privacy, and binding gates.
    """

    should_downgrade: bool
    next_brief_version: int
    should_retry: bool
    preserve_notification_id: bool
    reason: str


def _valid_account_id(account: Any) -> bool:
    return (
        isinstance(account, str)
        and 0 < len(account) <= 256
        and all(ch.isprintable() and not ch.isspace() for ch in account)
    )


def _collapse_clip(raw: Any, limit: int, *, fallback: str = "") -> str:
    cleaned = " ".join(str("" if raw is None else raw).replace("\0", " ").split())
    if not cleaned:
        cleaned = fallback
    if len(cleaned) <= limit:
        return cleaned
    if limit <= 1:
        return cleaned[:limit]
    return cleaned[: limit - 1] + "…"


def _format_duration_zh(minutes: int) -> str:
    try:
        from desktop_calendar.reminders.time_brief import format_duration_zh

        return format_duration_zh(minutes)
    except ImportError:
        if minutes <= 0:
            return "0 分钟"
        hours, rem = divmod(minutes, 60)
        if hours and rem:
            return f"{hours} 小时 {rem} 分钟"
        if hours:
            return f"{hours} 小时"
        return f"{rem} 分钟"


def _fit_utf8_lines(lines: list[str], max_bytes: int) -> str:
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


def _validate_supported_versions(supported_versions: tuple[int, ...]) -> tuple[int, ...]:
    if not isinstance(supported_versions, (tuple, list)) or not (1 <= len(supported_versions) <= 4):
        raise ValueError("invalid_supported_brief_versions")
    if any(type(v) is not int or v not in (1, 2) for v in supported_versions):
        raise ValueError("invalid_supported_brief_versions")
    if len(set(supported_versions)) != len(supported_versions):
        raise ValueError("duplicate_supported_brief_versions")
    return tuple(supported_versions)


# ---------------------------------------------------------------------------
# 1. Explicit Session Capability Negotiation & Safe Downgrade Guards
# ---------------------------------------------------------------------------


def build_notification_capability_request(
    base_capability_request: bytes | str | dict[str, Any],
    *,
    supported_brief_versions: tuple[int, ...] = SUPPORTED_BRIEF_CONTEXT_VERSIONS,
) -> bytes:
    """Extend a base `capability_request` with v0.18 `brief_context` negotiation.

    Keeps `brief_context_version=1` alongside `supported_brief_context_versions=[1, 2]`
    when `interaction_schema_version == 2`, guaranteeing seamless v1 negotiation against
    un-upgraded servers and automatic v2 upgrade against v2-enabled servers.
    """
    versions = _validate_supported_versions(supported_brief_versions)
    if isinstance(base_capability_request, bytes):
        payload = json.loads(base_capability_request.decode("utf-8"))
    elif isinstance(base_capability_request, str):
        payload = json.loads(base_capability_request)
    elif isinstance(base_capability_request, dict):
        payload = dict(base_capability_request)
    else:
        raise ValueError("invalid_capability_request")

    if not isinstance(payload, dict):
        raise ValueError("invalid_capability_request")

    if payload.get("interaction_schema_version") == 2:
        payload["brief_context_version"] = 1 if 1 in versions else versions[0]
        payload["supported_brief_context_versions"] = list(versions)
    else:
        payload.pop("brief_context_version", None)
        payload.pop("supported_brief_context_versions", None)

    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def parse_negotiated_brief_context_version(
    proactive_block: Any,
    *,
    proactive_enabled: bool,
    supported_versions: tuple[int, ...] = SUPPORTED_BRIEF_CONTEXT_VERSIONS,
) -> int:
    """Fail-closed parser for `session.proactive_notifications.brief_context_version`."""
    versions = _validate_supported_versions(supported_versions)
    if not proactive_enabled or not isinstance(proactive_block, dict):
        return 0
    if proactive_block.get("enabled") is not True:
        return 0
    ver = proactive_block.get("brief_context_version")
    if type(ver) is int and ver in versions:
        return ver
    return 0


def select_brief_context_version(
    binding: Any,
    *,
    override: int | None = None,
    supported_versions: tuple[int, ...] = SUPPORTED_BRIEF_CONTEXT_VERSIONS,
) -> int:
    """Select effective wire brief context version (`0`, `1`, or `2`) fail-closed."""
    versions = _validate_supported_versions(supported_versions)
    if override is not None:
        if type(override) is not int or override not in (0, *versions):
            raise ValueError("unsupported_brief_context_version")
        return override
    ver = getattr(binding, "brief_context_version", 0)
    if type(ver) is int and ver in (0, *versions):
        return ver
    return 0


def can_rebuild_brief_for_version_change(
    ledger_status: str | None,
    *,
    submission: str | None = None,
) -> bool:
    """Pure ledger-eligibility predicate for rebuilding an unaccepted brief attempt.

    Only returns `True` for `None` / `"pending"` or `("failed", submission="preflight")`.
    Terminal or uncertain states (`sent`, `unknown`, `dispatching`, `submitted`,
    `expired`, `user_opt_out`, `skipped`, `cancelled`, `rate_limited`, or non-preflight
    `failed`) MUST NEVER be re-dispatched on capability downgrade.

    NOTE: Returning `True` alone does NOT authorize resending; callers (`DeliveryQueue` /
    `QQReminderBackend`) must still check expiry, cancellation, attempt budget, privacy,
    and active binding generation.
    """
    if ledger_status in _REBUILD_ALLOWED_STATUSES:
        return True
    return ledger_status == "failed" and submission == "preflight"


def classify_brief_version_downgrade(
    http_status: int | None,
    response_body: Any,
    *,
    sent_brief_version: int,
    prior_ledger_status: str | None = None,
    prior_submission: str | None = None,
) -> BriefDowngradeDecision:
    """Return an advisory downgrade classification for a preflight brief rejection.

    A returned `BriefDowngradeDecision(should_downgrade=True, ...)` ONLY expresses
    that HTTP `400 unsupported_brief_context_version` was a pre-delivery protocol mismatch.
    It does NOT authorize bypassing `DeliveryQueue` (`MAX_ATTEMPTS`, `expires_at`,
    `cancelled`, `unknown` lock) or `QQReminderBackend` (`private`, binding `generation`)
    to trigger another send directly.
    """
    if prior_ledger_status is not None and not can_rebuild_brief_for_version_change(
        prior_ledger_status, submission=prior_submission
    ):
        return BriefDowngradeDecision(
            should_downgrade=False,
            next_brief_version=sent_brief_version if type(sent_brief_version) is int else 0,
            should_retry=False,
            preserve_notification_id=True,
            reason="terminal_or_uncertain_ledger",
        )

    if (
        type(sent_brief_version) is int
        and sent_brief_version >= 2
        and http_status == 400
        and isinstance(response_body, dict)
        and response_body.get("error") == "unsupported_brief_context_version"
    ):
        return BriefDowngradeDecision(
            should_downgrade=True,
            next_brief_version=1,
            should_retry=True,
            preserve_notification_id=True,
            reason="server_rejected_v2_preflight",
        )

    return BriefDowngradeDecision(
        should_downgrade=False,
        next_brief_version=sent_brief_version if type(sent_brief_version) is int else 0,
        should_retry=False,
        preserve_notification_id=True,
        reason="not_version_downgrade_eligible",
    )


# ---------------------------------------------------------------------------
# 2. Authoritative TimeBrief -> brief_context v2 Adapter
# ---------------------------------------------------------------------------


def _entry_to_v2_item(entry: Any) -> dict[str, Any]:
    out: dict[str, Any] = {
        "title": _collapse_clip(getattr(entry, "title", ""), 200, fallback="未命名事项"),
        "time_label": _collapse_clip(getattr(entry, "time_label", ""), 48, fallback=""),
    }
    detail = _collapse_clip(getattr(entry, "detail_label", ""), 80, fallback="")
    if detail:
        out["detail"] = detail
    avail = getattr(entry, "availability", None)
    sec = getattr(entry, "section", "")
    if avail in V2_AVAILABILITY_STATES and sec in ("timed_blocks", "points", "all_day", "tomorrow"):
        out["availability"] = avail
    cm = getattr(entry, "cross_midnight", None)
    if cm in V2_CROSS_MIDNIGHT_KINDS:
        out["cross_midnight"] = cm
    if getattr(entry, "overdue", False) is True:
        out["overdue"] = True
    if getattr(entry, "past_deadline", False) is True:
        out["past_deadline"] = True
    if getattr(entry, "urgent", False) is True or getattr(entry, "subkind", "") == "urgent_todo":
        out["urgent"] = True
    return out


def _build_incomplete_notice(stats: Any) -> str:
    issues = set(getattr(stats, "issues", ()) or ())
    if "incomplete_source" in issues:
        return "部分重复系列未完全展开，统计暂不完整"
    if "skipped_day" in issues or getattr(stats, "warnings", ()):
        return "存在时区切换或跳过日期边界，统计暂不完整"
    return "部分统计结果未完全生成，请以桌面月历为准"


def _tomorrow_identity_key(entry: Any, idx: int) -> tuple[Any, ...]:
    event_id = getattr(entry, "event_id", None)
    if isinstance(event_id, str) and event_id:
        occ_id = getattr(entry, "occurrence_id", None)
        return ("item", event_id, occ_id if isinstance(occ_id, str) and occ_id else None)
    return ("anon", idx)


def _is_tomorrow_deadline_entry(entry: Any) -> bool:
    subkind = getattr(entry, "subkind", "")
    if subkind:
        return subkind == "deadline"
    return not getattr(entry, "block_id", None) and "截止" in str(getattr(entry, "time_label", ""))


def _join_bounded_time_labels(labels: list[str], *, max_len: int = 48) -> tuple[str, list[str]]:
    if not labels:
        return "", []
    if len(labels) == 1:
        return _collapse_clip(labels[0], max_len), []
    full = " / ".join(labels)
    if len(full) <= max_len:
        return full, []
    suffix = f" 等{len(labels)}个时段"
    kept: list[str] = []
    for lbl in labels:
        candidate = (" / ".join([*kept, lbl])) + suffix
        if len(candidate) <= max_len:
            kept.append(lbl)
        else:
            break
    if kept:
        return " / ".join(kept) + suffix, labels[len(kept) :]
    if max_len > len(suffix) + 1:
        return _collapse_clip(labels[0], max_len - len(suffix)) + suffix, labels[1:]
    return _collapse_clip(labels[0], max_len), labels[1:]


def _merge_tomorrow_group(entries: list[Any]) -> dict[str, Any]:
    if len(entries) == 1:
        return _entry_to_v2_item(entries[0])

    deadline_entries: list[Any] = []
    schedule_entries: list[Any] = []
    for entry in entries:
        if _is_tomorrow_deadline_entry(entry):
            deadline_entries.append(entry)
        else:
            schedule_entries.append(entry)

    schedule_labels = [
        lbl
        for lbl in (_collapse_clip(getattr(e, "time_label", ""), 48, fallback="") for e in schedule_entries)
        if lbl
    ]
    deadline_labels = list(
        dict.fromkeys(
            lbl
            for lbl in (_collapse_clip(getattr(e, "time_label", ""), 48, fallback="") for e in deadline_entries)
            if lbl
        )
    )

    if schedule_labels:
        time_label, overflow_labels = _join_bounded_time_labels(schedule_labels, max_len=48)
        deadlines_in_detail = deadline_labels
    else:
        time_label = _collapse_clip(" / ".join(deadline_labels), 48, fallback="")
        overflow_labels = []
        deadlines_in_detail = []

    detail_parts: list[str] = []
    seen_details: set[str] = set()
    for part in deadlines_in_detail:
        if part not in seen_details:
            seen_details.add(part)
            detail_parts.append(part)
    for entry in entries:
        dlbl = _collapse_clip(getattr(entry, "detail_label", ""), 80, fallback="")
        if dlbl and dlbl != time_label and dlbl not in seen_details:
            seen_details.add(dlbl)
            detail_parts.append(dlbl)

    if overflow_labels:
        base_text = " · ".join(detail_parts)
        sep_len = 3 if detail_parts else 0
        rem_budget = max(0, 80 - len(base_text) - sep_len)
        full_extra = "另含 " + " / ".join(overflow_labels)
        if len(full_extra) <= rem_budget:
            detail_parts.append(full_extra)
        elif rem_budget > 0:
            fit: list[str] = []
            tail = f" 等{len(overflow_labels)}段"
            for olbl in overflow_labels:
                cand = "另含 " + " / ".join([*fit, olbl]) + tail
                if len(cand) <= rem_budget:
                    fit.append(olbl)
                else:
                    break
            if fit:
                detail_parts.append("另含 " + " / ".join(fit) + tail)
            else:
                compact_extra = f"另含 {len(overflow_labels)} 个时段"
                if len(compact_extra) <= rem_budget:
                    detail_parts.append(compact_extra)

    detail = _collapse_clip(" · ".join(detail_parts), 80, fallback="")
    title = _collapse_clip(getattr(entries[0], "title", ""), 200, fallback="未命名事项")
    out: dict[str, Any] = {
        "title": title,
        "time_label": time_label,
    }
    if detail:
        out["detail"] = detail

    avails = {
        avail
        for avail in (getattr(e, "availability", None) for e in entries)
        if avail in V2_AVAILABILITY_STATES
    }
    if avails:
        out["availability"] = min(avails, key=lambda a: _AVAILABILITY_PRIORITY[a])

    cms = {
        cm
        for cm in (getattr(e, "cross_midnight", None) for e in entries)
        if cm in V2_CROSS_MIDNIGHT_KINDS
    }
    if "multi_day" in cms or ("from_yesterday" in cms and "to_tomorrow" in cms):
        out["cross_midnight"] = "multi_day"
    elif "from_yesterday" in cms:
        out["cross_midnight"] = "from_yesterday"
    elif "to_tomorrow" in cms:
        out["cross_midnight"] = "to_tomorrow"

    if any(getattr(e, "overdue", False) is True for e in entries):
        out["overdue"] = True
    if any(getattr(e, "past_deadline", False) is True for e in entries):
        out["past_deadline"] = True
    if any(getattr(e, "urgent", False) is True or getattr(e, "subkind", "") == "urgent_todo" for e in entries):
        out["urgent"] = True
    return out


def _merge_tomorrow_entries(tomorrow: tuple[Any, ...]) -> list[dict[str, Any]]:
    grouped: dict[tuple[Any, ...], list[Any]] = {}
    for idx, entry in enumerate(tomorrow):
        key = _tomorrow_identity_key(entry, idx)
        grouped.setdefault(key, []).append(entry)
    return [_merge_tomorrow_group(group) for group in grouped.values()]


def build_brief_context_v2(
    brief: Any,
    *,
    section_quotas: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Project an authoritative `TimeBrief` into `brief_context` v2 JSON.

    Strictly conforms to `docs/proactive-brief-v2.schema.json`:
    - Privacy mode (`brief.private == True`) returns ONLY `{version: 2, slot, date}`.
    - Routes elapsed `today_deadlines` (`entry.overdue == True`) into `overdue_deadlines`
      and adjusts `today_ddl_count` / `overdue_ddl_count` cleanly.
    - Deduplicates multi-block + point timed events via `headline_meta.timed_unique_count`
      while tracking total time blocks in `section_totals.timed`.
    - Allocates wire quotas (`<=10` per section, `<=30` combined) giving DDL sections
      strict priority over ordinary agenda items.
    - Emits `completion` ONLY on complete, non-private evening briefs.
    - Merges tomorrow blocks + deadline entries belonging to the same `(event_id, occurrence_id)`
      into one rich entry so `tomorrow.total` preserves `stats.tomorrow_count`.
    """
    slot = getattr(brief, "slot", None)
    if slot not in ("morning", "evening"):
        raise ValueError("invalid_brief_slot")
    private = getattr(brief, "private", None)
    if type(private) is not bool:
        raise ValueError("invalid_privacy")
    brief_date = getattr(brief, "brief_date", None)
    if not isinstance(brief_date, date):
        raise ValueError("invalid_brief_date")

    if private:
        return {
            "version": 2,
            "slot": slot,
            "date": brief_date.isoformat(),
        }

    stats = brief.stats
    sections = getattr(brief, "sections", {}) or {}
    is_incomplete = bool(stats.incomplete)

    raw_sections: dict[str, list[dict[str, Any]]] = {k: [] for k in V2_SECTION_ORDER}

    # 1. External overdue deadlines first
    for entry in sections.get("overdue_deadlines", ()):
        raw_sections["overdue_deadlines"].append(_entry_to_v2_item(entry))

    # 2. Today deadlines: split elapsed minute-level overdue entries into overdue_deadlines
    overdue_today_count = 0
    for entry in sections.get("today_deadlines", ()):
        v2_entry = _entry_to_v2_item(entry)
        if getattr(entry, "overdue", False) is True:
            overdue_today_count += 1
            raw_sections["overdue_deadlines"].append(v2_entry)
        else:
            raw_sections["today_deadlines"].append(v2_entry)

    # 3. Merge timed blocks & time points chronologically, preserving distinct unique item count
    timed_unique_keys: set[tuple[str, str | None]] = set()
    timed_sortable: list[tuple[tuple[str, int], dict[str, Any]]] = []
    seq = 0
    for entry in sections.get("timed_blocks", ()):
        timed_unique_keys.add((entry.event_id, entry.occurrence_id))
        timed_sortable.append(((getattr(entry, "start_clock", "") or "99:99", seq), _entry_to_v2_item(entry)))
        seq += 1
    for entry in sections.get("points", ()):
        timed_unique_keys.add((entry.event_id, entry.occurrence_id))
        timed_sortable.append(((getattr(entry, "start_clock", "") or "99:99", seq), _entry_to_v2_item(entry)))
        seq += 1
    timed_sortable.sort(key=lambda row: row[0])
    raw_sections["timed"] = [row[1] for row in timed_sortable]

    for sec_src, sec_dst in (("all_day", "all_day"), ("todos", "todos"), ("unfinished", "unfinished"), ("upcoming_deadlines", "upcoming_deadlines")):
        raw_sections[sec_dst] = [_entry_to_v2_item(entry) for entry in sections.get(sec_src, ())]

    # Enforce per-section wire bounds & compute DDL-prioritized section slices
    section_totals: dict[str, int] = {}
    for sec in V2_SECTION_ORDER:
        rows = raw_sections[sec]
        if rows:
            if len(rows) > V2_MAX_SECTION_TOTAL:
                raise ValueError("提醒批次超过主动通知协议上限")
            section_totals[sec] = len(rows)

    quotas = dict(V2_DEFAULT_SECTION_QUOTAS)
    if section_quotas:
        for k, v in section_quotas.items():
            if k in quotas and type(v) is int and v >= 0:
                quotas[k] = v

    picked_sections: dict[str, list[dict[str, Any]]] = {}
    combined_count = 0
    for sec in V2_QUOTA_ALLOCATION_ORDER:
        rows = raw_sections[sec]
        if not rows:
            continue
        cap = min(len(rows), quotas[sec], V2_MAX_SECTION_ITEMS, max(0, V2_MAX_COMBINED_ITEMS - combined_count))
        if cap > 0:
            picked_sections[sec] = rows[:cap]
            combined_count += cap

    ordered_sections = {sec: picked_sections[sec] for sec in V2_SECTION_ORDER if sec in picked_sections}

    # Headline meta (strictly adhering to client authority & schema constraints)
    today_ddl_cnt = max(0, int(stats.today_ddl_count or 0) - overdue_today_count)
    overdue_ddl_cnt = int(stats.overdue_ddl_count or 0) + overdue_today_count
    upcoming_ddl_cnt = int(stats.upcoming_ddl_count or 0)
    for key_cnt in (today_ddl_cnt, overdue_ddl_cnt, upcoming_ddl_cnt):
        if key_cnt > V2_MAX_SECTION_TOTAL:
            raise ValueError("提醒批次超过主动通知协议上限")

    headline_meta: dict[str, Any] = {
        "incomplete": is_incomplete,
        "today_ddl_count": today_ddl_cnt,
        "overdue_ddl_count": overdue_ddl_cnt,
        "upcoming_ddl_count": upcoming_ddl_cnt,
    }
    if is_incomplete:
        headline_meta["incomplete_notice"] = _collapse_clip(_build_incomplete_notice(stats), 120, fallback="统计暂不完整")

    if stats.today_total is not None:
        if type(stats.today_total) is not int or not (0 <= stats.today_total <= V2_MAX_TODAY_TOTAL):
            raise ValueError("invalid_today_total")
        headline_meta["today_total"] = stats.today_total
    else:
        headline_meta["today_total"] = None

    if timed_unique_keys:
        timed_unique_cnt = len(timed_unique_keys)
        if timed_unique_cnt > V2_MAX_SECTION_TOTAL or timed_unique_cnt > section_totals.get("timed", 0):
            raise ValueError("invalid_timed_unique_count")
        if headline_meta["today_total"] is not None and timed_unique_cnt > headline_meta["today_total"]:
            raise ValueError("timed_unique_exceeds_today_total")
        headline_meta["timed_unique_count"] = timed_unique_cnt

    if stats.busy_minutes is not None:
        busy_min = int(stats.busy_minutes)
        if not (0 <= busy_min <= V2_MAX_BUSY_MINUTES):
            raise ValueError("invalid_busy_minutes")
        headline_meta["busy_minutes"] = busy_min
        if busy_min > 0:
            busy_lbl = _collapse_clip(_format_duration_zh(busy_min), 32)
            if busy_lbl:
                headline_meta["busy_label"] = busy_lbl
    else:
        headline_meta["busy_minutes"] = None

    ctx: dict[str, Any] = {
        "version": 2,
        "slot": slot,
        "date": brief_date.isoformat(),
        "headline_meta": headline_meta,
    }
    if ordered_sections:
        ctx["sections"] = ordered_sections
    if section_totals:
        ctx["section_totals"] = section_totals

    # Evening completion block (strictly forbidden when morning or stats.incomplete)
    if (
        slot == "evening"
        and getattr(brief, "_completion_enabled", False) is True
        and not is_incomplete
        and stats.today_total is not None
        and stats.today_completed is not None
        and stats.today_remaining is not None
    ):
        tot = stats.today_total
        done_n = stats.today_completed
        rem_n = stats.today_remaining
        pct = stats.completion_percent
        if (
            type(tot) is int
            and type(done_n) is int
            and type(rem_n) is int
            and 0 <= done_n <= tot <= V2_MAX_TODAY_TOTAL
            and rem_n == tot - done_n
        ):
            ctx["completion"] = {
                "total": tot,
                "completed": done_n,
                "remaining": rem_n,
                "percent": None if tot == 0 else pct,
            }

    # Same-day conflicts summary
    conflicts = tuple(getattr(brief, "conflicts", ()) or ())
    if conflicts:
        cf_total = len(conflicts)
        if cf_total > V2_MAX_SECTION_TOTAL:
            raise ValueError("提醒批次超过主动通知协议上限")
        cf_items = []
        for cf in conflicts[: min(2, V2_MAX_CONFLICT_ITEMS)]:
            if getattr(cf, "same_item", False):
                summary = f"{_collapse_clip(cf.first_title, 28)}（同事项重叠 {cf.overlap_minutes} 分钟）"
            else:
                summary = (
                    f"{_collapse_clip(cf.first_title, 18)} 与 "
                    f"{_collapse_clip(cf.second_title, 18)}（重叠 {cf.overlap_minutes} 分钟）"
                )
            row_cf: dict[str, Any] = {
                "window": _collapse_clip(f"{cf.start_clock}–{cf.end_clock}", 40, fallback="时段重叠"),
                "summary": _collapse_clip(summary, 120, fallback="存在时段冲突"),
            }
            if getattr(cf, "same_item", False) is True:
                row_cf["same_item"] = True
            cf_items.append(row_cf)
        ctx["conflicts"] = {
            "total": cf_total,
            "items": cf_items,
        }

    # Evening tomorrow preview: merge multi-block + deadline rows sharing `(event_id, occurrence_id)`
    # so `tomorrow.total` matches `stats.tomorrow_count` while remaining `>= len(tomorrow.items)`.
    tomorrow = tuple(getattr(brief, "tomorrow", ()) or ())
    if slot == "evening" and tomorrow:
        merged_tomorrow = _merge_tomorrow_entries(tomorrow)
        tm_items = merged_tomorrow[:V2_MAX_TOMORROW_ITEMS]
        raw_tm_total = getattr(stats, "tomorrow_count", None)
        if type(raw_tm_total) is int and raw_tm_total >= len(merged_tomorrow):
            tm_total = raw_tm_total
        else:
            tm_total = len(merged_tomorrow)
        if tm_total > V2_MAX_SECTION_TOTAL:
            raise ValueError("提醒批次超过主动通知协议上限")
        tm_block: dict[str, Any] = {
            "date": (brief_date + timedelta(days=1)).isoformat(),
            "total": tm_total,
            "items": tm_items,
        }
        tm_conflicts = tuple(getattr(brief, "tomorrow_conflicts", ()) or ())
        if len(tm_conflicts) > V2_MAX_SECTION_TOTAL:
            raise ValueError("提醒批次超过主动通知协议上限")
        tm_block["conflict_count"] = len(tm_conflicts)
        ctx["tomorrow"] = tm_block

    return ctx


# ---------------------------------------------------------------------------
# 3. Unified Proactive Wire Payload Builder (v0 / v1 / v2)
# ---------------------------------------------------------------------------


def build_qq_brief_payload(
    brief: Any,
    binding: Any,
    *,
    notification_id: str,
    triggered_at: datetime,
    expires_at: datetime,
    attempt: int = 1,
    manual_test: bool = False,
    brief_context_version: int | None = None,
    section_quotas: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Build `/api/notifications/proactive` JSON payload using negotiated version.

    - For negotiated version `0` or `1`, delegates cleanly to existing client
      `desktop_calendar.reminders.time_brief.build_qq_payload` to preserve single-source parity.
    - For negotiated version `2`, emits `proactiveNotificationRequestBriefV2` with
      `items: []`, omitted `brief_counts`, authoritative `brief_context` v2, and
      bounded `fallback_text`.
    """
    effective_ver = select_brief_context_version(binding, override=brief_context_version)
    if effective_ver in (0, 1):
        from desktop_calendar.reminders.time_brief import build_qq_payload

        effective_binding = (
            binding
            if getattr(binding, "brief_context_version", 0) == effective_ver
            else SimpleNamespace(
                account=binding.account,
                supported_actions=getattr(binding, "supported_actions", ()),
                brief_context_version=effective_ver,
            )
        )
        return build_qq_payload(
            brief,
            effective_binding,
            notification_id=notification_id,
            triggered_at=triggered_at,
            expires_at=expires_at,
            attempt=attempt,
            manual_test=manual_test,
        )

    from desktop_calendar.reminders.notification_model import BRIEF_SLOTS, BRIEF_TITLES
    from desktop_calendar.reminders.time_brief import render_qq_text
    from desktop_calendar.time_contract import _zone

    if not isinstance(notification_id, str) or not _HEX64_RE.fullmatch(notification_id):
        raise ValueError("invalid_notification_id")
    if type(attempt) is not int or not 1 <= attempt <= 10:
        raise ValueError("invalid_attempt")
    if not isinstance(triggered_at, datetime) or triggered_at.utcoffset() is None:
        raise ValueError("missing_offset")
    if not isinstance(expires_at, datetime) or expires_at.utcoffset() is None:
        raise ValueError("missing_offset")
    ttl = (expires_at - triggered_at).total_seconds()
    if ttl <= 0 or ttl > MAX_PROACTIVE_TTL_SECONDS:
        raise ValueError("invalid_expiry_window")
    account = getattr(binding, "account", None)
    if not _valid_account_id(account):
        raise ValueError("invalid_account_id")
    if getattr(brief, "total_listed_items", 0) > MAX_PROACTIVE_COUNT:
        raise ValueError("提醒批次超过主动通知协议上限")
    if brief.slot not in BRIEF_SLOTS:
        raise ValueError("invalid_brief_slot")

    tz = _zone(brief.zone)
    private = bool(brief.private)
    ctx_v2 = build_brief_context_v2(brief, section_quotas=section_quotas)

    prefix = f"【测试{BRIEF_TITLES[brief.slot]}】\n" if manual_test else ""
    prefix_bytes = len(prefix.encode("utf-8"))
    fallback_body = render_qq_text(brief, max_bytes=max(200, DEFAULT_QQ_MAX_BYTES - prefix_bytes))
    fallback_text = (prefix + fallback_body)[:4000]
    if not fallback_text.strip():
        fallback_text = f"{prefix}今日日程简报已生成，请打开桌面月历查看。"[:4000]

    supported = getattr(binding, "supported_actions", ())
    actions = (
        []
        if (private or manual_test)
        else [{"action": act, "target": notification_id} for act in BRIEF_ACTIONS if act in supported]
    )

    payload: dict[str, Any] = {
        "protocol_version": 1,
        "notification_id": notification_id,
        "type": "brief",
        "attempt": attempt,
        "account_id": account,
        "channel": "qq",
        "triggered_at": triggered_at.astimezone(tz).isoformat(),
        "expires_at": expires_at.astimezone(tz).isoformat(),
        "private": private,
        "count": int(brief.total_listed_items),
        "brief_context": ctx_v2,
        "items": [],
        "fallback_text": fallback_text,
        "actions": actions,
    }
    if manual_test:
        payload["is_test"] = True
    return payload


# ---------------------------------------------------------------------------
# 4. Time-Aware Remote `/brief` Result & Receipt Adapters
# ---------------------------------------------------------------------------


def build_remote_brief_result(
    brief: Any,
    *,
    max_bytes: int = DEFAULT_QQ_MAX_BYTES,
) -> dict[str, Any]:
    """Convert an authoritative `TimeBrief` into `query_brief`-compatible result dict."""
    from desktop_calendar.reminders.notification_model import BRIEF_GROUP_QUOTAS
    from desktop_calendar.reminders.time_brief import render_qq_text

    today_iso = brief.brief_date.isoformat()
    private = bool(brief.private)
    zero_counts = {"timed": 0, "untimed": 0, "unfinished": 0, "upcoming": 0, "overdue": 0}

    if private:
        total = max(0, int(getattr(brief, "total_listed_items", 0) or 0))
        if total > 0:
            raw_text = f"共 {total} 项，打开桌面月历查看。"
        elif getattr(brief, "has_content", False):
            raw_text = "今日日程简报已生成，打开桌面月历查看。"
        else:
            raw_text = "本次简报没有事项。"
        return {
            "date": today_iso,
            "scope": brief.scope,
            "slot": brief.slot,
            "private": True,
            "incomplete": bool(brief.stats.incomplete),
            "counts": dict(zero_counts),
            "total": total,
            "agenda_count": 0,
            "items": [],
            "text": _fit_utf8_lines([raw_text], max_bytes),
        }

    wire_items = tuple(getattr(brief, "_wire_items", ()) or ())
    raw_counts = getattr(brief, "_wire_counts", None)
    if isinstance(raw_counts, dict):
        counts = {g: int(raw_counts.get(g, 0)) for g in ("timed", "untimed", "unfinished", "upcoming", "overdue")}
    else:
        counts = dict(zero_counts)
        for it in wire_items:
            grp = it.get("group")
            if grp in counts:
                counts[grp] += 1

    agenda_count = sum(
        1
        for it in wire_items
        if it.get("group") in ("timed", "untimed", "unfinished")
        or (it.get("group") == "upcoming" and it.get("date") == today_iso)
    )

    shown: list[dict[str, Any]] = []
    used = dict.fromkeys(("timed", "untimed", "unfinished", "upcoming", "overdue"), 0)
    reserve = any(it.get("group") == "upcoming" and (it.get("date") or "") > today_iso for it in wire_items)
    for it in wire_items:
        grp = it.get("group")
        if grp not in used:
            continue
        limit = int(BRIEF_GROUP_QUOTAS[grp])
        if reserve and grp == "upcoming" and it.get("date") == today_iso:
            limit = max(0, limit - 1)
        if used[grp] < limit:
            used[grp] += 1
            shown.append(dict(it))

    text = render_qq_text(brief, max_bytes=max_bytes)
    out: dict[str, Any] = {
        "date": today_iso,
        "scope": brief.scope,
        "slot": brief.slot,
        "private": False,
        "incomplete": bool(brief.stats.incomplete),
        "counts": counts,
        "total": sum(counts.values()),
        "agenda_count": agenda_count,
        "items": shown,
        "text": text,
    }
    if (
        brief.slot == "evening"
        and getattr(brief, "_completion_enabled", False) is True
        and not brief.stats.incomplete
        and brief.stats.today_total is not None
        and brief.stats.today_completed is not None
        and brief.stats.today_remaining is not None
    ):
        out["completion"] = {
            "total": brief.stats.today_total,
            "completed": brief.stats.today_completed,
            "remaining": brief.stats.today_remaining,
            "percent": brief.stats.completion_percent,
        }
    return out


def build_remote_brief_receipt(
    brief: Any,
    *,
    schema_version: int = 2,
    max_bytes: int = DEFAULT_QQ_MAX_BYTES,
) -> tuple[dict[str, Any], str]:
    """Produce `(business_receipt, reply_text)` for `/brief` under `remote-interaction` v1/v2.

    Matches `remote_reminder_receipt.py` boundaries:
    - Evening slot, `remaining` scope, incomplete recurrence, or v1 schema degrade cleanly
      to `result_type="message"` while preserving full `reply_text`.
    - Complete morning `agenda`/`ddl` under schema v2 emits `result_type="brief"` with
      bounded 5-group counts and items (`<= 30`), while keeping redacted `brief.total`
      intact under `private=True`.
    """
    res = build_remote_brief_result(brief, max_bytes=max_bytes)
    reply_text = res["text"]
    if (
        schema_version == 2
        and brief.slot == "morning"
        and brief.scope in ("agenda", "ddl")
        and not res["incomplete"]
    ):
        indexed_items = []
        if not res["private"]:
            for idx, item in enumerate(res["items"][:30], 1):
                clean_it: dict[str, Any] = {
                    "index": idx,
                    "group": item["group"],
                    "title": _collapse_clip(item.get("title"), 200, fallback="未命名事项"),
                }
                if item.get("date") and _ISO_DATE_RE.fullmatch(str(item["date"])):
                    clean_it["date"] = str(item["date"])
                t_val = str(item.get("time") or "")
                if t_val == "" or _HHMM_RE.fullmatch(t_val):
                    clean_it["time"] = t_val
                indexed_items.append(clean_it)
        summary_text = "DDL 简报查询" if brief.scope == "ddl" else "简报查询"
        receipt = {
            "schema_version": 2,
            "result_type": "brief",
            "summary": summary_text,
            "events": [],
            "available_actions": [],
            "brief": {
                "date": res["date"],
                "scope": brief.scope,
                "private": res["private"],
                "agenda_count": res["agenda_count"],
                "counts": dict(res["counts"]),
                "total": res["total"],
                "items": indexed_items,
            },
        }
        return receipt, reply_text

    return {
        "schema_version": 2 if schema_version == 2 else 1,
        "result_type": "message",
        "summary": "简报查询完成",
        "events": [],
        "available_actions": [],
    }, reply_text


# ---------------------------------------------------------------------------
# 5. Authoritative Time-Aware Remote `/today` Query & Receipt Adapters
# ---------------------------------------------------------------------------


def _item_date_range(item: Any, ddl_day: date | None, tz: Any, target_day: date) -> tuple[date, date]:
    anchor = item.timing.anchor
    if anchor is not None:
        if anchor.kind == "point":
            d = (anchor.start_marker or anchor.start).instant.astimezone(tz).date()
            return d, d
        if anchor.workdays:
            return anchor.workdays[0], anchor.workdays[-1]
        return anchor.start, anchor.last_day
    if item.timing.blocks:
        start_d = min(b.start.instant.astimezone(tz).date() for b in item.timing.blocks)
        end_d = max((b.end.instant - timedelta(microseconds=1)).astimezone(tz).date() for b in item.timing.blocks)
        return start_d, end_d
    if ddl_day is not None:
        return ddl_day, ddl_day
    return target_day, target_day


def _earliest_slice_clock(slices: list[Any], tz: Any) -> str | None:
    if not slices:
        return None
    earliest = min(slices, key=lambda s: s.span)
    return earliest.span.start.astimezone(tz).strftime("%H:%M")


def build_remote_today_result(
    source: Any,
    target_day: date | str,
    zone: str,
    *,
    done: bool | None = None,
    ddl_only: bool = False,
    private: bool = False,
    page_budget: int = 8,
    reminder_plans: dict[str, dict[str, Any]] | None = None,
    max_bytes: int = DEFAULT_QQ_MAX_BYTES,
) -> dict[str, Any]:
    """Compute `/today` query result directly from authoritative `calculate_range`."""
    from calendar_core import Store
    from desktop_calendar.reminders.time_brief import (
        _format_block_range,
        snapshot_from_store,
    )
    from desktop_calendar.time_contract import DAY, Moment, _day, _zone
    from desktop_calendar.time_projection import calculate_range

    day_obj_date = _day(target_day) if isinstance(target_day, str) else _day(target_day.isoformat())
    tz = _zone(zone)

    if isinstance(source, Store):
        snapshot = snapshot_from_store(source)
    elif type(source) is dict:
        snapshot = source
    else:
        raise ValueError("invalid_query_source")

    day_iso = day_obj_date.isoformat()
    next_iso = (day_obj_date + DAY).isoformat()
    calc_res, sources, warnings = calculate_range(snapshot, day_iso, next_iso, zone, page_budget=page_budget)
    day_view = calc_res.days[0]

    slices_by_key: dict[tuple[str, str | None], list[Any]] = {}
    for slc in day_view.slices:
        slices_by_key.setdefault((slc.target.event_id, slc.target.occurrence_id), []).append(slc)
    deadline_keys = {it.key for it in day_view.deadlines}
    point_keys = {it.key for it in day_view.points}

    incomplete = bool(calc_res.issues)
    if private:
        total = sum(
            1
            for item in day_view.items
            if (done is None or bool(item.completed) is done)
            and (not ddl_only or item.key in deadline_keys)
        )
        if total > 0:
            raw_reply = (
                f"共 {total} 项（部分重复系列未完全展开），打开桌面月历查看。"
                if incomplete
                else f"共 {total} 项，打开桌面月历查看。"
            )
        elif incomplete:
            raw_reply = "部分重复系列未完全展开，请打开桌面月历查看。"
        else:
            raw_reply = "当前查询条件下没有匹配结果。"
        return {
            "date": day_iso,
            "zone": zone,
            "private": True,
            "ddl_only": bool(ddl_only),
            "events": [],
            "total": total,
            "truncated": False,
            "incomplete": incomplete,
            "issues": list(calc_res.issues),
            "warnings": [],
            "busy_minutes": None,
            "conflict_count": None,
            "reply_text": _fit_utf8_lines([raw_reply], max_bytes),
        }

    busy_minutes = (
        None
        if "incomplete_source" in calc_res.issues or "skipped_day" in calc_res.issues
        else round(sum((sp.end - sp.start).total_seconds() for sp in calc_res.busy) / 60)
    )
    conflict_count = None if calc_res.conflicts is None else len(calc_res.conflicts)

    all_rows: list[dict[str, Any]] = []
    for item in day_view.items:
        if done is not None and bool(item.completed) is not done:
            continue
        if ddl_only and item.key not in deadline_keys:
            continue

        src = sources.get(item.event_id) or {}
        title = _collapse_clip(src.get("title"), 200, fallback="未命名事项")
        raw_etype = src.get("eventType", "general")
        etype = raw_etype if raw_etype in _VALID_EVENT_TYPES else "general"

        ddl_val = item.timing.deadline
        if isinstance(ddl_val, Moment):
            ddl_day = ddl_val.instant.astimezone(tz).date()
            ddl_clock = ddl_val.instant.astimezone(tz).strftime("%H:%M")
        elif ddl_val is not None:
            ddl_day = ddl_val
            ddl_clock = src.get("floatingTime") if src.get("legacy") else None
        else:
            ddl_day = None
            ddl_clock = None

        start_d, end_d = _item_date_range(item, ddl_day, tz, day_obj_date)
        day_slices = slices_by_key.get(item.key, [])

        # Wire `time` MUST be strict `HH:MM` or None (never a range string like `09:00–10:30`)
        wire_time: str | None = None
        if day_slices:
            wire_time = _earliest_slice_clock(day_slices, tz)
        elif item.key in point_keys and item.timing.anchor is not None:
            pt_m = item.timing.anchor.start_marker or item.timing.anchor.start
            wire_time = pt_m.instant.astimezone(tz).strftime("%H:%M")
        elif src.get("floatingTime") and _HHMM_RE.fullmatch(str(src["floatingTime"])):
            wire_time = str(src["floatingTime"])
        elif item.key in deadline_keys and ddl_clock and _HHMM_RE.fullmatch(ddl_clock):
            wire_time = ddl_clock

        # Human-readable schedule descriptions preserving multi-block & cross-midnight windows
        display_parts: list[str] = []
        if day_slices:
            for slc in day_slices:
                blk = next((b for b in item.timing.blocks if b.block_id == slc.target.block_id), None)
                if blk is not None:
                    lbl, _, _, _ = _format_block_range(blk.start.instant, blk.end.instant, day_obj_date, day_obj_date, tz)
                    if blk.availability != "busy":
                        lbl = f"{lbl}({_AVAILABILITY_LABELS.get(blk.availability, blk.availability)})"
                    display_parts.append(lbl)
        elif item.key in point_keys and item.timing.anchor is not None:
            pt_m = item.timing.anchor.start_marker or item.timing.anchor.start
            display_parts.append(pt_m.instant.astimezone(tz).strftime("%H:%M"))
        elif item.timing.anchor and item.timing.anchor.kind == "allDay":
            av = item.timing.anchor.availability
            display_parts.append("全天" if av == "free" else f"全天({_AVAILABILITY_LABELS.get(av, av)})")
        elif src.get("floatingTime"):
            display_parts.append(str(src["floatingTime"]))

        row: dict[str, Any] = {
            "event_id": item.event_id,
            "occurrence_id": item.occurrence_id,
            "title": title,
            "date": start_d.isoformat(),
            "time": wire_time,
            "done": bool(item.completed),
            "event_type": etype,
            "_display_times": " / ".join(display_parts),
        }
        if end_d != start_d:
            row["end"] = end_d.isoformat()
        if ddl_day is not None:
            row["deadline"] = ddl_day.isoformat()
        if reminder_plans and item.event_id in reminder_plans:
            row["reminder_plan"] = dict(reminder_plans[item.event_id])
        all_rows.append(row)

    all_rows.sort(
        key=lambda r: (
            r["date"],
            r["time"] or "99:99",
            r["title"],
            r["event_id"],
            r.get("occurrence_id") or "",
        )
    )
    shown_rows = all_rows[:30]
    total = len(all_rows)
    truncated = total > 30

    if not all_rows:
        reply_text = "部分重复系列未完全展开，暂无可展示日程。" if incomplete else "当前查询条件下没有匹配结果。"
    else:
        summary_parts = [f"{day_iso} 查到 {total} 项"]
        if truncated:
            summary_parts[0] = f"{day_iso} 查到 {total} 项（列出前 {len(shown_rows)} 项）"
        if busy_minutes:
            summary_parts.append(f"忙碌 {_format_duration_zh(busy_minutes)}")
        if conflict_count:
            summary_parts.append(f"{conflict_count} 处冲突")
        if incomplete:
            summary_parts.append("重复系列展开不完整")
        lines = [" · ".join(summary_parts)]
        for idx, row in enumerate(shown_rows, 1):
            span_txt = f"{row['date']} 至 {row['end']}" if row.get("end") else row["date"]
            t_txt = row["_display_times"] or row.get("time") or ""
            ddl_txt = f" · 截止 {row['deadline']}" if row.get("deadline") and row["deadline"] != row.get("end", row["date"]) else ""
            done_txt = " [已完成]" if row["done"] else ""
            lines.append(" · ".join(p for p in (f"{idx}. {row['title']}", span_txt, t_txt) if p) + ddl_txt + done_txt)
        reply_text = _fit_utf8_lines(lines, max_bytes)

    return {
        "date": day_iso,
        "zone": zone,
        "private": False,
        "ddl_only": bool(ddl_only),
        "events": shown_rows,
        "total": total,
        "truncated": truncated,
        "incomplete": incomplete,
        "issues": list(calc_res.issues),
        "warnings": list(warnings),
        "busy_minutes": busy_minutes,
        "conflict_count": conflict_count,
        "reply_text": reply_text,
    }


def build_remote_today_receipt(
    query_result: dict[str, Any],
    *,
    schema_version: int = 2,
) -> tuple[dict[str, Any], str]:
    """Serialize `build_remote_today_result` into strict `businessReceipt` (v1 or v2)."""
    if query_result.get("private"):
        raw_total = query_result.get("total")
        safe_total = raw_total if type(raw_total) is int and raw_total >= 0 else 0
        is_inc = bool(query_result.get("incomplete"))
        if safe_total > 0:
            safe_reply = (
                f"共 {safe_total} 项（部分重复系列未完全展开），打开桌面月历查看。"
                if is_inc
                else f"共 {safe_total} 项，打开桌面月历查看。"
            )
        elif is_inc:
            safe_reply = "部分重复系列未完全展开，请打开桌面月历查看。"
        else:
            safe_reply = "当前查询条件下没有匹配结果。"
        return {
            "schema_version": 2 if schema_version == 2 else 1,
            "result_type": "message",
            "summary": "日程查询完成",
            "events": [],
            "available_actions": [],
        }, safe_reply

    reply_text = str(query_result.get("reply_text") or "当前查询条件下没有匹配结果。")
    if query_result.get("incomplete"):
        return {
            "schema_version": 2 if schema_version == 2 else 1,
            "result_type": "message",
            "summary": "日程查询完成",
            "events": [],
            "available_actions": [],
        }, reply_text

    events_out: list[dict[str, Any]] = []
    for idx, row in enumerate((query_result.get("events") or ())[:30], 1):
        ev: dict[str, Any] = {
            "index": idx,
            "title": _collapse_clip(row.get("title"), 200, fallback="未命名事项"),
            "date": str(row["date"]),
            "done": bool(row.get("done", False)),
            "event_type": row["event_type"] if row.get("event_type") in _VALID_EVENT_TYPES else "general",
        }
        if row.get("end") and _ISO_DATE_RE.fullmatch(str(row["end"])):
            ev["end"] = str(row["end"])
        if row.get("time") and _HHMM_RE.fullmatch(str(row["time"])):
            ev["time"] = str(row["time"])
        if row.get("deadline") and _ISO_DATE_RE.fullmatch(str(row["deadline"])):
            ev["deadline"] = str(row["deadline"])
        if schema_version == 2 and isinstance(row.get("reminder_plan"), dict):
            ev["reminder_plan"] = dict(row["reminder_plan"])
        events_out.append(ev)

    total = int(query_result.get("total") or len(events_out))
    if not events_out:
        summary = "当前查询条件下没有匹配结果。"
    elif query_result.get("truncated"):
        summary = f"查到 {total} 项，列出前 {len(events_out)} 项。"
    else:
        summary = f"查到 {total} 项。"

    receipt: dict[str, Any] = {
        "schema_version": 2 if schema_version == 2 else 1,
        "result_type": "query",
        "summary": summary,
        "events": events_out,
        "available_actions": [],
    }
    return receipt, reply_text
