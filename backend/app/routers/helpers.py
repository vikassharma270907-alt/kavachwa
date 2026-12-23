"""Shared persistence helpers: audit logging, order lookup, savings maths and dashboard snapshots."""

from collections import defaultdict
import json
from pathlib import Path
from typing import Any

from sqlmodel import Session, func, select

from app.config import settings
from app.models import (
    AgentAuditLog,
    ConversationMessage,
    CrmSyncEvent,
    Escalation,
    FollowUp,
    NdrEvent,
    Order,
    StageTransition,
    UpiLink,
    utcnow,
)
from app.services.broadcaster import broadcaster
from app.services.guardrails import mask_phone_dpdp, scrub_phones_dpdp
from app.services.risk_engine import (
    HIGH_RTO_PINCODE_PREFIXES,
    get_region_for_prefix,
    normalize_phone,
)

DEMO_CALL_WAV = Path(__file__).resolve().parents[1] / "static" / "demo_call.wav"

ACTIVE_ORDER_STATUSES = {
    "HOLD_PENDING_VERIFY",
    "CONFIRMED_COD",
    "PREPAID_CONVERTED",
    "DISPATCHED",
    "NDR_ACTIVE",
    "REATTEMPT_SCHEDULED",
    "ESCALATED_HUMAN",
}

# Direct avoidable loss per returned COD parcel: forward + reverse freight + packaging.
DIRECT_RTO_LOSS_INR = 215
PREPAID_RTO_RATE = 0.025
COD_RTO_RATE_BY_TIER = {"HIGH": 0.40, "MEDIUM": 0.25, "LOW": 0.10}


def expected_rto_saving_inr(tier: str) -> int:
    """Expected freight loss avoided when a COD order of this tier becomes prepaid."""
    p_cod = COD_RTO_RATE_BY_TIER.get((tier or "").upper(), 0.25)
    return round(DIRECT_RTO_LOSS_INR * max(0.0, p_cod - PREPAID_RTO_RATE))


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
    """Persist an append-only AgentAuditLog row and optionally emit an SSE update."""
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
        broadcaster.publish({"type": "audit_log", "log": entry.model_dump(mode="json")})
    return entry


def resolve_order(
    session: Session,
    order_id: str | None = None,
    phone: str | None = None,
    awb_code: str | None = None,
) -> Order | None:
    """Locate an order by explicit ID, AWB code, or the latest active order for a phone."""
    if order_id:
        order = session.get(Order, order_id.strip())
        if order:
            return order

    if awb_code:
        found = session.exec(
            select(Order).where(Order.awb_code == awb_code.strip()).order_by(Order.updated_at.desc())
        ).first()
        if found:
            return found

    if phone:
        norm = normalize_phone(phone)
        candidates = session.exec(select(Order).order_by(Order.updated_at.desc())).all()
        matching = [o for o in candidates if normalize_phone(o.phone) == norm]
        active = [o for o in matching if o.status in ACTIVE_ORDER_STATUSES]
        if active:
            return active[0]
        if matching:
            return matching[0]

    return None


def touch_order(order: Order) -> None:
    """Update the order modification timestamp."""
    order.updated_at = utcnow()


def _mask_dict(data: dict[str, Any]) -> dict[str, Any]:
    """Redact raw phones from public dashboard/SSE payloads."""
    if data.get("phone"):
        data["phone"] = mask_phone_dpdp(str(data["phone"]))
    for text_key in (
        "summary_dossier",
        "decision_detail",
        "handoff_brief_json",
        "custom_fields_json",
        "payload_json",
        "body",
        "meta_json",
        "proof_summary",
    ):
        if isinstance(data.get(text_key), str) and data[text_key]:
            data[text_key] = scrub_phones_dpdp(data[text_key])
    return data


def _expected_savings(audit_logs: list[AgentAuditLog]) -> int:
    total = 0
    for log in audit_logs:
        if log.step_name != "UPI_PAYMENT_CONFIRMED":
            continue
        try:
            total += int(json.loads(log.payload_json or "{}").get("expected_savings_inr", 0))
        except (ValueError, TypeError):
            continue
    return total


