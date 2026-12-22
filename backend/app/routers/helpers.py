"""Shared database persistence helpers for audit logging, order lookup, and dashboard snapshots."""

from collections import defaultdict
import json
from typing import Any
from sqlmodel import Session, select

from app.config import settings
from app.models import AgentAuditLog, Escalation, NdrEvent, Order, UpiLink, utcnow
from app.services.broadcaster import broadcaster
from app.services.risk_engine import (
    HIGH_RTO_PINCODE_PREFIXES,
    get_region_for_prefix,
    normalize_phone,
)

ACTIVE_ORDER_STATUSES = {
    "HOLD_PENDING_VERIFY",
    "CONFIRMED_COD",
    "DISPATCHED",
    "NDR_ACTIVE",
    "REATTEMPT_SCHEDULED",
    "ESCALATED_HUMAN",
}


def log_audit(
    session: Session,
    *,
    channel: str,
    step_name: str,
    decision_detail: str,
    order_id: str | None = None,
    phone: str | None = None,
    payload: dict[str, Any] | None = None,
    rupees_saved_delta: int = 0,
    publish: bool = False,
) -> AgentAuditLog:
    """Persist an append-only AgentAuditLog row and optionally emit SSE update."""
    entry = AgentAuditLog(
        order_id=order_id,
        phone=phone,
        channel=channel,
        step_name=step_name,
        decision_detail=decision_detail,
        payload_json=json.dumps(payload or {}, default=str),
        rupees_saved_delta=int(rupees_saved_delta),
    )
    session.add(entry)
    session.commit()
    session.refresh(entry)
    if publish:
        broadcaster.publish(
            {
                "type": "audit_log",
                "log": entry.model_dump(mode="json"),
            }
        )
    return entry


def resolve_order(
    session: Session,
    order_id: str | None = None,
    phone: str | None = None,
    awb_code: str | None = None,
) -> Order | None:
    """Locate an order by explicit ID, AWB code, or latest active order for phone."""
    if order_id:
        order = session.get(Order, order_id)
        if order:
            return order

    if awb_code:
        stmt = (
            select(Order)
            .where(Order.awb_code == awb_code)
            .order_by(Order.updated_at.desc())
        )
        found = session.exec(stmt).first()
        if found:
            return found

    if phone:
        norm = normalize_phone(phone)
        candidates = session.exec(
            select(Order).order_by(Order.updated_at.desc())
        ).all()
        matching = [o for o in candidates if normalize_phone(o.phone) == norm]
        active = [o for o in matching if o.status in ACTIVE_ORDER_STATUSES]
        if active:
            return active[0]
        if matching:
            return matching[0]

    return None


def touch_order(order: Order) -> None:
    """Update order modification timestamp."""
    order.updated_at = utcnow()


def build_dashboard_state(session: Session) -> dict[str, Any]:
    """Compute full live dashboard snapshot matching the frontend API contract."""
    orders = session.exec(select(Order).order_by(Order.created_at.desc())).all()
    upi_links = session.exec(
        select(UpiLink).order_by(UpiLink.created_at.desc())
    ).all()
    ndr_events = session.exec(
        select(NdrEvent).order_by(NdrEvent.created_at.desc())
    ).all()
    escalations = session.exec(
        select(Escalation).order_by(Escalation.created_at.desc())
    ).all()
    audit_logs = session.exec(
        select(AgentAuditLog).order_by(AgentAuditLog.created_at.desc())
    ).all()

    orders_screened = len(orders)
    avoidable_freight_saved_inr = sum(log.rupees_saved_delta for log in audit_logs)
    prepaid_converted_count = sum(
        1 for o in orders if o.payment_mode == "PREPAID_CONVERTED"
    )
    cod_to_upi_converted_pct = (
        round((prepaid_converted_count / orders_screened) * 100, 1)
        if orders_screened > 0
        else 0.0
    )
    fake_ndrs_disputed = sum(1 for n in ndr_events if n.fake_attempt_flagged)
    duplicate_cod_caught = sum(
        1 for log in audit_logs if log.step_name == "DUPLICATE_COD_DETECTED"
    )
    proactive_pings_sent = sum(
        1 for log in audit_logs if log.step_name == "OUT_FOR_DELIVERY_PING"
    )
    active_holds = sum(1 for o in orders if o.status == "HOLD_PENDING_VERIFY")
    escalations_open = sum(1 for e in escalations if e.status == "OPEN")

    # Pincode Risk Heatmap aggregation
    grouped: dict[str, list[Order]] = defaultdict(list)
    for o in orders:
        prefix = (o.pincode or "")[:2] or "00"
        grouped[prefix].append(o)

    pincode_heatmap: list[dict[str, Any]] = []
    for prefix, group in grouped.items():
        avg_risk = round(sum(o.rto_risk_score for o in group) / len(group), 1)
        high_risk_count = sum(1 for o in group if o.rto_risk_tier == "HIGH")
        pincode_heatmap.append(
            {
                "prefix": prefix,
                "region": get_region_for_prefix(prefix),
                "orders": len(group),
                "avg_risk": avg_risk,
                "high_risk_count": high_risk_count,
                "is_high_risk_prefix": prefix in HIGH_RTO_PINCODE_PREFIXES,
            }
        )
    pincode_heatmap.sort(key=lambda x: (-x["avg_risk"], -x["orders"], x["prefix"]))

    return {
        "kpis": {
            "orders_screened": orders_screened,
            "avoidable_freight_saved_inr": avoidable_freight_saved_inr,
            "cod_to_upi_converted_pct": cod_to_upi_converted_pct,
            "prepaid_converted_count": prepaid_converted_count,
            "fake_ndrs_disputed": fake_ndrs_disputed,
            "duplicate_cod_caught": duplicate_cod_caught,
            "proactive_pings_sent": proactive_pings_sent,
            "active_holds": active_holds,
            "escalations_open": escalations_open,
        },
        "orders": [o.model_dump(mode="json") for o in orders],
        "upi_links": [u.model_dump(mode="json") for u in upi_links],
        "ndr_events": [n.model_dump(mode="json") for n in ndr_events],
        "escalations": [e.model_dump(mode="json") for e in escalations],
        "audit_logs": [a.model_dump(mode="json") for a in audit_logs],
        "pincode_heatmap": pincode_heatmap,
        "config": {
            "razorpay_mock_mode": settings.RAZORPAY_MOCK_MODE,
            "mock_courier_mode": settings.MOCK_COURIER_MODE,
            "upi_discount_inr": settings.UPI_DISCOUNT_INR,
            "upi_min_order_inr": settings.UPI_MIN_ORDER_INR,
            "demo_wait_seconds": settings.DEMO_WAIT_SECONDS,
            "kipps_inbox_url": settings.KIPPS_INBOX_URL,
            "public_base_url": settings.PUBLIC_BASE_URL,
        },
    }


def publish_state_refresh(session: Session, event_type: str = "state_refresh") -> None:
    """Broadcast a full dashboard state snapshot to all SSE subscribers."""
    broadcaster.publish(
        {
            "type": event_type,
            "state": build_dashboard_state(session),
        }
    )
