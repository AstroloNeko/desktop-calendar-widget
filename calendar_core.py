from __future__ import annotations

import json
import os
import re
import uuid
from dataclasses import asdict, dataclass, field, fields
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Collection, Optional

from holiday_data import is_workday as system_is_workday
from desktop_preferences import (
    DEFAULT_APPEARANCE_MODE,
    DEFAULT_THEME_NAME,
    LEGACY_COMPACT_DENSITY,
    normalize_appearance_mode,
    normalize_compact_density,
    normalize_stored_theme_name,
)
from habit_schedule import habit_scheduled_on, normalize_schedule, rule_on, preserve_schedule_history
from copy import deepcopy
from data_compat import DATA_SCHEMA_VERSION, DataCompatibilityError
from version import __version__


class MutationUncertainError(OSError):
    """A failed save may have replaced the file; further writes must be blocked."""


APP_NAME = "桌面月历"
APP_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.getenv("APPDATA", str(Path.home()))) / "DesktopCalendar"
DATA_FILE = DATA_DIR / "calendar_data.json"

COLORS = {
    "海盐蓝": "#6687F2",
    "薄荷绿": "#52B788",
    "日光黄": "#E5A927",
    "暖橙色": "#EB7C4D",
    "珊瑚红": "#E65D67",
    "鸢尾紫": "#8B70D6",
}
EVENT_TYPES = ("general", "urgent", "ddl")
EVENT_TYPE_LABELS = {
    "general": "一般",
    "urgent": "紧急",
    "ddl": "DDL",
}
EVENT_TYPE_OPTIONS = tuple((value, EVENT_TYPE_LABELS[value]) for value in EVENT_TYPES)
EVENT_TYPE_RANK = {"ddl": 0, "urgent": 1, "general": 2}
LEGACY_EVENT_TYPE_MAP = {
    "low": "general",
    "normal": "general",
    "general": "general",
    "urgent": "urgent",
    "ddl": "ddl",
    "低": "general",
    "低优先级": "general",
    "普通": "general",
    "一般": "general",
    "普通优先级": "general",
    "一般优先级": "general",
    "高": "urgent",
    "高优先级": "urgent",
    "紧急": "urgent",
    "紧急优先级": "urgent",
    "DDL": "ddl",
    "deadline": "ddl",
    "截止": "ddl",
}
DATE_STATUSES = ("normal", "leave", "holiday")
DATE_STATUS_LABELS = {
    "normal": "正常",
    "leave": "请假",
    "holiday": "放假",
}
REMINDERS = {
    "不提醒": None,
    "准时": 0,
    "提前 10 分钟": 10,
    "提前 30 分钟": 30,
    "提前 1 小时": 60,
    "提前 1 天": 1440,
    "提前 3 天": 4320,
    "提前 1 周": 10080,
}
WEEKDAYS = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
ROUTINE_KINDS = ("habit", "todo")
EVENT_COLOR_MODES = ("inherit", "override")


def normalize_event_type(value: object) -> str:
    if isinstance(value, str):
        cleaned = value.strip()
        if cleaned in EVENT_TYPES:
            return cleaned
        return LEGACY_EVENT_TYPE_MAP.get(cleaned, "general")
    return "general"


def normalize_date_status(value: object) -> str:
    return value if isinstance(value, str) and value in DATE_STATUSES else "normal"


def normalize_reminder_time(value: object) -> Optional[str]:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.strptime(value.strip(), "%H:%M").time()
    except ValueError:
        return None
    return parsed.strftime("%H:%M")


def normalize_event_color_mode(value: object, category_id: Optional[str]) -> str:
    if category_id is None:
        return "override"
    return value if isinstance(value, str) and value in EVENT_COLOR_MODES else "override"


def normalize_category_id(value: object) -> Optional[str]:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    return cleaned or None


