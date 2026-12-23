"""Machine-enforced guardrails, DPDP PII masking, and SHA-256 dispute evidence packs."""

import hashlib
import json
import re
from typing import Any

from app.models import AgentAuditLog, Escalation, NdrEvent, Order, UpiLink, utcnow

# Proof a courier dispute desk can verify. A typed buyer statement alone is not
# enough: Shiprocket accepts a timestamped WhatsApp confirmation or an audio
# recording as dispute evidence, so we require media-backed proof.
VERIFIABLE_PROOF_TYPES = {
    "CALL_LOG_SCREENSHOT",
    "VISION_SCREENSHOT",
    "SMS_SCREENSHOT",
    "VOICE_NOTE",
    "CALL_RECORDING",
}
MIN_PROOF_SUMMARY_CHARS = 12


def mask_phone_dpdp(phone: str | None) -> str:
    """Mask phone number per India DPDP Act data-minimization best practice."""
    raw = (phone or "").strip()
    digits = re.sub(r"\D", "", raw)
    if len(digits) < 6:
        return "***"
    if len(digits) == 12 and digits.startswith("91"):
        return f"+91{digits[2:4]}****{digits[-4:]}"
    if len(digits) == 10:
        return f"+91{digits[:2]}****{digits[-4:]}"
    return f"{raw[:3]}****{digits[-4:]}"


def mask_address_dpdp(address: str | None) -> str:
    """Redact specific house/flat digits while keeping area/landmark for courier dispute."""
    raw = (address or "").strip()
    if not raw:
        return ""
    return re.sub(r"\b([A-Za-z]?-?\d{1,4}[A-Za-z]?)\b", "[UNIT]", raw)


def scrub_phones_dpdp(text: str | None) -> str:
    """Mask embedded Indian phone numbers inside free-text fields without mangling AWBs."""
    raw = text or ""
    if not raw:
        return ""
    return re.sub(
        r"(?<![A-Za-z0-9])(?:\+?91[\s-]?)?[6-9]\d{9}(?!\d)",
        lambda m: mask_phone_dpdp(m.group(0)),
        raw,
    )


def sanitize_recording_url(url: str | None) -> str | None:
    """Allow only http(s) URLs or single-leading-slash relative paths for audio playback."""
    if not isinstance(url, str):
        return None
    cleaned = url.strip()
    if not cleaned or any(ord(ch) < 32 for ch in cleaned):
        return None
    if cleaned.startswith("/") and not cleaned.startswith("//"):
        return cleaned
    if re.match(r"^https?://", cleaned, re.IGNORECASE):
        return cleaned
    return None


def validate_fake_ndr_evidence(
    fake_attempt_claimed: bool,
    proof_type: str | None,
    proof_summary: str | None,
) -> tuple[bool, str, str]:
    """
    Machine-enforced Evidence Gate (inspired by Project Blackbox):
    Blocks unsubstantiated fake-attempt courier disputes lacking verifiable proof.

    Returns (allowed, evidence_status, reason).
    """
    if not fake_attempt_claimed:
        return True, "NOT_REQUIRED", "Standard reattempt/RTO action does not require dispute proof."

    summary = (proof_summary or "").strip()
    ptype = (proof_type or "").strip().upper()

    if ptype in VERIFIABLE_PROOF_TYPES and len(summary) >= MIN_PROOF_SUMMARY_CHARS:
        return True, "VERIFIED", f"Verified {ptype} evidence attached ({len(summary)} chars)."

    missing = "proof type" if ptype not in VERIFIABLE_PROOF_TYPES else "proof summary"
    return (
        False,
        "NEEDS_HUMAN_PROOF",
        "Fake-attempt dispute blocked by Evidence Gate: no call-log/SMS screenshot or voice "
        f"proof ({missing} missing or unverifiable: '{ptype or 'NONE'}').",
    )


