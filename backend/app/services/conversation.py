"""WhatsApp conversation timeline for the buyer phone mock-up.

Outbound template bubbles are rendered from the same copy that is submitted to
Meta (kipps_config/whatsapp_templates.json), so the dashboard shows exactly
what the buyer receives.
"""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
import re
from typing import Any

from sqlmodel import Session

from app.models import ConversationMessage, Order

TEMPLATES_PATH = Path(__file__).resolve().parents[3] / "kipps_config" / "whatsapp_templates.json"
BUNDLED_TEMPLATES_PATH = Path(__file__).resolve().parents[1] / "static" / "whatsapp_templates.json"

COD_VERIFY_TEMPLATES: dict[str, str] = {
    "hi": "kavachwa_cod_verify_hi_v1",
    "ta": "kavachwa_cod_verify_ta_v1",
    "te": "kavachwa_cod_verify_te_v1",
}


def cod_verify_template_for(language: str | None) -> str:
    """Return the localized COD verification template name, defaulting to English."""
    code = (language or "en").strip().lower().split("-", 1)[0].split("_", 1)[0]
    return COD_VERIFY_TEMPLATES.get(code, "kavachwa_cod_verify_v1")

_FALLBACK_TEMPLATES: dict[str, dict[str, Any]] = {
    "kavachwa_cod_verify_v1": {
        "body": "Hi {{1}}, please confirm your Cash on Delivery order #{{2}} for {{3}} (Rs {{4}}).",
        "variables": ["first_name", "order_id", "item_summary", "cod_amount_inr"],
        "buttons": [{"text": "Confirm order"}, {"text": "Update address"}, {"text": "Cancel order"}],
    }
}


@lru_cache(maxsize=1)
def load_templates() -> dict[str, dict[str, Any]]:
    """Load approved template copy keyed by template name."""
    for path in (TEMPLATES_PATH, BUNDLED_TEMPLATES_PATH):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            templates = {t["name"]: t for t in data.get("templates", []) if t.get("name")}
            if templates:
                return templates
        except (OSError, ValueError, KeyError):
            continue
    return dict(_FALLBACK_TEMPLATES)


def template_variables(order: Order, **extra: Any) -> dict[str, Any]:
    """Standard variable values available to every KavachWA template."""
    first_name = (order.customer_name or "there").split()[0]
    values: dict[str, Any] = {
        "first_name": first_name,
        "customer_name": order.customer_name,
        "order_id": order.id,
        "item_summary": order.item_summary,
        "cod_amount_inr": f"{order.cod_amount_inr:,}",
        "address_summary": order.address_enriched or order.address_raw,
        "awb_code": order.awb_code or "pending",
        "courier_name": order.courier_name or "our courier partner",
        "pincode": order.pincode,
        "amount_due_inr": "0" if order.payment_mode == "PREPAID_CONVERTED" else f"{order.cod_amount_inr:,}",
    }
    values.update({k: v for k, v in extra.items() if v is not None})
    return values


def render_template(name: str, values: dict[str, Any]) -> tuple[str, list[str], dict[str, Any]]:
    """Return (body, button labels, template meta) with {{n}} placeholders filled."""
    template = load_templates().get(name) or _FALLBACK_TEMPLATES["kavachwa_cod_verify_v1"]
    names: list[str] = template.get("variables", [])

    def fill(match: re.Match[str]) -> str:
        index = int(match.group(1)) - 1
        key = names[index] if 0 <= index < len(names) else ""
        return str(values.get(key, f"{{{{{match.group(1)}}}}}"))

    body = re.sub(r"\{\{(\d+)\}\}", fill, template.get("body", ""))
    buttons = [b.get("text", "") for b in template.get("buttons", []) if b.get("text")]
    meta = {
        "template_name": name,
        "category": template.get("category", "UTILITY"),
        "language": template.get("language", "en"),
        "header": (template.get("header") or {}).get("text"),
        "footer": template.get("footer"),
    }
    return body, buttons, meta


def add_message(
    session: Session,
    order: Order,
    *,
    direction: str,
    sender: str,
    kind: str,
    body: str,
    meta: dict[str, Any] | None = None,
    commit: bool = True,
) -> ConversationMessage:
    """Append one bubble to the order's conversation timeline."""
    message = ConversationMessage(
        order_id=order.id,
        phone=order.phone,
        direction=direction,
        sender=sender,
        kind=kind,
        body=body[:4096],  # WhatsApp text limit
        meta_json=json.dumps(meta or {}, default=str),
    )
    session.add(message)
    if commit:
        session.commit()
        session.refresh(message)
    return message


def add_template_message(
    session: Session,
    order: Order,
    template_name: str,
    **extra: Any,
) -> ConversationMessage:
    """Render an approved template for this order and append it as an outbound bubble."""
    body, buttons, meta = render_template(template_name, template_variables(order, **extra))
    meta["buttons"] = buttons
    return add_message(
        session,
        order,
        direction="OUTBOUND",
        sender="TEMPLATE",
        kind="template",
        body=body,
        meta=meta,
    )
