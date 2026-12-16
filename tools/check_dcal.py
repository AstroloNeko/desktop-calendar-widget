"""Bounded packaged dcal probe on a synthetic Windows profile. No desktop or cloud."""
import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import Mock
from uuid import uuid4

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from desktop_calendar.bridge_runtime import BridgeRuntime
from desktop_calendar.tools_http import Endpoint
from desktop_calendar.open_tools import SCOPES


def memory(proc):
    class Counters(ctypes.Structure):
        _fields_ = [('cb',ctypes.c_uint32),('faults',ctypes.c_uint32),('values',ctypes.c_size_t*9)]
    c=Counters()
    c.cb=ctypes.sizeof(c)
    assert ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(int(proc._handle)),ctypes.byref(c),c.cb)
    return dict(peakWS=c.values[0],workingSet=c.values[1],privateBytes=c.values[8])


def probe(exe,root,development=False):
    flags=['--dev-profile'] if development else []
    profile=root/'DesktopCalendarDev'/'bridge-profile' if development else root/'DesktopCalendar'
    env=dict(os.environ,APPDATA=str(root),LOCALAPPDATA=str(root))
    provider=Mock()
    changes=[]
    messages=[]
    with BridgeRuntime(profile,changes.append,provider=provider) as runtime:
        api=Endpoint(runtime,messages.append)
        try:
            api.desktop('toolsAgent',dict(enabled=False))
            def grant(kind):
                return api.desktop('toolsGrant',dict(kind=kind,label='Smoke',scopes=list(set(SCOPES.values()))))['id']
            cli,mcp=grant('cli'),grant('mcp')
            def run(*args,rc=0):
                start=time.perf_counter()
                with subprocess.Popen([exe,*flags,'--client',cli,'--json',*args],stdout=-1,stderr=-1,env=env,
                                      creationflags=subprocess.CREATE_NO_WINDOW) as p:
                    try:
                        samples=[]
                        while p.poll() is None and time.perf_counter()-start<18:
                            try:
                                samples.append(memory(p))
                            except AssertionError:
                                break
                            time.sleep(.005)
                        out,err=p.communicate(timeout=2)
                    except subprocess.TimeoutExpired:
                        p.kill()
                        raise
                    assert p.returncode==rc,(p.returncode,out[:180],err[:300])
                    result=json.loads(out)
                    print('CLI',args[:2],round(1000*(time.perf_counter()-start)),
                          max(samples,key=lambda x:x['workingSet']),flush=True)
                    return result
            for _ in range(3):
                assert run('categories','list')['status']=='ok'
            op=uuid4().hex
            args=['events','create','--title','合成测试','--date','2026-12-16','--event-type','ddl','--operation-id',op]
            event=run(*args)['data']['id']
            assert run(*args)['data']['id']==event
            assert len(changes)==1
            assert run('memos','create','--content','private','--operation-id',uuid4().hex)['data']['undo'] is False
            for i in range(3):
                start=time.perf_counter()
                with subprocess.Popen([exe,*flags,'--client',mcp,'mcp'],stdin=-1,stdout=-1,stderr=-1,
                                      creationflags=subprocess.CREATE_NO_WINDOW,env=env) as p:
                    timer=threading.Timer(25,p.kill)
                    timer.start()
                    try:
                        def rpc(method,params,ident=1):
                            msg=dict(jsonrpc='2.0',method=method,params=params)
                            if ident: msg['id']=ident
                            p.stdin.write(json.dumps(msg).encode()+b'\n')
                            p.stdin.flush()
                            if ident:
                                line=p.stdout.readline()
                                if not line:
                                    raise RuntimeError(p.stderr.read()[:800])
                                frame=json.loads(line)
                                assert frame['id']==ident and frame['jsonrpc']=='2.0',frame
                                return frame['result']
                        rpc('initialize',dict(protocolVersion='2025-06-18',capabilities={},clientInfo=dict(name='probe',version='1')))
                        rpc('notifications/initialized',{},0)
                        tools=rpc('tools/list',{},2)['tools']
                        assert {t['name'] for t in tools}==set(SCOPES)|{'operations_get','operations_cancel'}
                        print('MCP ready',round(1000*(time.perf_counter()-start)),memory(p),flush=True)
                        if not i:
                            def call(name,**arguments):
                                return rpc('tools/call',dict(name=name,arguments=arguments),3)['structuredContent']
                            row=call('events_get',id=event)['data']
                            assert row['title']=='合成测试'
                            assert call('ddl_list',start='2026-12-16',end='2026-12-16')['data']['items']
                            key=uuid4().hex
                            assert call('events_complete',id=event,expectedRevision=row['revision'],operationId=key)['status']=='pending'
                            assert call('operations_cancel',operationId=key)['status']=='cancelled'
                            assert call('memos_create',content='private',operationId=uuid4().hex)['data']['undo'] is False
                            assert call('events_create',title='demo',date='2026-12-17',operationId=uuid4().hex)['status']=='committed'
                            assert call('operations_get',operationId=op)['error']['code']=='not_found'
                            api.desktop('toolsRevoke',dict(id=mcp))
                            assert call('categories_list')['error']['code']=='denied'
                            mcp=grant('mcp')
                        p.stdin.close()
                        assert p.wait(timeout=8)==0 and not p.stdout.read()
                    finally:
                        timer.cancel()
                        if p.poll() is None: p.kill()
            api.desktop('toolsRevoke',dict(id=cli))
            assert run('categories','list',rc=3)['error']['code']=='denied'
            assert not provider.mock_calls and len(changes)==2
        finally:
            api.close()


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as folder:
        probe(Path(sys.argv[1]).resolve(),Path(folder),'--dev-profile' in sys.argv)
