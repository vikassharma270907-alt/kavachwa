"""Kipps Contacts as the CRM: upsert the buyer with stage, tags and custom fields.

Tags and custom fields are derived from the current order state, so each sync
is idempotent: re-running it produces the same contact. Tags that KavachWA
does not manage (added by the merchant in Kipps) are preserved on live sync.

Modes (KIPPS_CRM_MODE):
  off   no CRM writes
  mock  record the exact upsert payload in crm_sync_events (zero credits)
  live  record, then PATCH/POST the contact on backend.kipps.ai in the background
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from sqlmodel import Session, select

from app.config import live_send_allowed, settings
from app.models import (
    CrmSyncEvent,
    Escalation,
    FollowUp,
    NdrEvent,
    Order,
    utcnow,
)
from app.services import kipps_client
from app.services.guardrails import mask_phone_dpdp
from app.services.lifecycle import STAGE_LABELS, stage_for

# Custom fields created once in Kipps (tools/kipps_setup.py) -> Kipps field type.
CUSTOM_FIELDS: dict[str, str] = {
    "kavach_order_id": "text",
    "kavach_stage": "text",
    "kavach_risk_score": "number",
    "kavach_risk_tier": "text",
    "kavach_cod_amount_inr": "number",
    "kavach_payment_mode": "text",
    "kavach_awb": "text",
    "kavach_ndr_attempts": "number",
    "kavach_followups_sent": "number",
    "kavach_last_event": "text",
    "kavach_escalation_priority": "text",
    "kavach_handoff_brief": "text",
}

BASE_TAG = "kavachwa"
MANAGED_PREFIXES = ("stage-", "risk-")
MANAGED_FLAGS = {
    "cod-hold",
    "prepaid-converted",
    "cancelled-pre-dispatch",
    "fake-ndr-disputed",
    "duplicate-cod",
    "needs-human",
    "opted-out",
    "voice-fallback",
}

_LIVE_TASKS: set[asyncio.Task[Any]] = set()


def is_managed_tag(name: str) -> bool:
    return name == BASE_TAG or name in MANAGED_FLAGS or name.startswith(MANAGED_PREFIXES)


def build_contact_update(session: Session, order: Order, trigger: str) -> dict[str, Any]:
    """Compute tags, custom fields and assignee for the order's Kipps contact."""
    stage = order.crm_stage or stage_for(order.status)
    ndr_events = session.exec(select(NdrEvent).where(NdrEvent.order_id == order.id)).all()
    open_escalation = session.exec(
        select(Escalation)
        .where(Escalation.order_id == order.id, Escalation.status == "OPEN")
        .order_by(Escalation.created_at.desc())
    ).first()
    followups_sent = len(
        session.exec(
            select(FollowUp).where(FollowUp.order_id == order.id, FollowUp.status == "SENT")
        ).all()
    )
    voice_sent = any(
        f.kind == "VOICE_FALLBACK"
        for f in session.exec(
            select(FollowUp).where(FollowUp.order_id == order.id, FollowUp.status == "SENT")
        ).all()
    )

    tags = {BASE_TAG, f"stage-{stage.replace('_', '-')}", f"risk-{order.rto_risk_tier.lower()}"}
    if order.status == "HOLD_PENDING_VERIFY":
        tags.add("cod-hold")
    if order.payment_mode == "PREPAID_CONVERTED":
        tags.add("prepaid-converted")
    if order.status == "CANCELLED_PRE_DISPATCH":
        tags.add("cancelled-pre-dispatch")
    if any(n.fake_attempt_flagged for n in ndr_events):
        tags.add("fake-ndr-disputed")
    if "duplicate" in (order.risk_reasons_json or "").lower():
        tags.add("duplicate-cod")
    if open_escalation is not None:
        tags.add("needs-human")
    if order.opted_out:
        tags.add("opted-out")
    if voice_sent:
        tags.add("voice-fallback")

    brief_text = ""
    if open_escalation is not None:
        try:
            brief = json.loads(open_escalation.handoff_brief_json or "{}")
        except ValueError:
            brief = {}
        brief_text = str(brief.get("headline") or open_escalation.summary_dossier)[:480]

    custom_fields: dict[str, Any] = {
        "kavach_order_id": order.id,
        "kavach_stage": stage,
        "kavach_risk_score": order.rto_risk_score,
        "kavach_risk_tier": order.rto_risk_tier,
        "kavach_cod_amount_inr": order.cod_amount_inr,
        "kavach_payment_mode": order.payment_mode,
        "kavach_awb": order.awb_code or "",
        "kavach_ndr_attempts": max((n.attempt_count for n in ndr_events), default=0),
        "kavach_followups_sent": followups_sent,
        "kavach_last_event": trigger,
        "kavach_escalation_priority": open_escalation.priority if open_escalation else "",
        "kavach_handoff_brief": brief_text,
    }
    assignee = (
        settings.KIPPS_ESCALATION_ASSIGNEE_ID.strip()
        if open_escalation is not None and settings.KIPPS_ESCALATION_ASSIGNEE_ID.strip()
        else None
    )
    names = (order.customer_name or "").split(maxsplit=1)
    return {
        "first_name": names[0] if names else "",
        "last_name": names[1] if len(names) > 1 else "",
        "stage": stage,
        "stage_label": STAGE_LABELS.get(stage, stage),
        "tags": sorted(tags),
        "custom_fields": custom_fields,
        "assignee": assignee,
    }


