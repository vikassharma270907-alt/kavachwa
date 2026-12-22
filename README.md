# KavachWA — Autonomous COD RTO Shield & Fake-NDR Rescue

> **Kipps.AI New Age India Hackathon (Season 2)**  
> **Primary Track:** **Track 02 — Support & Escalation** (confirmed 21 Dec 2026)  
> **Secondary Synergy:** **Track 03 — Growth** (COD → Prepaid UPI conversion & D2C unit economics)  
> **Demo Video:** [`demo_pipeline/FINAL_DEMO_VIDEO.mp4`](demo_pipeline/FINAL_DEMO_VIDEO.mp4) *(target ~3:00–3:20 · limit 5:00)*

**KavachWA** stops India's ₹695-per-parcel Cash-on-Delivery (COD) Return-to-Origin (RTO) bleed using **guardrailed deterministic backend rules** paired with **Kipps.AI WhatsApp Flow, bilingual EN/HI/Hinglish WhatsApp AI, Vision AI screenshot inspection, Voice AI fallback, and Inbox Human Escalation**.

---

## 4-Tier Guardrailed Architecture

```mermaid
flowchart LR
  subgraph T1["Tier 1 — Channels (Kipps.AI)"]
    WA["WhatsApp Utility Templates\n& Interactive Flows"]
    WAI["WhatsApp AI + Vision AI\n(EN / HI / Hinglish)"]
    VAI["Voice AI Fallback\n(Sarvam / Deepgram)"]
    INB["Kipps Inbox\n(Human Takeover)"]
  end

  subgraph T2["Tier 2 — Guardrail Engine (FastAPI)"]
    RISK["Risk & Duplicate\nVelocity Scorer"]
    TOOLS["6 Flat API Tools\n(/api/v1/tools/* · <3s)"]
    WH["Signed Webhooks\n(Razorpay HMAC · Courier · Voice)"]
    SIM["1-Click 6-Step\nDemo Orchestrator"]
  end

  subgraph T3["Tier 3 — State & Audit (SQLite)"]
    DB[("kavachwa.db\norders · upi_links · ndr_events\nescalations · agent_audit_logs")]
  end

  subgraph T4["Tier 4 — Control Tower (React + SSE)"]
    CT["Control Tower\n(KPIs · Trail · Dossier)"]
    ROI["Analytics & ROI\n(Heatmap · Calculator)"]
  end

  WA --> TOOLS
  WAI --> TOOLS
  VAI --> WH
  TOOLS --> RISK --> DB
  WH --> DB
  SIM --> DB
  DB -->|Live SSE| CT
  DB -->|Live SSE| ROI
  TOOLS -.->|Smart Escalation| INB
```

---

## 6-Step Autonomous Workflow + 4 Phase 3 Upgrades

1. **High-Risk COD Screening** — Deterministic risk scoring flags Tier-3 high-RTO pincodes (`+30`), incomplete addresses (`+25`), high-value COD (`₹1,899` `+20` → **`75/100 HIGH`**), and repeat-RTO phones (`+25`), placing orders on `HOLD_PENDING_VERIFY`.
2. **Hinglish Address Read-Back** — Meta Utility template `kavachwa_cod_verify_v1` triggers WhatsApp AI to capture missing landmarks (text or voice notes) and confirm the enriched address before dispatch.
3. **Margin-Protected UPI Conversion** — Offers an instant **₹75 discount** strictly on orders `>= ₹999` (never exceeding the `₹215` direct RTO freight loss). Raw-body **HMAC-SHA256** verification on Razorpay `payment_link.paid` converts the order to `PREPAID_CONVERTED`.
4. **Proactive Delivery Ping & Fake-NDR Rescue** — Morning `kavachwa_ofd_ping_v1` confirms buyer availability. On Courier Attempt-2 `CUSTOMER_NOT_AVAILABLE`, buyers can dispute `"Nobody Came"` and upload a **call-log screenshot** inspected by **Kipps Vision AI**. Sunday reattempts auto-shift to **Monday**.
5. **Voice AI Fallback (2-Min Unresponsive)** — Outbound Hinglish Voice AI call via Sarvam/Deepgram with mid-call WhatsApp UPI link dispatch and `POST /api/v1/webhooks/kipps/voice-complete` recording playback inside the Control Tower.
6. **Mandatory Smart Escalation** — Attempt-2 fake-NDR disputes or post-dispatch pincode changes automatically invoke `escalate_to_ops` + Kipps **Assign to Human Agent**, surfacing a full dossier (Vision proof, dispute ticket ID, audio player, Kipps Inbox link).

