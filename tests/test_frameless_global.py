import ctypes
from ctypes import wintypes
import inspect
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

import win_integration as native


class FramelessNativeTests(unittest.TestCase):
    def setup_native(self, styles):
        self.hwnd = 0x200123456789
        self.user = SimpleNamespace(GetWindowLongPtrW=Mock(side_effect=lambda _hwnd, index: styles[index]),
                                    GetWindowLongW=Mock(), SetWindowLongPtrW=Mock(), SetWindowLongW=Mock(),
                                    SetWindowPos=Mock(return_value=True), GetClientRect=Mock(), GetWindowRect=Mock())
        def client(_hwnd, pointer):
            bounds = ctypes.cast(pointer, ctypes.POINTER(wintypes.RECT)).contents
            bounds.left, bounds.top = 0, 0
            bounds.right, bounds.bottom = (1920, 1200) if self.user.GetClientRect.call_count == 1 else (1922, 1248)
            return True
        def outer(_hwnd, pointer):
            bounds = ctypes.cast(pointer, ctypes.POINTER(wintypes.RECT)).contents
            bounds.left, bounds.top, bounds.right, bounds.bottom = 100, 50, 2046, 1322
            return True
        self.user.GetClientRect.side_effect = client
        self.user.GetWindowRect.side_effect = outer
        return patch.object(ctypes, "windll", SimpleNamespace(user32=self.user), create=True)

    def test_caption_removed_but_sizing_minimize_and_system_menu_retained(self):
        original = 0x10CF0000
        with self.setup_native({-16: original, -20: 0x88}), patch.object(native, "IS_WINDOWS", True), patch.object(native, "window_handle", return_value=self.hwnd):
            native.make_frameless_app_window(object())
        calls = self.user.SetWindowLongPtrW.call_args_list
        self.assertEqual(calls[0].args, (self.hwnd, -16, original & ~0x00C00000))
        self.assertEqual(calls[1].args, (self.hwnd, -20, 0x40008))  # retain TOPMOST preference
        self.assertEqual(self.user.SetWindowPos.call_args_list[0].args, (self.hwnd, None, 0, 0, 0, 0, 0x37))
        self.assertEqual(self.user.SetWindowPos.call_args_list[1].args, (self.hwnd, None, 0, 0, 1944, 1224, 0x16))

    def test_caption_removal_does_not_resize_if_client_size_is_unchanged(self):
        with self.setup_native({-16: 0x10CF0000, -20: 0x40000}), patch.object(native, "IS_WINDOWS", True), patch.object(native, "window_handle", return_value=self.hwnd):
            self.user.GetClientRect.side_effect = lambda _h, _p: True
            native.make_frameless_app_window(object())
        self.user.SetWindowPos.assert_called_once_with(self.hwnd, None, 0, 0, 0, 0, 0x37)

    def test_caption_size_read_failure_is_not_silently_ignored(self):
        with self.setup_native({-16: 0x10CF0000, -20: 0x40000}), patch.object(native, "IS_WINDOWS", True), patch.object(native, "window_handle", return_value=self.hwnd):
            self.user.GetClientRect.side_effect = lambda _h, _p: False
            with self.assertRaises(OSError):
                native.make_frameless_app_window(object())
        self.user.SetWindowLongPtrW.assert_not_called()

    def test_native_handles_are_pointer_wide(self):
        with self.setup_native({-16: 0xCF0000, -20: 0}), patch.object(native, "IS_WINDOWS", True), patch.object(native, "window_handle", return_value=self.hwnd):
            native.make_frameless_app_window(object())
        self.assertEqual(self.user.GetWindowLongPtrW.argtypes, [wintypes.HWND, ctypes.c_int])
        self.assertEqual(self.user.SetWindowLongPtrW.argtypes, [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t])
        self.assertEqual(self.user.GetWindowLongPtrW.restype, ctypes.c_ssize_t)
        self.assertEqual(self.user.SetWindowPos.argtypes[:2], [wintypes.HWND, wintypes.HWND])

    def test_restoration_is_idempotent_and_never_activates_or_rebuilds(self):
        with self.setup_native({-16: 0x160F0008, -20: 0x40000}), patch.object(native, "IS_WINDOWS", True), patch.object(native, "window_handle", return_value=self.hwnd):
            for _ in range(20):
                native.make_frameless_app_window(object())
        self.user.SetWindowLongPtrW.assert_not_called()
        self.user.SetWindowPos.assert_not_called()

    def test_get_ancestor_accepts_large_hwnd(self):
        user = SimpleNamespace(GetAncestor=Mock(return_value=0x200123456789))
        widget = SimpleNamespace(update_idletasks=Mock(), winfo_id=lambda: 0x200123456700)
        with patch.object(ctypes, "windll", SimpleNamespace(user32=user), create=True), patch.object(native, "IS_WINDOWS", True):
            self.assertEqual(native.window_handle(widget), 0x200123456789)
        self.assertEqual(user.GetAncestor.argtypes, [wintypes.HWND, wintypes.UINT])
        self.assertEqual(user.GetAncestor.restype, wintypes.HWND)

    def test_non_windows_is_noop(self):
        with patch.object(native, "IS_WINDOWS", False), patch.object(native, "window_handle") as handle:
            native.make_frameless_app_window(object())
        handle.assert_not_called()

    def test_mapped_handle_lookup_can_avoid_idle_modal_reentrancy(self):
        user = SimpleNamespace(GetAncestor=Mock(return_value=0x200123456789))
        widget = SimpleNamespace(update_idletasks=Mock(), winfo_id=lambda: 0x200123456700)
        with patch.object(ctypes, "windll", SimpleNamespace(user32=user), create=True), patch.object(native, "IS_WINDOWS", True):
            native.window_handle(widget, refresh=False)
        widget.update_idletasks.assert_not_called()


