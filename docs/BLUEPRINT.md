# KavachWA blueprint

Reference for judges, contributors and coding agents. The README covers running the
project; this file explains what was built, why, and how the pieces fit.

## 1. Problem

Indian D2C brands still take most orders as cash on delivery (COD), and COD parcels come
back far more often than prepaid ones. Every return is paid twice: forward freight, reverse
freight and packing, plus the acquisition cost of a sale that never closes.

| Figure | Value used in the product | Where it is used |
|---|---|---|
| COD share of D2C orders | 50–75% | ROI model default 65% |
| COD return (RTO) rate | 25–40%, prepaid under 2.5% | risk tiers, expected-saving maths |
| Direct loss per return | ₹215 | realized savings, ROI model |
| CAC-adjusted loss per return | ₹695 | ROI model |
| Manual verification call | ₹15, reaches under 35% of buyers | ROI model |
| Meta utility vs marketing message | ₹0.115 vs ₹0.8631 | template policy |
| Return odds after failed deliveries | 20.2% after 1, 45.5% after 2, 88.5% after 3+ | NDR urgency, slide 2 |
| Returns caused by incomplete addresses | about 32% | landmark collection |
| Published 60-day case study | RTO 34.2% → 19.1%, prepaid 26% → 44% | analytics tab reference card |

These are vendor-reported industry figures collected in the project's research brief. The
dashboard labels them as reference points, never as KavachWA results.

**Fake NDRs.** A courier marks "customer not available" without visiting or calling. The
buyer never hears about it, the parcel goes back after a few attempts, and the merchant
pays both ways. Shiprocket accepts a timestamped WhatsApp confirmation or a call recording
as dispute proof, cannot change a pincode through an NDR action, and does not reattempt on
Sundays.

## 2. What KavachWA does

One loop on WhatsApp, run by the Kipps AI agent with deterministic code around it:

1. **Score** every new order (pincode prefix, address quality, amount, velocity, duplicates).
2. **Hold** risky COD orders before dispatch and **verify** them with a utility template.
3. **Collect** the landmark and flat number from text or a voice note; read it back.
4. **Convert** to prepaid with a capped UPI discount, settled by a signed Razorpay webhook.
5. **Follow up** when the buyer goes quiet: WhatsApp reminder, then a Kipps Voice AI call,
   then hold expiry to a human. Every pending follow-up is cancelled the moment the buyer replies.
6. **Rescue** failed deliveries: out-for-delivery ping, NDR message, "nobody came" with a
   call-log screenshot, Vision AI check, dispute with proof, non-Sunday reattempt.
7. **Hand off** with priority, SLA and a structured brief when the agent should stop.

The tagline from the hackathon page is the design rule: decide, act, and know when to stop.

## 3. Submission checklist mapping

| Requirement (Kipps idea cheat sheet) | Implementation | Evidence in the app |
|---|---|---|
| Contact created or updated in Kipps with tags or custom fields | `services/kipps_crm.py` derives tags and 12 `kavach_*` custom fields from order state on every stage change and upserts the contact through the Contacts API (`services/kipps_client.py`). Idempotent; merchant-owned tags are preserved. | Buyer journey tab, Kipps contact card; `crm_events` in `/api/v1/dashboard/state` |
| At least one AI action (qualify, book, quote or collect) | Kipps WhatsApp AI agent calls 7 API tools (`routers/agent_tools.py`): route-reply, enrich-address (collect), confirm-order (qualify), create-upi-link (quote), cancel-order, submit-ndr-action, escalate-to-ops | Decision trail; AI agent bubbles in the phone view |
| At least two automated follow-ups | `services/followups.py`: COD reminder, voice fallback, hold expiry, NDR nudge, NDR voice fallback, delivery feedback, escalation SLA. Time-based, guards re-checked at fire time, atomic claim prevents double sends | Automated follow-ups panel with countdowns |
| A stage change on the contact | `services/lifecycle.py` maps order status to 11 stages and records every `StageTransition`; the contact's `stage-*` tag and `kavach_stage` field follow | Stage changes panel |
| Bonus: voice fallback when WhatsApp gets no reply | `VOICE_FALLBACK` follow-up triggers the Kipps voice workflow (max 2 attempts; Call Cut and Voicemail are not retried); `/api/v1/webhooks/kipps-voice-complete` reads the post-call transcript | Voice AI bubbles; compliance strip |

