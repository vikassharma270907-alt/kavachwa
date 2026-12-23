"""TDD tests for P2 (Holdout experiment + Courier scorecard) and P3 (Merchant settings)."""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlmodel import SQLModel, Session, create_engine, select

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import settings
from app.database import _add_missing_columns, get_session
from app.main import app
from app.models import AgentAuditLog, FollowUp, NdrEvent, Order
from app.services.razorpay_client import MAX_UPI_DISCOUNT_INR, compute_upi_discount


def _expected_holdout(order_id: str, holdout_pct: float = 10.0) -> bool:
    bucket = int(hashlib.sha256(order_id.encode("utf-8")).hexdigest()[:8], 16) % 10000
    return bucket < round(holdout_pct * 100)


def _find_order_ids(target_holdout: bool, count: int, holdout_pct: float = 10.0, prefix: str = "KW-H") -> list[str]:
    found: list[str] = []
    idx = 0
    while len(found) < count:
        oid = f"{prefix}-{idx}"
        idx += 1
        if _expected_holdout(oid, holdout_pct) is target_holdout:
            found.append(oid)
    return found


@pytest.fixture()
def db_and_client(tmp_path: Path):
    """Isolated TestClient + SQLite engine backed by a fresh temp database."""
    db_file = tmp_path / "test_p2_p3.db"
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
        yield test_engine, tc
    app.dependency_overrides.clear()
    test_engine.dispose()


def _high_risk_payload(order_id: str, phone: str = "+919811104200") -> dict:
    return {
        "order_id": order_id,
        "customer_name": "Aarav Verma",
        "phone": phone,
        "item_summary": "Velocity Knit Sneakers",
        "cod_amount_inr": 2499,
        "address_raw": "Gomti Nagar Lucknow",
        "pincode": "226010",
    }


# ------------------------------------------------------------------ P2 Holdout


def test_holdout_assignment_is_deterministic_and_respects_pct(db_and_client):
    from app.services.experiment import is_in_holdout

    ids = [f"KW-DET-{i}" for i in range(500)]
    first = [is_in_holdout(oid, 10.0) for oid in ids]
    second = [is_in_holdout(oid, 10.0) for oid in ids]
    assert first == second

    for oid in ids[:50]:
        assert is_in_holdout(oid, 10.0) is _expected_holdout(oid, 10.0)

    # 0% puts none in holdout; 50% puts roughly half
    assert not any(is_in_holdout(oid, 0.0) for oid in ids)
    count_50 = sum(1 for oid in ids if is_in_holdout(oid, 50.0))
    assert 200 <= count_50 <= 300


def test_holdout_risky_order_skips_intervention_and_logs_decision(db_and_client):
    engine, client = db_and_client
    holdout_id = _find_order_ids(True, 1, holdout_pct=10.0, prefix="KW-CTRL")[0]
    treatment_id = _find_order_ids(False, 1, holdout_pct=10.0, prefix="KW-TRT")[0]

    # Holdout risky COD order skips verification workflow & follow-ups
    r_ctrl = client.post("/api/v1/webhooks/order-created", json=_high_risk_payload(holdout_id, "+919811104201"))
    assert r_ctrl.status_code == 200
    body_ctrl = r_ctrl.json()
    assert body_ctrl["in_holdout"] is True
    assert body_ctrl["status"] != "HOLD_PENDING_VERIFY"
    assert body_ctrl["kipps_trigger"]["sent"] is False

    # Treatment risky COD order proceeds through verification workflow
    r_trt = client.post("/api/v1/webhooks/order-created", json=_high_risk_payload(treatment_id, "+919811104202"))
    assert r_trt.status_code == 200
    body_trt = r_trt.json()
    assert body_trt["in_holdout"] is False
    assert body_trt["status"] == "HOLD_PENDING_VERIFY"

    with Session(engine) as session:
        ctrl_order = session.get(Order, holdout_id)
        assert ctrl_order is not None and ctrl_order.in_holdout is True

        ctrl_followups = session.exec(select(FollowUp).where(FollowUp.order_id == holdout_id)).all()
        assert ctrl_followups == []

        ctrl_logs = session.exec(select(AgentAuditLog).where(AgentAuditLog.order_id == holdout_id)).all()
        assert any(
            "holdout" in log.decision_detail.lower() and "no intervention" in log.decision_detail.lower()
            for log in ctrl_logs
        )

        trt_followups = session.exec(select(FollowUp).where(FollowUp.order_id == treatment_id)).all()
        assert len(trt_followups) >= 1


