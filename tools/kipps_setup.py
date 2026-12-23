#!/usr/bin/env python3
"""Prepare a Kipps workspace for KavachWA: verify the key, create custom fields and tags.

Dry run by default: it lists what exists and what would be created. Pass
--apply to create the missing fields and tags (needs an organisation admin key).
Reads KIPPS_API_KEY (and optional KIPPS_API_BASE_URL) from the environment and
never prints the key. Every call here is a read or a one-time create; none of
them send WhatsApp messages or place calls, so they cost no credits.

    backend\\.venv\\Scripts\\python.exe tools\\kipps_setup.py            # dry run
    backend\\.venv\\Scripts\\python.exe tools\\kipps_setup.py --audit    # read-only workspace audit
    backend\\.venv\\Scripts\\python.exe tools\\kipps_setup.py --apply    # create missing
"""

from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from pathlib import Path
import sys
from typing import Any

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from app.services import kipps_client  # noqa: E402
from app.services.kipps_crm import BASE_TAG, CUSTOM_FIELDS, MANAGED_FLAGS  # noqa: E402
from app.services.lifecycle import STAGE_FOR_STATUS  # noqa: E402

TAGS = sorted(
    {BASE_TAG, *MANAGED_FLAGS}
    | {f"stage-{stage.replace('_', '-')}" for stage in STAGE_FOR_STATUS.values()}
    | {"risk-high", "risk-medium", "risk-low"}
)


def extract_items(data: Any) -> list[dict[str, Any]]:
    """Extract list entries from Kipps list or envelope dict responses."""
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if isinstance(data, dict):
        for key in ("results", "templates", "agents", "data"):
            val = data.get(key)
            if isinstance(val, list):
                return [item for item in val if isinstance(item, dict)]
    return []


def summarize_templates(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize Meta approval status and category counts; flag non-UTILITY templates."""
    by_status = Counter(str(r.get("status") or "UNKNOWN").upper() for r in rows)
    by_category = Counter(str(r.get("category") or "UNKNOWN").upper() for r in rows)
    non_utility = [
        f"{r.get('name', '?')} ({str(r.get('category') or '?').upper()}, "
        f"{str(r.get('status') or '?').upper()}, {r.get('language') or '?'})"
        for r in sorted(rows, key=lambda item: str(item.get("name") or ""))
        if str(r.get("category") or "").upper() != "UTILITY"
    ]
    return {
        "total": len(rows),
        "by_status": dict(sorted(by_status.items())),
        "by_category": dict(sorted(by_category.items())),
        "non_utility": non_utility,
    }


async def _print_audit() -> None:
    """Print a zero-credit, read-only summary of contacts, templates, agents, workflows and voicebots."""
    resp = await kipps_client._request("GET", "/api/v1/contacts/contacts/?page_size=1")
    if resp.status_code == 200:
        data = resp.json()
        count = data.get("count") if isinstance(data, dict) else len(extract_items(data))
        print(f"Contacts: {count}")
    else:
        print(f"Contacts: HTTP {resp.status_code}")

    resp = await kipps_client._request("GET", "/integrations/get-whatsapp-templates/")
    if resp.status_code == 200:
        summary = summarize_templates(extract_items(resp.json()))
        statuses = ", ".join(f"{k}={v}" for k, v in summary["by_status"].items()) or "none"
        categories = ", ".join(f"{k}={v}" for k, v in summary["by_category"].items()) or "none"
        print(f"WhatsApp templates: {summary['total']} (status: {statuses}; category: {categories})")
        for entry in summary["non_utility"]:
            print(f"  non-UTILITY: {entry}")
    else:
        print(f"WhatsApp templates: HTTP {resp.status_code}")

    resp = await kipps_client._request("GET", "/integrations/external/whatsapp/agents/")
    if resp.status_code == 200:
        agents = extract_items(resp.json())
        labels = [
            f"{a.get('name', '?')} [templates={a.get('template_count')}]"
            if "template_count" in a
            else str(a.get("name", "?"))
            for a in agents
        ]
        print(f"WhatsApp agents: {len(agents)}" + (f" ({', '.join(labels)})" if labels else ""))
    else:
        print(f"WhatsApp agents: HTTP {resp.status_code}")

    resp = await kipps_client._request("GET", "/campaign/campaigns/")
    if resp.status_code == 200:
        campaigns = extract_items(resp.json())
        names = [str(c.get("name") or c.get("uuid") or "?") for c in campaigns]
        print(f"Workflow campaigns: {len(campaigns)}" + (f" ({', '.join(names)})" if names else ""))
    else:
        print(f"Workflow campaigns: HTTP {resp.status_code}")

    resp = await kipps_client._request("GET", "/speech/voicebot/")
    if resp.status_code == 200:
        bots = extract_items(resp.json())
        names = [str(b.get("name") or b.get("id") or "?") for b in bots]
        print(f"Voicebots: {len(bots)}" + (f" ({', '.join(names)})" if names else ""))
    else:
        print(f"Voicebots: HTTP {resp.status_code}")


async def main(apply: bool, audit: bool = False) -> int:
    if not kipps_client.api_key_configured():
        print("KIPPS_API_KEY is not set. Nothing to do.")
        return 1
    check = await kipps_client.verify_credentials()
    print(f"Credential test: {'valid' if check.get('ok') else 'FAILED'} (HTTP {check.get('status_code')})")
    if not check.get("ok"):
        return 1

    fields = {f.get("name") for f in await kipps_client.list_custom_fields()}
    tags = {t.get("name") for t in await kipps_client.list_tags()}
    missing_fields = [(name, kind) for name, kind in CUSTOM_FIELDS.items() if name not in fields]
    missing_tags = [name for name in TAGS if name not in tags]
    print(f"Custom fields: {len(CUSTOM_FIELDS) - len(missing_fields)}/{len(CUSTOM_FIELDS)} present")
    print(f"Tags: {len(TAGS) - len(missing_tags)}/{len(TAGS)} present")
    for name, kind in missing_fields:
        print(f"  missing field {name} ({kind})")
    for name in missing_tags:
        print(f"  missing tag {name}")

    if audit:
        await _print_audit()

    if not apply:
        print("Read-only check complete." if audit else "Dry run only. Re-run with --apply to create what is missing.")
        return 0
    failures = 0
    for name, kind in missing_fields:
        resp = await kipps_client.create_custom_field(name, kind)
        failures += not resp.is_success
        print(f"  create field {name}: HTTP {resp.status_code}")
    for name in missing_tags:
        resp = await kipps_client.create_tag(name)
        failures += not resp.is_success
        print(f"  create tag {name}: HTTP {resp.status_code}")
    return 1 if failures else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="create missing custom fields and tags")
    parser.add_argument("--audit", action="store_true", help="also audit templates, agents, workflows and voicebots (read-only)")
    args = parser.parse_args()
    raise SystemExit(asyncio.run(main(args.apply, audit=args.audit)))
