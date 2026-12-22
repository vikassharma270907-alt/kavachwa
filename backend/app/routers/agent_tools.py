"""Fast (<3s) flat-JSON tool endpoints invoked by Kipps.ai WhatsApp & Voice AI agents."""

from typing import Any
from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel
from sqlmodel import Session, select

from app.config import settings
from app.database import get_session
from app.models import Escalation, NdrEvent, UpiLink
from app.routers.helpers import (
    log_audit,
    publish_state_refresh,
    resolve_order,
    touch_order,
)
from app.services.courier_client import release_awb, submit_ndr_action
from app.services.guardrails import validate_fake_ndr_evidence
from app.services.razorpay_client import create_upi_payment_link


def verify_tool_secret(
    x_tool_secret: str | None = Header(default=None, alias="X-Tool-Secret"),
) -> None:
    """Enforce optional X-Tool-Secret header only when configured."""
    expected = (settings.KIPPS_TOOL_SHARED_SECRET or "").strip()
    if expected and (x_tool_secret or "").strip() != expected:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid X-Tool-Secret header",
        )


router = APIRouter(
    prefix="/api/v1/tools",
    tags=["agent-tools"],
    dependencies=[Depends(verify_tool_secret)],
)


class OrderRefPayload(BaseModel):
    order_id: str | None = None
    phone: str | None = None
    reason: str | None = None


class EnrichAddressPayload(BaseModel):
    order_id: str | None = None
    phone: str | None = None
    address_enriched: str = ""
    landmark: str = ""
    new_pincode: str | None = None


class CreateUpiLinkPayload(BaseModel):
    order_id: str | None = None
    phone: str | None = None
    discount_override_inr: int | None = None


class SubmitNdrActionPayload(BaseModel):
    order_id: str | None = None
    phone: str | None = None
    awb_code: str | None = None
    action: str = "REATTEMPT"
    reattempt_date: str | None = None
    updated_address: str | None = None
    fake_attempt_claimed: bool = False
    proof_type: str | None = None
    proof_summary: str | None = None
    attempt_count: int | None = None


class EscalateToOpsPayload(BaseModel):
    order_id: str | None = None
    phone: str | None = None
    trigger_category: str = "MANUAL_REVIEW"
    summary_dossier: str
    voice_recording_url: str | None = None


