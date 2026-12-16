"""OI-1 synthetic lifecycle probe. Run from repo root, no real profiles."""
import sys, tempfile, os, socket, secrets, http.client, multiprocessing as mp
from pathlib import Path
from http.server import HTTPServer, BaseHTTPRequestHandler

def serve(folder, pipe):
    os.environ['APPDATA']=os.environ['LOCALAPPDATA']=folder
    sys.path[:0]=[str(Path.cwd()),str(Path.cwd()/'tests')]
    from desktop_calendar.bridge_runtime import BridgeRuntime
    from test_calendar_runtime import EphemeralProtection
    from unittest.mock import Mock
    model=Mock()
    changes=[]
    token=secrets.token_hex(32)
    with BridgeRuntime(Path(folder)/'profile', changes.append, provider=model, protector=EphemeralProtection()) as r:
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def do_POST(self):
                code=403
                if self.headers.get('Authorization')==token:
                    if self.path=='/write':
                        r.request('create',dict(date='2026-12-06',title='once',cursor=r.cursor(),operation='oi-probe-create'))
                        assert changes and not model.mock_calls
                        code=201
                    elif self.path=='/check':
                        assert r.request('receipt',dict(operation='oi-probe-create'))['committedRevision'] is not None
                        assert r._call(lambda:len(r._store.events))==1 and not model.mock_calls
                        code=200
                    elif self.path=='/stop': self.server.done=True; code=200
                self.send_response(code)
                self.end_headers()
        with HTTPServer(('127.0.0.1',0),Handler) as server:
            server.timeout=1
            server.done=False
            pipe.send((server.server_port,token))
            for _ in range(25):
                server.handle_request()
                if server.done: break

def post(port,key):
    def send(path):
        c=http.client.HTTPConnection('127.0.0.1',port,timeout=3)
        try:
            c.request('POST',path,headers={'Authorization':key})
            return c.getresponse().status
        except OSError: return 0
        finally: c.close()
    return send

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as folder:
        with socket.socket() as s:
            s.bind(('127.0.0.1',0))
            assert post(s.getsockname()[1],'')('/check')==0
        old=''
        for stage in ('crash','upgrade-stop','restart'):
            a,b=mp.Pipe()
            p=mp.Process(target=serve,args=(folder,b))
            p.start()
            try:
                assert a.poll(12)
                port,key=a.recv()
                call=post(port,key)
                assert post(port,old)('/check')==403
                if not old: assert call('/write')==201
                assert call('/check')==200
                if stage=='crash': p.terminate()
                else: assert call('/stop')==200
                p.join(6)
                assert not p.is_alive() and call('/check')==0
                if stage!='crash': assert p.exitcode==0
                old=key
                print(stage,'OK')
            finally:
                if p.is_alive(): p.terminate(); p.join(5)
