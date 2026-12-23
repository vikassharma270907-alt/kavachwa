"""Escalation design: priority, SLA, structured handoff brief, and human resolution.

The handoff brief is assembled deterministically from the audit trail, so the
human who takes over in Kipps Inbox sees what happened, what the AI already
did, the evidence, and the recommended next action, without re-asking the buyer.
"""

from __future__ import annotations

from datetime import timedelta
import json
from typing import Any

from sqlmodel import Session, select

from app.config import settings
from app.models import AgentAuditLog, Escalation, MerchantSettings, NdrEvent, Order, utcnow
from app.services.guardrails import mask_phone_dpdp, sanitize_recording_url

PRIORITY_RULES: dict[str, str] = {
    "FAKE_ATTEMPT_REPEAT": "P1",
    "DAMAGE_OR_WRONG_ITEM": "P1",
    "LEGAL_OR_CHARGEBACK_THREAT": "P1",
    "PINCODE_CHANGE": "P2",
    "MISSING_VERIFIABLE_PROOF": "P2",
    "HUMAN_REQUESTED": "P2",
    "TOOL_ERROR": "P2",
    "VOICE_ESCALATION": "P2",
    "NO_RESPONSE_HOLD_EXPIRED": "P3",
    "DUPLICATE_COD_DISPUTE": "P3",
    "MANUAL_REVIEW": "P3",
}

RECOMMENDED_ACTION: dict[str, str] = {
    "FAKE_ATTEMPT_REPEAT": (
        "Approve the courier dispute using the attached evidence pack and confirm the "
        "Monday-shifted reattempt with the courier's escalation desk."
    ),
    "PINCODE_CHANGE": (
        "The courier API cannot change a pincode after dispatch. Cancel and re-ship to the "
        "new pincode, or ask the buyer to accept delivery at the original address."
    ),
    "MISSING_VERIFIABLE_PROOF": (
        "Ask the buyer for a call-log screenshot or a short voice note before raising a "
        "courier dispute. Do not file the dispute without proof."
    ),
    "HUMAN_REQUESTED": "Reply in Kipps Inbox within the SLA. The buyer asked for a person.",
    "DAMAGE_OR_WRONG_ITEM": "Start a replacement or refund case and request an unboxing photo.",
    "LEGAL_OR_CHARGEBACK_THREAT": "Senior agent only. Offer resolution options in writing.",
    "NO_RESPONSE_HOLD_EXPIRED": (
        "Buyer ignored the reminder and the voice call. Call once manually, then cancel the "
        "hold to avoid a likely RTO."
    ),
    "VOICE_ESCALATION": "Listen to the call recording and reply in Kipps Inbox.",
}

# The one-click resolution offered for each category, so the message the buyer
# receives always matches what actually happened.
DEFAULT_RESOLUTION: dict[str, tuple[str, str]] = {
    "FAKE_ATTEMPT_REPEAT": ("APPROVED_DISPUTE", "Approve dispute and reattempt"),
    "MISSING_VERIFIABLE_PROOF": ("REATTEMPT_NO_DISPUTE", "Book reattempt without dispute"),
    "PINCODE_CHANGE": ("REATTEMPT_ORIGINAL_ADDRESS", "Reattempt at the original address"),
    "NO_RESPONSE_HOLD_EXPIRED": ("CANCEL_ORDER", "Cancel the unverified order"),
    "DUPLICATE_COD_DISPUTE": ("CANCEL_ORDER", "Cancel the duplicate order"),
}

RESOLUTION_OUTCOME: dict[str, tuple[str, str]] = {
    # action: (next order status, message sent to the buyer)
    "APPROVED_DISPUTE": ("REATTEMPT_SCHEDULED",
                         "Your delivery dispute is approved and a fresh delivery attempt is booked."),
    "REATTEMPT_NO_DISPUTE": ("REATTEMPT_SCHEDULED",
                             "A fresh delivery attempt is booked. Please keep your phone reachable."),
    "REATTEMPT_ORIGINAL_ADDRESS": ("REATTEMPT_SCHEDULED",
                                   "The courier cannot change the pincode after dispatch, so the next "
                                   "attempt goes to your original address."),
    "RTO_ACCEPTED": ("RTO_CONFIRMED", "We have closed this delivery as requested. Thank you for letting us know."),
    "MANUAL_REFUND": ("CANCELLED_PRE_DISPATCH", "Your order is cancelled and nothing will be charged."),
    "CANCEL_ORDER": ("CANCELLED_PRE_DISPATCH", "Your order is cancelled and nothing will be charged."),
    "CONFIRM_COD": ("CONFIRMED_COD", "Your order is confirmed and will be dispatched today."),
}


_POST_DISPATCH = {"DISPATCHED", "NDR_ACTIVE", "REATTEMPT_SCHEDULED", "DELIVERED", "RTO_CONFIRMED"}


