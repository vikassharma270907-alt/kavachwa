"""Deterministic fast-path router for buyer replies in English, Hindi, Hinglish, Tamil and Telugu.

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
_TAMIL = re.compile(r"[\u0B80-\u0BFF]")
_TELUGU = re.compile(r"[\u0C00-\u0C7F]")
_HINGLISH_MARKERS = {
    "haan", "haa", "nahi", "nahin", "nhi", "karo", "kar", "do", "bhaiya", "bhai", "ji",
    "kal", "aaj", "ghar", "paas", "saamne", "samne", "wala", "wali", "hai", "hain",
    "mera", "meri", "bhejo", "chahiye", "theek", "thik", "aaya", "aayi", "koi", "baje",
    "ye", "yeh", "ko", "karna", "karni", "shaam", "subah", "kya", "mujhe", "aap", "band",
    "abhi", "bhi", "toh", "rahunga", "rahungi", "dena", "lena", "gaya", "gayi", "mein", "hoga",
}
_TANGLISH_MARKERS = {
    "aamam", "aama", "amaa", "illa", "illai", "vendam", "venam", "vena", "venum",
    "pannunga", "pannu", "pannala", "pannalai", "podunga", "anuppunga", "anuppu",
    "anupadheenga", "anupathinga", "niruthunga", "niruthu", "yaarum", "varala",
    "varavillai", "varalai", "vandhadhu", "pakkathula", "munnadi", "pinnadi", "edhirla",
    "theru", "veedu", "naalai", "naalaikku", "innaikku", "sari", "seri", "romba",
    "konjam", "enaku", "enakku", "unga", "pesanum", "pesunga", "irukku", "irukken",
    "kovil", "koyil", "koil", "kudunga", "mugavari", "inga", "anga", "saayangalam",
}
_TENGLISH_MARKERS = {
    "avunu", "kaadhu", "kadu", "ledu", "vaddu", "vaddhu", "kavali", "kaavali",
    "cheyandi", "cheyi", "cheyaledu", "cheyyaledu", "pampandi", "pampinchandi",
    "pampakandi", "pampoddu", "aapandi", "aapu", "evaru", "raledu", "raaledu", "raale",
    "vacharu", "daggara", "mundu", "venaka", "veedhi", "illu", "repu", "eroju", "chala",
    "konchem", "naku", "naaku", "meeru", "matladali", "matladandi", "undi", "untanu",
    "unnanu", "gudi", "ivvandi", "chirunama", "ikkada", "akkada", "cheppandi", "sare",
    "sayantram", "taruvatha",
}

# Ordered rules: the first match wins.
_RULES: list[tuple[str, str]] = [
    ("STOP", r"\b(stop|unsubscribe|opt ?out)\b(?! (?:the )?(?:order|delivery))"
             r"|message(?:s)? (?:mat|na) (?:bhejo|karo)|band karo|बंद करो|मैसेज मत"
             r"|(?:don'?t|do not) (?:message|text|contact) me"
             r"|நிறுத்துங்க|நிறுத்து|மெசேஜ் வேண்டாம்|அனுப்பாதீங்க|தொடர்பு கொள்ளாதீங்க"
             r"|\b(?:niruthunga|niruthu|anupadheenga|anupathinga)\b"
             r"|message(?:s)? (?:anupadheenga|anupathinga|vendam|vena)"
             r"|ఆపండి|ఆపు|మెసేజ్ వద్దు|పంపకండి|పంపొద్దు"
             r"|\b(?:aapandi|aapu|pampakandi|pampoddu)\b"
             r"|message(?:s)? (?:pampakandi|pampoddu|vaddu|vaddhu)"),
    ("LEGAL_OR_CHARGEBACK_THREAT", r"consumer (?:court|forum)|chargeback|police|\bfir\b|lawyer|legal notice"
                                   r"|fraud|cheat(?:ing|ed)?|उपभोक्ता"
                                   r"|நுகர்வோர் நீதிமன்றம்|போலீஸ்|வழக்கறிஞர்|மோசடி"
                                   r"|వినియోగదారుల కోర్టు|పోలీస్|న్యాయవాది|మోసం"),
    ("DAMAGE_OR_WRONG_ITEM", r"damaged|broken|wrong (?:item|product|size)|defective|toota|tuta|phata"
                             r"|galat (?:item|product|saman)|टूटा|गलत"
                             r"|உடைந்த|சேதம்|தவறான பொருள்|தப்பான பொருள்|\b(?:udainthu|thappana)\b"
                             r"|పగిలి|పాడైంది|దెబ్బతిన్న|తప్పు వస్తువు|\bpagilindi\b|thappu vasthuvu"),
    ("HUMAN", r"\b(human|agent|manager|supervisor|insaan|insan|customer care|real person)\b"
              r"|baat karni|इंसान|मैनेजर"
              r"|மனிதர்|மேனேஜர்|பேசணும்|பேச வேண்டும்|ஏஜென்ட்|கஸ்டமர் கேர்"
              r"|எனக்கு கால் பண்ணுங்க|கால் பண்ணுங்க|call pannunga"
              r"|\b(?:pesanum|pesunga|manithar)\b"
              r"|మనిషి|మేనేజర్|మాట్లాడాలి|ఏజెంట్|కస్టమర్ కేర్"
              r"|నాకు కాల్ చేయండి|కాల్ చేయండి|call cheyandi"
              r"|\b(?:matladali|matladandi|manishi)\b"),
    ("FAKE_ATTEMPT", r"(?:nobody|no one|no-one) (?:came|come|visited|called)|didn'?t (?:come|call|visit)"
                     r"|koi nahi? (?:aaya|aya|aayi)|call (?:hi )?nahi? (?:aaya|aya|kiya)|fake (?:attempt|delivery|ndr)"
                     r"|कोई नहीं आया|कॉल नहीं"
                     r"|யாரும் வரவில்லை|யாரும் வரல|கால் வரவில்லை|கால் வரல|போன் வரல|போலி"
                     r"|yaarum? (?:varala|varavillai|varalai)|call (?:varala|varavillai|varalai|pannala|pannalai)"
                     r"|ఎవరూ రాలేదు|ఎవరు రాలేదు|కాల్ రాలేదు|కాల్ చేయలేదు|ఫోన్ రాలేదు|నకిలీ"
                     r"|evaru (?:raledu|raaledu|raale)|call (?:raledu|raaledu|cheyaledu|cheyyaledu)"),
    ("CANCEL", r"\bcancel\b|nahi chahiye|nahin chahiye|don'?t want|do not want|order mat bhejo|रद्द|नहीं चाहिए"
               r"|ரத்து|வேண்டாம்|வேணாம்|அனுப்ப வேண்டாம்|\b(?:vendam|venam|vena)\b"
               r"|రద్దు|వద్దు|పంపవద్దు|ఆర్డర్ వద్దు|\b(?:vaddu|vaddhu)\b"),
    ("PAY_UPI", r"\bupi\b|pay (?:online|now|by upi)|prepaid|gpay|google pay|phonepe|paytm|payment link|link bhejo"
                r"|யூபிஐ|பணம் அனுப்ப|லிங்க் அனுப்புங்க|link anuppunga"
                r"|యూపీఐ|లింక్ పంపండి|link pampandi"),
    ("ADDRESS_UPDATE", r"\baddress\b|landmark|\bflat\b|\bhouse\b|ke paas|ke saamne|ke samne|ke peeche|\bnear\b"
                       r"|\bopp(?:osite)?\b|\bgali\b|\bsector\b|pincode|पता|के पास|के सामने"
                       r"|முகவரி|பக்கத்தில்|எதிரில்|பின்னால்|கோவில்|தெரு|வீடு|ஃபிளாட்|அடையாளம்"
                       r"|\b(?:pakkathula|munnadi|pinnadi|edhirla|kovil|koyil|koil|theru|veedu|mugavari)\b"
                       r"|చిరునామా|దగ్గర|ముందు|వెనుక|గుడి|వీధి|ఇల్లు|ఫ్లాట్|గుర్తు"
                       r"|\b(?:daggara|mundu|venaka|gudi|veedhi|illu|chirunama)\b"),
    ("RESCHEDULE", r"tomorrow|\bkal\b|reschedule|evening|\bbaad mein\b|next week|monday|tuesday|wednesday"
                   r"|thursday|friday|saturday|शाम|कल"
                   r"|நாளைக்கு|நாளை|மாலை|பிறகு|\b(?:naalai|naalaikku|nalai|nalaikku|saayangalam)\b"
                   r"|రేపు|సాయంత్రం|తర్వాత|\b(?:repu|sayantram|taruvatha)\b"),
    ("CONFIRM", r"\b(yes|yeah|yep|confirm(?:ed)?|ok(?:ay)?|sure|haan|haa|ha|ji haan|theek hai|thik hai|sahi hai"
                r"|available|aamam|aama|amaa|sari|seri|avunu|sare)\b|हाँ|हां|ठीक है|सही है"
                r"|ஆமாம்|ஆமா|ஆம்|சரி|கன்ஃபார்ம்|உறுதி"
                r"|అవును|సరే|కన్ఫర్మ్|నిర్ధారించు"),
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
    """Return 'hi' for Devanagari, 'ta' for Tamil, 'te' for Telugu, 'hinglish' for Romanized Hindi, else 'en'."""
    raw = text or ""
    if _DEVANAGARI.search(raw):
        return "hi"
    if _TAMIL.search(raw):
        return "ta"
    if _TELUGU.search(raw):
        return "te"
    words = set(re.findall(r"[a-z']+", _normalize(raw)))
    scores = [
        ("hinglish", len(words & _HINGLISH_MARKERS)),
        ("ta", len(words & _TANGLISH_MARKERS)),
        ("te", len(words & _TENGLISH_MARKERS)),
    ]
    best_lang, best_count = max(scores, key=lambda item: item[1])
    return best_lang if best_count >= 2 else "en"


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
