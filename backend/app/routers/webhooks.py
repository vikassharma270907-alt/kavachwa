"""Inbound webhooks: store orders, Razorpay, courier NDR/OFD/delivered, and Kipps Voice post-call."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.config import is_live_mode, is_placeholder, settings
from app.database import get_session
from app.models import Escalation, NdrEvent, Order, UpiLink, WebhookReceipt, utcnow
from app.routers.agent_tools import verify_voice_webhook_secret
from app.routers.helpers import (
    DIRECT_RTO_LOSS_INR,
    expected_rto_saving_inr,
    log_audit,
    publish_state_refresh,
    resolve_order,
)
from app.services.conversation import add_message, add_template_message, cod_verify_template_for
from app.services.courier_client import release_awb
from app.services.experiment import get_merchant_settings, is_in_holdout
from app.services.followups import opt_out_phone, schedule_ndr_followups
from app.services.guardrails import sanitize_recording_url
from app.services.intent_router import route_reply
from app.services.kipps_client import trigger_workflow
from app.services.kipps_crm import record_contact_sync
from app.services.lifecycle import set_status
from app.services.razorpay_client import verify_razorpay_webhook_signature
from app.services.risk_engine import (
    detect_duplicate_order_24h,
    normalize_phone,
    score_cod_order,
)

router = APIRouter(prefix="/api/v1/webhooks", tags=["webhooks"])

ORDER_ID_PATTERN = r"^[A-Za-z0-9#._:\-]{1,64}$"


class OrderCreatedPayload(BaseModel):
    order_id: str = Field(pattern=ORDER_ID_PATTERN)
    customer_name: str = Field(min_length=1, max_length=120)
    phone: str = Field(min_length=8, max_length=20)
    item_summary: str = Field(min_length=1, max_length=200)
    cod_amount_inr: int = Field(ge=0, le=1_000_000)
    address_raw: str = Field(min_length=1, max_length=500)
    pincode: str = Field(min_length=1, max_length=10)
    preferred_language: str = "en"


class CourierNdrPayload(BaseModel):
    awb: str | None = Field(default=None, max_length=40)
    awb_code: str | None = Field(default=None, max_length=40)
    order_id: str | None = Field(default=None, max_length=64)
    courier_name: str = Field(default="Delhivery Surface", max_length=60)
    attempt_count: int = Field(default=1, ge=1, le=10)
    attempts: int | None = Field(default=None, ge=1, le=10)  # Shiprocket field name
    reason_code: str = Field(default="CUSTOMER_NOT_AVAILABLE", max_length=60)
    phone: str | None = Field(default=None, max_length=20)


class ShipmentEventPayload(BaseModel):
    order_id: str | None = Field(default=None, max_length=64)
    awb: str | None = Field(default=None, max_length=40)
    phone: str | None = Field(default=None, max_length=20)
    courier_name: str | None = Field(default=None, max_length=60)


# Kept for backwards compatibility with earlier simulator code.
OutForDeliveryPayload = ShipmentEventPayload


def claim_webhook_receipt(session: Session, provider: str, event_id: str | None) -> bool:
    """Return True the first time an event id is seen, False for a re-delivery."""
    if not event_id:
        return True
    key = f"{provider}:{event_id}"[:200]
    if session.get(WebhookReceipt, key) is not None:
        return False
    session.add(WebhookReceipt(id=key, provider=provider))
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        return False
    return True


def _release_awb(order: Order) -> None:
    if order.awb_code:
        return
    awb_info = release_awb(order)
    order.awb_code = awb_info["awb_code"]
    order.courier_name = awb_info["courier_name"]
    order.shiprocket_order_id = awb_info["shiprocket_order_id"]
    order.shiprocket_shipment_id = awb_info["shiprocket_shipment_id"]


def _flat_order_payload(order: Order, **extra: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "phone": order.phone,
        "first_name": (order.customer_name or "").split()[0] if order.customer_name else "",
        "order_id": order.id,
        "item_summary": order.item_summary,
        "cod_amount_inr": order.cod_amount_inr,
        "address_summary": order.address_enriched or order.address_raw,
        "rto_risk_score": order.rto_risk_score,
        "rto_risk_tier": order.rto_risk_tier,
        "preferred_language": order.preferred_language or "en",
    }
    payload.update(extra)
    return payload


_LAST_COURIER_AUTH_WARN_AT = 0.0


async def process_order_created(
    payload: OrderCreatedPayload,
    session: Session,
    *,
    force_no_holdout: bool = False,
) -> dict[str, Any]:
    """Screen an incoming COD order for RTO risk and 24h duplicate velocity."""
    norm_phone = normalize_phone(payload.phone)
    is_dup = detect_duplicate_order_24h(
        session, phone=norm_phone, address_raw=payload.address_raw, exclude_order_id=payload.order_id
    )
    score, tier, reasons, needs_landmark = score_cod_order(
        phone=norm_phone,
        address_raw=payload.address_raw,
        pincode=payload.pincode,
        cod_amount_inr=payload.cod_amount_inr,
        is_duplicate_24h=is_dup,
    )

    def _duplicate_response(existing: Order) -> dict[str, Any]:
        if claim_webhook_receipt(session, "order_created_dup", existing.id):
            log_audit(
                session, order_id=existing.id, phone=existing.phone, channel="SYSTEM",
                step_name="ORDER_CREATED_DUPLICATE_IGNORED",
                decision_detail=(
                    f"Replayed order-created ignored; preserving status {existing.status}."
                ),
                payload={"order_id": existing.id, "existing_status": existing.status},
            )
        return {
            "ok": True,
            "duplicate": True,
            "order_id": existing.id,
            "status": existing.status,
            "crm_stage": existing.crm_stage,
            "rto_risk_score": existing.rto_risk_score,
            "rto_risk_tier": existing.rto_risk_tier,
            "in_holdout": existing.in_holdout,
            "reasons": json.loads(existing.risk_reasons_json or "[]"),
            "is_duplicate_24h": is_dup,
            "awb_code": existing.awb_code,
        }

    order = session.get(Order, payload.order_id)
    if order is not None and order.status != "NEW":
        return _duplicate_response(order)
    if order is None:
        order = Order(id=payload.order_id, customer_name=payload.customer_name, phone=norm_phone,
                      item_summary=payload.item_summary, cod_amount_inr=payload.cod_amount_inr,
                      address_raw=payload.address_raw, pincode=payload.pincode, status="NEW")
    order.customer_name = payload.customer_name
    order.phone = norm_phone
    order.item_summary = payload.item_summary
    order.cod_amount_inr = payload.cod_amount_inr
    order.address_raw = payload.address_raw
    order.pincode = payload.pincode
    order.preferred_language = (payload.preferred_language or "en").lower()[:10]
    order.rto_risk_score = score
    order.rto_risk_tier = tier
    order.risk_reasons_json = json.dumps(reasons)
    holdout_pct = get_merchant_settings(session, "default").holdout_pct
    order.in_holdout = False if force_no_holdout else is_in_holdout(order.id, holdout_pct)
    session.add(order)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        existing = session.get(Order, payload.order_id)
        if existing is not None:
            return _duplicate_response(existing)
        raise
    session.refresh(order)

    needs_verification = is_dup or tier != "LOW"
    if needs_verification and order.in_holdout:
        _release_awb(order)
        log_audit(
            session, order_id=order.id, phone=order.phone, channel="SYSTEM",
            step_name="HOLDOUT_NO_INTERVENTION",
            decision_detail=(
                f"Holdout control group (no intervention): assigned to {holdout_pct:.1f}% holdout "
                f"(risk {score}/100 {tier}); skipping COD verification workflow and follow-ups."
            ),
            payload={
                "order_id": order.id, "score": score, "tier": tier, "reasons": reasons,
                "in_holdout": True, "holdout_pct": holdout_pct, "awb_code": order.awb_code,
            },
        )
        set_status(session, order, "CONFIRMED_COD", trigger="HOLDOUT_CONTROL")
        trigger_result = {"sent": False, "mode": "holdout_no_intervention"}
    elif needs_verification:
        log_audit(
            session, order_id=order.id, phone=order.phone, channel="SYSTEM",
            step_name="DUPLICATE_COD_DETECTED" if is_dup else "ORDER_RISK_SCORED",
            decision_detail=(
                f"Duplicate COD within 24h; AWB held (risk {score}/100 {tier})."
                if is_dup else f"Risk {score}/100 ({tier}): AWB held pending WhatsApp verification."
            ),
            payload={"order_id": order.id, "score": score, "tier": tier, "reasons": reasons,
                     "needs_landmark": needs_landmark, "is_duplicate_24h": is_dup,
                     "in_holdout": False},
        )
        set_status(session, order, "HOLD_PENDING_VERIFY", trigger=f"RISK_SCORED_{tier}")
        verify_template = cod_verify_template_for(order.preferred_language)
        add_template_message(session, order, verify_template)
        trigger_result = await trigger_workflow(
            settings.KIPPS_WORKFLOW_COD_VERIFY_URL,
            _flat_order_payload(order, needs_landmark=needs_landmark, is_duplicate_24h=is_dup,
                                template_name=verify_template,
                                demo_wait_seconds=settings.DEMO_WAIT_SECONDS),
        )
    else:
        _release_awb(order)
        log_audit(
            session, order_id=order.id, phone=order.phone, channel="SYSTEM",
            step_name="ORDER_AUTO_APPROVED",
            decision_detail=(
                f"LOW risk ({score}/100): no WhatsApp spend; AWB {order.awb_code} auto-released "
                f"via {order.courier_name}."
            ),
            payload={"order_id": order.id, "score": score, "tier": tier, "awb_code": order.awb_code,
                     "reasons": reasons, "in_holdout": order.in_holdout},
        )
        set_status(session, order, "CONFIRMED_COD", trigger="AUTO_APPROVED_LOW_RISK")
        trigger_result = {"sent": False, "mode": "not_required_low_risk"}

    publish_state_refresh(session)
    return {
        "ok": True,
        "order_id": order.id,
        "status": order.status,
        "crm_stage": order.crm_stage,
        "rto_risk_score": score,
        "rto_risk_tier": tier,
        "in_holdout": order.in_holdout,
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
    event_id: str | None = None,
) -> dict[str, Any]:
    """Verify the raw Razorpay HMAC, de-duplicate by event id, settle payment_link.paid."""
    if not verify_razorpay_webhook_signature(raw_body, received_signature):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid Razorpay webhook signature")
    try:
        body = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Malformed JSON webhook payload") from exc
    if not isinstance(body, dict):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Webhook payload must be a JSON object")

    event = body.get("event", "")
    if event != "payment_link.paid":
        return {"ok": True, "ignored": True, "event": event}

    pl_entity = body.get("payload", {}).get("payment_link", {}).get("entity", {})
    pay_entity = body.get("payload", {}).get("payment", {}).get("entity", {})
    pl_status = pl_entity.get("status")
    if not pl_status or str(pl_status).strip().lower() != "paid":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Payment link status is not paid",
        )
    pay_currency = pay_entity.get("currency")
    if pay_currency and str(pay_currency).strip().upper() != "INR":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported payment currency",
        )
    plink_id = pl_entity.get("id")
    order_id = (pl_entity.get("notes") or {}).get("order_id") or pl_entity.get("reference_id")
    payment_id = pay_entity.get("id") or f"pay_mock_{order_id or 'unknown'}"

    upi_link: UpiLink | None = session.get(UpiLink, plink_id) if plink_id else None
    if upi_link is None and order_id:
        upi_link = session.exec(
            select(UpiLink).where(UpiLink.order_id == order_id).order_by(UpiLink.created_at.desc())
        ).first()
    pay_amount = pay_entity.get("amount")
    if upi_link is not None:
        if pay_amount is None or isinstance(pay_amount, bool):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Missing payment amount",
            )
        try:
            paid_paise = int(pay_amount)
        except (TypeError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Malformed payment amount",
            ) from exc
        if paid_paise != upi_link.payable_amount_inr * 100:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Payment amount mismatch",
            )

    receipt_key = event_id or hashlib.sha256(raw_body).hexdigest()
    if not claim_webhook_receipt(session, "razorpay", receipt_key):
        log_audit(session, channel="RAZORPAY", step_name="WEBHOOK_DUPLICATE_IGNORED",
                  decision_detail=f"Razorpay event {receipt_key[:16]} re-delivered; already applied once.",
                  payload={"event_id": event_id})
        return {"ok": True, "duplicate": True, "event_id": event_id or receipt_key[:16]}

    order = session.get(Order, order_id or (upi_link.order_id if upi_link else ""))
    if order is None:
        return {"ok": True, "matched": False, "order_id": order_id}
    if order.in_holdout:
        return _holdout_skip(session, order, "RAZORPAY_PAYMENT")

    already_paid = order.payment_mode == "PREPAID_CONVERTED"
    if upi_link is not None:
        upi_link.status = "PAID"
        upi_link.razorpay_payment_id = payment_id
        upi_link.paid_at = utcnow()
        session.add(upi_link)
    order.payment_mode = "PREPAID_CONVERTED"
    _release_awb(order)
    session.add(order)
    session.commit()

    expected = 0 if already_paid else expected_rto_saving_inr(order.rto_risk_tier)
    log_audit(
        session, order_id=order.id, phone=order.phone, channel="RAZORPAY",
        step_name="UPI_PAYMENT_CONFIRMED",
        decision_detail=(
            f"Verified Razorpay HMAC for {payment_id}. COD → prepaid; express AWB {order.awb_code} "
            f"released. Expected RTO loss avoided ≈ ₹{expected}."
        ),
        payload={
            "event": event, "event_id": event_id, "payment_link_id": plink_id, "payment_id": payment_id,
            "discount_inr": upi_link.discount_inr if upi_link else 0,
            "payable_amount_inr": upi_link.payable_amount_inr if upi_link else order.cod_amount_inr,
            "awb_code": order.awb_code, "expected_savings_inr": expected,
        },
    )
    set_status(session, order, "PREPAID_CONVERTED", trigger="UPI_PAID")
    add_template_message(
        session, order, "kavachwa_upi_confirmed_v1",
        payable_amount_inr=f"{(upi_link.payable_amount_inr if upi_link else order.cod_amount_inr):,}",
        discount_inr=str(upi_link.discount_inr if upi_link else 0),
        razorpay_payment_id=payment_id,
    )
    trigger_result = await trigger_workflow(
        settings.KIPPS_WORKFLOW_UPI_CONFIRMED_URL,
        _flat_order_payload(order, payment_id=payment_id, awb_code=order.awb_code or "",
                            discount_inr=upi_link.discount_inr if upi_link else 0,
                            payable_amount_inr=upi_link.payable_amount_inr if upi_link else order.cod_amount_inr),
    )
    publish_state_refresh(session)
    return {
        "ok": True,
        "order_id": order.id,
        "status": order.status,
        "payment_mode": order.payment_mode,
        "awb_code": order.awb_code,
        "expected_savings_inr": expected,
        "kipps_trigger": trigger_result,
    }


def _holdout_skip(session: Session, order: Order, event: str) -> dict[str, Any]:
    """Record a webhook event for a control-group order without contacting the buyer."""
    log_audit(session, order_id=order.id, phone=order.phone, channel="SYSTEM",
              step_name="HOLDOUT_NO_INTERVENTION",
              decision_detail=f"Holdout control group: {event} recorded, buyer not contacted.",
              payload={"order_id": order.id, "event": event, "in_holdout": True})
    return {"ok": True, "order_id": order.id, "status": order.status,
            "kipps_trigger": {"sent": False, "mode": "holdout_no_intervention"}}


async def process_courier_ndr(payload: CourierNdrPayload, session: Session) -> dict[str, Any]:
    """Store a failed-delivery event, ping the buyer, and schedule NDR follow-ups."""
    awb = (payload.awb or payload.awb_code or "").strip()
    attempt = payload.attempts or payload.attempt_count
    order = resolve_order(session, order_id=payload.order_id, awb_code=awb or None, phone=payload.phone)
    if order is None:
        log_audit(session, channel="COURIER", step_name="COURIER_NDR_UNMATCHED",
                  decision_detail=f"Unmatched NDR webhook for AWB '{awb}' (HTTP 200 ack).",
                  payload=payload.model_dump())
        return {"ok": True, "matched": False, "awb_code": awb}
    if not claim_webhook_receipt(session, "courier", f"{order.id}:{attempt}"):
        log_audit(session, order_id=order.id, phone=order.phone, channel="COURIER",
                  step_name="WEBHOOK_DUPLICATE_IGNORED",
                  decision_detail=f"Duplicate NDR attempt {attempt} for order {order.id} ignored.",
                  payload={"awb": awb, "attempt": attempt})
        return {"ok": True, "duplicate": True, "order_id": order.id}

    effective_awb = awb or order.awb_code or f"AWB-{order.id}"
    order.awb_code = order.awb_code or effective_awb
    order.courier_name = payload.courier_name or order.courier_name
    session.add(order)
    ndr = NdrEvent(order_id=order.id, awb_code=effective_awb, courier_name=payload.courier_name,
                   attempt_count=attempt, reason_code=payload.reason_code)
    session.add(ndr)
    session.commit()
    session.refresh(ndr)

    if order.in_holdout:
        set_status(session, order, "NDR_ACTIVE", trigger="HOLDOUT_CONTROL")
        return _holdout_skip(session, order, "NDR")

    log_audit(
        session, order_id=order.id, phone=order.phone, channel="COURIER", step_name="NDR_RECEIVED",
        decision_detail=(
            f"Attempt #{attempt} {payload.reason_code} on AWB {effective_awb} ({payload.courier_name}). "
            "Buyer pinged on WhatsApp before the parcel slides into RTO."
        ),
        payload={"ndr_event_id": ndr.id, "awb_code": effective_awb, "attempt_count": attempt,
                 "reason_code": payload.reason_code},
    )
    set_status(session, order, "NDR_ACTIVE", trigger=f"NDR_ATTEMPT_{attempt}")
    schedule_ndr_followups(session, order, attempt)
    session.commit()
    add_template_message(session, order, "kavachwa_ndr_rescue_v1", attempt_count=str(attempt),
                         reason_code=payload.reason_code.replace("_", " ").lower())
    trigger_result = await trigger_workflow(
        settings.KIPPS_WORKFLOW_NDR_RESCUE_URL,
        _flat_order_payload(order, awb_code=effective_awb, courier_name=payload.courier_name,
                            ndr_attempt_count=attempt, ndr_reason=payload.reason_code),
    )
    publish_state_refresh(session)
    return {"ok": True, "matched": True, "order_id": order.id, "ndr_event_id": ndr.id,
            "status": order.status, "kipps_trigger": trigger_result}


async def process_out_for_delivery(payload: ShipmentEventPayload, session: Session) -> dict[str, Any]:
    """Proactive morning availability ping when the courier marks out-for-delivery."""
    order = resolve_order(session, order_id=payload.order_id, awb_code=payload.awb, phone=payload.phone)
    if order is None:
        return {"ok": False, "reason": "ORDER_NOT_FOUND"}
    effective_awb = (payload.awb or order.awb_code or "").strip()
    ndr_count = len(session.exec(select(NdrEvent).where(NdrEvent.order_id == order.id)).all())
    if not claim_webhook_receipt(session, "ofd", f"{order.id}:{effective_awb}:ndr{ndr_count}"):
        return {"ok": True, "duplicate": True, "order_id": order.id, "awb_code": order.awb_code,
                "status": order.status}
    if payload.awb and not order.awb_code:
        order.awb_code = payload.awb
    if payload.courier_name:
        order.courier_name = payload.courier_name
    session.add(order)
    session.commit()
    if order.status in ("CONFIRMED_COD", "PREPAID_CONVERTED", "REATTEMPT_SCHEDULED"):
        set_status(session, order, "DISPATCHED", trigger="OUT_FOR_DELIVERY")
    if order.in_holdout:
        return _holdout_skip(session, order, "OUT_FOR_DELIVERY")
    log_audit(
        session, order_id=order.id, phone=order.phone, channel="WHATSAPP_FLOW",
        step_name="OUT_FOR_DELIVERY_PING",
        decision_detail=(
            f"Out-for-delivery ping for AWB {order.awb_code or 'PENDING'} with buttons "
            "[I'm available] / [Reschedule]."
        ),
        payload={"order_id": order.id, "awb_code": order.awb_code, "template_name": "kavachwa_ofd_ping_v1"},
    )
    add_template_message(session, order, "kavachwa_ofd_ping_v1")
    trigger_result = await trigger_workflow(
        settings.KIPPS_WORKFLOW_FOLLOWUP_URL,
        _flat_order_payload(order, awb_code=order.awb_code or "", event_type="OUT_FOR_DELIVERY_PING"),
    )
    publish_state_refresh(session)
    return {"ok": True, "order_id": order.id, "awb_code": order.awb_code, "status": order.status,
            "template_name": "kavachwa_ofd_ping_v1", "buttons": ["I'm available", "Reschedule"],
            "kipps_trigger": trigger_result}


async def process_delivered(payload: ShipmentEventPayload, session: Session) -> dict[str, Any]:
    """Delivered: realise the saving if this order was rescued, and schedule feedback."""
    order = resolve_order(session, order_id=payload.order_id, awb_code=payload.awb, phone=payload.phone)
    if order is None:
        return {"ok": False, "reason": "ORDER_NOT_FOUND"}
    claimed = session.connection().execute(
        text("UPDATE orders SET status = 'DELIVERED', updated_at = :now WHERE id = :id AND status != 'DELIVERED'"),
        {"id": order.id, "now": utcnow().isoformat()},
    ).rowcount
    session.commit()
    session.refresh(order)
    if claimed != 1:
        return {"ok": True, "order_id": order.id, "status": order.status, "rupees_saved_delta": 0}
    rescued = (not order.in_holdout) and (
        session.exec(select(NdrEvent).where(NdrEvent.order_id == order.id)).first() is not None
    )
    saving = DIRECT_RTO_LOSS_INR if rescued else 0
    log_audit(
        session, order_id=order.id, phone=order.phone, channel="COURIER", step_name="ORDER_DELIVERED",
        decision_detail=(
            f"Delivered after an NDR rescue: RTO avoided, ₹{saving} freight and packaging saved."
            if rescued else "Delivered."
        ),
        payload={"order_id": order.id, "rescued_after_ndr": rescued, "in_holdout": order.in_holdout},
        rupees_saved_delta=saving,
    )
    set_status(session, order, "DELIVERED", trigger="COURIER_DELIVERED")
    publish_state_refresh(session)
    return {"ok": True, "order_id": order.id, "status": order.status, "rupees_saved_delta": saving}


def _extract_phone(contact: Any, fallback: Any) -> str:
    if isinstance(contact, dict):
        for key in ("phone_number", "phone", "number", "mobile"):
            if contact.get(key):
                return normalize_phone(str(contact[key]))
    if isinstance(contact, str) and contact.strip():
        return normalize_phone(contact)
    return normalize_phone(str(fallback or ""))


def _caller_text(transcript: Any) -> str:
    """Join the caller's turns; Kipps sends a list of {role, content} messages."""
    if isinstance(transcript, str):
        return transcript.strip()
    parts: list[str] = []
    if isinstance(transcript, list):
        for turn in transcript:
            if isinstance(turn, dict) and str(turn.get("role", "")).lower() in ("user", "caller", "customer"):
                content = turn.get("content") or turn.get("text") or ""
                if isinstance(content, str) and content.strip():
                    parts.append(content.strip())
    return " ".join(parts)[:2000]


