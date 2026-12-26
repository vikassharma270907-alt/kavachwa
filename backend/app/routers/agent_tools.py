"""Fast (<3s) flat-JSON tools called by the Kipps WhatsApp Flow agent, AI agent and Voice agent.

Every response is a flat object with ``ok: bool`` so a Flow ``Condition`` node
can branch on it (Flow saves response values as text, so compare ok == "true").
Guardrails are enforced here, not in the prompt: the discount cap, the evidence
gate, the post-dispatch pincode block and the mandatory escalations.
"""

from __future__ import annotations

import hmac
import re
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import text
from sqlmodel import Session, select

from app.config import is_live_mode, is_placeholder, settings
from app.database import get_session
from app.models import NdrEvent, Order, UpiLink, utcnow
from app.routers.helpers import (
    DIRECT_RTO_LOSS_INR,
    expected_rto_saving_inr,
    log_audit,
    publish_state_refresh,
    resolve_order,
)
from app.services.conversation import add_message
from app.services.courier_client import release_awb, submit_ndr_action
from app.services.escalation import open_escalation
from app.services.experiment import get_merchant_settings
from app.services.followups import opt_out_phone
from app.services.guardrails import sanitize_recording_url, validate_fake_ndr_evidence
from app.services.intent_router import route_reply
from app.services.kipps_crm import record_contact_sync
from app.services.lifecycle import set_status
from app.services.razorpay_client import MAX_UPI_DISCOUNT_INR, create_upi_payment_link
from app.services.risk_engine import has_landmark

PRE_DISPATCH = {"NEW", "HOLD_PENDING_VERIFY", "CONFIRMED_COD", "PREPAID_CONVERTED"}
POST_DISPATCH = {"DISPATCHED", "NDR_ACTIVE", "REATTEMPT_SCHEDULED"}


