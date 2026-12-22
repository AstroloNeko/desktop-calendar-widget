import io
import json
import unittest
from unittest.mock import patch
from uuid import uuid4

import dcal
from desktop_calendar import dcal_client as client
from desktop_calendar.open_tools import SCOPES


class Output(io.StringIO):
    def reconfigure(self, **kwargs):
        pass


class DcalTests(unittest.TestCase):
    def test_tools(self):
        self.assertEqual(set(dcal.TOOLS),set(SCOPES)|{'operations_get','operations_cancel'})
        self.assertEqual([t for t in dcal.TOOLS if t.startswith('memos')],['memos_create'])

    def test_time_write_cli(self):
        start = dict(local='2027-01-01T12:00',zone='UTC')
        end = dict(local='2027-01-01T13:00',zone='UTC')
        op = uuid4().hex
        with patch('sys.stdout',Output()),patch.object(dcal,'call',return_value=dict(status='pending')) as invoke:
            self.assertEqual(dcal.main(['--client','a','time','create','--title','block',
                '--start',json.dumps(start),'--end',json.dumps(end),'--availability','busy',
                '--deadline-at-end','true','--operation-id',op,'--json']),6)
            invoke.assert_called_once_with('a','cli','time_create',dict(title='block',start=start,end=end,
                availability='busy',deadlineAtEnd=True,operationId=op),False)
            self.assertTrue({'time_create','time_move'} <= client.WRITES)

    def test_time_cli(self):
        with patch('sys.stdout',Output()),patch.object(dcal,'call',return_value=dict(status='ok')) as invoke:
            self.assertEqual(dcal.main(['--client','a','time','range','--start','2027-01-01',
                '--stop','2027-01-08','--zone','UTC','--limit','3','--json']),0)
            invoke.assert_called_once_with('a','cli','time_range',dict(start='2027-01-01',
                stop='2027-01-08',zone='UTC',limit=3),False)

    def test_cli(self):
        for status,code in [('unknown',7),('pending',6),('expired',4),('cancelled',0),('grant_full',8),('denied',3)]:
            with self.subTest(status=status),patch('sys.stdout',Output()) as out,patch('sys.stderr',Output()),patch.object(dcal,'call') as invoke:
                invoke.return_value=client.failure(status) if status in ('grant_full','denied') else dict(status=status)
                op=uuid4().hex
                self.assertEqual(dcal.main(['--client','a','events','update','--id','1','--expected-revision','rev',
                    '--patch','{"title":"test"}','--operation-id',op,'--json']),code)
                invoke.assert_called_once_with('a','cli','events_update',dict(id='1',expectedRevision='rev',
                    patch=dict(title='test'),operationId=op),False)
                self.assertEqual(json.loads(out.getvalue()),invoke.return_value)

    def test_dev_profile_is_explicit(self):
        with patch('sys.stdout',Output()),patch.object(dcal,'call',return_value=dict(status='ok')) as invoke:
            self.assertEqual(dcal.main(['--dev-profile','--client','a','categories','list']),0)
            invoke.assert_called_once_with('a','cli','categories_list',{},True)

    def test_update_blocks_stdio_before_sdk(self):
        with patch('desktop_calendar.updates.update_state.update_in_progress',return_value=True), \
                patch('sys.stdout',Output()) as out, patch('sys.stderr',Output()), patch.object(dcal,'serve') as serve:
            self.assertEqual(dcal.main(['--client','a','mcp']),5)
            serve.assert_not_called()
            self.assertEqual(out.getvalue(),'')
            self.assertEqual(dcal.main(['--client','a','--json','categories','list']),5)
            self.assertEqual(json.loads(out.getvalue()),client.failure('unavailable'))

    def test_secret_and_replay(self):
        owner=uuid4().hex
        op=uuid4().hex
        secret='1'*64
        args=dict(operationId=op,content='sensitive')
        credential=dict(client=owner,version=1,kind='cli',secret=secret)
        with patch.object(client,'UserProtection') as protection,patch.object(client,'exchange') as send, \
                patch.object(client.Path,'is_file',return_value=True),patch.object(client.Path,'read_bytes',return_value=b''), \
                patch.object(client.Path,'read_text',return_value='45678'):
            protection.return_value.decrypt.return_value=client.encode(credential)
            self.assertEqual(client.call(owner,'mcp','memos_create',args),client.failure('denied'))
            send.assert_not_called()
            send.return_value=dict(challenge='a'*64,signature='invalid')
            self.assertEqual(client.call(owner,'cli','memos_create',args),client.failure('denied'))
            self.assertNotIn('sensitive',str(send.call_args))
            send.reset_mock()
            def exchange(port,route,headers,body):
                if route=='challenge':
                    nonce=json.loads(body)['nonce']
                    challenge='a'*64
                    proof=client.hmac.digest(bytes.fromhex(secret),f'server:{nonce}:{challenge}'.encode(),'sha256')
                    return dict(challenge=challenge,signature=proof.hex())
                raise TimeoutError
            send.side_effect=exchange
            self.assertEqual(client.call(owner,'cli','memos_create',args),dict(status='unknown',operationId=op))
            self.assertEqual(send.call_count,2)
