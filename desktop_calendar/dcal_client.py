"""Shared dcal client. Never import the desktop Runtime or open calendar data."""
import hashlib
import hmac
import http.client
import json
import os
from pathlib import Path
import re
import secrets

from desktop_calendar.user_protection import UserProtection

WRITES = {'time_create', 'time_move', 'events_create', 'events_update', 'events_complete', 'memos_create'}
IDENTIFIER = re.compile('[0-9a-f]{32}')
EXIT = {'invalid_arguments': 2, 'unsupported_version': 2, 'denied': 3, 'conflict': 4,
        'stale_cursor': 4, 'operation_conflict': 4, 'not_found': 4, 'expired': 4,
        'unavailable': 5, 'busy': 5, 'pending': 6, 'unknown': 7, 'grant_full': 8}


def encode(data):
    return json.dumps(data, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def failure(code):
    return dict(status='error', error=dict(code=code))


def exchange(port, route, headers, body):
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=12)
    try:
        conn.request('POST', '/tools/v1/' + route, body, headers)
        response = conn.getresponse()
        if response.status == 403:
            raise PermissionError
        if response.status != 200:
            raise OSError
        return json.loads(response.read(2**20))
    finally:
        conn.close()


def call(client, kind, method, arguments, development=False):
    args = arguments.copy()
    request = dict(version=1, requestId=secrets.token_hex(16), method=method, args=args)
    write = method in WRITES
    if write:
        op = args.pop('operationId', None)
        if not isinstance(op, str) or not IDENTIFIER.fullmatch(op):
            return failure('invalid_arguments')
        request['operationId'] = op
    sent = False
    try:
        if not IDENTIFIER.fullmatch(client):
            return failure('denied')
        body = encode(request)
        if len(body) > 32768:
            return failure('invalid_arguments')
        profile = (Path(os.environ['LOCALAPPDATA']) / 'DesktopCalendarDev' / 'bridge-profile'
                   if development else Path(os.environ['APPDATA']) / 'DesktopCalendar')
        root = profile / 'ai-assistant'
        file = root / f'tools-{client}.dpapi'
        if not file.is_file():
            return failure('denied')
        credential = json.loads(UserProtection().decrypt(file.read_bytes()))
        if (credential['version'], credential['kind'], credential['client']) != (1, kind, client):
            return failure('denied')
        key = bytes.fromhex(credential['secret'])
        port = int((root / 'tools-port').read_text('ascii'))
        if not 1 <= port <= 65535:
            return failure('unavailable')

        def sign(data):
            return hmac.new(key, data, hashlib.sha256).hexdigest()

        nonce = secrets.token_hex(16)
        headers = {'Content-Type': 'application/json', 'X-Client': client}
        proof = exchange(port, 'challenge', headers, encode(dict(nonce=nonce)))
        challenge = proof['challenge']
        if not re.fullmatch('[0-9a-f]{64}', challenge) or not hmac.compare_digest(
                proof['signature'], sign(f'server:{nonce}:{challenge}'.encode())):
            return failure('denied')
        headers['X-Challenge'] = challenge
        headers['X-Signature'] = sign(f'call:{challenge}:'.encode() + body)
        sent = True
        reply = exchange(port, 'call', headers, body)
        result = reply['result']
        if (not hmac.compare_digest(reply['signature'], sign(f'result:{challenge}:'.encode() + encode(result)))
                or result['requestId'] != request['requestId'] or result['version'] != 1
                or (write and result['operationId'] != op)):
            raise OSError
        return result
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException, RecursionError) as exc:
        # Once dispatched, an unauthenticated failure cannot prove non-commit.
        if write and sent:
            return dict(status='unknown', operationId=op)
        return failure('denied' if isinstance(exc, PermissionError) else 'unavailable')
