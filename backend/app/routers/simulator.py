"""1-click simulators and scripted demo scenes.

Every simulator calls the same webhook and tool functions that Kipps calls in
production, so the demo exercises real code paths. Where a live run would have
the Kipps WhatsApp AI agent decide which tool to call, the simulator makes that
choice explicitly and labels it.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import re
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app import database
from app.config import settings
from app.database import get_session
from app.models import Escalation, Order, UpiLink
from app.routers import agent_tools as tools
from app.routers import webhooks as hooks
from app.routers.dashboard import clear_all_tables
from app.routers.helpers import publish_state_refresh, resolve_order
from app.services.broadcaster import broadcaster
from app.services.conversation import add_message
from app.services.escalation import resolve as resolve_escalation
from app.services.followups import advance_schedule, run_due_followups
from app.services.razorpay_client import create_upi_payment_link

router = APIRouter(prefix="/api/v1/dashboard/simulate", tags=["simulator"])

DEMO_PROFILES = [
    ("Aarav Verma", "Velocity Knit Sneakers (Size 9)", 1899, "Gomti Nagar Lucknow", "226010"),
    ("Priya Nair", "Handblock Kurta Set (3 pcs)", 2499, "Kankarbagh Patna", "800020"),
    ("Rohan Gupta", "Trail Runner Shoes", 1599, "Civil Lines Agra", "282002"),
    ("Sneha Rao", "Denim Jacket", 1999, "Vijay Nagar Indore", "452010"),
]


class BuyerMessagePayload(BaseModel):
    order_id: str | None = Field(default=None, max_length=64)
    message: str = Field(default="", max_length=600)


def _sign(raw_body: bytes) -> str:
    return hmac.new((settings.RAZORPAY_WEBHOOK_SECRET or "").encode(), raw_body, hashlib.sha256).hexdigest()


def _latest_order(session: Session, statuses: set[str] | None = None) -> Order | None:
    rows = session.exec(select(Order).order_by(Order.created_at.desc())).all()
    for row in rows:
        if statuses is None or row.status in statuses:
            return row
    return None


def _next_order_id(session: Session, prefix: str = "KW") -> str:
    count = len(session.exec(select(Order)).all())
    return f"{prefix}-{1042 + count}"


def _demo_phone(index: int) -> str:
    """Synthetic demo numbers; the first one can be overridden with an allowlisted test phone."""
    if index == 0:
        return settings.DEMO_BUYER_PHONE
    return f"+9198111{index:02d}{4200 + index:04d}"[:13]


async def create_demo_order(session: Session, index: int, order_id: str | None = None) -> dict[str, Any]:
    name, item, amount, address, pincode = DEMO_PROFILES[index % len(DEMO_PROFILES)]
    return await hooks.process_order_created(
        hooks.OrderCreatedPayload(
            order_id=order_id or _next_order_id(session), customer_name=name, phone=_demo_phone(index),
            item_summary=item, cod_amount_inr=amount, address_raw=address, pincode=pincode,
        ),
        session,
        force_no_holdout=True,
    )


async def mock_pay(session: Session, order_id: str) -> dict[str, Any]:
    """Settle the latest UPI link by sending a correctly signed payment_link.paid webhook."""
    order = session.get(Order, order_id)
    if order is None:
        return {"ok": False, "reason": "ORDER_NOT_FOUND"}
    link = session.exec(
        select(UpiLink).where(UpiLink.order_id == order_id).order_by(UpiLink.created_at.desc())
    ).first()
    if link is None:
        data = await create_upi_payment_link(order_id=order.id, customer_name=order.customer_name,
                                             phone=order.phone, cod_amount_inr=order.cod_amount_inr)
        link = UpiLink(id=data["id"], order_id=order.id, original_amount_inr=data["original_amount_inr"],
                       discount_inr=data["discount_inr"], payable_amount_inr=data["payable_amount_inr"],
                       short_url=data["short_url"])
        session.add(link)
        session.commit()
        session.refresh(link)
    body = {
        "event": "payment_link.paid",
        "payload": {
            "payment_link": {"entity": {"id": link.id, "status": "paid", "reference_id": order.id,
                                        "notes": {"order_id": order.id, "discount_inr": str(link.discount_inr)}}},
            "payment": {"entity": {"id": f"pay_mock_{order.id}", "method": "upi",
                                   "amount": link.payable_amount_inr * 100}},
        },
    }
    raw = json.dumps(body).encode()
    return await hooks.process_razorpay_webhook_bytes(raw, _sign(raw), session, event_id=f"evt_mock_{order.id}")


def _landmark_from(text: str) -> str:
    match = re.search(r"([A-Z][\w\s]{2,30}?)\s+ke\s+(?:paas|saamne|samne)", text) or re.search(
        r"(?:near|opp(?:osite)?)\s+([\w\s]{3,30})", text, re.IGNORECASE)
    if not match:
        return ""
    phrase = match.group(1).strip().rstrip(",.")
    return f"Near {phrase.title()}" if phrase else ""


async def simulated_ai_turn(
    session: Session,
    order: Order,
    message: str,
    *,
    voice_note: bool = False,
    address_override: str | None = None,
) -> dict[str, Any]:
    """What the Kipps WhatsApp AI agent would do with this reply, using the real tools."""
    if voice_note:
        add_message(session, order, direction="INBOUND", sender="BUYER", kind="voice_note", body=message,
                    meta={"duration_seconds": max(3, len(message) // 14), "transcribed_by": "Kipps voice notes STT"})
    routed = await tools.tool_route_reply(
        tools.RouteReplyPayload(order_id=order.id, message=message, record_message=not voice_note), session)
    intent = routed["intent"]
    session.refresh(order)
    action: dict[str, Any] = {"intent": intent, "route": routed["route"]}

    if intent == "ADDRESS_UPDATE" and order.status in tools.PRE_DISPATCH:
        landmark = _landmark_from(message) or "Near main gate"
        unit = re.search(r"(?:flat|house|h\.?no\.?)\s*([\w-]+)", message, re.IGNORECASE)
        address = address_override or order.address_raw
        if unit and not address_override:
            address = f"Flat {unit.group(1).upper()}, {order.address_raw}"
        action["tool"] = await tools.tool_enrich_address(
            tools.EnrichAddressPayload(order_id=order.id, address_enriched=address, landmark=landmark), session)
    elif intent == "CONFIRM" and order.status in tools.PRE_DISPATCH:
        confirmed = await tools.tool_confirm_order(tools.OrderRefPayload(order_id=order.id), session)
        action["tool"] = confirmed
        if confirmed.get("eligible_for_upi"):
            action["upi"] = await tools.tool_create_upi_link(tools.CreateUpiLinkPayload(order_id=order.id), session)
    elif intent == "PAY_UPI":
        action["tool"] = await tools.tool_create_upi_link(tools.CreateUpiLinkPayload(order_id=order.id), session)
    elif intent == "CANCEL":
        action["tool"] = await tools.tool_cancel_order(tools.OrderRefPayload(order_id=order.id, reason=message), session)
    elif intent == "FAKE_ATTEMPT":
        add_message(session, order, direction="OUTBOUND", sender="AI_AGENT", kind="text",
                    body=("Sorry about that. Please send a screenshot of your call log for today, "
                          "or a short voice note, so we can dispute this attempt with the courier."))
    elif intent == "RESCHEDULE" and order.status == "NDR_ACTIVE":
        action["tool"] = await tools.tool_submit_ndr_action(
            tools.SubmitNdrActionPayload(order_id=order.id, action="REATTEMPT"), session)
    publish_state_refresh(session)
    return {"ok": True, "order_id": order.id, **action, "routed": routed}


async def send_call_log_screenshot(session: Session, order: Order) -> dict[str, Any]:
    """Buyer sends a call-log screenshot; Vision AI's summary feeds the evidence gate."""
    add_message(session, order, direction="INBOUND", sender="BUYER", kind="image",
                body="Call log screenshot", meta={"file_name": "call_log_today.jpg", "media": "image/jpeg"})
    summary = ("Vision AI: call log shows 0 incoming calls between 10:00 and 18:00 IST on the "
               "attempt date; no courier or unknown numbers.")
    add_message(session, order, direction="OUTBOUND", sender="AI_AGENT", kind="text",
                body="Checked your screenshot: no call from the courier today. Filing the dispute now.",
                meta={"vision_summary": summary})
    return await tools.tool_submit_ndr_action(
        tools.SubmitNdrActionPayload(order_id=order.id, buyer_action="DISPUTE_FAKE_ATTEMPT",
                                     proof_type="CALL_LOG_SCREENSHOT", proof_summary=summary),
        session,
    )


