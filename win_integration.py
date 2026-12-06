from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from pathlib import Path
from typing import Optional

from dpi_utils import enable_dpi_awareness, work_area_for_rect


IS_WINDOWS = os.name == "nt"
ERROR_ALREADY_EXISTS = 183


class SingleInstance:
    def __init__(self, name: str = "Local\\DesktopCalendarWidgetV2") -> None:
        self.handle: Optional[int] = None
        self.already_running = False
        if not IS_WINDOWS:
            return
        kernel32 = ctypes.windll.kernel32
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.SetLastError(0)
        self.handle = kernel32.CreateMutexW(None, False, name)
        self.already_running = kernel32.GetLastError() == ERROR_ALREADY_EXISTS

    def close(self) -> None:
        if self.handle and IS_WINDOWS:
            ctypes.windll.kernel32.CloseHandle(self.handle)
            self.handle = None


def window_handle(widget, *, refresh: bool = True) -> Optional[int]:
    if not IS_WINDOWS:
        return None
    if refresh:
        widget.update_idletasks()
    child = int(widget.winfo_id())
    get_ancestor = ctypes.windll.user32.GetAncestor
    get_ancestor.argtypes = [wintypes.HWND, wintypes.UINT]
    get_ancestor.restype = wintypes.HWND
    root = get_ancestor(child, 2)  # GA_ROOT
    return int(root or child)


def is_window_topmost(widget) -> bool:
    """Read the native TOPMOST band instead of trusting only Tk's cached attribute."""
    if not IS_WINDOWS:
        try:
            return bool(widget.attributes("-topmost"))
        except Exception:
            return False
    try:
        hwnd = window_handle(widget)
    except Exception:
        return False
    if not hwnd:
        return False
    user32 = ctypes.windll.user32
    get_long = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
    get_long.restype = ctypes.c_ssize_t
    return bool(get_long(hwnd, -20) & 0x00000008)  # GWL_EXSTYLE / WS_EX_TOPMOST


def set_window_topmost(widget, enabled: bool) -> None:
    """Move a window into or out of the native TOPMOST band without activating it."""
    try:
        widget.attributes("-topmost", bool(enabled))
    except Exception:
        pass
    if not IS_WINDOWS:
        return
    try:
        hwnd = window_handle(widget)
    except Exception:
        return
    if not hwnd:
        return
    flags = 0x0001 | 0x0002 | 0x0010 | 0x0200  # NOSIZE | NOMOVE | NOACTIVATE | NOOWNERZORDER
    ctypes.windll.user32.SetWindowPos(hwnd, -1 if enabled else -2, 0, 0, 0, 0, flags)


def set_window_owner(widget, owner) -> None:
    """Mirror Tk's transient relationship onto the native top-level HWND owner."""
    if not IS_WINDOWS:
        return
    try:
        hwnd = window_handle(widget)
        owner_hwnd = window_handle(owner)
    except Exception:
        return
    if not hwnd or not owner_hwnd or hwnd == owner_hwnd:
        return
    user32 = ctypes.windll.user32
    set_long = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
    set_long.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
    set_long.restype = ctypes.c_ssize_t
    set_long(hwnd, -8, owner_hwnd)  # GWLP_HWNDPARENT sets the owner for a top-level popup.


def make_tool_window(widget) -> None:
    if not IS_WINDOWS:
        return
    hwnd = window_handle(widget)
    if not hwnd:
        return
    user32 = ctypes.windll.user32
    get_long = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
    set_long = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
    get_long.restype = ctypes.c_ssize_t
    set_long.restype = ctypes.c_ssize_t
    index = -20  # GWL_EXSTYLE
    style = get_long(hwnd, index)
    style = (style | 0x00000080) & ~0x00040000  # WS_EX_TOOLWINDOW, no WS_EX_APPWINDOW
    set_long(hwnd, index, style)
    flags = 0x0001 | 0x0002 | 0x0004 | 0x0020  # NOSIZE | NOMOVE | NOZORDER | FRAMECHANGED
    user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, flags)
    _prefer_rounded_corners(hwnd)


