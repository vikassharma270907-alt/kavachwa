# YouTube upload kit

Uploaded 23 Dec 2026: https://youtu.be/z71LVRzBm6s

File: `demo_pipeline/FINAL_DEMO_VIDEO.mp4` (4:14, 1920×1080, H.264 + AAC).
Captions: `demo_pipeline/FINAL_DEMO_VIDEO.srt` (upload under Subtitles → English).
Visibility: Unlisted or Public, whichever the form accepts.

## Title

KavachWA: WhatsApp COD RTO shield and fake-NDR rescue on Kipps.AI (Track 02)

## Description

KavachWA is a WhatsApp agent on Kipps.AI that stops risky cash-on-delivery orders before
they ship and fights fake delivery failures after. Built for the Kipps.AI Season 2 hackathon,
Track 02 support and escalation.

What the demo shows:
• A Kipps contact upserted on every stage change, with stage, risk and flag tags and 12 custom fields
• AI actions: landmark collected from a Hinglish voice note, risk qualified, UPI price quoted
• Automated follow-ups: WhatsApp reminder, then a Voice AI call, cancelled when the buyer answers
• Fake-NDR rescue with call-log proof, and a P1 handoff with SLA and brief for a human
• Guardrails in code: evidence gate, duplicate COD, STOP, pincode lock, discount cap

Code and setup: https://github.com/vikassharma270907-alt/kavachwa

Narration is the author's own voice, cloned locally with Voicebox. Scenes are recorded from
the running app (recorded before Meta approved the `Vikas sharma` display name on 23 Dec 2026;
see the README for current status). In the demo, `KIPPS_CRM_MODE=mock` records Contacts API
payloads locally, while outbound WhatsApp/workflow and Voice AI triggers are controlled
separately by `KIPPS_API_KEY`, `KIPPS_WORKFLOW_*_URL`, and `KIPPS_SEND_ALLOWLIST`. On
23 Dec 2026, all 10 submitted templates remained `PENDING` review (9 `UTILITY`, 1 `MARKETING`
on `kavachwa_cod_verify_v1`), with 0 Kipps workflow campaigns created yet.

Chapters
0:00 KavachWA
0:14 The COD return problem
0:34 One loop that decides, acts and knows when to stop
0:51 Every checklist item, live
1:11 Live demo: COD shield
1:42 Live demo: silent buyer
2:02 Live demo: fake-NDR rescue
2:34 Control tower and human handoff
2:49 Guardrails live in code
3:09 Running against a real Kipps workspace
3:28 Unit economics
3:50 How it is built
4:05 Decides, acts, knows when to stop

## Tags

Kipps.AI, WhatsApp, COD, RTO, NDR, D2C India, AI agent, hackathon, voice AI, Shiprocket, Razorpay