def test_order_created_reads_configured_holdout_pct_from_settings(db_and_client):
    engine, client = db_and_client
    # Set holdout to 0% -> even a 10%-holdout ID must NOT be in holdout
    oid_10pct = _find_order_ids(True, 1, holdout_pct=10.0, prefix="KW-CFG")[0]
    put = client.put("/api/v1/dashboard/settings", json={"merchant_id": "default", "holdout_pct": 0.0})
    assert put.status_code == 200

    res = client.post("/api/v1/webhooks/order-created", json=_high_risk_payload(oid_10pct, "+919811104203"))
    assert res.status_code == 200
    assert res.json()["in_holdout"] is False

    # Set holdout to 50% -> pick an ID that is False at 10% but True at 50%
    oid_50pct = next(
        f"KW-CFG50-{i}"
        for i in range(500)
        if not _expected_holdout(f"KW-CFG50-{i}", 10.0) and _expected_holdout(f"KW-CFG50-{i}", 50.0)
    )
    put50 = client.put("/api/v1/dashboard/settings", json={"merchant_id": "default", "holdout_pct": 50.0})
    assert put50.status_code == 200

    res2 = client.post("/api/v1/webhooks/order-created", json=_high_risk_payload(oid_50pct, "+919811104204"))
    assert res2.status_code == 200
    assert res2.json()["in_holdout"] is True


def test_holdout_dashboard_not_enough_data_then_measured_lift(db_and_client):
    engine, client = db_and_client

    # Below threshold: 3 control, 3 treatment
    with Session(engine) as session:
        for i in range(3):
            session.add(
                Order(
                    id=f"C-LOW-{i}",
                    customer_name="C",
                    phone=f"+9190000001{i:02d}",
                    item_summary="Item",
                    cod_amount_inr=1200,
                    address_raw="Addr",
                    pincode="226010",
                    status="RTO_CONFIRMED" if i == 0 else "DELIVERED",
                    in_holdout=True,
                )
            )
            session.add(
                Order(
                    id=f"T-LOW-{i}",
                    customer_name="T",
                    phone=f"+9190000002{i:02d}",
                    item_summary="Item",
                    cod_amount_inr=1200,
                    address_raw="Addr",
                    pincode="226010",
                    status="DELIVERED",
                    in_holdout=False,
                )
            )
        session.commit()

    r_low = client.get("/api/v1/dashboard/holdout")
    assert r_low.status_code == 200
    low = r_low.json()
    assert low["min_sample_per_group"] == 10
    assert low["has_enough_data"] is False
    assert low["status"] == "not enough data"
    assert low["lift_pp"] is None
    assert low["control"]["total"] == 3
    assert low["treatment"]["total"] == 3

    # Add 7 more to each group -> 10 control (4 RTO -> 0.4), 10 treatment (1 RTO -> 0.1)
    with Session(engine) as session:
        for i in range(3, 10):
            session.add(
                Order(
                    id=f"C-LOW-{i}",
                    customer_name="C",
                    phone=f"+9190000001{i:02d}",
                    item_summary="Item",
                    cod_amount_inr=1200,
                    address_raw="Addr",
                    pincode="226010",
                    status="RTO_CONFIRMED" if i < 6 else "DELIVERED",
                    in_holdout=True,
                )
            )
            session.add(
                Order(
                    id=f"T-LOW-{i}",
                    customer_name="T",
                    phone=f"+9190000002{i:02d}",
                    item_summary="Item",
                    cod_amount_inr=1200,
                    address_raw="Addr",
                    pincode="226010",
                    status="RTO_CONFIRMED" if i == 3 else "DELIVERED",
                    in_holdout=False,
                )
            )
        session.commit()

    r_ok = client.get("/api/v1/dashboard/holdout")
    assert r_ok.status_code == 200
    ok = r_ok.json()
    assert ok["has_enough_data"] is True
    assert ok["status"] == "measured"
    assert ok["control"] == {
        "total": 10,
        "resolved": 10,
        "returned_rto": 4,
        "delivered": 6,
        "cancelled_pre_dispatch": 0,
        "rto_rate": 0.4,
    }
    assert ok["treatment"] == {
        "total": 10,
        "resolved": 10,
        "returned_rto": 1,
        "delivered": 9,
        "cancelled_pre_dispatch": 0,
        "rto_rate": 0.1,
    }
    assert ok["lift_pp"] == pytest.approx(30.0)


def test_sqlite_migration_adds_in_holdout_column(tmp_path: Path):
    """Older SQLite DBs without orders.in_holdout get the column via _add_missing_columns."""
    db_file = tmp_path / "legacy.db"
    legacy_engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    with legacy_engine.begin() as conn:
        conn.exec_driver_sql(
            """
            CREATE TABLE orders (
                id VARCHAR PRIMARY KEY,
                customer_name VARCHAR NOT NULL,
                phone VARCHAR NOT NULL,
                item_summary VARCHAR NOT NULL,
                cod_amount_inr INTEGER NOT NULL,
                address_raw VARCHAR NOT NULL,
                pincode VARCHAR NOT NULL
            )
            """
        )
    added = _add_missing_columns(legacy_engine)
    assert "orders.in_holdout" in added
    legacy_engine.dispose()