class DialogTaskbarTests(unittest.TestCase):
    def test_native_taskbar_style_preserves_other_flags_and_does_not_remap_twice(self):
        hwnd = 0x200123456789
        widget = SimpleNamespace(withdraw=Mock(), deiconify=Mock())
        user32 = SimpleNamespace(
            GetWindowLongPtrW=Mock(side_effect=[0x80088, 0xC0008]),
            GetWindowLongW=Mock(), SetWindowLongW=Mock(), SetWindowLongPtrW=Mock(),
            SetWindowPos=Mock(), IsWindowVisible=Mock(return_value=True),
        )
        calls = Mock()
        calls.attach_mock(widget.withdraw, "withdraw")
        calls.attach_mock(widget.deiconify, "deiconify")
        for name in ("SetWindowLongPtrW", "SetWindowPos"):
            calls.attach_mock(getattr(user32, name), name)
        with (
            patch.object(native, "IS_WINDOWS", True),
            patch.object(native.ctypes, "windll", SimpleNamespace(user32=user32), create=True),
            patch.object(native, "window_handle", return_value=hwnd),
            patch.object(native, "_prefer_rounded_corners"),
        ):
            native.make_app_window(widget)
            native.make_app_window(widget)

        self.assertEqual(calls.mock_calls, [call.withdraw(), call.SetWindowLongPtrW(hwnd, -20, 0xC0008),
                                            call.SetWindowPos(hwnd, None, 0, 0, 0, 0, 0x37), call.deiconify()])
        self.assertEqual(user32.GetWindowLongPtrW.argtypes[0], wintypes.HWND)
        self.assertEqual(user32.SetWindowLongPtrW.argtypes[0], wintypes.HWND)


