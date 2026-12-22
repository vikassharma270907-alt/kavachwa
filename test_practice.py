import unittest

from practice import Practice


class PracticeTests(unittest.TestCase):
    def setUp(self):
        self.session = Practice()
        self.addCleanup(self.session.desk.db.close)

    def test_escalation_cancels_remaining_reminder_even_with_permission(self):
        desk = self.session
        desk.message('Please call me today', True)
        desk.advance()
        self.assertEqual(desk.message('I need a human', True), 'human / queued')
        self.assertIn('Supervisor | Open tasks: 1', desk.status())
        self.assertEqual(desk.advance(), 'No reminder scheduled.')
        self.assertEqual(len(desk.api.messages), 1)

    def test_two_different_reminders_then_no_more(self):
        desk = self.session
        desk.message('Call me tomorrow', True)
        self.assertIn('+5 min', desk.advance())
        self.assertIn('+65 min', desk.advance())
        self.assertEqual(desk.advance(), 'No reminder scheduled.')
        self.assertEqual(len(desk.api.messages), 2)
        self.assertNotEqual(desk.api.messages[0][1], desk.api.messages[1][1])
        self.assertIn('Open tasks: 1', desk.status())
        before = desk.status()
        self.assertEqual(desk.replay(), 'duplicate')
        self.assertEqual(desk.status(), before)

    def test_closed_request_stays_closed_on_replay_but_accepts_new_id(self):
        desk = self.session
        request = 'Aaj call karo'
        desk.message(request, True)
        desk.close_task()
        self.assertEqual(desk.replay(), 'duplicate')
        self.assertIn('Closed | Open tasks: 0', desk.status())
        self.assertEqual(desk.advance(), 'No reminder scheduled.')
        self.assertEqual(desk.message(request, True), 'urgent / queued')
        self.assertIn('Priority desk | Open tasks: 1', desk.status())
        self.assertIn('+5 min', desk.advance())

    def test_resolution_cancels_previews_without_blocking_future_requests(self):
        desk = self.session
        desk.message('Please call me', True)
        self.assertEqual(desk.message('ठीक हो गया'), 'resolved / queued')
        self.assertIn('Closed | Open tasks: 0', desk.status())
        self.assertEqual(desk.advance(), 'No reminder scheduled.')
        self.assertEqual(desk.message('Please call me'), 'callback / queued')

    def test_invalid_text_does_not_replace_last_request(self):
        desk = self.session
        self.assertEqual(desk.replay(), 'No message to replay.')
        desk.message('Call me', True)
        before = desk.status()
        for text in ('   ', 'x' * 2001):
            with self.assertRaises(ValueError):
                desk.message(text)
            self.assertEqual(desk.replay(), 'duplicate')
            self.assertEqual(desk.status(), before)

    def test_close_between_reminders(self):
        desk = self.session
        self.assertEqual(desk.message('Please call me today', True), 'urgent / queued')
        self.assertEqual(desk.replay(), 'duplicate')
        self.assertIn('+5 min', desk.advance())
        desk.close_task()
        self.assertIn('Closed | Open tasks: 0', desk.status())
        self.assertEqual(desk.advance(), 'No reminder scheduled.')
        self.assertEqual(len(desk.api.messages), 1)
        self.assertEqual(desk.close_task(), 'No open task.')

    def test_permission_is_per_request(self):
        desk = self.session
        desk.message('Please call me today', True)
        desk.message('Please call me tomorrow')
        self.assertIn('Open tasks: 1', desk.status())
        self.assertEqual(desk.advance(), 'No reminder scheduled.')

    def test_stop_blocks_further_messages(self):
        desk = self.session
        desk.message('Please call me', True)
        desk.message('STOP')
        self.assertIn('blocked', desk.message('Please call me', True))
        self.assertIn('Opted out', desk.status())
        self.assertEqual(desk.advance(), 'No reminder scheduled.')
