import unittest
from unittest.mock import patch
from uuid import uuid4

import test_time_runtime as fixture


class TimeMemos(unittest.TestCase):
    setUp = fixture.RuntimeTests.setUp
    runtime = fixture.RuntimeTests.runtime

    def test_faults_and_history(self):
        with self.runtime() as rt:
            cursor = fixture.RuntimeTests.add(self,rt)
            state = rt.request('memoState', {})
            base = dict(session=state['session'], epoch=state['epoch'], operation=uuid4().hex)
            p = dict(base, expectedRevision=0, content='private')
            with patch('desktop_calendar.storage.time_backup.validate_contents',side_effect=ValueError('bad')), self.assertRaises(ValueError):
                rt.request('memoCreate',p)
            self.assertEqual(rt.request('memoState',{}), state)
            def lost(db):
                db.commit()
                raise OSError('ack')
            with patch.object(rt.repo,'_commit',side_effect=lost):
                result = rt.request('memoCreate',p)
            self.assertTrue(rt.request('memoCreate',p)['replayed'])
            self.assertEqual(rt.request('memoReceipt',base)['id'],result['id'])
            with self.assertRaisesRegex(ValueError,'memo_conflict'):
                rt.request('memoCreate',dict(p,operation=uuid4().hex))
            self.assertEqual(rt.request('subscribe',{})['cursor'],cursor)
            rt.repo.undo(expected_revision=rt.repo.revision(),operation_id='undo',expected_operation='add')
            self.assertEqual(rt.request('memoState',{})['items'][0]['content'],'private')
        with self.runtime() as rt:
            with self.assertRaisesRegex(ValueError,'memo_stale_session'):
                rt.request('memoCreate',p)
            p.update(session=rt.request('memoState',{})['session'],operation=uuid4().hex,
                     id=result['id'],expectedRevision=1,content='edited')
            rt.request('memoUpdate',p)
            del p['content']
            rt.request('memoDelete',dict(p,operation=uuid4().hex,expectedRevision=2))
            self.assertEqual(rt.request('memoState',{})['items'],[])