def default_resolution(session: Session, category: str, order: Order) -> tuple[str, str]:
    """(action, button label) for a category; unknown categories depend on dispatch state."""
    preset = DEFAULT_RESOLUTION.get(category.upper())
    if preset:
        return preset
    dispatched = order.status in _POST_DISPATCH or session.exec(
        select(NdrEvent).where(NdrEvent.order_id == order.id)
    ).first() is not None
    if dispatched:
        return ("REATTEMPT_NO_DISPUTE", "Book a fresh delivery attempt")
    return ("CONFIRM_COD", "Confirm the order")

# Audit steps that represent an action the AI or the automation already took.
_AI_ACTION_STEPS = {
    "ORDER_RISK_SCORED": "Scored RTO risk and held the AWB",
    "ADDRESS_ENRICHED": "Collected landmark and read the address back",
    "UPI_LINK_CREATED": "Offered the capped UPI prepaid discount",
    "UPI_PAYMENT_CONFIRMED": "Verified UPI payment by HMAC",
    "FOLLOWUP_REMINDER_SENT": "Sent a WhatsApp reminder",
    "VOICE_FALLBACK_CALL_PLACED": "Placed a Voice AI call",
    "VOICE_CALL_COMPLETED": "Completed the Voice AI call",
    "NDR_RECEIVED": "Received the courier NDR",
    "FAKE_NDR_DISPUTED": "Filed the fake-attempt dispute with proof",
    "NDR_REATTEMPT_SCHEDULED": "Scheduled a non-Sunday reattempt",
    "OUT_FOR_DELIVERY_PING": "Sent the out-for-delivery availability ping",
    "REPLY_ROUTED": "Classified the buyer's reply",
}
_GUARDRAIL_STEPS = {"EVIDENCE_GATE_BLOCKED", "PINCODE_CHANGE_BLOCKED", "DUPLICATE_COD_DETECTED"}


def priority_for(category: str, order: Order) -> str:
    priority = PRIORITY_RULES.get(category.upper(), "P2")
    if priority == "P3" and order.cod_amount_inr >= 5000:
        priority = "P2"  # high-value orders never wait in the slowest queue
    return priority


def sla_minutes(priority: str, session: Session | None = None) -> int:
    if session is not None:
        row = session.get(MerchantSettings, "default")
        if row is not None:
            return {
                "P1": row.sla_p1_minutes,
                "P2": row.sla_p2_minutes,
            }.get(priority, row.sla_p3_minutes)
    return {
        "P1": settings.SLA_P1_MINUTES,
        "P2": settings.SLA_P2_MINUTES,
    }.get(priority, settings.SLA_P3_MINUTES)


def build_handoff_brief(
    session: Session,
    order: Order,
    *,
    category: str,
    summary: str,
    priority: str,
    sla_due_iso: str,
    voice_recording_url: str | None,
) -> dict[str, Any]:
    logs = session.exec(
        select(AgentAuditLog)
        .where(AgentAuditLog.order_id == order.id)
        .order_by(AgentAuditLog.created_at, AgentAuditLog.id)
    ).all()
    latest_ndr = session.exec(
        select(NdrEvent).where(NdrEvent.order_id == order.id).order_by(NdrEvent.created_at.desc())
    ).first()

    ai_actions: list[str] = []
    for entry in logs:
        label = _AI_ACTION_STEPS.get(entry.step_name)
        if label and label not in ai_actions:
            ai_actions.append(label)
    guardrails = sorted({entry.step_name for entry in logs if entry.step_name in _GUARDRAIL_STEPS})
    timeline = [
        {
            "at": entry.created_at.isoformat() if entry.created_at else None,
            "channel": entry.channel,
            "step": entry.step_name,
            "detail": entry.decision_detail[:220],
        }
        for entry in logs
        if entry.channel != "KIPPS_CRM"
    ][-8:]

    evidence: dict[str, Any] = {}
    if latest_ndr is not None:
        evidence = {
            "awb_code": latest_ndr.awb_code,
            "attempt_count": latest_ndr.attempt_count,
            "courier_reason": latest_ndr.reason_code,
            "proof_type": latest_ndr.proof_type,
            "proof_summary": latest_ndr.proof_summary,
            "dispute_ticket_id": latest_ndr.dispute_ticket_id,
        }
    if voice_recording_url:
        evidence["voice_recording_url"] = voice_recording_url

    headline = (
        f"{priority} {category.replace('_', ' ').title()}: {order.id} "
        f"(₹{order.cod_amount_inr:,} {order.payment_mode}). {summary}"
    )
    resolution_action, resolution_label = default_resolution(session, category, order)
    return {
        "headline": headline[:480],
        "category": category,
        "priority": priority,
        "sla_due_at": sla_due_iso,
        "customer": {
            "name": order.customer_name,
            "phone_masked": mask_phone_dpdp(order.phone),
            "language": order.preferred_language,
        },
        "order": {
            "id": order.id,
            "item": order.item_summary,
            "amount_inr": order.cod_amount_inr,
            "payment_mode": order.payment_mode,
            "awb_code": order.awb_code,
            "courier": order.courier_name,
            "pincode": order.pincode,
            "risk": f"{order.rto_risk_score}/100 {order.rto_risk_tier}",
        },
        "ai_actions_taken": ai_actions,
        "guardrails_triggered": guardrails,
        "evidence": evidence,
        "timeline": timeline,
        "recommended_action": RECOMMENDED_ACTION.get(
            category.upper(), "Review the timeline and reply to the buyer in Kipps Inbox."
        ),
        "default_resolution": resolution_action,
        "default_resolution_label": resolution_label,
    }