def kipps_voice_payload(order: Order, caller_line: str) -> dict[str, Any]:
    """Post-call webhook body in the shape documented by Kipps Speech Settings."""
    base = settings.PUBLIC_BASE_URL.rstrip("/")
    first = (order.customer_name or "").split()[0]
    return {
        "contact": {"phone_number": order.phone, "first_name": first},
        "transcript": [
            {"role": "assistant", "content": f"Namaste {first} ji, KavachWA se bol rahi hoon. "
                                             f"Aapka ₹{order.cod_amount_inr:,} ka COD order confirm karna tha."},
            {"role": "user", "content": caller_line},
            {"role": "assistant", "content": "Dhanyavaad, maine update kar diya hai."},
        ],
        "recorded_url": f"{base}/api/v1/dashboard/demo-audio.wav",
        "user_data": {"order_id": order.id, "language": "hi-en"},
    }


# ---------------------------------------------------------------- single steps


@router.post("/high-risk-cod")
async def simulate_high_risk_cod(session: Session = Depends(get_session)) -> dict[str, Any]:
    """₹1,899 COD order to a high-RTO pincode with an incomplete address: 75/100 HIGH."""
    return await create_demo_order(session, 0)


@router.post("/silent-buyer")
async def simulate_silent_buyer(session: Session = Depends(get_session)) -> dict[str, Any]:
    """A HIGH-risk order whose buyer never replies, so the follow-ups fire."""
    return await create_demo_order(session, 1)


