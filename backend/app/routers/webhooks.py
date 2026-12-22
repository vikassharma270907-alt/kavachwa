"""Inbound webhook handlers for orders, Razorpay, courier NDR, OFD pings, and Voice AI."""

import json
from typing import Any
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlmodel import Session, select

from app.config import settings
from app.database import get_session
from app.models import Escalation, NdrEvent, Order, UpiLink, utcnow
from app.routers.helpers import (
    log_audit,
    publish_state_refresh,
    resolve_order,
    touch_order,
)
from app.services.courier_client import release_awb
from app.services.kipps_client import trigger_workflow
from app.services.razorpay_client import verify_razorpay_webhook_signature
from app.services.risk_engine import (
    detect_duplicate_order_24h,
    normalize_phone,
    score_cod_order,
)

router = APIRouter(prefix="/api/v1/webhooks", tags=["webhooks"])


class OrderCreatedPayload(BaseModel):
    order_id: str
    customer_name: str
    phone: str
    item_summary: str
    cod_amount_inr: int
    address_raw: str
    pincode: str


class CourierNdrPayload(BaseModel):
    awb: str | None = None
    awb_code: str | None = None
    order_id: str | None = None
    courier_name: str = "Delhivery Surface"
    attempt_count: int = 1
    reason_code: str = "CUSTOMER_NOT_AVAILABLE"
    phone: str | None = None


class VoiceCompletePayload(BaseModel):
    contact: str | None = None
    phone: str | None = None
    order_id: str | None = None
    transcript: str = ""
    recorded_url: str | None = None
    user_data: dict[str, Any] | None = None


class OutForDeliveryPayload(BaseModel):
    order_id: str | None = None
    awb: str | None = None
    phone: str | None = None
    courier_name: str | None = None


async def process_order_created(
    payload: OrderCreatedPayload,
    session: Session,
) -> dict[str, Any]:
    """Screen an incoming COD order for RTO risk & 24h duplicate velocity."""
    norm_phone = normalize_phone(payload.phone)
    is_dup = detect_duplicate_order_24h(
        session,
        phone=norm_phone,
        address_raw=payload.address_raw,
        exclude_order_id=payload.order_id,
    )
    score, tier, reasons, needs_landmark = score_cod_order(
        phone=norm_phone,
        address_raw=payload.address_raw,
        pincode=payload.pincode,
        cod_amount_inr=payload.cod_amount_inr,
        is_duplicate_24h=is_dup,
    )

    existing = session.get(Order, payload.order_id)
    if existing:
        order = existing
        order.customer_name = payload.customer_name
        order.phone = norm_phone
        order.item_summary = payload.item_summary
        order.cod_amount_inr = payload.cod_amount_inr
        order.address_raw = payload.address_raw
        order.pincode = payload.pincode
        order.rto_risk_score = score
        order.rto_risk_tier = tier
        order.risk_reasons_json = json.dumps(reasons)
        touch_order(order)
    else:
        order = Order(
            id=payload.order_id,
            customer_name=payload.customer_name,
            phone=norm_phone,
            item_summary=payload.item_summary,
            cod_amount_inr=payload.cod_amount_inr,
            address_raw=payload.address_raw,
            pincode=payload.pincode,
            payment_mode="COD",
            status="HOLD_PENDING_VERIFY",
            rto_risk_score=score,
            rto_risk_tier=tier,
            risk_reasons_json=json.dumps(reasons),
        )
        session.add(order)

    if is_dup:
        order.status = "HOLD_PENDING_VERIFY"
        session.commit()
        session.refresh(order)
        log_audit(
            session,
            order_id=order.id,
            phone=order.phone,
            channel="SYSTEM",
            step_name="DUPLICATE_COD_DETECTED",
            decision_detail=(
                f"Duplicate/prank COD velocity detected within 24h; "
                f"AWB held automatically (risk {score}/100 {tier})."
            ),
            payload={
                "order_id": order.id,
                "score": score,
                "tier": tier,
                "reasons": reasons,
                "is_duplicate_24h": True,
            },
        )
        trigger_result = await trigger_workflow(
            settings.KIPPS_WORKFLOW_COD_VERIFY_URL,
            {
                "phone": order.phone,
                "order_id": order.id,
                "customer_name": order.customer_name,
                "item_summary": order.item_summary,
                "cod_amount_inr": order.cod_amount_inr,
                "rto_risk_score": score,
                "rto_risk_tier": tier,
                "needs_landmark": needs_landmark,
                "is_duplicate_24h": True,
                "demo_wait_seconds": settings.DEMO_WAIT_SECONDS,
            },
        )
    elif tier == "LOW":
        awb_info = release_awb(order)
        order.status = "CONFIRMED_COD"
        order.awb_code = awb_info["awb_code"]
        order.courier_name = awb_info["courier_name"]
        order.shiprocket_order_id = awb_info["shiprocket_order_id"]
        order.shiprocket_shipment_id = awb_info["shiprocket_shipment_id"]
        session.commit()
        session.refresh(order)
        log_audit(
            session,
            order_id=order.id,
            phone=order.phone,
            channel="SYSTEM",
            step_name="ORDER_AUTO_APPROVED",
            decision_detail=(
                f"LOW risk ({score}/100) — AWB {order.awb_code} auto-released via {order.courier_name}."
            ),
            payload={
                "order_id": order.id,
                "score": score,
                "tier": tier,
                "awb_code": order.awb_code,
                "reasons": reasons,
            },
        )
        trigger_result = {"sent": False, "mode": "not_required_low_risk"}
    else:
        order.status = "HOLD_PENDING_VERIFY"
        session.commit()
        session.refresh(order)
        log_audit(
            session,
            order_id=order.id,
            phone=order.phone,
            channel="SYSTEM",
            step_name="ORDER_RISK_SCORED",
            decision_detail=(
                f"Risk {score}/100 ({tier}) — AWB held pending WhatsApp verification."
            ),
            payload={
                "order_id": order.id,
                "score": score,
                "tier": tier,
                "reasons": reasons,
                "needs_landmark": needs_landmark,
            },
        )
        trigger_result = await trigger_workflow(
            settings.KIPPS_WORKFLOW_COD_VERIFY_URL,
            {
                "phone": order.phone,
                "order_id": order.id,
                "customer_name": order.customer_name,
                "item_summary": order.item_summary,
                "cod_amount_inr": order.cod_amount_inr,
                "rto_risk_score": score,
                "rto_risk_tier": tier,
                "needs_landmark": needs_landmark,
                "is_duplicate_24h": False,
                "demo_wait_seconds": settings.DEMO_WAIT_SECONDS,
            },
        )

    publish_state_refresh(session)
    return {
        "ok": True,
        "order_id": order.id,
        "status": order.status,
        "rto_risk_score": score,
        "rto_risk_tier": tier,
        "is_duplicate_24h": is_dup,
        "needs_landmark": needs_landmark,
        "reasons": reasons,
        "awb_code": order.awb_code,
        "kipps_trigger": trigger_result,
    }


