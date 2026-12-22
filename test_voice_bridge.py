import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from auto_support import Worker
from kipps import Kipps
from voice_bridge import enqueue_voice, voice_intent, ingest_kipps_call


class VoiceTests(unittest.TestCase):
    def test_spoken_perfect_tense(self):
        self.assertEqual(voice_intent("My parcel per delivery attempt is to be seen, "
                                      "but no one has come. Now what shall I do?"), 'delivery_dispute')
        self.assertEqual(voice_intent("No one has come to the party"), 'ignored')

    phone = '+12025550142'
    dispute = 'मेरा पार्सल डिलिवरी अटेम्प्टेड दिखा रहा है, कोई नहीं आया।'

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = str(Path(temp.name) / 'support.db')
        self.contact: dict = dict(id='ad11f769-a433-4e28-a760-f8cc163faeaa', custom_fields={'city': 'Delhi'})
        self.api = Mock()
        self.api._find.return_value = self.contact
        self.api._fields = Kipps._fields
        self.api.verify.side_effect = lambda event, stage: Kipps.verify(self.api, event, stage)

        def request(method, url, data=None):
            if method == 'GET':
                return dict(results=[dict(phone_number=self.phone, whatsapp_agent_uuid='wa',
                                          messages=[dict(role='user', content='Hi', message_id='base',
                                                         created_at='2026-12-20T12:00:00Z')])])
            self.assertEqual(method, 'PATCH')
            self.assertTrue(url.endswith(self.contact['id'] + '/'))
            assert data is not None
            self.contact.update(data)

        self.api._request.side_effect = request
        self.worker = Worker(self.api, self.phone, 'wa', path, reviewer='staff')
        self.addCleanup(self.worker.db.close)
        self.worker.poll()
        self.db = sqlite3.connect(path)
        self.addCleanup(self.db.close)

    def enqueue(self, key='call1', text=dispute):
        return enqueue_voice(self.db, self.phone, key, text)

    def test_worker_readback_and_dedup(self):
        self.assertEqual(self.enqueue(), 'queued')
        self.assertEqual(self.enqueue(), 'duplicate')
        self.worker.poll()
        self.assertEqual(self.enqueue(), 'duplicate')
        self.assertEqual(self.contact['assignee'], 'staff')
        self.assertEqual(self.contact['custom_fields'], dict(city='Delhi', request_id='voice:call1',
                         request_stage='Delivery review', request_text=self.dispute))
        self.assertEqual(self.db.execute('SELECT desk,status FROM tasks').fetchall(),
                         [('Delivery review', 'open')])
        step, payload = self.db.execute('SELECT step,payload FROM requests').fetchone()
        self.assertEqual(step, 'verified')
        self.assertFalse(json.loads(payload)['consent'])
        self.api.send.assert_not_called()

    def test_kipps_call_uses_only_customer_turns(self):
        body = {'transcript': [dict(role='assistant', content='stop'),
                               dict(role='user', content='Mera parcel'),
                               dict(role='user', content='koi nahi aaya')]}
        self.assertEqual(ingest_kipps_call(self.db, self.phone, 'v1', body), 'queued')
        self.worker.poll()
        self.assertEqual(self.contact['custom_fields']['request_text'], 'Mera parcel koi nahi aaya')
        self.assertEqual(self.contact['assignee'], 'staff')
        self.assertEqual(ingest_kipps_call(self.db, self.phone, 'v1', body), 'duplicate')

    def test_kipps_stop_and_empty_transcript(self):
        with self.assertRaises(ValueError):
            ingest_kipps_call(self.db, self.phone, 'v2', {})
        turns = [dict(role='assistant', content=self.dispute)]
        self.assertEqual(ingest_kipps_call(self.db, self.phone, 'v2', {'transcript': turns}), 'ignored')
        turns.extend([dict(role='user', content=self.dispute), dict(role='user', content='STOP')])
        self.assertEqual(ingest_kipps_call(self.db, self.phone, 'v2', {'transcript': turns}), 'queued')
        self.assertEqual(self.enqueue(), 'blocked')

    def test_ignore_small_talk_and_route_human(self):
        self.assertEqual(self.enqueue(text='Parcel kab aayega?'), 'ignored')
        self.assertEqual(self.enqueue(text='मुझे इंसान से बात करनी है'), 'queued')
        self.worker.poll()
        self.assertEqual(self.db.execute('SELECT desk FROM tasks').fetchone()[0], 'Supervisor')

    def test_do_not_interrupt_inflight(self):
        self.assertEqual(self.enqueue(), 'queued')
        self.assertEqual(self.enqueue('call2'), 'busy')
        self.assertEqual(self.enqueue('call3', 'स्टॉप'), 'busy')
        self.assertEqual(self.enqueue('call4'), 'blocked')
        self.assertEqual(self.db.execute('SELECT step FROM requests').fetchall(), [('save',)])
        self.worker.poll()
        self.assertEqual(self.enqueue('call3', 'स्टॉप'), 'queued')
        self.worker.poll()
        self.assertEqual(self.contact['custom_fields']['request_stage'], 'Opted out')

    def test_reject_wrong_caller_ambiguous_cursor_and_invalid_ids(self):
        with self.assertRaises(ValueError):
            enqueue_voice(self.db, '+12025550143', 'call1', self.dispute)
        for key in ('', 'a b', '../test', 'x'*181):
            with self.assertRaises(ValueError):
                self.enqueue(key)
        with self.db:
            self.db.execute("INSERT INTO inbound_cursor VALUES (?, 'other', 'now')", (self.phone,))
        with self.assertRaises(ValueError):
            self.enqueue()
        self.assertEqual(self.db.execute('SELECT count(*) FROM requests').fetchone()[0], 0)

    def test_transcripts(self):
        for text in ['Mera parcel nhi mila', 'Delivery attempted par koi nahi aaya',
                     'कोरियर वाला नही आया', 'Parcel nahi aaya, agent chahiye']:
            self.assertEqual(voice_intent(text), 'delivery_dispute')
        self.assertEqual(voice_intent('Parcel nahi mila. Stop calling'), 'stop')
        self.assertEqual(voice_intent('Agent se baat karni hai'), 'human')
        for text in (' ', 'a'*2001):
            with self.assertRaises(ValueError):
                voice_intent(text)
