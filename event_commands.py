"""Session-local, reversible event commands; independent of Tk and rendering."""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, timedelta
from typing import Any, Optional
import json

from calendar_core import Event, Store, RoutineItem
from desktop_calendar.reminders.reminder_rules import stored_event_rule

KEEP_REMINDER_RULE = object()


class CommandConflictError(ValueError):
    """A preview/history item no longer describes the canonical event."""


@dataclass(frozen=True)
class RoutineCommand:
    routine_id: str
    label: str
    before: Optional[str]
    after: Optional[str]


@dataclass(frozen=True)
class RoutineChange:
    routine_id: str
    label: str


@dataclass(frozen=True)
class EventState:
    # Event currently contains scalar fields only. Tuples prevent callers from
    # mutating a history entry through a cached editor or Timeline reference.
    fields: Optional[tuple[tuple[str, Any], ...]]
    index: Optional[int]
    notification_keys: frozenset[str]
    reminder_rule: Optional[str] = None

    def event(self) -> Optional[Event]:
        return Event(**dict(self.fields)) if self.fields is not None else None


    def rule(self):
        return json.loads(self.reminder_rule) if self.reminder_rule is not None else None

    def same_goal(self, other):
        return self.fields == other.fields and self.reminder_rule == other.reminder_rule


@dataclass(frozen=True)
class EventPreview:
    event_id: str
    label: str
    before: EventState
    after: EventState
    before_dates: tuple[date, ...]
    effective_dates: tuple[date, ...]
    deadline: Optional[date]
    effective_color: Optional[str]
    operation_id: Optional[str] = None

    def event(self) -> Optional[Event]:
        return self.after.event()


@dataclass(frozen=True)
class EventChange:
    event_id: str
    label: str
    before: EventState
    after: EventState
    before_dates: tuple[date, ...]
    after_dates: tuple[date, ...]

    @property
    def affected_dates(self) -> frozenset[date]:
        return frozenset(self.before_dates + self.after_dates)

    @property
    def ddl_changed(self) -> bool:
        return any(
            event is not None and Store.event_has_deadline(event)
            for event in (self.before.event(), self.after.event())
        )


@dataclass(frozen=True)
class BatchPreview:
    entries: tuple[EventPreview, ...]
    label: str
    operation_id: Optional[str] = None


@dataclass(frozen=True)
class BatchChange:
    changes: tuple[EventChange, ...]
    label: str

    @property
    def before_dates(self):
        return tuple(sorted({day for change in self.changes for day in change.before_dates}))

    @property
    def after_dates(self):
        return tuple(sorted({day for change in self.changes for day in change.after_dates}))

    @property
    def affected_dates(self):
        return frozenset(self.before_dates + self.after_dates)

    @property
    def ddl_changed(self):
        return any(change.ddl_changed for change in self.changes)


