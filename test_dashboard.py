import http.client
import json
import unittest

from dashboard import LocalServer, Session


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.session = Session()
        self.addCleanup(lambda: self.session.desk.desk.db.close())

    def act(self, action, **kwargs):
        return self.session.act(dict(action=action, **kwargs))

    def test_replay_and_reminders(self):
        state = self.act('message', text='Aaj call karo', consent=True)
        self.assertEqual(state['stage'], 'Priority desk')
        self.assertEqual(state['pending'], 'first')
        replay = self.act('replay')
        self.assertEqual((replay['tasks'], replay['duplicates']), (1, 1))
        self.assertEqual(replay['history'][0]['detail'], 'duplicate')
        self.assertEqual(self.act('next')['minute'], 5)
        final = self.act('next')
        self.assertEqual((final['minute'], final['previews']), (65, 2))
        self.assertIsNone(final['pending'])
        self.assertEqual(self.act('close')['stage'], 'Closed')
        self.assertEqual(self.act('replay')['tasks'], 0)

    def test_only_boolean_true_grants_permission(self):
        for consent in (False, None, 1, 'true'):
            with self.subTest(consent=consent):
                state = self.act('message', text='Call me', consent=consent)
                self.assertFalse(state['consent'])
                self.assertIsNone(state['pending'])
                with self.assertRaises(ValueError):
                    self.act('next')

    def test_stop_then_reset(self):
        self.act('message', text='Please call me', consent=True)
        self.act('next')
        self.act('replay')
        state = self.act('stop')
        self.assertEqual((state['stage'], state['tasks']), ('Opted out', 0))
        self.assertIsNone(state['pending'])
        with self.assertRaises(ValueError):
            self.act('next')
        reset = self.act('reset')
        self.assertEqual(reset['history'], [])
        self.assertEqual((reset['minute'], reset['duplicates'], reset['previews']), (0, 0, 0))
        self.assertEqual(self.act('message', text='Call me')['tasks'], 1)

    def test_invalid_actions_do_not_start_a_session(self):
        for action in ('next', 'replay', 'close', 'stop', 'unknown', 'message'):
            with self.subTest(action=action), self.assertRaises(ValueError):
                self.act(action)
        self.assertEqual(self.act('state')['history'], [])


class DashboardHTTPTests(unittest.TestCase):
    def setUp(self):
        self.server = LocalServer(port=0)
        self.addCleanup(self.server.server_close)
        self.server.timeout = 2

    def request(self, path, body=None, **headers):
        # Queue the small request first so SQLite stays on its creating thread.
        client = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=3)
        try:
            client.request('GET' if body is None else 'POST', path, body, headers)
            self.server.handle_request()
            with client.getresponse() as response:
                return response.status, response.headers, response.read()
        finally:
            client.close()

    def test_dashboard_assets_and_private_paths(self):
        for path, mime in [('/', 'text/html'), ('/dashboard.css', 'text/css'),
                           ('/dashboard.js', 'text/javascript')]:
            status, headers, body = self.request(path)
            self.assertEqual(status, 200)
            self.assertEqual(headers.get_content_type(), mime)
            self.assertEqual(headers['Cache-Control'], 'no-store')
            self.assertTrue(body)
        self.assertEqual(self.request('/dashboard.py')[0], 404)
        self.assertEqual(self.request('/', Host='example.invalid')[0], 404)

    def test_local_actions_and_invalid_json(self):
        headers = {'Origin': 'http://' + self.server.host, 'Content-Type': 'application/json'}
        self.assertEqual(self.request('/practice', '{', **headers)[0], 400)
        data = json.dumps({'action': 'message', 'text': 'Call me today', 'consent': True})
        status, _, body = self.request('/practice', data, **headers)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['tasks'], 1)
        _, _, body = self.request('/practice', '{"action":"replay"}', **headers)
        self.assertEqual(json.loads(body)['duplicates'], 1)

    def test_cross_origin_post_denied(self):
        headers = {'Origin': 'http://example.invalid', 'Content-Type': 'application/json'}
        self.assertEqual(self.request('/practice', '', **headers)[0], 403)
