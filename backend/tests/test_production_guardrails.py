"""Automated tests for Phase 4 machine-enforced guardrails, DPDP masking, and evidence packs."""

import hashlib
import hmac
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlmodel import SQLModel, Session, create_engine

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import settings
from app.database import get_session
from app.main import app
from app.services.guardrails import mask_address_dpdp, mask_phone_dpdp


@pytest.fixture()
def client(tmp_path: Path):
    """Provide isolated TestClient backed by a fresh temp SQLite database."""
    db_file = tmp_path / "test_guardrails.db"
    test_engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
    )
    SQLModel.metadata.create_all(test_engine)

    def override_get_session():
        with Session(test_engine) as session:
            yield session

    app.dependency_overrides[get_session] = override_get_session
    with TestClient(app) as tc:
        yield tc
    app.dependency_overrides.clear()
    test_engine.dispose()


def _sign(raw_body: bytes) -> str:
    return hmac.new(
        (settings.RAZORPAY_WEBHOOK_SECRET or "").encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()


def test_dpdp_pii_masking():
    """Indian phone numbers and unit numbers are masked for external evidence bundles."""
    assert mask_phone_dpdp("+919811104200") == "+9198****4200"
    assert mask_phone_dpdp("9811104200") == "+9198****4200"
    assert mask_phone_dpdp("123") == "***"
    assert "[UNIT]" in mask_address_dpdp("B-42, Vibhuti Khand, Gomti Nagar, Lucknow")


def test_evidence_gate_blocks_unsubstantiated_fake_ndr(client: TestClient):
    """Fake-attempt disputes missing substantive proof are blocked deterministically."""
    create_resp = client.post(
        "/api/v1/webhooks/order-created",
        json={
            "order_id": "KW-GATE-1",
            "customer_name": "Riya Singh",
            "phone": "+919811109999",
            "item_summary": "Kurta Set",
            "cod_amount_inr": 1599,
            "address_raw": "Gomti Nagar Lucknow",
            "pincode": "226010",
        },
    )
    assert create_resp.status_code == 200

    blocked = client.post(
        "/api/v1/tools/submit-ndr-action",
        json={
            "order_id": "KW-GATE-1",
            "action": "REATTEMPT",
            "fake_attempt_claimed": True,
            "proof_type": "",
            "proof_summary": "",
        },
    )
    assert blocked.status_code == 200
    data = blocked.json()
    assert data["ok"] is False
    assert data["requires_escalation"] is True
    assert data["evidence_status"] == "NEEDS_HUMAN_PROOF"
    assert data["reason"] == "MISSING_VERIFIABLE_PROOF"

    # Guardrails telemetry reflects the block
    telemetry = client.get("/api/v1/dashboard/guardrails")
    assert telemetry.status_code == 200
    assert telemetry.json()["guardrails"]["evidence_gate_blocks"] >= 1


def test_evidence_pack_sha256_integrity_and_dpdp_masking(client: TestClient):
    """Evidence pack returns canonical SHA-256 digest and hides raw phone when masked=true."""
    client.post(
        "/api/v1/webhooks/order-created",
        json={
            "order_id": "KW-PACK-1",
            "customer_name": "Vikram Rao",
            "phone": "+919811107777",
            "item_summary": "Trail Running Shoes",
            "cod_amount_inr": 2199,
            "address_raw": "B-14 Gomti Nagar",
            "pincode": "226010",
        },
    )
    client.post(
        "/api/v1/tools/submit-ndr-action",
        json={
            "order_id": "KW-PACK-1",
            "action": "REATTEMPT",
            "fake_attempt_claimed": True,
            "proof_type": "CALL_LOG_SCREENSHOT",
            "proof_summary": "Vision AI verified call log: 0 incoming calls from courier today.",
        },
    )

    resp = client.get("/api/v1/dashboard/evidence-pack/KW-PACK-1?masked=true")
    assert resp.status_code == 200
    pack = resp.json()["evidence_pack"]
    assert pack["dpdp_masked"] is True
    assert pack["order"]["customer_phone"] == "+9198****7777"
    assert pack["integrity"]["algorithm"] == "SHA-256"

    # Verify SHA-256 matches canonical core bundle
    digest_reported = pack["integrity"]["sha256"]
    core = {k: v for k, v in pack.items() if k != "integrity"}
    canonical = json.dumps(core, sort_keys=True, separators=(",", ":")).encode("utf-8")
    assert hashlib.sha256(canonical).hexdigest() == digest_reported


def test_escalation_human_resolution_closes_loop(client: TestClient):
    """Human-in-the-loop resolution transitions escalation OPEN -> RESOLVED and updates order."""
    client.post(
        "/api/v1/webhooks/order-created",
        json={
            "order_id": "KW-HITL-1",
            "customer_name": "Ananya Joshi",
            "phone": "+919811108888",
            "item_summary": "Leather Tote",
            "cod_amount_inr": 1999,
            "address_raw": "Indira Nagar Lucknow",
            "pincode": "226016",
        },
    )
    esc_resp = client.post(
        "/api/v1/tools/escalate-to-ops",
        json={
            "order_id": "KW-HITL-1",
            "trigger_category": "FAKE_ATTEMPT_REPEAT",
            "summary_dossier": "Attempt #2 fake NDR verified with call-log screenshot.",
        },
    )
    assert esc_resp.status_code == 200
    ticket_id = int(esc_resp.json()["ticket_id"].replace("ESC-", ""))

    resolve_resp = client.post(
        f"/api/v1/dashboard/escalations/{ticket_id}/resolve",
        json={
            "resolution_action": "APPROVED_DISPUTE",
            "operator_note": "Approved dispute pack for courier claim.",
        },
    )
    assert resolve_resp.status_code == 200
    res_data = resolve_resp.json()
    assert res_data["ok"] is True
    assert res_data["escalation_status"] == "RESOLVED"
    assert res_data["order_status"] == "REATTEMPT_SCHEDULED"


def test_razorpay_malformed_json_returns_400(client: TestClient):
    """Signed malformed JSON payload returns HTTP 400 cleanly instead of 500."""
    raw = b"{not-valid-json"
    resp = client.post(
        "/api/v1/webhooks/razorpay",
        content=raw,
        headers={
            "Content-Type": "application/json",
            "X-Razorpay-Signature": _sign(raw),
        },
    )
    assert resp.status_code == 400
