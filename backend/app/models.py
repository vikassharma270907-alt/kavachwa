"""SQLModel database tables (Blueprint Section 6.3 plus CRM, follow-up and conversation tables)."""

from datetime import datetime, timezone
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    """Return timezone-aware UTC timestamp compatible with SQLModel UTCDateTime."""
    return datetime.now(timezone.utc)


class Order(SQLModel, table=True):
    """COD and prepaid-converted order lifecycle record."""

    __tablename__ = "orders"

    id: str = Field(primary_key=True)
    customer_name: str
    phone: str = Field(index=True)
    item_summary: str
    cod_amount_inr: int
    address_raw: str
    address_enriched: str = ""
    landmark: str = ""
    pincode: str = Field(index=True)
    payment_mode: str = "COD"  # 'COD' | 'PREPAID_CONVERTED'
    status: str = Field(
        default="HOLD_PENDING_VERIFY", index=True
    )  # HOLD_PENDING_VERIFY | CONFIRMED_COD | PREPAID_CONVERTED | CANCELLED_PRE_DISPATCH | DISPATCHED | NDR_ACTIVE | REATTEMPT_SCHEDULED | ESCALATED_HUMAN | DELIVERED | RTO_CONFIRMED
    rto_risk_score: int = 0
    rto_risk_tier: str = "LOW"  # LOW | MEDIUM | HIGH
    risk_reasons_json: str = "[]"
    awb_code: str | None = None
    courier_name: str | None = None
    shiprocket_order_id: str | None = None
    shiprocket_shipment_id: str | None = None
    crm_stage: str = "new_order"
    opted_out: bool = False
    preferred_language: str = "en"  # en | hi | hinglish | ta | te
    in_holdout: bool = False
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class UpiLink(SQLModel, table=True):
    """Razorpay UPI payment link generated to convert COD to prepaid."""

    __tablename__ = "upi_links"

    id: str = Field(primary_key=True)
    order_id: str = Field(foreign_key="orders.id", index=True)
    original_amount_inr: int
    discount_inr: int
    payable_amount_inr: int
    short_url: str
    status: str = "CREATED"  # CREATED | PAID | EXPIRED | CANCELLED
    razorpay_payment_id: str | None = None
    created_at: datetime = Field(default_factory=utcnow)
    paid_at: datetime | None = None


class NdrEvent(SQLModel, table=True):
    """Courier Non-Delivery Report event and buyer rescue / dispute action."""

    __tablename__ = "ndr_events"

    id: int | None = Field(default=None, primary_key=True)
    order_id: str = Field(foreign_key="orders.id", index=True)
    awb_code: str = Field(index=True)
    courier_name: str
    attempt_count: int = 1
    reason_code: str
    buyer_action: str | None = None
    reattempt_date: str | None = None
    fake_attempt_flagged: bool = False
    proof_type: str | None = None
    proof_summary: str | None = None
    courier_api_status: str | None = None
    dispute_ticket_id: str | None = None
    created_at: datetime = Field(default_factory=utcnow)


class Escalation(SQLModel, table=True):
    """Human ops escalation dossier linked to Kipps Inbox & voice recording."""

    __tablename__ = "escalations"

    id: int | None = Field(default=None, primary_key=True)
    order_id: str = Field(foreign_key="orders.id", index=True)
    phone: str
    trigger_category: str
    summary_dossier: str
    voice_recording_url: str | None = None
    status: str = "OPEN"  # OPEN | RESOLVED
    priority: str = "P2"  # P1 | P2 | P3
    sla_due_at: datetime | None = None
    sla_breached: bool = False
    handoff_brief_json: str = "{}"
    resolution_action: str | None = None
    resolved_at: datetime | None = None
    created_at: datetime = Field(default_factory=utcnow)


