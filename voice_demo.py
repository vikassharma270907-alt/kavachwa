"""Replay the fixed synthetic caller. Only --live queues the single demo case."""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
import time

from auto_support import resolve_reviewer
from kipps import Kipps
from voice_audio import transcribe
from voice_bridge import enqueue_voice, voice_intent

ROOT = Path(__file__).resolve().parent
CALL = 'KV-VOICE-01'
MID = 'voice:' + CALL
SAMPLE = ROOT / 'voice-sample.wav'
SAMPLE_HASH = 'cfd0c5bc1cc6f820b3c39bfabdeb793aaae6a8444b8322870d131fdac45d7581'


def live(db, api, transcript, reviewer):
    (phone, _), = db.execute('SELECT phone,agent FROM inbound_cursor').fetchall()
    owner = resolve_reviewer(api, reviewer)
    current = db.execute("""SELECT id,payload,step,status FROM requests
        LEFT JOIN tasks USING(id) WHERE phone=? ORDER BY requests.rowid DESC LIMIT 1""",
                         (phone,)).fetchone()
    if not current:
        raise RuntimeError('Missing prior test')
    if current[0] != MID:
        prior = json.loads(current[1])
        if current[2:] != ('verified', 'open') or 'KV-6713-F' not in prior['text']:
            raise RuntimeError('Expected the verified test F case')
        api.verify(prior, 'Delivery review')
        if api._find(phone).get('assignee') != owner:
            raise RuntimeError('Reviewer changed')
        if voice_intent(transcript) != 'delivery_dispute':
            raise RuntimeError('Unexpected caller intent')
        result = enqueue_voice(db, phone, CALL, f'[{CALL}] {transcript}')
        print('Voice intake', result, flush=True)
        if result not in ('queued', 'duplicate'):
            raise RuntimeError(result)
    for _ in range(60):
        row = db.execute("""SELECT step,desk,status,payload FROM requests
            LEFT JOIN tasks USING(id) WHERE id=? AND phone=?""", (MID, phone)).fetchone()
        if not row or row[0] in ('review', 'cancelled') or row[2] == 'superseded':
            raise RuntimeError('Review needed')
        if row[:3] == ('verified', 'Delivery review', 'open'):
            event = json.loads(row[3])
            if event['text'] != f'[{CALL}] {transcript}':
                raise RuntimeError('Different transcript already recorded')
            api.verify(event, 'Delivery review')
            if api._find(phone).get('assignee') != owner:
                raise RuntimeError('Assignment mismatch')
            if db.execute("""SELECT count(*) FROM tasks JOIN requests USING(id)
                    WHERE phone=? AND status='open'""", (phone,)).fetchone()[0] != 1:
                raise RuntimeError('Unexpected queue count')
            return
        time.sleep(2)
    raise RuntimeError('Verification pending. Check the existing worker before replay.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--reviewer')
    args = parser.parse_args()
    if args.live and (not args.reviewer or hashlib.sha256(SAMPLE.read_bytes()).hexdigest() != SAMPLE_HASH):
        parser.error('Live mode requires the original fixture and exact reviewer')
    text = transcribe(SAMPLE)
    print(text, voice_intent(text), flush=True)
    if args.live:
        connection = sqlite3.connect((ROOT / 'support.db').as_uri() + '?mode=rw', uri=True)
        try:
            live(connection, Kipps(support_only=True), text, args.reviewer)
        finally:
            connection.close()
        print('Verified CMS, owner and one open Delivery review task. Reply ready: voice-reply.wav')
