"""Control Tower state, SSE stream, mock UPI payment, WAV audio, and 1-click simulators."""

import asyncio
import hashlib
import hmac
import io
import json
import math
import struct
import wave
from typing import Any
from fastapi import APIRouter, BackgroundTasks, Depends, Query, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlmodel import Session, delete, select

from app.config import settings
from app.database import engine, get_session
from app.models import AgentAuditLog, Escalation, NdrEvent, Order, UpiLink
from app.routers.agent_tools import (
    EnrichAddressPayload,
    EscalateToOpsPayload,
    SubmitNdrActionPayload,
    tool_enrich_address,
    tool_escalate_to_ops,
    tool_submit_ndr_action,
)
from app.routers.helpers import build_dashboard_state, publish_state_refresh
from app.routers.webhooks import (
    CourierNdrPayload,
    OrderCreatedPayload,
    OutForDeliveryPayload,
    VoiceCompletePayload,
    process_order_created,
    process_razorpay_webhook_bytes,
    webhook_courier_ndr,
    webhook_kipps_voice_complete,
    webhook_out_for_delivery,
)
from app.services.broadcaster import broadcaster
from app.services.guardrails import build_evidence_pack, summarize_guardrails
from app.services.razorpay_client import create_upi_payment_link

router = APIRouter(prefix="/api/v1", tags=["dashboard"])


class ResolveEscalationPayload(BaseModel):
    resolution_action: str = "APPROVED_DISPUTE"  # APPROVED_DISPUTE | REATTEMPT_OVERRIDE | RTO_ACCEPTED | MANUAL_REFUND
    operator_note: str = "Verified dossier and approved courier dispute."


def _build_demo_wav_bytes() -> bytes:
    """Generate a lightweight 2-second synthesized WAV clip in memory for <audio> playback."""
    sample_rate = 16000
    duration_sec = 2.0
    total_samples = int(sample_rate * duration_sec)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        frames = bytearray()
        for i in range(total_samples):
            t = i / sample_rate
            # Gentle dual-tone ring/chime envelope
            freq = 440.0 if t < 1.0 else 523.25
            envelope = math.sin(math.pi * (t % 1.0)) * 0.25
            sample = int(32767 * envelope * math.sin(2.0 * math.pi * freq * t))
            frames.extend(struct.pack("<h", sample))
        wav_file.writeframes(bytes(frames))
    return buf.getvalue()


_DEMO_WAV_BYTES = _build_demo_wav_bytes()


