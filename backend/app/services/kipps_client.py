"""Kipps.AI API client: workflow triggers and Contacts CRM calls.

Every outbound call is gated. Without a real API key, workflow URL, and an
allowlisted phone, nothing leaves the machine and the caller gets a
``mock_skipped`` result, which keeps local runs at zero credits.
"""

from __future__ import annotations

import asyncio
from typing import Any
from urllib.parse import urlencode

import httpx

from app.config import is_placeholder, live_send_allowed, settings

CONTACTS_PATH = "/api/v1/contacts/contacts/"
CUSTOM_FIELDS_PATH = "/api/v1/contacts/custom-fields/"
TAGS_PATH = "/api/v1/contacts/tags/"
RETRYABLE = {429, 502, 503, 504}


def _headers() -> dict[str, str]:
    return {
        "Authorization": f"Api-Key {settings.KIPPS_API_KEY.strip()}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


def _base() -> str:
    return (settings.KIPPS_API_BASE_URL or "https://backend.kipps.ai").rstrip("/")


def api_key_configured() -> bool:
    return not is_placeholder(settings.KIPPS_API_KEY)


def validate_flat_scalar_payload(payload: dict[str, Any]) -> None:
    """Enforce the Kipps dot-path rule: phone required and every value scalar."""
    phone = payload.get("phone")
    if not isinstance(phone, str) or not phone.strip():
        raise ValueError("Kipps workflow payload requires non-empty scalar 'phone'")
    for key, val in payload.items():
        if val is not None and not isinstance(val, (str, int, float, bool)):
            raise ValueError(
                f"Kipps payload field '{key}' must be scalar (got {type(val).__name__})"
            )


async def _request(
    method: str,
    path: str,
    *,
    json_body: Any = None,
    timeout: float = 8.0,
) -> httpx.Response:
    """Call Kipps with a small bounded retry on 429/5xx."""
    url = path if path.startswith("http") else f"{_base()}{path}"
    delay = 0.5
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        for attempt in range(3):
            resp = await client.request(method, url, headers=_headers(), json=json_body)
            if resp.status_code not in RETRYABLE or attempt == 2:
                return resp
            await asyncio.sleep(delay)
            delay *= 2
    raise RuntimeError("unreachable")  # pragma: no cover


async def verify_credentials() -> dict[str, Any]:
    """Zero-credit credential check (GET /test/ per the Kipps Developer API docs)."""
    if not api_key_configured():
        return {"ok": False, "mode": "mock_skipped", "reason": "KIPPS_API_KEY blank or placeholder"}
    try:
        resp = await _request("GET", "/test/", timeout=6.0)
        if resp.status_code == 404:
            resp = await _request("GET", "/tenant/user-profile/", timeout=6.0)
        return {"ok": resp.status_code == 200, "status_code": resp.status_code, "mode": "live"}
    except httpx.HTTPError as exc:
        return {"ok": False, "mode": "live_error", "reason": type(exc).__name__}


async def trigger_workflow(webhook_url: str, flat_payload: dict[str, Any]) -> dict[str, Any]:
    """Trigger an ACTIVE Kipps Workflow Campaign API/Webhook node."""
    validate_flat_scalar_payload(flat_payload)
    if is_placeholder(webhook_url) or not api_key_configured():
        return {
            "sent": False,
            "mode": "mock_skipped",
            "reason": "webhook URL or KIPPS_API_KEY not configured",
            "payload_keys": sorted(flat_payload.keys()),
        }
    if not live_send_allowed(flat_payload.get("phone")):
        return {
            "sent": False,
            "mode": "allowlist_skipped",
            "reason": "phone not in KIPPS_SEND_ALLOWLIST",
            "payload_keys": sorted(flat_payload.keys()),
        }
    try:
        resp = await _request("POST", webhook_url, json_body=flat_payload, timeout=6.0)
        return {"sent": resp.is_success, "mode": "live", "status_code": resp.status_code}
    except httpx.HTTPError as exc:
        return {"sent": False, "mode": "live_error", "reason": type(exc).__name__}


async def find_contact(phone: str) -> dict[str, Any] | None:
    """Return the single contact whose phone matches exactly, else None.

    Kipps search also matches names and tags, so only an exact phone match is
    accepted, and more than one exact match is treated as an error.
    """
    digits = phone.removeprefix("+")
    query = urlencode({"search": digits, "page_size": 50})
    resp = await _request("GET", f"{CONTACTS_PATH}?{query}")
    resp.raise_for_status()
    rows = (resp.json() or {}).get("results") or []
    matches = [
        r for r in rows
        if isinstance(r, dict) and str(r.get("phone_number", "")).removeprefix("+") == digits
    ]
    if len(matches) > 1:
        raise RuntimeError("Multiple Kipps contacts share this phone number")
    return matches[0] if matches else None


async def create_contact(body: dict[str, Any]) -> httpx.Response:
    return await _request("POST", CONTACTS_PATH, json_body=body)


async def patch_contact(contact_id: str, body: dict[str, Any]) -> httpx.Response:
    return await _request("PATCH", f"{CONTACTS_PATH}{contact_id}/", json_body=body)


async def list_custom_fields() -> list[dict[str, Any]]:
    resp = await _request("GET", CUSTOM_FIELDS_PATH)
    resp.raise_for_status()
    data = resp.json()
    return data if isinstance(data, list) else (data or {}).get("results", [])


async def create_custom_field(name: str, field_type: str) -> httpx.Response:
    return await _request("POST", CUSTOM_FIELDS_PATH, json_body={"name": name, "type": field_type})


async def list_tags() -> list[dict[str, Any]]:
    resp = await _request("GET", TAGS_PATH)
    resp.raise_for_status()
    data = resp.json()
    return data if isinstance(data, list) else (data or {}).get("results", [])


async def create_tag(name: str) -> httpx.Response:
    return await _request("POST", TAGS_PATH, json_body={"name": name})
