import unittest

from desktop_preferences import (
    ACTIVE_THEME_NAMES,
    APPEARANCE_MODES,
    ARCHIVED_THEME_FALLBACKS,
    COMPACT_DENSITIES,
    DEFAULT_APPEARANCE_MODE,
    DEFAULT_COMPACT_DENSITY,
    DEFAULT_MATERIAL,
    DEFAULT_THEME_NAME,
    INITIAL_DESKTOP_PREFERENCES,
    INITIAL_THEME_NAME,
    LEGACY_COMPACT_DENSITY,
    LEGACY_MATERIAL,
    MATERIALS,
    normalize_appearance_mode,
    normalize_compact_density,
    normalize_material,
    normalize_stored_theme_name,
)
from desktop_calendar.ui.ui_theme import ACTIVE_THEMES, THEMES, get_theme, normalize_theme_name


class ThemeRegistryTests(unittest.TestCase):
    def test_only_modern_and_slate_use_rounded_widget_shells(self):
        self.assertEqual({t.name for t in ACTIVE_THEMES.values() if t.rounded_widget_shells}, {"modern", "slate"})

    def test_only_slate_opts_out_of_the_deadline_ring(self):
        self.assertEqual(get_theme("slate").ddl_marker_style, "dot")
        self.assertEqual(get_theme("modern").ddl_marker_style, "ring")

    def test_active_registry_leaves_archived_definitions_available(self):
        self.assertEqual(tuple(ACTIVE_THEMES), ("modern", "slate"))
        self.assertEqual(set(THEMES) - set(ACTIVE_THEMES), set(ARCHIVED_THEME_FALLBACKS))
        self.assertEqual(DEFAULT_THEME_NAME, "modern")
        self.assertEqual(INITIAL_THEME_NAME, "slate")
        self.assertEqual(MATERIALS, ("solid", "frosted"))
        self.assertEqual(DEFAULT_MATERIAL, "frosted")
        self.assertEqual(LEGACY_MATERIAL, "solid")
        self.assertEqual(INITIAL_DESKTOP_PREFERENCES, {
            "theme": "slate",
            "appearance_mode": "light",
            "compact_density": "compact",
            "material": "frosted",
        })
        self.assertEqual(normalize_material("frosted"), "frosted")
        for invalid_mat in ("mica", "", None, [], 1):
            self.assertEqual(normalize_material(invalid_mat), "solid")
        self.assertEqual({name: THEMES[name].display_name for name in ARCHIVED_THEME_FALLBACKS},
                         {"aero": "Windows 7 Glass", "paper": "Paper", "frutiger": "Frutiger Aero"})

    def test_legacy_theme_aliases_and_invalid_fallback(self):
        for saved, canonical in (("aero", "aero"), ("win7_aero", "aero"),
                                 ("paper", "paper"), ("frutiger", "frutiger")):
            with self.subTest(saved=saved):
                self.assertEqual(normalize_stored_theme_name(saved), canonical)
                self.assertIs(get_theme(saved), get_theme("modern"))
        self.assertIs(get_theme("gemini_reviewing"), get_theme("slate"))
        for invalid in ("unknown", None, []):
            self.assertEqual(normalize_theme_name(invalid), DEFAULT_THEME_NAME)

    def test_theme_selection_persists_each_active_choice(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from calendar_core import Store
        from desktop_calendar.storage.sqlite_calendar_repository import SqliteCalendarRepository

        with TemporaryDirectory() as directory:
            path = Path(directory) / "theme.sqlite3"
            store = Store(path, repository_factory=SqliteCalendarRepository)
            try:
                store.save_preferences({"unrelated": "preserved"})
                for name in reversed(ACTIVE_THEME_NAMES):
                    store.save_preferences({"theme": name})
                    reopened = Store(path, repository_factory=SqliteCalendarRepository)
                    try:
                        self.assertEqual(reopened.settings["theme"], name)
                        self.assertEqual(reopened.settings["unrelated"], "preserved")
                    finally:
                        reopened.repository.close()
            finally:
                store.repository.close()

    def test_appearance_mode_normalization_and_corrupted_fallback(self):
        from contextlib import closing
        import sqlite3
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from calendar_core import Store
        from desktop_calendar.storage.sqlite_calendar_repository import SqliteCalendarRepository

        self.assertEqual(APPEARANCE_MODES, ("light", "dark", "system"))
        self.assertEqual(DEFAULT_APPEARANCE_MODE, "light")
        for mode in APPEARANCE_MODES:
            self.assertEqual(normalize_appearance_mode(mode), mode)
        for invalid in ("auto", "DARK", "", None, [], 123):
            self.assertEqual(normalize_appearance_mode(invalid), "light")

        with TemporaryDirectory() as directory:
            path = Path(directory) / "appearance.sqlite3"
            store = Store(path, repository_factory=SqliteCalendarRepository)
            try:
                self.assertEqual(store.settings["appearance_mode"], "light")
                with closing(sqlite3.connect(path)) as db:
                    with db:
                        keys = {row[0] for row in db.execute("SELECT key FROM preferences")}
                        self.assertNotIn("appearance_mode", keys)
                        cal_id = db.execute("SELECT id FROM calendars").fetchone()[0]
                        db.execute(
                            "INSERT OR REPLACE INTO preferences(calendar_id, scope, key, value_json) VALUES (?, ?, ?, ?)",
                            (cal_id, "device", "appearance_mode", '"bogus"'),
                        )
            finally:
                store.repository.close()

            reopened = Store(path, repository_factory=SqliteCalendarRepository)
            try:
                self.assertEqual(reopened.settings["appearance_mode"], "light")
                with closing(sqlite3.connect(path)) as db:
                    raw_val = db.execute(
                        "SELECT value_json FROM preferences WHERE key='appearance_mode'"
                    ).fetchone()[0]
                self.assertEqual(raw_val, '"bogus"')
            finally:
                reopened.repository.close()

    def test_appearance_mode_persists_including_system_across_reopen(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from calendar_core import Store
        from desktop_calendar.storage.sqlite_calendar_repository import SqliteCalendarRepository

        with TemporaryDirectory() as directory:
            path = Path(directory) / "appearance-persist.sqlite3"
            store = Store(path, repository_factory=SqliteCalendarRepository)
            try:
                store.save_preferences({"unrelated": "kept"})
                for mode in ("dark", "system", "light"):
                    store.save_preferences({"appearance_mode": mode})
                    reopened = Store(path, repository_factory=SqliteCalendarRepository)
                    try:
                        self.assertEqual(reopened.settings["appearance_mode"], mode)
                        self.assertEqual(reopened.settings["unrelated"], "kept")
                    finally:
                        reopened.repository.close()
            finally:
                store.repository.close()

    def test_compact_density_normalization_and_corrupted_fallback(self):
        from contextlib import closing
        import sqlite3
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from calendar_core import Store
        from desktop_calendar.storage.sqlite_calendar_repository import SqliteCalendarRepository

        self.assertEqual(COMPACT_DENSITIES, ("compact", "standard", "spacious"))
        self.assertEqual(DEFAULT_COMPACT_DENSITY, "compact")
        self.assertEqual(LEGACY_COMPACT_DENSITY, "compact")
        for density in COMPACT_DENSITIES:
            self.assertEqual(normalize_compact_density(density), density)
        for invalid in ("wide", "420", "", None, [], 460):
            self.assertEqual(normalize_compact_density(invalid), "compact")

        with TemporaryDirectory() as directory:
            path = Path(directory) / "density.sqlite3"
            store = Store(path, repository_factory=SqliteCalendarRepository)
            try:
                self.assertEqual(store.settings["compact_density"], "compact")
                with closing(sqlite3.connect(path)) as db:
                    with db:
                        keys = {row[0] for row in db.execute("SELECT key FROM preferences")}
                        self.assertNotIn("compact_density", keys)
                        cal_id = db.execute("SELECT id FROM calendars").fetchone()[0]
                        db.execute(
                            "INSERT OR REPLACE INTO preferences(calendar_id, scope, key, value_json) VALUES (?, ?, ?, ?)",
                            (cal_id, "device", "compact_density", '"bogus"'),
                        )
            finally:
                store.repository.close()

            reopened = Store(path, repository_factory=SqliteCalendarRepository)
            try:
                self.assertEqual(reopened.settings["compact_density"], "compact")
                with closing(sqlite3.connect(path)) as db:
                    raw_val = db.execute(
                        "SELECT value_json FROM preferences WHERE key='compact_density'"
                    ).fetchone()[0]
                self.assertEqual(raw_val, '"bogus"')
                for density in ("standard", "spacious", "compact"):
                    reopened.save_preferences({"compact_density": density})
                    again = Store(path, repository_factory=SqliteCalendarRepository)
                    try:
                        self.assertEqual(again.settings["compact_density"], density)
                    finally:
                        again.repository.close()
            finally:
                reopened.repository.close()


if __name__ == "__main__":
    unittest.main()
