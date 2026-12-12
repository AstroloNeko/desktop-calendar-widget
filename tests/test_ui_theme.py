import unittest

from desktop_preferences import ACTIVE_THEME_NAMES, ARCHIVED_THEME_FALLBACKS, DEFAULT_THEME_NAME, normalize_stored_theme_name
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


if __name__ == "__main__":
    unittest.main()
