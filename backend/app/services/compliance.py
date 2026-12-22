"""Live evidence for the hackathon's "Every submission must show" checklist."""

from __future__ import annotations

import json
from typing import Any

from sqlmodel import Session, select

from app.config import settings
from app.models import AgentAuditLog, CrmSyncEvent, FollowUp, StageTransition

# Actions taken by the Kipps WhatsApp/Voice AI agents through KavachWA tools.
# Deterministic steps (risk scoring, reply routing) are deliberately excluded.
AI_ACTION_STEPS = {
    "ADDRESS_ENRICHED": "collect",
    "UPI_LINK_CREATED": "quote",
    "UPI_PAYMENT_CONFIRMED": "collect",
    "FAKE_NDR_DISPUTED": "collect",
    "NDR_REATTEMPT_SCHEDULED": "book",
    "VOICE_CALL_COMPLETED": "qualify",
}


def compute_compliance(session: Session) -> dict[str, Any]:
    crm_events = session.exec(select(CrmSyncEvent).order_by(CrmSyncEvent.id.desc())).all()
    logs = session.exec(select(AgentAuditLog)).all()
    sent_followups = session.exec(select(FollowUp).where(FollowUp.status == "SENT")).all()
    transitions = session.exec(select(StageTransition).order_by(StageTransition.id.desc())).all()

    contact_events = [
        e for e in crm_events
        if e.status in ("RECORDED", "SYNCED", "PENDING")
        and json.loads(e.tags_json or "[]")
        and json.loads(e.custom_fields_json or "{}")
    ]
    synced_live = sum(1 for e in crm_events if e.status == "SYNCED")
    ai_actions = [log for log in logs if log.step_name in AI_ACTION_STEPS]
    ai_kinds = sorted({AI_ACTION_STEPS[log.step_name] for log in ai_actions})
    followup_kinds = sorted({f.kind for f in sent_followups})
    voice = [f for f in sent_followups if f.kind in ("VOICE_FALLBACK", "NDR_VOICE_FALLBACK")]
    voice_calls = [log for log in logs if log.step_name == "VOICE_CALL_COMPLETED"]

    latest = contact_events[0] if contact_events else None
    items = [
        {
            "key": "contact_upserted",
            "label": "Contact created or updated in Kipps with tags or custom fields",
            "met": bool(contact_events),
            "evidence": (
                f"{len(contact_events)} contact upserts ({synced_live} synced live, mode "
                f"{(settings.KIPPS_CRM_MODE or 'mock').lower()}); latest stage "
                f"{latest.stage if latest else '-'}"
            ),
        },
        {
            "key": "ai_action",
            "label": "At least 1 AI action: qualify, book, quote or collect",
            "met": bool(ai_actions),
            "evidence": f"{len(ai_actions)} AI actions ({', '.join(ai_kinds) or 'none yet'})",
        },
        {
            "key": "followups",
            "label": "At least 2 automated follow-ups, time- or event-based",
            "met": len(sent_followups) >= 2,
            "evidence": f"{len(sent_followups)} sent ({', '.join(followup_kinds) or 'none yet'})",
        },
        {
            "key": "stage_change",
            "label": "A stage change on the contact",
            "met": bool(transitions),
            "evidence": (
                f"{len(transitions)} stage changes; latest "
                f"{transitions[0].from_stage} → {transitions[0].to_stage}" if transitions else "none yet"
            ),
        },
        {
            "key": "voice_fallback",
            "label": "Bonus: voice fallback when there is no WhatsApp reply",
            "met": bool(voice) or bool(voice_calls),
            "evidence": f"{len(voice)} voice fallback calls placed, {len(voice_calls)} completed",
        },
    ]
    return {"met": sum(1 for i in items if i["met"]), "total": len(items), "items": items}