@router.post("/duplicate-cod")
async def simulate_duplicate_cod(session: Session = Depends(get_session)) -> dict[str, Any]:
    base = _latest_order(session)
    if base is None:
        await create_demo_order(session, 0)
        base = _latest_order(session)
    assert base is not None
    return await hooks.process_order_created(
        hooks.OrderCreatedPayload(order_id=_next_order_id(session, "KW-DUP"), customer_name=base.customer_name,
                                  phone=base.phone, item_summary=f"{base.item_summary} (repeat)",
                                  cod_amount_inr=base.cod_amount_inr, address_raw=base.address_raw,
                                  pincode=base.pincode),
        session,
        force_no_holdout=True,
    )


def _reply_target(session: Session, order_id: str | None) -> Order | None:
    """The order a buyer reply belongs to: explicit id, else the newest order awaiting the buyer."""
    if order_id:
        return resolve_order(session, order_id=order_id)
    return (_latest_order(session, {"HOLD_PENDING_VERIFY"})
            or _latest_order(session, {"NDR_ACTIVE"})
            or _latest_order(session))


@router.post("/buyer-reply")
async def simulate_buyer_reply(payload: BuyerMessagePayload | None = None,
                               session: Session = Depends(get_session)) -> dict[str, Any]:
    payload = payload or BuyerMessagePayload()
    order = _reply_target(session, payload.order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="No order to reply to")
    return await simulated_ai_turn(session, order, payload.message or "Haan, confirm hai")


@router.post("/buyer-voice-note")
async def simulate_buyer_voice_note(payload: BuyerMessagePayload | None = None,
                                    session: Session = Depends(get_session)) -> dict[str, Any]:
    payload = payload or BuyerMessagePayload()
    order = _reply_target(session, payload.order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="No order to reply to")
    text = payload.message or "Haan confirm hai, Flat 402 hai, Shiv Mandir ke paas."
    return await simulated_ai_turn(session, order, text, voice_note=True)


@router.post("/razorpay-paid")
async def simulate_razorpay_paid(session: Session = Depends(get_session)) -> dict[str, Any]:
    link = session.exec(select(UpiLink).where(UpiLink.status == "CREATED").order_by(UpiLink.created_at.desc())).first()
    if link is not None:
        return await mock_pay(session, link.order_id)
    order = _latest_order(session, set(tools.PRE_DISPATCH))
    if order is None:
        await create_demo_order(session, 0)
        order = _latest_order(session)
    assert order is not None
    return await mock_pay(session, order.id)


@router.post("/out-for-delivery")
async def simulate_out_for_delivery(session: Session = Depends(get_session)) -> dict[str, Any]:
    order = _latest_order(session, {"CONFIRMED_COD", "PREPAID_CONVERTED", "REATTEMPT_SCHEDULED"}) or _latest_order(session)
    if order is None:
        await create_demo_order(session, 0)
        order = _latest_order(session)
    assert order is not None
    return await hooks.process_out_for_delivery(hooks.ShipmentEventPayload(order_id=order.id), session)


