"""Synthetic inputs shared by the frozen v0.17 capture and the compatibility test."""
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from calendar_core import Event, Store
from desktop_calendar.bridge_projection import CalendarProjection
from desktop_calendar.reminders.reminder_engine import _plan_for_event, normalize_config


def sample():
    cases = {
        "date": dict(has_time=False, due="2026-12-18T23:59"),
        "minute": dict(due="2026-12-18T23:59"),
        "midnight": dict(due="2026-12-19T00:00"),
        "deadline": dict(event_type="ddl", due="2026-12-18T14:00"),
        "undated_clock_ddl": dict(event_type="ddl", has_time=False, due="2026-12-18T23:59"),
        "span": dict(duration_days=3, due="2026-12-31T11:00"),
        "work": dict(duration_days=3, skip_non_working_days=True, due="2026-12-18T14:00"),
        "last": dict(duration_days=3, skip_non_working_days=True, end_as_ddl=True, due="2026-12-18T14:00"),
        "adjusted": dict(duration_days=2, skip_non_working_days=True, due="2026-12-19T14:00"),
        "done": dict(done=True, event_type="ddl", due="2026-12-16T14:00"),
    }
    with TemporaryDirectory() as folder:
        store = Store(Path(folder) / "fixture.sqlite3")
        try:
            events = [Event(id=k, title=k, created_at="2026-01-01T00:00:00", **v) for k, v in cases.items()]
            store._commit_fields(events=events)
            store.set_date_status(date(2026, 12, 21), "leave")
            store.set_date_status(date(2026, 12, 22), "holiday")
            cursor = dict(seq=1, epoch="test", session="test", revision=dict(session="test", generation=1))
            view = CalendarProjection()
            view.query(store, date(2026, 12, 18), cursor)
            result = {}
            for event in store.events:
                row = view.rows[event.id]
                rule = {"minutes": 60} if event.has_time else {"mode": "relative", "days": 1}
                plan = _plan_for_event(store, event, normalize_config({}), rule, preview=True)
                result[event.id] = dict(
                    source=cases[event.id], dates=[str(day) for day in store.event_dates(event)],
                    deadline=store.event_has_deadline(event),
                    overdue=store.is_event_overdue(event, datetime(2026, 12, 19, 0, 0)),
                    timeLabel=row["timeLabel"], progress={str(k): v for k, v in row["progress"].items()},
                    done=row["done"], deadlineOffset=row["deadline"],
                    reminder=None if plan is None else [plan.anchor, plan.when.isoformat(), plan.key],
                )
            return result
        finally:
            store.repository.close()
