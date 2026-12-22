"""Deterministic fast-path router for buyer replies in English, Hindi and Hinglish.

The Kipps Flow agent calls this before handing a free-text reply to the LLM.
Clear intents (confirm, cancel, pay, opt-out) take the cheap deterministic
path. Anything ambiguous goes to the WhatsApp AI agent (Jump to AI). Opt-out,
legal threats and damage complaints always win, because those must never be
answered by automation.
"""

from __future__ import annotations

import re
import unicodedata

_DEVANAGARI = re.compile(r"[\u0900-\u097F]")
_HINGLISH_MARKERS = {
    "haan", "haa", "nahi", "nahin", "nhi", "karo", "kar", "do", "bhaiya", "bhai", "ji",
    "kal", "aaj", "ghar", "paas", "saamne", "samne", "wala", "wali", "hai", "hain",
    "mera", "meri", "bhejo", "chahiye", "theek", "thik", "aaya", "aayi", "koi", "baje",
    "ye", "yeh", "ko", "karna", "karni", "shaam", "subah", "kya", "mujhe", "aap", "band",
    "abhi", "bhi", "toh", "rahunga", "rahungi", "dena", "lena", "gaya", "gayi", "mein", "hoga",
}

# Ordered rules: the first match wins.
_RULES: list[tuple[str, str]] = [
    ("STOP", r"\b(stop|unsubscribe|opt ?out)\b(?! (?:the )?(?:order|delivery))"
             r"|message(?:s)? (?:mat|na) (?:bhejo|karo)|band karo|बंद करो|मैसेज मत"
             r"|(?:don'?t|do not) (?:message|text|contact) me"),
    ("LEGAL_OR_CHARGEBACK_THREAT", r"consumer (?:court|forum)|chargeback|police|\bfir\b|lawyer|legal notice"
                                   r"|fraud|cheat(?:ing|ed)?|उपभोक्ता"),
    ("DAMAGE_OR_WRONG_ITEM", r"damaged|broken|wrong (?:item|product|size)|defective|toota|tuta|phata"
                             r"|galat (?:item|product|saman)|टूटा|गलत"),
    ("HUMAN", r"\b(human|agent|manager|supervisor|insaan|insan|customer care|real person)\b"
              r"|baat karni|इंसान|मैनेजर"),
    ("FAKE_ATTEMPT", r"(?:nobody|no one|no-one) (?:came|come|visited|called)|didn'?t (?:come|call|visit)"
                     r"|koi nahi? (?:aaya|aya|aayi)|call (?:hi )?nahi? (?:aaya|aya|kiya)|fake (?:attempt|delivery|ndr)"
                     r"|कोई नहीं आया|कॉल नहीं"),
    ("CANCEL", r"\bcancel\b|nahi chahiye|nahin chahiye|don'?t want|do not want|order mat bhejo|रद्द|नहीं चाहिए"),
    ("PAY_UPI", r"\bupi\b|pay (?:online|now|by upi)|prepaid|gpay|google pay|phonepe|paytm|payment link|link bhejo"),
    ("ADDRESS_UPDATE", r"\baddress\b|landmark|\bflat\b|\bhouse\b|ke paas|ke saamne|ke samne|ke peeche|\bnear\b"
                       r"|\bopp(?:osite)?\b|\bgali\b|\bsector\b|pincode|पता|के पास|के सामने"),
    ("RESCHEDULE", r"tomorrow|\bkal\b|reschedule|evening|\bbaad mein\b|next week|monday|tuesday|wednesday"
                   r"|thursday|friday|saturday|शाम|कल"),
    ("CONFIRM", r"\b(yes|yeah|yep|confirm(?:ed)?|ok(?:ay)?|sure|haan|haa|ha|ji haan|theek hai|thik hai|sahi hai"
                r"|available)\b|हाँ|हां|ठीक है|सही है"),
]

_NEXT_ACTION = {
    "STOP": ("opt_out", "fast_path"),
    "LEGAL_OR_CHARGEBACK_THREAT": ("escalate_to_ops", "human"),
    "DAMAGE_OR_WRONG_ITEM": ("escalate_to_ops", "human"),
    "HUMAN": ("escalate_to_ops", "human"),
    "FAKE_ATTEMPT": ("collect_fake_attempt_proof", "ai_agent"),
    "CANCEL": ("cancel_order", "fast_path"),
    "PAY_UPI": ("create_upi_link", "fast_path"),
    "ADDRESS_UPDATE": ("address_readback", "ai_agent"),
    "RESCHEDULE": ("schedule_reattempt", "ai_agent"),
    "CONFIRM": ("confirm_order", "fast_path"),
    "UNKNOWN": ("jump_to_ai", "ai_agent"),
}

_ESCALATION_CATEGORY = {
    "LEGAL_OR_CHARGEBACK_THREAT": "LEGAL_OR_CHARGEBACK_THREAT",
    "DAMAGE_OR_WRONG_ITEM": "DAMAGE_OR_WRONG_ITEM",
    "HUMAN": "HUMAN_REQUESTED",
}


def _normalize(text: str) -> str:
    cleaned = unicodedata.normalize("NFC", text or "").casefold().replace("’", "'")
    return re.sub(r"\s+", " ", cleaned).strip()


def detect_language(text: str) -> str:
    """Return 'hi' for Devanagari, 'hinglish' for Romanized Hindi, else 'en'."""
    if _DEVANAGARI.search(text or ""):
        return "hi"
    words = set(re.findall(r"[a-z']+", _normalize(text)))
    return "hinglish" if len(words & _HINGLISH_MARKERS) >= 2 else "en"


def route_reply(text: str) -> dict[str, object]:
    """Classify a buyer reply and return the deterministic next action."""
    normalized = _normalize(text)
    intent = "UNKNOWN"
    if normalized:
        for name, pattern in _RULES:
            if re.search(pattern, normalized):
                intent = name
                break
    action, route = _NEXT_ACTION[intent]
    category = _ESCALATION_CATEGORY.get(intent)
    return {
        "intent": intent,
        "language": detect_language(text),
        "route": route,
        "next_action": action,
        "requires_escalation": category is not None,
        "escalation_category": category or "",
    }