async def process_razorpay_webhook_bytes(
    raw_body: bytes,
    received_signature: str,
    session: Session,
) -> dict[str, Any]:
    """Verify raw Razorpay webhook HMAC and settle payment_link.paid events."""
    if not verify_razorpay_webhook_signature(raw_body, received_signature):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Razorpay webhook signature",
        )

    try:
        body = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Malformed JSON webhook payload",
        ) from exc
    if not isinstance(body, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Webhook payload must be a JSON object",
        )
    event = body.get("event", "")
    if event != "payment_link.paid":
        return {"ok": True, "ignored": True, "event": event}

    pl_entity = body.get("payload", {}).get("payment_link", {}).get("entity", {})
    pay_entity = body.get("payload", {}).get("payment", {}).get("entity", {})
    plink_id = pl_entity.get("id")
    notes = pl_entity.get("notes") or {}
    order_id = notes.get("order_id")
    payment_id = pay_entity.get("id") or f"pay_mock_{order_id or 'unknown'}"

    upi_link: UpiLink | None = session.get(UpiLink, plink_id) if plink_id else None
    if not upi_link and order_id:
        upi_link = session.exec(
            select(UpiLink)
            .where(UpiLink.order_id == order_id)
            .order_by(UpiLink.created_at.desc())
        ).first()

    order = session.get(Order, order_id or (upi_link.order_id if upi_link else ""))
    if not order:
        return {"ok": True, "matched": False, "order_id": order_id}

    already_paid = order.payment_mode == "PREPAID_CONVERTED"
    if upi_link:
        upi_link.status = "PAID"
        upi_link.razorpay_payment_id = payment_id
        upi_link.paid_at = utcnow()

    order.payment_mode = "PREPAID_CONVERTED"
    order.status = "PREPAID_CONVERTED"
    if not order.awb_code:
        awb_info = release_awb(order)
        order.awb_code = awb_info["awb_code"]
        order.courier_name = awb_info["courier_name"]
        order.shiprocket_order_id = awb_info["shiprocket_order_id"]
        order.shiprocket_shipment_id = awb_info["shiprocket_shipment_id"]
    touch_order(order)
    session.commit()
    session.refresh(order)

    savings = 0 if already_paid else 215
    log_audit(
        session,
        order_id=order.id,
        phone=order.phone,
        channel="RAZORPAY",
        step_name="UPI_PAYMENT_CONFIRMED",
        decision_detail=(
            f"Verified Razorpay HMAC for {payment_id}. "
            f"Order upgraded COD → PREPAID_CONVERTED; Express AWB {order.awb_code} released."
        ),
        payload={
            "event": event,
            "payment_link_id": plink_id,
            "payment_id": payment_id,
            "discount_inr": upi_link.discount_inr if upi_link else 0,
            "payable_amount_inr": (
                upi_link.payable_amount_inr if upi_link else order.cod_amount_inr
            ),
            "awb_code": order.awb_code,
        },
        rupees_saved_delta=savings,
    )

    trigger_result = await trigger_workflow(
        settings.KIPPS_WORKFLOW_UPI_CONFIRMED_URL,
        {
            "phone": order.phone,
            "order_id": order.id,
            "payment_id": payment_id,
            "awb_code": order.awb_code or "",
            "discount_inr": upi_link.discount_inr if upi_link else 0,
            "payable_amount_inr": (
                upi_link.payable_amount_inr if upi_link else order.cod_amount_inr
            ),
        },
    )

    publish_state_refresh(session)
    return {
        "ok": True,
        "order_id": order.id,
        "status": order.status,
        "payment_mode": order.payment_mode,
        "awb_code": order.awb_code,
        "rupees_saved_delta": savings,
        "kipps_trigger": trigger_result,
    }