async def process_voice_complete(body: dict[str, Any], session: Session) -> dict[str, Any]:
    """Kipps Voice post-call webhook: {contact, transcript, recorded_url, user_data}. Always 200."""
    from app.services.escalation import open_escalation

    user_data = body.get("user_data") if isinstance(body.get("user_data"), dict) else {}
    phone = _extract_phone(body.get("contact"), body.get("phone"))
    order_id = body.get("order_id") or user_data.get("order_id")
    order = resolve_order(session, order_id=str(order_id) if order_id else None, phone=phone or None)
    caller_text = _caller_text(body.get("transcript"))
    recorded_url = sanitize_recording_url(body.get("recorded_url"))
    if order is None:
        log_audit(session, phone=phone or None, channel="VOICE_AI", step_name="VOICE_CALL_UNMATCHED",
                  decision_detail="Voice call ended but no matching order was found.",
                  payload={"recorded_url": recorded_url})
        return {"ok": False, "reason": "ORDER_NOT_FOUND"}

    voice_key = hashlib.sha256(
        json.dumps(body, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()
    if not claim_webhook_receipt(session, "voice", voice_key):
        return {"ok": True, "duplicate": True, "order_id": order.id}

    routed = route_reply(caller_text)
    intent = str(routed["intent"])
    if order.in_holdout:
        if intent == "STOP":
            opt_out_phone(session, order.phone)
        log_audit(session, order_id=order.id, phone=order.phone, channel="SYSTEM",
                  step_name="HOLDOUT_NO_INTERVENTION",
                  decision_detail="Holdout control group: voice webhook recorded, buyer not contacted.",
                  payload={"order_id": order.id, "event": "VOICE_COMPLETE", "in_holdout": True})
        return {"ok": True, "order_id": order.id, "outcome": "HOLDOUT_NO_INTERVENTION",
                "intent": intent, "escalation_updated": False, "recorded_url": None}
    outcome = "REVIEWED"
    if intent == "STOP":
        opt_out_phone(session, order.phone)
        session.refresh(order)
        log_audit(session, order_id=order.id, phone=order.phone, channel="SYSTEM", step_name="BUYER_OPTED_OUT",
                  decision_detail="Caller asked not to be contacted: every buyer follow-up cancelled.",
                  payload={"source": "voice"})
        record_contact_sync(session, order, trigger="BUYER_OPTED_OUT")
        outcome = "OPTED_OUT"
    elif order.status == "HOLD_PENDING_VERIFY" and intent in ("CONFIRM", "RESCHEDULE", "ADDRESS_UPDATE"):
        _release_awb(order)
        session.add(order)
        session.commit()
        set_status(session, order, "CONFIRMED_COD", trigger="VOICE_AI_CONFIRMED")
        outcome = "CONFIRMED_COD"
    elif order.status == "HOLD_PENDING_VERIFY" and intent == "CANCEL":
        set_status(session, order, "CANCELLED_PRE_DISPATCH", trigger="VOICE_AI_CANCELLED")
        outcome = "CANCELLED_PRE_DISPATCH"
    elif order.status == "NDR_ACTIVE" and intent in ("CONFIRM", "RESCHEDULE", "ADDRESS_UPDATE"):
        set_status(session, order, "REATTEMPT_SCHEDULED", trigger="VOICE_AI_REATTEMPT")
        outcome = "REATTEMPT_SCHEDULED"
    elif routed["requires_escalation"] or intent == "FAKE_ATTEMPT":
        outcome = "ESCALATED"

    add_message(
        session, order, direction="INBOUND", sender="VOICE_AI", kind="call",
        body=f"Voice AI call transcript: “{caller_text[:300]}”" if caller_text else "Voice AI call ended.",
        meta={"recorded_url": recorded_url, "outcome": outcome, "intent": intent},
    )
    log_audit(
        session, order_id=order.id, phone=order.phone, channel="VOICE_AI", step_name="VOICE_CALL_COMPLETED",
        decision_detail=f"Voice AI call completed ({outcome}): {caller_text[:160]}",
        payload={"transcript": caller_text, "recorded_url": recorded_url, "outcome": outcome,
                 "intent": intent, "user_data": user_data},
    )

    escalation_updated = False
    if outcome == "ESCALATED":
        esc = open_escalation(
            session, order,
            category=str(routed["escalation_category"] or "VOICE_ESCALATION"),
            summary=f"Escalated from the Voice AI call: “{caller_text[:200]}”",
            voice_recording_url=recorded_url, trigger="VOICE_AI_ESCALATED",
        )
        escalation_updated = esc.voice_recording_url == recorded_url
    elif recorded_url:
        open_esc = session.exec(
            select(Escalation)
            .where(Escalation.order_id == order.id, Escalation.status == "OPEN")
            .order_by(Escalation.created_at.desc())
        ).first()
        if open_esc is not None:
            open_esc.voice_recording_url = recorded_url
            session.add(open_esc)
            session.commit()
            escalation_updated = True

    publish_state_refresh(session)
    return {"ok": True, "order_id": order.id, "outcome": outcome, "intent": intent,
            "escalation_updated": escalation_updated, "recorded_url": recorded_url}


def verify_order_created_signature(raw_body: bytes, received_hex: str, received_b64: str) -> bool:
    """Verify order-created HMAC-SHA256 (hex X-KavachWA-Signature or base64 X-Shopify-Hmac-Sha256)."""
    secret = (settings.ORDER_CREATED_WEBHOOK_SECRET or "").strip()
    if is_placeholder(secret):
        return False
    digest = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).digest()
    if received_hex.strip():
        return hmac.compare_digest(digest.hex(), received_hex.strip().lower())
    if received_b64.strip():
        expected_b64 = base64.b64encode(digest).decode("ascii")
        return hmac.compare_digest(expected_b64, received_b64.strip())
    return False


@router.post("/order-created")
async def webhook_order_created(request: Request, session: Session = Depends(get_session)) -> dict[str, Any]:
    """Ingest a new COD order and score it before releasing the courier AWB."""
    raw_body = await request.body()
    secret_configured = not is_placeholder(settings.ORDER_CREATED_WEBHOOK_SECRET)
    if secret_configured or is_live_mode(settings):
        sig_hex = request.headers.get("X-KavachWA-Signature", "")
        sig_b64 = request.headers.get("X-Shopify-Hmac-Sha256", "")
        if not verify_order_created_signature(raw_body, sig_hex, sig_b64):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid order-created webhook signature",
            )
    try:
        body = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Malformed JSON webhook payload") from exc
    try:
        payload = OrderCreatedPayload.model_validate(body)
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=exc.errors(),
        ) from exc
    return await process_order_created(payload, session)


