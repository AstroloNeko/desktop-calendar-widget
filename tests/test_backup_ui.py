from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from install_fixture import portable_install
from unittest.mock import patch


class BackupOrderTests(unittest.TestCase):
    def test_update_checkpoint_precedes_program_copy(self):
        import updater
        calls = []
        with tempfile.TemporaryDirectory() as folder, \
             patch("updater.parse_args", return_value=SimpleNamespace(pid=1, archive=Path(folder)/"archive.zip", install_dir=Path(folder)/'install', executable="DesktopCalendar.exe")), \
             patch("updater.wait_for_process"), patch("updater.ensure_no_calendar_instance"), patch("updater.reserve_installation"), patch("updater.safe_extract"), \
             patch("updater.payload_root", return_value=Path(folder)), \
             patch("desktop_calendar.updates.update_storage_guard.profile_root", return_value=Path(folder)/'isolated-profile'), \
             patch("updater.automatic_backup", side_effect=lambda *a, **k: calls.append("backup") or Path(folder)/"backup"), \
             patch("updater.copy_payload", side_effect=lambda *a: calls.append("copy")), \
             patch("updater.subprocess.Popen"), patch("updater.show_error"):
            portable_install(Path(folder)/'install')
            (Path(folder)/'archive.zip').write_bytes(b'synthetic package')
            (Path(folder)/'app-version.txt').write_text('0.15.0')
            profile = Path(folder)/'isolated-profile'
            profile.mkdir()
            (profile/'calendar_data.json').write_text('{"version":8,"events":[]}')
            self.assertEqual(updater.main(), 0)
        self.assertEqual(calls, ["backup", "copy"])

    def test_update_checkpoint_failure_aborts_copy(self):
        import updater
        with tempfile.TemporaryDirectory() as folder, \
             patch("updater.parse_args", return_value=SimpleNamespace(pid=1, archive=Path(folder)/"archive.zip", install_dir=Path(folder)/'install', executable="DesktopCalendar.exe")), \
             patch("updater.wait_for_process"), patch("updater.ensure_no_calendar_instance"), patch("updater.reserve_installation"), patch("updater.safe_extract"), \
             patch("updater.payload_root", return_value=Path(folder)), \
             patch("desktop_calendar.updates.update_storage_guard.profile_root", return_value=Path(folder)/'isolated-profile'), \
             patch("updater.automatic_backup", side_effect=OSError("backup failed")), \
             patch("updater.copy_payload") as copy, patch("updater.show_error"):
            portable_install(Path(folder)/'install')
            (Path(folder)/'archive.zip').write_bytes(b'synthetic package')
            (Path(folder)/'app-version.txt').write_text('0.15.0')
            profile = Path(folder)/'isolated-profile'
            profile.mkdir()
            (profile/'calendar_data.json').write_text('{"version":8,"events":[]}')
            self.assertEqual(updater.main(), 1)
        copy.assert_not_called()
