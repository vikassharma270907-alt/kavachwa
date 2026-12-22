"""Conservative, offline callback routing. Never infer consent from text."""
import re
import unicodedata


def classify(text: str) -> str:
    # Keep Devanagari vowel signs attached to words during punctuation cleanup.
    raw = unicodedata.normalize("NFC", text).casefold().replace("’", "'")
    words = re.sub(r"[^a-z0-9\u0900-\u0963]+", " ", raw.replace("'", "")).strip()

    def has(pattern: str) -> bool:
        return bool(re.search(r"(?:^| )(?:" + pattern + r")(?: |$)", words))

    if has(r"(?:dont|do not|never) (?:stop|unsubscribe|opt out)|"
           r"(?:band|बंद) (?:mat|मत)|(?:mat|मत) (?:band|बंद)"):
        return "human"
    if (words in {"बंद", "बन्द", "band"}
            or re.search(r"(?:^|[.!?,;।]\s*)(?:please\s+)?stop\s*[,!;।.]", raw)
            or has(r"unsubscribe|opt ?out|stop (?:all|sending|messages?|reminders?|calling|contacting)|"
                   r"(?:dont|do not|never) (?:call|contact|message|text|send)|"
                   r"no more (?:messages|reminders|calls)|band (?:karo|kar do)|बंद (?:करो|करें|कर दो)|"
                   r"(?:call|message|कॉल|फोन|मैसेज) (?:mat|मत) (?:karo|करो|करें|भेजो|bhejo)")
            or re.fullmatch(r"(?:please )?stop(?: please)?", words)):
        return "stop"
    delivery = has(r"delivery|courier|parcel|package|ndr|डिलीवरी|कूरियर|पार्सल")
    if delivery and has(
        r"(?:nobody|no one) (?:came|called|visited)|no delivery attempt|"
        r"(?:courier|driver|rider|delivery (?:boy|agent)) (?:never|didnt|did not) (?:come|call|visit)|"
        r"(?:koi |courier |delivery boy )?nahi[n]? (?:aaya|aya|aayi)|"
        r"(?:कोई |कूरियर )?नहीं (?:आया|आई)|fake (?:ndr|delivery attempt)"
    ):
        return "delivery_dispute"
    if has(r"no|not|dont|never|cannot|cant|wont|isnt|wasnt|hasnt|stop|cancel|"
           r"nahi|nahin|mat|नहीं|नही|मत|human|person|agent|manager|supervisor|"
           r"insaan|insan|इंसान|एजेंट|मैनेजर"):
        return "human"
    closed = has(r"resolved|solved|fixed|(?:solve|theek|thik) ho gaya|ठीक हो गया|हल हो गया")
    callback = has(r"call me|call back|callback|call (?:karo|kijiye|karna|kar do)|"
                   r"(?:कॉल|फोन|फ़ोन) (?:करो|करें|कीजिए|करना|चाहिए)|"
                   r"(?:need|request|want|schedule|give me) (?:a )?call")
    if closed and not callback and "?" not in raw and not has(
            r"if|when|once|please|agar|अगर|still|but|want|need|yet"):
        return "resolved"
    if closed or not callback:
        return "human"
    if has(r"today|tonight|now|urgent|urgently|asap|immediately|aaj|abhi|jaldi|आज|अभी|तुरंत|जल्दी"):
        return "urgent"
    return "callback"
