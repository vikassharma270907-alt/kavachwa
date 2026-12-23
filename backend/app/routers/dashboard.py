"""Control Tower API: state, SSE stream, Kipps status, compliance, follow-ups, evidence, HITL."""

from __future__ import annotations

import asyncio
import hmac
import io
import json
import math
from pathlib import Path
import struct
from typing import Any
import wave

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlmodel import Session, delete, select

from app import database
from app.config import is_placeholder, settings
from app.database import get_session
from app.models import (
    AgentAuditLog,
    ConversationMessage,
    CrmSyncEvent,
    Escalation,
    FollowUp,
    MerchantSettings,
    NdrEvent,
    Order,
    StageTransition,
    UpiLink,
    WebhookReceipt,
    utcnow,
)
from app.routers.helpers import build_dashboard_state, publish_state_refresh
from app.services import escalation as escalation_service
from app.services import kipps_client
from app.services.broadcaster import broadcaster
from app.services.compliance import compute_compliance
from app.services.experiment import (
    compute_courier_scorecard,
    compute_holdout_report,
    get_merchant_settings,
)
from app.services.followups import advance_schedule, run_due_followups
from app.services.guardrails import build_evidence_pack, mask_phone_dpdp, summarize_guardrails


def _require_admin_if_configured(request: Request) -> None:
    token = settings.KAVACH_ADMIN_TOKEN.strip()
    if not token:
        return
    supplied = request.headers.get("x-admin-token", "")
    if not hmac.compare_digest(supplied.encode(), token.encode()):
        raise HTTPException(status_code=401, detail="Admin token required")

router = APIRouter(prefix="/api/v1", tags=["dashboard"])

DEMO_CALL_WAV = Path(__file__).resolve().parents[1] / "static" / "demo_call.wav"


class ResolveEscalationPayload(BaseModel):
    resolution_action: str = Field(default="APPROVED_DISPUTE", max_length=40)
    operator_note: str = Field(default="Verified dossier and approved courier dispute.", max_length=500)


class MerchantSettingsUpdate(BaseModel):
    merchant_id: str = Field(default="default", min_length=1, max_length=64)
    upi_discount_inr: int = Field(default=75, ge=0, le=150)
    hold_window_minutes: int = Field(default=90, ge=1, le=10_080)
    sla_p1_minutes: int = Field(default=30, ge=1, le=10_080)
    sla_p2_minutes: int = Field(default=120, ge=1, le=10_080)
    sla_p3_minutes: int = Field(default=240, ge=1, le=10_080)
    holdout_pct: float = Field(default=10.0, ge=0.0, le=50.0)


def _build_demo_wav_bytes() -> bytes:
    """Fallback 2-second chime used when no recorded demo call clip is bundled."""
    sample_rate = 16000
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        frames = bytearray()
        for i in range(sample_rate * 2):
            t = i / sample_rate
            freq = 440.0 if t < 1.0 else 523.25
            envelope = math.sin(math.pi * (t % 1.0)) * 0.25
            frames.extend(struct.pack("<h", int(32767 * envelope * math.sin(2.0 * math.pi * freq * t))))
        wav_file.writeframes(bytes(frames))
    return buf.getvalue()


_DEMO_WAV_BYTES = _build_demo_wav_bytes()


def clear_all_tables(session: Session) -> None:
    for model in (WebhookReceipt, CrmSyncEvent, ConversationMessage, FollowUp, StageTransition,
                  AgentAuditLog, Escalation, NdrEvent, UpiLink, Order):
        session.exec(delete(model))
    session.commit()


@router.get("/health")
async def health_check() -> dict[str, Any]:
    return {
        "ok": True,
        "service": "kavachwa-backend",
        "mock_razorpay": settings.RAZORPAY_MOCK_MODE,
        "mock_courier": settings.MOCK_COURIER_MODE,
        "kipps_crm_mode": (settings.KIPPS_CRM_MODE or "mock").lower(),
        "followup_scheduler": settings.FOLLOWUP_SCHEDULER_ENABLED,
    }