@router.post("/confirm-order")
async def tool_confirm_order(
    payload: OrderRefPayload,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Confirm a held COD order and release its courier AWB."""
    order = resolve_order(session, order_id=payload.order_id, phone=payload.phone)
    if not order:
        return {"ok": False, "reason": "ORDER_NOT_FOUND"}

    order.status = "CONFIRMED_COD"
    if not order.awb_code:
        awb_info = release_awb(order)
        order.awb_code = awb_info["awb_code"]
        order.courier_name = awb_info["courier_name"]
        order.shiprocket_order_id = awb_info["shiprocket_order_id"]
        order.shiprocket_shipment_id = awb_info["shiprocket_shipment_id"]
    touch_order(order)
    session.commit()
    session.refresh(order)

    log_audit(
        session,
        order_id=order.id,
        phone=order.phone,
        channel="WHATSAPP_AI",
        step_name="ORDER_CONFIRMED_COD",
        decision_detail=f"Buyer confirmed COD order. AWB {order.awb_code} released.",
        payload={"order_id": order.id, "awb_code": order.awb_code},
    )
    publish_state_refresh(session)
    return {
        "ok": True,
        "order_id": order.id,
        "status": order.status,
        "awb_code": order.awb_code,
        "courier_name": order.courier_name,
    }


@router.post("/cancel-order")
async def tool_cancel_order(
    payload: OrderRefPayload,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Cancel an order pre-dispatch and record ₹215 direct freight saved."""
    order = resolve_order(session, order_id=payload.order_id, phone=payload.phone)
    if not order:
        return {"ok": False, "reason": "ORDER_NOT_FOUND"}

    already_cancelled = order.status == "CANCELLED_PRE_DISPATCH"
    order.status = "CANCELLED_PRE_DISPATCH"
    touch_order(order)
    session.commit()
    session.refresh(order)

    savings = 0 if already_cancelled else 215
    log_audit(
        session,
        order_id=order.id,
        phone=order.phone,
        channel="WHATSAPP_AI",
        step_name="ORDER_CANCELLED_PRE_DISPATCH",
        decision_detail=(
            f"Cancelled pre-dispatch ({payload.reason or 'buyer cancelled'}). "
            f"Avoided ₹{savings} forward+reverse freight."
        ),
        payload={"order_id": order.id, "reason": payload.reason or "buyer_cancelled"},
        rupees_saved_delta=savings,
    )
    publish_state_refresh(session)
    return {
        "ok": True,
        "order_id": order.id,
        "status": order.status,
        "rupees_saved_delta": savings,
    }


@router.post("/enrich-address")
async def tool_enrich_address(
    payload: EnrichAddressPayload,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Update landmark/address, blocking post-dispatch pincode changes."""
    order = resolve_order(session, order_id=payload.order_id, phone=payload.phone)
    if not order:
        return {"ok": False, "reason": "ORDER_NOT_FOUND"}

    if (
        payload.new_pincode
        and payload.new_pincode.strip() != order.pincode.strip()
        and order.status == "NDR_ACTIVE"
    ):
        log_audit(
            session,
            order_id=order.id,
            phone=order.phone,
            channel="WHATSAPP_AI",
            step_name="PINCODE_CHANGE_BLOCKED",
            decision_detail=(
                f"Blocked post-dispatch pincode change {order.pincode} → "
                f"{payload.new_pincode.strip()} while NDR_ACTIVE; escalation required."
            ),
            payload={
                "old_pincode": order.pincode,
                "new_pincode": payload.new_pincode.strip(),
                "status": order.status,
            },
        )
        publish_state_refresh(session)
        return {
            "ok": False,
            "order_id": order.id,
            "requires_escalation": True,
            "reason": "PINCODE_CHANGE_POST_DISPATCH",
        }

    if payload.address_enriched:
        order.address_enriched = payload.address_enriched.strip()
    if payload.landmark:
        order.landmark = payload.landmark.strip()
    if payload.new_pincode and payload.new_pincode.strip():
        order.pincode = payload.new_pincode.strip()
    touch_order(order)
    session.commit()
    session.refresh(order)

    log_audit(
        session,
        order_id=order.id,
        phone=order.phone,
        channel="WHATSAPP_AI",
        step_name="ADDRESS_ENRICHED",
        decision_detail=(
            f"Captured landmark '{order.landmark}' and enriched address for courier delivery."
        ),
        payload={
            "order_id": order.id,
            "address_enriched": order.address_enriched,
            "landmark": order.landmark,
            "pincode": order.pincode,
        },
    )
    publish_state_refresh(session)
    return {
        "ok": True,
        "order_id": order.id,
        "address_enriched": order.address_enriched,
        "landmark": order.landmark,
        "pincode": order.pincode,
    }


@router.post("/create-upi-link")
async def tool_create_upi_link(
    payload: CreateUpiLinkPayload,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Generate a Razorpay UPI link with strict ₹150 max discount guardrail."""
    order = resolve_order(session, order_id=payload.order_id, phone=payload.phone)
    if not order:
        return {"ok": False, "reason": "ORDER_NOT_FOUND"}

    link_data = await create_upi_payment_link(
        order_id=order.id,
        customer_name=order.customer_name,
        phone=order.phone,
        cod_amount_inr=order.cod_amount_inr,
        discount_override_inr=payload.discount_override_inr,
    )

    existing = session.get(UpiLink, link_data["id"])
    if existing:
        existing.discount_inr = link_data["discount_inr"]
        existing.payable_amount_inr = link_data["payable_amount_inr"]
        existing.short_url = link_data["short_url"]
        existing.status = "CREATED"
    else:
        session.add(
            UpiLink(
                id=link_data["id"],
                order_id=order.id,
                original_amount_inr=link_data["original_amount_inr"],
                discount_inr=link_data["discount_inr"],
                payable_amount_inr=link_data["payable_amount_inr"],
                short_url=link_data["short_url"],
                status="CREATED",
            )
        )
    session.commit()

    log_audit(
        session,
        order_id=order.id,
        phone=order.phone,
        channel="RAZORPAY",
        step_name="UPI_LINK_CREATED",
        decision_detail=(
            f"Generated UPI link for ₹{link_data['payable_amount_inr']} "
            f"(₹{link_data['discount_inr']} discount applied, cap ₹150)."
        ),
        payload=link_data,
    )
    publish_state_refresh(session)
    return {
        "ok": True,
        "order_id": order.id,
        "upi_link_id": link_data["id"],
        "original_amount_inr": link_data["original_amount_inr"],
        "discount_inr": link_data["discount_inr"],
        "payable_amount_inr": link_data["payable_amount_inr"],
        "short_url": link_data["short_url"],
        "mode": link_data["mode"],
    }


@router.post("/submit-ndr-action")
async def tool_submit_ndr_action(
    payload: SubmitNdrActionPayload,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Submit courier NDR action with Sunday->Monday shift and fake-attempt escalation."""
    order = resolve_order(
        session,
        order_id=payload.order_id,
        awb_code=payload.awb_code,
        phone=payload.phone,
    )
    if not order:
        return {"ok": False, "reason": "ORDER_NOT_FOUND"}

    latest_ndr = session.exec(
        select(NdrEvent)
        .where(NdrEvent.order_id == order.id)
        .order_by(NdrEvent.created_at.desc())
    ).first()

    effective_awb = payload.awb_code or (
        latest_ndr.awb_code if latest_ndr else (order.awb_code or f"AWB-{order.id}")
    )
    effective_attempt = (
        payload.attempt_count
        if payload.attempt_count is not None
        else (latest_ndr.attempt_count if latest_ndr else 1)
    )

    # Machine-enforced Evidence Gate: prevent unsubstantiated fake-attempt disputes
    evidence_ok, evidence_status, evidence_reason = validate_fake_ndr_evidence(
        fake_attempt_claimed=payload.fake_attempt_claimed,
        proof_type=payload.proof_type,
        proof_summary=payload.proof_summary,
    )
    if not evidence_ok:
        log_audit(
            session,
            order_id=order.id,
            phone=order.phone,
            channel="SYSTEM",
            step_name="EVIDENCE_GATE_BLOCKED",
            decision_detail=evidence_reason,
            payload={
                "awb_code": effective_awb,
                "attempt_count": effective_attempt,
                "proof_type": payload.proof_type,
                "proof_summary": payload.proof_summary,
                "evidence_status": evidence_status,
            },
        )
        publish_state_refresh(session)
        return {
            "ok": False,
            "order_id": order.id,
            "awb_code": effective_awb,
            "requires_escalation": True,
            "evidence_status": evidence_status,
            "reason": "MISSING_VERIFIABLE_PROOF",
            "detail": evidence_reason,
        }

    courier_resp = await submit_ndr_action(
        awb_code=effective_awb,
        action=payload.action,
        reattempt_date=payload.reattempt_date,
        updated_address=payload.updated_address or order.address_enriched or None,
        fake_attempt_claimed=payload.fake_attempt_claimed,
        proof_summary=payload.proof_summary,
    )

    if latest_ndr:
        latest_ndr.buyer_action = payload.action.upper()
        latest_ndr.reattempt_date = courier_resp["scheduled_date"]
        latest_ndr.fake_attempt_flagged = payload.fake_attempt_claimed
        if payload.proof_type:
            latest_ndr.proof_type = payload.proof_type
        if payload.proof_summary:
            latest_ndr.proof_summary = payload.proof_summary
        latest_ndr.courier_api_status = courier_resp["courier_api_status"]
    else:
        latest_ndr = NdrEvent(
            order_id=order.id,
            awb_code=effective_awb,
            courier_name=order.courier_name or "Delhivery Surface",
            attempt_count=effective_attempt,
            reason_code="CUSTOMER_NOT_AVAILABLE",
            buyer_action=payload.action.upper(),
            reattempt_date=courier_resp["scheduled_date"],
            fake_attempt_flagged=payload.fake_attempt_claimed,
            proof_type=payload.proof_type,
            proof_summary=payload.proof_summary,
            courier_api_status=courier_resp["courier_api_status"],
        )
        session.add(latest_ndr)

    requires_escalation = bool(payload.fake_attempt_claimed and effective_attempt >= 2)
    order.status = (
        "RTO_CONFIRMED" if payload.action.upper() == "RTO" else "REATTEMPT_SCHEDULED"
    )
    touch_order(order)
    session.commit()
    session.refresh(latest_ndr)

    savings = 215 if payload.action.upper() != "RTO" else 0
    channel = "VISION_AI" if payload.proof_summary else "COURIER"
    log_audit(
        session,
        order_id=order.id,
        phone=order.phone,
        channel=channel,
        step_name="FAKE_NDR_DISPUTED" if payload.fake_attempt_claimed else "NDR_REATTEMPT_SCHEDULED",
        decision_detail=(
            f"{'Fake attempt disputed with Vision AI proof! ' if payload.fake_attempt_claimed else ''}"
            f"Reattempt scheduled for {courier_resp['scheduled_date']} "
            f"(status: {courier_resp['courier_api_status']})."
        ),
        payload={
            "awb_code": effective_awb,
            "attempt_count": effective_attempt,
            "scheduled_date": courier_resp["scheduled_date"],
            "dispute_ticket_id": courier_resp.get("dispute_ticket_id"),
            "proof_type": payload.proof_type,
            "proof_summary": payload.proof_summary,
            "requires_escalation": requires_escalation,
        },
        rupees_saved_delta=savings,
    )
    publish_state_refresh(session)
    return {
        "ok": True,
        "order_id": order.id,
        "awb_code": effective_awb,
        "scheduled_date": courier_resp["scheduled_date"],
        "courier_api_status": courier_resp["courier_api_status"],
        "dispute_ticket_id": courier_resp.get("dispute_ticket_id"),
        "fake_attempt_flagged": payload.fake_attempt_claimed,
        "requires_escalation": requires_escalation,
        "rupees_saved_delta": savings,
    }


@router.post("/escalate-to-ops")
async def tool_escalate_to_ops(
    payload: EscalateToOpsPayload,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Create a structured human escalation dossier and update order status."""
    order = resolve_order(session, order_id=payload.order_id, phone=payload.phone)
    if not order:
        return {"ok": False, "reason": "ORDER_NOT_FOUND"}

    esc = Escalation(
        order_id=order.id,
        phone=order.phone,
        trigger_category=payload.trigger_category,
        summary_dossier=payload.summary_dossier,
        voice_recording_url=payload.voice_recording_url,
        status="OPEN",
    )
    order.status = "ESCALATED_HUMAN"
    touch_order(order)
    session.add(esc)
    session.commit()
    session.refresh(esc)

    log_audit(
        session,
        order_id=order.id,
        phone=order.phone,
        channel="WHATSAPP_AI",
        step_name="ESCALATED_TO_OPS",
        decision_detail=(
            f"Ticket ESC-{esc.id} created ({payload.trigger_category}) for human ops review."
        ),
        payload={
            "ticket_id": f"ESC-{esc.id}",
            "trigger_category": payload.trigger_category,
            "summary_dossier": payload.summary_dossier,
        },
    )
    publish_state_refresh(session)
    return {
        "ok": True,
        "ticket_id": f"ESC-{esc.id}",
        "order_id": order.id,
        "status": "ESCALATED_HUMAN",
        "inbox_url": settings.KIPPS_INBOX_URL,
    }