def _sign_razorpay_payload(raw_body: bytes) -> str:
    return hmac.new(
        (settings.RAZORPAY_WEBHOOK_SECRET or "").encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()


def _clear_all_tables(session: Session) -> None:
    session.exec(delete(AgentAuditLog))
    session.exec(delete(Escalation))
    session.exec(delete(NdrEvent))
    session.exec(delete(UpiLink))
    session.exec(delete(Order))
    session.commit()


@router.get("/health")
async def health_check() -> dict[str, Any]:
    """Liveness check endpoint."""
    return {
        "ok": True,
        "service": "kavachwa-backend",
        "mock_razorpay": settings.RAZORPAY_MOCK_MODE,
        "mock_courier": settings.MOCK_COURIER_MODE,
    }


@router.get("/dashboard/demo-audio.wav")
async def get_demo_audio() -> Response:
    """Serve synthesized playable WAV clip for demo Voice AI escalations."""
    return Response(content=_DEMO_WAV_BYTES, media_type="audio/wav")


@router.get("/dashboard/state")
async def get_dashboard_state(
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Return full live Control Tower & Analytics snapshot."""
    return build_dashboard_state(session)


@router.get("/dashboard/stream")
async def stream_dashboard_events() -> StreamingResponse:
    """Server-Sent Events stream pushing real-time updates to the Control Tower."""

    async def event_generator():
        queue = broadcaster.subscribe()
        try:
            with Session(engine) as session:
                initial_event = json.dumps(
                    {
                        "type": "state_refresh",
                        "state": build_dashboard_state(session),
                    },
                    default=str,
                )
            yield f"event: update\ndata: {initial_event}\n\n"

            while True:
                try:
                    data = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield f"event: update\ndata: {data}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            broadcaster.unsubscribe(queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/dashboard/mock-upi-pay/{order_id}")
async def mock_upi_pay(
    order_id: str,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Simulate a Razorpay UPI payment by signing a real HMAC webhook payload."""
    order = session.get(Order, order_id)
    if not order:
        return {"ok": False, "reason": "ORDER_NOT_FOUND"}

    upi_link = session.exec(
        select(UpiLink)
        .where(UpiLink.order_id == order_id)
        .order_by(UpiLink.created_at.desc())
    ).first()
    if not upi_link:
        link_data = await create_upi_payment_link(
            order_id=order.id,
            customer_name=order.customer_name,
            phone=order.phone,
            cod_amount_inr=order.cod_amount_inr,
        )
        upi_link = UpiLink(
            id=link_data["id"],
            order_id=order.id,
            original_amount_inr=link_data["original_amount_inr"],
            discount_inr=link_data["discount_inr"],
            payable_amount_inr=link_data["payable_amount_inr"],
            short_url=link_data["short_url"],
            status="CREATED",
        )
        session.add(upi_link)
        session.commit()
        session.refresh(upi_link)

    webhook_payload = {
        "event": "payment_link.paid",
        "payload": {
            "payment_link": {
                "entity": {
                    "id": upi_link.id,
                    "status": "paid",
                    "notes": {
                        "order_id": order.id,
                        "discount_inr": str(upi_link.discount_inr),
                    },
                }
            },
            "payment": {
                "entity": {
                    "id": f"pay_mock_{order.id}",
                    "method": "upi",
                    "amount": upi_link.payable_amount_inr * 100,
                }
            },
        },
    }
    raw_body = json.dumps(webhook_payload).encode("utf-8")
    signature = _sign_razorpay_payload(raw_body)
    return await process_razorpay_webhook_bytes(raw_body, signature, session)


def _latest_order(session: Session) -> Order | None:
    return session.exec(select(Order).order_by(Order.created_at.desc())).first()


@router.post("/dashboard/simulate/high-risk-cod")
async def simulate_high_risk_cod(
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Simulate a ₹1,899 COD sneaker order scoring exactly 75/100 HIGH."""
    existing_count = len(session.exec(select(Order)).all())
    order_id = f"KW-{1042 + existing_count}"
    # Prefix '22' (+30) + incomplete address (+25) + ₹1,899 >= 1500 (+20) = 75 HIGH
    payload = OrderCreatedPayload(
        order_id=order_id,
        customer_name="Aarav Verma",
        phone=f"+91981110{1000 + existing_count}",
        item_summary="Velocity Knit Sneakers (Size 9)",
        cod_amount_inr=1899,
        address_raw="Gomti Nagar Lucknow",
        pincode="226010",
    )
    return await process_order_created(payload, session)


@router.post("/dashboard/simulate/duplicate-cod")
async def simulate_duplicate_cod(
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Simulate a duplicate COD order from the latest buyer within 24h (+30)."""
    base = _latest_order(session)
    if not base:
        base_resp = await simulate_high_risk_cod(session)
        base = session.get(Order, base_resp["order_id"])

    existing_count = len(session.exec(select(Order)).all())
    dup_payload = OrderCreatedPayload(
        order_id=f"KW-DUP-{1042 + existing_count}",
        customer_name=base.customer_name if base else "Aarav Verma",
        phone=base.phone if base else "+919811101000",
        item_summary="Velocity Knit Sneakers (Size 9 - Repeat)",
        cod_amount_inr=1899,
        address_raw=base.address_raw if base else "Gomti Nagar Lucknow",
        pincode=base.pincode if base else "226010",
    )
    return await process_order_created(dup_payload, session)


@router.post("/dashboard/simulate/out-for-delivery")
async def simulate_out_for_delivery(
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Simulate proactive morning Out-for-Delivery WhatsApp availability ping."""
    order = _latest_order(session)
    if not order:
        created = await simulate_high_risk_cod(session)
        order = session.get(Order, created["order_id"])

    from fastapi import Request as _Req  # unused; invoke helper directly

    _ = _Req
    return await webhook_out_for_delivery(
        OutForDeliveryPayload(
            order_id=order.id,
            awb=order.awb_code or f"AWB{order.id.replace('-', '')}",
            phone=order.phone,
            courier_name=order.courier_name or "Delhivery Surface",
        ),
        session,
    )


@router.post("/dashboard/simulate/fake-ndr")
async def simulate_fake_ndr(
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Simulate Attempt 2 fake-NDR CUSTOMER_NOT_AVAILABLE event."""
    order = _latest_order(session)
    if not order:
        created = await simulate_high_risk_cod(session)
        order = session.get(Order, created["order_id"])

    ndr_payload = CourierNdrPayload(
        awb=order.awb_code or f"AWB{order.id.replace('-', '')}",
        order_id=order.id,
        courier_name=order.courier_name or "Delhivery Surface",
        attempt_count=2,
        reason_code="CUSTOMER_NOT_AVAILABLE",
        phone=order.phone,
    )
    # Invoke directly without HTTP headers requirement
    from starlette.requests import Request as StarletteRequest

    fake_scope = {"type": "http", "headers": []}
    return await webhook_courier_ndr(
        ndr_payload, StarletteRequest(fake_scope), session
    )


@router.post("/dashboard/simulate/razorpay-paid")
async def simulate_razorpay_paid(
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Pay the latest UPI link or create and settle one for the latest order."""
    latest_link = session.exec(
        select(UpiLink)
        .where(UpiLink.status == "CREATED")
        .order_by(UpiLink.created_at.desc())
    ).first()
    if latest_link:
        return await mock_upi_pay(latest_link.order_id, session)

    order = _latest_order(session)
    if not order:
        created = await simulate_high_risk_cod(session)
        order = session.get(Order, created["order_id"])
    return await mock_upi_pay(order.id, session)


@router.post("/dashboard/simulate/voice-complete")
async def simulate_voice_complete(
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Simulate Voice AI fallback call completion with real playable WAV audio."""
    order = _latest_order(session)
    if not order:
        created = await simulate_high_risk_cod(session)
        order = session.get(Order, created["order_id"])

    base_url = settings.PUBLIC_BASE_URL.rstrip("/")
    payload = VoiceCompletePayload(
        contact=order.phone,
        order_id=order.id,
        transcript=(
            "Haan bhaiya, delivery boy ne koi call nahi kiya tha. "
            "Mera ghar Shiv Mandir ke paas hai, kal dopahar ko deliver karwa do."
        ),
        recorded_url=f"{base_url}/api/v1/dashboard/demo-audio.wav",
        user_data={"language": "hi-en", "sentiment": "frustrated_then_reassured"},
    )
    return await webhook_kipps_voice_complete(payload, session)


async def _run_full_demo_sequence(reset_first: bool = True) -> None:
    """Deterministic 6-step KavachWA demo story run in the background."""
    from starlette.requests import Request as StarletteRequest

    fake_req = StarletteRequest({"type": "http", "headers": []})
    base_url = settings.PUBLIC_BASE_URL.rstrip("/")

    with Session(engine) as session:
        if reset_first:
            _clear_all_tables(session)
            publish_state_refresh(session)

        # Step 1: High-Risk COD Order ₹1,899 (75/100 HIGH)
        await process_order_created(
            OrderCreatedPayload(
                order_id="KW-DEMO-1042",
                customer_name="Aarav Verma",
                phone="+919811104200",
                item_summary="Velocity Knit Sneakers (Size 9)",
                cod_amount_inr=1899,
                address_raw="Gomti Nagar Lucknow",
                pincode="226010",
            ),
            session,
        )
    await asyncio.sleep(1.4)

    # Step 2: Hinglish Address Enrichment
    with Session(engine) as session:
        await tool_enrich_address(
            EnrichAddressPayload(
                order_id="KW-DEMO-1042",
                address_enriched="B-42, Vibhuti Khand, Gomti Nagar, Near Shiv Mandir, Lucknow",
                landmark="Near Shiv Mandir",
                new_pincode="226010",
            ),
            session,
        )
    await asyncio.sleep(1.4)

    # Step 3: ₹75 UPI Discount Conversion Paid (HMAC verified)
    with Session(engine) as session:
        await mock_upi_pay("KW-DEMO-1042", session)
    await asyncio.sleep(1.4)

    # Step 4: Proactive Out-for-Delivery Ping + Courier Fake-NDR Attempt 2
    with Session(engine) as session:
        order = session.get(Order, "KW-DEMO-1042")
        await webhook_out_for_delivery(
            OutForDeliveryPayload(
                order_id="KW-DEMO-1042",
                awb=order.awb_code if order else "AWB1042",
                phone="+919811104200",
                courier_name="Delhivery Surface",
            ),
            session,
        )
    await asyncio.sleep(1.2)
    with Session(engine) as session:
        order = session.get(Order, "KW-DEMO-1042")
        await webhook_courier_ndr(
            CourierNdrPayload(
                awb=order.awb_code if order else "AWB1042",
                order_id="KW-DEMO-1042",
                courier_name="Delhivery Surface",
                attempt_count=2,
                reason_code="CUSTOMER_NOT_AVAILABLE",
                phone="+919811104200",
            ),
            fake_req,
            session,
        )
    await asyncio.sleep(1.4)

    # Step 5: Vision AI Call-Log Proof + Non-Sunday Reattempt Scheduled
    with Session(engine) as session:
        await tool_submit_ndr_action(
            SubmitNdrActionPayload(
                order_id="KW-DEMO-1042",
                action="REATTEMPT",
                reattempt_date=None,
                fake_attempt_claimed=True,
                proof_type="CALL_LOG_SCREENSHOT",
                proof_summary=(
                    "Vision AI verified buyer call log: 0 incoming calls from courier "
                    "between 10:00–18:00 IST on delivery date."
                ),
            ),
            session,
        )
    await asyncio.sleep(1.4)

    # Step 6: Escalation Dossier + Voice AI Complete with playable WAV clip
    with Session(engine) as session:
        await tool_escalate_to_ops(
            EscalateToOpsPayload(
                order_id="KW-DEMO-1042",
                phone="+919811104200",
                trigger_category="FAKE_ATTEMPT_REPEAT",
                summary_dossier=(
                    "Attempt #2 marked CUSTOMER_NOT_AVAILABLE without calling buyer. "
                    "Vision AI call-log screenshot attached; reattempt scheduled & courier disputed."
                ),
                voice_recording_url=f"{base_url}/api/v1/dashboard/demo-audio.wav",
            ),
            session,
        )
        await webhook_kipps_voice_complete(
            VoiceCompletePayload(
                contact="+919811104200",
                order_id="KW-DEMO-1042",
                transcript=(
                    "Haan bhaiya, delivery boy ne koi call nahi kiya tha. "
                    "Mera ghar Shiv Mandir ke paas hai, fake attempt dispute karo aur kal deliver karwa do."
                ),
                recorded_url=f"{base_url}/api/v1/dashboard/demo-audio.wav",
                user_data={"verified_by": "voice_ai_hinglish"},
            ),
            session,
        )
        # Emit explicit completion event so frontend stops spinner cleanly
        broadcaster.publish(
            {
                "type": "full_demo_complete",
                "state": build_dashboard_state(session),
            }
        )


@router.post("/dashboard/simulate/full-demo")
async def simulate_full_demo(
    background_tasks: BackgroundTasks,
    reset: bool = Query(default=True),
) -> dict[str, Any]:
    """Phase 3 Feature 4: Launch deterministic 6-step KavachWA demo sequence."""
    background_tasks.add_task(_run_full_demo_sequence, reset)
    return {
        "ok": True,
        "started": True,
        "reset": reset,
        "steps": 6,
    }


@router.get("/dashboard/guardrails")
async def get_guardrails_telemetry(
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Return live telemetry of machine-enforced deterministic guardrails."""
    logs = session.exec(select(AgentAuditLog)).all()
    return {"ok": True, "guardrails": summarize_guardrails(list(logs))}


@router.get("/dashboard/evidence-pack/{order_id}")
async def get_evidence_pack(
    order_id: str,
    masked: bool = Query(default=True),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Return a SHA-256 checksummed, DPDP-masked courier dispute evidence bundle."""
    order = session.get(Order, order_id)
    if not order:
        return {"ok": False, "reason": "ORDER_NOT_FOUND"}

    ndr_events = list(
        session.exec(select(NdrEvent).where(NdrEvent.order_id == order_id)).all()
    )
    escalations = list(
        session.exec(select(Escalation).where(Escalation.order_id == order_id)).all()
    )
    audit_logs = list(
        session.exec(select(AgentAuditLog).where(AgentAuditLog.order_id == order_id)).all()
    )
    upi_links = list(
        session.exec(select(UpiLink).where(UpiLink.order_id == order_id)).all()
    )
    pack = build_evidence_pack(
        order=order,
        ndr_events=ndr_events,
        escalations=escalations,
        audit_logs=audit_logs,
        upi_links=upi_links,
        dpdp_masked=masked,
    )
    return {"ok": True, "evidence_pack": pack}


@router.post("/dashboard/escalations/{escalation_id}/resolve")
async def resolve_escalation(
    escalation_id: int,
    payload: ResolveEscalationPayload,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Human-in-the-loop resolution endpoint closing an open escalation dossier."""
    esc = session.get(Escalation, escalation_id)
    if not esc:
        return {"ok": False, "reason": "ESCALATION_NOT_FOUND"}

    order = session.get(Order, esc.order_id)
    esc.status = "RESOLVED"
    action = (payload.resolution_action or "APPROVED_DISPUTE").upper()
    if order:
        if action == "RTO_ACCEPTED":
            order.status = "RTO_CONFIRMED"
        elif action in ("APPROVED_DISPUTE", "REATTEMPT_OVERRIDE"):
            order.status = "REATTEMPT_SCHEDULED"
        elif action == "MANUAL_REFUND":
            order.status = "CANCELLED_PRE_DISPATCH"
    session.commit()
    session.refresh(esc)

    from app.routers.helpers import log_audit

    log_audit(
        session,
        order_id=esc.order_id,
        phone=esc.phone,
        channel="SYSTEM",
        step_name="ESCALATION_RESOLVED",
        decision_detail=(
            f"Human operator resolved ESC-{esc.id} with {action}: {payload.operator_note}"
        ),
        payload={
            "ticket_id": f"ESC-{esc.id}",
            "resolution_action": action,
            "operator_note": payload.operator_note,
        },
    )
    publish_state_refresh(session)
    return {
        "ok": True,
        "ticket_id": f"ESC-{esc.id}",
        "order_id": esc.order_id,
        "escalation_status": esc.status,
        "resolution_action": action,
        "order_status": order.status if order else None,
    }


@router.post("/dashboard/reset")
async def reset_dashboard(
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Clear all 5 tables and broadcast a fresh state snapshot."""
    _clear_all_tables(session)
    publish_state_refresh(session)
    return {"ok": True, "reset": True}
