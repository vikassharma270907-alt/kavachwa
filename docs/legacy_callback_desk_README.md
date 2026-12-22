# KavachWA | Track 02 — Support and Escalation

## Review queue

Run `python operations.py` for isolated practice. Select Confirm assignment and Start review. Enter a customer-facing outcome, preview the Hinglish message and simulate the request. Choose No to return the case to Needs review. Propose a revised outcome and choose Yes to close. Restart practice resets this in-memory session across tabs.

### Live review on the trusted Windows workstation

Run `.\Start-Operations.ps1` alongside the single-sender worker. The dashboard reads support.db and verifies the existing Kipps owner and three CMS fields. Local assignment confirmation records the existing reviewer and does not authenticate the person clicking. The loopback URL is accessible to other users on this computer. Keep it private. The browser refreshes every ten seconds. Active field checks are cached for up to one minute and rechecked before reviewer changes.

**Default mode keeps messaging and CMS closure disabled.** The final WhatsApp test allowance does not authorize a separate resolution message. After explicit approval for the sender, recipient and test, Meta name approval, and approval of the exact three-variable WhatsApp template, restart the updated worker and use `.\Start-Operations.ps1 -ApprovedTemplate NAME`. Keep only one operator server running. Use the current assigned staff name with -Reviewer if needed. The template body must match the preview.

> KavachWA update: {{1}} Kya issue solve ho gaya? Reply YES {{2}} ya NO {{3}}.

The reviewer sends one single-line outcome of up to 500 characters with a fresh code repeated twice. A successful request indicates submission only. An uncertain send is held for manual investigation without automatic resend. The dashboard polls the authorized WhatsApp chat every 15 seconds in enabled mode, including for voice cases with the same verified WhatsApp contact. A new customer reply must contain exactly YES, HAAN, हाँ, NO, NAHI or नहीं followed by the current code. New disputes and opt-outs take priority. A positive reply triggers a guarded CMS update of request_stage to Closed and readback before local closure. Other fields remain intact. History and response identifiers stay in support.db. Only the status is synced to Kipps. Stop the server with Ctrl+C.

Live transport, template substitution and CMS closure have been tested with simulated provider responses only. The live dashboard was verified with read-only access. No hosted voice webhook or courier action is implied.

## Hinglish voice fallback

**21 December 2026 · KV-VOICE-02** A 62-second Kipps browser call using synthetic Hinglish speech produced a matching caller transcript and Hinglish agent response. The caller turn was imported locally. The worker verified the live request ID, transcript, Delivery review stage and existing owner. One review remains open. Direct hosted webhook delivery remains unverified. The one-use local receiver is specific to this completed rehearsal. Do not replay it against a live contact.

On 20 December 2026 the synthetic audio case KV-VOICE-01 superseded WhatsApp test F. The local recognizer rendered the Hinglish complaint in English. The existing worker verified the three live Kipps fields, contact owner and one open Delivery review task. The owner was already assigned. No human acknowledgement was observed.

Kipps hosts a private KavachWA Hinglish Support agent with the instructions in voice_prompt.txt, Hindi Sarvam Saaras v3, Gemini 3.1 Flash Lite and Alloy. Two browser simulations were pending at inspection. The second followed a correction to the saved persona. The earlier scripted simulations were separate from the browser call. The sample reply is a prerecorded illustration.

### Run the synthetic audio sample

From the project directory, use Python 3.12 with uv on Windows. The first model download requires internet. Later recognition runs locally.

~~~powershell
uv venv --python 3.12 .venv-voice
uv pip install --python .venv-voice/Scripts/python.exe faster-whisper==1.2.1 numpy==2.5.4
.venv-voice/Scripts/python.exe -c "from faster_whisper import WhisperModel; WhisperModel('tiny', device='cpu', compute_type='int8')"
.venv-voice/Scripts/python.exe -X utf8 voice_demo.py
python -m unittest test_voice_bridge
~~~

The default command shows recognition and routing only. The tests exercise the queue against a temporary database. The original authorized live run used --live and --reviewer with the private authorization environment and the existing single worker. The command restricts writes to the fixed sample and previous verified test F. Reusing the case ID only checks the existing result. Do not start a second worker. Keep the original WAVs unchanged. The optional fixtures command requires gTTS 2.5.4 and ffmpeg and submits only the two fixed public scripts for synthesis.

