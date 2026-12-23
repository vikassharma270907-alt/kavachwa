"""Tests for Kipps CRM sync, stage changes, automated follow-ups, reply routing and escalation design."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
from pathlib import Path
import sqlite3

from fastapi.testclient import TestClient
import pytest
from sqlmodel import Session, select

from app import database
from app.config import settings
from app.main import app
from app.models import CrmSyncEvent, FollowUp, Order
from app.services import kipps_client, kipps_crm
from app.services.intent_router import route_reply

HIGH_RISK_ORDER = {
    "order_id": "KW-T-1",
    "customer_name": "Aarav Verma",
    "phone": "+919811100101",
    "item_summary": "Velocity Knit Sneakers",
    "cod_amount_inr": 1899,
    "address_raw": "Gomti Nagar Lucknow",
    "pincode": "226010",
}


@pytest.fixture()
def client(tmp_path: Path):
    database.configure_engine(f"sqlite:///{tmp_path / 'crm.db'}")
    database.create_db_and_tables()
    with TestClient(app) as test_client:
        yield test_client


def _create(client: TestClient, **overrides) -> dict:
    body = {**HIGH_RISK_ORDER, **overrides}
    resp = client.post("/api/v1/webhooks/order-created", json=body)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _state(client: TestClient) -> dict:
    return client.get("/api/v1/dashboard/state").json()


def _sign(raw: bytes) -> str:
    return hmac.new(settings.RAZORPAY_WEBHOOK_SECRET.encode(), raw, hashlib.sha256).hexdigest()


def test_contact_upsert_carries_stage_tags_and_custom_fields(client: TestClient) -> None:
    created = _create(client)
    assert created["crm_stage"] == "verification_pending"
    event = _state(client)["crm_events"][0]
    tags = json.loads(event["tags_json"])
    fields = json.loads(event["custom_fields_json"])
    assert event["mode"] == "mock" and event["status"] == "RECORDED"
    assert {"kavachwa", "stage-verification-pending", "risk-high", "cod-hold"} <= set(tags)
    assert fields["kavach_order_id"] == "KW-T-1"
    assert fields["kavach_stage"] == "verification_pending"
    assert fields["kavach_risk_score"] == 75
    assert event["phone_masked"].startswith("+9198****")


def test_stage_changes_are_recorded_in_order(client: TestClient) -> None:
    _create(client)
    client.post("/api/v1/tools/confirm-order", json={"order_id": "KW-T-1"})
    transitions = [(t["from_stage"], t["to_stage"]) for t in _state(client)["stage_transitions"]]
    assert transitions == [("new_order", "verification_pending"), ("verification_pending", "cod_confirmed")]


def test_followups_scheduled_then_cancelled_when_buyer_confirms(client: TestClient) -> None:
    _create(client)
    kinds = sorted(f["kind"] for f in _state(client)["followups"])
    assert kinds == ["COD_REMINDER", "HOLD_EXPIRY", "VOICE_FALLBACK"]
    confirm = client.post("/api/v1/tools/confirm-order", json={"phone": HIGH_RISK_ORDER["phone"]}).json()
    assert confirm["ok"] is True and confirm["eligible_for_upi"] is True and confirm["discount_inr"] == 75
    statuses = {f["kind"]: f["status"] for f in _state(client)["followups"]}
    assert set(statuses.values()) == {"CANCELLED"}


def test_silent_buyer_gets_reminder_then_voice_then_confirms_by_voice(client: TestClient) -> None:
    _create(client)
    first = client.post(f"/api/v1/dashboard/followups/advance?seconds={settings.FOLLOWUP_REMINDER_SECONDS}").json()
    assert [e["kind"] for e in first["executed"]] == ["COD_REMINDER"]
    gap = settings.FOLLOWUP_VOICE_SECONDS - settings.FOLLOWUP_REMINDER_SECONDS
    second = client.post(f"/api/v1/dashboard/followups/advance?seconds={gap}").json()
    assert [e["kind"] for e in second["executed"]] == ["VOICE_FALLBACK"]

    # Kipps post-call webhook shape: contact object + transcript as a list of turns
    voice = client.post(
        "/api/v1/webhooks/kipps/voice-complete",
        json={
            "contact": {"phone_number": HIGH_RISK_ORDER["phone"], "first_name": "Aarav"},
            "transcript": [
                {"role": "assistant", "content": "Namaste Aarav ji"},
                {"role": "user", "content": "Haan ji confirm hai, kal ghar pe rahunga"},
            ],
            "recorded_url": "https://example.com/rec.wav",
            "user_data": {"order_id": "KW-T-1"},
        },
    )
    assert voice.status_code == 200
    assert voice.json()["outcome"] == "CONFIRMED_COD"

    state = _state(client)
    by_kind = {f["kind"]: f["status"] for f in state["followups"]}
    assert by_kind == {"COD_REMINDER": "SENT", "VOICE_FALLBACK": "SENT", "HOLD_EXPIRY": "CANCELLED"}
    assert any(m["kind"] == "call" and m["sender"] == "VOICE_AI" for m in state["conversation"])
    compliance = {i["key"]: i["met"] for i in state["compliance"]["items"]}
    assert compliance["followups"] and compliance["voice_fallback"] and compliance["stage_change"]


def test_hold_expiry_escalates_unanswered_order(client: TestClient) -> None:
    _create(client)
    client.post(f"/api/v1/dashboard/followups/advance?seconds={settings.FOLLOWUP_EXPIRY_SECONDS}")
    state = _state(client)
    assert state["orders"][0]["status"] == "ESCALATED_HUMAN"
    esc = state["escalations"][0]
    assert esc["trigger_category"] == "NO_RESPONSE_HOLD_EXPIRED" and esc["priority"] == "P3"


def test_stop_opts_out_and_cancels_every_buyer_followup(client: TestClient) -> None:
    _create(client)
    routed = client.post("/api/v1/tools/route-reply", json={"order_id": "KW-T-1", "message": "STOP"}).json()
    assert routed["intent"] == "STOP" and routed["next_action"] == "opt_out"
    state = _state(client)
    assert state["orders"][0]["opted_out"] is True
    assert all(f["status"] == "CANCELLED" for f in state["followups"])
    assert "opted-out" in json.loads(state["crm_events"][0]["tags_json"])
    # A due follow-up must not reach an opted-out buyer even if one were left scheduled
    assert client.post("/api/v1/dashboard/followups/advance?seconds=999").json()["executed"] == []


@pytest.mark.parametrize(
    ("text", "intent", "language"),
    [
        ("Yes, confirm my order", "CONFIRM", "en"),
        ("Haan confirm hai, Flat 402, Shiv Mandir ke paas", "ADDRESS_UPDATE", "hinglish"),
        ("Koi nahi aaya, call bhi nahi kiya", "FAKE_ATTEMPT", "hinglish"),
        ("मुझे यह ऑर्डर नहीं चाहिए", "CANCEL", "hi"),
        ("Please send the UPI payment link", "PAY_UPI", "en"),
        ("I will go to consumer court over this", "LEGAL_OR_CHARGEBACK_THREAT", "en"),
        ("Product is damaged and broken", "DAMAGE_OR_WRONG_ITEM", "en"),
        ("I want to talk to a human", "HUMAN", "en"),
        ("band karo ye messages", "STOP", "hinglish"),
        ("kal shaam ko deliver karna", "RESCHEDULE", "hinglish"),
        ("hmm", "UNKNOWN", "en"),
    ],
)
def test_reply_router_handles_english_hindi_hinglish(text: str, intent: str, language: str) -> None:
    routed = route_reply(text)
    assert routed["intent"] == intent
    assert routed["language"] == language


def test_tool_secret_accepts_either_header_name(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "KIPPS_TOOL_SHARED_SECRET", "s3cret-value-for-tests-1234")
    body = {"order_id": "missing"}
    assert client.post("/api/v1/tools/confirm-order", json=body).status_code == 401
    assert client.post("/api/v1/tools/confirm-order", json=body,
                       headers={"X-KavachWA-Secret": "s3cret-value-for-tests-1234"}).status_code == 200
    assert client.post("/api/v1/tools/confirm-order", json=body,
                       headers={"X-Tool-Secret": "s3cret-value-for-tests-1234"}).status_code == 200


def test_ndr_dispute_accepts_flow_text_values_and_escalates_repeat(client: TestClient) -> None:
    _create(client)
    client.post("/api/v1/tools/confirm-order", json={"order_id": "KW-T-1"})
    client.post("/api/v1/webhooks/courier-ndr",
                json={"order_id": "KW-T-1", "awb": "AWB123456", "attempts": 2, "reason_code": "CUSTOMER_NOT_AVAILABLE"})
    # Kipps Flow saves response values as text, so booleans/ints may arrive as strings
    resp = client.post("/api/v1/tools/submit-ndr-action", json={
        "order_id": "KW-T-1", "buyer_action": "DISPUTE_FAKE_ATTEMPT", "fake_attempt_claimed": "true",
        "attempt_count": "2", "proof_type": "CALL_LOG_SCREENSHOT",
        "proof_summary": "Call log shows no courier call between 10:00 and 18:00",
    }).json()
    assert resp["ok"] is True and resp["fake_attempt_flagged"] is True
    assert resp["requires_escalation"] is True and resp["ticket_id"].startswith("ESC-")
    state = _state(client)
    esc = state["escalations"][0]
    assert esc["priority"] == "P1" and esc["trigger_category"] == "FAKE_ATTEMPT_REPEAT"
    brief = json.loads(esc["handoff_brief_json"])
    assert brief["evidence"]["proof_type"] == "CALL_LOG_SCREENSHOT"
    assert "Filed the fake-attempt dispute with proof" in brief["ai_actions_taken"]
    assert brief["recommended_action"]
    assert "needs-human" in json.loads(state["crm_events"][0]["tags_json"])
    assert any(f["kind"] == "ESCALATION_SLA" and f["status"] == "SCHEDULED" for f in state["followups"])


def test_buyer_statement_alone_is_blocked_by_evidence_gate(client: TestClient) -> None:
    _create(client)
    resp = client.post("/api/v1/tools/submit-ndr-action", json={
        "order_id": "KW-T-1", "action": "REATTEMPT", "fake_attempt_claimed": True,
        "proof_type": "BUYER_STATEMENT", "proof_summary": "Nobody came to my house today at all",
    }).json()
    assert resp["ok"] is False and resp["reason"] == "MISSING_VERIFIABLE_PROOF"
    assert _state(client)["escalations"][0]["trigger_category"] == "MISSING_VERIFIABLE_PROOF"


def test_missing_proof_resolution_books_reattempt_without_claiming_a_dispute(client: TestClient) -> None:
    _create(client)
    client.post("/api/v1/tools/confirm-order", json={"order_id": "KW-T-1"})
    client.post("/api/v1/webhooks/courier-ndr",
                json={"order_id": "KW-T-1", "awb": "AWB123456", "attempts": 1, "reason_code": "CUSTOMER_NOT_AVAILABLE"})
    client.post("/api/v1/tools/submit-ndr-action", json={
        "order_id": "KW-T-1", "buyer_action": "DISPUTE_FAKE_ATTEMPT", "proof_type": "NONE",
        "proof_summary": "trust me"})
    esc = _state(client)["escalations"][0]
    brief = json.loads(esc["handoff_brief_json"])
    assert esc["trigger_category"] == "MISSING_VERIFIABLE_PROOF"
    assert brief["default_resolution"] == "REATTEMPT_NO_DISPUTE"
    # An unknown action from an older client falls back to the category default.
    done = client.post(f"/api/v1/dashboard/escalations/{esc['id']}/resolve",
                       json={"resolution_action": "SOMETHING_ELSE", "operator_note": "Booked a reattempt"}).json()
    assert done["ok"] is True and done["order_status"] == "REATTEMPT_SCHEDULED"
    buyer_msgs = [m["body"] for m in _state(client)["conversation"] if m["sender"] == "HUMAN_AGENT"]
    assert buyer_msgs and "dispute is approved" not in buyer_msgs[-1]


def test_dispute_summary_has_no_double_full_stop(client: TestClient) -> None:
    _create(client)
    client.post("/api/v1/tools/confirm-order", json={"order_id": "KW-T-1"})
    client.post("/api/v1/webhooks/courier-ndr",
                json={"order_id": "KW-T-1", "awb": "AWB123456", "attempts": 2, "reason_code": "CUSTOMER_NOT_AVAILABLE"})
    client.post("/api/v1/tools/submit-ndr-action", json={
        "order_id": "KW-T-1", "buyer_action": "DISPUTE_FAKE_ATTEMPT", "fake_attempt_claimed": True,
        "attempt_count": 2, "proof_type": "CALL_LOG_SCREENSHOT",
        "proof_summary": "Call log shows no courier call between 10:00 and 18:00."})
    summary = _state(client)["escalations"][0]["summary_dossier"]
    assert ".." not in summary


def test_razorpay_redelivery_is_applied_once(client: TestClient) -> None:
    _create(client)
    link = client.post("/api/v1/tools/create-upi-link", json={"order_id": "KW-T-1"}).json()
    raw = json.dumps({"event": "payment_link.paid", "payload": {
        "payment_link": {"entity": {"id": link["upi_link_id"], "status": "paid", "notes": {"order_id": "KW-T-1"}}},
        "payment": {"entity": {"id": "pay_1", "amount": link["payable_amount_inr"] * 100, "currency": "INR"}}}}).encode()
    headers = {"Content-Type": "application/json", "X-Razorpay-Signature": _sign(raw), "x-razorpay-event-id": "evt_1"}
    assert client.post("/api/v1/webhooks/razorpay", content=raw, headers=headers).json()["ok"] is True
    again = client.post("/api/v1/webhooks/razorpay", content=raw, headers=headers).json()
    assert again["duplicate"] is True
    confirmations = [l for l in _state(client)["audit_logs"] if l["step_name"] == "UPI_PAYMENT_CONFIRMED"]
    assert len(confirmations) == 1


def test_resolving_escalation_clears_needs_human_and_sla(client: TestClient) -> None:
    _create(client)
    esc = client.post("/api/v1/tools/escalate-to-ops", json={
        "order_id": "KW-T-1", "trigger_category": "HUMAN_REQUESTED", "summary_dossier": "Buyer asked for a person."}).json()
    assert esc["priority"] == "P2" and esc["sla_due_at"]
    ticket = int(esc["ticket_id"].split("-")[1])
    done = client.post(f"/api/v1/dashboard/escalations/{ticket}/resolve",
                       json={"resolution_action": "CONFIRM_COD", "operator_note": "Called buyer"}).json()
    assert done["ok"] is True and done["order_status"] == "CONFIRMED_COD"
    state = _state(client)
    assert "needs-human" not in json.loads(state["crm_events"][0]["tags_json"])
    assert all(f["status"] != "SCHEDULED" for f in state["followups"] if f["kind"] == "ESCALATION_SLA")
    assert any(m["sender"] == "HUMAN_AGENT" for m in state["conversation"])
    assert client.post(f"/api/v1/dashboard/escalations/{ticket}/resolve", json={}).json()["reason"] == "ALREADY_RESOLVED"


def test_delivery_after_ndr_rescue_realizes_saving_and_asks_feedback(client: TestClient) -> None:
    _create(client)
    client.post("/api/v1/tools/confirm-order", json={"order_id": "KW-T-1"})
    client.post("/api/v1/webhooks/courier-ndr", json={"order_id": "KW-T-1", "attempt_count": 1})
    client.post("/api/v1/tools/submit-ndr-action", json={"order_id": "KW-T-1", "action": "REATTEMPT"})
    delivered = client.post("/api/v1/webhooks/courier-delivered", json={"order_id": "KW-T-1"}).json()
    assert delivered["rupees_saved_delta"] == 215
    client.post(f"/api/v1/dashboard/followups/advance?seconds={settings.FOLLOWUP_FEEDBACK_SECONDS}")
    state = _state(client)
    assert state["kpis"]["avoidable_freight_saved_inr"] == 215
    assert any(f["kind"] == "FEEDBACK_REQUEST" and f["status"] == "SENT" for f in state["followups"])
    assert state["orders"][0]["crm_stage"] == "delivered"


def test_post_dispatch_pincode_change_opens_escalation(client: TestClient) -> None:
    _create(client)
    client.post("/api/v1/tools/confirm-order", json={"order_id": "KW-T-1"})
    client.post("/api/v1/webhooks/out-for-delivery", json={"order_id": "KW-T-1"})
    resp = client.post("/api/v1/tools/enrich-address", json={
        "order_id": "KW-T-1", "corrected_address": "Office, Connaught Place", "new_pincode": "110001"}).json()
    assert resp["requires_escalation"] is True and resp["ticket_id"].startswith("ESC-")
    assert _state(client)["escalations"][0]["trigger_category"] == "PINCODE_CHANGE"


def test_full_demo_meets_every_submission_requirement(client: TestClient) -> None:
    result = client.post("/api/v1/dashboard/simulate/full-demo/sync").json()
    assert result["compliance"]["met"] == result["compliance"]["total"] == 5
    state = _state(client)
    assert state["kpis"]["avoidable_freight_saved_inr"] >= 215
    assert state["kpis"]["followups_sent"] >= 3
    assert state["kpis"]["opted_out"] >= 1
    assert {"FAKE_ATTEMPT_REPEAT", "MISSING_VERIFIABLE_PROOF"} <= {e["trigger_category"] for e in state["escalations"]}
    kinds = {m["kind"] for m in state["conversation"]}
    assert {"template", "voice_note", "payment_link", "image", "call", "handoff"} <= kinds


def test_dashboard_buttons_work_without_a_request_body(client: TestClient) -> None:
    """The dashboard posts simulator buttons with no JSON body; none of them may 422."""
    sim = "/api/v1/dashboard/simulate"
    assert client.post(f"{sim}/high-risk-cod").status_code == 200
    voice = client.post(f"{sim}/buyer-voice-note")
    assert voice.status_code == 200, voice.text
    assert voice.json()["intent"] == "ADDRESS_UPDATE"
    reply = client.post(f"{sim}/buyer-reply")
    assert reply.status_code == 200, reply.text
    assert reply.json()["intent"] == "CONFIRM"
    order = _state(client)["orders"][0]
    assert order["status"] in {"CONFIRMED_COD", "PREPAID_CONVERTED"}
    assert order["address_enriched"].startswith("Flat 402")


def test_migration_adds_columns_to_an_older_database(tmp_path: Path) -> None:
    db_file = tmp_path / "old.db"
    conn = sqlite3.connect(db_file)
    conn.execute("CREATE TABLE orders (id TEXT PRIMARY KEY, customer_name TEXT, phone TEXT, item_summary TEXT, "
                 "cod_amount_inr INTEGER, address_raw TEXT, pincode TEXT)")
    conn.execute("INSERT INTO orders VALUES ('OLD-1','A','+919800000000','x',100,'addr','110001')")
    conn.commit()
    conn.close()
    database.configure_engine(f"sqlite:///{db_file}")
    database.create_db_and_tables()
    cols = {row[1] for row in sqlite3.connect(db_file).execute("PRAGMA table_info(orders)")}
    assert {"crm_stage", "opted_out", "preferred_language", "status"} <= cols
    with Session(database.engine) as session:
        assert session.get(Order, "OLD-1").crm_stage == "new_order"


def test_live_crm_mode_never_writes_to_a_phone_outside_the_allowlist(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def forbidden(*_args, **_kwargs):
        raise AssertionError("Kipps must not be called for a non-allowlisted phone")

    monkeypatch.setattr(settings, "KIPPS_CRM_MODE", "live")
    monkeypatch.setattr(settings, "KIPPS_API_KEY", "kipps_test_key_not_real")
    monkeypatch.setattr(settings, "KIPPS_SEND_ALLOWLIST", "+919999999999")
    monkeypatch.setattr(settings, "ORDER_CREATED_WEBHOOK_SECRET", "test_order_secret")
    monkeypatch.setattr(kipps_client, "_request", forbidden)
    raw = json.dumps(HIGH_RISK_ORDER).encode("utf-8")
    sig = hmac.new(b"test_order_secret", raw, hashlib.sha256).hexdigest()
    resp = client.post(
        "/api/v1/webhooks/order-created",
        content=raw,
        headers={"Content-Type": "application/json", "X-KavachWA-Signature": sig},
    )
    assert resp.status_code == 200, resp.text
    with Session(database.engine) as session:
        events = session.exec(select(CrmSyncEvent)).all()
    assert events and all(e.status == "SKIPPED" for e in events)


def test_live_push_keeps_merchant_tags_and_merges_fields(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    database.configure_engine(f"sqlite:///{tmp_path / 'push.db'}")
    database.create_db_and_tables()
    with Session(database.engine) as session:
        event = CrmSyncEvent(order_id="X", phone_masked="***", mode="live", operation="UPSERT", stage="cod_confirmed",
                             trigger="T", status="PENDING")
        session.add(event)
        session.commit()
        event_id = event.id
    sent: dict = {}

    async def fake_find(_phone):
        return {"id": "c-1", "tags": [{"name": "vip"}, {"name": "stage-old"}], "custom_fields": {"other": 1}}

    class Ok:
        status_code = 200
        is_success = True

        @staticmethod
        def json():
            return {"id": "c-1"}

    async def fake_patch(contact_id, body):
        sent.update(contact_id=contact_id, body=body)
        return Ok()

    monkeypatch.setattr(kipps_client, "find_contact", fake_find)
    monkeypatch.setattr(kipps_client, "patch_contact", fake_patch)
    update = {"first_name": "A", "last_name": "", "tags": ["kavachwa", "stage-cod-confirmed"],
              "custom_fields": {"kavach_stage": "cod_confirmed"}, "assignee": None}
    asyncio.run(kipps_crm.push_contact_live(event_id, "+919811100101", update))
    assert sent["contact_id"] == "c-1"
    assert sent["body"]["tags"] == ["kavachwa", "stage-cod-confirmed", "vip"]
    assert sent["body"]["custom_fields"] == {"other": 1, "kavach_stage": "cod_confirmed"}
    with Session(database.engine) as session:
        assert session.get(CrmSyncEvent, event_id).status == "SYNCED"


def test_followup_claim_prevents_double_send(client: TestClient) -> None:
    _create(client)
    with Session(database.engine) as session:
        followup = session.exec(select(FollowUp).where(FollowUp.kind == "COD_REMINDER")).one()
        followup.status = "RUNNING"  # another worker already claimed it
        session.add(followup)
        session.commit()
    executed = client.post(f"/api/v1/dashboard/followups/advance?seconds={settings.FOLLOWUP_REMINDER_SECONDS}").json()
    assert all(e["kind"] != "COD_REMINDER" for e in executed["executed"])
