import http.client
import json
import tempfile
import threading
import unittest
from unittest.mock import Mock

from demo import SAMPLE, Simulator
from server import create_server
from workflow import Desk


class Tests(unittest.TestCase):
    def setUp(self):
        self.api = Simulator()
        self.d = Desk(':memory:', self.api)
        self.addCleanup(self.d.db.close)

    def step(self):
        return self.d.db.execute('SELECT step FROM requests ORDER BY rowid DESC').fetchone()[0]

    def run_to_first(self, **changes):
        self.d.receive(SAMPLE | changes, 0)
        for t in (0, 1, 301):
            self.d.tick(t)

    def test_dispute_replaces_callback_and_suppresses_reminders(self):
        self.run_to_first()
        dispute = SAMPLE | dict(message_id="report", text="Parcel attempted but nobody came, call me today")
        self.assertEqual(self.d.receive(dispute, 302), "queued")
        self.assertEqual(self.d.receive(dispute, 303), "duplicate")
        for now in (303, 304, 9999):
            self.d.tick(now)
        self.assertEqual(self.api.contacts[SAMPLE["phone"]][1], "Delivery review")
        tasks = self.d.db.execute("SELECT desk FROM tasks WHERE status='open'")
        self.assertEqual([row[0] for row in tasks], ["Delivery review"])
        self.assertEqual(len(self.api.messages), 1)

    def test_opt_out_overrides_dispute(self):
        self.run_to_first(intent="delivery_dispute", text="STOP, nobody came for delivery")
        self.assertEqual(self.d.receive(SAMPLE | dict(message_id="later"), 302), "blocked")
        self.assertFalse(self.api.messages)

    def test_support_never_schedules_and_failed_verification_only_retries_reads(self):
        api = Mock()
        api.verify.side_effect = RuntimeError("stale")
        desk = Desk(":memory:", api, support_only=True)
        self.addCleanup(desk.db.close)
        desk.receive(SAMPLE, 0)
        for now in (0, 1, 2, 7, 17, 9999):
            desk.tick(now)
        self.assertEqual(api.save.call_count, 2)
        self.assertEqual(api.verify.call_count, 3)
        api.send.assert_not_called()
        self.assertEqual(desk.db.execute("SELECT step FROM requests").fetchone()[0], "review")

    def test_timing_and_duplicate(self):
        self.run_to_first()
        self.assertEqual(self.d.receive(SAMPLE, 302), 'duplicate')
        self.assertEqual(self.api.contacts[SAMPLE['phone']][1], 'Priority desk')
        self.d.tick(3900)
        self.assertEqual(len(self.api.messages), 1)
        self.d.tick(3901)
        self.d.tick(9999)
        self.assertEqual(len(self.api.messages), 2)
        self.assertEqual(self.d.db.execute('SELECT count(*) FROM tasks').fetchone()[0], 1)

    def test_stop(self):
        self.run_to_first()
        self.d.receive(SAMPLE | dict(message_id='2', text='STOP'), 302)
        for t in (302, 303, 4000):
            self.d.tick(t)
        self.assertEqual(len(self.api.messages), 1)
        self.assertEqual(self.d.receive(SAMPLE | dict(message_id='3'), 4001), 'blocked')

    def test_no_consent(self):
        self.run_to_first(consent='true')
        self.assertEqual(self.step(), 'done')
        self.assertFalse(self.api.messages)

    def test_cms_recovery(self):
        self.api.save = Mock(side_effect=[TimeoutError(), None, None])
        self.d.receive(SAMPLE, 0)
        for t in (0, 4):
            self.d.tick(t)
        self.assertFalse(self.d.db.execute('SELECT * FROM tasks').fetchall())
        for t in (5, 6, 306):
            self.d.tick(t)
        self.assertEqual(len(self.api.messages), 1)

    def test_cms_outage(self):
        self.api.save = Mock(side_effect=RuntimeError())
        self.d.receive(SAMPLE, 0)
        for t in (0, 5, 15, 100):
            self.d.tick(t)
        self.assertEqual(self.api.save.call_count, 3)
        self.assertEqual(self.step(), 'review')
        self.assertFalse(self.api.messages)

    def test_ambiguous_send(self):
        self.api.send = Mock(side_effect=TimeoutError())
        self.run_to_first()
        self.d.tick(9000)
        self.api.send.assert_called_once()
        self.assertEqual(self.step(), 'review')

    def test_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            path = folder + '/test.db'
            d = Desk(path, self.api)
            d.receive(SAMPLE, 0)
            with d.db:
                d.db.execute("UPDATE requests SET step='sending1'")
            d.db.close()
            d = Desk(path, self.api)
            self.assertEqual(d.receive(SAMPLE, 1), 'duplicate')
            self.assertEqual(d.db.execute('SELECT step FROM requests').fetchone()[0], 'review')
            d.db.close()

    def test_http(self):
        token = 'x' * 32
        with create_server(self.d, token, 0) as server:
            def post(body, secret):
                conn = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=3)
                conn.request('POST', '/request', json.dumps(body), {'Authorization':'Bearer '+secret})
                result.append(conn.getresponse().status)
                conn.close()
            result = []
            for body, key in [(SAMPLE,'bad'), ({},token), (SAMPLE,token), (SAMPLE,token)]:
                thread = threading.Thread(target=post, args=(body, key))
                thread.start()
                server.handle_request()
                thread.join()
            self.assertEqual(result, [401,400,202,200])
