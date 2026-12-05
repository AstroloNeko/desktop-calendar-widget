"""Measure isolated packaged Tk and unpackaged Electron process trees on Windows."""
import argparse
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import psutil

USER = ctypes.windll.user32
CALLBACK = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def windows(pids):
    visible = []

    @CALLBACK
    def collect(hwnd, _):
        owner = wintypes.DWORD()
        USER.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        rect = wintypes.RECT()
        if owner.value in pids and USER.IsWindowVisible(hwnd) and USER.GetWindowRect(hwnd, ctypes.byref(rect)):
            if rect.right - rect.left > 250 and rect.bottom - rect.top > 250 and not USER.IsIconic(hwnd):
                visible.append((hwnd, (rect.left, rect.top, rect.right, rect.bottom)))
        return True

    USER.EnumWindows(collect, 0)
    return visible


def snapshot(root):
    rows = []
    for proc in [root, *root.children(recursive=True)]:
        try:
            mem = proc.memory_info()
            cpu = proc.cpu_times()
            rows.append(dict(pid=proc.pid, name=proc.name(), private_bytes=mem.private,
                             working_set=mem.rss, cpu_seconds=cpu.user + cpu.system))
        except psutil.NoSuchProcess:
            continue
    return rows


def residency(child, handle, args, sample):
    if args.cycles:
        for cycle in range(1, args.cycles + 1):
            USER.ShowWindow(handle, 0)
            if USER.IsWindowVisible(handle):
                raise RuntimeError('Test window remained visible after hide')
            time.sleep(0.5)
            sample('cycle_hidden', cycle=cycle)
            USER.ShowWindow(handle, 4)
            if not USER.IsWindowVisible(handle):
                raise RuntimeError('Test window remained hidden after show')
            time.sleep(0.5)
            sample('cycle_visible', cycle=cycle)

    USER.ShowWindow(handle, 0)
    if USER.IsWindowVisible(handle):
        raise RuntimeError('Test window remained visible before residency')
    start = time.perf_counter()
    duration = args.residency_minutes * 60
    for offset in [*range(0, duration, args.sample_interval), duration]:
        while time.perf_counter() < start + offset:
            if child.poll() is not None:
                raise RuntimeError('Test process quit during residency')
            time.sleep(min(1, max(0, start + offset - time.perf_counter())))
        sample('residency', target_seconds=offset)


