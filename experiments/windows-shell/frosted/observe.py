"""Read only the calling lab's HWND, composed client pixels or process tree."""
import ctypes as c
from ctypes import wintypes as w
import json
import os
import sys
import time

import psutil

parent = psutil.Process(os.getppid())


def usage():
    cpu = private = working = gpu_cpu = 0
    pids = []
    for proc in [parent, *parent.children(recursive=True)]:
        if proc.pid == os.getpid():
            continue
        try:
            info = proc.memory_info()
            ticks = sum(proc.cpu_times()[:2])
            if '--type=gpu-process' in proc.cmdline():
                gpu_cpu += ticks
            cpu += ticks
            private += info.private
            working += info.rss
            pids.append(proc.pid)
        except psutil.NoSuchProcess:
            pass
    return dict(t=time.monotonic(), cpu=cpu, private=private, working=working,
                gpu_process_cpu=gpu_cpu, pids=sorted(pids))


def observe():
    user = c.windll.user32
    user.SetProcessDpiAwarenessContext(c.c_void_p(-4))
    hwnd = w.HWND(int(sys.argv[1], 16))
    pid = w.DWORD()
    user.GetWindowThreadProcessId(hwnd, c.byref(pid))
    if pid.value != parent.pid:
        raise RuntimeError('foreign window')
    kind = c.c_int()
    hr = c.windll.dwmapi.DwmGetWindowAttribute(hwnd, 38, c.byref(kind), 4)
    result = dict(hr=hr, backdrop=kind.value, dpi=user.GetDpiForWindow(hwnd))
    if len(sys.argv) > 2:
        from PIL import ImageGrab
        rect, origin = w.RECT(), w.POINT()
        if not user.GetClientRect(hwnd, c.byref(rect)) or not user.ClientToScreen(hwnd, c.byref(origin)):
            raise RuntimeError('no client bounds')
        user.GetForegroundWindow.restype = w.HWND
        user.WindowFromPoint.restype = w.HWND
        def check():
            if user.GetForegroundWindow() != hwnd.value:
                raise RuntimeError('focus lost, refusing capture')
            for x in range(12, rect.right-12, 24):
                for y in range(12, rect.bottom-12, 24):
                    hit = w.HWND(user.WindowFromPoint(w.POINT(origin.x+x, origin.y+y)))
                    user.GetWindowThreadProcessId(hit, c.byref(pid))
                    if pid.value != parent.pid:
                        raise RuntimeError('occluded, refusing capture')
        check()
        image = ImageGrab.grab((origin.x+10, origin.y+10, origin.x+rect.right-10,
                                origin.y+rect.bottom-10), all_screens=True)
        check()
        image.save(sys.argv[2])
    return result


if sys.argv[1] == 'bench':
    samples = []
    for i in range(13):
        samples.append(usage())
        if i < 12:
            time.sleep(1)
    print(json.dumps(samples))
else:
    print(json.dumps(observe()))