@router.post("/razorpay")
async def webhook_razorpay(request: Request, session: Session = Depends(get_session)) -> dict[str, Any]:
    """Razorpay webhook verified against the unparsed raw bytes."""
    raw_body = await request.body()
    return await process_razorpay_webhook_bytes(
        raw_body,
        request.headers.get("X-Razorpay-Signature", ""),
        session,
        event_id=request.headers.get("x-razorpay-event-id"),
    )


def _courier_key_ok(request: Request, session: Session) -> bool:
    global _LAST_COURIER_AUTH_WARN_AT
    expected_key = (settings.COURIER_WEBHOOK_SECRET or settings.COURIER_WEBHOOK_API_KEY or "").strip()
    provided_key = request.headers.get("x-api-key", "").strip()
    if expected_key and not hmac.compare_digest(provided_key.encode(), expected_key.encode()):
        now = time.monotonic()
        if now - _LAST_COURIER_AUTH_WARN_AT >= 60.0:
            _LAST_COURIER_AUTH_WARN_AT = now
            log_audit(session, channel="COURIER", step_name="COURIER_WEBHOOK_AUTH_WARN",
                      decision_detail="Missing or invalid x-api-key; ignored and acknowledged with HTTP 200.",
                      payload={"provided": bool(provided_key)})
        return False
    return True