@router.post("/fake-ndr")
async def simulate_fake_ndr(session: Session = Depends(get_session)) -> dict[str, Any]:
    """Courier marks attempt 2 CUSTOMER_NOT_AVAILABLE."""
    order = _latest_order(session, {"DISPATCHED", "REATTEMPT_SCHEDULED", "CONFIRMED_COD", "PREPAID_CONVERTED"}) \
        or _latest_order(session)
    if order is None:
        await create_demo_order(session, 0)
        order = _latest_order(session)
    assert order is not None
    return await hooks.process_courier_ndr(
        hooks.CourierNdrPayload(order_id=order.id, awb=order.awb_code, courier_name=order.courier_name or "Delhivery Surface",
                                attempt_count=2, reason_code="CUSTOMER_NOT_AVAILABLE"),
        session,
    )


@router.post("/nobody-came")
async def simulate_nobody_came(session: Session = Depends(get_session)) -> dict[str, Any]:
    """Buyer taps Nobody Came, then sends a call-log screenshot."""
    order = _latest_order(session, {"NDR_ACTIVE"})
    if order is None:
        raise HTTPException(status_code=409, detail="No order with an active NDR")
    await simulated_ai_turn(session, order, "Nobody came. Koi nahi aaya, call bhi nahi kiya.")
    session.refresh(order)
    return await send_call_log_screenshot(session, order)


@router.post("/voice-complete")
async def simulate_voice_complete(session: Session = Depends(get_session)) -> dict[str, Any]:
    order = _latest_order(session, {"HOLD_PENDING_VERIFY", "NDR_ACTIVE"}) or _latest_order(session)
    if order is None:
        await create_demo_order(session, 1)
        order = _latest_order(session)
    assert order is not None
    line = "Haan ji, order chahiye. Kal ghar pe rahungi, Hanuman Mandir ke paas."
    return await hooks.process_voice_complete(kipps_voice_payload(order, line), session)


@router.post("/delivered")
async def simulate_delivered(session: Session = Depends(get_session)) -> dict[str, Any]:
    order = _latest_order(session, {"DISPATCHED", "REATTEMPT_SCHEDULED", "PREPAID_CONVERTED", "CONFIRMED_COD"})
    if order is None:
        raise HTTPException(status_code=409, detail="No order ready for delivery")
    return await hooks.process_delivered(hooks.ShipmentEventPayload(order_id=order.id), session)


@router.post("/opt-out")
async def simulate_opt_out(session: Session = Depends(get_session)) -> dict[str, Any]:
    order = _latest_order(session, {"HOLD_PENDING_VERIFY"}) or _latest_order(session)
    if order is None:
        await create_demo_order(session, 2)
        order = _latest_order(session)
    assert order is not None
    return await simulated_ai_turn(session, order, "STOP")


@router.post("/evidence-gate-block")
async def simulate_evidence_gate_block(session: Session = Depends(get_session)) -> dict[str, Any]:
    """A fake-attempt claim with no screenshot or voice proof is blocked and escalated."""
    order = _latest_order(session, {"NDR_ACTIVE"})
    if order is None:
        order = _latest_order(session)
        if order is None:
            await create_demo_order(session, 3)
            order = _latest_order(session)
        assert order is not None
        await hooks.process_courier_ndr(hooks.CourierNdrPayload(order_id=order.id, attempt_count=1), session)
    return await tools.tool_submit_ndr_action(
        tools.SubmitNdrActionPayload(order_id=order.id, buyer_action="DISPUTE_FAKE_ATTEMPT", proof_type="NONE",
                                     proof_summary="trust me"),
        session,
    )


@router.post("/pincode-change")
async def simulate_pincode_change(session: Session = Depends(get_session)) -> dict[str, Any]:
    order = _latest_order(session, set(tools.POST_DISPATCH))
    if order is None:
        raise HTTPException(status_code=409, detail="No dispatched order")
    return await tools.tool_enrich_address(
        tools.EnrichAddressPayload(order_id=order.id, address_enriched="Office, Connaught Place, New Delhi",
                                   landmark="Near Rajiv Chowk", new_pincode="110001"),
        session,
    )


# ---------------------------------------------------------------- scripted scenes


