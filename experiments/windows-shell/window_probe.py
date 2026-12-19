"""One-shot native adapter. Only the calling Electron process owns the target."""
import ctypes as c
from ctypes import wintypes as w
import json
import os
import sys


def bind(lib, name, result, *args):
    fn = getattr(lib, name)
    fn.restype = result
    fn.argtypes = args
    return fn


def inspect_window(command, hwnd):
    user = c.WinDLL("user32", use_last_error=True)
    handle = w.HWND
    owner = bind(user, "GetWindowThreadProcessId", w.DWORD, handle, c.POINTER(w.DWORD))
    visible = bind(user, "IsWindowVisible", w.BOOL, handle)
    foreground = bind(user, "GetForegroundWindow", handle)
    adjacent = bind(user, "GetWindow", handle, handle, w.UINT)
    position = bind(user, "SetWindowPos", w.BOOL, handle, handle, c.c_int, c.c_int,
                    c.c_int, c.c_int, w.UINT)
    find = bind(user, "FindWindowExW", handle, handle, handle, w.LPCWSTR, w.LPCWSTR)
    callback = c.WINFUNCTYPE(w.BOOL, handle, w.LPARAM)
    enum = bind(user, "EnumWindows", w.BOOL, callback, w.LPARAM)
    shell = bind(user, "GetShellWindow", handle)
    dpi = bind(user, "GetDpiForWindow", w.UINT, handle)
    style = bind(user, "GetWindowLongW", w.LONG, handle, c.c_int)
    reg = bind(user, "RegisterWindowMessageW", w.UINT, w.LPCWSTR)

    def verify():
        pid = w.DWORD()
        if not owner(hwnd, c.byref(pid)) or pid.value != os.getppid():
            raise ValueError("Target is stale or belongs to another process")

    verify()
    if command == "edge-safe":
        # Fail closed for presentations, exclusive games and borderless fullscreen.
        state = c.c_int()
        query = bind(c.WinDLL("shell32"), "SHQueryUserNotificationState",
                     c.c_long, c.POINTER(c.c_int))
        fg = foreground()
        if not fg or query(c.byref(state)) != 0:
            return dict(allowed=False, reason='unavailable')

        def decision(ok, reason):
            if foreground() != fg:
                return dict(allowed=False, reason='foreground_changed', state=state.value)
            return dict(allowed=ok, reason=reason, state=state.value)

        if state.value not in (2, 5):
            return decision(False, 'system_protected')
        cls = c.create_unicode_buffer(128)
        if not bind(user, "GetClassNameW", c.c_int, handle, w.LPWSTR, c.c_int)(fg, cls, len(cls)):
            return decision(False, 'class_unavailable')
        if cls.value in ("Progman", "WorkerW"):
            # Explorer itself can trigger QUNS_BUSY. Never trust class names
            # alone or extend the exception to another app under the pointer.
            desktop = shell()
            if not desktop:
                return decision(False, 'no_shell')
            if fg != desktop:
                shell_pid, fg_pid = w.DWORD(), w.DWORD()
                if not (owner(desktop, c.byref(shell_pid)) and owner(fg, c.byref(fg_pid))
                        and shell_pid.value and shell_pid.value == fg_pid.value
                        and find(fg, None, "SHELLDLL_DefView", None)):
                    return decision(False, 'unverified_shell')
            if state.value == 2:
                point = w.POINT()
                if not bind(user, "GetCursorPos", w.BOOL, c.POINTER(w.POINT))(c.byref(point)):
                    return decision(False, 'cursor_unavailable')
                hit = bind(user, "WindowFromPoint", handle, w.POINT)(point)
                if not hit or bind(user, "GetAncestor", handle, handle, w.UINT)(hit, 2) != fg:
                    return decision(False, 'busy_not_desktop')
            return decision(True, 'desktop')
        if state.value != 5:
            return decision(False, 'busy')
        rect = w.RECT()
        if not bind(user, "GetWindowRect", w.BOOL, handle, c.POINTER(w.RECT))(fg, c.byref(rect)):
            return decision(False, 'rect_unavailable')

        class Info(c.Structure):
            _fields_ = [("size", w.DWORD), ("monitor", w.RECT),
                        ("work", w.RECT), ("flags", w.DWORD)]

        monitor = bind(user, "MonitorFromWindow", handle, handle, w.DWORD)(fg, 2)
        info = Info()
        info.size = c.sizeof(info)
        if not bind(user, "GetMonitorInfoW", w.BOOL, handle, c.POINTER(Info))(monitor, c.byref(info)):
            return decision(False, 'monitor_unavailable')
        m = info.monitor
        covers = (rect.left <= m.left and rect.top <= m.top and
                  rect.right >= m.right and rect.bottom >= m.bottom)
        return decision(not covers, 'fullscreen' if covers else 'window')
    if command == "material":
        # DWMWA_SYSTEMBACKDROP_TYPE confirms configuration, not visible blur.
        read = bind(c.WinDLL("dwmapi"), "DwmGetWindowAttribute", w.LONG,
                    handle, w.DWORD, c.POINTER(c.c_int), w.DWORD)
        kind = c.c_int()
        hr = read(hwnd, 38, c.byref(kind), c.sizeof(kind))
        verify()
        return dict(hr=hr, backdrop=kind.value)
    if command not in ("snapshot", "compact-style", "desktop", "raise"):
        raise ValueError("Unknown action")
    host = None

    @callback
    def visit(window, unused):
        nonlocal host
        if find(window, None, "SHELLDLL_DefView", None):
            host = window
            return False
        return True

    if not enum(visit, 0) and not host:
        raise c.WinError(c.get_last_error())
    source = "DefView" if host else "GetShellWindow"
    host = host or shell()
    fmt = lambda value: hex(value or 0)
    result = dict(hwnd=fmt(hwnd), host=fmt(host), hostSource=source,
                  foregroundBefore=fmt(foreground()), calls=[])

    def place(after, label):
        verify()
        # Same Z bands as win_integration. Always preserve actual activation.
        flags = 0x213  # NOMOVE | NOSIZE | NOACTIVATE | NOOWNERZORDER
        ok = position(hwnd, after, 0, 0, 0, 0, flags)
        error = 0 if ok else c.get_last_error()
        result["calls"].append(dict(after=label, flags=hex(flags), ok=bool(ok), error=error))
        return ok

    if command == "compact-style":
        set_style = bind(user, "SetWindowLongW", w.LONG, handle, c.c_int, w.LONG)
        verify()
        c.set_last_error(0)
        previous = set_style(hwnd, -20, (style(hwnd, -20) | 0x80) & ~0x40000)
        if not previous and c.get_last_error():
            raise c.WinError(c.get_last_error())
        verify()
        ok = position(hwnd, None, 0, 0, 0, 0, 0x37)  # FRAMECHANGED, NOZORDER, NOACTIVATE
        result["calls"].append(dict(action="tool-window", ok=bool(ok),
                                    error=0 if ok else c.get_last_error()))
    elif command == "desktop" and visible(hwnd) and foreground() != hwnd and place(-2, "HWND_NOTOPMOST"):
        prev = adjacent(host, 3) if host else None
        if prev != hwnd and foreground() != hwnd:
            place(prev or 1, fmt(prev) if prev else "HWND_BOTTOM")
    elif command == "raise" and foreground() == hwnd and place(-2, "HWND_NOTOPMOST"):
        if foreground() == hwnd:
            place(0, "HWND_TOP")
    verify()
    return dict(result, foreground=fmt(foreground()), visible=bool(visible(hwnd)),
                dpi=dpi(hwnd), exStyle=fmt(style(hwnd, -20) & 0xffffffff),
                above=fmt(adjacent(hwnd, 3)), below=fmt(adjacent(hwnd, 2)),
                hostAbove=fmt(adjacent(host, 3)) if host else None,
                taskbarCreated=reg("TaskbarCreated"))


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ['--instance-guard']:
            from desktop_calendar.updates.update_state import reserve_application
            with reserve_application():
                print(json.dumps({"ready": True}), flush=True)
                sys.stdin.buffer.read(1)  # Parent closes stdin at exit, including a crash.
        elif getattr(sys,'frozen',False) and sys.argv[1:] in (['--startup-status'],['--startup-enable'],['--startup-disable']):
            from pathlib import Path
            from win_integration import product_autostart
            exe = Path(sys.executable).resolve().parents[3] / 'DesktopCalendar.exe'
            enabled = {'--startup-status':None,'--startup-enable':True,'--startup-disable':False}[sys.argv[1]]
            print(json.dumps({'enabled':product_autostart(exe,enabled)}))
        else:
            print(json.dumps(inspect_window(sys.argv[1], int(sys.argv[2], 16))))
    except Exception as exc:
        print(json.dumps({"error": str(exc), "winerror": getattr(exc, "winerror", None)}))
        sys.exit(1)
