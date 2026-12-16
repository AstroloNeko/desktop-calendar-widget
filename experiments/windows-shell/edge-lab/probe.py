"""Local IE-1 probe. No clicks. Only move over the three owned test windows."""
import ctypes as c
from ctypes import wintypes as w
import json
import os
import sys
import time

if not __debug__:
    raise RuntimeError('Safety checks require Python assertions')

u = c.windll.user32
u.SetThreadDpiAwarenessContext(c.c_void_p(-4))
u.GetForegroundWindow.restype = u.WindowFromPoint.restype = u.GetAncestor.restype = w.HWND
u.GetAncestor.argtypes = [w.HWND, w.UINT]
u.WindowFromPoint.argtypes = [w.POINT]
u.GetWindowThreadProcessId.argtypes = [w.HWND, c.POINTER(w.DWORD)]
u.GetWindowRect.argtypes = [w.HWND, c.POINTER(w.RECT)]


def cursor():
    p = w.POINT()
    assert u.GetCursorPos(c.byref(p))
    return p.x, p.y


def hit(x, y):
    return u.GetAncestor(u.WindowFromPoint(w.POINT(x, y)), 2)


original = cursor()
last = None
try:
    for line in sys.stdin:
        bg, strip, panel, dest = json.loads(line)
        owned = [u.GetAncestor(h, 2) for h in (bg, strip, panel)]
        bg, strip, panel = owned
        if last is None:
            for _ in range(60):
                if u.GetForegroundWindow() == bg:
                    break
                time.sleep(.05)
            print("owned", owned, "foreground", u.GetForegroundWindow(), file=sys.stderr)
        for hwnd in owned:
            pid = w.DWORD()
            u.GetWindowThreadProcessId(hwnd, c.byref(pid))
            assert pid.value == os.getppid()
        assert u.GetForegroundWindow() == bg, owned.index(u.GetForegroundWindow()) if u.GetForegroundWindow() in owned else -1
        rect = w.RECT()
        assert u.GetWindowRect(strip, c.byref(rect))
        edge = (rect.left + 2 if rect.left == 0 else rect.right - 3, (rect.top + rect.bottom) // 2)
        if dest == "edge":
            assert hit(edge[0] + (8 if rect.left == 0 else -8), edge[1]) == bg
        if dest:
            area = w.RECT()
            assert u.GetWindowRect(bg, c.byref(area))
            pt = edge if dest in ('edge', 'return') else ((area.left + area.right)//2, edge[1])
            assert hit(*pt) == dict(edge=strip, center=bg, **{'return':panel})[dest]
            assert last is None or cursor() == last
            assert u.SetCursorPos(*pt)
            last = pt
        samples = []
        for i in range(32):
            time.sleep(.02)
            assert cursor() == last and u.GetForegroundWindow() == bg, owned.index(u.GetForegroundWindow()) if u.GetForegroundWindow() in owned else -1
            samples.append(owned.index(hit(*edge)))
        print(json.dumps(dict(samples=samples, stripPx=rect.right-rect.left)), flush=True)
finally:
    if last and cursor() == last and u.GetForegroundWindow() == bg and hit(*original) in owned:
        u.SetCursorPos(*original)