`/api/v1/dashboard/compliance` computes each item from the database, so the strip shows
live evidence rather than a static checklist.

## 4. Architecture

```mermaid
flowchart LR
  subgraph Partners
    S[Shopify order webhook]
    R[Razorpay payment webhook]
    C[Shiprocket NDR and delivery events]
  end
  subgraph Backend[KavachWA backend: FastAPI + SQLite]
    RISK[Risk engine and holds]
    FU[Follow-up scheduler]
    G[Guardrails and evidence gate]
    CRM[Kipps CRM sync]
    ESC[Escalation briefs and SLAs]
  end
  subgraph Kipps[Kipps.AI]
    AG[WhatsApp AI agent + API tools]
    WF[Flows and workflow triggers]
    V[Voice AI + post-call webhook]
    CT[Contacts API]
    IN[Inbox]
  end
  S --> RISK
  R --> RISK
  C --> RISK
  RISK --> FU
  FU --> WF
  WF --> AG
  AG -->|tool calls| Backend
  FU --> V
  V -->|transcript| Backend
  CRM --> CT
  ESC --> IN
  Backend -->|SSE| UI[React control tower]
```

### Components

| Path | Responsibility |
|---|---|
| `backend/app/routers/webhooks.py` | order-created, razorpay (HMAC, deduplicated by event id), courier-ndr, out-for-delivery, courier-delivered, kipps-voice-complete |
| `backend/app/routers/agent_tools.py` | tools the Kipps AI agent calls; `X-KavachWA-Secret` or `X-Tool-Secret` header |
| `backend/app/routers/dashboard.py` | state snapshot, SSE stream, compliance, Kipps status, follow-ups, guardrails, evidence pack, escalation resolve, reset |
| `backend/app/routers/simulator.py` | single-step simulators and the five scripted scenes; they call the same webhook and tool functions |
| `backend/app/services/risk_engine.py` | risk score, tier and address completeness intelligence (detects missing house/flat number, landmark, and street/area at scoring time) |
| `backend/app/services/lifecycle.py` | `set_status`: one place where status, stage, transitions, CRM sync and follow-up scheduling happen |
| `backend/app/services/followups.py` | scheduling, cancellation, firing, opt-out, scheduler loop |
| `backend/app/services/escalation.py` | priority rules, SLA, handoff brief, per-category default resolution |
| `backend/app/services/intent_router.py` | reply intent and language (English, Hindi, Hinglish, Tamil, Telugu) |
| `backend/app/services/guardrails.py` | evidence gate, pincode lock, discount cap, masking |
| `backend/app/services/experiment.py` | deterministic holdout assignment (`order_id` SHA-256 hash), holdout lift report, courier fake-NDR scorecard, merchant settings lookup |
| `backend/app/services/kipps_crm.py`, `kipps_client.py` | contact payloads, live/mock modes, allowlist, retries |
| `frontend/src/` | control tower, buyer journey and analytics tabs |
| `kipps_config/` | WhatsApp templates, API function specs, WhatsApp and voice system prompts |
| `tools/kipps_setup.py` | creates the custom fields and tags in a Kipps workspace |

### Order stages

`new_order → verification_pending → cod_confirmed | prepaid_converted | cancelled_pre_dispatch
→ in_transit → delivery_failed → reattempt_scheduled | human_review → delivered | returned_rto`

### Follow-up schedule (demo defaults, seconds)