### Phase 3 Upgrade Features
- **Duplicate & Prank COD Velocity Detector** — Flags a second COD order from the same phone or normalized address within 24 hours (`+30` risk score) before warehouse dispatch.
- **Proactive Out-for-Delivery Ping** — Sends `kavachwa_ofd_ping_v1` with quick-reply buttons (`"I'm Available"` / `"Reschedule Tomorrow"`).
- **Analytics & ROI Tab** — Live pincode risk heatmap plus an interactive merchant ROI calculator anchored to the 60-day D2C benchmark.
- **One-Click Full 6-Step Demo Orchestrator** — `POST /api/v1/dashboard/simulate/full-demo` runs the complete end-to-end story over live SSE with synthesized playable audio (`/api/v1/dashboard/demo-audio.wav`).

---

## Verified Unit Economics & ROI

Modeled for a **10,000 orders/month** Indian D2C brand (65% COD share = 6,500 COD orders/mo, ₹1,500 AOV, 12 pp RTO reduction from 30% → 18%):

| Metric | Value | Notes |
| --- | ---: | --- |
| **Direct RTO Loss (Freight + Packaging)** | **₹215 / parcel** | Reverse logistics, double handling, repacking |
| **CAC-Adjusted RTO Loss** | **₹695 / parcel** | Direct ₹215 + wasted acquisition & margin drag |
| **Prepaid UPI Discount Cap** | **₹75 / order** | Strictly gated to orders `>= ₹999` (`< ₹215` guardrail) |
| **Meta Utility Template Rate (India)** | **₹0.115 / msg** | vs `₹0.8631 / msg` Marketing (**86.7% cheaper**) |
| **Blended Verification Cost** | **₹0.73 / verification** | Utility templates + AI turns (**95% cheaper** than `₹15` manual calls) |
| **Net Monthly Direct Cash Surplus** | **₹1.53L / mo** | Cash uplift vs manual calling baseline |
| **Net Monthly CAC-Adjusted Uplift** | **₹4.30L / mo** | Full P&L impact at 10k orders/mo |
| **60-Day D2C Benchmark (Delhi NCR Footwear)** | **34.2% → 19.1% RTO** | Prepaid share lifted **26% → 44%** |

### Kipps Credit Survival Plan
- Zero-credit verification via `GET https://api.kipps.ai/tenant/credential-test/`
- All automated tests, local demos, and screenshots run in **safe mock mode** (`RAZORPAY_MOCK_MODE=true`, `MOCK_COURIER_MODE=true`)
- **Reserved Balance:** **≥435 / 1,000 Kipps credits** protected for live judge verification

---

## Kipps.AI Dashboard Setup

All ready-to-import prompts, templates, and function schemas live in [`kipps_config/`](kipps_config/):

1. **WhatsApp AI Agent Prompt:** Paste [`kipps_config/system_prompt_whatsapp_ai.md`](kipps_config/system_prompt_whatsapp_ai.md).
2. **Voice AI Fallback Prompt & Tuning:** Paste [`kipps_config/system_prompt_voice_ai.md`](kipps_config/system_prompt_voice_ai.md) (`Min Endpointing: 0.5s`, `Interrupt Min Words: 2`, `Silence Prompt: 8s`, `Max Duration: 90s`).
3. **Meta UTILITY Templates:** Submit all 4 templates from [`kipps_config/whatsapp_templates.json`](kipps_config/whatsapp_templates.json):
   - `kavachwa_cod_verify_v1`
   - `kavachwa_ofd_ping_v1`
   - `kavachwa_ndr_rescue_v1`
   - `kavachwa_upi_confirmed_v1`
