"""End-to-end tests for KavachWA backend workflows and Phase 3 upgrade features."""

from datetime import date, timedelta
import hashlib
import hmac
import json
from pathlib import Path
from fastapi.testclient import TestClient
import pytest
from sqlmodel import Session

from app import database
from app.config import settings
from app.main import app
from app.models import AgentAuditLog, Escalation, NdrEvent, Order, UpiLink
from app.services.courier_client import normalize_reattempt_date
from app.services.risk_engine import score_cod_order


@pytest.fixture()
def client(tmp_path: Path):
    """Provide a FastAPI TestClient wired to an isolated temporary SQLite database."""
    db_file = tmp_path / "test_kavachwa.db"
    database.configure_engine(f"sqlite:///{db_file}")
    database.create_db_and_tables()
    with TestClient(app) as test_client:
        yield test_client


def _sign(raw_body: bytes) -> str:
    return hmac.new(
        settings.RAZORPAY_WEBHOOK_SECRET.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()


def test_risk_scoring_tiers() -> None:
    """Verify LOW, MEDIUM, and HIGH tiers including exact 75/100 demo order score."""
    low_score, low_tier, _, low_needs_lm = score_cod_order(
        phone="+919820012345",
        address_raw="Flat 402, Sunshine Towers, Near Metro Station, Bandra West",
        pincode="400050",
        cod_amount_inr=799,
    )
    assert low_score < 35
    assert low_tier == "LOW"
    assert low_needs_lm is False

    med_score, med_tier, _, _ = score_cod_order(
        phone="+919820012345",
        address_raw="Flat 402, Sunshine Towers, Near Metro Station, Gomti Nagar",
        pincode="226010",
        cod_amount_inr=1200,
    )
    assert 35 <= med_score < 65
    assert med_tier == "MEDIUM"

    high_score, high_tier, high_reasons, high_needs_lm = score_cod_order(
        phone="+919811104200",
        address_raw="Gomti Nagar Lucknow",
        pincode="226010",
        cod_amount_inr=1899,
    )
    assert high_score == 75
    assert high_tier == "HIGH"
    assert high_needs_lm is True
    assert len(high_reasons) == 3

    dup_score, dup_tier, dup_reasons, _ = score_cod_order(
        phone="+919820012345",
        address_raw="Flat 402, Sunshine Towers, Near Metro Station, Bandra West",
        pincode="400050",
        cod_amount_inr=799,
        is_duplicate_24h=True,
    )
    assert dup_score == 30
    assert dup_tier == "LOW"
    assert any("Duplicate COD order within 24h (+30)" in r for r in dup_reasons)


def test_cancel_saves_freight(client: TestClient) -> None:
    """Cancelling a held COD order pre-dispatch saves ₹215 direct freight."""
    # KW-CANCEL-1 hashes into the default 10% holdout bucket; disable holdout to test cancel flow.
    assert client.put("/api/v1/dashboard/settings", json={"holdout_pct": 0.0}).status_code == 200
    resp = client.post(
        "/api/v1/webhooks/order-created",
        json={
            "order_id": "KW-CANCEL-1",
            "customer_name": "Rohan Gupta",
            "phone": "+919811100001",
            "item_summary": "Trail Runner",
            "cod_amount_inr": 1899,
            "address_raw": "Gomti Nagar",
            "pincode": "226010",
        },
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "HOLD_PENDING_VERIFY"

    cancel_resp = client.post(
        "/api/v1/tools/cancel-order",
        json={"order_id": "KW-CANCEL-1", "reason": "Ordered by mistake"},
    )
    assert cancel_resp.status_code == 200
    body = cancel_resp.json()
    assert body["ok"] is True
    assert body["status"] == "CANCELLED_PRE_DISPATCH"
    assert body["rupees_saved_delta"] == 215

    state = client.get("/api/v1/dashboard/state").json()
    assert state["kpis"]["avoidable_freight_saved_inr"] == 215


def test_upi_discount_guardrail_and_hmac(client: TestClient) -> None:
    """Enforce ₹150 discount cap and raw-body HMAC verification on Razorpay webhook."""
    client.post(
        "/api/v1/webhooks/order-created",
        json={
            "order_id": "KW-UPI-1",
            "customer_name": "Priya Nair",
            "phone": "+919811100002",
            "item_summary": "Classic Hoodie",
            "cod_amount_inr": 1899,
            "address_raw": "Indira Nagar",
            "pincode": "226016",
        },
    )

    # Attempt discount above ₹150 guardrail -> must clamp to 150
    link_resp = client.post(
        "/api/v1/tools/create-upi-link",
        json={"order_id": "KW-UPI-1", "discount_override_inr": 500},
    )
    assert link_resp.status_code == 200
    link_body = link_resp.json()
    assert link_body["ok"] is True
    assert link_body["discount_inr"] == 150
    assert link_body["payable_amount_inr"] == 1749

    webhook_data = {
        "event": "payment_link.paid",
        "payload": {
            "payment_link": {
                "entity": {
                    "id": link_body["upi_link_id"],
                    "status": "paid",
                    "notes": {"order_id": "KW-UPI-1"},
                }
            },
            "payment": {
                "entity": {
                    "id": "pay_test_123",
                    "method": "upi",
                    "amount": link_body["payable_amount_inr"] * 100,
                    "currency": "INR",
                }
            },
        },
    }
    raw_body = json.dumps(webhook_data).encode("utf-8")

    # Bad signature -> HTTP 401
    bad_resp = client.post(
        "/api/v1/webhooks/razorpay",
        content=raw_body,
        headers={
            "Content-Type": "application/json",
            "X-Razorpay-Signature": "invalid_signature",
        },
    )
    assert bad_resp.status_code == 401

    # Valid signature -> HTTP 200 & PREPAID_CONVERTED; expected (not yet realized) saving
    good_resp = client.post(
        "/api/v1/webhooks/razorpay",
        content=raw_body,
        headers={
            "Content-Type": "application/json",
            "X-Razorpay-Signature": _sign(raw_body),
        },
    )
    assert good_resp.status_code == 200
    good_body = good_resp.json()
    assert good_body["ok"] is True
    assert good_body["status"] == "PREPAID_CONVERTED"
    assert good_body["payment_mode"] == "PREPAID_CONVERTED"
    assert good_body["awb_code"] is not None
    # HIGH tier: ₹215 × (40% COD RTO − 2.5% prepaid RTO) ≈ ₹81 expected loss avoided
    assert good_body["expected_savings_inr"] == 81
    state = client.get("/api/v1/dashboard/state").json()
    assert state["kpis"]["avoidable_freight_saved_inr"] == 0  # realized only on delivery or cancel
    assert state["kpis"]["expected_freight_protected_inr"] == 81


def test_ndr_sunday_shift_and_fake_proof(client: TestClient) -> None:
    """Shift Sunday reattempt dates to Monday and flag repeat fake-attempt disputes."""
    # Find next upcoming Sunday
    today = date.today()
    days_until_sunday = (6 - today.weekday()) % 7
    if days_until_sunday == 0:
        days_until_sunday = 7
    next_sunday = today + timedelta(days=days_until_sunday)
    expected_monday = next_sunday + timedelta(days=1)

    assert normalize_reattempt_date(next_sunday.isoformat()) == expected_monday.isoformat()

    client.post(
        "/api/v1/webhooks/order-created",
        json={
            "order_id": "KW-NDR-1",
            "customer_name": "Karan Mehta",
            "phone": "+919811100003",
            "item_summary": "Running Shoes",
            "cod_amount_inr": 1899,
            "address_raw": "Gomti Nagar",
            "pincode": "226010",
        },
    )
    ndr_resp = client.post(
        "/api/v1/webhooks/courier-ndr",
        json={
            "order_id": "KW-NDR-1",
            "awb": "AWB99887766",
            "courier_name": "Delhivery Surface",
            "attempt_count": 2,
            "reason_code": "CUSTOMER_NOT_AVAILABLE",
        },
    )
    assert ndr_resp.status_code == 200
    assert ndr_resp.json()["status"] == "NDR_ACTIVE"

    act_resp = client.post(
        "/api/v1/tools/submit-ndr-action",
        json={
            "order_id": "KW-NDR-1",
            "action": "REATTEMPT",
            "reattempt_date": next_sunday.isoformat(),
            "fake_attempt_claimed": True,
            "proof_type": "CALL_LOG_SCREENSHOT",
            "proof_summary": "0 incoming calls from courier between 10:00 and 18:00.",
        },
    )
    assert act_resp.status_code == 200
    body = act_resp.json()
    assert body["ok"] is True
    assert body["scheduled_date"] == expected_monday.isoformat()
    assert body["fake_attempt_flagged"] is True
    assert body["requires_escalation"] is True
    assert body["courier_api_status"] == "MOCK_ACCEPTED"


def test_pincode_change_forces_escalation(client: TestClient) -> None:
    """Changing pincode while NDR_ACTIVE must block and require human escalation."""
    client.post(
        "/api/v1/webhooks/order-created",
        json={
            "order_id": "KW-PIN-1",
            "customer_name": "Sneha Rao",
            "phone": "+919811100004",
            "item_summary": "Denim Jacket",
            "cod_amount_inr": 1999,
            "address_raw": "Sector 18 Noida",
            "pincode": "201301",
        },
    )
    client.post(
        "/api/v1/webhooks/courier-ndr",
        json={
            "order_id": "KW-PIN-1",
            "awb": "AWB44556677",
            "attempt_count": 1,
            "reason_code": "ADDRESS_INCOMPLETE",
        },
    )

    enrich_resp = client.post(
        "/api/v1/tools/enrich-address",
        json={
            "order_id": "KW-PIN-1",
            "address_enriched": "New Delhi Office, Connaught Place",
            "landmark": "Near Rajiv Chowk",
            "new_pincode": "110001",
        },
    )
    assert enrich_resp.status_code == 200
    body = enrich_resp.json()
    assert body["ok"] is False
    assert body["requires_escalation"] is True
    assert body["reason"] == "PINCODE_CHANGE_POST_DISPATCH"


def test_voice_webhook_updates_audit_trail(client: TestClient) -> None:
    """Voice AI completion webhook logs transcript and attaches audio URL to escalation."""
    # KW-VOICE-1 hashes into the default 10% holdout bucket (bucket 659); disable holdout
    # to test the treatment voice-webhook path (same pattern as test_cancel_saves_freight).
    assert client.put("/api/v1/dashboard/settings", json={"holdout_pct": 0.0}).status_code == 200
    client.post(
        "/api/v1/webhooks/order-created",
        json={
            "order_id": "KW-VOICE-1",
            "customer_name": "Vikram Singh",
            "phone": "+919811100005",
            "item_summary": "Leather Wallet",
            "cod_amount_inr": 1599,
            "address_raw": "Civil Lines",
            "pincode": "226001",
        },
    )
    esc_resp = client.post(
        "/api/v1/tools/escalate-to-ops",
        json={
            "order_id": "KW-VOICE-1",
            "trigger_category": "FAKE_ATTEMPT_REPEAT",
            "summary_dossier": "Buyer claims fake NDR attempt #2.",
        },
    )
    assert esc_resp.status_code == 200

    voice_resp = client.post(
        "/api/v1/webhooks/kipps-voice-complete",
        json={
            "contact": "+919811100005",
            "order_id": "KW-VOICE-1",
            "transcript": "Haan bhaiya, kal deliver karwa do, Shiv Mandir ke paas.",
            "recorded_url": "http://127.0.0.1:8000/api/v1/dashboard/demo-audio.wav",
            "user_data": {"channel": "voice_fallback"},
        },
    )
    assert voice_resp.status_code == 200
    assert voice_resp.json()["ok"] is True
    assert voice_resp.json()["escalation_updated"] is True

    state = client.get("/api/v1/dashboard/state").json()
    voice_logs = [l for l in state["audit_logs"] if l["channel"] == "VOICE_AI"]
    assert len(voice_logs) == 1
    assert "Shiv Mandir" in voice_logs[0]["decision_detail"]
    assert (
        state["escalations"][0]["voice_recording_url"]
        == "http://127.0.0.1:8000/api/v1/dashboard/demo-audio.wav"
    )

    wav_resp = client.get("/api/v1/dashboard/demo-audio.wav")
    assert wav_resp.status_code == 200
    assert wav_resp.headers["content-type"] == "audio/wav"
    assert wav_resp.content[:4] == b"RIFF"


def test_duplicate_cod_velocity_detection(client: TestClient) -> None:
    """Second COD order from same phone/address within 24h adds +30 and holds AWB."""
    first = client.post(
        "/api/v1/webhooks/order-created",
        json={
            "order_id": "KW-VEL-1",
            "customer_name": "Neha Sharma",
            "phone": "+919820055555",
            "item_summary": "Cotton Tee",
            "cod_amount_inr": 699,
            "address_raw": "Flat 402, Sunshine Towers, Near Metro Station, Bandra West",
            "pincode": "400050",
        },
    )
    assert first.status_code == 200
    assert first.json()["rto_risk_tier"] == "LOW"
    assert first.json()["status"] == "CONFIRMED_COD"
    assert first.json()["is_duplicate_24h"] is False

    second = client.post(
        "/api/v1/webhooks/order-created",
        json={
            "order_id": "KW-VEL-2",
            "customer_name": "Neha Sharma",
            "phone": "+919820055555",
            "item_summary": "Cotton Tee (Duplicate)",
            "cod_amount_inr": 699,
            "address_raw": "Flat 402 Sunshine Towers Near Metro Station Bandra West",
            "pincode": "400050",
        },
    )
    assert second.status_code == 200
    body = second.json()
    assert body["is_duplicate_24h"] is True
    assert body["rto_risk_score"] == 30
    assert body["status"] == "HOLD_PENDING_VERIFY"
    assert body["awb_code"] is None
    assert any("Duplicate COD order within 24h (+30)" in r for r in body["reasons"])

    state = client.get("/api/v1/dashboard/state").json()
    assert state["kpis"]["duplicate_cod_caught"] == 1


def test_out_for_delivery_proactive_ping(client: TestClient) -> None:
    """Proactive morning Out-for-Delivery webhook logs WHATSAPP_FLOW ping and KPI."""
    # KW-OFD-1 hashes into the default 10% holdout bucket (bucket 139); disable holdout
    # to test the treatment OFD ping path (same pattern as test_cancel_saves_freight).
    assert client.put("/api/v1/dashboard/settings", json={"holdout_pct": 0.0}).status_code == 200
    client.post(
        "/api/v1/webhooks/order-created",
        json={
            "order_id": "KW-OFD-1",
            "customer_name": "Ankit Joshi",
            "phone": "+919811100099",
            "item_summary": "Sports Watch",
            "cod_amount_inr": 1499,
            "address_raw": "Flat 12, Green Park, Near Market, New Delhi",
            "pincode": "110016",
        },
    )
    ofd_resp = client.post(
        "/api/v1/webhooks/out-for-delivery",
        json={
            "order_id": "KW-OFD-1",
            "awb": "AWB1234567890",
            "courier_name": "Delhivery Surface",
        },
    )
    assert ofd_resp.status_code == 200
    body = ofd_resp.json()
    assert body["ok"] is True
    assert body["template_name"] == "kavachwa_ofd_ping_v1"
    assert body["status"] == "DISPATCHED"

    state = client.get("/api/v1/dashboard/state").json()
    assert state["kpis"]["proactive_pings_sent"] == 1
    assert any(
        l["channel"] == "WHATSAPP_FLOW" and l["step_name"] == "OUT_FOR_DELIVERY_PING"
        for l in state["audit_logs"]
    )
