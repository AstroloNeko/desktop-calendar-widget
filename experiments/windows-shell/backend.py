"""Private child entry point. stdout is reserved for JSON-RPC frames."""
import argparse
from collections import deque
from contextlib import closing
import json
import os
from pathlib import Path
import sys
from threading import Condition, Lock, Thread

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from desktop_calendar.bridge_runtime import BridgeRuntime
from desktop_calendar.bridge_chat import AgentPanel, FIELDS as CHAT_FIELDS
from global_hotkey import saved_global_shortcuts

LIMIT = 1024 * 1024


def invalid_number(value):
    raise ValueError('invalid_json_number')


class LabNotifications:
    def remove(self, tag):
        pass

    def send(self, *args):
        raise RuntimeError('Native delivery disabled in bridge lab')


class ChangeOutput:
    """Keep pipe backpressure off the business owner. A gap invalidates the visible projection."""
    def __init__(self, emit):
        self.emit = emit
        self.pending = deque()
        self.condition = Condition()
        self.closed = False
        self.thread = Thread(target=self._write, daemon=True, name='bridge-change-output')

    def put(self, change):
        with self.condition:
            if self.closed:
                return
            if len(self.pending) >= 32:
                self.pending.clear()
                change = {**change, 'type':'invalidate', 'ids':[], 'first':None, 'last':None}
            self.pending.append(change)
            self.condition.notify()

    def _write(self):
        try:
            while True:
                with self.condition:
                    self.condition.wait_for(lambda: self.pending or self.closed)
                    if not self.pending:
                        return
                    change = self.pending.popleft()
                self.emit(dict(method='calendar.changed', params=change))
        except OSError:
            pass  # Parent closed the pipe; EOF on stdin ends the runtime.

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *args):
        with self.condition:
            self.closed = True
            self.condition.notify()
        self.thread.join(timeout=2)


def serve(directory, source, output, *, provider=None):
    lock = Lock()
    subscribed = False

    def emit(message):
        data = json.dumps(dict(jsonrpc='2.0', **message), ensure_ascii=False,
                          separators=(',', ':'), allow_nan=False).encode('utf8')
        if len(data) > LIMIT:
            raise ValueError('响应过大，请缩小查询范围')
        with lock:
            output.write(data + b'\n')
            output.flush()

    def notify(change):
        if subscribed:
            changes.put(change)

    with ChangeOutput(emit) as changes, BridgeRuntime(directory, notify, notification_backend=LabNotifications(), provider=provider) as runtime, closing(AgentPanel(runtime)) as chat:
        runtime.start_producers()
        hello = False
        while line := source.readline(LIMIT + 2):
            rid = None
            code = -32700
            try:
                if len(line) > LIMIT + 1 or not line.endswith(b'\n'):
                    emit(dict(id=None,error=dict(code=-32600,message='invalid_frame')))
                    return
                req = json.loads(line.decode('utf8'), parse_constant=invalid_number)
                code = -32600
                if (type(req) is not dict or req.get('jsonrpc') != '2.0'
                        or type(req.get('id')) is not int or not 0 < req['id'] <= 2**53-1
                        or not isinstance(req.get('method'), str)):
                    raise ValueError('invalid_request')
                rid, method, params = req['id'], req['method'], req.get('params', {})
                code = -32602
                if type(params) is not dict:
                    raise ValueError('invalid_params')
                if method == 'hello':
                    hello = subscribed = False
                    if type(params.get('version')) is not int or params != {'version':1}:
                        raise ValueError('incompatible_protocol')
                    hello = True
                    result = dict(version=1, assistantHotkey=runtime.executor(lambda: saved_global_shortcuts(runtime._store.settings)['assistant']),
                                  **runtime.request('health', {}))
                elif not hello:
                    raise ValueError('handshake_required')
                elif method == 'resources' and not params:
                    import ctypes
                    import time
                    from ctypes import wintypes
                    class Memory(ctypes.Structure):
                        _fields_ = [('cb', wintypes.DWORD), ('faults', wintypes.DWORD)] + [
                            (name, ctypes.c_size_t) for name in ('peak', 'rss', 'pagedPeak', 'paged',
                            'nonPagedPeak', 'nonPaged', 'pagefile', 'pagefilePeak')]
                    memory = Memory()
                    memory.cb = ctypes.sizeof(memory)
                    if not ctypes.windll.psapi.GetProcessMemoryInfo(
                            ctypes.c_void_p(-1), ctypes.byref(memory), memory.cb):
                        raise ctypes.WinError()
                    result = dict(pid=os.getpid(), workingSetKiB=memory.rss//1024,
                                  cpuSeconds=time.process_time())
                elif method in CHAT_FIELDS:
                    def reply(result, error, request_id=rid):
                        emit(dict(id=request_id,error=dict(code=-32000,message=error)) if error else
                             dict(id=request_id,result=result))
                    chat.submit(method,params,reply,lambda: emit(dict(method='agent.changed',params={})))
                    continue
                elif method == 'shutdown' and not params:
                    chat.close()
                    runtime.stop()
                    emit(dict(id=rid, result={'stopped':True}))
                    return
                else:
                    if method == 'subscribe' and not params:
                        subscribed = True
                    result = runtime.request(method, params)
                emit(dict(id=rid,result=result))
            except (BrokenPipeError, OSError):
                raise
            except Exception as exc:
                kind = getattr(exc, 'code', None)
                if kind == 'unknown_method':
                    code = -32601
                elif kind:
                    code = -32000
                elif not isinstance(exc, (ValueError, RecursionError)):
                    code = -32603
                emit(dict(id=rid, error=dict(code=code, message=kind or (
                    'internal_error' if code == -32603 else str(exc)[:200]))))


if __name__ == '__main__':
    cli = argparse.ArgumentParser()
    cli.add_argument('--profile', type=Path, required=True)
    cli.add_argument('--agent-fixture',action='store_true')
    args = cli.parse_args()
    provider = None
    if args.agent_fixture:
        sys.path.insert(0,str(Path(__file__).resolve().parent))
        from agent_fixture import AcceptanceProvider
        provider = AcceptanceProvider()
    # Includes accidental writes to fd 1 by libraries, not only Python print().
    with os.fdopen(os.dup(1), 'wb') as protocol:
        os.dup2(2, 1)
        serve(args.profile, sys.stdin.buffer, protocol,provider=provider)