@dataclass
class EventCategory:
    id: str
    name: str
    color: str = "#6687F2"
    sort_order: int = 0
    created_at: str = ""

    def __post_init__(self) -> None:
        self.id = str(self.id).strip()
        self.name = str(self.name).strip()
        if not self.id or not self.name:
            raise ValueError("category id and name are required")
        if not isinstance(self.color, str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", self.color):
            self.color = COLORS["海盐蓝"]
        try:
            self.sort_order = int(self.sort_order)
        except (TypeError, ValueError):
            self.sort_order = 0
        if not self.created_at:
            self.created_at = datetime.now().isoformat(timespec="seconds")

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "EventCategory":
        if not isinstance(raw, dict):
            raise TypeError("category payload must be an object")
        allowed = {item.name for item in fields(cls)}
        data = {key: value for key, value in raw.items() if key in allowed}
        return cls(**data)


@dataclass
class Event:
    id: str
    title: str
    due: str
    color: str = "#6687F2"
    event_type: str = "general"
    reminder: Optional[int] = 60
    notes: str = ""
    done: bool = False
    created_at: str = ""
    snooze_until: Optional[str] = None
    has_time: bool = True
    duration_days: int = 1
    skip_non_working_days: bool = False
    end_as_ddl: bool = False
    category_id: Optional[str] = None
    color_mode: str = "override"

    def __post_init__(self) -> None:
        if not self.created_at:
            self.created_at = datetime.now().isoformat(timespec="seconds")
        self.event_type = normalize_event_type(self.event_type)
        self.category_id = normalize_category_id(self.category_id)
        self.color_mode = normalize_event_color_mode(self.color_mode, self.category_id)
        if not isinstance(self.color, str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", self.color):
            self.color = COLORS["海盐蓝"]
        self.has_time = bool(self.has_time)
        try:
            self.duration_days = max(1, min(365, int(self.duration_days)))
        except (TypeError, ValueError):
            self.duration_days = 1
        self.skip_non_working_days = self.skip_non_working_days is True
        self.end_as_ddl = self.end_as_ddl is True and self.duration_days > 1 and self.event_type != "ddl"
        if not self.has_time:
            self.reminder = None

    @property
    def due_at(self) -> datetime:
        return datetime.fromisoformat(self.due)

    @property
    def due_date(self) -> date:
        return self.due_at.date()

    @property
    def end_date(self) -> date:
        return self.end_date_for(system_is_workday)

    def occurrence_dates(
        self,
        workday_predicate: Callable[[date], bool] = system_is_workday,
    ) -> tuple[date, ...]:
        if not self.skip_non_working_days:
            return tuple(self.due_date + timedelta(days=offset) for offset in range(self.duration_days))
        result: list[date] = []
        current = self.due_date
        while len(result) < self.duration_days:
            if workday_predicate(current):
                result.append(current)
            current += timedelta(days=1)
        return tuple(result)

    def end_date_for(self, workday_predicate: Callable[[date], bool] = system_is_workday) -> date:
        return self.occurrence_dates(workday_predicate)[-1]

    @property
    def ends_at(self) -> datetime:
        return self.ends_at_for(system_is_workday)

    def ends_at_for(self, workday_predicate: Callable[[date], bool] = system_is_workday) -> datetime:
        return datetime.combine(self.end_date_for(workday_predicate), self.due_at.time())

    def covers(self, day: date, workday_predicate: Callable[[date], bool] = system_is_workday) -> bool:
        offset = (day - self.due_date).days
        if offset < 0 or not self.skip_non_working_days:
            return 0 <= offset < self.duration_days
        return day in self.occurrence_dates(workday_predicate)

    def day_number(self, day: date, workday_predicate: Callable[[date], bool] = system_is_workday) -> int:
        try:
            return self.occurrence_dates(workday_predicate).index(day) + 1
        except ValueError:
            return 0

    @property
    def is_overdue(self) -> bool:
        return not self.done and self.ends_at < datetime.now()

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Event":
        allowed = {item.name for item in fields(cls)}
        data = {key: value for key, value in raw.items() if key in allowed}
        raw_type = raw.get("event_type")
        if raw_type is None:
            raw_type = raw.get("type")
        if raw_type is None:
            raw_type = raw.get("priority")
        if raw.get("is_ddl") is True:
            raw_type = "ddl"
        data["event_type"] = normalize_event_type(raw_type)
        data["category_id"] = normalize_category_id(raw.get("category_id"))
        data["color_mode"] = normalize_event_color_mode(raw.get("color_mode"), data["category_id"])
        if not isinstance(data.get("id"), str) or not data["id"]:
            raise ValueError("invalid event id")
        if not isinstance(data.get("title"), str) or not data["title"].strip():
            raise ValueError("invalid event title")
        if not isinstance(data.get("due"), str):
            raise ValueError("invalid due time")
        datetime.fromisoformat(data["due"])
        if data.get("reminder") is not None:
            reminder = data.get("reminder")
            if not isinstance(reminder, int) or reminder < 0:
                data["reminder"] = 60
        if not isinstance(data.get("notes", ""), str):
            data["notes"] = str(data.get("notes", ""))
        data["done"] = bool(data.get("done", False))
        data["has_time"] = bool(data.get("has_time", True))
        data["skip_non_working_days"] = data.get("skip_non_working_days", False) is True
        data["end_as_ddl"] = data.get("end_as_ddl", False) is True
        snooze = data.get("snooze_until")
        if snooze:
            try:
                datetime.fromisoformat(snooze)
            except (TypeError, ValueError):
                data["snooze_until"] = None
        return cls(**data)


@dataclass
class RoutineItem:
    id: str
    title: str
    kind: str = "habit"
    color: str = "#52B788"
    created_on: str = ""
    completed_on: Optional[str] = None
    habit_done: list[str] = field(default_factory=list)
    enabled: bool = True
    reminder_enabled: bool = False
    reminder_time: Optional[str] = None
    frequency: str = "daily"
    interval: int = 1
    weekdays: list[int] = field(default_factory=list)
    month_day: Optional[int] = None
    year_month: Optional[int] = None
    start_on: Optional[str] = None
    end_on: Optional[str] = None
    # Direct/legacy constructors retain the historic workday-only behavior.
    # The new editor explicitly chooses False for a new everyday habit.
    workdays_only: bool = True
    schedule_history: list[dict] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.created_on:
            self.created_on = date.today().isoformat()
        date.fromisoformat(self.created_on)
        if self.kind not in ROUTINE_KINDS:
            self.kind = "habit"
        if not isinstance(self.color, str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", self.color):
            self.color = COLORS["薄荷绿"]
        normalized: list[str] = []
        for value in self.habit_done:
            if not isinstance(value, str):
                continue
            try:
                date.fromisoformat(value)
            except ValueError:
                continue
            if value not in normalized:
                normalized.append(value)
        self.habit_done = sorted(normalized)
        if self.completed_on:
            try:
                date.fromisoformat(self.completed_on)
            except (TypeError, ValueError):
                self.completed_on = None
        self.enabled = bool(self.enabled)
        self.reminder_enabled = self.reminder_enabled is True
        self.reminder_time = normalize_reminder_time(self.reminder_time)
        if self.reminder_time is None:
            self.reminder_enabled = False
        normalize_schedule(self)
        if not isinstance(self.schedule_history, list):
            raise ValueError('invalid habit schedule history')
        from habit_schedule import SCHEDULE_FIELDS, validate_schedule_input
        boundaries = []
        for entry in self.schedule_history:
            boundary = date.fromisoformat(entry['until']).isoformat()
            rule = validate_schedule_input(**entry['rule'])
            if set(entry['rule']) != set(SCHEDULE_FIELDS):
                raise ValueError('invalid historic rule')
            entry['rule'] = rule
            boundaries.append(boundary)
        if boundaries != sorted(set(boundaries)):
            raise ValueError('invalid historic rule boundaries')

    @property
    def created_date(self) -> date:
        return date.fromisoformat(self.created_on)

    def is_done_on(self, day: date) -> bool:
        if self.kind == "habit":
            return day.isoformat() in self.habit_done
        return self.completed_on == day.isoformat()

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "RoutineItem":
        allowed = {item.name for item in fields(cls)}
        data = {key: value for key, value in raw.items() if key in allowed}
        if not isinstance(data.get("id"), str) or not data["id"]:
            raise ValueError("invalid routine id")
        if not isinstance(data.get("title"), str) or not data["title"].strip():
            raise ValueError("invalid routine title")
        if not isinstance(data.get("habit_done", []), list):
            data["habit_done"] = []
        if "workdays_only" not in raw:
            data["workdays_only"] = "frequency" not in raw
        return cls(**data)


@dataclass(frozen=True)
class DDLListGroups:
    overdue: tuple[Event, ...] = ()
    due_soon: tuple[Event, ...] = ()
    future: tuple[Event, ...] = ()
    completed: tuple[Event, ...] = ()

    @property
    def total(self) -> int:
        return len(self.overdue) + len(self.due_soon) + len(self.future) + len(self.completed)


DEFAULT_SETTINGS = {
    "theme": DEFAULT_THEME_NAME,
    "appearance_mode": DEFAULT_APPEARANCE_MODE,
    "compact_density": LEGACY_COMPACT_DENSITY,
    "window_mode": "desktop",
    "view_mode": "compact",
    "compact_geometry": None,
    "global_geometry": None,
    "agenda_open": True,
    "opacity": 1.0,
    "x": None,
    "y": None,
    "default_reminder": 60,
    "show_holidays": True,
    "routine_reminder_enabled": True,
    "routine_reminder_time": "09:00",
}


class Store:
    @property
    def supported_schema(self):
        return DATA_SCHEMA_VERSION

    @property
    def application_version(self):
        return __version__

    def __init__(self, data_file: Path, *, repository_factory=None) -> None:
        self.data_file = Path(data_file)
        self.events: list[Event] = []
        self.categories: list[EventCategory] = []
        self.routines: list[RoutineItem] = []
        self.date_states: dict[str, str] = {}
        self.settings = dict(DEFAULT_SETTINGS)
        self.notified: set[str] = set()
        self.load_error: Optional[str] = None
        if repository_factory is None:
            from desktop_calendar.storage.sqlite_calendar_repository import SqliteCalendarRepository
            repository_factory = SqliteCalendarRepository
        self.repository = repository_factory(self)
        self.load()

    def load(self) -> None:
        self.load_error = None
        try:
            raw = self.repository.read_document()
            categories: list[EventCategory] = []
            seen_category_ids: set[str] = set()
            category_payload = raw.get("categories", [])
            if not isinstance(category_payload, list):
                category_payload = []
            for item in category_payload:
                try:
                    category = EventCategory.from_dict(item)
                except (TypeError, ValueError, KeyError):
                    continue
                if category.id in seen_category_ids:
                    continue
                seen_category_ids.add(category.id)
                categories.append(category)
            self.categories = categories
            loaded: list[Event] = []
            for item in raw.get("events", []):
                try:
                    loaded.append(Event.from_dict(item))
                except (TypeError, ValueError, KeyError):
                    continue
            self.events = loaded
            valid_categories = {category.id: category for category in self.categories}
            for event in self.events:
                category = valid_categories.get(event.category_id or "")
                if category is None:
                    event.category_id = None
                    event.color_mode = "override"
                elif event.color_mode == "inherit":
                    # Keep the legacy color field as a persisted fallback so
                    # every older renderer and exported backup remains stable.
                    event.color = category.color
            routines: list[RoutineItem] = []
            for item in raw.get("routines", []):
                try:
                    routines.append(RoutineItem.from_dict(item))
                except (TypeError, ValueError, KeyError):
                    if isinstance(item, dict) and 'schedule_history' in item:
                        raise DataCompatibilityError('习惯历史规则无效，已拒绝加载和覆盖，请保留原文件。')
                    continue
            self.routines = routines
            date_states = raw.get("date_states", {})
            if isinstance(date_states, dict):
                for day_key, status in date_states.items():
                    if not isinstance(day_key, str):
                        continue
                    try:
                        date.fromisoformat(day_key)
                    except ValueError:
                        continue
                    normalized_status = normalize_date_status(status)
                    if normalized_status != "normal":
                        self.date_states[day_key] = normalized_status
            settings = raw.get("settings", {})
            if isinstance(settings, dict):
                self.settings.update(settings)
            self.settings["theme"] = normalize_stored_theme_name(self.settings.get("theme"))
            self.settings["appearance_mode"] = normalize_appearance_mode(self.settings.get("appearance_mode"))
            self.settings["compact_density"] = normalize_compact_density(self.settings.get("compact_density"))
            # Migrate the first prototype's settings without changing the data.
            if "topmost" in settings and "window_mode" not in settings:
                # The redesigned gadget intentionally defaults to the desktop layer,
                # even when the old oversized window happened to be pinned.
                self.settings["window_mode"] = "desktop"
            if "compact" in settings and "agenda_open" not in settings:
                self.settings["agenda_open"] = not bool(settings.get("compact"))
            self.notified = {item for item in raw.get("notified", []) if isinstance(item, str)}
        except FileNotFoundError:
            return
        except OSError as exc:
            self.load_error = f"无法访问日历数据文件，请检查数据目录权限：{exc}"
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            self.load_error = str(exc)

    def save(self) -> None:
        """Legacy preferences/reminder/backup bridge; business commits use apply_changes."""
        self.repository.write_current()

    def save_preferences(self, updates: dict[str, Any]) -> bool:
        """Persist only the changed UI/window preferences without full-collection diffing."""
        return bool(self.repository.write_preferences(updates).changed)

    def prepare_event(self, event: Event) -> Event:
        """Validate a detached candidate without changing canonical tasks or writing data."""
        candidate = Event.from_dict(asdict(event))
        category = self.category_by_id(candidate.category_id)
        if category is None:
            candidate.category_id = None
            candidate.color_mode = "override"
        elif candidate.color_mode == "inherit":
            candidate.color = category.color
        self.event_dates(candidate)  # Validate the entire span before accepting a command.
        return candidate

    def persist_event_state(
        self,
        event_id: str,
        event: Optional[Event],
        *,
        index: Optional[int],
        notification_keys: Collection[str],
        operation_id=None,
        reminder_rules=None,
    ) -> None:
        """Replace one task using the same transaction as grouped commands."""
        options = {"reminder_rules": reminder_rules} if reminder_rules else {}
        self.persist_event_states([(event_id, event, index, notification_keys)], operation_id=operation_id, **options)

    def persist_event_states(self, states: Collection[tuple[str, Optional[Event], Optional[int], Collection[str]]], *,
                             operation_id=None, reminder_rules=None) -> None:
        """Publish an entire prevalidated event command with exactly one save."""
        states = list(states)
        if not states:
            return
        ids = [identifier for identifier, _event, _index, _keys in states]
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate event ids in transaction")
        for identifier, event, _index, _keys in states:
            if event is not None and event.id != identifier:
                raise ValueError("event id cannot change")
        affected = set(ids)
        replacement = [item for item in self.events if item.id not in affected]
        insertions = [(index if index is not None else len(self.events), event)
                      for _id, event, index, _keys in states if event is not None]
        for index, event in sorted(insertions, key=lambda pair: pair[0]):
            replacement.insert(min(max(0, index), len(replacement)), event)
        prefixes = tuple(identifier + ":" for identifier in ids)
        notifications = {key for key in self.notified if not key.startswith(prefixes)}
        notifications.update(key for _id, _event, _index, keys in states for key in keys)
        if reminder_rules:
            if set(reminder_rules) - affected:
                raise ValueError("reminder rules must belong to the event command")
            from desktop_calendar.reminders.reminder_rules import CONFIG_KEY
            config = deepcopy(self.settings.get(CONFIG_KEY, {}))
            if (not isinstance(config, dict) or type(config.get("version", 1)) is not int
                    or config.get("version", 1) != 1):
                raise ValueError("提醒设置版本不兼容。")
            rules = config.get("events", {})
            if not isinstance(rules, dict):
                raise ValueError("单事项提醒规则无效。")
            for identifier, rule in reminder_rules.items():
                if rule is None:
                    rules.pop(identifier, None)
                else:
                    rules[identifier] = deepcopy(rule)
            config["events"] = rules
            self._commit_fields(events=replacement, notified=notifications, operation_id=operation_id,
                                preference_updates={CONFIG_KEY: config})
        else:
            self._commit_fields(events=replacement, notified=notifications, operation_id=operation_id)

    def duration_for_range(self, start: date, end: date, *, skip_non_working_days: bool = False) -> int:
        """Convert a resize endpoint into the same effective-day count used by Event."""
        if end < start:
            raise ValueError("end date must not precede start date")
        duration = 0
        current = start
        while current <= end:
            if not skip_non_working_days or self.is_workday(current):
                duration += 1
            if duration > 365:
                raise ValueError("duration must be between 1 and 365 effective days")
            if current == end:
                break
            current += timedelta(days=1)
        if duration == 0:
            raise ValueError("date range contains no effective days")
        return duration

    def upsert(self, event: Event) -> None:
        category = self.category_by_id(event.category_id)
        if category is None:
            event.category_id = None
            event.color_mode = "override"
        elif event.color_mode == "inherit":
            event.color = category.color
        previous = next((item for item in self.events if item.id == event.id), None)
        index = self.events.index(previous) if previous is not None else None
        keys = {key for key in self.notified if key.startswith(event.id + ":")}
        if (
            previous is None
            or previous.due != event.due
            or previous.reminder != event.reminder
            or previous.has_time != event.has_time
            or previous.duration_days != event.duration_days
            or previous.skip_non_working_days != event.skip_non_working_days
            or previous.end_as_ddl != event.end_as_ddl
        ):
            keys.clear()
        self.persist_event_state(event.id, event, index=index, notification_keys=keys)

    def sorted_categories(self) -> list[EventCategory]:
        return sorted(self.categories, key=lambda item: (item.sort_order, item.created_at, item.id))

    def category_by_id(self, category_id: Optional[str]) -> Optional[EventCategory]:
        if category_id is None:
            return None
        return next((item for item in self.categories if item.id == category_id), None)

    def create_category(self, name: str, color: str, *, sort_order: Optional[int] = None) -> EventCategory:
        cleaned_name = str(name).strip()
        if not cleaned_name:
            raise ValueError("category name is required")
        if sort_order is None:
            sort_order = max((item.sort_order for item in self.categories), default=-1) + 1
        category = EventCategory(
            id=str(uuid.uuid4()),
            name=cleaned_name,
            color=color,
            sort_order=sort_order,
        )
        self.upsert_category(category)
        return category

    def upsert_category(self, category: EventCategory, *, operation_id=None) -> None:
        category = deepcopy(category)
        if not category.name.strip():
            raise ValueError("category name is required")
        if any(c.id != category.id and c.name.casefold() == category.name.casefold() for c in self.categories):
            raise ValueError("已经存在同名分类。")
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", category.color):
            raise ValueError("分类颜色无效。")
        categories = [category if c.id == category.id else c for c in self.categories]
        if self.category_by_id(category.id) is None:
            categories.append(category)
        events = [deepcopy(e) if e.category_id == category.id else e for e in self.events]
        for event in events:
            if event.category_id == category.id and event.color_mode == "inherit":
                event.color = category.color
        originals = self.events
        self._commit_fields(operation_id=operation_id, categories=categories, events=events)
        self._publish_event_references(originals)

    def delete_category(self, category_id: str, *, operation_id=None) -> None:
        category = self.category_by_id(category_id)
        if category is None:
            return
        events = [deepcopy(e) if e.category_id == category_id else e for e in self.events]
        for event in events:
            if event.category_id != category_id:
                continue
            event.color = self.effective_event_color(event)
            event.category_id = None
            event.color_mode = "override"
        originals = self.events
        self._commit_fields(operation_id=operation_id, categories=[item for item in self.categories if item.id != category_id], events=events)
        self._publish_event_references(originals)

    def _publish_event_references(self, originals) -> None:
        # Legacy GUI rows may retain Event references. Publish only AFTER save.
        for old, candidate in zip(originals, self.events):
            if old is not candidate:
                old.__dict__.update(candidate.__dict__)
        self.events = originals

    def _commit_fields(self, *, operation_id=None, preference_updates=None, **candidates) -> bool:
        """Keep domain edits, related preferences and the operation ID in one commit."""
        options = {"preference_updates": preference_updates} if preference_updates else {}
        if operation_id:
            options["operation_id"] = operation_id
        return self.repository.apply_changes(candidates, **options).changed

    def effective_event_color(self, event: Event) -> str:
        if event.color_mode == "inherit":
            category = self.category_by_id(event.category_id)
            if category is not None:
                return category.color
        return event.color if re.fullmatch(r"#[0-9A-Fa-f]{6}", event.color) else COLORS["海盐蓝"]

    def event_matches_category_filter(
        self,
        event: Event,
        category_ids: Optional[Collection[str]],
        *,
        include_uncategorized: bool = True,
    ) -> bool:
        if event.category_id is None:
            return include_uncategorized
        return category_ids is None or event.category_id in category_ids

    def delete(self, event_id: str) -> None:
        self.persist_event_state(event_id, None, index=None, notification_keys=())

    def event_by_id(self, event_id: str) -> Optional[Event]:
        """Resolve the canonical task used by Timeline, dialogs, and editors."""
        return next((item for item in self.events if item.id == event_id), None)

    def clear_notifications(self, event_id: str) -> None:
        prefix = event_id + ":"
        self.notified = {key for key in self.notified if not key.startswith(prefix)}

    def events_on(self, day: date, include_done: bool = True) -> list[Event]:
        events = [item for item in self.events if self.event_covers(item, day) and (include_done or not item.done)]
        return sorted(events, key=lambda item: (item.done, EVENT_TYPE_RANK[item.event_type]))

    def month_grid_events(self, first: date, last: date) -> tuple[dict[date, list[Event]], set[date]]:
        """Build one render's event buckets in events_on order and its active deadline markers."""
        by_day: dict[date, list[Event]] = {}
        deadlines: set[date] = set()
        for event in sorted(self.events, key=lambda item: (item.done, EVENT_TYPE_RANK[item.event_type])):
            start = event.due_date
            if start > last or (not event.skip_non_working_days and (first - start).days >= event.duration_days):
                continue
            days = self.event_dates(event)
            for day in days:
                if first <= day <= last:
                    by_day.setdefault(day, []).append(event)
            if not event.done and self.event_has_deadline(event) and first <= days[-1] <= last:
                deadlines.add(days[-1])
        return by_day, deadlines

    def upcoming(self, days: int = 7, include_overdue: bool = True) -> list[Event]:
        now = datetime.now()
        end = now + timedelta(days=days)
        return sorted(
            (
                item
                for item in self.events
                if not item.done and self.event_starts_at(item) <= end and (include_overdue or self.event_ends_at(item) >= now)
            ),
            key=lambda item: self.event_starts_at(item),
        )

    def create_quick(
        self,
        title: str,
        day: date,
        *,
        color: Optional[str] = None,
        event_type: str = "general",
        category_id: str = "",
        color_mode: Optional[str] = None,
    ) -> Event:
        event = self.make_quick_event(
            title,
            day,
            color=color,
            event_type=event_type,
            category_id=category_id,
            color_mode=color_mode,
            context=self,
        )
        self.upsert(event)
        return event

    @staticmethod
    def make_quick_event(
        title: str,
        day: date,
        *,
        color: Optional[str] = None,
        event_type: str = "general",
        category_id: str = "",
        color_mode: Optional[str] = None,
        context=None,
    ) -> Event:
        """Shared quick-add defaults, independent from saving and command history."""
        from event_input import build_event_candidate
        values = dict(title=title.strip(), date=day.isoformat(), event_type=event_type)
        if category_id:
            values["category_id"] = category_id
        if color_mode is not None:
            values["color_mode"] = color_mode
        elif category_id and color is None:
            values["color_mode"] = "inherit"
        if color is not None:
            values["color"] = color
        elif values.get("color_mode") != "inherit":
            values["color"] = COLORS["海盐蓝"]
        return build_event_candidate(values, identifier=str(uuid.uuid4()), context=context)

    def upsert_routine(self, item: RoutineItem) -> None:
        item = self.prepare_routine(item)
        self.persist_routine(item)

    def prepare_routine(self, item: RoutineItem) -> RoutineItem:
        candidate = deepcopy(item)
        previous = next((r for r in self.routines if r.id == item.id), None)
        if previous:
            preserve_schedule_history(previous, candidate)
        return candidate

    def persist_routine(self, item: RoutineItem, *, operation_id=None) -> None:
        item = deepcopy(item)
        routines, notified = list(self.routines), set(self.notified)
        previous = next((existing for existing in self.routines if existing.id == item.id), None)
        if previous is None:
            routines.append(item)
        else:
            routines[routines.index(previous)] = item
        if previous is not None and (
            previous.reminder_enabled != item.reminder_enabled
            or previous.reminder_time != item.reminder_time
            or previous.enabled != item.enabled
            or previous.kind != item.kind
            or previous.created_on != item.created_on
        ):
            notified = {key for key in notified if not key.startswith(f"routine:{item.id}:")}
        self._commit_fields(operation_id=operation_id, routines=routines, notified=notified)

    def delete_routine(self, item_id: str, *, operation_id=None) -> None:
        if not any(item.id == item_id for item in self.routines):
            return
        self._commit_fields(operation_id=operation_id, routines=[item for item in self.routines if item.id != item_id],
                            notified={key for key in self.notified if not key.startswith(f"routine:{item_id}:")})

    def clear_routine_notifications(self, item_id: str) -> None:
        prefix = f"routine:{item_id}:"
        self.notified = {key for key in self.notified if not key.startswith(prefix)}

    def routines_on(self, day: date) -> list[RoutineItem]:
        visible: list[RoutineItem] = []
        for item in self.routines:
            if not self.routine_planned_on(item, day):
                continue
            visible.append(item)
        return sorted(visible, key=lambda item: (item.is_done_on(day), item.kind == "todo", item.created_on, item.title))

    def routine_planned_on(self, item: RoutineItem, day: date) -> bool:
        if not item.enabled:
            return False
        if item.kind == "todo":
            return (day >= item.created_date and self.is_workday(day)
                    and (not item.completed_on or day <= date.fromisoformat(item.completed_on)))
        rule = rule_on(item, day)
        return (habit_scheduled_on(rule, day)
                and (not rule.workdays_only or self.is_workday(day)))

    def routine_progress(self, item: RoutineItem, start: date, end: date) -> tuple[int, int]:
        """(planned, completed) for an explicit period; non-plan days never count."""
        planned = completed = 0
        for offset in range(max(0, (end - start).days + 1)):
            day = start + timedelta(days=offset)
            if self.routine_planned_on(item, day):
                planned += 1
                completed += int(item.is_done_on(day))
        return planned, completed

    def agenda_items_on(self, day: date) -> list[Event | RoutineItem]:
        routines = self.routines_on(day)
        items: list[Event | RoutineItem] = [*self.events_on(day), *routines]

        def sort_key(item: Event | RoutineItem) -> tuple[bool, int]:
            if isinstance(item, Event):
                return item.done, EVENT_TYPE_RANK[item.event_type]
            return item.is_done_on(day), EVENT_TYPE_RANK["general"]

        return sorted(items, key=sort_key)

    def date_status(self, day: date) -> str:
        return self.date_states.get(day.isoformat(), "normal")

    def set_date_status(self, day: date, status: object) -> None:
        self.set_date_status_range(day, day, status)

    def set_date_status_range(self, start: date, end: date, status: object) -> bool:
        states = self.prepare_date_status_range(start, end, status)
        if states == self.date_states:
            return False
        prefixes = tuple(e.id + ':' for e in self.events if e.skip_non_working_days)
        return self._commit_fields(date_states=states,
            notified={key for key in self.notified if not key.startswith(prefixes)})

    def prepare_date_status_range(self, start: date, end: date, status: object) -> dict:
        if type(start) is not date or type(end) is not date or end < start:
            raise ValueError("日期范围无效。")
        if status not in DATE_STATUSES:
            raise ValueError("日期状态无效。")
        states = dict(self.date_states)
        for offset in range((end - start).days + 1):
            key = (start + timedelta(days=offset)).isoformat()
            if status == "normal":
                states.pop(key, None)
            else:
                states[key] = status
        return states

    def is_workday(self, day: date) -> bool:
        if self.date_status(day) in ("leave", "holiday"):
            return False
        return system_is_workday(day)

    def event_dates(self, event: Event) -> tuple[date, ...]:
        return event.occurrence_dates(self.is_workday)

    def event_covers(self, event: Event, day: date) -> bool:
        return event.covers(day, self.is_workday)

    def event_start_date(self, event: Event) -> date:
        return self.event_dates(event)[0]

    def event_starts_at(self, event: Event) -> datetime:
        return datetime.combine(self.event_start_date(event), event.due_at.time())

    def event_end_date(self, event: Event) -> date:
        return event.end_date_for(self.is_workday)

    def event_ends_at(self, event: Event) -> datetime:
        return event.ends_at_for(self.is_workday)

    def event_day_number(self, event: Event, day: date) -> int:
        return event.day_number(day, self.is_workday)

    def is_event_overdue(self, event: Event, now: Optional[datetime] = None) -> bool:
        return not event.done and self.event_ends_at(event) < (now or datetime.now())

    @staticmethod
    def event_has_deadline(event: Event) -> bool:
        return event.event_type == "ddl" or event.end_as_ddl

    def has_ddl_on(self, day: date) -> bool:
        return any(
            not item.done and self.event_has_deadline(item) and self.event_end_date(item) == day
            for item in self.events
        )

    def ddl_events(self, now: Optional[datetime] = None) -> list[Event]:
        reference = now or datetime.now()
        ddl_items = [item for item in self.events if not item.done and self.event_has_deadline(item)]
        return sorted(
            ddl_items,
            key=lambda item: (
                not self.is_event_overdue(item, reference),
                self.event_ends_at(item),
            ),
        )

    def grouped_ddl_events(
        self,
        now: Optional[datetime] = None,
        pinned_hours: int = 24,
    ) -> tuple[list[Event], list[Event]]:
        reference = now or datetime.now()
        pinned_deadline = reference + timedelta(hours=max(0, pinned_hours))
        pinned: list[Event] = []
        regular: list[Event] = []
        for item in self.ddl_events(reference):
            if self.event_ends_at(item) <= pinned_deadline:
                pinned.append(item)
            else:
                regular.append(item)
        return pinned, regular

    def complete_ddl_groups(
        self,
        now: Optional[datetime] = None,
        pinned_hours: int = 24,
    ) -> DDLListGroups:
        """Return every logical DDL once, without changing main-window grouping."""
        reference = now or datetime.now()
        pinned_deadline = reference + timedelta(hours=max(0, pinned_hours))
        unique: list[Event] = []
        seen_ids: set[str] = set()
        for item in self.events:
            if item.id in seen_ids or not self.event_has_deadline(item):
                continue
            seen_ids.add(item.id)
            unique.append(item)

        overdue: list[Event] = []
        due_soon: list[Event] = []
        future: list[Event] = []
        completed: list[Event] = []
        for item in unique:
            deadline = self.event_ends_at(item)
            if item.done:
                completed.append(item)
            elif deadline < reference:
                overdue.append(item)
            elif deadline <= pinned_deadline:
                due_soon.append(item)
            else:
                future.append(item)

        by_deadline = self.event_ends_at
        return DDLListGroups(
            overdue=tuple(sorted(overdue, key=by_deadline)),
            due_soon=tuple(sorted(due_soon, key=by_deadline)),
            future=tuple(sorted(future, key=by_deadline)),
            completed=tuple(sorted(completed, key=by_deadline, reverse=True)),
        )

    @staticmethod
    def routine_notification_key(item: RoutineItem, day: date) -> Optional[str]:
        if not item.reminder_enabled or item.reminder_time is None:
            return None
        return f"routine:{item.id}:{day.isoformat()}:{item.reminder_time}"

    def due_routine_reminders(self, now: datetime) -> list[RoutineItem]:
        day = now.date()
        due: list[RoutineItem] = []
        for item in self.routines_on(day):
            key = self.routine_notification_key(item, day)
            if key is None or key in self.notified or item.is_done_on(day):
                continue
            reminder_time = datetime.strptime(item.reminder_time, "%H:%M").time()
            if now.time() >= reminder_time:
                due.append(item)
        return due

    def toggle_routine(self, item: RoutineItem, day: date) -> None:
        current = next((r for r in self.routines if r.id == item.id), None)
        if current is None:
            raise ValueError("习惯已不存在。")
        if self.set_routine_completed(item.id, day, not current.is_done_on(day)):
            updated = next(r for r in self.routines if r.id == item.id)
            item.habit_done, item.completed_on = list(updated.habit_done), updated.completed_on

    def set_routine_completed(self, identifier: str, day: date, completed: bool, *, operation_id=None) -> bool:
        if type(day) is not date or type(completed) is not bool:
            raise ValueError("打卡日期或状态无效。")
        current = next((r for r in self.routines if r.id == identifier), None)
        if current is None:
            raise ValueError("习惯已不存在。")
        if current.is_done_on(day) == completed:
            return False
        item = deepcopy(current)
        if not self.routine_planned_on(item, day) and not item.is_done_on(day):
            return False
        day_key = day.isoformat()
        if item.kind == "habit":
            if day_key in item.habit_done:
                item.habit_done.remove(day_key)
            else:
                item.habit_done.append(day_key)
                item.habit_done.sort()
        else:
            item.completed_on = None if item.completed_on == day_key else day_key
        self.persist_routine(item, operation_id=operation_id)
        current.habit_done, current.completed_on = list(item.habit_done), item.completed_on
        return True