async def _pause(seconds: float, pace: float) -> None:
    await asyncio.sleep(max(0.0, seconds * pace))


async def scene_cod_shield(pace: float) -> None:
    with Session(database.engine) as s:
        await create_demo_order(s, 0, "KW-DEMO-1042")
    await _pause(2.2, pace)
    with Session(database.engine) as s:
        order = s.get(Order, "KW-DEMO-1042")
        await simulated_ai_turn(
            s, order,
            "Haan confirm hai, par landmark add kar do. Flat 402, B Block, Vibhuti Khand, Shiv Mandir ke paas.",
            voice_note=True,
            address_override="Flat 402, B Block, Vibhuti Khand, Gomti Nagar, Lucknow",
        )
    await _pause(2.2, pace)
    with Session(database.engine) as s:
        await simulated_ai_turn(s, s.get(Order, "KW-DEMO-1042"), "Haan, bilkul sahi hai")
    await _pause(2.4, pace)
    with Session(database.engine) as s:
        await mock_pay(s, "KW-DEMO-1042")


async def scene_silent_buyer(pace: float) -> None:
    with Session(database.engine) as s:
        await create_demo_order(s, 1, "KW-DEMO-1043")
    await _pause(2.4, pace)
    with Session(database.engine) as s:
        advance_schedule(s, settings.FOLLOWUP_REMINDER_SECONDS)
    await run_due_followups()
    await _pause(2.6, pace)
    with Session(database.engine) as s:
        advance_schedule(s, settings.FOLLOWUP_VOICE_SECONDS - settings.FOLLOWUP_REMINDER_SECONDS)
    await run_due_followups()
    await _pause(2.8, pace)
    with Session(database.engine) as s:
        order = s.get(Order, "KW-DEMO-1043")
        await hooks.process_voice_complete(
            kipps_voice_payload(order, "Haan ji, order chahiye. Kal ghar pe rahungi, Hanuman Mandir ke paas."), s)


async def scene_ndr_rescue(pace: float) -> None:
    with Session(database.engine) as s:
        await hooks.process_out_for_delivery(hooks.ShipmentEventPayload(order_id="KW-DEMO-1043"), s)
    await _pause(2.2, pace)
    with Session(database.engine) as s:
        order = s.get(Order, "KW-DEMO-1043")
        await hooks.process_courier_ndr(
            hooks.CourierNdrPayload(order_id=order.id, awb=order.awb_code, courier_name=order.courier_name or "Delhivery Surface",
                                    attempt_count=2, reason_code="CUSTOMER_NOT_AVAILABLE"), s)
    await _pause(2.4, pace)
    with Session(database.engine) as s:
        await simulated_ai_turn(s, s.get(Order, "KW-DEMO-1043"), "Nobody came. Koi nahi aaya, call bhi nahi kiya.")
    await _pause(2.4, pace)
    with Session(database.engine) as s:
        await send_call_log_screenshot(s, s.get(Order, "KW-DEMO-1043"))


async def scene_resolve_deliver(pace: float) -> None:
    with Session(database.engine) as s:
        esc = s.exec(select(Escalation).where(Escalation.order_id == "KW-DEMO-1043", Escalation.status == "OPEN")).first()
        if esc is not None:
            resolve_escalation(s, esc, action="APPROVED_DISPUTE",
                               note="Call-log proof verified; dispute approved with the courier desk.")
            publish_state_refresh(s)
    await _pause(2.4, pace)
    with Session(database.engine) as s:
        await hooks.process_delivered(hooks.ShipmentEventPayload(order_id="KW-DEMO-1043"), s)
    await _pause(1.8, pace)
    with Session(database.engine) as s:
        await hooks.process_out_for_delivery(hooks.ShipmentEventPayload(order_id="KW-DEMO-1042"), s)
        await hooks.process_delivered(hooks.ShipmentEventPayload(order_id="KW-DEMO-1042"), s)
    await _pause(2.0, pace)
    with Session(database.engine) as s:
        advance_schedule(s, settings.FOLLOWUP_FEEDBACK_SECONDS)
    await run_due_followups()


