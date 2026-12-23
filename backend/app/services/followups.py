"""Automated follow-ups: time-based nudges, voice fallback, expiry, SLA and feedback.

KavachWA owns *when* a follow-up fires because only the backend knows whether
the buyer already confirmed, paid by UPI or answered the voice call. Each
follow-up re-checks its guard at fire time, so a reminder is never sent to a
buyer who has already answered. Sending goes through a Kipps Workflow
Campaign trigger (WhatsApp template or outbound call node).

Production cadence: reminder +2h, voice +6h, hold expiry +24h. The defaults in
config.py are demo speed (20s / 45s / 90s).
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import logging
from typing import Any

from sqlalchemy import text
from sqlmodel import Session, select

from app.config import settings
from app.models import Escalation, FollowUp, Order, utcnow

log = logging.getLogger("kavachwa.followups")

PRE_DISPATCH_KINDS = {"COD_REMINDER", "VOICE_FALLBACK", "HOLD_EXPIRY"}
NDR_KINDS = {"NDR_NUDGE", "NDR_VOICE_FALLBACK"}
VOICE_KINDS = {"VOICE_FALLBACK", "NDR_VOICE_FALLBACK"}
# Everything that contacts the buyer. ESCALATION_SLA only alerts ops, so a
# buyer's STOP must not cancel it.
BUYER_FACING_KINDS = PRE_DISPATCH_KINDS | NDR_KINDS | {"FEEDBACK_REQUEST"}

CHANNEL_FOR_KIND = {
    "COD_REMINDER": "WHATSAPP_TEMPLATE",
    "VOICE_FALLBACK": "VOICE_CALL",
    "HOLD_EXPIRY": "OPS_ALERT",
    "NDR_NUDGE": "WHATSAPP_TEMPLATE",
    "NDR_VOICE_FALLBACK": "VOICE_CALL",
    "FEEDBACK_REQUEST": "WHATSAPP_TEMPLATE",
    "ESCALATION_SLA": "OPS_ALERT",
}


def _as_aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def schedule(
    session: Session,
    order: Order,
    kind: str,
    delay_seconds: float,
    *,
    reason: str = "",
    attempt: int = 1,
    due_at: datetime | None = None,
) -> FollowUp:
    """Create one scheduled follow-up (the caller commits)."""
    followup = FollowUp(
        order_id=order.id,
        phone=order.phone,
        kind=kind,
        channel=CHANNEL_FOR_KIND.get(kind, "SYSTEM"),
        due_at=due_at or (utcnow() + timedelta(seconds=delay_seconds)),
        attempt=attempt,
        reason=reason,
    )
    session.add(followup)
    return followup


def pending(session: Session, order_id: str, kinds: set[str] | None = None) -> list[FollowUp]:
    rows = session.exec(
        select(FollowUp).where(FollowUp.order_id == order_id, FollowUp.status == "SCHEDULED")
    ).all()
    return [f for f in rows if kinds is None or f.kind in kinds]


def cancel(session: Session, order_id: str, kinds: set[str] | None, reason: str) -> int:
    """Cancel scheduled follow-ups (event-based cancellation when the buyer answers)."""
    count = 0
    for followup in pending(session, order_id, kinds):
        followup.status = "CANCELLED"
        followup.detail = reason
        followup.completed_at = utcnow()
        session.add(followup)
        count += 1
    return count


def schedule_verification_followups(session: Session, order: Order) -> list[FollowUp]:
    """Reminder, voice fallback (HIGH risk only) and hold expiry for an unanswered COD hold."""
    if order.opted_out or order.in_holdout or pending(session, order.id, PRE_DISPATCH_KINDS):
        return []
    created = [
        schedule(session, order, "COD_REMINDER", settings.FOLLOWUP_REMINDER_SECONDS,
                 reason="No reply to COD verification template"),
    ]
    if order.rto_risk_tier == "HIGH":
        created.append(
            schedule(session, order, "VOICE_FALLBACK", settings.FOLLOWUP_VOICE_SECONDS,
                     reason="HIGH risk COD hold still unconfirmed")
        )
    created.append(
        schedule(session, order, "HOLD_EXPIRY", settings.FOLLOWUP_EXPIRY_SECONDS,
                 reason="Hold window elapsed without buyer confirmation")
    )
    return created


def schedule_ndr_followups(session: Session, order: Order, attempt_count: int) -> list[FollowUp]:
    """Re-ping a silent buyer after an NDR, then call on attempt 2+ (two delivery tries left at most)."""
    cancel(session, order.id, NDR_KINDS, "Superseded by newer NDR event")
    if order.opted_out or order.in_holdout:
        return []
    created = [
        schedule(session, order, "NDR_NUDGE", settings.FOLLOWUP_NDR_NUDGE_SECONDS,
                 reason=f"No buyer action on NDR attempt {attempt_count}")
    ]
    if attempt_count >= 2:
        created.append(
            schedule(session, order, "NDR_VOICE_FALLBACK", settings.FOLLOWUP_VOICE_SECONDS,
                     reason=f"Attempt {attempt_count} NDR: RTO risk climbs past 45%")
        )
    return created


def on_status_changed(session: Session, order: Order) -> None:
    """Event-based follow-up maintenance, called by lifecycle.set_status on a stage change."""
    changed = False
    if order.status == "HOLD_PENDING_VERIFY":
        changed = bool(schedule_verification_followups(session, order))
    else:
        changed = cancel(session, order.id, PRE_DISPATCH_KINDS,
                         f"Buyer responded: order moved to {order.status}") > 0
    if order.status != "NDR_ACTIVE":
        changed = cancel(session, order.id, NDR_KINDS,
                         f"NDR resolved: order moved to {order.status}") > 0 or changed
    if order.status == "DELIVERED" and not order.in_holdout and not pending(session, order.id, {"FEEDBACK_REQUEST"}):
        schedule(session, order, "FEEDBACK_REQUEST", settings.FOLLOWUP_FEEDBACK_SECONDS,
                 reason="Delivered: rating ask and prepaid next-order offer")
        changed = True
    if order.opted_out or order.in_holdout:
        changed = cancel(session, order.id, BUYER_FACING_KINDS,
                         "Buyer opted out (STOP)" if order.opted_out else "Holdout control order") > 0 or changed
    if changed:
        session.commit()


def opt_out_phone(session: Session, phone: str) -> list[Order]:
    """Honour STOP for every order on this phone and cancel all buyer-facing follow-ups."""
    orders = session.exec(select(Order).where(Order.phone == phone)).all()
    for row in orders:
        row.opted_out = True
        session.add(row)
        cancel(session, row.id, BUYER_FACING_KINDS, "Buyer opted out (STOP)")
    session.commit()
    return list(orders)


def _voice_attempts_sent(session: Session, order_id: str) -> int:
    rows = session.exec(
        select(FollowUp).where(FollowUp.order_id == order_id, FollowUp.status == "SENT")
    ).all()
    return sum(1 for f in rows if f.kind in VOICE_KINDS)


async def _execute(session: Session, followup: FollowUp, order: Order | None) -> tuple[str, str]:
    """Run one due follow-up. Returns (status, detail)."""
    from app.routers.helpers import log_audit
    from app.services.conversation import add_message, add_template_message
    from app.services.escalation import open_escalation
    from app.services.kipps_client import trigger_workflow

    if order is None:
        return "SKIPPED", "Order no longer exists"
    kind = followup.kind
    if order.opted_out and kind != "ESCALATION_SLA":
        return "SKIPPED", "Buyer opted out"
    if order.in_holdout and kind in BUYER_FACING_KINDS:
        return "SKIPPED", "Holdout control order"

    base_payload: dict[str, Any] = {
        "phone": order.phone,
        "first_name": (order.customer_name or "").split()[0] if order.customer_name else "",
        "order_id": order.id,
        "event_type": kind,
        "attempt": followup.attempt,
        "cod_amount_inr": order.cod_amount_inr,
        "item_summary": order.item_summary,
        "awb_code": order.awb_code or "",
    }

    if kind in PRE_DISPATCH_KINDS and order.status != "HOLD_PENDING_VERIFY":
        return "SKIPPED", f"Guard failed: order is {order.status}"
    if kind in NDR_KINDS and order.status != "NDR_ACTIVE":
        return "SKIPPED", f"Guard failed: order is {order.status}"

    if kind == "COD_REMINDER":
        add_template_message(session, order, "kavachwa_cod_reminder_v1")
        result = await trigger_workflow(settings.KIPPS_WORKFLOW_FOLLOWUP_URL, base_payload)
        log_audit(session, order_id=order.id, phone=order.phone, channel="FOLLOW_UP",
                  step_name="FOLLOWUP_REMINDER_SENT",
                  decision_detail="Follow-up 1: WhatsApp reminder template sent to a silent COD buyer.",
                  payload={"followup_id": followup.id, "kipps_trigger": result})
        return "SENT", "WhatsApp reminder template sent"

    if kind in VOICE_KINDS:
        if _voice_attempts_sent(session, order.id) >= settings.MAX_VOICE_ATTEMPTS:
            return "SKIPPED", f"Voice attempt cap ({settings.MAX_VOICE_ATTEMPTS}) reached; WhatsApp only"
        add_message(session, order, direction="OUTBOUND", sender="VOICE_AI", kind="call",
                    body="Outbound Hinglish Voice AI call placed because WhatsApp went unanswered.",
                    meta={"followup_id": followup.id, "attempt": followup.attempt})
        result = await trigger_workflow(settings.KIPPS_WORKFLOW_VOICE_FALLBACK_URL, base_payload)
        log_audit(session, order_id=order.id, phone=order.phone, channel="VOICE_AI",
                  step_name="VOICE_FALLBACK_CALL_PLACED",
                  decision_detail=(
                      "Follow-up 2: no WhatsApp reply, so Kipps Voice AI placed an outbound "
                      f"Hinglish call (attempt {followup.attempt})."
                  ),
                  payload={"followup_id": followup.id, "kipps_trigger": result})
        return "SENT", "Voice AI call placed"

    if kind == "HOLD_EXPIRY":
        esc = open_escalation(
            session, order, category="NO_RESPONSE_HOLD_EXPIRED",
            summary=("Buyer did not answer the WhatsApp reminder or the voice call. "
                     "Order is still on hold; decide to cancel or call manually."),
            trigger="FOLLOWUP_HOLD_EXPIRY",
        )
        return "SENT", f"Hold expired: escalated as ESC-{esc.id}"

    if kind == "NDR_NUDGE":
        add_template_message(session, order, "kavachwa_ndr_reminder_v1")
        result = await trigger_workflow(settings.KIPPS_WORKFLOW_FOLLOWUP_URL, base_payload)
        log_audit(session, order_id=order.id, phone=order.phone, channel="FOLLOW_UP",
                  step_name="FOLLOWUP_NDR_NUDGE_SENT",
                  decision_detail="NDR follow-up: buyer re-pinged before the courier's next attempt.",
                  payload={"followup_id": followup.id, "kipps_trigger": result})
        return "SENT", "NDR reminder sent"

    if kind == "FEEDBACK_REQUEST":
        add_template_message(session, order, "kavachwa_delivery_feedback_v1")
        result = await trigger_workflow(settings.KIPPS_WORKFLOW_FOLLOWUP_URL, base_payload)
        log_audit(session, order_id=order.id, phone=order.phone, channel="FOLLOW_UP",
                  step_name="FOLLOWUP_FEEDBACK_SENT",
                  decision_detail="Post-delivery follow-up: rating ask plus prepaid next-order offer.",
                  payload={"followup_id": followup.id, "kipps_trigger": result})
        return "SENT", "Feedback and prepaid offer sent"

    if kind == "ESCALATION_SLA":
        esc = session.get(Escalation, int(followup.reason or 0)) if (followup.reason or "").isdigit() else None
        if esc is None or esc.status != "OPEN":
            return "SKIPPED", "Escalation already resolved"
        esc.sla_breached = True
        session.add(esc)
        session.commit()
        result = await trigger_workflow(
            settings.KIPPS_WORKFLOW_OPS_ALERT_URL,
            {**base_payload, "ticket_id": f"ESC-{esc.id}", "priority": esc.priority,
             "trigger_category": esc.trigger_category},
        )
        log_audit(session, order_id=order.id, phone=order.phone, channel="SYSTEM",
                  step_name="ESCALATION_SLA_BREACHED",
                  decision_detail=f"ESC-{esc.id} ({esc.priority}) passed its SLA; ops manager alerted on WhatsApp.",
                  payload={"ticket_id": f"ESC-{esc.id}", "kipps_trigger": result})
        return "SENT", "Ops manager alerted"

    return "SKIPPED", f"Unknown follow-up kind {kind}"


async def run_due_followups(now: datetime | None = None) -> list[dict[str, Any]]:
    """Execute every follow-up whose due time has passed. Safe to call repeatedly."""
    from app import database
    from app.routers.helpers import publish_state_refresh
    from app.services.kipps_crm import record_contact_sync

    current = now or utcnow()
    executed: list[dict[str, Any]] = []
    with Session(database.engine) as session:
        due = session.exec(
            select(FollowUp).where(FollowUp.status == "SCHEDULED").order_by(FollowUp.due_at)
        ).all()
        due = [f for f in due if _as_aware(f.due_at) <= current]
        for followup in due:
            # Claim the row atomically so a concurrent tick or a demo "run due"
            # request can never send the same follow-up twice.
            claimed = session.connection().execute(
                text("UPDATE followups SET status = 'RUNNING' WHERE id = :id AND status = 'SCHEDULED'"),
                {"id": followup.id},
            ).rowcount
            session.commit()
            if claimed != 1:
                continue
            session.refresh(followup)
            order = session.get(Order, followup.order_id)
            try:
                status, detail = await _execute(session, followup, order)
            except Exception as exc:  # never leave a claimed row stuck in RUNNING
                log.exception("follow-up %s failed", followup.id)
                session.rollback()
                status, detail = "SKIPPED", f"Error during send: {type(exc).__name__}"
            followup.status = status
            followup.detail = detail
            followup.completed_at = utcnow()
            session.add(followup)
            session.commit()
            if order is not None and status == "SENT":
                session.refresh(order)
                record_contact_sync(session, order, trigger=f"FOLLOWUP_{followup.kind}")
            executed.append({"id": followup.id, "kind": followup.kind, "status": status, "detail": detail})
        if executed:
            publish_state_refresh(session)
    return executed


def advance_schedule(session: Session, seconds: int) -> int:
    """Demo control: pull every scheduled follow-up `seconds` closer to now."""
    rows = session.exec(select(FollowUp).where(FollowUp.status == "SCHEDULED")).all()
    for followup in rows:
        followup.due_at = _as_aware(followup.due_at) - timedelta(seconds=seconds)
        session.add(followup)
    session.commit()
    return len(rows)


def recover_stuck_followups() -> int:
    """Requeue follow-ups left in RUNNING after a crash/restart of this process."""
    from app import database

    with Session(database.engine) as session:
        count = session.connection().execute(
            text("UPDATE followups SET status = 'SCHEDULED' WHERE status = 'RUNNING'")
        ).rowcount
        session.commit()
    return int(count or 0)


async def scheduler_loop(stop: asyncio.Event) -> None:
    """Background loop started in the FastAPI lifespan."""
    while not stop.is_set():
        try:
            await run_due_followups()
        except Exception:  # keep the loop alive; the next tick retries
            log.exception("follow-up tick failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=settings.FOLLOWUP_POLL_SECONDS)
        except asyncio.TimeoutError:
            pass
