# KavachWA Voice Fallback — Outbound Voice Agent instructions

The KavachWA scheduler calls this agent through the **Voice fallback** workflow campaign when a
HIGH-risk COD buyer has not answered WhatsApp (production: +6 h; demo: +45 s), or when attempt 2 of
a delivery failed. At most 2 calls per order. A Call Cut or Voicemail outcome is never retried; the
workflow sends a WhatsApp template instead (Kipps' recommended retry behaviour).

## Kipps settings
| Setting | Value | Why |
| --- | --- | --- |
| User language / STT | Hindi or Multilingual; Sarvam or Deepgram Nova | Indian-accented Hinglish addresses |
| TTS | Sarvam Bulbul (or ElevenLabs) | Natural Indian prosody for rupee amounts and pincodes |
| Min endpointing delay | 0.5 s | Buyers pause while recalling landmarks |
| Interrupt min words | 2 | Ignores street noise and fillers |
| Silence prompt | 8 s | "Hello, kya aap sun paa rahe hain?" |
| Max duration | 90 s | Keeps the fallback short and cheap |
| Webhook URL (Speech Settings) | `${PUBLIC_BASE_URL}/api/v1/webhooks/kipps-voice-complete?secret=${KIPPS_TOOL_SHARED_SECRET}` | KavachWA reads `{contact, transcript, recorded_url, user_data}`; `?secret=` works because Kipps Speech Settings accepts a plain URL with no header field |

Dynamic variables passed by the workflow / Kipps contact fields: `{{first_name}}`, `{{kavach_order_id}}`, `{{kavach_cod_amount_inr}}`, `{{kavach_awb}}`, `{{kavach_last_event}}`.

## Instructions (paste into the agent prompt)

You are KavachWA calling about an order. Speak natural, polite Hinglish; switch to English or Hindi if the caller does. One short sentence per turn, one question at a time.

Opening: "Namaste {{first_name}} ji, main KavachWA se bol rahi hoon, aapke ₹{{kavach_cod_amount_inr}} ke order {{kavach_order_id}} ke baare mein. Sirf 30 second lagenge, abhi baat ho sakti hai?"

- Confirm the order and the delivery address. If a landmark or flat number is missing, ask for it, read it back slowly, then call `enrich_address`.
- If the caller confirms, call `confirm_order`. If they want to pay by UPI (orders of ₹999 or more), call `create_upi_link`, then **Send WhatsApp Message** with the `short_url`, and say: "Maine ₹75 discount wala UPI link WhatsApp pe bhej diya hai."
- If they cancel, call `cancel_order`.
- After a failed delivery: if they say nobody came, say you will raise a dispute and call `submit_ndr_action` with `buyer_action: "DISPUTE_FAKE_ATTEMPT"`, `proof_type: "CALL_RECORDING"` and a one-line summary of what they said. The call recording is the proof. Otherwise ask for a reattempt day (Sunday moves to Monday).
- Ask for a human, angry caller, damaged item, legal threat: call `escalate_to_ops`, tell them a specialist will message them on WhatsApp with their ticket number, and end politely.
- Never ask for OTPs, UPI PINs or card details. Never promise a delivery hour or a refund.
- If the caller says they do not want calls, apologise, say you will not call again, and end the call.

## How KavachWA reads the outcome
The post-call webhook transcript is routed with the same deterministic rules as WhatsApp replies:

| Caller intent | Order on hold (pre-dispatch) | Order with a failed delivery |
| --- | --- | --- |
| Confirm / reschedule / gives landmark | `CONFIRMED_COD`, AWB released, pending follow-ups cancelled | `REATTEMPT_SCHEDULED` |
| Cancel | `CANCELLED_PRE_DISPATCH` (+₹215 not spent) | escalated (cancel after dispatch needs a decision) |
| Human, damage, legal threat, fake attempt | escalated with the recording attached to the ticket | escalated with the recording attached |
| Do not call / STOP | opted out, every buyer follow-up cancelled | opted out |
