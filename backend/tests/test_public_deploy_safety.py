"""TDD tests for P1 public-deploy safety: admin guard, live secret validation, order-created HMAC."""

from __future__ import annotations

import base64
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

from app.config import DEFAULT_RAZORPAY_WEBHOOK_SECRET, settings, validate_production_secrets
from app.database import get_session
from app.main import app


@pytest.fixture()
def client(tmp_path: Path):
    """Isolated TestClient backed by a fresh temp SQLite database."""
    db_file = tmp_path / "test_p1_safety.db"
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


def _order_payload(order_id: str = "KW-HMAC-1") -> dict:
    return {
        "order_id": order_id,
        "customer_name": "Aarav Verma",
        "phone": "+919811104200",
        "item_summary": "Velocity Knit Sneakers",
        "cod_amount_inr": 1899,
        "address_raw": "Gomti Nagar Lucknow",
        "pincode": "226010",
    }


def _sign_hex(raw_body: bytes, secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()


def _sign_b64(raw_body: bytes, secret: str) -> str:
    return base64.b64encode(hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).digest()).decode("ascii")


# ---------------------------------------------------------------- admin guard


def test_admin_guard_protects_dashboard_and_simulator_writes(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "KAVACH_ADMIN_TOKEN", "s3cret-token")

    # Dashboard write
    assert client.post("/api/v1/dashboard/reset").status_code == 401
    assert client.post("/api/v1/dashboard/reset", headers={"X-Admin-Token": "wrong"}).status_code == 401
    assert client.post("/api/v1/dashboard/reset", headers={"X-Admin-Token": "s3cret-token"}).status_code == 200

    # Simulator write (mounted under /api/v1/dashboard/simulate/*)
    assert client.post("/api/v1/dashboard/simulate/high-risk-cod").status_code == 401
    assert (
        client.post("/api/v1/dashboard/simulate/high-risk-cod", headers={"X-Admin-Token": "forged"}).status_code == 401
    )
    assert (
        client.post(
            "/api/v1/dashboard/simulate/high-risk-cod",
            headers={"X-Admin-Token": "s3cret-token"},
        ).status_code
        == 200
    )

    # /api/v1/simulator/* prefix is also guarded (401 before 404 when unauthorized)
    assert client.post("/api/v1/simulator/anything").status_code == 401
    assert client.post("/api/v1/simulator/anything", headers={"X-Admin-Token": "wrong"}).status_code == 401
    assert client.post("/api/v1/simulator/anything", headers={"X-Admin-Token": "s3cret-token"}).status_code == 404

    # Read-only GET endpoints remain public
    assert client.get("/api/v1/dashboard/state").status_code == 200
    assert client.get("/api/v1/health").status_code == 200


def test_admin_guard_allows_local_dev_when_unset(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "KAVACH_ADMIN_TOKEN", "")
    assert client.post("/api/v1/dashboard/reset").status_code == 200
    assert client.post("/api/v1/dashboard/simulate/high-risk-cod").status_code == 200


# ------------------------------------------------- live-mode secret validation


def _set_valid_live_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "RAZORPAY_WEBHOOK_SECRET", "prod_rzp_secret_1234567890")
    monkeypatch.setattr(settings, "KIPPS_TOOL_SHARED_SECRET", "prod_kipps_tool_secret_1234567890")
    monkeypatch.setattr(settings, "COURIER_WEBHOOK_SECRET", "prod_courier_secret_1234567890")
    monkeypatch.setattr(settings, "COURIER_WEBHOOK_API_KEY", "")


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("KIPPS_CRM_MODE", "live"),
        ("RAZORPAY_MOCK_MODE", False),
        ("MOCK_COURIER_MODE", False),
    ],
)
def test_startup_refuses_default_razorpay_secret_outside_mock(
    monkeypatch: pytest.MonkeyPatch, field: str, value: object
):
    _set_valid_live_secrets(monkeypatch)
    monkeypatch.setattr(settings, field, value)
    monkeypatch.setattr(settings, "RAZORPAY_WEBHOOK_SECRET", DEFAULT_RAZORPAY_WEBHOOK_SECRET)

    with pytest.raises((RuntimeError, ValueError), match="RAZORPAY_WEBHOOK_SECRET"):
        validate_production_secrets(settings)

    with pytest.raises((RuntimeError, ValueError), match="RAZORPAY_WEBHOOK_SECRET"):
        with TestClient(app):
            pass