def open_escalation(
    session: Session,
    order: Order,
    *,
    category: str,
    summary: str,
    voice_recording_url: str | None = None,
    trigger: str = "ESCALATION",
) -> Escalation:
    """Open (or refresh) a human escalation and hand the conversation to Kipps Inbox."""
    from app.routers.helpers import log_audit
    from app.services.conversation import add_message
    from app.services.followups import schedule
    from app.services.lifecycle import set_status

    category = (category or "MANUAL_REVIEW").upper()
    voice_recording_url = sanitize_recording_url(voice_recording_url)
    existing = session.exec(
        select(Escalation).where(
            Escalation.order_id == order.id,
            Escalation.status == "OPEN",
            Escalation.trigger_category == category,
        )
    ).first()
    priority = priority_for(category, order)
    minutes = sla_minutes(priority, session=session)
    due = utcnow() + timedelta(minutes=minutes)
    brief = build_handoff_brief(
        session, order, category=category, summary=summary, priority=priority,
        sla_due_iso=due.isoformat(), voice_recording_url=voice_recording_url,
    )

    if existing is not None:
        existing.summary_dossier = summary
        existing.handoff_brief_json = json.dumps(brief, default=str)
        if voice_recording_url:
            existing.voice_recording_url = voice_recording_url
        session.add(existing)
        session.commit()
        session.refresh(existing)
        return existing

    esc = Escalation(
        order_id=order.id,
        phone=order.phone,
        trigger_category=category,
        summary_dossier=summary,
        voice_recording_url=voice_recording_url,
        status="OPEN",
        priority=priority,
        sla_due_at=due,
        handoff_brief_json=json.dumps(brief, default=str),
    )
    session.add(esc)
    session.commit()
    session.refresh(esc)

    schedule(session, order, "ESCALATION_SLA", 0, due_at=due, reason=str(esc.id))
    session.commit()

    add_message(
        session, order, direction="OUTBOUND", sender="SYSTEM", kind="handoff",
        body=(f"A KavachWA specialist has your full order history and will reply here. "
              f"Ticket ESC-{esc.id}."),
        meta={"ticket_id": f"ESC-{esc.id}", "priority": priority},
    )
    log_audit(
        session, order_id=order.id, phone=order.phone, channel="WHATSAPP_AI",
        step_name="ESCALATED_TO_OPS",
        decision_detail=(
            f"Ticket ESC-{esc.id} ({priority}, SLA {minutes} min) for {category}. "
            "Assigned to a human in Kipps Inbox with a structured handoff brief."
        ),
        payload={"ticket_id": f"ESC-{esc.id}", "priority": priority, "brief": brief},
    )
    if set_status(session, order, "ESCALATED_HUMAN", trigger=trigger) is None:
        # Already in human review (a second escalation): still push the new brief to Kipps.
        from app.services.kipps_crm import record_contact_sync

        record_contact_sync(session, order, trigger=trigger)
    return esc


def resolve(
    session: Session,
    esc: Escalation,
    *,
    action: str,
    note: str,
) -> Order | None:
    """Close the loop: the human resolves, the order moves on, the buyer is told."""
    from app.routers.helpers import log_audit
    from app.services.conversation import add_message
    from app.services.followups import cancel
    from app.services.lifecycle import set_status

    action = (action or "APPROVED_DISPUTE").upper()
    esc.status = "RESOLVED"
    esc.resolution_action = action
    esc.resolved_at = utcnow()
    session.add(esc)
    session.commit()

    order = session.get(Order, esc.order_id)
    if order is None:
        return None
    cancel(session, order.id, {"ESCALATION_SLA"}, f"ESC-{esc.id} resolved")
    session.commit()

    if action not in RESOLUTION_OUTCOME:
        action = default_resolution(session, esc.trigger_category, order)[0]
        esc.resolution_action = action
        session.add(esc)
        session.commit()
    next_status, buyer_note = RESOLUTION_OUTCOME[action]
    add_message(
        session, order, direction="OUTBOUND", sender="HUMAN_AGENT", kind="text",
        body=f"{buyer_note} (Ticket ESC-{esc.id})",
        meta={"ticket_id": f"ESC-{esc.id}", "resolution_action": action},
    )
    log_audit(
        session, order_id=order.id, phone=order.phone, channel="SYSTEM",
        step_name="ESCALATION_RESOLVED",
        decision_detail=f"Human operator resolved ESC-{esc.id} with {action}: {note}",
        payload={"ticket_id": f"ESC-{esc.id}", "resolution_action": action, "operator_note": note},
    )
    set_status(session, order, next_status, trigger=f"ESCALATION_RESOLVED:{action}")
    return order
