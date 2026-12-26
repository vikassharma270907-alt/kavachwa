# KavachWA

**A WhatsApp agent on Kipps.AI that stops risky cash-on-delivery (COD) orders before they
ship, and fights fake delivery failures after.**

Kipps.AI hackathon, Season 2 ("Build for New Age India"), Track 02 support and escalation,
with Track 03 growth synergy. Built by Vikas Sharma.

* Live demo: https://kavachwa-frontend.onrender.com/ (Render free tier; backend may take ~30–60 s to wake from sleep)
* Demo video (4:14, English captions): https://youtu.be/z71LVRzBm6s
* Blueprint with research, architecture and economics: [docs/BLUEPRINT.md](docs/BLUEPRINT.md)
* Build prompt for another coding agent: [docs/MASTER_PROMPT.md](docs/MASTER_PROMPT.md)

[![Watch the KavachWA demo on YouTube](https://i.ytimg.com/vi/z71LVRzBm6s/hqdefault.jpg)](https://youtu.be/z71LVRzBm6s)

## The problem

In India, COD is 50–75% of D2C orders and 25–40% of COD parcels come back, against under
2.5% for prepaid. Each return costs about ₹215 in freight and packing. Couriers also mark
"customer not available" without visiting; the odds of a return climb from about 20% after
the first failed attempt to about 89% after the third. (Vendor-reported figures; sources and
caveats in the blueprint.)

## What KavachWA does

1. **Scores** each order (including an address intelligence check for missing house/flat number, landmark, and street/area) and holds risky COD orders before dispatch.
2. **Verifies** them on WhatsApp with a Meta utility template, and collects the landmark from
   a text or a Hinglish voice note.
3. **Converts** willing buyers to prepaid with a capped ₹75 UPI discount, confirmed by a
   signed Razorpay webhook.
4. **Follows up** when the buyer goes quiet: WhatsApp reminder, then a Kipps Voice AI call,
   then a human. Pending follow-ups stop the moment the buyer answers.
5. **Rescues** failed deliveries: out-for-delivery ping, NDR message, call-log screenshot
   checked by Vision AI, dispute with proof, non-Sunday reattempt.
6. **Hands off** to a person with priority, SLA and a structured brief when it should stop.

Every step updates the buyer's **Kipps contact**: stage tag, risk and flag tags, and 12
`kavach_*` custom fields.

## How KavachWA uses Kipps.AI

Kipps.AI runs every buyer-facing conversation. The KavachWA backend decides what should
happen next and enforces the guardrails.

| Kipps.AI feature | What KavachWA uses it for | Config or code |
|---|---|---|
| WhatsApp AI agent with voice notes and Vision AI | Talks to the buyer in English, Hindi, Hinglish, Tamil or Telugu (via the reply router), reads voice notes and call-log screenshots, and calls the API functions below | `kipps_config/system_prompt_whatsapp_ai.md` |
| AI agent API functions | `route_reply`, `confirm_order`, `cancel_order`, `enrich_address`, `create_upi_link`, `submit_ndr_action`, `escalate_to_ops`, each a POST to `/api/v1/tools/*` with an `X-KavachWA-Secret` header | `kipps_config/kipps_api_functions.json`, `backend/app/routers/agent_tools.py` |
| Built-in functions | Assign to Human Agent, Tag Contact, Send WhatsApp Notification | `kipps_config/kipps_api_functions.json` |
| WhatsApp utility templates | COD verification in English, Hindi, Tamil and Telugu, hold reminder, out-for-delivery ping, NDR rescue and reminder, UPI confirmation, delivery feedback | `kipps_config/whatsapp_templates.json` |
| Workflows with API/Webhook triggers | The backend starts the COD verify, follow-up, voice fallback, NDR rescue, UPI confirmed and ops alert workflows | `KIPPS_WORKFLOW_*_URL` in `.env.example` |
| Voice AI | Calls the buyer in Hinglish when WhatsApp goes quiet, can send the UPI link during the call, and reports the outcome through the post-call webhook | `kipps_config/system_prompt_voice_ai.md`, `/api/v1/webhooks/kipps-voice-complete` |
| Contacts API | Upserts the buyer on every stage change with stage, risk and flag tags and 12 `kavach_*` custom fields | `backend/app/services/kipps_crm.py`, `tools/kipps_setup.py` |
| Inbox | Escalations reach a human agent with priority, SLA and a handoff brief | `escalate_to_ops` plus Assign to Human Agent |

## Submission checklist

| Every submission must show | Where it happens | How to see it |
|---|---|---|
| Contact created or updated in Kipps with tags or custom fields | `backend/app/services/kipps_crm.py` (Contacts API upsert on every stage change) | Buyer journey tab → Kipps contact card |
| At least 1 AI action | Kipps AI agent tools in `backend/app/routers/agent_tools.py`: collect landmark, qualify, quote UPI price, route replies | Decision trail; AI bubbles in the phone view |
| At least 2 automated follow-ups | `backend/app/services/followups.py`: reminder, voice call, hold expiry, NDR nudge, feedback, SLA | Automated follow-ups panel |
| A stage change on the contact | `backend/app/services/lifecycle.py`: 11 stages, every transition recorded | Stage changes panel |
| Bonus: voice fallback | `VOICE_FALLBACK` follow-up + `/api/v1/webhooks/kipps-voice-complete` | Voice AI bubbles; compliance strip |

The compliance strip at the top of the dashboard is computed from the database
(`GET /api/v1/dashboard/compliance`); the scripted demo ends at 5 of 5.

## Run it locally

Requirements: Python 3.12, Node 20+.

```powershell
# backend
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# frontend (second terminal)
cd frontend
npm install
npm run dev        # http://127.0.0.1:5173
```

Open the dashboard and click **Run full demo (5 scenes)**. Scenes stream in over SSE:

1. **COD shield**: ₹1,899 order to a high-return Lucknow pincode, Hinglish voice note,
   landmark saved, UPI link, signed payment webhook, prepaid.
2. **Silent buyer**: reminder, Voice AI call, confirmation on the call, follow-ups cancelled.
3. **Fake-NDR rescue**: out-for-delivery ping, second failed attempt, call-log screenshot,
   dispute with proof, P1 escalation with a handoff brief.
4. **Human review and delivery**: the specialist approves, the parcel is delivered, ₹215 realized.
5. **Guardrails**: duplicate COD, STOP, dispute without proof blocked and escalated.

Tabs: **Control tower** (KPIs, decision trail, handoff queue, single-step simulators),
**Buyer journey** (the buyer's WhatsApp, Kipps contact, stage changes, follow-ups and
decisions for one order; it follows the running scene), **Analytics and ROI**.

URL options: `?tab=journey`, `?pace=2` (slower scripted demo), `?present` (no toasts, for recordings).

![Buyer journey: the buyer's WhatsApp, Kipps contact with tags and fields, stage changes and follow-ups](docs/screenshots/buyer-journey.png)

![Control tower: KPIs, live decision trail and human handoff queue](docs/screenshots/control-tower.png)

![Analytics: realized and expected savings, pincode risk, courier scorecard, ROI model](docs/screenshots/analytics.png)

## Tests

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q          # 132 tests: CRM sync, follow-ups, escalation, holdout, security, e2e, audit
cd ..
py -3.12 -m unittest discover -q                 # 87 legacy tests (Callback Desk archive)
cd frontend
npm run build                                    # type-check and production build
```

## Connect a real Kipps workspace

1. Copy `.env.example` to `backend/.env`. With the defaults nothing leaves the machine.
2. Provision or audit the Kipps workspace (zero credits; needs `KIPPS_API_KEY`):
   ```powershell
   .\tools\Invoke-KippsSetup.ps1           # dry run: checks credentials and lists what is missing
   .\tools\Invoke-KippsSetup.ps1 -Audit    # read-only audit of fields, tags, templates, agents, workflows, voicebots
   .\tools\Invoke-KippsSetup.ps1 -Apply    # creates 12 kavach_* fields and 23 tags
   ```
   The script decrypts the key from `.env.kipps.xml` (Windows DPAPI) into the process only.
3. In Kipps: create the WhatsApp templates from `kipps_config/whatsapp_templates.json`, the
   AI agent API functions from `kipps_config/kipps_api_functions.json` (header
   `X-KavachWA-Secret: <KIPPS_TOOL_SHARED_SECRET>`), and the prompts in
   `kipps_config/system_prompt_whatsapp_ai.md` and `system_prompt_voice_ai.md`.
4. Create workflows with an API/Webhook trigger and paste their URLs into the
   `KIPPS_WORKFLOW_*_URL` settings. Set the Voice AI post-call webhook to
   `<PUBLIC_BASE_URL>/api/v1/webhooks/kipps-voice-complete`.
5. Set `KIPPS_CRM_MODE=live` to enable live **Contacts API** writes (tags and custom fields).
   To enable live outbound **WhatsApp/workflow and Voice AI triggers**, configure
   `KIPPS_API_KEY` and the `KIPPS_WORKFLOW_*_URL` webhook URLs above. Both paths are gated by
   `KIPPS_SEND_ALLOWLIST`: only allowlisted phones receive live sends or live contact writes.

## Architecture

```mermaid
flowchart LR
  P[Shopify, Razorpay, Shiprocket webhooks] --> B[KavachWA backend<br/>FastAPI + SQLite]
  B -->|workflow triggers| K[Kipps WhatsApp AI agent, Flows, Voice AI]
  K -->|API tool calls, post-call webhook| B
  B -->|Contacts API: tags, custom fields| C[Kipps Contacts and Inbox]
  B -->|SSE| U[React control tower]
```

Details, data model, follow-up schedule and escalation rules: [docs/BLUEPRINT.md](docs/BLUEPRINT.md).

## Guardrails in code

* No courier dispute without media proof (call-log or SMS screenshot, voice note, call recording).
* No pincode change after dispatch; it goes to a human.
* UPI discount capped at ₹150, below the ₹215 cost of a return. Templates stay in Meta's utility category.
* STOP opts the buyer out of every message and call.
* Duplicate COD orders within 24 hours are held and flagged.
* Razorpay webhooks are HMAC-verified and applied once per event id.
* Live sends and CRM writes only reach allowlisted phones. PII is masked in evidence packs.

## Honest status (updated 26 Dec 2026)

* **Kipps workspace & live wiring (26 Dec 2026):**
  * **Contacts API:** Read-only audit confirmed valid API key (`HTTP 200`), **12/12** custom fields,
    **23/23** tags, and **1** live contact (verified live upsert with `KIPPS_CRM_MODE=live`,
    masked `+91****5825`, `HTTP 200` / `SYNCED`).
  * **Templates (10/10 Meta-approved, 24 Dec 2026):** Meta approved all 10 templates (English,
    Hindi, Tamil, Telugu). `kavachwa_cod_verify_v1` (English) was reclassified to `MARKETING`
    before approval; PR #1 updated the repo copy to stricter `UTILITY`-safe wording for optional
    resubmission (`₹0.115` utility vs `₹0.8631` marketing in India).
  * **Voice AI (`KavachWA Hinglish Support`):** Updated with valid Kipps `kavach_*` contact
    placeholders, tuned (`interrupt_min_words: 2`, `silence_prompt_delay: 8 s`, `max_duration: 90 s`),
    **6/6** custom API Functions wired with live `X-KavachWA-Secret` header matching Render, and
    post-call `webhook_url` wired to `/api/v1/webhooks/kipps-voice-complete?secret=<url-encoded>`
    (added in PR #2 because Kipps Speech Settings accepts a plain URL with no header field).
    **No phone number is connected yet** (`+91 — India` costs `500 credits/month` on Kipps).
  * **Web chat testbed (`KavachWA Web Support`):** Rebuilt from the default chat agent with
    KavachWA COD/NDR/UPI prompt, dark emerald styling, **6/6** API Functions wired with live
    `X-KavachWA-Secret`, and embedded in `frontend/index.html` (`Closed` on load) as an interactive
    **buyer chat testbed** alongside the merchant control tower (overlap and theme fixed in PR #3).
    Tested cleanly in Kipps preview.
  * **WhatsApp agent & workflows:** `Callback Desk` (`template_count: 10`, display name approved,
    quality `GREEN`, `TIER_250`) does not yet have KavachWA's 7 API functions/prompt or workflow
    campaigns wired (**0** workflow campaigns exist). Live outbound WhatsApp sends and live PSTN
    voice calls have not yet been executed end-to-end.
  * **Kipps plan & credits (26 Dec 2026):** Workspace `Personal-1578` is on the **Free** plan
    (`1` Knowledge Base allowed vs `2` leftover Kipps Flowers demo KBs after deleting the empty
    one), and `available_credits` dropped from `988.14` to **`0.00`** with `0.00` spent today
    (emailed `tech@kipps.ai` to clarify/restore).
* **Live Render demo & CI (26 Dec 2026):**
  * [PR #1](https://github.com/vikassharma270907-alt/kavachwa/pull/1),
    [PR #2](https://github.com/vikassharma270907-alt/kavachwa/pull/2), and
    [PR #3](https://github.com/vikassharma270907-alt/kavachwa/pull/3) all passed 4/4 GitHub Actions
    checks (`backend`, `frontend`, `docker`, `GitGuardian`) and are merged into `main`.
  * `kavachwa-frontend.onrender.com` and `kavachwa-backend.onrender.com` are live on Render's
    free tier (`crm_mode: "mock"`, `api_key_configured: false`, `0/6` workflow URLs,
    `tool_secret_required: true`). Live auth checks confirmed `401` on missing/wrong voice webhook
    secrets and query tokens on `/api/v1/tools/*`, and `200` on valid header and URL-encoded
    `?secret=` auth.
  * Free-tier Render uses ephemeral SQLite (resets on restart/redeploy) and sleeps after ~15 min
    idle; use Postgres with a persistent disk for production (see [docs/BLUEPRINT.md](docs/BLUEPRINT.md)).
* **What mock settings control:** `KIPPS_CRM_MODE=mock` controls Contacts API sync only; outbound
  workflow/voice triggers are gated separately by `KIPPS_API_KEY`, `KIPPS_WORKFLOW_*_URL`, and
  `KIPPS_SEND_ALLOWLIST`. Razorpay, Shiprocket, Vision AI, and voice-note transcription run in mock
  mode by default. The demo video was recorded before the 23 Dec display-name approval check.
* Savings are split into realized (₹215 on a pre-dispatch cancel or a delivery after an NDR
  rescue) and expected (UPI conversions at ₹215 × the tier's return risk minus 2.5%).

## Repository layout

| Path | Contents |
|---|---|
| `backend/` | FastAPI app, services, tests |
| `frontend/` | React + Vite + Tailwind control tower |
| `kipps_config/` | WhatsApp templates, AI agent API functions, system prompts |
| `tools/` | Kipps workspace setup script |
| `demo_pipeline/` | narration, screen recording, deck and video build (see below) |
| `docs/` | blueprint and master prompt |
| `docs/legacy_callback_desk_README.md` and root `*.py` | earlier Callback Desk prototype kept for its tests |

## How the demo video was made

`demo_pipeline/` builds the video from source:

1. `generate_voice.py`: narration from `demo_script.json` in the author's cloned voice
   (local Voicebox, LuxTTS engine), loudness-normalized and checked with local Whisper.
2. `record_clips.mjs`: Playwright records the running dashboard while each scene plays, at a
   pace matched to its narration.
3. `build_deck.py`: python-pptx builds the slides; `render_video.py` adds narration, SVG icons,
   the recordings and voice-cued animations through PowerPoint, then exports the MP4.
