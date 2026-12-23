"""Courier / Shiprocket service with Sunday-to-Monday NDR reattempt enforcement."""

from datetime import date, datetime, timedelta, timezone
import hashlib
from typing import Any
import httpx

from app.config import settings
from app.models import Order

IST = timezone(timedelta(hours=5, minutes=30))
_SHIPROCKET_TOKEN_CACHE: dict[str, Any] = {"token": None, "fetched_at": None}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def normalize_reattempt_date(reattempt_date: str | None = None) -> str:
    """Return a future YYYY-MM-DD date string in IST, shifting Sundays (weekday==6) to Monday."""
    today = _utcnow().astimezone(IST).date()
    tomorrow = today + timedelta(days=1)

    parsed: date | None = None
    if reattempt_date:
        try:
            candidate = date.fromisoformat(reattempt_date.strip()[:10])
            if candidate > today:
                parsed = candidate
        except ValueError:
            parsed = None

    target = parsed or tomorrow
    if target.weekday() == 6:  # Sunday -> shift to Monday
        target = target + timedelta(days=1)
    return target.isoformat()


def release_awb(order: Order) -> dict[str, str]:
    """Generate deterministic mock AWB details or prepare Shiprocket shipment metadata."""
    digest = hashlib.sha256(order.id.encode("utf-8")).hexdigest()
    numeric_suffix = str(int(digest[:10], 16))[:10].zfill(10)
    awb = f"AWB{numeric_suffix}"
    return {
        "awb_code": awb,
        "courier_name": "Delhivery Surface",
        "shiprocket_order_id": f"SR-ORD-{order.id}",
        "shiprocket_shipment_id": f"SR-SHP-{numeric_suffix[:6]}",
        "mode": "mock" if settings.MOCK_COURIER_MODE else "live_stub",
    }


async def _get_shiprocket_jwt() -> str:
    """Obtain and cache Shiprocket JWT token for 9 days."""
    fetched_at: datetime | None = _SHIPROCKET_TOKEN_CACHE.get("fetched_at")
    token: str | None = _SHIPROCKET_TOKEN_CACHE.get("token")
    now = datetime.now(timezone.utc)
    if token and fetched_at and (now - fetched_at) < timedelta(days=9):
        return token

    async with httpx.AsyncClient(timeout=8.0) as client:
        resp = await client.post(
            "https://apiv2.shiprocket.in/v1/external/auth/login",
            json={
                "email": settings.SHIPROCKET_EMAIL,
                "password": settings.SHIPROCKET_PASSWORD,
            },
        )
        resp.raise_for_status()
        new_token = resp.json()["token"]
        _SHIPROCKET_TOKEN_CACHE["token"] = new_token
        _SHIPROCKET_TOKEN_CACHE["fetched_at"] = now
        return new_token


async def submit_ndr_action(
    awb_code: str,
    action: str,
    reattempt_date: str | None = None,
    updated_address: str | None = None,
    fake_attempt_claimed: bool = False,
    proof_summary: str | None = None,
) -> dict[str, Any]:
    """Submit courier NDR reattempt/RTO action with Sunday->Monday enforcement."""
    scheduled_date = normalize_reattempt_date(reattempt_date)
    dispute_ticket_id = (
        f"DSP-{awb_code[-6:]}" if fake_attempt_claimed and awb_code else None
    )

    if (
        settings.MOCK_COURIER_MODE
        or not settings.SHIPROCKET_EMAIL
        or not settings.SHIPROCKET_PASSWORD
    ):
        return {
            "courier_api_status": "MOCK_ACCEPTED",
            "awb_code": awb_code,
            "action": action,
            "scheduled_date": scheduled_date,
            "updated_address": updated_address,
            "fake_attempt_claimed": fake_attempt_claimed,
            "proof_summary": proof_summary,
            "dispute_ticket_id": dispute_ticket_id,
            "mode": "mock",
        }

    token = await _get_shiprocket_jwt()
    body: dict[str, Any] = {
        "action": "re-attempt" if action.upper() != "RTO" else "return",
        "deferred_date": scheduled_date,
    }
    if updated_address:
        body["address1"] = updated_address[:190]
    if proof_summary:
        body["comments"] = proof_summary[:190]

    async with httpx.AsyncClient(timeout=8.0) as client:
        resp = await client.post(
            f"https://apiv2.shiprocket.in/v1/external/ndr/{awb_code}/action",
            headers={"Authorization": f"Bearer {token}"},
            json=body,
        )
        return {
            "courier_api_status": (
                "ACCEPTED_202" if resp.status_code == 202 else f"HTTP_{resp.status_code}"
            ),
            "awb_code": awb_code,
            "action": action,
            "scheduled_date": scheduled_date,
            "dispute_ticket_id": dispute_ticket_id,
            "mode": "live",
        }
