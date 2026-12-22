"""One-use after-call receiver for the authorized private browser rehearsal."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import hmac
from typing import cast
import json
from pathlib import Path
import secrets
import sqlite3
import time

from voice_bridge import ingest_kipps_call, voice_intent

CASE = 'KV-VOICE-02'
ROOT = Path(__file__).resolve().parent


def accept(db, payload, caller):
    if not isinstance(payload, dict) or not isinstance(payload.get('transcript'), list):
        raise ValueError
    contact = payload.get('contact')
    [(phone,)] = db.execute("SELECT phone FROM inbound_cursor")
    identifiers = [contact] if isinstance(contact,str) else [
        contact.get(key) for key in ('caller_id','phone_number','phone','number')
    ] if isinstance(contact,dict) else []
    if not any(v in (caller,phone,phone[1:]) for v in identifiers if isinstance(v,str)):
        raise ValueError('Unrecognized test contact')
    if db.execute("SELECT 1 FROM requests WHERE id=?", ('voice:'+CASE,)).fetchone():
        return 'duplicate'
    if not db.execute("""SELECT 1 FROM requests JOIN tasks USING(id)
            WHERE id='voice:KV-VOICE-01' AND step='verified' AND status='open' AND phone=?""",
            (phone,)).fetchone():
        raise ValueError('Existing case changed')
    turns = payload['transcript']
    if any(not isinstance(t,dict) or not isinstance(t.get('role'),str) for t in turns):
        raise ValueError
    texts = [t['content'] for t in turns if t['role']=='user']
    if not texts or any(not isinstance(t,str) or voice_intent(t)=='stop' for t in texts):
        raise ValueError
    text = ' '.join(texts)
    if voice_intent(text) != 'delivery_dispute':
        raise ValueError
    return ingest_kipps_call(db,phone,CASE,{'transcript':[dict(role='user',content=f'[{CASE}] {text}')]})


class Receiver(BaseHTTPRequestHandler):
    timeout = 8

    def log_message(self, format, *args):
        pass

    def do_POST(self):
        server = cast(OneCall, self.server)
        status = 400
        try:
            if not hmac.compare_digest(self.path, server.route):
                status = 404
            elif self.headers.get_content_type() == 'application/json':
                size = int(self.headers.get('Content-Length','0'))
                if not 0 < size <= 131072:
                    raise ValueError
                data = json.loads(self.rfile.read(size))
                if not isinstance(data,dict):
                    raise ValueError
                print('Hook received', sorted(data.keys())[:14], flush=True)
                contact = data.get('contact')
                print('Contact schema',sorted(contact.keys()) if isinstance(contact,dict) else type(contact).__name__,flush=True)
                if not server.armed():
                    raise ValueError
                result = accept(server.db, data, server.caller)
                print('Intake',result,flush=True)
                status = 200 if result in ('queued','duplicate') else 409
                if status == 200:
                    server.done = True
                    turns = data['transcript']
                    last_user = max(i for i,t in enumerate(turns) if t['role']=='user')
                    replies = [t.get('content') for t in turns[last_user+1:] if t['role']=='assistant']
                    print('Agent responded after complaint:', bool(replies),flush=True)
        except (ValueError,TypeError,KeyError,sqlite3.Error,RecursionError):
            print('Rejected payload',flush=True)
        self.send_response(status)
        self.send_header('Content-Length','0')
        self.end_headers()


class OneCall(HTTPServer):
    def __init__(self, db, caller, armed):
        super().__init__(('127.0.0.1',0), Receiver)
        self.route = '/'+secrets.token_urlsafe(36)
        self.db, self.caller, self.armed = db, caller, armed
        self.done = False
        self.timeout = 1


if __name__ == '__main__':
    db = sqlite3.connect((ROOT/'support.db').as_uri()+'?mode=rw',uri=True)
    marker = ROOT/'.env.voice02-started'
    if marker.exists():
        raise SystemExit('Test already attempted')
    with OneCall(db,CASE,marker.exists) as srv:
        (ROOT/'.env.route').write_text(srv.route)
        print('Receiver port',srv.server_port,flush=True)
        end = time.monotonic()+1200
        while not srv.done and time.monotonic()<end:
            srv.handle_request()
    db.close()
