import json
from unittest import TestCase
from unittest.mock import Mock
from uuid import uuid4

from confirmation import Confirmation, decision
from operations import Queue


class TestConfirmation(TestCase):
    def setUp(self):
        q = self.q = Queue.demo()
        self.addCleanup(q.db.close)
        self.mid = q.snapshot()['cases'][0]['id']
        event = json.loads(q.rows()[0]['payload'])
        q.simulated = False
        api = self.api = Mock()
        q.api = api
        q.reviewer = 'owner'
        self.contact: dict = dict(id=str(uuid4()), assignee=q.reviewer, custom_fields=dict(
            request_stage='Delivery review', request_text=event['text'], request_id=self.mid, city='Delhi'))
        api._find.return_value = self.contact
        self.messages = [dict(role='user', created_at='2026-01-01T01:00:00Z', content='Hi', message_id='1')]
        q.db.execute('CREATE TABLE inbound_cursor(phone,agent,stamp)')
        q.db.execute('INSERT INTO inbound_cursor VALUES (?,?,?)',(q.phone,'agent',self.messages[0]['created_at']))
        q.db.commit()
        self.calls = []

        def request(method, path, data=None):
            if method == 'GET':
                return dict(results=[dict(phone_number=q.phone,whatsapp_agent_uuid='agent',messages=self.messages)])
            self.calls.append(method)
            if method == 'PATCH':
                assert data is not None
                self.contact.update(data)
            return {}
        api._request.side_effect = request
        q.transport = Confirmation(api,q.phone,'agent',q.reviewer,'approved')
        q.advance(self.mid, 'assigned')
        q.advance(self.mid, 'in_progress')

    def propose(self):
        self.q.advance(self.mid,'awaiting','Visit completed')
        return self.q.snapshot()['cases'][0]['token']

    def answer(self, text):
        self.messages.append(dict(role='user',created_at='2099-02-02T00:00:00Z',content=text,message_id='2'))
        self.q.poll()

    def test_closed_only_after_verified_patch(self):
        token = self.propose()
        with self.assertRaises(ValueError):
            self.q.advance(self.mid,'resolved',token=token)
        self.api.verify.side_effect = RuntimeError('offline')
        with self.assertRaises(RuntimeError):
            self.answer('HAAN ' + token)
        self.assertEqual(self.q.snapshot()['cases'][0]['status'],'confirmed')
        self.q.poll()
        self.assertEqual(self.q.snapshot()['cases'][0]['status'],'resolved')
        self.assertEqual(self.calls,['POST','PATCH'])
        self.assertEqual(self.contact['custom_fields']['request_stage'],'Closed')
        self.assertEqual(self.contact['custom_fields']['city'],'Delhi')

    def test_negative(self):
        self.answer('NAHI '+self.propose())
        self.assertEqual(self.q.snapshot()['cases'][0]['status'],'needs_review')
        self.assertEqual(self.calls,['POST'])

    def test_unrelated(self):
        self.propose()
        self.answer('YES')
        self.assertEqual(self.q.snapshot()['cases'][0]['status'],'awaiting')
        self.assertEqual(self.calls,['POST'])

    def test_disabled(self):
        self.q.transport = None
        with self.assertRaises(ValueError):
            self.propose()
        self.assertEqual(self.calls,[])

    def test_uncertain_no_resend(self):
        assert self.q.transport
        self.q.transport.send = Mock(side_effect=RuntimeError())
        self.propose()
        with self.assertRaises(ValueError):
            self.propose()
        self.assertEqual(self.q.snapshot()['cases'][0]['status'],'uncertain')
        self.q.transport.send.assert_called_once()

    def test_decline_and_ambiguous(self):
        for text in ('YES', 'no', 'YES CODE?', 'yes CODE but no', 'YES WRONG', 'STOP'):
            self.assertIsNone(decision(text,'CODE'))

    def test_owner_change_blocks_patch(self):
        token = self.propose()
        self.contact['assignee']='another'
        with self.assertRaises(ValueError):
            self.answer('YES '+token)
        self.assertEqual(self.calls,['POST'])

    def test_confirmation_then_thanks(self):
        code = self.propose()
        self.messages.append(dict(role='user',created_at='2099-01-01T00:00:00Z',
                                  content='YES '+code,message_id='prior'))
        self.answer('Thanks!')
        self.assertEqual(self.calls,['POST','PATCH'])

    def test_later_rejection(self):
        code = self.propose()
        self.messages.append(dict(role='user',created_at='2099-01-01T00:00:00Z',
                                  content='YES '+code,message_id='prior'))
        self.answer('NO '+code)
        self.assertEqual(self.calls,['POST'])
        self.assertEqual(self.q.snapshot()['cases'][0]['status'],'needs_review')

    def test_fast_reply_during_send(self):
        code = self.propose()
        self.q.db.execute("UPDATE confirmation_events SET stamp=9999999999 WHERE stage='awaiting'")
        self.q.db.commit()
        self.answer('YES '+code)
        self.assertEqual(self.calls,['POST','PATCH'])