def _prefer_rounded_corners(hwnd: int) -> None:
    try:
        # Windows 11 rounded corners; harmlessly ignored on older Windows.
        preference = ctypes.c_int(2)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), 33, ctypes.byref(preference), ctypes.sizeof(preference))
    except (AttributeError, OSError):
        pass


def make_app_window(widget) -> None:
    """Expose a dialog in the Windows taskbar without changing its owner or frame."""
    if not IS_WINDOWS:
        return
    hwnd = window_handle(widget)
    if not hwnd:
        return
    user32 = ctypes.windll.user32
    get_long = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
    set_long = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
    get_long.argtypes = [wintypes.HWND, ctypes.c_int]
    get_long.restype = ctypes.c_ssize_t
    set_long.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    set_long.restype = ctypes.c_ssize_t
    position = user32.SetWindowPos
    position.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                         ctypes.c_int, ctypes.c_int, wintypes.UINT]
    position.restype = wintypes.BOOL
    index = -20  # GWL_EXSTYLE
    style = get_long(hwnd, index)
    new_style = (style & ~0x80) | 0x40000  # no TOOLWINDOW, add APPWINDOW
    if new_style != style:
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.IsWindowVisible.restype = wintypes.BOOL
        visible = user32.IsWindowVisible(hwnd)
        # Tk has already mapped some dialogs. Give Explorer a visibility
        # transition through Tk itself: synchronous ShowWindow from an idle
        # callback can reenter Tk with an invalid Python thread state.
        if visible:
            widget.withdraw()
        try:
            set_long(hwnd, index, new_style)
            position(hwnd, None, 0, 0, 0, 0, 0x37)  # FRAMECHANGED, no move/size/Z-order/activation
        finally:
            if visible:
                widget.deiconify()
    _prefer_rounded_corners(hwnd)


def make_frameless_app_window(widget) -> None:
    """Keep a managed taskbar window and native sizing, removing only its caption.

    Unlike override-redirect this retains iconify, shell restore and Alt+Tab.
    Idempotent style updates do not activate, raise or recreate the window.
    HWND and LONG_PTR must stay pointer-wide on 64-bit Windows.
    """
    if not IS_WINDOWS:
        return
    hwnd = window_handle(widget)
    if not hwnd:
        return
    user32 = ctypes.windll.user32
    get_long = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
    set_long = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
    get_long.argtypes = [wintypes.HWND, ctypes.c_int]
    get_long.restype = ctypes.c_ssize_t
    set_long.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    set_long.restype = ctypes.c_ssize_t
    position = user32.SetWindowPos
    position.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                         ctypes.c_int, ctypes.c_int, wintypes.UINT]
    position.restype = wintypes.BOOL
    changed = False
    client_before = None
    for index, remove, add in ((-16, 0x00C00000, 0), (-20, 0x80, 0x40000)):
        old = get_long(hwnd, index)
        new = (old & ~remove) | add
        if old != new:
            if index == -16 and old & 0x00C00000:
                user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
                user32.GetClientRect.restype = wintypes.BOOL
                client_before = wintypes.RECT()
                if not user32.GetClientRect(hwnd, ctypes.byref(client_before)):
                    raise OSError("Unable to read the client size before removing the caption")
            set_long(hwnd, index, new)
            changed = True
    if changed:
        position(hwnd, None, 0, 0, 0, 0, 0x37)  # NOACTIVATE | FRAMECHANGED, no move/size/Z-order
        if client_before is not None:
            # Removing the caption otherwise enlarges Tk's client area by the
            # old titlebar metrics, accumulating on every geometry restoration.
            # Correct once at the style transition, never during pointer Motion.
            client_after, outer = wintypes.RECT(), wintypes.RECT()
            user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
            user32.GetWindowRect.restype = wintypes.BOOL
            if not user32.GetClientRect(hwnd, ctypes.byref(client_after)) or not user32.GetWindowRect(hwnd, ctypes.byref(outer)):
                raise OSError("Unable to read the captionless window size")
            dx = (client_after.right-client_after.left) - (client_before.right-client_before.left)
            dy = (client_after.bottom-client_after.top) - (client_before.bottom-client_before.top)
            if dx or dy:
                if not position(hwnd, None, 0, 0, outer.right-outer.left-dx,
                                outer.bottom-outer.top-dy, 0x16):  # NOMOVE | NOZORDER | NOACTIVATE
                    raise OSError("Unable to preserve the captionless client size")