4. **API Functions:** Register the **6 custom functions** (`${PUBLIC_BASE_URL}/api/v1/tools/*`, `<3s` timeout, flat `ok: bool` response) and **3 built-in functions** (`Assign to Human Agent`, `Tag Contact`, `Send WhatsApp Notification`) from [`kipps_config/kipps_api_functions.json`](kipps_config/kipps_api_functions.json).
5. **Environment:** Copy [`.env.example`](.env.example) to `.env` and fill real keys only when switching out of mock mode.

---

## Local Run Instructions

### 1. Backend (FastAPI + SQLite + SSE)
```powershell
py -3.12 -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### 2. Frontend (React + Vite Control Tower)
```powershell
cd frontend
npm install
npm run dev -- --host 127.0.0.1 --port 5173
```
Open `http://127.0.0.1:5173/` and click **Run Full 6-Step Demo** to watch all 4 Control Tower zones update live over SSE.

### Phase 4 Winner-Inspired Production Upgrades (Guardrails & HITL)
- **Machine-Enforced Evidence Gate** (*inspired by DataHub Project Blackbox Grand Prize*) — `backend/app/services/guardrails.py` blocks unsubstantiated fake-attempt courier disputes lacking verifiable call-log/SMS screenshot or voice proof (`MISSING_VERIFIABLE_PROOF`, `EVIDENCE_GATE_BLOCKED`).
- **Tamper-Evident SHA-256 Dispute Evidence Pack (DPDP-Masked)** — `GET /api/v1/dashboard/evidence-pack/{order_id}?masked=true` exports a canonical SHA-256 checksummed JSON bundle formatted for courier disputes with India DPDP Act phone/address masking (`+9198****4200`), downloadable in 1 click from the Escalation Dossier.
- **Human-in-the-Loop Escalation Resolution** (*inspired by Microsoft Agent Academy & Kipps Floris AI*) — `POST /api/v1/dashboard/escalations/{escalation_id}/resolve` closes the Track 02 loop directly inside `EscalationDossier` (`Approve & Resolve` → updates order state & broadcasts live SSE audit log).
- **Live Guardrails Telemetry & Hardened Webhooks/CORS** — `GET /api/v1/dashboard/guardrails`, strict JSON validation on Razorpay webhooks (clean HTTP `400` on malformed payloads), explicit `full_demo_complete` SSE emission, and env-configurable `ALLOWED_ORIGINS` CORS (no wildcard credentials).

### 3. Automated Tests
```powershell
# Backend E2E + Phase 4 Guardrail test suite (13 tests, isolated temp SQLite, zero live Kipps calls)
backend\.venv\Scripts\python.exe -m pytest -v backend/tests/test_e2e_workflows.py backend/tests/test_production_guardrails.py

# Legacy root Callback Desk test suite (87 tests)
py -3.12 -m unittest discover -v
```

### 4. Demo Video Pipeline (`demo_pipeline/`)
```powershell
py -3.12 -m venv demo_pipeline\.venv
demo_pipeline\.venv\Scripts\python.exe -m pip install python-pptx pywin32 pillow httpx
demo_pipeline\.venv\Scripts\python.exe demo_pipeline\generate_voice.py
demo_pipeline\.venv\Scripts\python.exe demo_pipeline\generate_deck.py
demo_pipeline\.venv\Scripts\python.exe demo_pipeline\render_video.py
```
Outputs `demo_pipeline/demo_deck.pptx` and `demo_pipeline/FINAL_DEMO_VIDEO.mp4` (1920×1080, 30fps, H.264/AAC).

---

## Legacy Callback Desk Archive

The earlier Track 02 single-process Callback Desk documentation (including `auto_support.py`, `operations.py`, `voice_bridge.py`, and the `KV-VOICE-02` rehearsal) is preserved verbatim at [`docs/legacy_callback_desk_README.md`](docs/legacy_callback_desk_README.md). Audit findings and the Blueprint gap matrix are tracked in [`CONTINUATION_STATE.md`](CONTINUATION_STATE.md).
