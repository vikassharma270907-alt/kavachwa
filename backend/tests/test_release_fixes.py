"""Regression tests for release-gate backend fixes (holdout, idempotency, time, security)."""

from __future__ import annotations

import concurrent.futures
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
import pytest
from sqlmodel import Session, select

from app import database
from app.config import settings, validate_production_secrets
from app.main import app
from app.models import (
    AgentAuditLog,
    ConversationMessage,
    Escalation,
    FollowUp,
    NdrEvent,
    Order,
    StageTransition,
    UpiLink,
)
from app.services import courier_client, experiment
from app.services.guardrails import build_evidence_pack, mask_address_dpdp, scrub_phones_dpdp


@pytest.fixture()
def client(tmp_path: Path):
    """Isolated TestClient wired to a fresh temp SQLite database."""
    db_file = tmp_path / "release_fixes.db"
    database.configure_engine(f"sqlite:///{db_file}")
    database.create_db_and_tables()
    with TestClient(app) as tc:
        yield tc
    database.engine.dispose()


def _sign_rzp(raw_body: bytes) -> str:
    return hmac.new(
        (settings.RAZORPAY_WEBHOOK_SECRET or "").encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()


def _order_payload(order_id: str, phone: str = "+919811104200") -> dict:
    return {
        "order_id": order_id,
        "customer_name": "Aarav Verma",
        "phone": phone,
        "item_summary": "Velocity Knit Sneakers",
        "cod_amount_inr": 1899,
        "address_raw": "Gomti Nagar Lucknow",
        "pincode": "226010",
    }


def _non_holdout_id(prefix: str = "KW-NH") -> str:
    return next(f"{prefix}-{i}" for i in range(500) if not experiment.is_in_holdout(f"{prefix}-{i}", 10.0))


def _holdout_id(prefix: str = "KW-HO") -> str:
    return next(f"{prefix}-{i}" for i in range(500) if experiment.is_in_holdout(f"{prefix}-{i}", 10.0))


# ------------------------------------------------------------------ Holdout


def test_full_demo_never_puts_demo_orders_in_holdout(client: TestClient) -> None:
    """KW-DEMO-1046 hashes into the 10% holdout bucket but demo orders must stay out."""
    res = client.post("/api/v1/dashboard/simulate/full-demo/sync?reset=true")
    assert res.status_code == 200
    assert res.json()["compliance"]["met"] == 5
    state = client.get("/api/v1/dashboard/state").json()
    assert [o["id"] for o in state["orders"] if o["in_holdout"]] == []
    by_id = {o["id"]: o for o in state["orders"]}
    assert by_id["KW-DEMO-1046"]["status"] == "ESCALATED_HUMAN"


def test_holdout_order_never_contacted_on_any_webhook_tool_or_voice(client: TestClient) -> None:
    """Control orders get no message, call, follow-up, escalation, or discount anywhere."""
    oid = _holdout_id("KW-CTRL-FULL")
    created = client.post("/api/v1/webhooks/order-created", json=_order_payload(oid, "+919000000001")).json()
    assert created["in_holdout"] is True
    assert created["status"] == "CONFIRMED_COD"
    assert created["awb_code"]
    assert created["kipps_trigger"]["mode"] == "holdout_no_intervention"

    ofd = client.post("/api/v1/webhooks/out-for-delivery", json={"order_id": oid, "awb": created["awb_code"]}).json()
    assert ofd["kipps_trigger"]["mode"] == "holdout_no_intervention"

    ndr = client.post(
        "/api/v1/webhooks/courier-ndr",
        json={"order_id": oid, "awb": created["awb_code"], "attempts": 2, "reason_code": "CUSTOMER_NOT_AVAILABLE"},
    ).json()
    assert ndr["kipps_trigger"]["mode"] == "holdout_no_intervention"

    rr = client.post("/api/v1/tools/route-reply", json={"order_id": oid, "message": "Haan confirm hai"}).json()
    assert rr["reply_text"] == ""
    assert rr["requires_escalation"] is False
    assert rr["next_action"] == "holdout_no_intervention"

    for path, body in (
        ("/api/v1/tools/confirm-order", {"order_id": oid}),
        ("/api/v1/tools/create-upi-link", {"order_id": oid}),
        ("/api/v1/tools/enrich-address", {"order_id": oid, "landmark": "Shiv Mandir"}),
        ("/api/v1/tools/submit-ndr-action", {"order_id": oid, "action": "REATTEMPT"}),
        ("/api/v1/tools/cancel-order", {"order_id": oid}),
        ("/api/v1/tools/escalate-to-ops", {"order_id": oid, "summary_dossier": "should block"}),
    ):
        resp = client.post(path, json=body).json()
        assert resp["ok"] is False, f"{path} should block holdout order: {resp}"
        assert resp["reason"] == "HOLDOUT_NO_INTERVENTION", f"{path}: {resp}"

    voice = client.post(
        "/api/v1/webhooks/kipps-voice-complete",
        json={
            "order_id": oid,
            "contact": {"phone_number": "+919000000001"},
            "transcript": [{"role": "user", "content": "Haan confirm hai"}],
        },
    ).json()
    assert voice["outcome"] == "HOLDOUT_NO_INTERVENTION"

    delivered = client.post("/api/v1/webhooks/courier-delivered", json={"order_id": oid}).json()
    assert delivered["status"] == "DELIVERED"

    # STOP from a holdout buyer still opts out silently with no outbound message.
    stop_rr = client.post("/api/v1/tools/route-reply", json={"order_id": oid, "message": "STOP"}).json()
    assert stop_rr["reply_text"] == ""
    with Session(database.engine) as s:
        assert s.get(Order, oid).opted_out is True
        outbound = [
            m
            for m in s.exec(select(ConversationMessage).where(ConversationMessage.order_id == oid)).all()
            if m.direction == "OUTBOUND"
        ]
        assert outbound == []
        assert s.exec(select(FollowUp).where(FollowUp.order_id == oid)).all() == []
        assert s.exec(select(UpiLink).where(UpiLink.order_id == oid)).all() == []
        assert s.exec(select(Escalation).where(Escalation.order_id == oid)).all() == []


def test_rto_rate_excludes_in_flight_and_pre_dispatch_cancels() -> None:
    """RTO rate is returned_rto / (returned_rto + delivered); cancels tracked separately."""
    orders = [
        Order(id="1", customer_name="A", phone="+919000000001", item_summary="I", cod_amount_inr=100, address_raw="A", pincode="226010", status="RTO_CONFIRMED"),
        Order(id="2", customer_name="A", phone="+919000000002", item_summary="I", cod_amount_inr=100, address_raw="A", pincode="226010", status="DELIVERED"),
        Order(id="3", customer_name="A", phone="+919000000003", item_summary="I", cod_amount_inr=100, address_raw="A", pincode="226010", status="DISPATCHED"),
        Order(id="4", customer_name="A", phone="+919000000004", item_summary="I", cod_amount_inr=100, address_raw="A", pincode="226010", status="CANCELLED_PRE_DISPATCH"),
        Order(id="5", customer_name="A", phone="+919000000005", item_summary="I", cod_amount_inr=100, address_raw="A", pincode="226010", status="CANCELLED_PRE_DISPATCH"),
    ]
    metrics = experiment._group_metrics(orders)
    assert metrics["total"] == 5
    assert metrics["resolved"] == 2
    assert metrics["cancelled_pre_dispatch"] == 2
    assert metrics["rto_rate"] == 0.5


# -------------------------------------------------------------- Idempotency


def test_razorpay_replay_without_event_id_and_amount_mismatch(client: TestClient) -> None:
    oid = _non_holdout_id("KW-RZP")
    client.post("/api/v1/webhooks/order-created", json=_order_payload(oid, "+919822201111"))
    link = client.post("/api/v1/tools/create-upi-link", json={"order_id": oid}).json()

    bad_amt = json.dumps({
        "event": "payment_link.paid",
        "payload": {
            "payment_link": {"entity": {"id": link["upi_link_id"], "status": "paid", "notes": {"order_id": oid}}},
            "payment": {"entity": {"id": "pay_bad", "amount": 100, "currency": "INR"}},
        },
    }).encode()
    r_bad = client.post(
        "/api/v1/webhooks/razorpay",
        content=bad_amt,
        headers={"X-Razorpay-Signature": _sign_rzp(bad_amt), "x-razorpay-event-id": "evt_bad"},
    )
    assert r_bad.status_code == 400

    good = json.dumps({
        "event": "payment_link.paid",
        "payload": {
            "payment_link": {"entity": {"id": link["upi_link_id"], "status": "paid", "notes": {"order_id": oid}}},
            "payment": {"entity": {"id": "pay_ok", "amount": link["payable_amount_inr"] * 100, "currency": "INR"}},
        },
    }).encode()
    sig = _sign_rzp(good)
    r1 = client.post("/api/v1/webhooks/razorpay", content=good, headers={"X-Razorpay-Signature": sig}).json()
    r2 = client.post("/api/v1/webhooks/razorpay", content=good, headers={"X-Razorpay-Signature": sig}).json()
    assert r1["ok"] is True and r1.get("duplicate") is None
    assert r2["ok"] is True and r2["duplicate"] is True
    with Session(database.engine) as s:
        audits = s.exec(
            select(AgentAuditLog).where(AgentAuditLog.order_id == oid, AgentAuditLog.step_name == "UPI_PAYMENT_CONFIRMED")
        ).all()
        assert len(audits) == 1


def test_ofd_ndr_and_voice_replays_are_deduplicated(client: TestClient) -> None:
    oid = _non_holdout_id("KW-REP")
    client.post("/api/v1/webhooks/order-created", json=_order_payload(oid, "+919822201112"))
    client.post("/api/v1/tools/confirm-order", json={"order_id": oid})

    # OFD replay on same attempt deduplicated
    assert client.post("/api/v1/webhooks/out-for-delivery", json={"order_id": oid}).json()["ok"] is True
    ofd2 = client.post("/api/v1/webhooks/out-for-delivery", json={"order_id": oid}).json()
    assert ofd2["duplicate"] is True

    # NDR replay with different reason_code on same attempt deduplicated
    client.post("/api/v1/webhooks/courier-ndr", json={"order_id": oid, "attempts": 1, "reason_code": "CUSTOMER_NOT_AVAILABLE"})
    ndr2 = client.post("/api/v1/webhooks/courier-ndr", json={"order_id": oid, "attempts": 1, "reason_code": "NO_ANSWER"}).json()
    assert ndr2["duplicate"] is True

    # Second genuine OFD after NDR #1 still sends
    ofd_after_ndr = client.post("/api/v1/webhooks/out-for-delivery", json={"order_id": oid}).json()
    assert ofd_after_ndr.get("duplicate") is not True

    # Voice replay deduplicated
    vp = {
        "order_id": oid,
        "contact": {"phone_number": "+919822201112"},
        "transcript": [{"role": "user", "content": "Haan kal bhej dena"}],
    }
    v1 = client.post("/api/v1/webhooks/kipps-voice-complete", json=vp).json()
    v2 = client.post("/api/v1/webhooks/kipps-voice-complete", json=vp).json()
    assert v1["ok"] is True and v1.get("duplicate") is None
    assert v2["ok"] is True and v2["duplicate"] is True

    with Session(database.engine) as s:
        assert len(s.exec(select(NdrEvent).where(NdrEvent.order_id == oid)).all()) == 1
        assert len(s.exec(select(AgentAuditLog).where(AgentAuditLog.order_id == oid, AgentAuditLog.step_name == "VOICE_CALL_COMPLETED")).all()) == 1
        assert len(s.exec(select(AgentAuditLog).where(AgentAuditLog.order_id == oid, AgentAuditLog.step_name == "OUT_FOR_DELIVERY_PING")).all()) == 2


def test_concurrent_order_delivered_and_cancel_never_double_apply(client: TestClient) -> None:
    oid = _non_holdout_id("KW-CONC-OK")
    payload = _order_payload(oid, "+919822209998")
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as ex:
        results = list(ex.map(lambda _: client.post("/api/v1/webhooks/order-created", json=payload), range(5)))
    assert all(r.status_code == 200 for r in results)
    with Session(database.engine) as s:
        assert len(s.exec(select(ConversationMessage).where(ConversationMessage.order_id == oid)).all()) == 1
        assert len(s.exec(select(FollowUp).where(FollowUp.order_id == oid)).all()) == 3
        assert len(s.exec(select(StageTransition).where(StageTransition.order_id == oid)).all()) == 1
        assert len(s.exec(select(AgentAuditLog).where(AgentAuditLog.order_id == oid, AgentAuditLog.step_name == "ORDER_RISK_SCORED")).all()) == 1

    # Concurrent cancel x5 -> saved ₹215 once
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as ex:
        cancels = list(ex.map(lambda _: client.post("/api/v1/tools/cancel-order", json={"order_id": oid}), range(5)))
    assert all(r.status_code == 200 for r in cancels)
    with Session(database.engine) as s:
        saved = sum(l.rupees_saved_delta for l in s.exec(select(AgentAuditLog).where(AgentAuditLog.order_id == oid)).all())
        assert saved == 215

    # Concurrent delivered x5 after NDR -> saved ₹215 once
    oid2 = _non_holdout_id("KW-CONC-DEL")
    client.post("/api/v1/webhooks/order-created", json=_order_payload(oid2, "+919822209997"))
    client.post("/api/v1/webhooks/courier-ndr", json={"order_id": oid2, "attempts": 1})
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as ex:
        dels = list(ex.map(lambda _: client.post("/api/v1/webhooks/courier-delivered", json={"order_id": oid2}), range(5)))
    assert all(r.status_code == 200 for r in dels)
    with Session(database.engine) as s:
        saved2 = sum(l.rupees_saved_delta for l in s.exec(select(AgentAuditLog).where(AgentAuditLog.order_id == oid2)).all())
        assert saved2 == 215


# --------------------------------------------------------------------- Time


def test_sunday_reattempt_uses_ist_not_utc() -> None:
    """Fri 2026-12-25 20:00 UTC is Sat 2026-12-26 01:30 IST -> tomorrow is Sunday -> shift to Mon."""
    fake_utc = datetime(2026, 12, 25, 20, 0, tzinfo=timezone.utc)
    with patch.object(courier_client, "_utcnow", return_value=fake_utc):
        assert courier_client.normalize_reattempt_date(None) == "2026-12-28"


def test_stuck_running_followup_recovered_on_lifespan_restart(tmp_path: Path) -> None:
    db_file = tmp_path / "restart.db"
    database.configure_engine(f"sqlite:///{db_file}")
    database.create_db_and_tables()
    with Session(database.engine) as s:
        o = Order(
            id="KW-RST-1", customer_name="T", phone="+919000001111", item_summary="I",
            cod_amount_inr=1500, address_raw="Gomti Nagar Lucknow", pincode="226010",
            status="HOLD_PENDING_VERIFY", crm_stage="verification_pending",
        )
        f = FollowUp(
            order_id="KW-RST-1", phone=o.phone, kind="COD_REMINDER", channel="WHATSAPP_TEMPLATE",
            due_at=datetime.now(timezone.utc) - timedelta(seconds=60), status="RUNNING",
        )
        s.add(o)
        s.add(f)
        s.commit()
        fid = f.id

    with TestClient(app) as tc:
        tc.post("/api/v1/dashboard/followups/run-due")
    with Session(database.engine) as s:
        assert s.get(FollowUp, fid).status == "SENT"
    database.engine.dispose()


def test_escalation_sla_respects_merchant_settings(client: TestClient) -> None:
    oid = _non_holdout_id("KW-SLA")
    client.put("/api/v1/dashboard/settings", json={"merchant_id": "default", "sla_p1_minutes": 10})
    client.post("/api/v1/webhooks/order-created", json=_order_payload(oid, "+919000002222"))
    esc = client.post(
        "/api/v1/tools/escalate-to-ops",
        json={"order_id": oid, "trigger_category": "FAKE_ATTEMPT_REPEAT", "summary_dossier": "test"},
    ).json()
    due_dt = datetime.fromisoformat(esc["sla_due_at"])
    delta_min = (due_dt - datetime.now(timezone.utc)).total_seconds() / 60
    assert 8.5 <= delta_min <= 11.5


# ----------------------------------------------------------------- Security


def test_voice_webhook_requires_secret_and_validates_url(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "KIPPS_TOOL_SHARED_SECRET", "voice-test-secret-value-1234")
    oid = _non_holdout_id("KW-VSEC")
    client.post("/api/v1/webhooks/order-created", json=_order_payload(oid, "+919822205555"))

    body = {
        "order_id": oid,
        "contact": {"phone_number": "+919822205555"},
        "transcript": [{"role": "user", "content": "STOP"}],
        "recorded_url": "javascript:alert(1)",
    }
    assert client.post("/api/v1/webhooks/kipps-voice-complete", json=body).status_code == 401
    assert client.post("/api/v1/webhooks/kipps/voice-complete", json=body).status_code == 401
    assert client.post("/api/v1/webhooks/kipps-voice-complete?secret=wrong", json=body).status_code == 401
    assert client.post("/api/v1/tools/confirm-order?secret=voice-test-secret-value-1234", json={"order_id": oid}).status_code == 401

    ok = client.post(
        "/api/v1/webhooks/kipps-voice-complete",
        json=body,
        headers={"X-KavachWA-Secret": "voice-test-secret-value-1234"},
    )
    assert ok.status_code == 200
    assert ok.json()["recorded_url"] is None

    ok_q = client.post(
        "/api/v1/webhooks/kipps-voice-complete?secret=voice-test-secret-value-1234",
        json={**body, "transcript": [{"role": "user", "content": "STOP"}]},
    )
    assert ok_q.status_code == 200

    ok_t = client.post(
        "/api/v1/webhooks/kipps/voice-complete?token=voice-test-secret-value-1234",
        json={**body, "transcript": [{"role": "user", "content": "STOP"}]},
    )
    assert ok_t.status_code == 200


def test_public_dashboard_endpoints_mask_phone_and_protect_unmasked_pack(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    oid = _non_holdout_id("KW-PII")
    raw_phone = "+919811104299"
    client.post("/api/v1/webhooks/order-created", json=_order_payload(oid, raw_phone))
    client.post("/api/v1/tools/escalate-to-ops", json={"order_id": oid, "summary_dossier": f"Call {raw_phone}"})

    state_text = client.get("/api/v1/dashboard/state").text
    assert raw_phone not in state_text
    assert "+9198****4299" in state_text

    followups_text = client.get("/api/v1/dashboard/followups").text
    assert raw_phone not in followups_text

    monkeypatch.setattr(settings, "KAVACH_ADMIN_TOKEN", "admin-secret-99")
    assert client.get(f"/api/v1/dashboard/evidence-pack/{oid}?masked=false").status_code == 401
    assert client.get(f"/api/v1/dashboard/evidence-pack/{oid}?masked=true").status_code == 200
    assert client.get("/api/v1/dashboard/kipps-status?check=true").status_code == 401
    assert client.get("/api/v1/dashboard/kipps-status").status_code == 200

    assert "12" not in mask_address_dpdp("Flat 402, Tower 12, Gomti Nagar")
    assert "AWB7666010903" in scrub_phones_dpdp("Dispatched AWB7666010903, call +919811104299")
    assert raw_phone not in scrub_phones_dpdp(f"Dispatched AWB7666010903, call {raw_phone}")
    with Session(database.engine) as s:
        order = s.get(Order, oid)
        pack = build_evidence_pack(
            order=order,
            ndr_events=[],
            escalations=list(s.exec(select(Escalation).where(Escalation.order_id == oid)).all()),
            audit_logs=list(s.exec(select(AgentAuditLog).where(AgentAuditLog.order_id == oid)).all()),
            upi_links=[],
            dpdp_masked=True,
        )
    assert raw_phone not in json.dumps(pack)


def test_tool_secret_fails_closed_in_live_and_prod_env_requires_all_secrets(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "KIPPS_CRM_MODE", "live")
    monkeypatch.setattr(settings, "KIPPS_TOOL_SHARED_SECRET", "")
    assert client.post("/api/v1/tools/confirm-order", json={"order_id": "missing"}).status_code == 401

    monkeypatch.setattr(settings, "KIPPS_CRM_MODE", "mock")
    monkeypatch.setattr(settings, "APP_ENV", "production")
    monkeypatch.setattr(settings, "RAZORPAY_WEBHOOK_SECRET", "prod_rzp_secret_1234567890")
    monkeypatch.setattr(settings, "KIPPS_TOOL_SHARED_SECRET", "prod_kipps_tool_secret_1234567890")
    monkeypatch.setattr(settings, "COURIER_WEBHOOK_SECRET", "prod_courier_secret_1234567890")
    monkeypatch.setattr(settings, "ORDER_CREATED_WEBHOOK_SECRET", "")
    monkeypatch.setattr(settings, "KAVACH_ADMIN_TOKEN", "")
    with pytest.raises(RuntimeError, match="KAVACH_ADMIN_TOKEN"):
        validate_production_secrets(settings)


def test_razorpay_rejects_omitted_status_or_amount(client: TestClient) -> None:
    """Signed payment_link.paid webhooks omitting status or amount must be rejected (400)."""
    oid = _non_holdout_id("KW-RZP-OMIT")
    client.post("/api/v1/webhooks/order-created", json=_order_payload(oid, "+919822201999"))
    link = client.post("/api/v1/tools/create-upi-link", json={"order_id": oid}).json()

    no_status = json.dumps({
        "event": "payment_link.paid",
        "payload": {
            "payment_link": {"entity": {"id": link["upi_link_id"], "notes": {"order_id": oid}}},
            "payment": {"entity": {"id": "pay_no_status", "amount": link["payable_amount_inr"] * 100, "currency": "INR"}},
        },
    }).encode()
    r_no_status = client.post(
        "/api/v1/webhooks/razorpay",
        content=no_status,
        headers={"X-Razorpay-Signature": _sign_rzp(no_status), "x-razorpay-event-id": "evt_no_status"},
    )
    assert r_no_status.status_code == 400

    no_amount = json.dumps({
        "event": "payment_link.paid",
        "payload": {
            "payment_link": {"entity": {"id": link["upi_link_id"], "status": "paid", "notes": {"order_id": oid}}},
            "payment": {"entity": {"id": "pay_no_amount", "currency": "INR"}},
        },
    }).encode()
    r_no_amount = client.post(
        "/api/v1/webhooks/razorpay",
        content=no_amount,
        headers={"X-Razorpay-Signature": _sign_rzp(no_amount), "x-razorpay-event-id": "evt_no_amount"},
    )
    assert r_no_amount.status_code == 400


def test_discount_override_respects_min_order_and_is_ignored_in_prod(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """discount_override_inr cannot bypass UPI_MIN_ORDER_INR and is ignored in prod/live mode."""
    low_oid = _non_holdout_id("KW-LOW")
    low_payload = _order_payload(low_oid, "+919822201998")
    low_payload["cod_amount_inr"] = max(1, settings.UPI_MIN_ORDER_INR - 100)
    client.post("/api/v1/webhooks/order-created", json=low_payload)
    low_resp = client.post(
        "/api/v1/tools/create-upi-link",
        json={"order_id": low_oid, "discount_override_inr": 150},
    ).json()
    assert low_resp["ok"] is False
    assert low_resp["reason"] == "BELOW_MIN_ORDER_VALUE"

    prod_oid = _non_holdout_id("KW-PROD-DISC")
    client.post("/api/v1/webhooks/order-created", json=_order_payload(prod_oid, "+919822201997"))
    monkeypatch.setattr(settings, "APP_ENV", "production")
    prod_resp = client.post(
        "/api/v1/tools/create-upi-link",
        json={"order_id": prod_oid, "discount_override_inr": 150},
    ).json()
    assert prod_resp["ok"] is True
    assert prod_resp["discount_inr"] == 75