_WIN_EVENT_PROC = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)(
    None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND, wintypes.LONG,
    wintypes.LONG, wintypes.DWORD, wintypes.DWORD,
)


class NativeWindowMove:
    """One asynchronous system move, with a scoped move-end event subscription.

    Post (never Send) the system command: entering a nested Windows/Tk loop
    synchronously from a Python Tk callback can corrupt Tk's saved thread state.
    No WndProc subclass, frame mutation, Motion handler or polling is involved.
    The owning Tk root retains this object until its queued completion runs.
    """
    def __init__(self, widget) -> None:
        self.widget = widget
        self.hwnd: Optional[int] = None
        self.client_hwnd: Optional[int] = None
        self.hook: Optional[int] = None
        self.started = False
        self.ended = False
        self._callback = _WIN_EVENT_PROC(self._event)

    def start(self) -> bool:
        if not IS_WINDOWS:
            return False
        user = ctypes.windll.user32
        user.GetAsyncKeyState.argtypes = [ctypes.c_int]
        user.GetAsyncKeyState.restype = ctypes.c_short
        if not user.GetAsyncKeyState(1) & 0x8000:
            return False  # The press was already released; don't enter keyboard move mode.
        # Already mapped. Don't run idle callbacks between the app's modal
        # guard and ReleaseCapture; one could open a newer editor/dialog.
        self.hwnd = window_handle(self.widget, refresh=False)
        self.client_hwnd = int(self.widget.winfo_id())
        if not self.hwnd:
            return False
        user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user.GetWindowThreadProcessId.restype = wintypes.DWORD
        pid = wintypes.DWORD()
        thread_id = user.GetWindowThreadProcessId(self.hwnd, ctypes.byref(pid))
        if not thread_id or not pid.value:
            raise OSError("Unable to identify the window's GUI thread")
        user.SetWinEventHook.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.HMODULE,
                                       _WIN_EVENT_PROC, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD]
        user.SetWinEventHook.restype = wintypes.HANDLE
        # EVENT_SYSTEM_MOVESIZESTART..END, this HWND's process AND GUI thread only.
        self.hook = user.SetWinEventHook(0xA, 0xB, None, self._callback, pid.value, thread_id, 0)
        if not self.hook:
            raise OSError("Unable to subscribe to the Windows move-end event")
        user.ReleaseCapture.argtypes = []
        user.ReleaseCapture.restype = wintypes.BOOL
        user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
        user.PostMessageW.restype = wintypes.BOOL
        user.ReleaseCapture()
        if not user.PostMessageW(self.hwnd, 0x0112, 0xF012, 0):  # WM_SYSCOMMAND / SC_MOVE | HTCAPTION
            self.close()
            raise OSError("Unable to start the Windows window move")
        return True

    def _event(self, _hook, event, hwnd, _object, _child, _thread, _time) -> None:
        if not self.hook or hwnd != self.hwnd:
            return
        if event == 0xA:
            self.started = True
        elif event == 0xB:
            self.ended = True
            self.close()
            # Never call Tcl/Tk from a ctypes WinEvent callback. The system move
            # consumes the physical button-up; return that RELEASE to Tk's root
            # (never the window under the pointer) to end Tk's implicit grab.
            # No press/click is synthesized, and the header has no click action.
            ctypes.windll.user32.PostMessageW(self.client_hwnd, 0x0202, 0, 0)

    def close(self) -> None:
        if self.hook:
            user = ctypes.windll.user32
            user.UnhookWinEvent.argtypes = [wintypes.HANDLE]
            user.UnhookWinEvent.restype = wintypes.BOOL
            hook = self.hook
            self.hook = None
            user.UnhookWinEvent(hook)
            if self.started and not self.ended:
                user.PostMessageW(self.hwnd, 0x001F, 0, 0)  # WM_CANCELMODE on hide/destroy/mode switch