def measure(args):
    USER.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    run = args.run.resolve()
    count = json.loads((run / 'fixture.json').read_text(encoding='utf-8'))['count']
    env = os.environ.copy()
    sandbox = run / (args.client + '-env')
    temp = run / 'electron-temp' if args.client == 'electron' else sandbox / 'Temp'
    for key, folder in dict(APPDATA=sandbox/'Roaming', LOCALAPPDATA=sandbox/'Local', TEMP=temp, TMP=temp).items():
        folder.mkdir(parents=True, exist_ok=True)
        env[key] = str(folder)
    env['SHELL_LAB_PYTHON'] = sys.executable
    prefix = [str(args.exe.resolve())]
    if args.client == 'electron':
        prefix += [str(args.app.resolve()), '--compact', '--agent-fixture', f'--fixture={count}']
        command = prefix
    else:
        command = prefix + ['--isolated-data-dir', str(run/'tk-profile')]
    output = run / (args.client + '-native.jsonl')
    with output.open('x', encoding='utf-8', buffering=1) as record, (run / (args.client + '.log')).open('xb') as log:
        start = time.perf_counter()
        child = subprocess.Popen(command, env=env, stdout=log, stderr=log)
        root = psutil.Process(child.pid)
        owned = {root}

        def emit(phase, **data):
            print(json.dumps(dict(phase=phase, elapsed_ms=1000*(time.perf_counter()-start), **data)), file=record)

        def sample(phase, **data):
            rows = snapshot(root)
            owned.update(root.children(recursive=True))
            emit(phase, processes=rows, **data)
            return {r['pid'] for r in rows}

        try:
            deadline = start + 45
            visible = []
            while time.perf_counter() < deadline and child.poll() is None:
                ids = {child.pid, *(p.pid for p in root.children(recursive=True))}
                visible = windows(ids)
                if visible:
                    break
                time.sleep(0.02)
            if not visible:
                raise RuntimeError('No visible test window')
            hwnd, rect = visible[0]
            handle = wintypes.HWND(hwnd)
            emit('first_visible_hwnd', rect=rect, dpi=USER.GetDpiForWindow(handle))
            time.sleep(2)
            if args.interaction_dir:
                from PIL import ImageGrab
                from perf002_pixels import bounds, read_config, require_top_level, run
                exchange = args.interaction_dir.resolve()
                exchange.mkdir(parents=True, exist_ok=False)
                USER.ShowWindow(handle, 5)
                USER.SetWindowPos(handle,wintypes.HWND(-1),0,0,0,0,0x0003)
                USER.SetForegroundWindow(handle)
                (exchange/'capture.request').touch()
                end = time.monotonic() + 600
                while time.monotonic() < end and child.poll() is None:
                    if (exchange/'finish.request').exists():
                        return
                    ids = sample('calibration')
                    candidates = windows(ids)
                    if not candidates:
                        time.sleep(0.5)
                        continue
                    foreground = USER.GetForegroundWindow()
                    active = next((candidate for candidate, _ in candidates if candidate==foreground),None)
                    if active is not None and (exchange/'capture.request').exists():
                        (exchange/'capture.request').unlink()
                        target = wintypes.HWND(active)
                        geometry = bounds(target)
                        left,top,right,bottom = geometry
                        try:
                            require_top_level(target,[(left+12,top+12),(right-12,bottom-12),
                                                       ((left+right)//2,(top+bottom)//2)])
                        except RuntimeError as error:
                            emit('calibration_rejected',reason=str(error))
                            continue
                        ImageGrab.grab(bbox=geometry,all_screens=True).save(exchange/'calibration.png')
                        (exchange/'geometry.json').write_text(json.dumps(dict(
                            rect=geometry,dpi=USER.GetDpiForWindow(wintypes.HWND(active)))),encoding='utf-8')
                    if active is not None and (exchange/'scenario.json').exists():
                        scenario = exchange/'scenario.json'
                        config = read_config(scenario)
                        scenario.rename(exchange/f"scenario-{time.perf_counter_ns()}.json")
                        run(active,config,emit)
                        if args.keep_calibrating:
                            end = time.monotonic() + 600
                            continue
                        if args.residency_minutes:
                            residency(child,wintypes.HWND(active),args,sample)
                        return
                    time.sleep(0.5)
                raise RuntimeError('Interaction calibration expired')
            if args.residency_minutes:
                residency(child, handle, args, sample)
                return
            for _ in range(6):
                sample('visible_idle')
                time.sleep(1)
            USER.ShowWindow(handle, 0)
            for _ in range(6):
                sample('hidden')
                time.sleep(1)
            USER.ShowWindow(handle, 4)
            if not USER.IsWindowVisible(handle):
                raise RuntimeError('Test window did not become visible again')
            sample('restored')
        finally:
            if child.poll() is None and args.client == 'electron':
                try:
                    subprocess.run(prefix + ['--lab-quit'], env=env, stdout=log, stderr=log, timeout=15)
                    child.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    emit('graceful_exit_timeout')
            if child.poll() is None:
                owned.update(root.children(recursive=True))
            # The packaged Tk app closes to its tray. The disposable sample has
            # no user records and the sampler owns only this launch's processes.
            survivors = [proc for proc in owned if proc.is_running()]
            if survivors:
                emit('terminate_owned', pids=[p.pid for p in survivors])
                for proc in survivors:
                    try:
                        proc.terminate()
                    except psutil.NoSuchProcess:
                        pass
                _, alive = psutil.wait_procs(survivors, timeout=5)
                if alive:
                    raise RuntimeError('Test processes still running: '+str([p.pid for p in alive]))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('client', choices=('tk', 'electron'))
    parser.add_argument('run', type=Path)
    parser.add_argument('exe', type=Path)
    parser.add_argument('--app', type=Path)
    parser.add_argument('--interaction-dir', type=Path)
    parser.add_argument('--keep-calibrating', action='store_true')
    parser.add_argument('--residency-minutes', type=int, choices=(30, 45, 60))
    parser.add_argument('--cycles', type=int, default=12)
    parser.add_argument('--sample-interval', type=int, default=30)
    args = parser.parse_args()
    if args.client == 'electron' and args.app is None:
        parser.error('--app is required for Electron')
    if args.cycles < 0 or args.sample_interval <= 0:
        parser.error('cycles must be nonnegative and sample interval must be positive')
    measure(args)
