"""Operator console checks using only the in-memory rehearsal queue."""
import http.client
import json
import unittest

from operations import Queue, Server


class DemoFixture(unittest.TestCase):
    def setUp(self):
        self.queue = Queue.demo()
        self.addCleanup(self.queue.db.close)
        state = self.queue.snapshot()
        self.assertTrue(state['demo'])
        self.mid = next(c['id'] for c in state['cases']
                        if c['status'] == 'open' and c['verified'] and c['owner'])

    def case(self):
        return next(c for c in self.queue.snapshot()['cases'] if c['id'] == self.mid)


class ReviewTests(DemoFixture):
    def task_status(self):
        return self.queue.db.execute('SELECT status FROM tasks WHERE id=?',
                                     (self.mid,)).fetchone()[0]

    def test_worker_can_supersede_until_resolution(self):
        for status in ('assigned', 'in_progress', 'awaiting'):
            self.queue.advance(self.mid, status, 'Visit booked' if status == 'awaiting' else '')
            self.assertEqual(self.case()['status'], status)
            self.assertEqual(self.task_status(), 'open')
        token = self.case()['token']
        with self.queue.db:
            self.queue.db.execute("UPDATE tasks SET status='superseded' WHERE id=?", (self.mid,))
        with self.assertRaises(ValueError):
            self.queue.advance(self.mid, 'resolved', token=token)
        self.assertEqual(self.case()['status'], 'superseded')
        self.assertEqual(self.task_status(), 'superseded')

    def test_resolution_note_and_terminal_state(self):
        self.queue.advance(self.mid, 'assigned')
        self.queue.advance(self.mid, 'in_progress')
        with self.assertRaises(ValueError):
            self.queue.advance(self.mid, 'resolved', 'No customer approval')
        for note in ('', '   ', 'x' * 501):
            with self.subTest(note=note), self.assertRaises(ValueError):
                self.queue.advance(self.mid, 'awaiting', note)
        self.queue.advance(self.mid, 'awaiting', '  Visit verified  ')
        self.assertEqual(self.case()['note'], 'Visit verified')
        token = self.case()['token']
        self.assertTrue(token)
        with self.assertRaises(ValueError):
            self.queue.advance(self.mid, 'resolved')
        self.assertEqual(self.task_status(), 'open')
        self.queue.advance(self.mid, 'resolved', token=token)
        self.assertEqual(self.case()['status'], 'resolved')
        self.assertNotEqual(self.task_status(), 'open')
        for target in ('open', 'assigned', 'resolved'):
            with self.assertRaises(ValueError):
                self.queue.advance(self.mid, target, token=token)
        self.assertEqual(self.case()['note'], 'Visit verified')

    def test_rejected_proposal_can_be_replaced_but_old_reply_is_stale(self):
        self.queue.advance(self.mid, 'assigned')
        self.queue.advance(self.mid, 'in_progress')
        self.queue.advance(self.mid, 'awaiting', 'Visit booked')
        first = self.case()['token']
        self.queue.advance(self.mid, 'needs_review', token=first)
        self.assertEqual(self.case()['status'], 'needs_review')
        self.assertEqual(self.task_status(), 'open')
        with self.assertRaises(ValueError):
            self.queue.advance(self.mid, 'resolved', token=first)
        self.queue.advance(self.mid, 'awaiting', 'x' * 500)
        second = self.case()['token']
        self.assertTrue(second)
        self.assertNotEqual(first, second)
        for target in ('resolved', 'needs_review'):
            with self.assertRaises(ValueError):
                self.queue.advance(self.mid, target, token=first)
        self.assertEqual(self.case()['status'], 'awaiting')
        self.queue.advance(self.mid, 'resolved', token=second)
        self.assertEqual(self.task_status(), 'resolved')

    def test_opt_out_blocks_pending_replies(self):
        self.queue.advance(self.mid, 'assigned')
        self.queue.advance(self.mid, 'in_progress')
        self.queue.advance(self.mid, 'awaiting', 'Delivery completed')
        token = self.case()['token']
        with self.queue.db:
            self.queue.db.execute('INSERT INTO blocked VALUES (?)', (self.queue.phone,))
        for target in ('resolved', 'needs_review'):
            with self.assertRaises(ValueError):
                self.queue.advance(self.mid, target, token=token)
        self.assertEqual(self.task_status(), 'open')

    def test_cannot_skip_stages_or_repeat_assignment(self):
        for target in ('resolved', 'in_progress', 'invalid'):
            with self.assertRaises(ValueError):
                self.queue.advance(self.mid, target, 'Skip')
        with self.assertRaises(ValueError):
            self.queue.advance('missing', 'assigned')
        self.assertEqual(self.case()['status'], 'open')
        self.queue.advance(self.mid, 'assigned')
        with self.assertRaises(ValueError):
            self.queue.advance(self.mid, 'assigned')
        self.assertEqual(self.case()['status'], 'assigned')

    def test_unverified_case_is_read_only(self):
        with self.queue.db:
            self.queue.db.execute("UPDATE requests SET step='verify' WHERE id=?", (self.mid,))
        self.assertFalse(self.case()['verified'])
        with self.assertRaises(ValueError):
            self.queue.advance(self.mid, 'assigned')


