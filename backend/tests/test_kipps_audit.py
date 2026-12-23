"""Unit tests for the read-only Kipps workspace audit in tools/kipps_setup.py."""

from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tools" / "kipps_setup.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("kipps_setup", SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _FakeResp:
    def __init__(self, status_code: int, body):
        self.status_code = status_code
        self._body = body

    def json(self):
        return self._body


def test_summarize_templates_flags_marketing_reclassification() -> None:
    mod = _load_module()
    rows = [
        {"name": "kavachwa_cod_verify_v1", "status": "PENDING", "category": "MARKETING", "language": "en"},
        {"name": "kavachwa_cod_verify_hi_v1", "status": "PENDING", "category": "UTILITY", "language": "hi"},
        {"name": "kavachwa_upi_confirmed_v1", "status": "APPROVED", "category": "UTILITY", "language": "en"},
    ]
    summary = mod.summarize_templates(rows)
    assert summary["total"] == 3
    assert summary["by_status"] == {"APPROVED": 1, "PENDING": 2}
    assert summary["by_category"] == {"MARKETING": 1, "UTILITY": 2}
    assert summary["non_utility"] == ["kavachwa_cod_verify_v1 (MARKETING, PENDING, en)"]


def test_extract_items_handles_list_and_envelope_dicts() -> None:
    mod = _load_module()
    assert mod.extract_items([{"name": "a"}]) == [{"name": "a"}]
    assert mod.extract_items({"results": [{"name": "b"}]}) == [{"name": "b"}]
    assert mod.extract_items({"templates": [{"name": "c"}]}) == [{"name": "c"}]
    assert mod.extract_items({"agents": [{"name": "d"}]}) == [{"name": "d"}]
    assert mod.extract_items({}) == []


def test_run_audit_reports_workspace_without_leaking_pii_or_secrets(capsys) -> None:
    mod = _load_module()

    async def fake_request(method: str, path: str, **_kwargs):
        assert method == "GET", "audit must stay strictly read-only"
        if path.startswith("/api/v1/contacts/contacts/"):
            return _FakeResp(200, {"count": 1, "results": [{"phone_number": "+919876543210"}]})
        if path == "/integrations/get-whatsapp-templates/":
            return _FakeResp(
                200,
                {
                    "templates": [
                        {
                            "name": "kavachwa_cod_verify_v1",
                            "status": "PENDING",
                            "category": "MARKETING",
                            "language": "en",
                        },
                        {
                            "name": "kavachwa_cod_verify_hi_v1",
                            "status": "PENDING",
                            "category": "UTILITY",
                            "language": "hi",
                        },
                    ]
                },
            )
        if path == "/integrations/external/whatsapp/agents/":
            return _FakeResp(200, {"results": [{"id": "agent-1", "name": "Callback Desk", "template_count": 10}]})
        if path == "/campaign/campaigns/":
            return _FakeResp(200, {"results": []})
        if path == "/speech/voicebot/":
            return _FakeResp(200, {"results": [{"id": "vb-1", "name": "KavachWA Hinglish Support"}]})
        raise AssertionError(f"Unexpected path: {path}")

    with (
        patch.object(mod.kipps_client, "api_key_configured", return_value=True),
        patch.object(mod.kipps_client, "verify_credentials", AsyncMock(return_value={"ok": True, "status_code": 200})),
        patch.object(mod.kipps_client, "list_custom_fields", AsyncMock(return_value=[{"name": n} for n in mod.CUSTOM_FIELDS])),
        patch.object(mod.kipps_client, "list_tags", AsyncMock(return_value=[{"name": n} for n in mod.TAGS])),
        patch.object(mod.kipps_client, "_request", AsyncMock(side_effect=fake_request)),
    ):
        rc = asyncio.run(mod.main(apply=False, audit=True))

    out = capsys.readouterr().out
    assert rc == 0
    assert "Custom fields: 12/12 present" in out
    assert "Tags: 23/23 present" in out
    assert "Contacts: 1" in out
    assert "WhatsApp templates: 2" in out
    assert "non-UTILITY: kavachwa_cod_verify_v1 (MARKETING, PENDING, en)" in out
    assert "WhatsApp agents: 1 (Callback Desk [templates=10])" in out
    assert "Workflow campaigns: 0" in out
    assert "Voicebots: 1 (KavachWA Hinglish Support)" in out
    assert "9876543210" not in out


def test_run_audit_handles_http_error_gracefully(capsys) -> None:
    mod = _load_module()

    async def fake_request(method: str, path: str, **_kwargs):
        assert method == "GET"
        return _FakeResp(503, {"detail": "unavailable"})

    with (
        patch.object(mod.kipps_client, "api_key_configured", return_value=True),
        patch.object(mod.kipps_client, "verify_credentials", AsyncMock(return_value={"ok": True, "status_code": 200})),
        patch.object(mod.kipps_client, "list_custom_fields", AsyncMock(return_value=[])),
        patch.object(mod.kipps_client, "list_tags", AsyncMock(return_value=[])),
        patch.object(mod.kipps_client, "_request", AsyncMock(side_effect=fake_request)),
    ):
        rc = asyncio.run(mod.main(apply=False, audit=True))

    out = capsys.readouterr().out
    assert rc == 0
    assert "Contacts: HTTP 503" in out
    assert "WhatsApp templates: HTTP 503" in out
    assert "WhatsApp agents: HTTP 503" in out
    assert "Workflow campaigns: HTTP 503" in out
    assert "Voicebots: HTTP 503" in out
