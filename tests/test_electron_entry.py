"""Product entry and Windows integration without a real desktop or profile."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import win_integration


class ProductEntryTests(unittest.TestCase):
    def test_build_has_only_the_electron_main_client(self):
        root = Path(__file__).resolve().parents[1]
        script = (root / "build_release.ps1").read_text(encoding="utf8")
        for name in ("product-main.js", "product_backend.py", "window_probe.py", "window-material.js", "edge-panel.js",
                     "approval-window.js", "approval-preload.js", "approval.html", "approval.css", "calendar/tokens.css",
                     "updater.py", "repair_launcher.py", "--mode product"):
            self.assertIn(name, script)
        self.assertNotIn("app.py", script)
        self.assertNotIn("$ElectronRC", script)
        self.assertFalse((root / "app.py").exists())

    def test_autostart_retargets_only_the_owned_legacy_script(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            exe = root / "DesktopCalendar.exe"
            exe.touch()
            target = root / "QA.vbs"
            header = 'Set shell = CreateObject("WScript.Shell")\n'
            with patch.object(win_integration, "startup_file", return_value=target), patch.dict(os.environ, SystemRoot=directory):
                self.assertFalse(win_integration.product_autostart(exe))
                self.assertTrue(win_integration.product_autostart(exe, True))
                expected = target.read_bytes()
                self.assertIn(str(exe), target.read_text(encoding="utf-16"))
                old = header + f'shell.Run """{root / "pyw.exe"}"" -3 ""{root / "_internal" / "app.py"}""", 0, False\n'
                target.write_text(old, encoding="utf-16")
                self.assertTrue(win_integration.product_autostart(exe))
                self.assertEqual(target.read_bytes(), expected)
                self.assertFalse(win_integration.product_autostart(exe, False))
                self.assertFalse(target.exists())
                target.write_text("other installation", encoding="utf-16")
                for requested in (None, True, False):
                    with self.assertRaises(ValueError):
                        win_integration.product_autostart(exe, requested)
                    self.assertEqual(target.read_text(encoding="utf-16"), "other installation")