class NativeMoveTests(unittest.TestCase):
    def setUp(self):
        self.hwnd = 0x200123456789
        self.client = self.hwnd+1
        self.widget = SimpleNamespace(winfo_id=lambda: self.client)
        self.user = SimpleNamespace(**{name: Mock() for name in (
            "GetAsyncKeyState", "GetWindowThreadProcessId", "SetWinEventHook",
            "ReleaseCapture", "PostMessageW", "UnhookWinEvent", "GetWindowRect", "SetWindowPos",
        )})
        self.user.GetAsyncKeyState.return_value = -32768
        self.user.SetWinEventHook.return_value = self.hwnd+2
        self.user.PostMessageW.return_value = True
        def process(_hwnd, pointer):
            ctypes.cast(pointer, ctypes.POINTER(wintypes.DWORD)).contents.value = 123
            return 456
        self.user.GetWindowThreadProcessId.side_effect = process
        self.windll = patch.object(ctypes, "windll", SimpleNamespace(user32=self.user), create=True)
        self.windll.start()
        self.addCleanup(self.windll.stop)
        self.windows = patch.object(native, "IS_WINDOWS", True)
        self.windows.start()
        self.addCleanup(self.windows.stop)
        self.handle = patch.object(native, "window_handle", return_value=self.hwnd)
        self.handle.start()
        self.addCleanup(self.handle.stop)

    def test_move_is_posted_and_hook_is_scoped_to_own_process_and_thread(self):
        move = native.NativeWindowMove(self.widget)
        self.assertTrue(move.start())
        self.user.PostMessageW.assert_called_once_with(self.hwnd, 0x112, 0xF012, 0)
        self.assertEqual(self.user.SetWinEventHook.call_args.args[4:], (123, 456, 0))
        self.assertEqual(self.user.PostMessageW.argtypes, [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t])
        self.assertNotIn("SendMessage", inspect.getsource(native.NativeWindowMove.start))

    def test_released_press_does_not_enter_keyboard_move_mode(self):
        self.user.GetAsyncKeyState.return_value = 0
        self.assertFalse(native.NativeWindowMove(self.widget).start())
        self.user.SetWinEventHook.assert_not_called()
        self.user.PostMessageW.assert_not_called()

    def test_end_event_returns_consumed_release_to_root_without_calling_tk(self):
        move = native.NativeWindowMove(self.widget)
        move.start()
        move._event(None, 0xA, self.hwnd, 0, 0, 456, 0)
        self.assertTrue(move.started)
        move._event(None, 0xB, self.hwnd+100, 0, 0, 456, 0)
        self.assertFalse(move.ended)
        move._event(None, 0xB, self.hwnd, 0, 0, 456, 0)
        self.assertTrue(move.ended)
        self.assertIsNone(move.hook)
        self.user.PostMessageW.assert_called_with(self.client, 0x202, 0, 0)
        count = self.user.PostMessageW.call_count
        move._event(None, 0xB, self.hwnd, 0, 0, 456, 0)
        self.assertEqual(count, self.user.PostMessageW.call_count)
        self.user.UnhookWinEvent.assert_called_once()
        source = inspect.getsource(native.NativeWindowMove._event)
        for unsafe in (".after", ".event_generate", ".update", ".geometry"):
            self.assertNotIn(unsafe, source)

    def test_post_failure_releases_hook(self):
        self.user.PostMessageW.return_value = False
        move = native.NativeWindowMove(self.widget)
        with self.assertRaises(OSError):
            move.start()
        self.assertIsNone(move.hook)
        self.user.UnhookWinEvent.assert_called_once()

    def test_cancel_closes_hook_and_native_move_loop_without_tk_calls(self):
        move = native.NativeWindowMove(self.widget)
        move.start()
        move.started = True
        move.close()
        self.user.PostMessageW.assert_called_with(self.hwnd, 0x1F, 0, 0)
        self.assertIsNone(move.hook)

    def test_hook_failure_does_not_release_capture_or_post_move(self):
        self.user.SetWinEventHook.return_value = None
        with self.assertRaises(OSError):
            native.NativeWindowMove(self.widget).start()
        self.user.ReleaseCapture.assert_not_called()
        self.user.PostMessageW.assert_not_called()

    def test_invalid_thread_cannot_accidentally_install_a_global_desktop_hook(self):
        self.user.GetWindowThreadProcessId.side_effect = None
        self.user.GetWindowThreadProcessId.return_value = 0
        with self.assertRaises(OSError):
            native.NativeWindowMove(self.widget).start()
        self.user.SetWinEventHook.assert_not_called()

    def test_native_finish_clamps_outer_rectangle_not_client_size(self):
        def bounds(_hwnd, pointer):
            result = ctypes.cast(pointer, ctypes.POINTER(wintypes.RECT)).contents
            result.left, result.top, result.right, result.bottom = -2100, 50, -500, 1150
            return True
        self.user.GetWindowRect.side_effect = bounds
        with patch.object(native, "clamp_to_work_area", return_value=(-1916, 50)) as clamp:
            native.clamp_native_window(self.widget)
        clamp.assert_called_once_with(-2100, 50, 1600, 1100)
        self.user.SetWindowPos.assert_called_once_with(self.hwnd, None, -1916, 50, 0, 0, 0x215)

    def test_already_in_bounds_does_not_move_or_reframe(self):
        def bounds(_hwnd, pointer):
            result = ctypes.cast(pointer, ctypes.POINTER(wintypes.RECT)).contents
            result.left, result.top, result.right, result.bottom = -1500, 50, -500, 650
            return True
        self.user.GetWindowRect.side_effect = bounds
        with patch.object(native, "clamp_to_work_area", return_value=(-1500, 50)):
            native.clamp_native_window(self.widget)
        self.user.SetWindowPos.assert_not_called()


if __name__ == "__main__":
    unittest.main()
