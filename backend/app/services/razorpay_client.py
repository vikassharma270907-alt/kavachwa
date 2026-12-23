"""Razorpay UPI payment link generator and HMAC-SHA256 webhook verifier."""

import hashlib
import hmac
from typing import Any
import httpx

from app.config import settings

MAX_UPI_DISCOUNT_INR = 150  # Strictly below ₹215 direct RTO freight loss


def verify_razorpay_webhook_signature(raw_body: bytes, received_signature: str) -> bool:
    """Verify Razorpay X-Razorpay-Signature against raw request bytes."""
    secret = settings.RAZORPAY_WEBHOOK_SECRET or ""
    if not secret or not received_signature:
        return False
    expected = hmac.new(
        secret.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(
        expected.encode("utf-8"),
        received_signature.strip().lower().encode("utf-8"),
    )


def compute_upi_discount(
    cod_amount_inr: int,
    requested_discount_inr: int | None = None,
) -> tuple[int, int]:
    """Return (discount_inr, payable_amount_inr) enforcing the ₹150 hard cap."""
    if requested_discount_inr is not None:
        raw_discount = max(0, int(requested_discount_inr))
    elif cod_amount_inr >= settings.UPI_MIN_ORDER_INR:
        raw_discount = max(0, int(settings.UPI_DISCOUNT_INR))
    else:
        raw_discount = 0

    capped = min(raw_discount, MAX_UPI_DISCOUNT_INR)
    if cod_amount_inr > 1:
        capped = min(capped, cod_amount_inr - 1)
    else:
        capped = 0
    return capped, max(1, cod_amount_inr - capped)


async def create_upi_payment_link(
    order_id: str,
    customer_name: str,
    phone: str,
    cod_amount_inr: int,
    discount_override_inr: int | None = None,
) -> dict[str, Any]:
    """Create a mock or live Razorpay UPI Payment Link with discount guardrails."""
    discount_inr, payable_inr = compute_upi_discount(
        cod_amount_inr, discount_override_inr
    )
    base_url = settings.PUBLIC_BASE_URL.rstrip("/")

    if (
        settings.RAZORPAY_MOCK_MODE
        or not settings.RAZORPAY_KEY_ID
        or not settings.RAZORPAY_KEY_SECRET
    ):
        return {
            "id": f"plink_mock_{order_id}",
            "order_id": order_id,
            "original_amount_inr": cod_amount_inr,
            "discount_inr": discount_inr,
            "payable_amount_inr": payable_inr,
            "short_url": f"{base_url}/api/v1/dashboard/mock-upi-pay/{order_id}",
            "status": "CREATED",
            "mode": "mock",
        }

    payload = {
        "upi_link": True,
        "amount": payable_inr * 100,  # Razorpay expects paise
        "currency": "INR",
        "description": f"KavachWA Prepaid Upgrade for {order_id} (Saved ₹{discount_inr})",
        "customer": {
            "name": customer_name,
            "contact": phone,
        },
        "notes": {
            "order_id": order_id,
            "discount_inr": str(discount_inr),
        },
        "notify": {"sms": False, "email": False},
    }
    async with httpx.AsyncClient(timeout=8.0) as client:
        resp = await client.post(
            "https://api.razorpay.com/v1/payment_links",
            auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET),
            json=payload,
        )
        resp.raise_for_status()
        data = resp.json()
        return {
            "id": data["id"],
            "order_id": order_id,
            "original_amount_inr": cod_amount_inr,
            "discount_inr": discount_inr,
            "payable_amount_inr": payable_inr,
            "short_url": data.get("short_url", ""),
            "status": "CREATED",
            "mode": "live",
        }
