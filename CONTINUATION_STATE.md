# KavachWA — Continuation State & Gap Matrix

**Last Audited:** 23 December 2026 (01:55 IST)  
**Primary Track:** Track 02 — Support & Escalation (confirmed 21 December 2026)  
**Secondary Synergy:** Track 03 — Growth (COD → Prepaid UPI conversion & D2C unit economics)  
**Submission Deadline:** 23 December 2026, 11:59 PM IST (extended from original schedule)  
**Demo Video Target:** ~3:00–3:20 (submission limit: up to 5 minutes)  
**Git Status at Root:** No `.git` repository initialized at project root yet (`kavachwa-host/` and `kavachwa-site/` contain separate sub-repos).  
**Blueprint Source Check:** `ideas(2).pdf` is absent from project root (confirmed).  
**Legacy README Archive:** Preserved verbatim at [docs/legacy_callback_desk_README.md](docs/legacy_callback_desk_README.md).

---

## 1. Completed (Verified Legacy Callback Desk — Track 02)

All existing root-level Python modules were audited (read-only) with zero `TODO`/`FIXME`/`HACK`/`XXX` markers or unimplemented stubs (the 6 `pass` lines found are standard `KeyboardInterrupt` or `log_message` silencers).

### Verified Root Modules
| Module | Lines | Responsibility |
| --- | ---: | --- |
| `auto_support.py` | 181 | Single-sender Kipps polling worker with CMS readback & reviewer ownership check |
| `confirmation.py` | 66 | Guarded customer resolution confirmation loop (`YES`/`NO` code check + CMS closure) |
| `dashboard.py` | 91 | Offline local HTTP practice dashboard (`127.0.0.1:<port>`) |
| `kipps.py` | 107 | Kipps API client wrapper (contacts search/create/patch + template send) |
| `operations.py` | 275 | Review queue server (practice & live read-only modes) |
| `routing.py` | 44 | Multilingual rule-based intent classifier (`delivery_dispute`, `human`, `stop`, `resolved`, `urgent`, `callback`) |
| `server.py` | 75 | Authenticated webhook intake server (`POST /request`) |
| `voice_bridge.py` | 87 | After-call transcript adapter (`ingest_kipps_call`, `enqueue_voice`) |
| `voice_demo.py` | 71 | Local `faster-whisper` synthetic Hinglish audio demo |
| `voice_receiver.py` | 93 | One-use local receiver for the completed `KV-VOICE-02` rehearsal |
| `workflow.py` | 100 | SQLite-backed durable queue, dedup, reminder scheduling, and escalation desk |

### Automated Test Verification
- Executed `py -3.12 -m unittest discover -v` across all 11 `test_*.py` files in root.
- **Result:** **87 / 87 tests PASSED** in `1.289s` (superset of the earlier 33-test baseline recorded in `HANDOFF.md`, including `test_auto_support.py`, `test_confirmation.py`, `test_dashboard.py`, `test_demo_evidence.py`, `test_import_dispute.py`, `test_kipps.py`, `test_operations.py`, `test_practice.py`, `test_routing.py`, `test_voice_bridge.py`, and `test_workflow.py`).
- No live Kipps messaging/calling endpoints were called during this audit (preserving ≥435 / 1,000 credits).

---

## 2. Stopped / Broken State (Left by Prior Session)

1. **Meta WhatsApp Error `131037` (Display-Name Approval Block):**
   - Per `HANDOFF.md`, earlier live tests `E` (English) and `F` (Hinglish) both generated AI replies and updated Kipps CMS fields + ownership, but outbound WhatsApp delivery failed with Meta error **`131037`** (display-name approval unconfirmed for sending number ending `6713`).
   - Final live test `G` remains blocked on explicit Meta display-name approval and existing one-send safeguards.
2. **Voice Call `KV-VOICE-02` Local Import Only:**
   - The 62-second Kipps browser call (`KV-VOICE-02`) superseded `KV-VOICE-01` via a local transcript import and one-use receiver (`voice_receiver.py`). Direct hosted webhook delivery from Kipps Voice to a public endpoint was not yet deployed or verified.
3. **Missing Blueprint v2 Multi-Tier Architecture:**
   - Prior work built the single-process Track 02 Callback Desk (`support.db`, root Python scripts).
   - At the start of this audit, the Blueprint Section 6 architecture (`frontend/`, `kipps_config/`, `docs/`, and full FastAPI backend + demo video pipeline) was missing or just being scaffolded by parallel swarm workers (`backend/` and `demo_pipeline/` directories created concurrently during build).
4. **Repository Hygiene:**
   - `.gitignore` previously ignored `.env*` without `!.env.example`, preventing a committed environment template.
   - No `.git` repo exists at project root yet; legacy `.env.*` private artifacts (including `.env.kipps.xml`, `.env.cloudflared.exe`, `.env.mic.wav`, screenshots) reside in root and must stay ignored and unprinted.
   - `KavachWA-voice.html` and `CallbackDesk-source.zip` exist in root as legacy artifacts.

---

## 3. Gap Matrix — Blueprint Section 6 + Phase 3 Upgrades