| Kind | Fires after | Cancelled when |
|---|---|---|
| COD reminder | 20 | buyer replies, order leaves verification |
| Voice fallback | 45 | same; max 2 voice attempts |
| Hold expiry | 90 | same; opens a P3 escalation |
| NDR nudge | 30 after the NDR | buyer acts on the NDR |
| NDR voice fallback | 45 after the NDR | same; max 2 voice attempts |
| Delivery feedback | 30 after delivery | opt-out |
| Escalation SLA | P1 30 min, P2 120, P3 240 | escalation resolved (STOP does not cancel it) |

Production values belong in hours; they are environment settings.

### Escalation design

* Categories map to priorities (repeat fake attempt P1, missing proof P2, pincode change P2,
  hold expired P3; orders of ₹5,000 or more never wait in P3).
* One open escalation per category per order.
* The handoff brief lists what the automation already did, guardrails that fired, the
  evidence, a timeline and one recommended next step, so the human never re-asks the buyer.
* Each category has a default resolution whose buyer message matches what happened, for
  example "Book reattempt without dispute" when proof is missing.
* An SLA breach raises an ops alert through the ops workflow trigger.

### Guardrails enforced in code

* Evidence gate: disputes need a call-log screenshot, SMS screenshot, voice note or call
  recording plus a summary of 12+ characters. A typed statement alone is escalated.
* Pincode lock after dispatch; post-dispatch changes go to a human.
* UPI discount capped at ₹150, below the ₹215 cost of a return (offered at ₹75 by default).
  Per-merchant settings (`GET/PUT /api/v1/dashboard/settings`) reject values outside `0..150`
  with HTTP 422 and clamp at offer time in `agent_tools.py`.
* Risky COD holdout experiment (`GET /api/v1/dashboard/holdout`): deterministically assigns a
  configurable share (default 10%) by `order_id` SHA-256 hash to no intervention. Reports
  measured lift only when both control and treatment meet `min_sample_per_group` (10); otherwise
  shows `"not enough data"`.
* Courier scorecard (`GET /api/v1/dashboard/couriers`): tracks verified fake-NDR claims with
  evidence ÷ shipments per courier and alerts only when `shipments >= 5` and rate `>= 15%`.
* Meta templates stay in the utility category. The discount is offered in a free session
  reply, never inside a template.
* STOP opts the buyer out of every message and call; ops alerts continue.
* Duplicate COD orders (same phone and item within 24 hours) are held and flagged.
* Razorpay webhooks are HMAC-verified and applied once per event id.
* `order-created` webhooks support HMAC verification (`X-KavachWA-Signature` hex or
  `X-Shopify-Hmac-Sha256` base64); forged or missing signatures return 401 when
  `ORDER_CREATED_WEBHOOK_SECRET` is set or outside mock mode.
* Voice post-call webhooks (`/api/v1/webhooks/kipps-voice-complete` and alias) enforce
  `verify_tool_secret`, validate `recorded_url` to `http(s)` or single-slash relative paths,
  and deduplicate replays by body SHA-256.
* Holdout control orders (`in_holdout=True`) are blocked across webhooks, AI tools, voice
  webhooks, and follow-ups (no messages, calls, discounts, or escalations); scripted demo
  orders pass `force_no_holdout=True`. Holdout RTO rate uses resolved shipments
  (`returned_rto + delivered`) and tracks pre-dispatch cancels separately.
* Concurrency & timezone hardening: atomic SQL status claims guard cancel and delivered
  transitions; Razorpay requires `status="paid"`, `INR` currency, and exact integer paise
  `amount` (with body SHA-256 receipt fallback); `discount_override_inr` cannot bypass
  `UPI_MIN_ORDER_INR` and is ignored in prod/live mode; OFD/NDR replays are deduplicated;
  Sunday reattempt rollover uses IST (`UTC+05:30`); stuck `RUNNING` follow-ups recover on
  lifespan startup; escalation SLAs read `MerchantSettings`.
* When `KAVACH_ADMIN_TOKEN` is set, mutating requests to `/api/v1/dashboard/*` and
  `/api/v1/simulator/*` (plus `masked=false` evidence packs and `kipps-status?check=true`)
  require `X-Admin-Token` (constant-time check). The dashboard reads the token at runtime
  from `sessionStorage` / an accessible prompt (with modal focus trap) — never bundled.
