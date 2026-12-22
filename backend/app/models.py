"""SQLModel database tables matching Blueprint Section 6.3."""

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
    )  # HOLD_PENDING_VERIFY | CONFIRMED_COD | PREPAID_CONVERTED | CANCELLED_PRE_DISPATCH | DISPATCHED | NDR_ACTIVE | REATTEMPT_SCHEDULED | ESCALATED_HUMAN | RTO_CONFIRMED
    rto_risk_score: int = 0
    rto_risk_tier: str = "LOW"  # LOW | MEDIUM | HIGH
    risk_reasons_json: str = "[]"
    awb_code: str | None = None
    courier_name: str | None = None
    shiprocket_order_id: str | None = None
    shiprocket_shipment_id: str | None = None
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
    created_at: datetime = Field(default_factory=utcnow)


class Escalation(SQLModel, table=True):
    """Human ops escalation dossier linked to Kipps inbox & voice recording."""

    __tablename__ = "escalations"

    id: int | None = Field(default=None, primary_key=True)
    order_id: str = Field(foreign_key="orders.id", index=True)
    phone: str
    trigger_category: str
    summary_dossier: str
    voice_recording_url: str | None = None
    status: str = "OPEN"  # OPEN | RESOLVED
    created_at: datetime = Field(default_factory=utcnow)


class AgentAuditLog(SQLModel, table=True):
    """Append-only omnichannel audit log with rupee savings attribution."""

    __tablename__ = "agent_audit_logs"

    id: int | None = Field(default=None, primary_key=True)
    order_id: str | None = Field(default=None, index=True)
    phone: str | None = Field(default=None, index=True)
    channel: str  # SYSTEM | WHATSAPP_FLOW | WHATSAPP_AI | VISION_AI | VOICE_AI | RAZORPAY | COURIER
    step_name: str
    decision_detail: str
    payload_json: str = "{}"
    rupees_saved_delta: int = 0
    created_at: datetime = Field(default_factory=utcnow)