# -------------------------------------------------------- P2 Courier scorecard


def test_courier_scorecard_ratio_min_sample_and_alert(db_and_client):
    engine, client = db_and_client

    with Session(engine) as session:
        # Courier A: 5 shipments, 1 verified fake NDR -> rate 0.20 >= 0.15, enough sample -> alert True
        for i in range(5):
            oid = f"CA-{i}"
            session.add(
                Order(
                    id=oid,
                    customer_name="Buyer",
                    phone=f"+9191000001{i:02d}",
                    item_summary="Item",
                    cod_amount_inr=1500,
                    address_raw="Addr",
                    pincode="226010",
                    courier_name="FastShip Express",
                    awb_code=f"AWB-CA-{i}",
                    status="NDR_ACTIVE" if i < 2 else "DELIVERED",
                )
            )
        # Verified fake NDR with proof
        session.add(
            NdrEvent(
                order_id="CA-0",
                awb_code="AWB-CA-0",
                courier_name="FastShip Express",
                reason_code="CUSTOMER_NOT_AVAILABLE",
                fake_attempt_flagged=True,
                proof_type="CALL_LOG_SCREENSHOT",
                proof_summary="Zero incoming calls on 12 Dec between 2pm and 5pm.",
            )
        )
        # Unsubstantiated fake NDR (no verifiable proof) must NOT count
        session.add(
            NdrEvent(
                order_id="CA-1",
                awb_code="AWB-CA-1",
                courier_name="FastShip Express",
                reason_code="CUSTOMER_NOT_AVAILABLE",
                fake_attempt_flagged=True,
                proof_type=None,
                proof_summary="nobody came",
            )
        )

        # Courier B: 4 shipments (< min_sample=5), 2 verified fake NDRs -> rate 0.50, alert MUST be False
        for i in range(4):
            oid = f"CB-{i}"
            session.add(
                Order(
                    id=oid,
                    customer_name="Buyer",
                    phone=f"+9191000002{i:02d}",
                    item_summary="Item",
                    cod_amount_inr=1500,
                    address_raw="Addr",
                    pincode="226010",
                    courier_name="SmallCo Logistics",
                    awb_code=f"AWB-CB-{i}",
                    status="NDR_ACTIVE" if i < 2 else "DELIVERED",
                )
            )
        for i in range(2):
            session.add(
                NdrEvent(
                    order_id=f"CB-{i}",
                    awb_code=f"AWB-CB-{i}",
                    courier_name="SmallCo Logistics",
                    reason_code="CUSTOMER_NOT_AVAILABLE",
                    fake_attempt_flagged=True,
                    proof_type="SMS_SCREENSHOT",
                    proof_summary="Carrier SMS timestamped after buyer answered at home.",
                )
            )

        # Courier C: 10 shipments, 1 verified fake NDR -> rate 0.10 < 0.15, enough sample -> alert False
        for i in range(10):
            oid = f"CC-{i}"
            session.add(
                Order(
                    id=oid,
                    customer_name="Buyer",
                    phone=f"+9191000003{i:02d}",
                    item_summary="Item",
                    cod_amount_inr=1500,
                    address_raw="Addr",
                    pincode="226010",
                    courier_name="Reliable Parcel",
                    awb_code=f"AWB-CC-{i}",
                    status="DELIVERED",
                )
            )
        session.add(
            NdrEvent(
                order_id="CC-0",
                awb_code="AWB-CC-0",
                courier_name="Reliable Parcel",
                reason_code="CUSTOMER_NOT_AVAILABLE",
                fake_attempt_flagged=True,
                proof_type="CALL_RECORDING",
                proof_summary="Recorded call confirming courier never reached gate.",
            )
        )
        session.commit()

    resp = client.get("/api/v1/dashboard/couriers")
    assert resp.status_code == 200
    data = resp.json()
    assert data["min_sample"] == 5
    assert data["alert_threshold"] == pytest.approx(0.15)

    by_name = {row["courier"]: row for row in data["couriers"]}
    assert by_name["FastShip Express"] == {
        "courier": "FastShip Express",
        "shipments": 5,
        "fake_ndr_with_evidence": 1,
        "fake_ndr_rate": 0.2,
        "has_enough_sample": True,
        "alert": True,
    }
    assert by_name["SmallCo Logistics"] == {
        "courier": "SmallCo Logistics",
        "shipments": 4,
        "fake_ndr_with_evidence": 2,
        "fake_ndr_rate": 0.5,
        "has_enough_sample": False,
        "alert": False,
    }
    assert by_name["Reliable Parcel"] == {
        "courier": "Reliable Parcel",
        "shipments": 10,
        "fake_ndr_with_evidence": 1,
        "fake_ndr_rate": 0.1,
        "has_enough_sample": True,
        "alert": False,
    }