* Outside mock mode, `verify_tool_secret` fails closed if `KIPPS_TOOL_SHARED_SECRET` is unset,
  and startup fails fast if `RAZORPAY_WEBHOOK_SECRET` is empty or left at its default, or if
  `KIPPS_TOOL_SHARED_SECRET` or `COURIER_WEBHOOK_SECRET` is empty. `APP_ENV=production`
  additionally requires `ORDER_CREATED_WEBHOOK_SECRET` and `KAVACH_ADMIN_TOKEN`.
* Live sends and live CRM writes only reach phones on `KIPPS_SEND_ALLOWLIST`.
* PII is masked in public dashboard/SSE/follow-up responses and evidence packs (including
  inline phone scrubbing and full unit masking in addresses).

### Savings accounting

* Realized saving (₹215) is credited only on a pre-dispatch cancel and on delivery after an
  NDR rescue.
* A UPI conversion is credited as an expected saving: ₹215 × (P(RTO | COD tier) − 2.5%),
  about ₹81 for a HIGH-risk order.

## 5. Kipps integration

| Kipps feature | How KavachWA uses it | Config |
|---|---|---|
| Contacts API (`/api/v1/contacts/contacts/`, tags, custom fields) | upsert by exact phone match; tags and fields derived from state | `KIPPS_CRM_MODE`, `KIPPS_SEND_ALLOWLIST` |
| Workflow API/Webhook trigger (`/campaign/webhook/{uuid}/inbound/`) | COD verify, NDR rescue, UPI confirmed, follow-up, voice fallback, ops alert | `KIPPS_WORKFLOW_*_URL`; campaign must be Active |
| WhatsApp templates | 10 utility templates incl. Hindi, Tamil and Telugu verification | `kipps_config/whatsapp_templates.json` |
| AI agent API functions | 7 tools, 5 s budget each | `kipps_config/kipps_api_functions.json` |
| AI agent prompts | WhatsApp and voice prompts | `kipps_config/system_prompt_*.md` |
| Voice AI post-call webhook | `{contact, transcript, recorded_url, user_data}` → order update | `/api/v1/webhooks/kipps-voice-complete` |
| Inbox | escalated contacts are tagged `needs-human` and assigned | `KIPPS_ESCALATION_ASSIGNEE_ID` |

Workspace provisioning (`tools/Invoke-KippsSetup.ps1 -Apply`) created the 12 custom fields
and 23 tags in the hackathon workspace on 23 Dec 2026 with zero credits used. A live
Contacts API upsert (`KIPPS_CRM_MODE=live`, masked `+91****5825`) was also verified on
23 Dec 2026 (`HTTP 200`, `SYNCED`, all 12 fields and state tags written, zero credits).
A read-only audit (`tools/Invoke-KippsSetup.ps1 -Audit`, 23 Dec 2026) confirmed **10**
submitted templates (`PENDING`, `rejected_reason: NONE`: **9 `UTILITY`**, plus
`kavachwa_cod_verify_v1` reclassified by Meta as **`MARKETING`**), **1** WhatsApp agent
(`Callback Desk`, `template_count: 10`), **0** workflow campaigns, and **1** voicebot
(`KavachWA Hinglish Support`).

## 6. Unit economics (model)

At N orders a month, COD share c, return reduction r points:

```
cod        = N × c
prevented  = cod × r
direct     = prevented × 215 + cod × 15 − 0.22 × cod × 75 − cod × 0.73
cac_adj    = prevented × 695 − 0.22 × cod × 75 − cod × 0.73
```

At 10,000 orders, 65% COD and 12 points: direct ≈ ₹1.53 lakh a month, CAC-adjusted
≈ ₹4.30 lakh a month. The analytics tab exposes every input.

## 7. Research notes and design choices

* **Judging criteria** from the hackathon page: problem clarity, workflow depth, WhatsApp-native
  experience, technical feasibility, escalation design. Season 1 had 100+ applicants, 33 built
  projects, 5 winners, 2 hires.