For [Kipps after-call transcripts](https://docs.kipps.ai/voice-agent/speech-settings), voice_bridge.ingest_kipps_call accepts a dedicated SQLite connection, verified caller, trusted call ID and transcript payload. It discards agent turns and ignores recording links. A trusted gateway must authenticate the event and bind the sender and stable ID before calling this adapter. No public webhook is deployed. The demo uses a local WAV and the same queue. The updated worker can process an eligible queued voice dispute even when WhatsApp polling fails.

A customer asks for a call on WhatsApp. The desk turns that message into an owned task, keeps the latest request on the Kipps contact and checks back twice if the customer permits it. A supervisor can see requests that need intervention.

**Live results, 20 December 2026** The English test received an AI response on WhatsApp. Both the English and Hinglish disputes automatically updated the three Kipps contact fields and opened local review tasks. Only the latest task remains open. Test E produced English text for a Hinglish input. After the prompt revision, test F generated a Hinglish reply and the worker verified the configured staff owner in Kipps Contacts. WhatsApp blocked both replies with 131037. Meta showed the number as connected with high quality, but display-name approval remains unconfirmed.

The worker polls Kipps independently of the AI response. A verified CMS record does not establish WhatsApp delivery. Check the reply's delivery status in Kipps and confirm receipt on the test device. If 131037 appears, check display-name approval for the exact sending number before retesting.

## KavachWA automatic escalation

Use a dedicated test number and one consenting sender with an existing Kipps conversation and contact. In the Kipps Inbox, open the gear beside Conversations. Check Automatic Reply Settings for the linked number and any manual conversation override. The number-wide switch affects all chats and may consume credits. The agent handles WhatsApp replies independently of the Python worker.

Set KIPPS_AUTHORIZATION, KIPPS_AGENT_UUID, KIPPS_REVIEWER (exact unique Kipps staff name) and KIPPS_TEST_PHONE (sender in E.164 format) privately in the process environment. From the project folder run `python -u auto_support.py`. Use one worker only. Never run the importer or support server against the same database at the same time.

On Windows, `.\Start-Support.ps1` can also start the worker using an existing private .env.kipps.xml SecureString under the same Windows account. Never distribute that file.

On the first run the worker records the latest existing message time. Wait for the ready message before sending a new dispute. The worker checks the selected conversation every eight seconds plus network time, ignores agent replies and uses the original WhatsApp message ID for duplicate detection. The latest disputed delivery in a batch supersedes earlier open work. STOP takes precedence. A changed contact, unrelated case or sender mismatch blocks writing. Keep support.db private and retain it across restarts.

Run `python inspect_desk.py --support` in another terminal. An open Delivery review task with step verified means the CMS readback matched the inbound message ID, text and stage. For new disputes the automatic worker also assigns the Kipps contact and verifies the owner. Another owner blocks reassignment. The task stays local. Contact ownership does not prove Inbox routing or human acknowledgement. Check the actual WhatsApp chat for the agent reply. The worker never sends outbound messages.

This is a single-sender demo. Keep the computer awake and connected. Use Ctrl+C to stop a foreground worker. Polling reads the latest conversation window and can miss older messages after extended downtime.

## Optional manual dispute import

For an isolated test sender with an existing Kipps contact, use the same private KIPPS_AUTHORIZATION and KIPPS_AGENT_UUID settings described below. Stop any other worker using support.db first. Run `python import_dispute.py` and enter the sender in E.164 format and the exact inbound dispute. This reads the matching agent conversation and writes three CMS fields for that contact. Use only a consenting test sender. Do not share the database or terminal recording containing customer details.

Run `python inspect_desk.py --support` to see the local review task. Verified means the provider message ID, text and stage match Contacts. The importer sends no messages and assigns no Kipps staff member. It deliberately rejects ambiguous matches, newer inbound messages and unrelated cases. An empty template agent list alone does not rule out inbound traffic.

## Open the offline dashboard

Extract the source ZIP and open a terminal in the directory containing this README. Use Python 3.10 or later with SQLite. No install step or credentials are needed.

```powershell
python dashboard.py
```

Open the printed `http://127.0.0.1:<port>/` address in Chrome. The port changes each time. Keep the terminal running. Opening dashboard.html directly skips the Python server. Use Ctrl+C in the terminal to stop it.

The dashboard uses the same local rules and in-memory workflow as practice.py. All tabs on this server share one fictional customer. Refreshing preserves the session. **Reset session** clears it, including the opt-out. The timeline displays the 50 most recent events, newest first. Use fictional details only.

### Rehearse a callback

1. Choose **Same-day callback**, check **Customer agreed to two reminders** and click **Process request**. The priority desk gets one open task.
2. Click **Replay same ID**. Duplicates increases to one and open tasks stays at one. Processing the same text again with **Process request** creates a new ID.
3. Click **Next reminder**. The clock advances to +5 minutes and one preview appears. Click **Close task**. Open tasks falls to zero and the second reminder is cancelled.
4. Reset and repeat with both previews. The second appears at +65 minutes. The callback stays open until it is closed or superseded.
5. Try **Simulate STOP** on an open request. Reminders and new submissions are disabled for this session. Reset before trying a new scenario.

Permission applies to one request. With the box unchecked, a callback opens without reminders. A supervisor request goes to human review. Hindi and Hinglish samples exercise local text matching. The dashboard sends no messages and makes no calls to external services.

### Verification

On December 20, 2026, desktop Chrome checks covered processing, duplicates, permission, previews, closure, opt-out, reset, escalation and multilingual examples. The offline suite passed 33 tests, including seven dashboard tests. The suite uses simulated provider responses. To repeat the checks, run `python -m unittest discover -v` and `python -m compileall -q .`. With Node.js and Pyright installed, also run `node --check dashboard.js` and `pyright *.py`. The dashboard tests deliberately exercise 400, 403 and 404 responses.

## Try a disputed delivery

Run `python dashboard.py` and open the printed loopback URL. Submit a same-day callback with reminder permission. Then choose a disputed delivery example in English, Hindi or Hinglish and process it. The latest report replaces the callback, cancels pending reminders and creates one **Delivery review** task. Replay the message to check duplicate suppression.

This adapts the KavachWA delivery dispute scenario from the New Age India blueprint to the [Season 2 support track](https://www.kipps.ai/hackathon/new-age-india-2026). A customer report is unverified. A reviewer should compare it with the courier record and agree on a time before requesting another attempt. No courier lookup, rebooking or savings calculation happens here.

The agent can send `delivery_dispute` as the intent. Forward the original report, never promise a retry, and use `stop` for opt-outs. The server also checks for explicit delivery context and phrases such as “nobody came” before scheduling reminders. These rules cover selected phrases only. As with other tasks, a newer request from the same phone supersedes the review. There is no separate order history.

## Try a conversation offline

Run `python practice.py` and type **Please call me today**. Enter **y** to simulate explicit permission for reminders. Enter **/replay** to show duplicate suppression, **/next** for the first preview, then **/close** and **/next** to show that completion cancels the second reminder. For both previews, use **/next** twice before closing. Try **STOP** to block future reminders for the session.

This exercise uses local text rules and one fictional contact. No model, account, network or persistent database is involved. Closing a task here affects only the practice session. Use **/quit** to exit.

## Run the walkthrough

Python 3.10+ with SQLite. No packages, tokens or credits required.

```powershell
python -m unittest -v
python demo.py
```

The replay uses sample.json and an in-memory CMS. It supplies a simulated agent decision, replays the same message ID and advances the clock. Expect one open priority task, Received → Priority desk and two distinct outbound previews at 301 and 3901 seconds. Each run starts fresh.

```mermaid
flowchart LR
  A[WhatsApp AI Agent] -->|POST /request| B[(SQLite inbox)]
  B -->|Search + create or update| C[Kipps Contacts]
  C --> D{Agent intent}
  D -->|Standard or urgent| E[Callback task]
  D -->|Human requested| F[Supervisor task]
  D -->|Disputed attempt| R[Delivery review]
  R --> H
  D -->|Resolved or STOP| G[Cancel reminders]
  E --> H[Sync stage]
  F --> H
  G --> H
  H -->|Consenting callbacks only| I[Agent template 1]
  I -->|No newer request| J[Agent template 2]
  I -->|Uncertain send| K[Manual review]
```

## Try the HTTP sandbox

In PowerShell, from this directory, run each line. The job stays local.

```powershell
$env:WEBHOOK_TOKEN = python -c "import secrets; print(secrets.token_urlsafe(32))"
$job = Start-Job -WorkingDirectory $PWD.Path -ScriptBlock { python -u server.py }
Start-Sleep 2
$event = Get-Content -Raw sample.json | ConvertFrom-Json
$event.message_id = [guid]::NewGuid().ToString()
1..2 | ForEach-Object { Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8080/request -ContentType application/json -Headers @{Authorization="Bearer $env:WEBHOOK_TOKEN"} -Body ($event | ConvertTo-Json) }
Start-Sleep 18
Receive-Job $job
Stop-Job $job
Remove-Job $job
```

Expect queued then duplicate. Sandbox delays are 5 and 10 seconds. Each new request for a phone supersedes earlier open work. Inspect tasks and failures with `python inspect_desk.py`. The sandbox database persists between runs.

## KavachWA support demo with live CMS

This mode writes to real Kipps Contacts. Use an authorized test workspace and sender only. The Python service cannot send WhatsApp messages in this mode. The connected Kipps agent handles replies.

1. Set KIPPS_AUTHORIZATION and KIPPS_AGENT_UUID privately as described below. Run `python check_access.py` to verify CMS fields and agent visibility. An empty list requires checking the workspace, WhatsApp number association and API permissions.
2. Set WEBHOOK_TOKEN. Run `python server.py --support` and configure the HTTPS proxy and API Function in steps 1–2 below. Use a separate test environment from the reminder service. The isolated support.db does not share opt-outs with live.db. Never switch the same customer to reminder mode.
3. Use the following support instruction in place of the callback prompt. No reminder templates are required.

   > Reply in the customer's language. For a question about what “attempted” means, explain that the carrier recorded an attempt and that the status alone cannot verify a visit. If the customer disputes the attempt, forward the original text as delivery_dispute with consent false. For an explicit human request or uncertain case use human. For an opt-out use stop first. For a customer-confirmed resolution use resolved. On queued, acknowledge receipt only. Do not claim a courier visit, rebooking or completed handoff. On duplicate avoid a second acknowledgement. On failure offer human assistance.

4. From an authorized WhatsApp test number, send “Parcel marked attempted, but nobody came.” Check the actual chat reply. Run `python inspect_desk.py --support` and match the request ID with Contacts. Expect one open Delivery review task and **verified** after the server reads back the exact message ID, text and stage. The operator task is local. A queued response alone proves only local intake. Failed readbacks retry twice without repeating the write, then enter review.

## Connect Kipps for a controlled test

1. Use a test workspace, an authorized recipient and an approved [WhatsApp number](https://docs.kipps.ai/integration/whatsapp). In Contacts create text custom fields **request_id**, **request_text**, **request_stage**. Verify search returns custom_fields as a dictionary and accepts these keys. The [OpenAPI schema](https://backend.kipps.ai/api/docs/) does not specify the read structure. Unexpected shapes stop the update.
2. In the WhatsApp AI Agent configure an [API Function](https://docs.kipps.ai/whatsapp-agents/whatsapp-ai-agent/function-call/api-function) with POST to your HTTPS proxy at /request. Use Content-Type application/json and Authorization Bearer followed by a space and the WEBHOOK_TOKEN. Keep the header in trusted configuration. The JSON contract in sample.json belongs to this app. Map an immutable provider message ID and E.164 sender from trusted event metadata. Never ask the model to invent IDs or select the recipient. If these values are unavailable, use an integration bridge that has the original inbound event. Verify this mapping before going live.
3. Agent instruction to adapt and test

   > Identify a request for a callback. Ask once for permission to send two WhatsApp reminders. Classify a same-day or time-sensitive request as urgent, a normal one as callback, an explicit escalation or uncertain reply as human, a completed request as resolved and an opt-out as stop. Forward each relevant reply including STOP. Include the original request text and set consent to JSON true only for explicit permission. For queued acknowledge receipt only. Never claim a confirmed appointment. For duplicate do not send another acknowledgement. On failure offer a human.

4. Approve two distinct static [templates](https://docs.kipps.ai/whatsapp-agents/whatsapp-ai-agent/templates) without parameters. Example wording is in demo.py. Supply process environment variables via a secret store. Use **WEBHOOK_TOKEN** (random ASCII, 24+ characters), **KIPPS_AUTHORIZATION** (full [Api-Key header value](https://docs.kipps.ai/developer-api), e.g. `Api-Key <key>`), **KIPPS_AGENT_UUID**, **KIPPS_TEMPLATE_1** and **KIPPS_TEMPLATE_2** (approved names).
5. Run `python server.py --live` behind a TLS proxy forwarding only POST /request to loopback port 8080. Keep one worker running with persistent storage. Use a separate test sender, never sample.json for live calls. Confirm a real CMS entry, changed stage, one task and both deliveries in WhatsApp. With a second consenting test case, send STOP after the first reminder and verify silence. A successful HTTP response alone does not establish delivery.

## Operations and limits

- GET /api/v1/contacts/contacts/ searches by phone. POST creates a missing contact. PATCH on its UUID updates fields. The second sync records the task route. POST /integrations/external/whatsapp/send-template/ uses the agent UUID, destination and template name.
- The inbox commits before returning 202. Duplicate IDs return 200. CMS failures retry after 5 and 10 seconds, then enter review. A failed or interrupted send goes directly to review. Check the provider log before any manual contact. The worker never blindly resends. Run `python inspect_desk.py --live` for local queue status and use request_id to find context in Contacts.
- Reminders run 5 minutes after routing and 60 minutes after the first send. Human, resolved and stop receive none. STOP blocks future requests locally. A human handles any later re-consent. Tasks are local work items, not calls or calendar bookings.
- Single-process demo for ordered input. Network waits can delay incoming requests. No delivery-status webhook, multi-worker locking or automatic resolution of review items. Restrict access to unencrypted SQLite files, which contain phone and message data. Exclude them from recordings and source control.