| Component / Requirement | Legacy Root State | Target Blueprint / Phase 3 State | Status |
| --- | --- | --- | --- |
| **Backend (`backend/`)** | Single-process `http.server` + `workflow.py` | FastAPI + SQLModel (5 tables: `orders`, `upi_links`, `ndr_events`, `escalations`, `agent_audit_logs`) + SSE broadcaster | In Progress (`@backend`) |
| **Risk Scoring Engine** | None (delivery disputes only) | `score_cod_order()` with pincode prefixes, incomplete address, COD thresholds, repeat-RTO phone, HIGH/MEDIUM/LOW tiers | In Progress (`@backend`) |
| **Razorpay UPI Guardrail & HMAC** | None | ₹75 instant discount (orders ≥ ₹999, strictly < ₹215 RTO cost), raw-body HMAC-SHA256 `payment_link.paid` verification | In Progress (`@backend`) |
| **Courier NDR Rescue & Sunday Shift** | None | Webhook endpoint (no banned vendor terms in path), fake-attempt dispute, Sunday → Monday reattempt shift, post-dispatch pincode change escalation | In Progress (`@backend`) |
| **Voice Webhook Callback** | One-use `voice_receiver.py` | `POST /api/v1/webhooks/kipps/voice-complete` updating `AgentAuditLog` + `Escalation` with `voice_recording_url` | In Progress (`@backend`) |
| **Kipps Config (`kipps_config/`)** | Single `voice_prompt.txt` | 4 files: WhatsApp AI prompt, Voice AI prompt, 4 Meta Utility templates JSON, 6 custom + 3 built-in API functions JSON | **Complete (`@auditor`)** |
| **Frontend Control Tower (`frontend/`)** | Basic `dashboard.html` / `operations.html` | React + Vite + TypeScript + Tailwind deep-slate Control Tower (KPI strip, 1-click simulator, live SSE decision trail, escalation dossier) | In Progress (`@frontend`) |
| **Env Template & Git Hygiene** | `.env*` blocked `.env.example` | `.env.example` with all Blueprint 6.2 keys (zero secrets) + fixed `.gitignore` (`!.env.example`, venvs, node_modules, dist) | **Complete (`@auditor`)** |
| **Documentation** | Legacy Callback Desk `README.md` | Archived verbatim to `docs/legacy_callback_desk_README.md`; submission-grade root `README.md` | **Complete (`@auditor`)** |
| **Automated Demo Video (`demo_pipeline/`)** | None | 9-slide animated `demo_deck.pptx` + Voicebox `-14 LUFS` narration + 1080p `FINAL_DEMO_VIDEO.mp4` (<3m30s) | In Progress (`@video`) |
| **Phase 3 Feature 1: Duplicate COD Velocity Detector** | None | Detects duplicate COD order from same phone/normalized address within 24h (+30 risk score) | In Progress (`@backend`, `@frontend`) |
| **Phase 3 Feature 2: Proactive Out-for-Delivery Ping** | None | Morning `kavachwa_ofd_ping_v1` Meta Utility template with "I'm Available" / "Reschedule Tomorrow" buttons + simulator route | **Config Complete (`@auditor`)**; Backend/UI In Progress |
| **Phase 3 Feature 3: Analytics & ROI Tab** | None | Pincode risk heatmap + interactive merchant ROI calculator (direct ₹215 & CAC-adjusted ₹695 math + 60-day D2C benchmark) | In Progress (`@frontend`, `@backend`) |
| **Phase 3 Feature 4: One-Click Full 6-Step Demo Orchestrator** | None | `POST /api/v1/dashboard/simulate/full-demo` running full 6-step story over live SSE with synthesized playable audio + explicit `full_demo_complete` SSE event | **Complete** |
| **Phase 4 Feature 1: Machine-Enforced Evidence Gate & DPDP Masking** | None | `backend/app/services/guardrails.py` blocks unsubstantiated fake-NDR disputes + masks PII per India DPDP Act | **Complete** |
| **Phase 4 Feature 2: SHA-256 Dispute Evidence Pack Export** | None | `GET /api/v1/dashboard/evidence-pack/{order_id}?masked=true` + 1-click **Evidence JSON** download in `EscalationDossier` | **Complete** |
| **Phase 4 Feature 3: Human-in-the-Loop Escalation Resolve** | None | `POST /api/v1/dashboard/escalations/{id}/resolve` + **Approve & Resolve** button in `EscalationDossier` | **Complete** |
| **Phase 4 Feature 4: Guardrail Telemetry & Hardened Webhooks/CORS** | Wildcard CORS / unhandled JSON parse | `GET /api/v1/dashboard/guardrails`, explicit `ALLOWED_ORIGINS`, HTTP `400` on malformed Razorpay JSON | **Complete** |

### Latest Verification (23 Dec 2026)
- `backend\.venv\Scripts\python.exe -m pytest -v backend/tests/test_e2e_workflows.py backend/tests/test_production_guardrails.py` → **13 / 13 PASSED**
- `py -3.12 -m unittest discover -q` → **87 / 87 PASSED**
- `cd frontend && npm run build` (`tsc --noEmit && vite build`) → **PASSED** (`dist/assets/index-BdhZe34k.js 208.63 kB`)
