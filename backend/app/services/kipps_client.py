"""Kipps.ai API client with strict flat-scalar validation and zero-credit mock safety."""

from typing import Any
import httpx

from app.config import settings

KIPPS_CREDENTIAL_TEST_URL = "https://api.kipps.ai/tenant/credential-test/"


def _is_placeholder(value: str | None) -> bool:
    cleaned = (value or "").strip()
    return (not cleaned) or cleaned.upper().startswith("PASTE_YOUR_")


def validate_flat_scalar_payload(payload: dict[str, Any]) -> None:
    """Enforce Kipps dot-path rule: phone required and all values scalar."""
    phone = payload.get("phone")
    if not isinstance(phone, str) or not phone.strip():
        raise ValueError("Kipps workflow payload requires non-empty scalar 'phone'")
    for key, val in payload.items():
        if val is not None and not isinstance(val, (str, int, float, bool)):
            raise ValueError(
                f"Kipps payload field '{key}' must be scalar (got {type(val).__name__})"
            )


async def verify_credentials() -> dict[str, Any]:
    """Run zero-credit GET /tenant/credential-test/ when API key is configured."""
    if _is_placeholder(settings.KIPPS_API_KEY):
        return {
            "ok": False,
            "mode": "mock_skipped",
            "reason": "KIPPS_API_KEY blank or placeholder",
        }
    headers = {"Authorization": f"Api-Key {settings.KIPPS_API_KEY}"}
    async with httpx.AsyncClient(timeout=5.0) as client:
        resp = await client.get(KIPPS_CREDENTIAL_TEST_URL, headers=headers)
        return {
            "ok": resp.status_code == 200,
            "status_code": resp.status_code,
            "mode": "live",
        }


async def trigger_workflow(
    webhook_url: str,
    flat_payload: dict[str, Any],
) -> dict[str, Any]:
    """Trigger a Kipps workflow safely; skips cleanly if unconfigured or placeholder."""
    validate_flat_scalar_payload(flat_payload)

    if _is_placeholder(webhook_url) or _is_placeholder(settings.KIPPS_API_KEY):
        return {
            "sent": False,
            "mode": "mock_skipped",
            "reason": "webhook_url or KIPPS_API_KEY blank/placeholder",
            "payload_keys": list(flat_payload.keys()),
        }

    headers = {
        "Authorization": f"Api-Key {settings.KIPPS_API_KEY}",
        "Content-Type": "application/json",
    }
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.post(webhook_url, json=flat_payload, headers=headers)
            return {
                "sent": resp.is_success,
                "mode": "live",
                "status_code": resp.status_code,
            }
    except Exception as exc:  # pragma: no cover - network defensive guard
        return {
            "sent": False,
            "mode": "live_error",
            "reason": str(exc),
        }
