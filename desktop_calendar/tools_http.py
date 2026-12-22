"""Local v1 listener. Desktop controls are deliberately absent from the HTTP router."""
import hmac
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import secrets
from threading import Thread, Lock
import socket
import time

from desktop_calendar.open_tools import Tools, atomic, check, encode, ID


def mac(secret, data):
    return hmac.digest(bytes.fromhex(secret), data, 'sha256').hex()


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def setup(self):
        self.request.settimeout(3)
        super().setup()

    def do_POST(self):
        endpoint = self.server.endpoint
        try:
            check(self.headers.get_all('Host')==[f'127.0.0.1:{self.server.server_port}'])
            check('Origin' not in self.headers and 'Transfer-Encoding' not in self.headers)
            check(self.headers.get_all('Content-Type')==['application/json'])
            length, = self.headers.get_all('Content-Length',[])
            check(0<int(length)<=32768)
            raw = self.rfile.read(int(length))
            check(len(raw)==int(length))
            client = self.headers.get('X-Client','')
            check(ID.fullmatch(client))
            reply = endpoint.call(lambda:endpoint.route(self.path,client,self.headers,raw))
            data = encode(reply)
        except Exception:
            self.send_error(403)
            return
        self.send_response(200)
        self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.end_headers()
        self.wfile.write(data)


class Listener(HTTPServer):
    allow_reuse_address = False
    stopping = False
    active = None

    def process_request(self, request, address):
        with self.guard:
            if self.stopping:
                self.close_request(request)
                return
            self.active = request
        try:
            super().process_request(request,address)
        finally:
            with self.guard:
                self.active = None

    def handle_error(self,*args):
        pass


class Endpoint:
    def __init__(self,runtime,emit,*,time_protection=None):
        self.runtime = runtime
        if time_protection is None:
            self.call = runtime._call
            self.tools = Tools(runtime,emit)
            runtime._core.service.inference_enabled = lambda:self.tools.agent
        else:
            def call(fn):
                def owned():
                    runtime._ensure()
                    return fn()
                return runtime.executor(owned)
            self.call = call
            self.tools = call(lambda:Tools(runtime,emit,time_protection=time_protection))
        self.server = None
        self.challenges = {}
        if self.tools.grants:
            try:
                self.start()
            except OSError:
                self.close()

    def start(self):
        if self.server:
            return
        server = Listener(('127.0.0.1',0),Handler)
        server.guard = Lock()
        server.endpoint = self
        self.server = server
        self.tools.enabled = True
        self.thread = Thread(target=server.serve_forever,args=(.25,),daemon=True)
        self.thread.start()
        try:
            atomic(self.tools.path.with_name('tools-port'),str(server.server_port).encode())
        except OSError:
            self.close()
            raise

    def fence_restore(self, revision):
        # No external task can slip between the memo CAS and closing admission.
        def fence():
            if self.runtime._request('memoState', {})['revision'] != revision:
                raise ValueError('备忘录已变化，请重新核对')
            self.tools.enabled = False
        self.runtime._call(fence)
        self.close()

    def close(self):
        if self.server:
            self.tools.enabled = False
            with self.server.guard:
                self.server.stopping = True
                if self.server.active:
                    try:
                        self.server.active.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
            self.server.shutdown()
            self.server.server_close()
            self.thread.join()
            self.server = None
            self.challenges.clear()
            self.tools.pending.clear()

    def desktop(self,command,p):
        try:
            if command=='toolsGrant':
                self.start()
            result = self.call(lambda:self.tools.control(command,p))
            if command=='toolsState':
                result['listening'] = self.server is not None
            return result
        except Exception as exc:
            if isinstance(exc,ValueError) and str(exc)=='configuration_unavailable':
                raise ValueError('configuration_unavailable') from None
            raise ValueError('tools_control_failed') from None
        finally:
            if not self.tools.grants:
                self.close()

    def route(self,path,client,headers,raw):
        check(self.tools.enabled)
        grant = self.tools.grants[client]
        secret = grant['secret']
        now = time.monotonic()
        if path=='/tools/v1/challenge':
            nonce = json.loads(raw)['nonce']
            check(ID.fullmatch(nonce))
            self.challenges = {k:v for k,v in self.challenges.items() if v[1]>now}
            check(len(self.challenges)<128)
            challenge = secrets.token_hex(32)
            self.challenges[challenge]=(client,now+10)
            return dict(challenge=challenge,signature=mac(secret,('server:'+nonce+':'+challenge).encode()))
        check(path=='/tools/v1/call')
        challenge = headers['X-Challenge']
        owner,deadline = self.challenges.pop(challenge)
        check(client==owner and deadline>now)
        check(hmac.compare_digest(headers['X-Signature'],mac(secret,b'call:'+challenge.encode()+b':'+raw)))
        req = json.loads(raw)
        check(type(req) is dict and isinstance(req.get('requestId'),str) and len(req['requestId'])<=80)
        try:
            result = self.tools.invoke(client,req)
        except (ValueError,TypeError,KeyError,AttributeError) as exc:
            code = str(exc)
            allowed = {'denied','unsupported_version','stale_cursor','conflict','operation_conflict',
                       'not_found','busy','grant_full','result_too_large'}
            result = dict(status='error',error=dict(code=code if code in allowed else 'invalid_arguments'))
        except Exception:
            result = dict(status='unknown')
        result.update(version=1,requestId=req['requestId'])
        if isinstance(req.get('operationId'),str) and ID.fullmatch(req['operationId']):
            result['operationId']=req['operationId']
        return dict(result=result,signature=mac(secret,b'result:'+challenge.encode()+b':'+encode(result)))