def clamp_native_window(widget) -> None:
    """Clamp once after a system move, using the physical OUTER HWND rectangle.

    Avoid Tk geometry writes: Tk's cached decorated-frame metrics don't match
    our captionless native frame. No-op if already in bounds.
    """
    if not IS_WINDOWS:
        return
    hwnd = window_handle(widget, refresh=False)
    user = ctypes.windll.user32
    user.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user.GetWindowRect.restype = wintypes.BOOL
    bounds = wintypes.RECT()
    if not hwnd or not user.GetWindowRect(hwnd, ctypes.byref(bounds)):
        raise OSError("Unable to read the moved window rectangle")
    x, y = clamp_to_work_area(bounds.left, bounds.top, bounds.right-bounds.left, bounds.bottom-bounds.top)
    if (x, y) != (bounds.left, bounds.top):
        user.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                     ctypes.c_int, ctypes.c_int, wintypes.UINT]
        user.SetWindowPos.restype = wintypes.BOOL
        if not user.SetWindowPos(hwnd, None, x, y, 0, 0, 0x215):  # NOSIZE | NOZORDER | NOACTIVATE | NOOWNERZORDER
            raise OSError("Unable to keep the moved window in its work area")


def _desktop_host() -> Optional[int]:
    if not IS_WINDOWS:
        return None
    user32 = ctypes.windll.user32
    user32.FindWindowExW.restype = ctypes.c_void_p
    user32.GetShellWindow.restype = ctypes.c_void_p
    user32.GetWindow.restype = ctypes.c_void_p
    result = ctypes.c_void_p()
    callback_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def visit(hwnd, _lparam) -> bool:
        view = user32.FindWindowExW(hwnd, 0, "SHELLDLL_DefView", None)
        if view:
            result.value = hwnd
            return False
        return True

    callback = callback_type(visit)
    user32.EnumWindows(callback, 0)
    return int(result.value) if result.value else int(user32.GetShellWindow() or 0) or None


def send_to_desktop(widget) -> None:
    """Place a tool window below normal applications but above the desktop surface."""
    if not IS_WINDOWS:
        try:
            widget.lower()
        except Exception:
            pass
        return
    hwnd = window_handle(widget)
    if not hwnd:
        return
    user32 = ctypes.windll.user32
    flags = 0x0001 | 0x0002 | 0x0010 | 0x0200  # NOSIZE | NOMOVE | NOACTIVATE | NOOWNERZORDER
    user32.SetWindowPos(hwnd, -2, 0, 0, 0, 0, flags)  # Leave the topmost band first.
    host = _desktop_host()
    if host:
        above_desktop = int(user32.GetWindow(host, 3) or 0)  # GW_HWNDPREV
        if above_desktop and above_desktop != hwnd:
            # Insert immediately above Explorer's desktop host and below normal apps.
            user32.SetWindowPos(hwnd, above_desktop, 0, 0, 0, 0, flags)
            return
        if above_desktop == hwnd:
            return
    user32.SetWindowPos(hwnd, 1, 0, 0, 0, 0, flags)  # Conservative fallback: HWND_BOTTOM.


def bring_to_front(widget) -> None:
    """Present a short-lived editor/notification above the desktop-layer gadget."""
    if not IS_WINDOWS:
        try:
            widget.lift()
            widget.focus_force()
        except Exception:
            pass
        return
    hwnd = window_handle(widget)
    if not hwnd:
        return
    user32 = ctypes.windll.user32
    flags = 0x0001 | 0x0002 | 0x0040  # NOSIZE | NOMOVE | SHOWWINDOW
    user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, flags)  # HWND_TOPMOST
    user32.BringWindowToTop(hwnd)
    user32.SetForegroundWindow(hwnd)