def test_startup_refuses_empty_razorpay_secret_outside_mock(monkeypatch: pytest.MonkeyPatch):
    _set_valid_live_secrets(monkeypatch)
    monkeypatch.setattr(settings, "RAZORPAY_MOCK_MODE", False)
    monkeypatch.setattr(settings, "RAZORPAY_WEBHOOK_SECRET", "")

    with pytest.raises((RuntimeError, ValueError), match="RAZORPAY_WEBHOOK_SECRET"):
        validate_production_secrets(settings)


def test_startup_refuses_empty_tool_secret_outside_mock(monkeypatch: pytest.MonkeyPatch):
    _set_valid_live_secrets(monkeypatch)
    monkeypatch.setattr(settings, "KIPPS_CRM_MODE", "live")
    monkeypatch.setattr(settings, "KIPPS_TOOL_SHARED_SECRET", "")

    with pytest.raises((RuntimeError, ValueError), match="KIPPS_TOOL_SHARED_SECRET"):
        validate_production_secrets(settings)


def test_startup_refuses_empty_courier_secret_outside_mock(monkeypatch: pytest.MonkeyPatch):
    _set_valid_live_secrets(monkeypatch)
    monkeypatch.setattr(settings, "MOCK_COURIER_MODE", False)
    monkeypatch.setattr(settings, "COURIER_WEBHOOK_SECRET", "")
    monkeypatch.setattr(settings, "COURIER_WEBHOOK_API_KEY", "")

    with pytest.raises((RuntimeError, ValueError), match="COURIER_WEBHOOK_SECRET"):
        validate_production_secrets(settings)


def test_startup_succeeds_outside_mock_with_all_secrets_set(monkeypatch: pytest.MonkeyPatch):
    _set_valid_live_secrets(monkeypatch)
    monkeypatch.setattr(settings, "KIPPS_CRM_MODE", "live")
    monkeypatch.setattr(settings, "RAZORPAY_MOCK_MODE", False)
    monkeypatch.setattr(settings, "MOCK_COURIER_MODE", False)

    validate_production_secrets(settings)


# --------------------------------------------------- order-created HMAC auth


def test_order_created_hmac_required_when_secret_configured(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    secret = "order_webhook_secret_xyz"
    monkeypatch.setattr(settings, "ORDER_CREATED_WEBHOOK_SECRET", secret)
    raw = json.dumps(_order_payload("KW-HMAC-1")).encode("utf-8")

    # Missing signature -> 401
    assert (
        client.post("/api/v1/webhooks/order-created", content=raw, headers={"Content-Type": "application/json"}).status_code
        == 401
    )
    # Forged signature -> 401
    assert (
        client.post(
            "/api/v1/webhooks/order-created",
            content=raw,
            headers={"Content-Type": "application/json", "X-KavachWA-Signature": "deadbeef"},
        ).status_code
        == 401
    )
    # Valid hex signature (X-KavachWA-Signature) -> 200
    ok_hex = client.post(
        "/api/v1/webhooks/order-created",
        content=raw,
        headers={"Content-Type": "application/json", "X-KavachWA-Signature": _sign_hex(raw, secret)},
    )
    assert ok_hex.status_code == 200
    assert ok_hex.json()["order_id"] == "KW-HMAC-1"

    # Valid base64 signature (X-Shopify-Hmac-Sha256) -> 200
    raw2 = json.dumps(_order_payload("KW-HMAC-2")).encode("utf-8")
    ok_b64 = client.post(
        "/api/v1/webhooks/order-created",
        content=raw2,
        headers={"Content-Type": "application/json", "X-Shopify-Hmac-Sha256": _sign_b64(raw2, secret)},
    )
    assert ok_b64.status_code == 200
    assert ok_b64.json()["order_id"] == "KW-HMAC-2"


def test_order_created_rejects_unsigned_outside_mock_mode(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "KIPPS_CRM_MODE", "live")
    monkeypatch.setattr(settings, "ORDER_CREATED_WEBHOOK_SECRET", "")
    raw = json.dumps(_order_payload("KW-HMAC-LIVE")).encode("utf-8")

    resp = client.post("/api/v1/webhooks/order-created", content=raw, headers={"Content-Type": "application/json"})
    assert resp.status_code == 401


def test_order_created_allows_unsigned_in_mock_mode_without_secret(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "KIPPS_CRM_MODE", "mock")
    monkeypatch.setattr(settings, "RAZORPAY_MOCK_MODE", True)
    monkeypatch.setattr(settings, "MOCK_COURIER_MODE", True)
    monkeypatch.setattr(settings, "ORDER_CREATED_WEBHOOK_SECRET", "")

    resp = client.post("/api/v1/webhooks/order-created", json=_order_payload("KW-HMAC-MOCK"))
    assert resp.status_code == 200
    assert resp.json()["order_id"] == "KW-HMAC-MOCK"
