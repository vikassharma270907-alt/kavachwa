import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from auto_support import Worker, resolve_reviewer
from voice_bridge import enqueue_voice


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = str(Path(self.temp.name) / 'support.db')
        self.api = Mock()
        self.phone = '+12025550142'
        self.chat: dict = dict(phone_number=self.phone[1:], whatsapp_agent_uuid='agent', messages=[])
        self.contact: dict = dict(id='ad11f769-a433-4e28-a760-f8cc163faeaa', custom_fields={'city': 'Delhi'})
        self.api._find.return_value = self.contact
        self.writes = []

        def request(method, path, data=None):
            if method == 'GET':
                self.assertTrue(path.endswith(self.phone[1:]))
                return dict(results=[self.chat])
            self.assertEqual(method, 'PATCH')
            assert data is not None
            self.assertTrue(path.endswith(self.contact['id'] + '/'))
            self.writes.append(data)
            self.contact.update(data)

        self.api._request.side_effect = request
        self.start()
        self.add(0)
        self.worker.poll()
        self.assertFalse(self.writes)

    def start(self):
        self.worker = Worker(self.api, self.phone, 'agent', self.path)
        self.addCleanup(self.worker.db.close)

    def add(self, number, text='Delivery attempted but nobody came', role='user'):
        self.chat['messages'].append(dict(role=role, content=text, message_id=str(number),
                                          created_at=f'2026-12-20T10:00:{number:02d}'))

    @patch('auto_support.log')
    def test_late_processing_error_is_reported_once_even_if_delivered(self, log):
        self.add(1)
        self.worker.poll()
        log.reset_mock()
        self.add(2, 'Oops! Something went wrong while processing your message.', 'assistant')
        self.chat['messages'][-1]['delivery_status'] = 'delivered'
        self.worker.poll()
        self.worker.poll()
        log.assert_called_once_with('WhatsApp assistant', 'processing error', 'delivery', 'delivered')
        self.assertEqual(len(self.writes), 2)
        self.api.send.assert_not_called()

    @patch('auto_support.log')
    def test_transport_failure_separate_from_generated_text(self, log):
        self.add(1, 'hello')
        self.add(2, 'Aapki request mil gayi.', 'assistant')
        self.chat['messages'][-1]['delivery_status'] = 'delivery_failed'
        self.worker.poll()
        log.assert_called_once_with('WhatsApp assistant', 'text present', 'delivery', 'delivery_failed')
        self.assertFalse(self.writes)

    def test_assignment_and_readback(self):
        self.worker.reviewer = 'reviewer'
        self.add(1)
        self.worker.poll()
        self.assertNotIn('assignee', self.writes[0])
        self.assertEqual(self.writes[1]['assignee'], 'reviewer')
        self.assertEqual(self.worker.db.execute('SELECT step FROM requests').fetchone()[0], 'verified')
        self.contact['assignee'] = None
        with self.assertRaises(RuntimeError):
            self.worker.verify({'intent': 'delivery_dispute'}, 'Delivery review')

    def test_voice_progresses_during_whatsapp_failure(self):
        self.worker.reviewer = 'reviewer'
        db = self.worker.db
        self.assertEqual(enqueue_voice(db, self.phone, 'demo', 'Parcel nahi aaya'), 'queued')
        with patch.object(self.worker, 'intake', side_effect=RuntimeError('offline')):
            with self.assertRaisesRegex(RuntimeError, 'offline'):
                self.worker.poll()
        self.assertEqual([w['custom_fields']['request_stage'] for w in self.writes],
                         ['Received', 'Delivery review'])
        self.assertEqual(self.contact['assignee'], 'reviewer')
        self.api.verify.assert_called_once()
        row = db.execute("SELECT step, status FROM requests JOIN tasks USING(id) WHERE id='voice:demo'")
        self.assertEqual(tuple(row.fetchone()), ('verified', 'open'))
        self.api.send.assert_not_called()

    def test_intake_failure_leaves_unrelated_work_pending(self):
        for mid, intent in [('wa-1', 'delivery_dispute'), ('voice:human', 'human')]:
            with self.subTest(mid=mid):
                self.worker.desk.receive(dict(message_id=mid, phone=self.phone, text='help',
                                              intent=intent), 0)
                with patch.object(self.worker, 'intake', side_effect=ValueError), self.assertRaises(ValueError):
                    self.worker.poll()
                self.assertEqual(self.worker.db.execute(
                    'SELECT step FROM requests WHERE id=?', (mid,)).fetchone()[0], 'save')
        self.assertFalse(self.writes)
        self.api.verify.assert_not_called()
        self.api.send.assert_not_called()

    def test_voice_opt_out_blocks_outage_fallback(self):
        db = self.worker.db
        self.assertEqual(enqueue_voice(db, self.phone, 'demo', 'Parcel nahi aaya'), 'queued')
        self.assertEqual(enqueue_voice(db, self.phone, 'stop', 'STOP'), 'busy')
        with patch.object(self.worker, 'intake', side_effect=OSError), self.assertRaises(OSError):
            self.worker.poll()
        self.assertFalse(self.writes)
        self.api.verify.assert_not_called()
        self.api.send.assert_not_called()

    def test_preserve_other_owner(self):
        self.worker.reviewer = 'reviewer'
        self.contact['assignee'] = 'other'
        self.add(1)
        self.worker.poll()
        self.assertFalse(self.writes)

    def test_require_unique_staff(self):
        api = Mock()
        staff = dict(name='Demo User', id=self.contact['id'])
        for rows in ([], [staff, staff]):
            api._request.return_value = rows
            with self.assertRaises(ValueError):
                resolve_reviewer(api, 'Demo User')
        api._request.return_value = [staff]
        self.assertEqual(resolve_reviewer(api, 'Demo User'), staff['id'])

    def test_verified_replace_restart(self):
        self.add(1)
        self.worker.poll()
        self.worker.db.close()
        self.start()
        self.add(2, role='assistant')
        self.worker.poll()
        self.assertEqual(len(self.writes), 2)
        self.add(3)
        self.worker.poll()
        self.worker.poll()
        self.assertEqual(len(self.writes), 4)
        fields = self.contact['custom_fields']
        self.assertEqual(fields['request_id'], '3')
        self.assertEqual(fields['city'], 'Delhi')
        self.assertEqual(fields['request_stage'], 'Delivery review')
        self.assertEqual(self.worker.db.execute(
            "SELECT id FROM tasks WHERE status='open'").fetchone()[0], '3')
        self.api.send.assert_not_called()

    def test_stop_wins(self):
        self.add(1)
        self.add(2, 'STOP')
        self.worker.poll()
        self.add(3)
        self.worker.poll()
        self.assertEqual(self.contact['custom_fields']['request_stage'], 'Opted out')
        self.assertEqual(self.worker.db.execute('SELECT count(*) FROM tasks').fetchone()[0], 0)

    def test_refuse_unrelated_case(self):
        self.add(1)
        self.contact['custom_fields']['request_id'] = 'external'
        with self.assertRaises(RuntimeError):
            self.worker.poll()
        self.assertFalse(self.writes)

    def test_refuse_other_agent_or_sender(self):
        self.add(1)
        for field in ('phone_number', 'whatsapp_agent_uuid'):
            with patch.dict(self.chat, {field: 'wrong'}), self.assertRaises(ValueError):
                self.worker.poll()
        self.assertFalse(self.writes)

    def test_retry_readback_only(self):
        self.add(1)
        self.api.verify.side_effect = [RuntimeError(), None]
        with patch('auto_support.time.time', return_value=100):
            self.worker.poll()
        with patch('auto_support.time.time', return_value=105):
            self.worker.poll()
        self.assertEqual(self.api.verify.call_count, 2)
        self.assertEqual(len(self.writes), 2)

    def test_stop_with_changed_cms(self):
        self.add(1)
        self.worker.poll()
        self.contact['custom_fields']['request_stage'] = 'External'
        self.add(2, 'STOP')
        self.worker.poll()
        self.assertTrue(self.worker.db.execute('SELECT 1 FROM blocked').fetchone())
        self.assertFalse(self.worker.db.execute("SELECT 1 FROM tasks WHERE status='open'").fetchone())
        self.assertEqual(self.contact['custom_fields']['request_stage'], 'External')
