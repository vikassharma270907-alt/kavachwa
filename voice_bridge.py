"""Trusted local intake for one final caller utterance per verified demo call."""
import re
import sqlite3
import time
import unicodedata

from routing import classify
from workflow import Desk


def voice_intent(transcript: str) -> str:
    """Keep small talk and ordinary tracking questions out of the review queue."""
    if not isinstance(transcript, str) or not transcript.strip() or len(transcript) > 2000:
        raise ValueError('Expected a nonempty caller transcript up to 2000 characters')
    text = unicodedata.normalize('NFC', transcript).casefold()
    words = re.sub(r'[^a-z0-9\u0900-\u0963]+', ' ', text).strip()

    def has(pattern):
        return bool(re.search(r'(?:^| )(?:' + pattern + r')(?: |$)', words))

    intent = classify(transcript)
    if intent == 'stop' or words in ('स्टॉप', 'स्टाप', 'संपर्क बंद करो', 'stop please'):
        return 'stop'
    if intent == 'delivery_dispute' or (
        has(r'delivery|parcel|courier|डिलीवरी|डिलिवरी|डिलीवर|पार्सल|कूरियर|कोरियर')
        and has(r'(?:nahi|nahin|nai|nhi) (?:aaya|aya|aayi|ayi|mila|mili)|'
                r'(?:नही|नहीं) (?:आया|आई|आयी|मिला|मिली)|'
                r'(?:nobody|no one) (?:came|visited|has (?:come|visited))')
    ):
        return 'delivery_dispute'
    if has(r'human|agent|supervisor|manager|insaan|insan|customer care|support team|'
           r'इंसान|इन्सान|एजेंट|एजेन्ट|मैनेजर|सुपरवाइजर|कस्टमर केयर|सपोर्ट टीम'):
        return 'human'
    return 'ignored'


class _Intake(Desk):
    def __init__(self, db: sqlite3.Connection):
        # Borrow the worker's existing schema without startup recovery or a second poller.
        self.db = db


def ingest_kipps_call(db, phone: str, call_id: str, payload: dict) -> str:
    """For a trusted adapter that already verified the call ID and sender.

    Read only caller turns. Never fetch recordings or infer identity from speech.
    """
    turns = payload.get('transcript') if isinstance(payload, dict) else None
    if not isinstance(turns, list) or not turns:
        raise ValueError('Missing voice transcript')
    messages = []
    for turn in turns:
        if not isinstance(turn, dict) or not isinstance(turn.get('role'), str):
            raise ValueError('Malformed turn')
        if turn['role'] != 'user':
            continue
        text = turn.get('content')
        if not isinstance(text, str):
            raise ValueError('Missing caller text')
        intent = voice_intent(text)
        if intent == 'stop':
            return enqueue_voice(db, phone, call_id, text)
        messages.append(text.strip())
    if not messages:
        return 'ignored'
    return enqueue_voice(db, phone, call_id, ' '.join(messages))


def enqueue_voice(db: sqlite3.Connection, phone: str, call_id: str, transcript: str) -> str:
    """Use a dedicated idle connection and trusted metadata, never a spoken identifier.

    'queued' only means local receipt. Retry 'busy' with the same ID after pending
    work finishes. A stop during pending work blocks new requests immediately.
    """
    if not isinstance(call_id, str) or not re.fullmatch(r'[A-Za-z0-9._:-]{1,180}', call_id):
        raise ValueError('Invalid voice call ID')
    if not isinstance(phone, str) or not re.fullmatch(r'\+[1-9][0-9]{7,14}', phone):
        raise ValueError('Invalid caller')
    if db.in_transaction:
        raise ValueError('Use a dedicated idle connection')
    intent = voice_intent(transcript)
    mid = 'voice:' + call_id
    with db:
        db.execute('BEGIN IMMEDIATE')
        cursors = db.execute('SELECT phone,agent,stamp FROM inbound_cursor LIMIT 2').fetchall()
        if len(cursors) != 1 or cursors[0][0] != phone or not all(cursors[0]):
            raise ValueError('Caller does not match the single test conversation')
        if db.execute('SELECT 1 FROM requests WHERE id=?', (mid,)).fetchone():
            return 'duplicate'
        if intent == 'ignored':
            return 'ignored'
        if intent != 'stop' and db.execute('SELECT 1 FROM blocked WHERE phone=?', (phone,)).fetchone():
            return 'blocked'
        if db.execute("""SELECT 1 FROM requests WHERE phone=?
                         AND step NOT IN ('verified','done','cancelled')""", (phone,)).fetchone():
            if intent == 'stop':
                db.execute('INSERT OR IGNORE INTO blocked VALUES (?)', (phone,))
            return 'busy'
        event = dict(phone=phone, message_id=mid, text=transcript, intent=intent, consent=False)
        return _Intake(db).receive(event, int(time.time()))
