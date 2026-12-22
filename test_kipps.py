import json
import os
import unittest
from unittest.mock import Mock, patch

from kipps import CONTACTS, TEMPLATES, Kipps
from workflow import Desk

EVENT = {"phone": "+12025550110", "message_id": "wa.1", "text": "Call me"}
ID = "da312d45-6920-44ff-87e8-befc05944f9c"


def reply(data, status=200):
    response = Mock(status=status)
    response.read.return_value = json.dumps(data).encode()
    return response


class AdapterTests(unittest.TestCase):
    def setUp(self):
        with patch.dict(os.environ, KIPPS_AUTHORIZATION="fake only", KIPPS_AGENT_UUID=ID,
                        KIPPS_TEMPLATE_1="first", KIPPS_TEMPLATE_2="second"):
            self.client = Kipps()
        connection = patch("kipps.http.client.HTTPSConnection")
        self.http = connection.start().return_value
        self.addCleanup(connection.stop)

    def test_support_readback_and_send_guard(self):
        with patch.dict(os.environ, {"KIPPS_AUTHORIZATION": "test"}, clear=True):
            api = Kipps(support_only=True)
            with self.assertRaises(RuntimeError):
                Kipps()
        with self.assertRaises(RuntimeError):
            api.send(EVENT, 1)
        self.http.request.assert_not_called()
        desk = Desk(":memory:", api, support_only=True)
        self.addCleanup(desk.db.close)
        event = EVENT | dict(intent="urgent", consent=True, text="Parcel attempted, nobody came")
        fields = dict(request_id="wa.1", request_stage="Delivery review", request_text=event["text"])
        row = dict(id=ID, phone_number=event["phone"], custom_fields={})
        self.http.getresponse.side_effect = [
            reply({"results": []}), reply(row, 201), reply({"results": [row]}), reply({}),
            reply({"results": [row]}), reply({"results": [row | dict(custom_fields=fields)]}),
        ]
        desk.receive(event, 0)
        for now in (0, 1, 2, 7, 9999):
            desk.tick(now)
        self.assertEqual(desk.db.execute("SELECT step FROM requests").fetchone()[0], "verified")
        self.assertEqual([c.args[0] for c in self.http.request.call_args_list],
                         ["GET", "POST", "GET", "PATCH", "GET", "GET"])

    def test_create(self):
        self.http.getresponse.side_effect = [
            reply({"results": [{"phone_number": "+120255501101"}]}),
            reply({"phone_number": EVENT["phone"]}, 201),
        ]
        self.client.save(EVENT, "received")
        search, create = self.http.request.call_args_list
        self.assertIn("search=12025550110", search.args[1])
        self.assertEqual(create.args[:2], ("POST", CONTACTS))
        self.assertEqual(create.args[3]["Authorization"], "fake only")
        self.assertEqual(json.loads(create.args[2]), {
            "phone_number": EVENT["phone"], "source": "WHATSAPP",
            "custom_fields": {"request_text": "Call me", "request_id": "wa.1",
                              "request_stage": "received"},
        })

    def test_merge_on_second_page(self):
        row = {"id": ID, "phone_number": "12025550110", "custom_fields": {"city": "Delhi"}}
        self.http.getresponse.side_effect = [
            reply({"results": [], "next": "page2"}), reply({"results": [row]}),
            reply({"phone_number": EVENT["phone"]}),
        ]
        self.client.save(EVENT, "queued")
        args = self.http.request.call_args.args
        self.assertEqual(args[:2], ("PATCH", CONTACTS + ID + "/"))
        fields = json.loads(args[2])["custom_fields"]
        self.assertEqual(fields["city"], "Delhi")
        self.assertEqual(fields["request_stage"], "queued")

    def test_unknown_fields_block_update(self):
        row = {"id": ID, "phone_number": EVENT["phone"], "custom_fields": ["unexpected"]}
        self.http.getresponse.return_value = reply({"results": [row]})
        with self.assertRaises(RuntimeError):
            self.client.save(EVENT, "queued")
        self.assertEqual(self.http.request.call_count, 1)

    def test_templates(self):
        self.http.getresponse.return_value = reply({"success": True})
        for number, name in enumerate(["first", "second"], 1):
            self.client.send(EVENT, number)
            args = self.http.request.call_args.args
            self.assertEqual(args[:2], ("POST", TEMPLATES))
            self.assertEqual(json.loads(args[2]), {
                "agent_uuid": ID, "to": EVENT["phone"], "template_name": name,
            })

    def test_failure_is_sanitized_and_never_retried(self):
        self.http.getresponse.side_effect = [
            reply({"detail": "sensitive"}, 503), TimeoutError("sensitive"),
            reply({"success": False, "detail": "sensitive"}),
        ]
        for index in range(3):
            with self.assertRaises(RuntimeError) as caught:
                self.client.send(EVENT, 1)
            self.assertNotIn("sensitive", str(caught.exception))
            self.assertEqual(self.http.request.call_count, index + 1)
