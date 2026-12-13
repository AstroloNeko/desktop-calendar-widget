from dataclasses import asdict, replace
from datetime import date
import json
from pathlib import Path
import tempfile
from time import perf_counter
import unittest
from storage_fixture import restore_fixture, legacy_bytes, seed
from unittest.mock import patch

from calendar_core import Event, EventCategory, RoutineItem, Store
from data_backup import create_backup
from event_commands import BatchPreview, CommandConflictError, EventCommandHistory


class BulkCommandTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name) / "calendar.sqlite3"
        self.store = Store(self.path)
        self.store.categories = [EventCategory("art", "绘画", "#52B788"), EventCategory("work", "工作", "#6687F2")]
        self.store.events = [Event("a", "同名", "2026-08-07T10:30", event_type="general", category_id="art", color_mode="inherit"),
                             Event("b", "同名", "2026-08-08T18:00", event_type="urgent", color="#E65D67", color_mode="override", done=True),
                             Event("c", "DDL", "2026-08-10T08:00", event_type="ddl", has_time=False)]
        self.store.events = [self.store.prepare_event(e) for e in self.store.events]
        seed(self.store)
        self.history = EventCommandHistory(self.store)

    def fields(self):
        return [asdict(e) for e in self.store.events]

    def assert_persisted(self):
        loaded = Store(self.path)
        self.assertEqual([asdict(e) for e in loaded.events], self.fields())
        self.assertEqual(loaded.notified, self.store.notified)

    def test_mixed_complete_undo_redo_is_one_history_one_save(self):
        before = self.fields()
        with patch.object(self.store.repository, '_commit', wraps=self.store.repository._commit) as save:
            change = self.history.bulk(("a", "b", "c"), "complete", done=True)
            self.assertTrue(all(e.done for e in self.store.events))
            self.assertEqual(self.history.undo_count, 1)
            self.assertTrue(change.ddl_changed)
            self.assertEqual(save.call_count, 1)
            self.history.undo()
            self.assertEqual(self.fields(), before)
            self.assertEqual(save.call_count, 2)
            self.history.redo()
            self.assertTrue(all(e.done for e in self.store.events))
            self.assertEqual(save.call_count, 3)
        self.assert_persisted()

    def test_explicit_uncomplete_not_toggle(self):
        self.history.bulk(("a", "b", "c"), "complete", done=False)
        self.assertTrue(all(not e.done for e in self.store.events))
        self.history.undo()
        self.assertTrue(self.store.event_by_id("b").done)
        self.assertFalse(self.store.event_by_id("a").done)

    def test_category_preserves_override_and_inherit_and_each_original(self):
        before = self.fields()
        self.history.bulk(("a", "b", "c"), "category", category_id="work")
        a, b, _c = self.store.events
        self.assertEqual((a.category_id, a.color_mode, self.store.effective_event_color(a)), ("work", "inherit", "#6687F2"))
        self.assertEqual((b.category_id, b.color_mode, b.color), ("work", "override", "#E65D67"))
        self.history.undo()
        self.assertEqual(self.fields(), before)
        self.history.redo()
        self.assertTrue(all(e.category_id == "work" for e in self.store.events))
        self.assert_persisted()

    def test_remove_category_freezes_inherited_color_and_undo_restores(self):
        self.history.bulk(("a", "b"), "category", category_id=None)
        a = self.store.event_by_id("a")
        self.assertEqual((a.category_id, a.color_mode, a.color), (None, "override", "#52B788"))
        self.history.undo()
        self.assertEqual(self.store.event_by_id("a").category_id, "art")
        self.assertEqual(self.store.event_by_id("a").color_mode, "inherit")

    def test_unknown_category_and_missing_event_fail_before_save(self):
        before = self.fields()
        with patch.object(self.store.repository, '_commit') as save:
            with self.assertRaises(ValueError):
                self.history.bulk(("a", "b"), "category", category_id="gone")
            with self.assertRaises(CommandConflictError):
                self.history.bulk(("a", "gone"), "delete")
            save.assert_not_called()
        self.assertEqual(self.fields(), before)
        self.assertEqual(self.history.undo_count, 0)

    def test_shift_positive_negative_keeps_intervals_times_and_duration(self):
        self.store.events[1].duration_days = 3
        before = self.fields()
        self.history.bulk(("a", "b", "c"), "shift", days=3)
        self.assertEqual([e.due_date for e in self.store.events], [date(2026, 8, 10), date(2026, 8, 11), date(2026, 8, 13)])
        self.assertEqual(self.store.events[1].duration_days, 3)
        self.assertEqual(self.store.events[1].due_at.hour, 18)
        self.history.undo()
        self.assertEqual(self.fields(), before)
        self.history.redo()
        self.history.bulk(("a", "b", "c"), "shift", days=-3)
        self.assertEqual(self.fields(), before)
        self.assert_persisted()

    def test_shift_uses_actual_workdays_leave_holiday_and_deadline(self):
        self.store.set_date_status(date(2026, 8, 10), "leave")
        self.store.events[0] = replace(self.store.events[0], due="2026-08-06T10:30", duration_days=2,
                                       skip_non_working_days=True, end_as_ddl=True)
        self.store.events[2] = replace(self.store.events[2], due="2026-09-29T08:00", duration_days=4, skip_non_working_days=True)
        preview = self.history.preview_bulk(("a", "c"), "shift", days=1)
        a, c = preview.entries
        self.assertEqual(a.effective_dates, (date(2026, 8, 7), date(2026, 8, 11)))
        self.assertEqual(a.deadline, date(2026, 8, 11))
        self.assertEqual(c.effective_dates, (date(2026, 9, 30), date(2026, 10, 8), date(2026, 10, 9), date(2026, 10, 10)))
        self.assertEqual(c.deadline, date(2026, 10, 10))
        self.history.commit_bulk(preview)
        self.assertEqual(self.store.event_by_id("a").event_type, "general")
        self.assertEqual(self.store.event_by_id("c").event_type, "ddl")
        self.history.undo()
        self.assertEqual(self.store.event_by_id("a").due_date, date(2026, 8, 6))

    def test_zero_shift_is_noop_and_keeps_reminder(self):
        self.store.events[0].snooze_until = "2026-08-07T11:00"
        with patch.object(self.store.repository, '_commit') as save:
            self.assertIsNone(self.history.bulk(("a", "b"), "shift", days=0))
            save.assert_not_called()
        self.assertEqual(self.store.events[0].snooze_until, "2026-08-07T11:00")

    def test_date_overflow_is_all_or_nothing(self):
        self.store.events[2].due = "9999-12-31T08:00"
        before = self.fields()
        with patch.object(self.store.repository, '_commit') as save, self.assertRaises(OverflowError):
            self.history.bulk(("a", "c"), "shift", days=1)
        self.assertEqual(self.fields(), before)
        self.assertEqual(self.history.undo_count, 0)
        save.assert_not_called()

    def test_duplicate_ids_are_one_change(self):
        change = self.history.bulk(("a", "a", "c", "a"), "delete")
        self.assertEqual(len(change.changes), 2)
        self.history.undo()
        self.assertEqual([e.id for e in self.store.events], ["a", "b", "c"])

    def test_delete_undo_restores_full_fields_order_and_notifications(self):
        self.store.events[0] = replace(self.store.events[0], duration_days=5, end_as_ddl=True,
                                       skip_non_working_days=True, notes="保留", snooze_until="2026-08-07T11:00")
        self.store.events.insert(2, Event("unrelated", "未选", "2026-08-09T00:00"))
        self.store.notified = {"a:delivered", "c:delivered", "unrelated:keep"}
        seed(self.store)
        before = self.fields()
        self.history.bulk(("c", "a"), "delete")
        self.assertEqual([e.id for e in self.store.events], ["b", "unrelated"])
        self.assertEqual(self.store.notified, {"unrelated:keep"})
        self.history.undo()
        self.assertEqual(self.fields(), before)
        self.assertEqual(self.store.notified, {"a:delivered", "c:delivered", "unrelated:keep"})
        self.history.redo()
        self.assertEqual([e.id for e in self.store.events], ["b", "unrelated"])
        self.assert_persisted()

    def test_stale_preview_blocks_whole_group(self):
        preview = self.history.preview_bulk(("a", "c"), "complete")
        self.store.events[2].notes = "外部修改"
        with patch.object(self.store.repository, '_commit') as save, self.assertRaises(CommandConflictError):
            self.history.commit_bulk(preview)
        self.assertFalse(self.store.events[0].done)
        save.assert_not_called()

    def test_changed_workday_or_category_blocks_whole_preview(self):
        self.store.events[0].skip_non_working_days = True
        self.store.events[0].duration_days = 2
        preview = self.history.preview_bulk(("a", "c"), "shift", days=1)
        self.store.set_date_status(date(2026, 8, 10), "leave")
        with self.assertRaises(CommandConflictError):
            self.history.commit_bulk(preview)
        preview = self.history.preview_bulk(("a", "c"), "category", category_id="work")
        self.store.categories = [c for c in self.store.categories if c.id != "work"]
        with self.assertRaises(CommandConflictError):
            self.history.commit_bulk(preview)

    def test_failed_save_rolls_back_memory_disk_and_both_stacks(self):
        for operation, options in (("complete", {}), ("delete", {}), ("shift", {"days": 2}), ("category", {"category_id": "work"})):
            with self.subTest(operation=operation):
                before, disk = self.fields(), self.path.read_bytes()
                with patch.object(self.store.repository, "_commit", side_effect=OSError("disk full")), self.assertRaises(OSError):
                    self.history.bulk(("a", "b", "c"), operation, **options)
                self.assertEqual(self.fields(), before)
                self.assertEqual(self.path.read_bytes(), disk)
                self.assertEqual((self.history.undo_count, self.history.redo_count), (0, 0))

    def test_failed_undo_and_redo_leave_data_and_history(self):
        self.history.bulk(("a", "c"), "delete")
        for action in (self.history.undo, self.history.redo):
            if action == self.history.redo:
                self.history.undo()
            before, disk = self.fields(), self.path.read_bytes()
            counts = self.history.undo_count, self.history.redo_count
            with patch.object(self.store.repository, "_commit", side_effect=OSError("full")), self.assertRaises(OSError):
                action()
            self.assertEqual(self.fields(), before)
            self.assertEqual(self.path.read_bytes(), disk)
            self.assertEqual((self.history.undo_count, self.history.redo_count), counts)

    def test_undo_conflict_cannot_restore_only_half(self):
        self.history.bulk(("a", "c"), "complete")
        self.store.events[2].notes = "外部修改"
        with self.assertRaises(CommandConflictError):
            self.history.undo()
        self.assertTrue(self.store.events[0].done)
        self.assertEqual(self.history.undo_count, 1)

    def test_new_operation_discards_redo_but_noop_does_not(self):
        self.history.bulk(("a", "c"), "complete")
        self.history.undo()
        self.assertIsNone(self.history.bulk(("a", "c"), "complete", done=False))
        self.assertTrue(self.history.can_redo)
        self.history.bulk(("a", "c"), "shift", days=1)
        self.assertFalse(self.history.can_redo)

    def test_history_retains_at_least_fifty_batches(self):
        self.history = EventCommandHistory(self.store, limit=1)
        for _ in range(53):
            self.history.bulk(("a", "b"), "shift", days=1)
        self.assertEqual(self.history.undo_count, 50)
        for _ in range(50):
            self.history.undo()
        self.assertEqual(self.store.events[0].due_date, date(2026, 8, 10))

    def test_invalid_batch_payloads_fail_without_writes(self):
        with patch.object(self.store.repository, '_commit') as save:
            for ids, operation, options in (((), "delete", {}), (("a",), "unknown", {}), (("a",), "shift", {"days": 1.5})):
                with self.assertRaises(ValueError):
                    self.history.bulk(ids, operation, **options)
            entry = self.history.preview_bulk(("a",), "delete").entries[0]
            with self.assertRaises(ValueError):
                self.history.commit_bulk(BatchPreview((entry, entry), "重复"))
            save.assert_not_called()

    def test_transaction_preparation_failure_cannot_publish_partial_memory(self):
        before = self.fields()
        with patch.object(self.store.repository, '_commit') as save:
            with self.assertRaises(TypeError):
                self.store.persist_event_states([("a", None, None, None)])
            self.store.persist_event_states([])
            save.assert_not_called()
        self.assertEqual(self.fields(), before)

    def test_habit2_backup_restore_restart_and_no_new_schema(self):
        item = RoutineItem("habit", "习惯", frequency="weekly", weekdays=[0, 2, 4], interval=2,
                           start_on="2026-08-03", habit_done=["2026-08-03"], workdays_only=False)
        self.store.routines = [item]
        self.history.bulk(("a", "c"), "shift", days=1)
        backup = Path(self.temporary.name) / "test.dcalbackup"
        create_backup(legacy_bytes(self.store), backup)
        expected = self.fields()
        self.history.bulk(("a", "c"), "delete")
        self.store = restore_fixture(backup)
        self.path = self.store.data_file
        self.assertEqual(self.fields(), expected)
        self.assertEqual(asdict(self.store.routines[0]), asdict(item))
        self.assert_persisted()
        loaded = Store(self.path)
        self.assertEqual(loaded.routines[0].habit_done, ["2026-08-03"])
        self.assertFalse(EventCommandHistory(loaded).can_undo)
        payload = loaded.repository.read_document()
        self.assertNotIn("selection", payload)
        self.assertNotIn("history", payload)

    def test_category_undo_refuses_deleted_category_instead_of_partial_restore(self):
        self.history.bulk(("a", "c"), "category", category_id="work")
        before = self.fields()
        self.store.categories = [c for c in self.store.categories if c.id != "art"]
        with self.assertRaises(CommandConflictError):
            self.history.undo()
        self.assertEqual(self.fields(), before)

    def test_later_notifications_preserved_by_unrelated_batch_undo(self):
        self.history.bulk(("a", "c"), "category", category_id="work")
        self.store.notified.update(("a:later", "c:later", "unselected:keep"))
        seed(self.store)
        self.history.undo()
        self.assertEqual(self.store.notified, {"a:later", "c:later", "unselected:keep"})
        self.assert_persisted()

    def test_fifty_batch_undo_does_not_change_unrelated_settings_or_habits(self):
        self.store.routines = [RoutineItem("habit", "保留", habit_done=["2026-08-03"])]
        self.history.bulk(("a", "c"), "delete")
        self.store.settings["theme"] = "paper"
        seed(self.store)
        self.history.undo()
        self.assertEqual(self.store.settings["theme"], "paper")
        self.assertEqual(self.store.routines[0].habit_done, ["2026-08-03"])

    def test_500_events_bulk_10_50_100_performance_and_write_counts(self):
        self.store.events = [Event(str(i), f"事项{i}", f"2026-08-{i%28+1:02}T10:00", duration_days=i%3+1,
                                   event_type="ddl" if i%4==0 else "general") for i in range(500)]
        seed(self.store)
        for count in (10, 50, 100):
            ids = [str(i) for i in range(count)]
            start = perf_counter()
            with patch.object(self.store.repository, '_commit', wraps=self.store.repository._commit) as save:
                self.history.bulk(ids, "shift", days=1)
                self.history.undo()
                self.history.redo()
                self.assertEqual(save.call_count, 3)
            print(f"500 events / {count} selected: shift+undo+redo {perf_counter()-start:.3f}s")
            self.assertEqual(len(self.store.events), 500)
            self.history.undo()


if __name__ == "__main__":
    unittest.main()