@router.post("/courier-ndr")
async def webhook_courier_ndr(payload: CourierNdrPayload, request: Request,
                              session: Session = Depends(get_session)) -> dict[str, Any]:
    """Courier NDR webhook (always HTTP 200, as Shiprocket requires)."""
    if not _courier_key_ok(request, session):
        return {"ok": False, "reason": "INVALID_API_KEY"}
    return await process_courier_ndr(payload, session)


@router.post("/out-for-delivery")
async def webhook_out_for_delivery(payload: ShipmentEventPayload, request: Request,
                                   session: Session = Depends(get_session)) -> dict[str, Any]:
    if not _courier_key_ok(request, session):
        return {"ok": False, "reason": "INVALID_API_KEY"}
    return await process_out_for_delivery(payload, session)


@router.post("/courier-delivered")
async def webhook_courier_delivered(payload: ShipmentEventPayload, request: Request,
                                    session: Session = Depends(get_session)) -> dict[str, Any]:
    if not _courier_key_ok(request, session):
        return {"ok": False, "reason": "INVALID_API_KEY"}
    return await process_delivered(payload, session)


async def _voice_handler(request: Request, session: Session) -> dict[str, Any]:
    try:
        body = await request.json()
    except (ValueError, UnicodeDecodeError):
        return {"ok": False, "reason": "INVALID_JSON"}
    if not isinstance(body, dict):
        return {"ok": False, "reason": "EXPECTED_OBJECT"}
    return await process_voice_complete(body, session)


@router.post("/kipps-voice-complete", dependencies=[Depends(verify_voice_webhook_secret)])
async def webhook_kipps_voice_complete(request: Request, session: Session = Depends(get_session)) -> dict[str, Any]:
    """Kipps Voice Agent post-call webhook (Speech Settings → Webhook URL)."""
    return await _voice_handler(request, session)


@router.post("/kipps/voice-complete", dependencies=[Depends(verify_voice_webhook_secret)])
async def webhook_kipps_voice_complete_alias(request: Request, session: Session = Depends(get_session)) -> dict[str, Any]:
    """Alias path kept for configs that used the nested form."""
    return await _voice_handler(request, session)
