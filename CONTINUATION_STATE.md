# Continuation state

Last updated: 23 Dec 2026. Hackathon deadline: 23 Dec 2026, 11:59 PM IST.

## Done

* Backend v2: Kipps contact sync with stage, risk and flag tags plus 12 `kavach_*` custom
  fields; follow-up scheduler with voice fallback and stuck-claim crash recovery; lifecycle
  stages; escalation priority, SLA (reads `MerchantSettings`), handoff brief and per-category
  resolutions; reply router (English, Hindi, Hinglish, Tamil, Telugu); address completeness
  intelligence; holdout isolation + resolved-shipment RTO math; courier scorecard; webhook
  replay/HMAC/amount guards, voice webhook secret, DPDP phone/address masking, and `prod`
  fail-fast secret checks; compliance endpoint; five scripted demo scenes (`force_no_holdout`).
  **132 pytest tests pass** (incl. `test_release_fixes.py` and `test_kipps_audit.py`),
  **87 legacy unittest tests pass**.
* Frontend: control tower, buyer journey (WhatsApp phone, Kipps contact card, stage and
  follow-up timelines, per-order decisions), analytics with realized and expected savings,
  holdout/courier/settings panels, compliance strip, cold-start/offline/backoff SSE recovery,
  admin-token modal focus trap, responsive mobile layout, URL sanitization, reduced-motion
  support, panel error boundaries. `npm run build` (`tsc --noEmit && vite build`) passes.
* Kipps workspace read-only audit (`tools/Invoke-KippsSetup.ps1 -Audit`, 23 Dec 2026, zero
  credits): valid API key (`HTTP 200`), **12/12** custom fields, **23/23** tags, **1** contact.
  Verified **live** Contacts API upsert (`KIPPS_CRM_MODE=live`, masked `+91****5825`, zero
  credits, 23 Dec 2026): `HTTP 200`, `SYNCED`, contact ID `a39def04-93cb-4e80-b501-e6188ef74eae`,
  tags `cod-hold`, `kavachwa`, `risk-high`, `stage-verification-pending`, and all 12
  `kavach_*` custom fields written.
  All 10 WhatsApp templates submitted verbatim to Meta under Callback Desk (`+1 555-919-6713`):
  all **`PENDING`**, `rejected_reason: NONE` — **9 `UTILITY`**, while **`kavachwa_cod_verify_v1`
  (en) was reclassified by Meta as `MARKETING`** (flagged for recategorization or wording
  revision before scaling; ₹0.8631 vs ₹0.115 in India).
  WhatsApp agents: **1** (`Callback Desk`, `template_count: 10`), not yet configured with
  KavachWA's 7 API functions/prompt. Workflow campaigns: **0**. Voicebots: **1**
  (`KavachWA Hinglish Support`).
* Live Render check (23 Dec 2026): frontend `HTTP 200`, backend `/api/v1/health` `HTTP 200`
  (`mock` mode, scheduler enabled), `/api/v1/dashboard/kipps-status` confirms
  `api_key_configured: false`, `crm_mode: "mock"`, all 6 workflows `false`,
  `send_allowlist_size: 0`, `tool_secret_required: true`.
* WhatsApp Profile check (23 Dec 2026): display name `Vikas sharma` approved, account mode
  `LIVE`, quality `GREEN`, WABA review `APPROVED`, messaging limit `TIER_250`; no `131037`
  warning on the Profile page. Earlier 20 Dec 2026 Callback Desk runs hit `131037` before
  approval (kept as historical logs).
* Live end-to-end status: live outbound WhatsApp message delivery, live AI agent tool calls,
  live Kipps workflow triggers (`KIPPS_WORKFLOW_*_URL`), and live KavachWA Voice AI calls have
  not yet been verified against the approved number (distinct from the 21 Dec 2026 legacy
  Callback Desk browser voice rehearsal `KV-VOICE-02`). `KIPPS_CRM_MODE` controls Contacts API
  sync only; outbound messaging/voice triggers are separately gated by `KIPPS_API_KEY`,
  `KIPPS_WORKFLOW_*_URL`, and `KIPPS_SEND_ALLOWLIST`.
* Kipps config: 10 utility templates, 7 AI agent API functions, WhatsApp and voice prompts.
* Demo video pipeline: cloned-voice narration, Playwright screen recordings, python-pptx deck,
  PowerPoint render (`demo_pipeline/FINAL_DEMO_VIDEO.mp4`, about 4 minutes).
* Docs: README, `docs/BLUEPRINT.md`, `docs/MASTER_PROMPT.md`.

## Published

* Public repository: https://github.com/vikassharma270907-alt/kavachwa (published HEAD `fae00a3`, pushed 23 Dec 2026).
* Demo video: https://youtu.be/z71LVRzBm6s (4:14, uploaded 23 Dec 2026).

## Local branch fixes (24 Dec 2026)

* Route COD verification templates by `preferred_language` (`hi`, `ta`, `te`, fallback `en`) and include `preferred_language` + `template_name` in the outbound Kipps workflow payload (`backend/app/services/conversation.py`, `backend/app/routers/webhooks.py`, `backend/app/models.py`).
* Bundle `backend/app/static/whatsapp_templates.json` as a Docker-safe fallback copy of `kipps_config/whatsapp_templates.json` so `docker build backend/` renders all templates instead of falling back to English `kavachwa_cod_verify_v1` (`backend/app/services/conversation.py`, `backend/Dockerfile`).
* Update `kipps_config/system_prompt_whatsapp_ai.md` to include Tamil (தமிழ் / Tanglish) and Telugu (తెలుగు / Tenglish), plus localized address-readback and UPI-offer guidance.
* Add `AUTO_SEED_DEMO_ON_STARTUP` (default `true`, gated to empty mock `APP_ENV=demo` databases) in `backend/app/config.py`, `backend/app/main.py`, and `render.yaml` so cold free-tier wakes open at 5/5 compliance instead of 0/5.
* Rewrite `kavachwa_cod_verify_v1` (English) in `kipps_config/whatsapp_templates.json` (and synced `backend/app/static/whatsapp_templates.json` + fallback button in `conversation.py`) to strictly factual `UTILITY`-safe order-confirmation copy (same 5 variables, no urgency phrasing).
* Added regression tests in `backend/tests/test_indic_and_address.py` (unrun in this environment because `ensurepip`/`pytest` and `node` are unavailable and Docker daemon is stopped).

## Waiting on the author

* Submit the form (https://forms.gle/evkAvZajzZC7c4UFA) with the repository and video links.
* Wait for Meta to approve the 10 submitted templates (currently `PENDING`: 9 `UTILITY`, 1
  `MARKETING` on `kavachwa_cod_verify_v1` — request recategorization or revise wording).
* Configure KavachWA's 7 API functions/prompt on the WhatsApp agent, create the 6 workflow
  campaigns (`0` exist yet), wire `KavachWA Hinglish Support` to the hosted post-call webhook,
  then optionally run one allowlisted live test send by configuring `KIPPS_API_KEY`, the
  `KIPPS_WORKFLOW_*_URL` trigger URLs, and `KIPPS_SEND_ALLOWLIST` (and set `KIPPS_CRM_MODE=live`
  separately to enable live Contacts API writes).

## How to resume

Read `docs/MASTER_PROMPT.md` (steps and guardrails) and `docs/BLUEPRINT.md` (behaviour).