def raise_for_interaction(widget) -> None:
    """Raise a gadget as a normal foreground window without making it always-on-top."""
    if not IS_WINDOWS:
        try:
            widget.lift()
        except Exception:
            pass
        return
    hwnd = window_handle(widget)
    if not hwnd:
        return
    user32 = ctypes.windll.user32
    flags = 0x0001 | 0x0002 | 0x0040  # NOSIZE | NOMOVE | SHOWWINDOW
    user32.SetWindowPos(hwnd, -2, 0, 0, 0, 0, flags)  # HWND_NOTOPMOST
    user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, flags)  # HWND_TOP within normal windows
    user32.BringWindowToTop(hwnd)
    user32.SetForegroundWindow(hwnd)


def is_foreground_process() -> bool:
    """Whether the currently active native window belongs to this process."""
    if not IS_WINDOWS:
        return True
    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return False
    process_id = ctypes.c_ulong()
    user32.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(process_id))
    return process_id.value == os.getpid()


def clamp_to_work_area(x: int, y: int, width: int, height: int) -> tuple[int, int]:
    """Keep a saved gadget position visible on the nearest monitor, including negative coordinates."""
    if not IS_WINDOWS:
        return max(4, x), max(4, y)

    work = work_area_for_rect(x, y, width, height)
    if (work.left, work.top, work.right, work.bottom) == (x, y, x + width, y + height):
        return x, y
    max_x = max(work.left, work.right - width)
    max_y = max(work.top, work.bottom - height)
    return max(work.left + 4, min(x, max_x - 4)), max(work.top + 4, min(y, max_y - 4))


def startup_file() -> Path:
    base = Path(os.getenv("APPDATA", str(Path.home())))
    return base / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "DesktopCalendar.vbs"


def is_autostart_enabled() -> bool:
    return startup_file().exists()


def product_autostart(executable: Path, enabled: bool | None = None) -> bool:
    """Maintain the released Startup filename for this portable installation."""
    from tempfile import NamedTemporaryFile
    executable = executable.resolve(strict=True)
    target = startup_file()
    header = 'Set shell = CreateObject("WScript.Shell")\n'
    command = header + f'shell.Run """{executable}""", 0, False\n'
    pyw = Path(os.getenv("SystemRoot", "C:\\Windows")) / "pyw.exe"
    legacy = header + f'shell.Run """{pyw}"" -3 ""{executable.parent / "_internal" / "app.py"}""", 0, False\n'
    if target.is_symlink():
        raise ValueError('自启快捷脚本是链接，请手动核对。')
    try:
        current = target.read_text(encoding='utf-16')
    except FileNotFoundError:
        if enabled:
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open('x', encoding='utf-16') as output:
                output.write(command)
        return bool(enabled)
    if current not in (command, legacy):
        raise ValueError('自启脚本指向其他位置，请先核对原安装。')
    if enabled is False:
        target.unlink()
        return False
    if current == legacy:
        with NamedTemporaryFile(dir=target.parent, delete=False, mode='w', encoding='utf-16') as output:
            output.write(command)
        staged = Path(output.name)
        try:
            staged.replace(target)
        finally:
            staged.unlink(missing_ok=True)
    return True


def set_autostart(enabled: bool, app_script: Path) -> None:
    target = startup_file()
    if enabled:
        target.parent.mkdir(parents=True, exist_ok=True)
        escaped = str(app_script.resolve()).replace('"', '""')
        pyw = str(Path(os.getenv("SystemRoot", "C:\\Windows")) / "pyw.exe").replace('"', '""')
        content = (
            'Set shell = CreateObject("WScript.Shell")\n'
            f'shell.Run """{pyw}"" -3 ""{escaped}""", 0, False\n'
        )
        target.write_text(content, encoding="utf-16")
    elif target.exists():
        target.unlink()