class QueueHTTPTests(DemoFixture):
    def setUp(self):
        super().setUp()
        self.server = Server(self.queue)
        self.addCleanup(self.server.server_close)
        self.server.timeout = 2
        self.headers = {'Origin': f'http://127.0.0.1:{self.server.server_port}',
                        'Content-Type': 'application/json', 'X-Desk': '1'}
        self.payload = json.dumps(dict(id=self.mid, status='assigned', note=''))

    def request(self, path='/queue', body=None, **headers):
        # Serve on the thread that created the SQLite connection.
        client = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=3)
        try:
            client.request('GET' if body is None else 'POST', path, body, headers)
            self.server.handle_request()
            with client.getresponse() as response:
                return response.status, response.headers, response.read()
        finally:
            client.close()

    def test_private_data_and_files(self):
        status, headers, body = self.request()
        self.assertEqual(status, 200)
        self.assertEqual(headers['Cache-Control'], 'no-store')
        self.assertTrue(json.loads(body)['demo'])
        for case in json.loads(body)['cases']:
            self.assertNotIn('phone', case)
            self.assertNotIn('payload', case)
        self.assertGreaterEqual(self.request(Host='example.invalid')[0], 400)
        for path in ('/support.db', '/.env.kipps.xml', '/operations.py'):
            self.assertGreaterEqual(self.request(path)[0], 400)

    def test_rejected_posts_leave_queue_unchanged(self):
        for override in ({'Origin': 'https://example.invalid'}, {'X-Desk': '0'},
                         {'Content-Type': 'text/plain'}, {'Host': 'example.invalid'}):
            with self.subTest(override=override):
                self.assertGreaterEqual(self.request(body=self.payload,
                                                     **(self.headers | override))[0], 400)
        for body in ('{', '[]', '{}'):
            self.assertIn(self.request(body=body, **self.headers)[0], (400, 409))
        self.assertEqual(self.case()['status'], 'open')

    def test_local_post_then_stale_replay(self):
        status, _, body = self.request(body=self.payload, **self.headers)
        self.assertEqual(status, 200)
        updated = next(c for c in json.loads(body)['cases'] if c['id'] == self.mid)
        self.assertEqual(updated['status'], 'assigned')
        self.assertEqual(self.request(body=self.payload, **self.headers)[0], 409)

    def test_http_confirmation_requires_matching_token(self):
        def post(target, **fields):
            data = json.dumps(dict(id=self.mid, status=target, **fields))
            status, _, body = self.request(body=data, **self.headers)
            return status, json.loads(body)

        self.assertEqual(post('assigned')[0], 200)
        self.assertEqual(post('in_progress')[0], 200)
        status, state = post('awaiting', note='Delivery approved')
        self.assertEqual(status, 200)
        token = next(c['token'] for c in state['cases'] if c['id'] == self.mid)
        self.assertEqual(post('resolved')[0], 409)
        self.assertEqual(post('resolved', token='wrong')[0], 409)
        self.assertEqual(post('resolved', token=token)[0], 200)
        self.assertEqual(post('resolved', token=token)[0], 409)
        self.assertEqual(self.case()['status'], 'resolved')