def verify_tool_secret(
    x_kavachwa_secret: str | None = Header(default=None, alias="X-KavachWA-Secret"),
    x_tool_secret: str | None = Header(default=None, alias="X-Tool-Secret"),
) -> None:
    """Require the shared secret when configured or outside mock mode."""
    expected = (settings.KIPPS_TOOL_SHARED_SECRET or "").strip()
    if is_placeholder(expected):
        if is_live_mode(settings):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Tool secret required in live mode")
        return
    provided = (x_kavachwa_secret or x_tool_secret or "").strip()
    if not hmac.compare_digest(provided.encode(), expected.encode()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid tool secret header")


def verify_voice_webhook_secret(
    x_kavachwa_secret: str | None = Header(default=None, alias="X-KavachWA-Secret"),
    x_tool_secret: str | None = Header(default=None, alias="X-Tool-Secret"),
    secret: str | None = Query(default=None),
    token: str | None = Query(default=None),
) -> None:
    """Verify the Kipps Voice post-call webhook via header or URL query token.

    Kipps Speech Settings only exposes a plain URL field with no custom HTTP header input,
    so the voice webhook accepts ``?secret=<token>`` / ``?token=<token>`` in addition to
    ``X-KavachWA-Secret`` / ``X-Tool-Secret`` headers.
    """
    expected = (settings.KIPPS_TOOL_SHARED_SECRET or "").strip()
    if is_placeholder(expected):
        if is_live_mode(settings):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Tool secret required in live mode")
        return
    provided = (x_kavachwa_secret or x_tool_secret or secret or token or "").strip()
    if not hmac.compare_digest(provided.encode(), expected.encode()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid voice webhook secret")


router = APIRouter(prefix="/api/v1/tools", tags=["agent-tools"], dependencies=[Depends(verify_tool_secret)])


class OrderRefPayload(BaseModel):
    order_id: str | None = Field(default=None, max_length=64)
    phone: str | None = Field(default=None, max_length=20)
    reason: str | None = Field(default=None, max_length=300)
    cancel_reason: str | None = Field(default=None, max_length=300)
    channel: str | None = Field(default=None, max_length=30)
    note: str | None = Field(default=None, max_length=300)


class EnrichAddressPayload(BaseModel):
    order_id: str | None = Field(default=None, max_length=64)
    phone: str | None = Field(default=None, max_length=20)
    address_enriched: str = Field(default="", max_length=500)
    corrected_address: str | None = Field(default=None, max_length=500)
    landmark: str = Field(default="", max_length=200)
    new_pincode: str | None = Field(default=None, max_length=10)
    channel: str | None = Field(default=None, max_length=30)

    @model_validator(mode="after")
    def _alias_address(self) -> "EnrichAddressPayload":
        if not self.address_enriched and self.corrected_address:
            self.address_enriched = self.corrected_address
        return self


class CreateUpiLinkPayload(BaseModel):
    order_id: str | None = Field(default=None, max_length=64)
    phone: str | None = Field(default=None, max_length=20)
    discount_override_inr: int | None = Field(default=None, ge=0, le=100_000)
    channel: str | None = Field(default=None, max_length=30)


class SubmitNdrActionPayload(BaseModel):
    order_id: str | None = Field(default=None, max_length=64)
    phone: str | None = Field(default=None, max_length=20)
    awb_code: str | None = Field(default=None, max_length=40)
    action: str | None = Field(default=None, max_length=40)
    buyer_action: str | None = Field(default=None, max_length=40)
    reattempt_date: str | None = Field(default=None, max_length=20)
    updated_address: str | None = Field(default=None, max_length=500)
    fake_attempt_claimed: bool = False
    proof_type: str | None = Field(default=None, max_length=40)
    proof_summary: str | None = Field(default=None, max_length=600)
    attempt_count: int | None = Field(default=None, ge=1, le=10)
    channel: str | None = Field(default=None, max_length=30)

    @model_validator(mode="after")
    def _normalise_action(self) -> "SubmitNdrActionPayload":
        raw = (self.action or self.buyer_action or "REATTEMPT").strip().upper()
        if raw in ("DISPUTE_FAKE_ATTEMPT", "FAKE_ATTEMPT", "NOBODY_CAME"):
            self.fake_attempt_claimed = True
            raw = "REATTEMPT"
        elif raw in ("CANCEL", "RETURN", "RTO"):
            raw = "RTO"
        elif raw in ("RESCHEDULE_OFD", "RESCHEDULE", "REATTEMPT_TOMORROW"):
            raw = "REATTEMPT"
        self.action = raw
        if (self.proof_type or "").upper() in ("", "NONE"):
            self.proof_type = None
        return self


class EscalateToOpsPayload(BaseModel):
    order_id: str | None = Field(default=None, max_length=64)
    phone: str | None = Field(default=None, max_length=20)
    trigger_category: str = Field(default="MANUAL_REVIEW", max_length=60)
    summary_dossier: str = Field(min_length=1, max_length=2000)
    voice_recording_url: str | None = Field(default=None, max_length=500)


class RouteReplyPayload(BaseModel):
    phone: str | None = Field(default=None, max_length=20)
    order_id: str | None = Field(default=None, max_length=64)
    message: str = Field(default="", max_length=2000)
    record_message: bool = True


def _not_found() -> dict[str, Any]:
    return {"ok": False, "reason": "ORDER_NOT_FOUND"}


def _release(order: Order) -> None:
    if order.awb_code:
        return
    info = release_awb(order)
    order.awb_code = info["awb_code"]
    order.courier_name = info["courier_name"]
    order.shiprocket_order_id = info["shiprocket_order_id"]
    order.shiprocket_shipment_id = info["shiprocket_shipment_id"]


def _needs_landmark(order: Order) -> bool:
    address = f"{order.address_enriched} {order.landmark}".strip() or order.address_raw
    return not (re.search(r"\d", address) and has_landmark(address))


def _holdout_block(session: Session, order: Order, tool: str) -> dict[str, Any]:
    """Never send messages, calls, follow-ups, escalations, or discounts to holdout orders."""
    log_audit(session, order_id=order.id, phone=order.phone, channel="SYSTEM",
              step_name="HOLDOUT_NO_INTERVENTION",
              decision_detail=f"Holdout control group: tool '{tool}' blocked; buyer not contacted.",
              payload={"order_id": order.id, "tool": tool, "in_holdout": True})
    return {"ok": False, "order_id": order.id, "reason": "HOLDOUT_NO_INTERVENTION"}


@router.post("/confirm-order")
async def tool_confirm_order(payload: OrderRefPayload, session: Session = Depends(get_session)) -> dict[str, Any]:
    """Buyer confirmed the COD order: release the AWB and offer UPI if eligible."""
    order = resolve_order(session, order_id=payload.order_id, phone=payload.phone)
    if order is None:
        return _not_found()
    if order.in_holdout:
        return _holdout_block(session, order, "confirm-order")
    if order.status not in PRE_DISPATCH:
        return {"ok": False, "order_id": order.id, "reason": f"ORDER_ALREADY_{order.status}"}

    configured_discount = min(max(0, get_merchant_settings(session, "default").upi_discount_inr), MAX_UPI_DISCOUNT_INR)
    eligible = order.payment_mode == "COD" and order.cod_amount_inr >= settings.UPI_MIN_ORDER_INR
    _release(order)
    session.add(order)
    session.commit()
    log_audit(session, order_id=order.id, phone=order.phone, channel="WHATSAPP_AI",
              step_name="ORDER_CONFIRMED_COD",
              decision_detail=f"Buyer confirmed the COD order. AWB {order.awb_code} released.",
              payload={"order_id": order.id, "awb_code": order.awb_code, "eligible_for_upi": eligible})
    if order.status != "PREPAID_CONVERTED":
        set_status(session, order, "CONFIRMED_COD", trigger="BUYER_CONFIRMED")
    message = (
        f"Thanks {order.customer_name.split()[0]}, your order is confirmed. "
        + (f"Pay by UPI now and save ₹{configured_discount} with priority dispatch?" if eligible else "")
    ).strip()
    add_message(session, order, direction="OUTBOUND", sender="AI_AGENT", kind="text", body=message)
    publish_state_refresh(session)
    return {
        "ok": True,
        "order_id": order.id,
        "status": order.status,
        "awb_code": order.awb_code,
        "courier_name": order.courier_name,
        "needs_landmark": _needs_landmark(order),
        "eligible_for_upi": eligible,
        "discount_inr": configured_discount if eligible else 0,
        "message": message,
    }


@router.post("/cancel-order")
async def tool_cancel_order(payload: OrderRefPayload, session: Session = Depends(get_session)) -> dict[str, Any]:
    """Cancel before dispatch and record the ₹215 freight + packaging never spent."""
    order = resolve_order(session, order_id=payload.order_id, phone=payload.phone)
    if order is None:
        return _not_found()
    if order.in_holdout:
        return _holdout_block(session, order, "cancel-order")
    if order.status in POST_DISPATCH:
        esc = open_escalation(session, order, category="MANUAL_REVIEW",
                              summary="Buyer asked to cancel after dispatch; this needs an RTO decision.",
                              trigger="CANCEL_AFTER_DISPATCH")
        publish_state_refresh(session)
        return {"ok": False, "order_id": order.id, "requires_escalation": True,
                "reason": "CANCEL_AFTER_DISPATCH", "ticket_id": f"ESC-{esc.id}"}

    claimed = session.connection().execute(
        text(
            "UPDATE orders SET status = 'CANCELLED_PRE_DISPATCH', updated_at = :now "
            "WHERE id = :id AND status != 'CANCELLED_PRE_DISPATCH'"
        ),
        {"id": order.id, "now": utcnow().isoformat()},
    ).rowcount
    session.commit()
    session.refresh(order)
    already = claimed != 1
    saving = 0 if already else DIRECT_RTO_LOSS_INR
    reason = payload.cancel_reason or payload.reason or "buyer cancelled"
    log_audit(session, order_id=order.id, phone=order.phone, channel="WHATSAPP_AI",
              step_name="ORDER_CANCELLED_PRE_DISPATCH",
              decision_detail=f"Cancelled before dispatch ({reason}). ₹{saving} forward + reverse freight never spent.",
              payload={"order_id": order.id, "reason": reason}, rupees_saved_delta=saving)
    if not already:
        set_status(session, order, "CANCELLED_PRE_DISPATCH", trigger="BUYER_CANCELLED")
        add_message(session, order, direction="OUTBOUND", sender="AI_AGENT", kind="text",
                    body="Done, your order is cancelled and nothing will be shipped or charged.")
    publish_state_refresh(session)
    return {"ok": True, "order_id": order.id, "status": order.status,
            "rupees_saved_delta": saving, "freight_saved_inr": saving}


@router.post("/enrich-address")
async def tool_enrich_address(payload: EnrichAddressPayload, session: Session = Depends(get_session)) -> dict[str, Any]:
    """Save landmark / flat number; a pincode change after dispatch is blocked and escalated."""
    order = resolve_order(session, order_id=payload.order_id, phone=payload.phone)
    if order is None:
        return _not_found()
    if order.in_holdout:
        return _holdout_block(session, order, "enrich-address")

    new_pin = (payload.new_pincode or "").strip()
    if new_pin and new_pin != order.pincode.strip() and order.status in POST_DISPATCH:
        log_audit(session, order_id=order.id, phone=order.phone, channel="WHATSAPP_AI",
                  step_name="PINCODE_CHANGE_BLOCKED",
                  decision_detail=(f"Blocked pincode change {order.pincode} → {new_pin} after dispatch; "
                                   "the courier API cannot reroute. Escalated to a human."),
                  payload={"old_pincode": order.pincode, "new_pincode": new_pin, "status": order.status})
        esc = open_escalation(session, order, category="PINCODE_CHANGE",
                              summary=f"Buyer wants delivery at pincode {new_pin} after dispatch (was {order.pincode}).",
                              trigger="PINCODE_CHANGE_BLOCKED")
        publish_state_refresh(session)
        return {"ok": False, "order_id": order.id, "requires_escalation": True,
                "reason": "PINCODE_CHANGE_POST_DISPATCH", "ticket_id": f"ESC-{esc.id}"}

    if payload.address_enriched:
        order.address_enriched = payload.address_enriched.strip()
    if payload.landmark:
        order.landmark = payload.landmark.strip()
    if new_pin and order.status not in POST_DISPATCH:
        order.pincode = new_pin
    session.add(order)
    session.commit()
    readback = f"{order.address_enriched or order.address_raw}, {order.pincode}"
    if order.landmark and order.landmark.lower() not in readback.lower():
        readback = f"{order.address_enriched or order.address_raw}, {order.landmark}, {order.pincode}"
    log_audit(session, order_id=order.id, phone=order.phone, channel="WHATSAPP_AI", step_name="ADDRESS_ENRICHED",
              decision_detail=f"Collected landmark '{order.landmark}' and read the full address back to the buyer.",
              payload={"order_id": order.id, "address_enriched": order.address_enriched,
                       "landmark": order.landmark, "pincode": order.pincode})
    add_message(session, order, direction="OUTBOUND", sender="AI_AGENT", kind="text",
                body=f"Naya address: {readback}. Kya yeh bilkul sahi hai?")
    record_contact_sync(session, order, trigger="ADDRESS_ENRICHED")
    publish_state_refresh(session)
    return {"ok": True, "order_id": order.id, "address_enriched": order.address_enriched,
            "landmark": order.landmark, "pincode": order.pincode,
            "confirmed_address_readback": readback, "requires_escalation": False}


@router.post("/create-upi-link")
async def tool_create_upi_link(payload: CreateUpiLinkPayload, session: Session = Depends(get_session)) -> dict[str, Any]:
    """Razorpay UPI link with the ₹75 offer; the discount is capped at ₹150 (< ₹215 loss)."""
    order = resolve_order(session, order_id=payload.order_id, phone=payload.phone)
    if order is None:
        return _not_found()
    if order.in_holdout:
        return _holdout_block(session, order, "create-upi-link")
    if order.payment_mode != "COD" or order.status not in PRE_DISPATCH:
        return {"ok": False, "order_id": order.id, "reason": f"NOT_ELIGIBLE_{order.status}"}
    if order.cod_amount_inr < settings.UPI_MIN_ORDER_INR:
        return {"ok": False, "order_id": order.id, "reason": "BELOW_MIN_ORDER_VALUE",
                "min_order_inr": settings.UPI_MIN_ORDER_INR}

    is_prod_or_live = is_live_mode() or settings.APP_ENV.lower() in {"prod", "production"}
    discount_override = None if is_prod_or_live else payload.discount_override_inr
    if discount_override is None:
        discount_override = min(
            max(0, get_merchant_settings(session, "default").upi_discount_inr),
            MAX_UPI_DISCOUNT_INR,
        )
    link = await create_upi_payment_link(order_id=order.id, customer_name=order.customer_name,
                                         phone=order.phone, cod_amount_inr=order.cod_amount_inr,
                                         discount_override_inr=discount_override)
    existing = session.get(UpiLink, link["id"])
    if existing is not None:
        existing.discount_inr = link["discount_inr"]
        existing.payable_amount_inr = link["payable_amount_inr"]
        existing.short_url = link["short_url"]
        existing.status = "CREATED"
        session.add(existing)
    else:
        session.add(UpiLink(id=link["id"], order_id=order.id, original_amount_inr=link["original_amount_inr"],
                            discount_inr=link["discount_inr"], payable_amount_inr=link["payable_amount_inr"],
                            short_url=link["short_url"], status="CREATED"))
    session.commit()
    log_audit(session, order_id=order.id, phone=order.phone, channel="RAZORPAY", step_name="UPI_LINK_CREATED",
              decision_detail=(f"UPI link for ₹{link['payable_amount_inr']:,} (₹{link['discount_inr']} off, "
                               f"capped at ₹150 < ₹{DIRECT_RTO_LOSS_INR} RTO loss)."),
              payload=link)
    add_message(session, order, direction="OUTBOUND", sender="AI_AGENT", kind="payment_link",
                body=f"Pay ₹{link['payable_amount_inr']:,} by UPI and save ₹{link['discount_inr']}. Priority dispatch today.",
                meta={"short_url": link["short_url"], "original_amount_inr": link["original_amount_inr"],
                      "discount_inr": link["discount_inr"], "payable_amount_inr": link["payable_amount_inr"]})
    publish_state_refresh(session)
    return {"ok": True, "order_id": order.id, "upi_link_id": link["id"],
            "original_amount_inr": link["original_amount_inr"], "discount_inr": link["discount_inr"],
            "payable_amount_inr": link["payable_amount_inr"], "short_url": link["short_url"],
            "expected_savings_inr": expected_rto_saving_inr(order.rto_risk_tier), "mode": link["mode"]}


@router.post("/submit-ndr-action")
async def tool_submit_ndr_action(payload: SubmitNdrActionPayload, session: Session = Depends(get_session)) -> dict[str, Any]:
    """Reattempt / RTO / fake-attempt dispute with the Evidence Gate and Sunday→Monday shift."""
    order = resolve_order(session, order_id=payload.order_id, awb_code=payload.awb_code, phone=payload.phone)
    if order is None:
        return _not_found()
    if order.in_holdout:
        return _holdout_block(session, order, "submit-ndr-action")
    latest_ndr = session.exec(
        select(NdrEvent).where(NdrEvent.order_id == order.id).order_by(NdrEvent.created_at.desc())
    ).first()
    effective_awb = payload.awb_code or (latest_ndr.awb_code if latest_ndr else (order.awb_code or f"AWB-{order.id}"))
    attempt = payload.attempt_count or (latest_ndr.attempt_count if latest_ndr else 1)
    action = payload.action or "REATTEMPT"

    ok, evidence_status, evidence_reason = validate_fake_ndr_evidence(
        fake_attempt_claimed=payload.fake_attempt_claimed,
        proof_type=payload.proof_type,
        proof_summary=payload.proof_summary,
    )
    if not ok:
        log_audit(session, order_id=order.id, phone=order.phone, channel="SYSTEM", step_name="EVIDENCE_GATE_BLOCKED",
                  decision_detail=evidence_reason,
                  payload={"awb_code": effective_awb, "attempt_count": attempt, "proof_type": payload.proof_type,
                           "evidence_status": evidence_status})
        esc = open_escalation(session, order, category="MISSING_VERIFIABLE_PROOF",
                              summary="Buyer claims a fake delivery attempt but sent no call-log screenshot or voice proof.",
                              trigger="EVIDENCE_GATE_BLOCKED")
        publish_state_refresh(session)
        return {"ok": False, "order_id": order.id, "awb_code": effective_awb, "requires_escalation": True,
                "evidence_status": evidence_status, "reason": "MISSING_VERIFIABLE_PROOF",
                "detail": evidence_reason, "ticket_id": f"ESC-{esc.id}"}

    courier = await submit_ndr_action(awb_code=effective_awb, action=action, reattempt_date=payload.reattempt_date,
                                      updated_address=payload.updated_address or order.address_enriched or None,
                                      fake_attempt_claimed=payload.fake_attempt_claimed,
                                      proof_summary=payload.proof_summary)
    if latest_ndr is None:
        latest_ndr = NdrEvent(order_id=order.id, awb_code=effective_awb, courier_name=order.courier_name or "Delhivery Surface",
                              attempt_count=attempt, reason_code="CUSTOMER_NOT_AVAILABLE")
    latest_ndr.buyer_action = "FAKE_ATTEMPT_DISPUTE" if payload.fake_attempt_claimed else action
    latest_ndr.reattempt_date = courier["scheduled_date"]
    latest_ndr.fake_attempt_flagged = payload.fake_attempt_claimed
    latest_ndr.proof_type = payload.proof_type or latest_ndr.proof_type
    latest_ndr.proof_summary = payload.proof_summary or latest_ndr.proof_summary
    latest_ndr.courier_api_status = courier["courier_api_status"]
    latest_ndr.dispute_ticket_id = courier.get("dispute_ticket_id")
    session.add(latest_ndr)
    session.commit()
    session.refresh(latest_ndr)

    requires_escalation = bool(payload.fake_attempt_claimed and attempt >= 2)
    log_audit(
        session, order_id=order.id, phone=order.phone,
        channel="VISION_AI" if payload.proof_type in ("CALL_LOG_SCREENSHOT", "VISION_SCREENSHOT", "SMS_SCREENSHOT") else "COURIER",
        step_name="FAKE_NDR_DISPUTED" if payload.fake_attempt_claimed else "NDR_REATTEMPT_SCHEDULED",
        decision_detail=(
            ("Evidence Gate passed: fake attempt disputed with proof. " if payload.fake_attempt_claimed else "")
            + f"Reattempt booked for {courier['scheduled_date']} (Sundays shift to Monday; status {courier['courier_api_status']})."
        ),
        payload={"awb_code": effective_awb, "attempt_count": attempt, "scheduled_date": courier["scheduled_date"],
                 "dispute_ticket_id": courier.get("dispute_ticket_id"), "proof_type": payload.proof_type,
                 "proof_summary": payload.proof_summary, "evidence_status": evidence_status,
                 "requires_escalation": requires_escalation},
    )
    set_status(session, order, "RTO_CONFIRMED" if action == "RTO" else "REATTEMPT_SCHEDULED",
               trigger="NDR_RTO_ACCEPTED" if action == "RTO" else "NDR_REATTEMPT_BOOKED")
    dispute = courier.get("dispute_ticket_id")
    add_message(session, order, direction="OUTBOUND", sender="AI_AGENT", kind="text",
                body=((f"Dispute {dispute} filed with your proof. " if dispute else "")
                      + f"Fresh delivery attempt booked for {courier['scheduled_date']}."))
    ticket_id = None
    if requires_escalation:
        esc = open_escalation(
            session, order, category="FAKE_ATTEMPT_REPEAT",
            summary=(f"Attempt #{attempt} marked {latest_ndr.reason_code} without a real visit. "
                     f"Proof: {(payload.proof_summary or '').strip().rstrip('.')}. "
                     f"Dispute {dispute} filed, reattempt {courier['scheduled_date']}."),
            trigger="FAKE_ATTEMPT_REPEAT",
        )
        ticket_id = f"ESC-{esc.id}"
    publish_state_refresh(session)
    return {"ok": True, "order_id": order.id, "awb_code": effective_awb, "status": order.status,
            "scheduled_date": courier["scheduled_date"], "courier_api_status": courier["courier_api_status"],
            "dispute_ticket_id": dispute, "fake_attempt_flagged": payload.fake_attempt_claimed,
            "requires_escalation": requires_escalation, "ticket_id": ticket_id, "rupees_saved_delta": 0}


@router.post("/escalate-to-ops")
async def tool_escalate_to_ops(payload: EscalateToOpsPayload, session: Session = Depends(get_session)) -> dict[str, Any]:
    """Structured human handoff; call right before Kipps' built-in Assign to Human Agent."""
    order = resolve_order(session, order_id=payload.order_id, phone=payload.phone)
    if order is None:
        return _not_found()
    if order.in_holdout:
        return _holdout_block(session, order, "escalate-to-ops")
    esc = open_escalation(session, order, category=payload.trigger_category, summary=payload.summary_dossier,
                          voice_recording_url=sanitize_recording_url(payload.voice_recording_url),
                          trigger="AI_AGENT_ESCALATED")
    publish_state_refresh(session)
    return {"ok": True, "ticket_id": f"ESC-{esc.id}", "order_id": order.id, "status": order.status,
            "priority": esc.priority, "sla_due_at": esc.sla_due_at.isoformat() if esc.sla_due_at else "",
            "inbox_url": settings.KIPPS_INBOX_URL}


@router.post("/route-reply")
async def tool_route_reply(payload: RouteReplyPayload, session: Session = Depends(get_session)) -> dict[str, Any]:
    """Deterministic fast path for a buyer's free-text reply (Flow agent API node)."""
    routed = route_reply(payload.message)
    order = resolve_order(session, order_id=payload.order_id, phone=payload.phone)
    result: dict[str, Any] = {"ok": True, **routed, "order_id": order.id if order else "", "ticket_id": "", "reply_text": ""}
    if order is None:
        return result
    if order.in_holdout:
        if routed["intent"] == "STOP":
            opt_out_phone(session, order.phone)
        log_audit(session, order_id=order.id, phone=order.phone, channel="SYSTEM",
                  step_name="HOLDOUT_NO_INTERVENTION",
                  decision_detail="Holdout control group: inbound reply recorded, buyer not contacted.",
                  payload={"order_id": order.id, "intent": routed["intent"], "in_holdout": True})
        return {
            **result,
            "next_action": "holdout_no_intervention",
            "requires_escalation": False,
            "escalation_category": "",
            "holdout": True,
        }

    if payload.record_message and payload.message.strip():
        add_message(session, order, direction="INBOUND", sender="BUYER", kind="text", body=payload.message.strip(),
                    meta={"intent": routed["intent"], "language": routed["language"]})
    if routed["language"] != order.preferred_language and routed["language"] != "en":
        order.preferred_language = str(routed["language"])
        session.add(order)
        session.commit()
    log_audit(session, order_id=order.id, phone=order.phone, channel="WHATSAPP_FLOW", step_name="REPLY_ROUTED",
              decision_detail=f"Buyer reply routed as {routed['intent']} ({routed['language']}) → {routed['next_action']}.",
              payload={"intent": routed["intent"], "route": routed["route"], "language": routed["language"]})

    if routed["intent"] == "STOP":
        affected = opt_out_phone(session, order.phone)
        session.refresh(order)
        log_audit(session, order_id=order.id, phone=order.phone, channel="SYSTEM", step_name="BUYER_OPTED_OUT",
                  decision_detail="STOP honoured: all proactive follow-ups cancelled and the contact tagged opted-out.",
                  payload={"orders_opted_out": len(affected)})
        record_contact_sync(session, order, trigger="BUYER_OPTED_OUT")
        result["reply_text"] = "You will not get any more reminders from us. Reply START to opt back in."
        add_message(session, order, direction="OUTBOUND", sender="AI_AGENT", kind="text", body=result["reply_text"])
    elif routed["requires_escalation"]:
        esc = open_escalation(session, order, category=str(routed["escalation_category"]),
                              summary=f"Buyer wrote: “{payload.message.strip()[:200]}”", trigger="REPLY_ESCALATED")
        result["ticket_id"] = f"ESC-{esc.id}"
        result["reply_text"] = f"A specialist will take this over now. Your ticket is ESC-{esc.id}."
    publish_state_refresh(session)
    return result