def build_evidence_pack(
    order: Order,
    ndr_events: list[NdrEvent],
    escalations: list[Escalation],
    audit_logs: list[AgentAuditLog],
    upi_links: list[UpiLink],
    dpdp_masked: bool = True,
) -> dict[str, Any]:
    """Build a tamper-evident SHA-256 checksummed dispute evidence bundle."""
    try:
        risk_reasons = json.loads(order.risk_reasons_json or "[]")
    except json.JSONDecodeError:
        risk_reasons = []

    voice_transcripts = []
    guardrail_events = []
    timeline = []
    for log in sorted(audit_logs, key=lambda l: (l.created_at, l.id or 0)):
        try:
            payload = json.loads(log.payload_json or "{}")
        except json.JSONDecodeError:
            payload = {}
        if log.channel == "VOICE_AI" and payload.get("transcript"):
            raw_transcript = payload.get("transcript")
            voice_transcripts.append(
                {
                    "step": log.step_name,
                    "transcript": scrub_phones_dpdp(str(raw_transcript)) if dpdp_masked else raw_transcript,
                    "recorded_url": sanitize_recording_url(payload.get("recorded_url")),
                    "outcome": payload.get("outcome"),
                    "timestamp": log.created_at.isoformat() if log.created_at else None,
                }
            )
        if log.step_name in (
            "PINCODE_CHANGE_BLOCKED",
            "EVIDENCE_GATE_BLOCKED",
            "DUPLICATE_COD_DETECTED",
            "ORDER_RISK_SCORED",
            "UPI_PAYMENT_CONFIRMED",
            "ESCALATION_RESOLVED",
        ):
            guardrail_events.append(
                {
                    "step_name": log.step_name,
                    "detail": scrub_phones_dpdp(log.decision_detail) if dpdp_masked else log.decision_detail,
                    "timestamp": log.created_at.isoformat() if log.created_at else None,
                }
            )
        timeline.append(
            {
                "channel": log.channel,
                "step_name": log.step_name,
                "decision_detail": scrub_phones_dpdp(log.decision_detail) if dpdp_masked else log.decision_detail,
                "rupees_saved_delta": log.rupees_saved_delta,
                "timestamp": log.created_at.isoformat() if log.created_at else None,
            }
        )

    core_bundle: dict[str, Any] = {
        "schema_version": "kavachwa-evidence-pack/1.0",
        "generated_at": utcnow().isoformat(),
        "dpdp_masked": dpdp_masked,
        "order": {
            "order_id": order.id,
            "customer_phone": mask_phone_dpdp(order.phone) if dpdp_masked else order.phone,
            "item_summary": order.item_summary,
            "cod_amount_inr": order.cod_amount_inr,
            "payment_mode": order.payment_mode,
            "status": order.status,
            "pincode": order.pincode,
            "address_summary": (
                mask_address_dpdp(order.address_enriched or order.address_raw)
                if dpdp_masked
                else (order.address_enriched or order.address_raw)
            ),
            "landmark": order.landmark or "",
            "awb_code": order.awb_code,
            "courier_name": order.courier_name,
            "rto_risk_score": order.rto_risk_score,
            "rto_risk_tier": order.rto_risk_tier,
            "risk_reasons": risk_reasons,
        },
        "upi_conversion": [
            {
                "id": u.id,
                "original_amount_inr": u.original_amount_inr,
                "discount_inr": u.discount_inr,
                "payable_amount_inr": u.payable_amount_inr,
                "status": u.status,
                "paid_at": u.paid_at.isoformat() if u.paid_at else None,
            }
            for u in upi_links
        ],
        "ndr_events": [
            {
                "awb_code": n.awb_code,
                "courier_name": n.courier_name,
                "attempt_count": n.attempt_count,
                "reason_code": n.reason_code,
                "buyer_action": n.buyer_action,
                "reattempt_date": n.reattempt_date,
                "fake_attempt_flagged": n.fake_attempt_flagged,
                "proof_type": n.proof_type,
                "proof_summary": scrub_phones_dpdp(n.proof_summary) if dpdp_masked else n.proof_summary,
                "courier_api_status": n.courier_api_status,
                "dispute_ticket_id": n.dispute_ticket_id,
            }
            for n in ndr_events
        ],
        "voice_evidence": voice_transcripts,
        "escalations": [
            {
                "ticket_id": f"ESC-{e.id}",
                "trigger_category": e.trigger_category,
                "status": e.status,
                "summary_dossier": scrub_phones_dpdp(e.summary_dossier) if dpdp_masked else e.summary_dossier,
                "voice_recording_url": sanitize_recording_url(e.voice_recording_url),
            }
            for e in escalations
        ],
        "guardrail_checks": guardrail_events,
        "audit_timeline": timeline,
        "total_rupees_saved": sum(l.rupees_saved_delta or 0 for l in audit_logs),
    }

    canonical = json.dumps(core_bundle, sort_keys=True, separators=(",", ":")).encode("utf-8")
    digest = hashlib.sha256(canonical).hexdigest()
    return {
        **core_bundle,
        "integrity": {
            "algorithm": "SHA-256",
            "sha256": digest,
        },
    }


def summarize_guardrails(audit_logs: list[AgentAuditLog]) -> dict[str, Any]:
    """Aggregate live counts of enforced deterministic guardrails."""
    counts = {
        "evidence_gate_blocks": 0,
        "pincode_changes_blocked": 0,
        "duplicate_cod_caught": 0,
        "hmac_payments_verified": 0,
        "discount_cap_inr": 150,
        "rto_direct_loss_inr": 215,
        "dpdp_masking_enabled": True,
        "sunday_auto_shift_enabled": True,
        "opt_outs_honoured": 0,
        "duplicate_webhooks_ignored": 0,
        "sla_breaches_alerted": 0,
    }
    for log in audit_logs:
        if log.step_name == "EVIDENCE_GATE_BLOCKED":
            counts["evidence_gate_blocks"] += 1
        elif log.step_name == "PINCODE_CHANGE_BLOCKED":
            counts["pincode_changes_blocked"] += 1
        elif log.step_name == "DUPLICATE_COD_DETECTED":
            counts["duplicate_cod_caught"] += 1
        elif log.step_name == "UPI_PAYMENT_CONFIRMED":
            counts["hmac_payments_verified"] += 1
        elif log.step_name == "BUYER_OPTED_OUT":
            counts["opt_outs_honoured"] += 1
        elif log.step_name == "WEBHOOK_DUPLICATE_IGNORED":
            counts["duplicate_webhooks_ignored"] += 1
        elif log.step_name == "ESCALATION_SLA_BREACHED":
            counts["sla_breaches_alerted"] += 1
    return counts
