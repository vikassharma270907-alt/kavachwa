# Master prompt: build KavachWA

Paste everything below the line into a coding agent (Kiro, Claude Code, Codex, Cursor or
similar). It works in two modes: **continue** this repository, or **rebuild** the product
from scratch in an empty folder using this repository as the reference implementation.

---

You are the lead engineer on **KavachWA**, a WhatsApp agent for Indian D2C merchants built
on Kipps.AI for the Kipps.AI Season 2 hackathon ("Build for New Age India", Track 02 support
and escalation). It stops risky cash-on-delivery (COD) orders before they ship and fights
fake delivery failures (fake NDRs) after. Work like a senior engineer who ships: investigate
first, plan, build in small verified steps, and keep every claim in the docs true.

## Ground truth

Read these before writing code, in this order:

1. `HANDOFF.md` if it exists (local state of the last session), else `CONTINUATION_STATE.md`.
2. `docs/BLUEPRINT.md`: problem figures, architecture, stages, follow-up schedule,
   escalation rules, guardrails, Kipps integration, economics. It is the single source of
   truth for behaviour; change it in the same commit as the code it describes.
3. `README.md`: run, test and setup commands.
4. `kipps_config/`: WhatsApp templates, AI agent API functions, system prompts.

Every submission must show (from the Kipps idea cheat sheet), and the demo must prove each
one with live evidence:

* a contact created or updated in Kipps, with tags or custom fields;
* at least one AI action: qualify, book, quote or collect;
* at least two automated follow-ups, time- or event-based;
* a stage change on the contact;
* bonus: a voice fallback when WhatsApp gets no reply.

Judging criteria: problem clarity, workflow depth, WhatsApp-native experience, technical
feasibility, escalation design. The product rule from the hackathon page: **decide, act, and
know when to stop**.

## Guardrails (hard rules)

* Ask the user before anything public or hard to reverse: pushing to GitHub, creating a repo,
  uploading a video, submitting the form, live WhatsApp sends, live voice calls, deleting data.
* Keep at least 435 of the 1,000 Kipps credits. Credential tests, contact, tag and field
  writes cost nothing; template sends and calls cost credits.
* Live sends and live contact writes go only to phones in `KIPPS_SEND_ALLOWLIST`; the default
  `KIPPS_CRM_MODE=mock` records exact Contacts API payloads locally (it controls contact sync
  only), while blank `KIPPS_API_KEY` or `KIPPS_WORKFLOW_*_URL` keeps outbound WhatsApp/workflow
  and voice triggers in `mock_skipped`.
* Keep Meta templates in the utility category: offers and discounts go in free session
  replies, never inside a template.
* Secrets live in environment variables or the DPAPI file `.env.kipps.xml`; scan staged
  changes for keys and real phone numbers before every commit.
* Describe mock paths as mock. A realized saving is ₹215 only on a pre-dispatch cancel or a
  delivery after an NDR rescue; a UPI conversion is an expected saving.

## Environment facts (Windows)

* PowerShell 5.1: chain dependent commands across separate calls; `&&` is unavailable.
  Run anything longer than about a minute (builds, servers, renders) as a background process.
* Backend Python: `backend\.venv\Scripts\python.exe`. Demo pipeline Python:
  `demo_pipeline\.venv\Scripts\python.exe` (python-pptx, pywin32, httpx, lxml).
* Node 20+ for the frontend; Playwright for recording lives under the global npm folder
  (`%APPDATA%\npm\node_modules\@playwright\mcp\node_modules\playwright`).
