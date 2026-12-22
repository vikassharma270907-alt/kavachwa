"""Kipps.AI Contacts and WhatsApp adapter. Only the workflow may retry."""
import http.client
import json
import os
from urllib.parse import urlencode
from uuid import UUID

CONTACTS = "/api/v1/contacts/contacts/"
TEMPLATES = "/integrations/external/whatsapp/send-template/"


class Kipps:
    def __init__(self, *, support_only=False):
        def setting(name):
            value = os.getenv(name, "").strip()
            if not value:
                raise RuntimeError(f"Missing {name}")
            return value

        self.authorization = setting("KIPPS_AUTHORIZATION")
        self.agent = "" if support_only else setting("KIPPS_AGENT_UUID")
        self.templates = {} if support_only else {i: setting(f"KIPPS_TEMPLATE_{i}") for i in (1, 2)}

    def _request(self, method, path, data=None, *, expect_list=False):
        # A fixed host and no redirect handling keep credentials on Kipps.
        conn = http.client.HTTPSConnection("backend.kipps.ai", timeout=10)
        try:
            body = json.dumps(data).encode() if data is not None else None
            conn.request(method, path, body, {
                "Authorization": self.authorization,
                "Content-Type": "application/json",
                "Accept": "application/json",
            })
            response = conn.getresponse()
            if not 200 <= response.status < 300:
                raise RuntimeError(f"Kipps HTTP {response.status}")
            result = json.loads(response.read())
            if expect_list:
                if not isinstance(result, list) or not all(isinstance(r, dict) for r in result):
                    raise RuntimeError("Expected a Kipps list")
                return result
            if not isinstance(result, dict) or result.get("error") or result.get("errors") \
                    or result.get("success") is False or result.get("status") in ("failed", "error"):
                raise RuntimeError("Kipps rejected request or returned unexpected data")
            return result
        except (OSError, http.client.HTTPException, ValueError):
            raise RuntimeError("Kipps connection or response failure") from None
        finally:
            conn.close()

    def _find(self, phone):
        # Search can also match names and tags. Never update a partial match.
        digits = phone.removeprefix("+")
        matches = []
        for page in range(1, 11):
            query = urlencode({"search": digits, "page": page, "page_size": 100})
            result = self._request("GET", CONTACTS + "?" + query)
            if not isinstance(result, dict):
                raise RuntimeError("Invalid Kipps search response")
            rows = result.get("results")
            if not isinstance(rows, list):
                raise RuntimeError("Invalid Kipps contact list")
            for row in rows:
                if not isinstance(row, dict) or not isinstance(row.get("phone_number"), str):
                    raise RuntimeError("Invalid Kipps contact")
                if row["phone_number"].removeprefix("+") == digits:
                    matches.append(row)
            if not result.get("next"):
                break
        else:
            raise RuntimeError("Kipps contact search incomplete")
        if len(matches) > 1:
            raise RuntimeError("Multiple Kipps contacts for phone")
        return matches[0] if matches else None

    @staticmethod
    def _fields(event, stage):
        return {
            "request_text": event["text"],
            "request_stage": stage,
            "request_id": event["message_id"],
        }

    def verify(self, event, stage):
        row = self._find(event["phone"])
        stored = row.get("custom_fields") if row else None
        if not isinstance(stored, dict) or any(
            stored.get(k) != v for k, v in self._fields(event, stage).items()
        ):
            raise RuntimeError("CMS readback mismatch")

    def save(self, event, stage):
        phone = event["phone"]
        row = self._find(phone)
        fields = self._fields(event, stage)
        if row is None:
            return self._request("POST", CONTACTS, {
                "phone_number": phone, "source": "WHATSAPP", "custom_fields": fields,
            })
        existing = row.get("custom_fields")
        if not isinstance(existing, dict):
            raise RuntimeError("Cannot safely merge Kipps custom fields")
        try:
            contact_id = UUID(str(row.get("id")))
        except ValueError:
            raise RuntimeError("Invalid Kipps contact ID") from None
        return self._request("PATCH", f"{CONTACTS}{contact_id}/",
                             {"custom_fields": existing | fields})

    def send(self, event, number):
        if not self.templates:
            raise RuntimeError("Outbound messaging disabled")
        return self._request("POST", TEMPLATES, {
            "agent_uuid": self.agent,
            "to": event["phone"],
            "template_name": self.templates[number],
        })
