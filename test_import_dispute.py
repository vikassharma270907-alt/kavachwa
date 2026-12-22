import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from import_dispute import fetch_event, run


class ImportTests(unittest.TestCase):
    def setUp(self):
        self.api = Mock()
        self.phone = '+12025550142'
        self.msg = 'Parcel marked attempted but nobody came'
        self.message = dict(content=self.msg, role='user', message_id='test-1',
                            created_at='2026-12-20T14:00:00+05:30')
        self.chat: dict = dict(phone_number=self.phone, whatsapp_agent_uuid='agent',
                         messages=[self.message])
        self.api._request.return_value = dict(results=[self.chat])
        self.api._find.return_value = dict(custom_fields={})

    def fetch(self):
        return fetch_event(self.api, self.phone, 'agent', self.msg)

    def test_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / 'support.db')
            event = self.fetch()
            run(self.api, event, path)
            self.api._find.return_value = dict(custom_fields=dict(
                request_id='test-1', request_text=self.msg, request_stage='Delivery review'))
            run(self.api, event, path)
            self.assertEqual(self.api.save.call_count, 2)
            self.api.send.assert_not_called()
            db = sqlite3.connect(path)
            try:
                self.assertEqual(db.execute('SELECT desk,status FROM tasks').fetchall(),
                                 [('Delivery review', 'open')])
            finally:
                db.close()

    def test_reject_later_stop(self):
        self.chat['messages'].append(dict(role='user', content='STOP', created_at='2026-12-20T09:00:00Z'))
        with self.assertRaises(ValueError):
            self.fetch()

    def test_closed_case(self):
        self.api._find.return_value = dict(custom_fields=dict(
            request_id='test-1', request_text=self.msg, request_stage='Closed'))
        with self.assertRaises(ValueError):
            run(self.api, self.fetch(), ':memory:')
        self.api.save.assert_not_called()

    def test_wrong_agent(self):
        self.chat['whatsapp_agent_uuid'] = 'other'
        with self.assertRaises(ValueError):
            self.fetch()