@router.post("/order-created")
async def webhook_order_created(
    payload: OrderCreatedPayload,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Ingest a new COD order and score it before releasing courier AWB."""
    return await process_order_created(payload, session)


@router.post("/razorpay")
async def webhook_razorpay(
    request: Request,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Receive Razorpay webhook using unparsed raw bytes for HMAC verification."""
    raw_body = await request.body()
    signature = request.headers.get("X-Razorpay-Signature", "")
    return await process_razorpay_webhook_bytes(raw_body, signature, session)


@router.post("/courier-ndr")
async def webhook_courier_ndr(
    payload: CourierNdrPayload,
    request: Request,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Courier NDR webhook (strictly HTTP 200 per Shiprocket requirement)."""
    expected_key = (settings.COURIER_WEBHOOK_API_KEY or "").strip()
    provided_key = request.headers.get("x-api-key", "").strip()
    if expected_key and provided_key != expected_key:
        log_audit(
            session,
            channel="COURIER",
            step_name="COURIER_NDR_AUTH_WARN",
            decision_detail="Missing or invalid x-api-key; logged safely with HTTP 200.",
            payload={"provided": bool(provided_key)},
        )
        return {"ok": False, "reason": "INVALID_API_KEY"}

    awb = (payload.awb or payload.awb_code or "").strip()
    order = resolve_order(
        session,
        order_id=payload.order_id,
        awb_code=awb or None,
        phone=payload.phone,
    )
    if not order:
        log_audit(
            session,
            channel="COURIER",
            step_name="COURIER_NDR_UNMATCHED",
            decision_detail=f"Unmatched NDR webhook for AWB '{awb}' (HTTP 200 ack).",
            payload=payload.model_dump(),
        )
        return {"ok": True, "matched": False, "awb_code": awb}

    effective_awb = awb or order.awb_code or f"AWB-{order.id}"
    if not order.awb_code:
        order.awb_code = effective_awb
    order.courier_name = payload.courier_name or order.courier_name
    order.status = "NDR_ACTIVE"
    touch_order(order)

    ndr = NdrEvent(
        order_id=order.id,
        awb_code=effective_awb,
        courier_name=payload.courier_name,
        attempt_count=payload.attempt_count,
        reason_code=payload.reason_code,
    )
    session.add(ndr)
    session.commit()
    session.refresh(ndr)

    log_audit(
        session,
        order_id=order.id,
        phone=order.phone,
        channel="COURIER",
        step_name="NDR_RECEIVED",
        decision_detail=(
            f"Attempt #{payload.attempt_count} {payload.reason_code} "
            f"on AWB {effective_awb} ({payload.courier_name})."
        ),
        payload={
            "ndr_event_id": ndr.id,
            "awb_code": effective_awb,
            "attempt_count": payload.attempt_count,
            "reason_code": payload.reason_code,
        },
    )

    trigger_result = await trigger_workflow(
        settings.KIPPS_WORKFLOW_NDR_RESCUE_URL,
        {
            "phone": order.phone,
            "order_id": order.id,
            "awb_code": effective_awb,
            "courier_name": payload.courier_name,
            "attempt_count": payload.attempt_count,
            "reason_code": payload.reason_code,
        },
    )

    publish_state_refresh(session)
    return {
        "ok": True,
        "matched": True,
        "order_id": order.id,
        "ndr_event_id": ndr.id,
        "status": order.status,
        "kipps_trigger": trigger_result,
    }


@router.post("/kipps-voice-complete")
async def webhook_kipps_voice_complete(
    payload: VoiceCompletePayload,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Persist Voice AI call transcript and audio URL, attaching to open escalation."""
    phone = normalize_phone(payload.contact or payload.phone or "")
    order = resolve_order(session, order_id=payload.order_id, phone=phone or None)
    order_id = order.id if order else payload.order_id

    transcript_lower = (payload.transcript or "").lower()
    outcome = "REVIEWED"
    if any(k in transcript_lower for k in ("cancel", "nahi chahiye", "rto")):
        outcome = "CANCELLED"
        if order:
            order.status = "CANCELLED_PRE_DISPATCH"
            touch_order(order)
    elif any(k in transcript_lower for k in ("confirm", "haan", "kal deliver", "reattempt")):
        outcome = "CONFIRMED_REATTEMPT"
        if order and order.status in ("HOLD_PENDING_VERIFY", "NDR_ACTIVE"):
            order.status = (
                "REATTEMPT_SCHEDULED"
                if order.status == "NDR_ACTIVE"
                else "CONFIRMED_COD"
            )
            touch_order(order)
    elif any(k in transcript_lower for k in ("escalat", "human", "manager", "fake")):
        outcome = "ESCALATED"
        if order:
            order.status = "ESCALATED_HUMAN"
            touch_order(order)

    # Attach recording URL to open escalation for the order if present
    escalation_updated = False
    if order_id and payload.recorded_url:
        open_esc = session.exec(
            select(Escalation)
            .where(Escalation.order_id == order_id, Escalation.status == "OPEN")
            .order_by(Escalation.created_at.desc())
        ).first()
        if open_esc:
            open_esc.voice_recording_url = payload.recorded_url
            escalation_updated = True
    session.commit()

    log_audit(
        session,
        order_id=order_id,
        phone=phone or (order.phone if order else None),
        channel="VOICE_AI",
        step_name="VOICE_CALL_COMPLETED",
        decision_detail=f"Voice AI fallback call completed ({outcome}): {payload.transcript[:160]}",
        payload={
            "transcript": payload.transcript,
            "recorded_url": payload.recorded_url,
            "outcome": outcome,
            "user_data": payload.user_data or {},
            "escalation_updated": escalation_updated,
        },
    )

    publish_state_refresh(session)
    return {
        "ok": True,
        "order_id": order_id,
        "outcome": outcome,
        "escalation_updated": escalation_updated,
        "recorded_url": payload.recorded_url,
    }


@router.post("/out-for-delivery")
async def webhook_out_for_delivery(
    payload: OutForDeliveryPayload,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Phase 3 Feature 2: Send proactive morning availability check when OFD."""
    order = resolve_order(
        session,
        order_id=payload.order_id,
        awb_code=payload.awb,
        phone=payload.phone,
    )
    order_id = order.id if order else payload.order_id
    phone = (order.phone if order else None) or normalize_phone(payload.phone or "")
    awb = (payload.awb or (order.awb_code if order else None) or "").strip()
    courier_name = payload.courier_name or (
        order.courier_name if order else "Delhivery Surface"
    )

    if order and order.status in ("CONFIRMED_COD", "PREPAID_CONVERTED"):
        order.status = "DISPATCHED"
        touch_order(order)
        session.commit()

    log_audit(
        session,
        order_id=order_id,
        phone=phone or None,
        channel="WHATSAPP_FLOW",
        step_name="OUT_FOR_DELIVERY_PING",
        decision_detail=(
            f"Proactive morning OFD ping sent for AWB {awb or 'PENDING'} "
            f"with quick replies [I'm Available] / [Reschedule to Evening/Tomorrow]."
        ),
        payload={
            "order_id": order_id,
            "awb_code": awb,
            "courier_name": courier_name,
            "template_name": "kavachwa_ofd_ping_v1",
            "buttons": ["I'm Available", "Reschedule to Evening/Tomorrow"],
        },
    )

    trigger_result = (
        await trigger_workflow(
            settings.KIPPS_WORKFLOW_NDR_RESCUE_URL,
            {
                "phone": phone,
                "order_id": order_id or "",
                "awb_code": awb,
                "courier_name": courier_name,
                "event_type": "OUT_FOR_DELIVERY_PING",
            },
        )
        if phone
        else {"sent": False, "mode": "skipped_no_phone"}
    )

    publish_state_refresh(session)
    return {
        "ok": True,
        "order_id": order_id,
        "awb_code": awb,
        "status": order.status if order else None,
        "template_name": "kavachwa_ofd_ping_v1",
        "buttons": ["I'm Available", "Reschedule to Evening/Tomorrow"],
        "kipps_trigger": trigger_result,
    }