def build_dashboard_state(session: Session) -> dict[str, Any]:
    """Compute the full live dashboard snapshot matching the frontend API contract."""
    from app.services.compliance import compute_compliance

    orders = session.exec(select(Order).order_by(Order.created_at.desc())).all()
    upi_links = session.exec(select(UpiLink).order_by(UpiLink.created_at.desc())).all()
    ndr_events = session.exec(select(NdrEvent).order_by(NdrEvent.created_at.desc())).all()
    escalations = session.exec(select(Escalation).order_by(Escalation.created_at.desc())).all()
    audit_logs = session.exec(select(AgentAuditLog).order_by(AgentAuditLog.id.desc())).all()
    transitions = session.exec(select(StageTransition).order_by(StageTransition.id)).all()
    followups = session.exec(select(FollowUp).order_by(FollowUp.due_at)).all()
    conversation = session.exec(
        select(ConversationMessage).order_by(ConversationMessage.id.desc()).limit(400)
    ).all()
    crm_events = session.exec(select(CrmSyncEvent).order_by(CrmSyncEvent.id.desc()).limit(150)).all()

    orders_screened = len(orders)
    realized = sum(log.rupees_saved_delta for log in audit_logs)
    expected = _expected_savings(audit_logs)
    prepaid_converted_count = sum(1 for o in orders if o.payment_mode == "PREPAID_CONVERTED")
    cod_orders = [o for o in orders if o.rto_risk_tier in ("MEDIUM", "HIGH")] or orders
    cod_to_upi_converted_pct = (
        round((prepaid_converted_count / len(cod_orders)) * 100, 1) if cod_orders else 0.0
    )

    grouped: dict[str, list[Order]] = defaultdict(list)
    for o in orders:
        grouped[(o.pincode or "")[:2] or "00"].append(o)
    pincode_heatmap: list[dict[str, Any]] = []
    for prefix, group in grouped.items():
        pincode_heatmap.append(
            {
                "prefix": prefix,
                "region": get_region_for_prefix(prefix),
                "orders": len(group),
                "avg_risk": round(sum(o.rto_risk_score for o in group) / len(group), 1),
                "high_risk_count": sum(1 for o in group if o.rto_risk_tier == "HIGH"),
                "is_high_risk_prefix": prefix in HIGH_RTO_PINCODE_PREFIXES,
            }
        )
    pincode_heatmap.sort(key=lambda x: (-x["avg_risk"], -x["orders"], x["prefix"]))

    courier_scorecard: dict[str, dict[str, int]] = defaultdict(lambda: {"ndrs": 0, "fake_disputed": 0})
    for n in ndr_events:
        courier_scorecard[n.courier_name]["ndrs"] += 1
        if n.fake_attempt_flagged:
            courier_scorecard[n.courier_name]["fake_disputed"] += 1

    return {
        "kpis": {
            "orders_screened": orders_screened,
            "avoidable_freight_saved_inr": realized,
            "expected_freight_protected_inr": expected,
            "cod_to_upi_converted_pct": cod_to_upi_converted_pct,
            "prepaid_converted_count": prepaid_converted_count,
            "fake_ndrs_disputed": sum(1 for n in ndr_events if n.fake_attempt_flagged),
            "duplicate_cod_caught": sum(1 for l in audit_logs if l.step_name == "DUPLICATE_COD_DETECTED"),
            "proactive_pings_sent": sum(1 for l in audit_logs if l.step_name == "OUT_FOR_DELIVERY_PING"),
            "active_holds": sum(1 for o in orders if o.status == "HOLD_PENDING_VERIFY"),
            "escalations_open": sum(1 for e in escalations if e.status == "OPEN"),
            "followups_sent": sum(1 for f in followups if f.status == "SENT"),
            "followups_scheduled": sum(1 for f in followups if f.status == "SCHEDULED"),
            "followups_cancelled": sum(1 for f in followups if f.status == "CANCELLED"),
            "stage_changes": len(transitions),
            # Counted in SQL: crm_events above is only the latest 150 rows for display.
            "crm_upserts": session.exec(select(func.count()).select_from(CrmSyncEvent)).one(),
            "opted_out": sum(1 for o in orders if o.opted_out),
            "verification_holds_total": len(cod_orders),
        },
        "orders": [_mask_dict(o.model_dump(mode="json")) for o in orders],
        "upi_links": [u.model_dump(mode="json") for u in upi_links],
        "ndr_events": [_mask_dict(n.model_dump(mode="json")) for n in ndr_events],
        "escalations": [_mask_dict(e.model_dump(mode="json")) for e in escalations],
        "audit_logs": [_mask_dict(a.model_dump(mode="json")) for a in audit_logs],
        "stage_transitions": [t.model_dump(mode="json") for t in transitions],
        "followups": [_mask_dict(f.model_dump(mode="json")) for f in followups],
        "conversation": [_mask_dict(m.model_dump(mode="json")) for m in reversed(conversation)],
        "crm_events": [_mask_dict(c.model_dump(mode="json")) for c in crm_events],
        "pincode_heatmap": pincode_heatmap,
        "courier_scorecard": [
            {"courier": name, **stats} for name, stats in sorted(courier_scorecard.items())
        ],
        "compliance": compute_compliance(session),
        "server_time": utcnow().isoformat(),
        "config": {
            "razorpay_mock_mode": settings.RAZORPAY_MOCK_MODE,
            "mock_courier_mode": settings.MOCK_COURIER_MODE,
            "kipps_crm_mode": (settings.KIPPS_CRM_MODE or "mock").lower(),
            "upi_discount_inr": settings.UPI_DISCOUNT_INR,
            "upi_min_order_inr": settings.UPI_MIN_ORDER_INR,
            "demo_wait_seconds": settings.DEMO_WAIT_SECONDS,
            "kipps_inbox_url": settings.KIPPS_INBOX_URL,
            "public_base_url": settings.PUBLIC_BASE_URL,
            # Simulated calls point at /dashboard/demo-audio.wav; only offer a player when a real clip is bundled.
            "demo_call_recording_available": DEMO_CALL_WAV.exists(),
            "followup_cadence_seconds": {
                "reminder": settings.FOLLOWUP_REMINDER_SECONDS,
                "voice": settings.FOLLOWUP_VOICE_SECONDS,
                "expiry": settings.FOLLOWUP_EXPIRY_SECONDS,
            },
        },
    }


def publish_state_refresh(session: Session, event_type: str = "state_refresh") -> None:
    """Broadcast a full dashboard state snapshot to all SSE subscribers."""
    broadcaster.publish({"type": event_type, "state": build_dashboard_state(session)})
