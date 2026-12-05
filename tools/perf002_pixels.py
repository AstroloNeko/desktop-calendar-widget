"""Shared native interaction clock for PERF-002. Operates only owned windows."""
import ctypes
from ctypes import wintypes
import hashlib
import json
import time

from PIL import ImageGrab

USER = ctypes.windll.user32
USER.WindowFromPoint.argtypes = (wintypes.POINT,)
USER.WindowFromPoint.restype = wintypes.HWND
USER.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
USER.GetAncestor.restype = wintypes.HWND
USER.GetForegroundWindow.restype = wintypes.HWND
USER.LoadCursorW.argtypes = (wintypes.HINSTANCE,ctypes.c_void_p)
USER.LoadCursorW.restype = wintypes.HANDLE


class CursorInfo(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('flags', wintypes.DWORD),
                ('cursor', wintypes.HANDLE), ('point', wintypes.POINT)]


def grip_path(hwnd, origin, scan, delta):
    left, right, y = scan
    horizontal = USER.LoadCursorW(None,ctypes.c_void_p(32644))
    for x in range(left,right+1,3):
        point = client_point(origin,(x,y))
        require_top_level(hwnd,[point])
        USER.SetCursorPos(*point)
        time.sleep(.024)
        info = CursorInfo(size=ctypes.sizeof(CursorInfo))
        if USER.GetCursorInfo(ctypes.byref(info)) and info.cursor==horizontal:
            return [[x+round(delta*i/8),y] for i in range(9)]
    return []


def bounds(hwnd):
    rect = wintypes.RECT()
    if not USER.GetWindowRect(hwnd, ctypes.byref(rect)):
        raise ctypes.WinError()
    return rect.left, rect.top, rect.right, rect.bottom


def require_top_level(hwnd, points):
    if USER.GetForegroundWindow() != hwnd.value:
        raise RuntimeError('The isolated window lost foreground')
    for x, y in points:
        hit = USER.WindowFromPoint(wintypes.POINT(x, y))
        if USER.GetAncestor(hit, 2) != hwnd.value:
            raise RuntimeError(f'Coordinate is outside the isolated window: {(x, y)}')


def client_point(origin, point):
    return origin[0] + point[0], origin[1] + point[1]


def capture(box):
    image = ImageGrab.grab(bbox=box, all_screens=True)
    return hashlib.blake2s(image.tobytes()).hexdigest()


def gesture(hwnd, origin, points):
    absolute = [client_point(origin, point) for point in points]
    require_top_level(hwnd, absolute)
    USER.SetCursorPos(*absolute[0])
    time.sleep(0.12)
    require_top_level(hwnd, absolute)
    start = time.perf_counter()
    USER.mouse_event(2, 0, 0, 0, 0)
    try:
        for point in absolute[1:]:
            require_top_level(hwnd, [point])
            USER.SetCursorPos(*point)
            time.sleep(0.016)
    finally:
        USER.mouse_event(4, 0, 0, 0, 0)
    return start, time.perf_counter()


def run(hwnd, config, emit):
    hwnd = wintypes.HWND(hwnd)
    box = bounds(hwnd)
    x, y, right, bottom = box
    if [right-x, bottom-y] != config['window_px'] or USER.GetDpiForWindow(hwnd) != config['dpi']:
        raise RuntimeError(f'Geometry or DPI differs from the calibrated scenario: {box}')
    for case in config['cases']:
        left, top, r, b = case['roi']
        roi = x+left, y+top, x+r, y+b
        corners = [roi[:2], (roi[2]-1,roi[3]-1)]
        warmup = case.get('warmup',2)
        for index in range(case['count'] + warmup):
            widths = case.get('resize_widths')
            if not widths:
                if 'grip_scan' in case:
                    points = grip_path(hwnd,(x,y),case['grip_scan'],case['delta']*(-1 if index%2 else 1))
                    if not points:
                        emit('interaction_invalid',case=case['name'],index=index,warmup=index<warmup,
                             reason='grip_not_found')
                        continue
                else:
                    points = case['gestures'][index % len(case['gestures'])]
                require_top_level(hwnd,[client_point((x,y),points[0]),*corners])
                USER.SetCursorPos(*client_point((x,y),points[0]))
            time.sleep(0.15)
            require_top_level(hwnd,corners)
            baseline = capture(roi)
            if capture(roi) != baseline:
                emit('interaction_invalid',case=case['name'],index=index,warmup=index<warmup,
                     reason='unstable_baseline')
                continue
            if widths:
                start = time.perf_counter()
                sizes = widths if index % 2 == 0 else reversed(widths[:-1])
                for width in sizes:
                    require_top_level(hwnd,corners)
                    if not USER.SetWindowPos(hwnd,None,0,0,width,bottom-y,0x0016):
                        raise ctypes.WinError()
                    time.sleep(.016)
                released = time.perf_counter()
            else:
                start, released = gesture(hwnd,(x,y),points)
            hashes = []
            previous = baseline
            last_change = first_change = None
            deadline = released + 2.5
            while time.perf_counter() < deadline:
                require_top_level(hwnd,corners)
                tick = capture(roi)
                now = time.perf_counter()
                hashes.append([1000*(now-start),tick])
                if tick != previous:
                    if first_change is None:
                        first_change = now
                    last_change = now
                    previous = tick
                if last_change is not None and now-last_change >= 0.12:
                    break
            emit('interaction', case=case['name'], index=index, warmup=index<warmup,
                 dpi=config['dpi'], rect=box, roi=roi, start_clock=start,
                 release_ms=1000*(released-start), trace=hashes,
                 first_change_ms=None if first_change is None else 1000*(first_change-start),
                 stable_change_ms=None if last_change is None else 1000*(last_change-start),
                 stable=last_change is not None and now-last_change>=0.12)


def read_config(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))