class EventCommandHistory:
    """Only successful commits enter history; previews never mutate Store."""

    def __init__(self, store: Store, limit: int = 100) -> None:
        self.store = store
        self.limit = max(50, limit)
        self._undo: list[EventPreview | BatchPreview | RoutineCommand] = []
        self._redo: list[EventPreview | BatchPreview | RoutineCommand] = []

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    @property
    def undo_count(self) -> int:
        return len(self._undo)

    @property
    def redo_count(self) -> int:
        return len(self._redo)

    @property
    def undo_label(self) -> str:
        return self._undo[-1].label if self._undo else ""

    @property
    def redo_label(self) -> str:
        return self._redo[-1].label if self._redo else ""

    def clear(self) -> None:
        self._undo.clear()
        self._redo.clear()

    def routine_snapshot(self, identifier):
        item = next((r for r in self.store.routines if r.id == identifier), None)
        return json.dumps(asdict(item), sort_keys=True, ensure_ascii=False) if item else None

    def upsert_routine(self, item, *, operation_id=None):
        candidate = self.store.prepare_routine(item)
        command = RoutineCommand(item.id, '修改习惯' if self.routine_snapshot(item.id) else '新建习惯',
                                 self.routine_snapshot(item.id), json.dumps(asdict(candidate), sort_keys=True, ensure_ascii=False))
        if command.before == command.after:
            return None
        change = self._apply_routine(command, forward=True, operation_id=operation_id)
        self._undo.append(command)
        del self._undo[:-self.limit]
        self._redo.clear()
        return change

    def _apply_routine(self, command, *, forward, operation_id=None):
        source, target = (command.before, command.after) if forward else (command.after, command.before)
        live = self.routine_snapshot(command.routine_id)
        source_data, live_data = json.loads(source) if source else None, json.loads(live) if live else None
        if (source_data is None) != (live_data is None):
            raise CommandConflictError('习惯已被删除或重新创建。')
        if source_data:
            protected = ('habit_done', 'completed_on')
            if {k: v for k, v in source_data.items() if k not in protected} != {k: v for k, v in live_data.items() if k not in protected}:
                raise CommandConflictError('习惯已在历史之外修改。')
        item = RoutineItem(**json.loads(target)) if target else None
        if item and live_data:
            item.habit_done, item.completed_on = live_data['habit_done'], live_data['completed_on']
        if item is None and live_data and (live_data['habit_done'] or live_data['completed_on']):
            raise CommandConflictError('习惯已有打卡记录，不能撤销创建；请在清单中管理。')
        before_items, before_keys = list(self.store.routines), set(self.store.notified)
        try:
            if item:
                self.store.persist_routine(item, operation_id=operation_id)
            else:
                self.store.delete_routine(command.routine_id, operation_id=operation_id)
        except BaseException as exc:
            from calendar_core import MutationUncertainError
            if isinstance(exc, MutationUncertainError):
                raise
            self.store.routines, self.store.notified = before_items, before_keys
            raise
        return RoutineChange(command.routine_id, command.label)

    def _capture(self, event_id: str) -> EventState:
        matches = [(index, event) for index, event in enumerate(self.store.events) if event.id == event_id]
        if len(matches) > 1:
            raise CommandConflictError("存在重复事项 ID，已取消修改。")
        index, event = matches[0] if matches else (None, None)
        keys = frozenset(key for key in self.store.notified if key.startswith(event_id + ":"))
        rule = stored_event_rule(self.store.settings, event_id)
        return EventState(tuple(asdict(event).items()) if event else None, index, keys,
                          json.dumps(rule, sort_keys=True) if rule is not None else None)

    def _dates(self, state: EventState) -> tuple[date, ...]:
        event = state.event()
        return self.store.event_dates(event) if event is not None else ()

    def preview_upsert(self, event: Event, *, label: Optional[str] = None,
                       reminder_rule=KEEP_REMINDER_RULE) -> EventPreview:
        candidate = self.store.prepare_event(event)
        before = self._capture(candidate.id)
        previous = before.event()
        rule = before.reminder_rule if reminder_rule is KEEP_REMINDER_RULE else (
            json.dumps(reminder_rule, sort_keys=True) if reminder_rule is not None else None)
        schedule_fields = ("due", "reminder", "has_time", "duration_days", "skip_non_working_days", "end_as_ddl", "event_type")
        reset = (previous is None or before.reminder_rule != rule or
                 any(getattr(previous, key) != getattr(candidate, key) for key in schedule_fields))
        if previous is not None and reset:
            candidate.snooze_until = None
        after = EventState(
            tuple(asdict(candidate).items()),
            before.index if before.index is not None else len(self.store.events),
            frozenset() if reset else before.notification_keys,
            rule,
        )
        dates = self._dates(after)
        return EventPreview(
            candidate.id, label or ("编辑事项" if previous else "新建事项"), before, after,
            self._dates(before), dates,
            dates[-1] if self.store.event_has_deadline(candidate) else None,
            self.store.effective_event_color(candidate),
        )

    def preview_update(self, event_id: str, *, label: str = "编辑事项", **changes: Any) -> EventPreview:
        current = self.store.event_by_id(event_id)
        if current is None:
            raise CommandConflictError("事项已不存在。")
        if "id" in changes and changes["id"] != event_id:
            raise ValueError("event id cannot change")
        return self.preview_upsert(replace(current, **changes), label=label)

    def preview_schedule(
        self,
        event_id: str,
        *,
        start_date: Optional[date] = None,
        duration_days: Optional[int] = None,
        end_date: Optional[date] = None,
    ) -> EventPreview:
        current = self.store.event_by_id(event_id)
        if current is None:
            raise CommandConflictError("事项已不存在。")
        if end_date is not None and duration_days is not None:
            raise ValueError("specify an end date or a duration, not both")
        start = start_date or current.due_date
        if end_date is not None:
            duration_days = self.store.duration_for_range(start, end_date, skip_non_working_days=current.skip_non_working_days)
        if duration_days is not None and (type(duration_days) is not int or not 1 <= duration_days <= 365):
            raise ValueError("duration must be between 1 and 365 effective days")
        due = datetime.combine(start, current.due_at.time()).isoformat(timespec="minutes")
        return self.preview_update(
            event_id, label="调整排期", due=due,
            duration_days=current.duration_days if duration_days is None else duration_days,
            snooze_until=None,
        )

    def commit(self, preview: EventPreview, *, operation_id=None) -> Optional[EventChange]:
        if self._capture(preview.event_id) != preview.before or self._dates(preview.after) != preview.effective_dates:
            raise CommandConflictError("事项或工作日日历已变化，请重新预览后再提交。")
        candidate = preview.event()
        if candidate is not None and asdict(self.store.prepare_event(candidate)) != asdict(candidate):
            raise CommandConflictError("事项分类已变化，请重新预览后再提交。")
        if preview.before.same_goal(preview.after):
            return None
        change = self._apply(preview, forward=True, operation_id=operation_id)
        # Capture the successfully persisted state (including notification pruning).
        committed = replace(preview, after=self._capture(preview.event_id), operation_id=operation_id)
        self._undo.append(committed)
        del self._undo[:-self.limit]
        self._redo.clear()
        return change

    def upsert(self, event: Event, *, label: Optional[str] = None) -> Optional[EventChange]:
        return self.commit(self.preview_upsert(event, label=label))

    def update(self, event_id: str, *, label: str = "编辑事项", **changes: Any) -> Optional[EventChange]:
        return self.commit(self.preview_update(event_id, label=label, **changes))

    def create_quick(self, title: str, day: date, **options: Any) -> Optional[EventChange]:
        options.setdefault("context", self.store)
        return self.upsert(self.store.make_quick_event(title, day, **options))

    def delete(self, event_id: str) -> Optional[EventChange]:
        before = self._capture(event_id)
        if before.fields is None:
            return None
        return self.commit(EventPreview(
            event_id, "删除事项", before, EventState(None, None, frozenset()),
            self._dates(before), (), None, None,
        ))

    def preview_bulk(self, event_ids, operation: str, *, done: bool = True, category_id=None, days: int = 0) -> BatchPreview:
        ids = tuple(dict.fromkeys(event_ids))
        if not ids:
            raise ValueError("请先选择事项。")
        if operation not in ("complete", "category", "shift", "delete"):
            raise ValueError("未知批量操作。")
        if operation == "category" and category_id is not None and self.store.category_by_id(category_id) is None:
            raise ValueError("分类已不存在，请重新选择。")
        if operation == "shift" and type(days) is not int:
            raise ValueError("平移天数必须是整数。")
        labels = {"complete": "批量完成事项" if done else "批量取消完成",
                  "category": "批量修改分类", "shift": "批量调整日期", "delete": "批量删除事项"}
        label, entries = labels[operation], []
        for identifier in ids:
            current = self.store.event_by_id(identifier)
            if current is None:
                raise CommandConflictError("选中的事项已失效，请重新选择。")
            if operation == "delete":
                before = self._capture(identifier)
                preview = EventPreview(identifier, label, before, EventState(None, None, frozenset()), self._dates(before), (), None, None)
            elif operation == "complete":
                preview = self.preview_update(identifier, label=label, done=bool(done), snooze_until=None)
            elif operation == "category":
                options = dict(category_id=category_id)
                if category_id is None and current.color_mode == "inherit":
                    options.update(color_mode="override", color=self.store.effective_event_color(current))
                preview = self.preview_update(identifier, label=label, **options)
            else:
                # Shift the stored start anchor by natural days. The existing
                # scheduling preview recalculates effective workdays and DDL.
                preview = (self.preview_schedule(identifier, start_date=current.due_date + timedelta(days=days))
                           if days else self.preview_upsert(current))
                preview = replace(preview, label=label)
            entries.append(preview)
        return BatchPreview(tuple(entries), label)

    def commit_bulk(self, batch: BatchPreview, *, operation_id=None) -> Optional[BatchChange]:
        if len({entry.event_id for entry in batch.entries}) != len(batch.entries):
            raise ValueError("批量命令包含重复事项。")
        for entry in batch.entries:
            if self._capture(entry.event_id) != entry.before or self._dates(entry.after) != entry.effective_dates:
                raise CommandConflictError("事项或日期规则已变化，请重新操作。")
            candidate = entry.event()
            if candidate is not None and asdict(self.store.prepare_event(candidate)) != asdict(candidate):
                raise CommandConflictError("事项分类已变化，请重新操作。")
        entries = tuple(entry for entry in batch.entries if not entry.before.same_goal(entry.after))
        if not entries:
            return None
        command = BatchPreview(entries, batch.label)
        change = self._apply(command, forward=True, operation_id=operation_id)
        self._undo.append(BatchPreview(tuple(replace(entry, after=self._capture(entry.event_id)) for entry in entries),
                                       batch.label, operation_id))
        del self._undo[:-self.limit]
        self._redo.clear()
        return change

    def bulk(self, event_ids, operation: str, **options):
        return self.commit_bulk(self.preview_bulk(event_ids, operation, **options))

    def _apply(self, command: EventPreview | BatchPreview, *, forward: bool, operation_id=None) -> EventChange | BatchChange:
        if isinstance(command, RoutineCommand):
            return self._apply_routine(command, forward=forward, operation_id=operation_id)
        if isinstance(command, BatchPreview):
            return self._apply_batch(command, forward=forward, operation_id=operation_id)
        source, target = (command.before, command.after) if forward else (command.after, command.before)
        live = self._capture(command.event_id)
        if not live.same_goal(source):
            raise CommandConflictError("事项已在历史记录之外发生变化，已取消撤销或重做。")
        event = target.event()
        if event is not None and self.store.prepare_event(event).category_id != event.category_id:
            raise CommandConflictError("事项分类已变化，无法恢复原状态。")
        before_dates, after_dates = self._dates(source), self._dates(target)
        # Preserve reminders delivered since this command when their keys were
        # not changed by the operation itself (e.g. undoing only a title edit).
        keys = (
            live.notification_keys - (source.notification_keys - target.notification_keys)
        ) | (target.notification_keys - source.notification_keys)
        if event is None:
            keys = frozenset()
        rules = {command.event_id: target.rule()} if source.reminder_rule != target.reminder_rule else {}
        options = {"reminder_rules": rules} if rules else {}
        self.store.persist_event_state(command.event_id, event, index=target.index, notification_keys=keys,
                                       operation_id=operation_id, **options)
        return EventChange(command.event_id, command.label, source, self._capture(command.event_id), before_dates, after_dates)

    def _apply_batch(self, command: BatchPreview, *, forward: bool, operation_id=None) -> BatchChange:
        prepared = []
        rules = {}
        for entry in command.entries:
            source, target = (entry.before, entry.after) if forward else (entry.after, entry.before)
            live = self._capture(entry.event_id)
            if not live.same_goal(source):
                raise CommandConflictError("某个事项已在历史之外修改，整批操作已取消。")
            event = target.event()
            if event is not None and self.store.prepare_event(event).category_id != event.category_id:
                raise CommandConflictError("分类已变化，无法安全恢复整批事项。")
            before_dates, after_dates = self._dates(source), self._dates(target)
            keys = (live.notification_keys - (source.notification_keys - target.notification_keys)) | (target.notification_keys - source.notification_keys)
            prepared.append((entry, source, target, event, keys if event is not None else frozenset(), before_dates, after_dates))
            if source.reminder_rule != target.reminder_rule:
                rules[entry.event_id] = target.rule()
        options = {"reminder_rules": rules} if rules else {}
        self.store.persist_event_states([(entry.event_id, event, target.index, keys)
                                         for entry, _source, target, event, keys, _before, _after in prepared],
                                        operation_id=operation_id, **options)
        return BatchChange(tuple(EventChange(entry.event_id, command.label, source,
                                             self._capture(entry.event_id), before, after)
                                 for entry, source, _target, _event, _keys, before, after in prepared), command.label)

    def can_undo_operation(self, operation_id: str) -> bool:
        return bool(operation_id and self._undo and isinstance(self._undo[-1], (EventPreview, BatchPreview))
                    and self._undo[-1].operation_id == operation_id)

    def undo(self, *, expected_operation=None, operation_id=None) -> Optional[EventChange | BatchChange]:
        if expected_operation is not None and not self.can_undo_operation(expected_operation):
            raise CommandConflictError("该操作已不在可安全撤销的位置。")
        if not self._undo:
            return None
        command = self._undo[-1]
        change = self._apply(command, forward=False, operation_id=operation_id)
        self._undo.pop()
        self._redo.append(replace(command, operation_id=None)
                          if isinstance(command, (EventPreview, BatchPreview)) else command)
        return change

    def redo(self, *, operation_id=None) -> Optional[EventChange | BatchChange]:
        if not self._redo:
            return None
        command = self._redo[-1]
        change = self._apply(command, forward=True, operation_id=operation_id)
        self._redo.pop()
        self._undo.append(command)
        return change