class AgentAuditLog(SQLModel, table=True):
    """Append-only omnichannel audit log with rupee savings attribution."""

    __tablename__ = "agent_audit_logs"

    id: int | None = Field(default=None, primary_key=True)
    order_id: str | None = Field(default=None, index=True)
    phone: str | None = Field(default=None, index=True)
    channel: str  # SYSTEM | WHATSAPP_FLOW | WHATSAPP_AI | VISION_AI | VOICE_AI | RAZORPAY | COURIER | KIPPS_CRM | FOLLOW_UP
    step_name: str
    decision_detail: str
    payload_json: str = "{}"
    rupees_saved_delta: int = 0
    created_at: datetime = Field(default_factory=utcnow)


class StageTransition(SQLModel, table=True):
    """Every contact stage change, mirrored to the Kipps contact as a custom field + tag."""

    __tablename__ = "stage_transitions"

    id: int | None = Field(default=None, primary_key=True)
    order_id: str = Field(index=True)
    from_stage: str
    to_stage: str
    trigger: str
    created_at: datetime = Field(default_factory=utcnow)


class FollowUp(SQLModel, table=True):
    """Time- or event-based automated follow-up owned by the KavachWA scheduler."""

    __tablename__ = "followups"

    id: int | None = Field(default=None, primary_key=True)
    order_id: str = Field(index=True)
    phone: str
    kind: str  # COD_REMINDER | VOICE_FALLBACK | HOLD_EXPIRY | NDR_NUDGE | FEEDBACK_REQUEST | ESCALATION_SLA
    channel: str  # WHATSAPP_TEMPLATE | VOICE_CALL | OPS_ALERT | SYSTEM
    due_at: datetime = Field(index=True)
    status: str = Field(default="SCHEDULED", index=True)  # SCHEDULED | SENT | CANCELLED | SKIPPED
    attempt: int = 1
    reason: str = ""
    detail: str = ""
    created_at: datetime = Field(default_factory=utcnow)
    completed_at: datetime | None = None


class ConversationMessage(SQLModel, table=True):
    """WhatsApp / voice conversation timeline rendered in the buyer phone mock-up."""

    __tablename__ = "conversation_messages"

    id: int | None = Field(default=None, primary_key=True)
    order_id: str = Field(index=True)
    phone: str
    direction: str  # OUTBOUND | INBOUND | SYSTEM
    sender: str  # TEMPLATE | AI_AGENT | BUYER | VOICE_AI | HUMAN_AGENT | SYSTEM
    kind: str  # template | text | buttons | voice_note | image | payment_link | call | handoff
    body: str
    meta_json: str = "{}"
    created_at: datetime = Field(default_factory=utcnow)


class CrmSyncEvent(SQLModel, table=True):
    """Outbox of Kipps Contacts upserts (custom fields, tags, stage, assignee)."""

    __tablename__ = "crm_sync_events"

    id: int | None = Field(default=None, primary_key=True)
    order_id: str = Field(index=True)
    phone_masked: str
    mode: str  # mock | live | off
    operation: str  # CREATE | UPDATE | SKIPPED
    stage: str
    trigger: str
    tags_json: str = "[]"
    custom_fields_json: str = "{}"
    assignee: str | None = None
    status: str = "RECORDED"  # RECORDED | SYNCED | FAILED | SKIPPED
    http_status: int | None = None
    error: str | None = None
    kipps_contact_id: str | None = None
    created_at: datetime = Field(default_factory=utcnow)


class WebhookReceipt(SQLModel, table=True):
    """Idempotency ledger so a re-delivered provider webhook is applied once."""

    __tablename__ = "webhook_receipts"

    id: str = Field(primary_key=True)  # "<provider>:<event id>"
    provider: str
    received_at: datetime = Field(default_factory=utcnow)


class MerchantSettings(SQLModel, table=True):
    """Persisted per-merchant operational settings and guardrailed knobs."""

    __tablename__ = "merchant_settings"

    merchant_id: str = Field(default="default", primary_key=True)
    upi_discount_inr: int = 75
    hold_window_minutes: int = 90
    sla_p1_minutes: int = 30
    sla_p2_minutes: int = 120
    sla_p3_minutes: int = 240
    holdout_pct: float = 10.0
    updated_at: datetime = Field(default_factory=utcnow)