@router.get("/dashboard/demo-audio.wav")
async def get_demo_audio() -> Response:
    """Playable clip for demo Voice AI calls (a bundled recording when present)."""
    if DEMO_CALL_WAV.exists():
        return FileResponse(DEMO_CALL_WAV, media_type="audio/wav")
    return Response(content=_DEMO_WAV_BYTES, media_type="audio/wav")


@router.get("/dashboard/state")
async def get_dashboard_state(session: Session = Depends(get_session)) -> dict[str, Any]:
    return build_dashboard_state(session)


@router.get("/dashboard/stream")
async def stream_dashboard_events() -> StreamingResponse:
    """Server-Sent Events stream pushing real-time updates to the Control Tower."""

    async def event_generator():
        queue = broadcaster.subscribe()
        try:
            with Session(database.engine) as session:
                initial = json.dumps({"type": "state_refresh", "state": build_dashboard_state(session)}, default=str)
            yield f"event: update\ndata: {initial}\n\n"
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
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


@router.get("/dashboard/compliance")
async def get_compliance(session: Session = Depends(get_session)) -> dict[str, Any]:
    """Live evidence for each 'Every submission must show' requirement."""
    return {"ok": True, **compute_compliance(session)}


@router.get("/dashboard/kipps-status")
async def get_kipps_status(request: Request, check: bool = Query(default=False)) -> dict[str, Any]:
    """Which Kipps pieces are configured. `check=true` runs the zero-credit credential test."""
    if check:
        _require_admin_if_configured(request)
    workflows = {
        "cod_verify": settings.KIPPS_WORKFLOW_COD_VERIFY_URL,
        "ndr_rescue": settings.KIPPS_WORKFLOW_NDR_RESCUE_URL,
        "upi_confirmed": settings.KIPPS_WORKFLOW_UPI_CONFIRMED_URL,
        "followup": settings.KIPPS_WORKFLOW_FOLLOWUP_URL,
        "voice_fallback": settings.KIPPS_WORKFLOW_VOICE_FALLBACK_URL,
        "ops_alert": settings.KIPPS_WORKFLOW_OPS_ALERT_URL,
    }
    allowlist = [p for p in (settings.KIPPS_SEND_ALLOWLIST or "").split(",") if p.strip()]
    result: dict[str, Any] = {
        "ok": True,
        "api_key_configured": kipps_client.api_key_configured(),
        "crm_mode": (settings.KIPPS_CRM_MODE or "mock").lower(),
        "workflows_configured": {k: not is_placeholder(v) for k, v in workflows.items()},
        "send_allowlist_size": len(allowlist),
        "tool_secret_required": not is_placeholder(settings.KIPPS_TOOL_SHARED_SECRET),
    }
    if check:
        result["credential_test"] = await kipps_client.verify_credentials()
    return result


@router.get("/dashboard/followups")
async def list_followups(session: Session = Depends(get_session)) -> dict[str, Any]:
    rows = session.exec(select(FollowUp).order_by(FollowUp.due_at)).all()
    payload = []
    for r in rows:
        item = r.model_dump(mode="json")
        if item.get("phone"):
            item["phone"] = mask_phone_dpdp(str(item["phone"]))
        payload.append(item)
    return {"ok": True, "followups": payload}


@router.post("/dashboard/followups/run-due")
async def run_followups_now() -> dict[str, Any]:
    """Run every follow-up that is due now (the background loop does this every few seconds)."""
    return {"ok": True, "executed": await run_due_followups()}


@router.post("/dashboard/followups/advance")
async def advance_followups(seconds: int = Query(default=30, ge=1, le=86_400),
                            session: Session = Depends(get_session)) -> dict[str, Any]:
    """Demo time control: pull scheduled follow-ups forward, then run whatever is due."""
    moved = advance_schedule(session, seconds)
    executed = await run_due_followups()
    return {"ok": True, "moved": moved, "executed": executed}


@router.get("/dashboard/guardrails")
async def get_guardrails_telemetry(session: Session = Depends(get_session)) -> dict[str, Any]:
    logs = session.exec(select(AgentAuditLog)).all()
    return {"ok": True, "guardrails": summarize_guardrails(list(logs))}


