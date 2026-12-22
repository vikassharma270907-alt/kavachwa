#!/usr/bin/env python3
"""Prepare a Kipps workspace for KavachWA: verify the key, create custom fields and tags.

Dry run by default: it lists what exists and what would be created. Pass
--apply to create the missing fields and tags (needs an organisation admin key).
Reads KIPPS_API_KEY (and optional KIPPS_API_BASE_URL) from the environment and
never prints the key. Every call here is a read or a one-time create; none of
them send WhatsApp messages or place calls, so they cost no credits.

    backend\\.venv\\Scripts\\python.exe tools\\kipps_setup.py            # dry run
    backend\\.venv\\Scripts\\python.exe tools\\kipps_setup.py --apply    # create missing
"""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path
import sys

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


async def main(apply: bool) -> int:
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

    if not apply:
        print("Dry run only. Re-run with --apply to create what is missing.")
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
    raise SystemExit(asyncio.run(main(parser.parse_args().apply)))