# -------------------------------------------------------- P3 Merchant settings


def test_merchant_settings_defaults_update_and_persistence(db_and_client):
    _engine, client = db_and_client

    r_default = client.get("/api/v1/dashboard/settings?merchant_id=default")
    assert r_default.status_code == 200
    d = r_default.json()
    assert d["merchant_id"] == "default"
    assert d["upi_discount_inr"] == 75
    assert d["hold_window_minutes"] == 90
    assert d["sla_p1_minutes"] == 30
    assert d["sla_p2_minutes"] == 120
    assert d["sla_p3_minutes"] == 240
    assert d["holdout_pct"] == 10.0

    # PUT update
    payload = {
        "merchant_id": "default",
        "upi_discount_inr": 120,
        "hold_window_minutes": 60,
        "sla_p1_minutes": 15,
        "sla_p2_minutes": 60,
        "sla_p3_minutes": 180,
        "holdout_pct": 20.0,
    }
    r_put = client.put("/api/v1/dashboard/settings", json=payload)
    assert r_put.status_code == 200
    updated = r_put.json()
    for k, v in payload.items():
        assert updated[k] == v
    assert "updated_at" in updated and updated["updated_at"]

    # GET returns persisted values
    r_get = client.get("/api/v1/dashboard/settings?merchant_id=default")
    assert r_get.status_code == 200
    persisted = r_get.json()
    for k, v in payload.items():
        assert persisted[k] == v


def test_merchant_settings_rejects_discount_out_of_range_and_enforces_cap(db_and_client):
    _engine, client = db_and_client

    r_high = client.put("/api/v1/dashboard/settings", json={"merchant_id": "default", "upi_discount_inr": 151})
    assert r_high.status_code == 422

    r_neg = client.put("/api/v1/dashboard/settings", json={"merchant_id": "default", "upi_discount_inr": -1})
    assert r_neg.status_code == 422

    r_pct_high = client.put("/api/v1/dashboard/settings", json={"merchant_id": "default", "holdout_pct": 51.0})
    assert r_pct_high.status_code == 422

    r_pct_neg = client.put("/api/v1/dashboard/settings", json={"merchant_id": "default", "holdout_pct": -5.0})
    assert r_pct_neg.status_code == 422

    # Code-level cap still holds regardless of override
    discount, payable = compute_upi_discount(2000, requested_discount_inr=500)
    assert discount == MAX_UPI_DISCOUNT_INR == 150
    assert payable == 1850


def test_merchant_settings_put_protected_by_admin_token(db_and_client, monkeypatch: pytest.MonkeyPatch):
    _engine, client = db_and_client
    monkeypatch.setattr(settings, "KAVACH_ADMIN_TOKEN", "admin-xyz")

    assert client.get("/api/v1/dashboard/settings").status_code == 200
    assert client.put("/api/v1/dashboard/settings", json={"upi_discount_inr": 100}).status_code == 401
    assert (
        client.put(
            "/api/v1/dashboard/settings",
            json={"upi_discount_inr": 100},
            headers={"X-Admin-Token": "wrong"},
        ).status_code
        == 401
    )
    assert (
        client.put(
            "/api/v1/dashboard/settings",
            json={"upi_discount_inr": 100},
            headers={"X-Admin-Token": "admin-xyz"},
        ).status_code
        == 200
    )


def test_create_upi_link_uses_merchant_setting_capped_at_150(db_and_client):
    engine, client = db_and_client
    with Session(engine) as session:
        session.add(
            Order(
                id="KW-DISC-1",
                customer_name="Riya",
                phone="+919822200001",
                item_summary="Kurta Set",
                cod_amount_inr=1800,
                address_raw="Sector 14 Noida",
                pincode="201301",
                status="HOLD_PENDING_VERIFY",
                payment_mode="COD",
            )
        )
        session.commit()

    assert client.put("/api/v1/dashboard/settings", json={"upi_discount_inr": 110}).status_code == 200
    resp = client.post("/api/v1/tools/create-upi-link", json={"order_id": "KW-DISC-1"})
    assert resp.status_code == 200
    assert resp.json()["discount_inr"] == 110
    assert resp.json()["payable_amount_inr"] == 1690