async def scene_guardrails(pace: float) -> None:
    with Session(database.engine) as s:
        await create_demo_order(s, 2, "KW-DEMO-1044")
        dup = await hooks.process_order_created(
            hooks.OrderCreatedPayload(order_id="KW-DEMO-1045", customer_name="Rohan Gupta", phone=_demo_phone(2),
                                      item_summary="Trail Runner Shoes (repeat)", cod_amount_inr=1599,
                                      address_raw="Civil Lines Agra", pincode="282002"),
            s,
            force_no_holdout=True,
        )
        _ = dup
    await _pause(2.0, pace)
    with Session(database.engine) as s:
        await simulated_ai_turn(s, s.get(Order, "KW-DEMO-1045"), "STOP")
    await _pause(2.0, pace)
    with Session(database.engine) as s:
        await create_demo_order(s, 3, "KW-DEMO-1046")
        await tools.tool_confirm_order(tools.OrderRefPayload(order_id="KW-DEMO-1046"), s)
        await hooks.process_out_for_delivery(hooks.ShipmentEventPayload(order_id="KW-DEMO-1046"), s)
        await hooks.process_courier_ndr(hooks.CourierNdrPayload(order_id="KW-DEMO-1046", attempt_count=1,
                                                                reason_code="ADDRESS_INCOMPLETE"), s)
    await _pause(2.0, pace)
    with Session(database.engine) as s:
        await tools.tool_submit_ndr_action(
            tools.SubmitNdrActionPayload(order_id="KW-DEMO-1046", buyer_action="DISPUTE_FAKE_ATTEMPT",
                                         proof_type="NONE", proof_summary="trust me"), s)


SCENES = {
    "cod-shield": scene_cod_shield,
    "silent-buyer": scene_silent_buyer,
    "ndr-rescue": scene_ndr_rescue,
    "resolve-deliver": scene_resolve_deliver,
    "guardrails": scene_guardrails,
}

# The order each scene is about, so the dashboard can follow the story live.
SCENE_FOCUS = {
    "cod-shield": "KW-DEMO-1042",
    "silent-buyer": "KW-DEMO-1043",
    "ndr-rescue": "KW-DEMO-1043",
    "resolve-deliver": "KW-DEMO-1043",
    "guardrails": "KW-DEMO-1046",
}


async def run_scenes(names: list[str], reset: bool, pace: float) -> None:
    if reset:
        with Session(database.engine) as s:
            clear_all_tables(s)
            publish_state_refresh(s)
    total = len(names)
    for index, name in enumerate(names, start=1):
        marker = {"scene": name, "index": index, "total": total, "order_id": SCENE_FOCUS.get(name)}
        broadcaster.publish({"type": "scene_start", **marker})
        await SCENES[name](pace)
        broadcaster.publish({"type": "scene_complete", **marker})
        await _pause(1.2, pace)
    with Session(database.engine) as s:
        from app.routers.helpers import build_dashboard_state

        broadcaster.publish({"type": "full_demo_complete", "scenes": names, "state": build_dashboard_state(s)})


@router.post("/scene/{name}")
async def simulate_scene(name: str, background_tasks: BackgroundTasks,
                         pace: float = Query(default=1.0, ge=0.0, le=10.0),
                         reset: bool = Query(default=False)) -> dict[str, Any]:
    if name not in SCENES:
        raise HTTPException(status_code=404, detail=f"Unknown scene. Choose one of {sorted(SCENES)}")
    background_tasks.add_task(run_scenes, [name], reset, pace)
    return {"ok": True, "started": name, "pace": pace}


@router.post("/full-demo")
async def simulate_full_demo(background_tasks: BackgroundTasks, reset: bool = Query(default=True),
                             pace: float = Query(default=1.0, ge=0.0, le=10.0),
                             include_guardrails: bool = Query(default=True)) -> dict[str, Any]:
    names = ["cod-shield", "silent-buyer", "ndr-rescue", "resolve-deliver"]
    if include_guardrails:
        names.append("guardrails")
    background_tasks.add_task(run_scenes, names, reset, pace)
    return {"ok": True, "started": True, "reset": reset, "scenes": names, "pace": pace}


@router.post("/full-demo/sync")
async def simulate_full_demo_sync(reset: bool = Query(default=True)) -> dict[str, Any]:
    """Run every scene inline with no pauses (used by tests and smoke checks)."""
    names = list(SCENES)
    await run_scenes(names, reset, 0.0)
    with Session(database.engine) as s:
        from app.services.compliance import compute_compliance

        return {"ok": True, "scenes": names, "compliance": compute_compliance(s)}
