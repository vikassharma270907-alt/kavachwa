"""P2 holdout experiment, courier fake-NDR scorecard, and P3 merchant settings helpers."""

from __future__ import annotations

from collections import defaultdict
import hashlib
from typing import Any

from sqlmodel import Session, select

from app.models import MerchantSettings, NdrEvent, Order
from app.services.guardrails import validate_fake_ndr_evidence

DEFAULT_HOLDOUT_PCT = 10.0
MIN_HOLDOUT_SAMPLE_PER_GROUP = 10

COURIER_MIN_SAMPLE = 5
COURIER_ALERT_THRESHOLD = 0.15


def is_in_holdout(order_id: str, holdout_pct: float = DEFAULT_HOLDOUT_PCT) -> bool:
    """Deterministically assign an order to holdout control using SHA-256 of order_id."""
    pct = max(0.0, min(50.0, float(holdout_pct)))
    bucket = int(hashlib.sha256(order_id.encode("utf-8")).hexdigest()[:8], 16) % 10000
    return bucket < round(pct * 100)


def get_merchant_settings(session: Session, merchant_id: str = "default") -> MerchantSettings:
    """Return persisted MerchantSettings or an unsaved defaults instance."""
    mid = (merchant_id or "default").strip() or "default"
    row = session.get(MerchantSettings, mid)
    if row is not None:
        return row
    return MerchantSettings(merchant_id=mid)


def _group_metrics(orders: list[Order]) -> dict[str, Any]:
    total = len(orders)
    returned_rto = sum(1 for o in orders if o.status == "RTO_CONFIRMED")
    delivered = sum(1 for o in orders if o.status == "DELIVERED")
    cancelled_pre_dispatch = sum(1 for o in orders if o.status == "CANCELLED_PRE_DISPATCH")
    # Only shipped orders with a final outcome belong in the RTO denominator;
    # in-flight orders and unshipped pre-dispatch cancels are excluded to avoid bias.
    resolved = returned_rto + delivered
    rto_rate = round(returned_rto / resolved, 4) if resolved > 0 else 0.0
    return {
        "total": total,
        "resolved": resolved,
        "returned_rto": returned_rto,
        "delivered": delivered,
        "cancelled_pre_dispatch": cancelled_pre_dispatch,
        "rto_rate": rto_rate,
    }


def compute_holdout_report(
    session: Session,
    merchant_id: str = "default",
) -> dict[str, Any]:
    """Compare RTO rates between holdout control and treatment orders."""
    cfg = get_merchant_settings(session, merchant_id)
    orders = list(session.exec(select(Order)).all())
    control_orders = [o for o in orders if o.in_holdout]
    treatment_orders = [o for o in orders if not o.in_holdout]

    control = _group_metrics(control_orders)
    treatment = _group_metrics(treatment_orders)

    has_enough_data = (
        control["resolved"] >= MIN_HOLDOUT_SAMPLE_PER_GROUP
        and treatment["resolved"] >= MIN_HOLDOUT_SAMPLE_PER_GROUP
    )
    if has_enough_data:
        status = "measured"
        lift_pp: float | None = round((control["rto_rate"] - treatment["rto_rate"]) * 100, 2)
        note = (
            f"Measured across {control['resolved']} resolved control and "
            f"{treatment['resolved']} resolved treatment shipments."
        )
    else:
        status = "not enough data"
        lift_pp = None
        note = (
            f"Need at least {MIN_HOLDOUT_SAMPLE_PER_GROUP} resolved orders in both control "
            f"({control['resolved']}) and treatment ({treatment['resolved']}) groups to measure lift."
        )

    return {
        "holdout_pct": cfg.holdout_pct,
        "min_sample_per_group": MIN_HOLDOUT_SAMPLE_PER_GROUP,
        "control": control,
        "treatment": treatment,
        "lift_pp": lift_pp,
        "has_enough_data": has_enough_data,
        "status": status,
        "note": note,
    }


def compute_courier_scorecard(session: Session) -> dict[str, Any]:
    """Aggregate per-courier verified fake-NDR rates from real DB orders and NDR events."""
    orders = list(session.exec(select(Order)).all())
    ndr_events = list(session.exec(select(NdrEvent)).all())

    shipments_by_courier: dict[str, int] = defaultdict(int)
    for order in orders:
        courier = (order.courier_name or "").strip()
        if courier:
            shipments_by_courier[courier] += 1

    verified_fake_orders_by_courier: dict[str, set[str]] = defaultdict(set)
    for ndr in ndr_events:
        if not ndr.fake_attempt_flagged:
            continue
        ok, _status, _reason = validate_fake_ndr_evidence(
            True, ndr.proof_type, ndr.proof_summary
        )
        if not ok:
            continue
        courier = (ndr.courier_name or "").strip()
        if courier:
            verified_fake_orders_by_courier[courier].add(ndr.order_id)

    all_couriers = set(shipments_by_courier.keys()) | set(verified_fake_orders_by_courier.keys())
    rows: list[dict[str, Any]] = []
    for courier in all_couriers:
        shipments = shipments_by_courier.get(courier, 0)
        fake_with_evidence = len(verified_fake_orders_by_courier.get(courier, set()))
        rate = round(fake_with_evidence / shipments, 4) if shipments > 0 else 0.0
        has_enough_sample = shipments >= COURIER_MIN_SAMPLE
        alert = bool(has_enough_sample and rate >= COURIER_ALERT_THRESHOLD)
        rows.append(
            {
                "courier": courier,
                "shipments": shipments,
                "fake_ndr_with_evidence": fake_with_evidence,
                "fake_ndr_rate": rate,
                "has_enough_sample": has_enough_sample,
                "alert": alert,
            }
        )

    rows.sort(key=lambda r: (not r["alert"], -r["fake_ndr_rate"], -r["shipments"], r["courier"]))
    return {
        "min_sample": COURIER_MIN_SAMPLE,
        "alert_threshold": COURIER_ALERT_THRESHOLD,
        "couriers": rows,
    }
