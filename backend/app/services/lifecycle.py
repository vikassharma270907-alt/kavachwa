"""Order status machine and the Kipps contact stage derived from it.

Every status change goes through ``set_status`` so the stage transition is
recorded once, mirrored to the Kipps contact, and pending follow-ups are
cancelled when the buyer has answered.
"""

from __future__ import annotations

from sqlmodel import Session

from app.models import Order, StageTransition, utcnow

# Order.status -> contact stage written to the Kipps custom field `kavach_stage`
# and the managed `stage-*` tag.
STAGE_FOR_STATUS: dict[str, str] = {
    "NEW": "new_order",
    "HOLD_PENDING_VERIFY": "verification_pending",
    "CONFIRMED_COD": "cod_confirmed",
    "PREPAID_CONVERTED": "prepaid_converted",
    "CANCELLED_PRE_DISPATCH": "cancelled_pre_dispatch",
    "DISPATCHED": "in_transit",
    "NDR_ACTIVE": "delivery_failed",
    "REATTEMPT_SCHEDULED": "reattempt_scheduled",
    "ESCALATED_HUMAN": "human_review",
    "DELIVERED": "delivered",
    "RTO_CONFIRMED": "returned_rto",
}

STAGE_LABELS: dict[str, str] = {
    "new_order": "New order",
    "verification_pending": "Verification pending",
    "cod_confirmed": "COD confirmed",
    "prepaid_converted": "Prepaid (UPI)",
    "cancelled_pre_dispatch": "Cancelled before dispatch",
    "in_transit": "In transit",
    "delivery_failed": "Delivery failed (NDR)",
    "reattempt_scheduled": "Reattempt scheduled",
    "human_review": "Human review",
    "delivered": "Delivered",
    "returned_rto": "Returned (RTO)",
}

# Statuses in which the buyer has not answered the pre-dispatch verification yet.
AWAITING_BUYER = {"HOLD_PENDING_VERIFY"}
TERMINAL = {"CANCELLED_PRE_DISPATCH", "DELIVERED", "RTO_CONFIRMED"}


def stage_for(status: str) -> str:
    """Map an order status to its contact stage."""
    return STAGE_FOR_STATUS.get((status or "").upper(), "new_order")


def set_status(
    session: Session,
    order: Order,
    new_status: str,
    *,
    trigger: str,
    sync_crm: bool = True,
) -> StageTransition | None:
    """Change the order status and record the stage change if the stage moved.

    The caller commits. Returns the new StageTransition row or None when the
    contact stage did not change.
    """
    new_status = new_status.upper()
    old_stage = order.crm_stage or stage_for(order.status)
    order.status = new_status
    order.updated_at = utcnow()
    new_stage = stage_for(new_status)
    transition: StageTransition | None = None
    if new_stage != old_stage:
        order.crm_stage = new_stage
        transition = StageTransition(
            order_id=order.id,
            from_stage=old_stage,
            to_stage=new_stage,
            trigger=trigger,
        )
        session.add(transition)
    session.add(order)
    session.commit()
    session.refresh(order)

    if transition is not None:
        # Imported lazily to avoid a circular import (crm -> lifecycle labels).
        from app.services.followups import on_status_changed
        from app.services.kipps_crm import record_contact_sync

        on_status_changed(session, order)
        if sync_crm:
            record_contact_sync(session, order, trigger=trigger)
    return transition
