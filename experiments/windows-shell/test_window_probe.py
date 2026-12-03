"""Offline Z-order tests. Stub every User32 function before invoking the adapter."""
import ctypes
import os
import unittest
from unittest.mock import Mock, patch

from window_probe import inspect_window


class WindowProbeTest(unittest.TestCase):
    def setUp(self):
        self.api = Mock()
        self.target = 0x100001234
        self.host = 0x100001235
        self.pid = os.getpid()
        self.api.GetWindowThreadProcessId.side_effect = self.owner
        self.api.EnumWindows.side_effect = lambda visitor, _: visitor(self.host, 0)
        self.api.FindWindowExW.return_value = 123
        self.api.GetWindow.return_value = 15
        self.api.GetForegroundWindow.return_value = self.host
        self.api.GetWindowLongW.return_value = 0
        self.api.SetWindowPos.return_value = 1
        self.addCleanup(patch.stopall)
        patch.object(ctypes, 'WinDLL', return_value=self.api).start()
        patch('window_probe.os.getppid', return_value=self.pid).start()

    def owner(self, hwnd, pid):
        self.assertEqual(hwnd, self.target)
        pid._obj.value = self.pid
        return 1

    def test_desktop_insert_preserves_focus(self):
        result = inspect_window('desktop', self.target)
        self.assertEqual(result['hwnd'], hex(self.target))
        positions = [call.args for call in self.api.SetWindowPos.call_args_list]
        self.assertEqual([args[1] for args in positions], [-2, 15])
        self.assertTrue(all(args[-1] & 0x10 for args in positions))

    def test_already_above_host(self):
        self.api.GetWindow.return_value = self.target
        inspect_window('desktop', self.target)
        self.api.SetWindowPos.assert_called_once()

    def test_missing_predecessor_uses_bottom(self):
        self.api.GetWindow.return_value = 0
        inspect_window('desktop', self.target)
        self.assertEqual(self.api.SetWindowPos.call_args.args[1], 1)

    def test_refuses_foreign_or_destroyed_target(self):
        self.api.GetWindowThreadProcessId.side_effect = None
        for thread_id in [0, 55]:
            self.api.GetWindowThreadProcessId.return_value = thread_id
            with self.assertRaises(ValueError):
                inspect_window('desktop', self.target)
        self.api.SetWindowPos.assert_not_called()

    def test_raise_skips_when_foreground_changed(self):
        self.api.GetForegroundWindow.return_value = self.host
        inspect_window('raise', self.target)
        self.api.SetWindowPos.assert_not_called()

    def test_delayed_return_does_not_lower_reactivated_compact(self):
        self.api.GetForegroundWindow.return_value = self.target
        inspect_window('desktop', self.target)
        self.api.SetWindowPos.assert_not_called()

    def test_failure_logged_and_second_move_not_attempted(self):
        self.api.SetWindowPos.return_value = 0
        result = inspect_window('desktop', self.target)
        self.assertFalse(result['calls'][0]['ok'])
        self.api.SetWindowPos.assert_called_once()