* **Patterns from strong past entries:** a visible decision trail, honest README claims,
  quantified unit economics, deterministic guardrails with an LLM for messy input, many native
  Kipps primitives, and Indic code-switching.
* **Competitor Hireflow** (public repo) upserts Kipps contacts with stage, needs-human and
  language tags and assigns a human with a reason. KavachWA adopts the same contact-first
  pattern, adds SLAs and per-category resolutions, and keeps tags derived from state so the
  sync is idempotent.
* **Avoided:** the loan and udhaar recovery vertical already covered by earlier Kipps entries.
* **Simulator honesty:** where a live run lets the Kipps AI agent pick a tool, the simulator
  calls that tool explicitly through the same code path and says so.

## 8. Status and limits

* **Kipps Contacts API:** 12 custom fields and 23 tags exist in the live workspace, and a live
  upsert (`KIPPS_CRM_MODE=live`, masked `+91****5825`) returned `HTTP 200` / `SYNCED` on
  23 Dec 2026 (zero credits).
* **Meta WhatsApp profile:** checked on 23 Dec 2026 — display name `Vikas sharma` **approved**,
  account mode `LIVE`, quality `GREEN`, WABA review `APPROVED`, messaging limit `TIER_250`,
  no `131037` warning. Earlier Callback Desk runs on 20 Dec 2026 hit `131037` before approval.
* **Mock setting separation:** `KIPPS_CRM_MODE=mock` controls **Contacts API sync only**
  (records the exact upsert payloads locally instead of calling Kipps). Outbound
  **WhatsApp/workflow and Voice AI triggers** are controlled separately by `KIPPS_API_KEY`,
  `KIPPS_WORKFLOW_*_URL`, and `KIPPS_SEND_ALLOWLIST` (blank in the demo, so `trigger_workflow`
  returns `mock_skipped`).
* **Templates, agent, workflows and voicebot (live audit, 23 Dec 2026):**
  * 10 templates are submitted (`PENDING`, `rejected_reason: NONE`): **9 `UTILITY`**, while
    `kavachwa_cod_verify_v1` (English) matches `whatsapp_templates.json` verbatim but was
    reclassified by Meta as **`MARKETING`** (₹0.8631 vs ₹0.115 in India — request
    recategorization or tweak wording before scaling).
  * 1 WhatsApp agent (`Callback Desk`, `template_count: 10`), not yet configured with
    KavachWA's 7 API functions/prompt.
  * **0** Kipps workflow campaigns created yet.
  * 1 voicebot (`KavachWA Hinglish Support`), only rehearsed on the legacy 21 Dec 2026 local
    receiver (`KV-VOICE-02`), not yet verified against the hosted post-call webhook.
  * Live outbound WhatsApp delivery, live AI agent tool calls, live workflow triggers, and
    live KavachWA voice calls have not yet been verified end-to-end against the approved number.
* Razorpay and Shiprocket run in mock mode by default; the webhook handlers are the
  production code paths.
* Vision AI and voice-note transcription are Kipps features; the simulator supplies their
  outputs.

## 9. Next steps

1. Once Meta approves the 10 `PENDING` templates (and recategorize or revise
   `kavachwa_cod_verify_v1` from `MARKETING` back to `UTILITY`), configure KavachWA's 7 API
   functions/prompt on the WhatsApp agent, create the 6 workflow campaigns, wire the voicebot
   webhook, set `KIPPS_API_KEY` + `KIPPS_WORKFLOW_*_URL` (plus `KIPPS_CRM_MODE=live` separately
   for live Contacts API writes) with an allowlisted test phone, and record one live end-to-end
   run.
2. Deploy the backend behind HTTPS (Render, Railway or Fly) and point the Kipps API functions at it.
3. Replace pincode-prefix risk with a model trained on the merchant's own RTO history.
4. Courier scorecards feeding courier allocation; repeat-offender courier alerts.
5. Shopify app packaging and per-merchant settings.
