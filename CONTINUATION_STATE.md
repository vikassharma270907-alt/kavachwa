# Continuation state

Last updated: 26 Dec 2026. Hackathon Season 2 final submission window closed 24 Dec 2026, 3:00 PM IST; demo calls expected by 27 Dec 2026.

## Done & live

* **GitHub (`vikassharma270907-alt/kavachwa`) & CI:**
  * PR #1 merged (`a20ca19`): localized COD templates, Docker template bundle, Tamil/Telugu prompt guidance, `UTILITY`-safe EN copy, `AUTO_SEED_DEMO_ON_STARTUP`, and GitHub Actions CI (`backend`, `frontend`, `docker`, `GitGuardian`).
  * PR #2 merged (`23ce418`): query-param auth (`?secret=` / `?token=`) on `/api/v1/webhooks/kipps-voice-complete` (keeping `/api/v1/tools/*` header-only), regression tests, `system_prompt_voice_ai.md` `kavach_*` variable sync, embedded Kipps Web Support widget in `frontend/index.html`, and WCAG contrast polish.
  * PR #3 merged (`9ff2c4f`): cleared Kipps widget overlap on desktop/mobile (`Save settings`, handoff queue, buyer journey, mobile main), fixed `OrderTimeline` collapse, moved toast left, and replaced opaque blue launcher icon with KavachWA emerald `#10B981`.
* **Render (`kavachwa-frontend` + `kavachwa-backend`):**
  * Live on `main`; backend `/api/v1/health` and `/api/v1/dashboard/kipps-status` return `200` (`crm_mode: "mock"`, `tool_secret_required: true`).
  * Auth verified live: `401` on missing/wrong voice webhook secrets and query tokens on `/api/v1/tools/*`; `200` on valid `X-KavachWA-Secret` header and URL-encoded `?secret=` query auth.
* **Kipps.AI (`Personal-1578`):**
  * **12/12** custom fields, **23/23** tags, **1** verified live contact upsert (23 Dec).
  * **10/10** WhatsApp templates **approved by Meta** on 24 Dec 2026 (`kavachwa_cod_verify_v1` EN reclassified to `MARKETING` prior to approval; revised wording ready in repo).
  * **`KavachWA Hinglish Support` (Voice Agent):** Prompt updated with valid `kavach_*` placeholders, tuned (`interrupt_min_words: 2`, `silence_prompt_delay: 8 s`, `max_duration: 90 s`), **6/6** custom API Functions wired with live `X-KavachWA-Secret` header matching Render (`escalate_to_ops.summary_dossier` `required: true`), and `webhook_url` wired with URL-encoded `?secret=`.
  * **`KavachWA Web Support` (Chat Agent, buyer testbed):** Renamed from default timestamp bot, styled dark emerald (`Closed` on load), updated prompt, **6/6** custom API Functions wired with live `X-KavachWA-Secret`, embedded in `frontend/index.html`, and smoke-tested in Kipps preview.
  * Emailed `tech@kipps.ai` on 26 Dec 2026 regarding `available_credits` dropping from `988.14` to `0.00`, Free-plan KB cap (`1` allowed vs `2` remaining demo KBs after deleting the empty one), and `+91` phone number price mismatch (`500` vs `540 credits/month`).

## Open / waiting on author

* Confirm Google Forms receipt with `tech@kipps.ai` and send the Rule 8 bug/security report draft.
* Resolve the Render **Payment failed** RBI invoice banner to avoid service disruption.
* Await Kipps reply on restoring credits (`available_credits: 0.00`) and `+91` phone number (`500 credits/month`), or connect a BYO SIP trunk (Twilio/Plivo/Exotel).
* Free-plan KB limit blocks creating `KavachWA COD & Delivery Policy` while 2 Kipps Flowers demo KBs remain.
* Configure WhatsApp agent (`Callback Desk`) with KavachWA's 7 API functions/prompt and create the 6 workflow campaigns (`0` exist yet) for a live end-to-end WhatsApp run.
* Rotate `KIPPS_TOOL_SHARED_SECRET` in Render after the demo (it was pasted in chat during setup).

## How to resume

Read `docs/MASTER_PROMPT.md` (steps and guardrails) and `docs/BLUEPRINT.md` (behaviour).