@router.get("/dashboard/holdout")
async def get_holdout_report(
    merchant_id: str = Query(default="default"),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Holdout experiment comparison between control and treatment orders."""
    return compute_holdout_report(session, merchant_id=merchant_id)


@router.get("/dashboard/couriers")
async def get_courier_scorecard(session: Session = Depends(get_session)) -> dict[str, Any]:
    """Per-courier verified fake-NDR rate scorecard."""
    return compute_courier_scorecard(session)


@router.get("/dashboard/settings")
async def read_merchant_settings(
    merchant_id: str = Query(default="default"),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Return persisted merchant settings (or defaults if not yet saved)."""
    row = get_merchant_settings(session, merchant_id=merchant_id)
    return row.model_dump(mode="json")


@router.put("/dashboard/settings")
async def update_merchant_settings(
    payload: MerchantSettingsUpdate,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Validate and persist merchant settings (protected by X-Admin-Token when configured)."""
    row = session.get(MerchantSettings, payload.merchant_id)
    if row is None:
        row = MerchantSettings(merchant_id=payload.merchant_id)
    row.upi_discount_inr = payload.upi_discount_inr
    row.hold_window_minutes = payload.hold_window_minutes
    row.sla_p1_minutes = payload.sla_p1_minutes
    row.sla_p2_minutes = payload.sla_p2_minutes
    row.sla_p3_minutes = payload.sla_p3_minutes
    row.holdout_pct = payload.holdout_pct
    row.updated_at = utcnow()
    session.add(row)
    session.commit()
    session.refresh(row)
    publish_state_refresh(session)
    return row.model_dump(mode="json")


@router.get("/dashboard/evidence-pack/{order_id}")
async def get_evidence_pack(order_id: str, request: Request, masked: bool = Query(default=True),
                            session: Session = Depends(get_session)) -> dict[str, Any]:
    """SHA-256 checksummed, DPDP-masked courier dispute evidence bundle."""
    if not masked:
        _require_admin_if_configured(request)
    order = session.get(Order, order_id)
    if order is None:
        return {"ok": False, "reason": "ORDER_NOT_FOUND"}
    pack = build_evidence_pack(
        order=order,
        ndr_events=list(session.exec(select(NdrEvent).where(NdrEvent.order_id == order_id)).all()),
        escalations=list(session.exec(select(Escalation).where(Escalation.order_id == order_id)).all()),
        audit_logs=list(session.exec(select(AgentAuditLog).where(AgentAuditLog.order_id == order_id)).all()),
        upi_links=list(session.exec(select(UpiLink).where(UpiLink.order_id == order_id)).all()),
        dpdp_masked=masked,
    )
    return {"ok": True, "evidence_pack": pack}


@router.post("/dashboard/escalations/{escalation_id}/resolve")
async def resolve_escalation(escalation_id: int, payload: ResolveEscalationPayload,
                             session: Session = Depends(get_session)) -> dict[str, Any]:
    """Human-in-the-loop resolution that closes an open escalation."""
    esc = session.get(Escalation, escalation_id)
    if esc is None:
        return {"ok": False, "reason": "ESCALATION_NOT_FOUND"}
    if esc.status != "OPEN":
        return {"ok": False, "reason": "ALREADY_RESOLVED", "ticket_id": f"ESC-{esc.id}"}
    order = escalation_service.resolve(session, esc, action=payload.resolution_action, note=payload.operator_note)
    publish_state_refresh(session)
    return {
        "ok": True,
        "ticket_id": f"ESC-{esc.id}",
        "order_id": esc.order_id,
        "escalation_status": esc.status,
        "resolution_action": esc.resolution_action,
        "order_status": order.status if order else None,
    }


@router.post("/dashboard/reset")
async def reset_dashboard(session: Session = Depends(get_session)) -> dict[str, Any]:
    clear_all_tables(session)
    publish_state_refresh(session)
    return {"ok": True, "reset": True}