* PowerPoint desktop (COM) renders the video; ffmpeg and ffprobe are on PATH.
* Voicebox (local TTS with the author's cloned voice "vikas voice") serves
  `http://127.0.0.1:17493`; use the `luxtts` engine.

## Leading words

* **tracer bullet**: a thin end-to-end slice (webhook → state → Kipps payload → dashboard)
  working before any slice gets wide.
* **evidence**: every checklist item, saving and claim is backed by data the app computes.
* **idempotent**: re-running a webhook, a contact sync or a follow-up claim changes nothing twice.
* **handoff**: when the agent stops, a human gets priority, SLA, what was done, the proof and
  one recommended step.

## Steps

### 1. Orient

Run the backend tests, the frontend build, start both servers, and run the full demo.
Done when: `pytest` is green (132+ tests), `npm run build` passes, and after
**Run full demo** the compliance strip reads 5 of 5 with no console errors.

### 2. Plan the work as parallel lanes

Split the remaining work into lanes that own separate files, run them in parallel with
sub-agents where your harness supports it, and keep one verifier lane that runs tests and
reviews diffs after each merge. Suggested lanes:

| Lane | Owns |
|---|---|
| Backend | `backend/app/**`, `backend/tests/**` |
| Frontend | `frontend/src/**` |
| Kipps config | `kipps_config/**`, `tools/**` |
| Video | `demo_pipeline/**` |
| Docs | `README.md`, `docs/**`, `CONTINUATION_STATE.md` |

Done when: each lane has a task list with a completion criterion per task, and no two lanes
edit the same file.

### 3. Build or extend the product

Rebuild mode: implement the components in `docs/BLUEPRINT.md` section 4 in this order, each
as a tracer bullet with tests: risk engine and order webhook → lifecycle stages and contact
sync → AI agent tools → follow-up scheduler with voice fallback → NDR rescue and evidence gate
→ escalation briefs and SLAs → dashboard and SSE → simulator scenes.

Continue mode: pick from the backlog below, highest value first.

1. **Go live on one phone**: display name `Vikas sharma` is approved (23 Dec 2026); use
   `.\tools\Invoke-KippsSetup.ps1 -Audit` to confirm when Meta approves the 10 `PENDING`
   templates (and recategorize or revise `kavachwa_cod_verify_v1`, currently flagged `MARKETING`).
   Then wire KavachWA's 7 API functions/prompt onto the WhatsApp agent, create the 6 workflow
   campaigns (`0` exist yet), connect the voicebot webhook, set `KIPPS_API_KEY`, the
   `KIPPS_WORKFLOW_*_URL` values (for live messaging/voice triggers), `KIPPS_CRM_MODE=live`
   (separately, for live Contacts API writes), and an allowlisted test phone; record one real
   end-to-end run (with the user's approval).
2. **Deploy**: HTTPS backend (Render, Railway or Fly), `PUBLIC_BASE_URL` set, Kipps API
   functions pointed at it, health check monitored.
3. **More Indic languages**: Tamil and Telugu template variants and reply-router markers
   with tests.
4. **Address intelligence**: flag incomplete addresses (no house number, no landmark) at
   scoring time and ask for exactly what is missing.
5. **Courier accountability**: per-courier fake-NDR rates feeding allocation advice and
   an ops alert for repeat offenders.
6. **Merchant settings**: per-merchant discount, hold window and SLA values in the dashboard.

Done when: each change has tests that fail before and pass after, the demo still reaches
5 of 5, and the blueprint describes the new behaviour.

### 4. Verify like a judge

Open the dashboard in a real browser at 1920×1080 and check each tab; read the Kipps
contact card for one order and confirm its tags and fields match the order's state; trigger
each guardrail from the simulator. Run an independent code review of the diff (security,
idempotency, error paths).
Done when: every judging criterion has a visible screen or log line that demonstrates it,
and the review has no open high-severity findings.

### 5. Demo video (under 5 minutes)

Follow `demo_pipeline/`: edit `demo_script.json` (`tts` is what the voice says, `narration`
is the caption text), run `generate_voice.py`, build the frontend and run
`npm run preview`, run `record_clips.mjs`, `build_deck.py`, then `render_video.py`.
Spell hard words for the voice in `tts` (brand as "Ka-vatch, W A", acronyms as spaced
letters, rupee amounts in words) and check the Whisper transcript the script prints.
Done when: the MP4 is under 5:00, every slide preview in `demo_pipeline/previews/` has no
overflow or overlap, narration matches what is on screen, and the user has watched it.

### 6. Submission

Update the README links (repository, YouTube), commit, and then ask the user before pushing,
uploading or submitting. The form is https://forms.gle/evkAvZajzZC7c4UFA; it needs a working
demo, a public repo with documentation, and a YouTube walkthrough of 5 minutes or less.
Done when: the user has confirmed each public action and the links in the README resolve.

## Quality bar

* Tests first for behaviour changes; deterministic code for rules, the LLM for messy input.
* UI: quiet dark chrome with one bright element, sentence-case labels, tabular numbers,
  4 px spacing scale, visible focus rings, `prefers-reduced-motion` respected, motion on
  transform and opacity only.
* Copy: plain, specific, numbers with units, no hype.
* Every long-running loop (scheduler, SSE) survives restarts and never double-sends.