def record_contact_sync(session: Session, order: Order, *, trigger: str) -> CrmSyncEvent | None:
    """Record the contact upsert and, in live mode, push it to Kipps in the background."""
    mode = (settings.KIPPS_CRM_MODE or "mock").strip().lower()
    if mode == "off":
        return None
    update = build_contact_update(session, order, trigger)
    live = mode == "live" and kipps_client.api_key_configured()
    allowed = live and live_send_allowed(order.phone)
    status = "PENDING" if allowed else ("SKIPPED" if live else "RECORDED")
    event = CrmSyncEvent(
        order_id=order.id,
        phone_masked=mask_phone_dpdp(order.phone),
        mode="live" if live else "mock",
        operation="UPSERT",
        stage=update["stage"],
        trigger=trigger,
        tags_json=json.dumps(update["tags"]),
        custom_fields_json=json.dumps(update["custom_fields"], default=str),
        assignee=update["assignee"],
        status=status,
        error=None if allowed or not live else "phone not in KIPPS_SEND_ALLOWLIST",
    )
    session.add(event)
    session.commit()
    session.refresh(event)

    from app.routers.helpers import log_audit  # local import: helpers imports services

    log_audit(
        session,
        order_id=order.id,
        phone=order.phone,
        channel="KIPPS_CRM",
        step_name="KIPPS_CONTACT_UPSERT",
        decision_detail=(
            f"Kipps contact {'queued for sync' if allowed else 'upsert recorded'} "
            f"({event.mode}): stage → {update['stage_label']}; "
            f"tags {', '.join(t for t in update['tags'] if t != BASE_TAG)}."
        ),
        payload={
            "crm_event_id": event.id,
            "mode": event.mode,
            "status": event.status,
            "stage": update["stage"],
            "tags": update["tags"],
            "custom_fields": update["custom_fields"],
            "assignee_set": bool(update["assignee"]),
        },
    )
    if allowed:
        _schedule_live_push(event.id, order.phone, update)
    return event


def _schedule_live_push(event_id: int, phone: str, update: dict[str, Any]) -> None:
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        asyncio.run(push_contact_live(event_id, phone, update))
        return
    task = loop.create_task(push_contact_live(event_id, phone, update))
    _LIVE_TASKS.add(task)
    task.add_done_callback(_LIVE_TASKS.discard)


async def push_contact_live(event_id: int, phone: str, update: dict[str, Any]) -> None:
    """Find-or-create the Kipps contact by exact phone match, then merge our fields."""
    from app import database

    status, http_status, error, contact_id = "FAILED", None, None, None
    try:
        existing = await kipps_client.find_contact(phone)
        if existing is None:
            body: dict[str, Any] = {
                "phone_number": phone,
                "first_name": update["first_name"],
                "last_name": update["last_name"],
                "source": "WHATSAPP",
                "tags": update["tags"],
                "custom_fields": update["custom_fields"],
            }
            if update["assignee"]:
                body["assignee"] = update["assignee"]
            resp = await kipps_client.create_contact(body)
        else:
            contact_id = str(existing.get("id") or "")
            current_fields = existing.get("custom_fields")
            merged_fields = (current_fields if isinstance(current_fields, dict) else {}) | update["custom_fields"]
            kept = {
                str(t.get("name") if isinstance(t, dict) else t)
                for t in (existing.get("tags") or [])
            }
            kept = {t for t in kept if t and not is_managed_tag(t)}
            body = {"custom_fields": merged_fields, "tags": sorted(kept | set(update["tags"]))}
            if update["assignee"]:
                body["assignee"] = update["assignee"]
            resp = await kipps_client.patch_contact(contact_id, body)
        http_status = resp.status_code
        if resp.is_success:
            status = "SYNCED"
            contact_id = contact_id or str((resp.json() or {}).get("id") or "")
        else:
            error = f"Kipps HTTP {resp.status_code}"
    except Exception as exc:  # network or contract failure: keep the outbox row for retry
        error = type(exc).__name__

    with Session(database.engine) as session:
        event = session.get(CrmSyncEvent, event_id)
        if event is not None:
            event.status = status
            event.http_status = http_status
            event.error = error
            event.kipps_contact_id = contact_id or None
            event.created_at = event.created_at or utcnow()
            session.add(event)
            session.commit()
