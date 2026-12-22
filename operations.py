"""Loopback review queue. Live confirmation requires explicit configuration."""
import argparse
import secrets
from http.server import HTTPServer
import json
from pathlib import Path
import sqlite3
import time
from typing import cast

from auto_support import resolve_reviewer
from confirmation import Confirmation, decision, prompt, timestamp
from dashboard import Handler
from kipps import Kipps
from routing import classify
from workflow import Desk

NEXT = {'open': 'assigned', 'assigned': 'in_progress', 'in_progress': 'awaiting', 'needs_review': 'awaiting'}


class Queue:
    def __init__(self, db, phone, owner, api=None):
        self.db, self.phone, self.owner, self.api = db, phone, owner, api
        db.row_factory = sqlite3.Row
        self.checked = {}
        self.transport: Confirmation | None = None
        self.simulated = api is None
        self.reviewer = resolve_reviewer(api, owner) if api else None

    @classmethod
    def demo(cls):
        db = Desk(':memory:', None, support_only=True).db
        phone = '+12025550123'
        for mid, text, status in [
            ('DEMO-100', 'Tracking says attempted, but no driver arrived.', 'superseded'),
            ('voice:DEMO-101', 'Delivery attempted dikha raha hai, par koi nahi aaya.', 'open')
        ]:
            event = dict(phone=phone, message_id=mid, text=text, intent='delivery_dispute')
            db.execute("INSERT INTO requests(id,phone,payload,step,due) VALUES (?,?,?,'verified',?)",
                       (mid, phone, json.dumps(event), int(time.time())))
            db.execute("INSERT INTO tasks VALUES (?,'Delivery review',?)", (mid, status))
        db.commit()
        return cls(db, phone, 'Demo reviewer')

    @classmethod
    def live(cls, path, owner, template=None):
        db = sqlite3.connect(Path(path).resolve().as_uri() + '?mode=rw', uri=True)
        [(phone, agent)] = db.execute('SELECT phone,agent FROM inbound_cursor')
        queue = cls(db, phone, owner, Kipps(support_only=True))
        if template:
            queue.transport = Confirmation(queue.api, phone, agent, queue.reviewer, template)
        return queue

    def matches(self, event, fresh=False):
        if self.api is None:
            return True
        mid = event['message_id']
        when, valid = self.checked.get(mid, (0, False))
        if fresh or not when or time.monotonic() - when >= 60:
            try:
                row = self.api._find(self.phone)
                fields = Kipps._fields(event, 'Delivery review')
                valid = bool(row and row.get('assignee') == self.reviewer
                             and isinstance(row.get('custom_fields'), dict)
                             and all(row['custom_fields'].get(k) == v for k, v in fields.items()))
            except (RuntimeError, OSError, ValueError):
                valid = False
            self.checked = {mid: (time.monotonic(), valid)}
        return valid

    def rows(self):
        has_log = self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='review_events'").fetchone()
        join = """LEFT JOIN review_events e ON e.rowid=(
            SELECT max(rowid) FROM review_events WHERE ticket=t.id)""" if has_log else ''
        extra = 'e.stage,e.note,e.actor,e.stamp' if has_log else 'NULL stage,NULL note,NULL actor,NULL stamp'
        return self.db.execute(f"""SELECT t.id,t.status,t.desk,r.step,r.payload,r.due,{extra}
            FROM tasks t JOIN requests r ON r.id=t.id {join}
            WHERE r.phone=? AND t.desk='Delivery review' ORDER BY r.rowid DESC""",
            (self.phone,)).fetchall()

    def events(self, row):
        history = []
        if self.db.execute("SELECT 1 FROM sqlite_master WHERE name='review_events'").fetchone():
            history = [dict(r) for r in self.db.execute(
                'SELECT stage,stamp FROM review_events WHERE ticket=? ORDER BY rowid', (row['id'],))]
        if self.db.execute("SELECT 1 FROM sqlite_master WHERE name='confirmation_events'").fetchone():
            history.extend(dict(r) for r in self.db.execute(
                'SELECT * FROM confirmation_events WHERE ticket=? ORDER BY rowid', (row['id'],)))
        return history

    def snapshot(self) -> dict:
        cases = []
        for row in self.rows():
            event = json.loads(row['payload'])
            history = self.events(row)
            last = history[-1] if history else {}
            token = last.get('token', '')
            note = last.get('note', row['note'] or '')
            status = row['status']
            verified = row['step'] == 'verified'
            owner = last.get('actor') or row['actor'] or ''
            if status == 'resolved' and not token:
                status = 'legacy'
            if status == 'open':
                verified = verified and self.matches(event)
                owner = self.owner if verified else ''
                status = last.get('stage', status)
                if status == 'sending':
                    status = 'uncertain'
            cases.append(dict(id=row['id'], desk=row['desk'], status=status,
                              owner=owner, text=event['text'], verified=verified,
                              channel='Voice' if row['id'].startswith('voice:') else 'WhatsApp',
                              updated=last.get('stamp', row['due']), note=note,
                              history=[dict(stage=h['stage'],stamp=h['stamp']) for h in history],
                              token=token, prompt=prompt(note, token) if token else ''))
        return dict(cases=cases, demo=self.simulated, enabled=self.simulated or self.transport is not None)

    def record(self, mid, expected, stage, note, token='', reply=''):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            row = next((r for r in self.rows() if r['id'] == mid), None)
            if (not row or row['status'] != 'open' or row['step'] != 'verified'
                    or row['actor'] not in (None, self.owner)
                    or self.db.execute('SELECT 1 FROM blocked WHERE phone=?', (self.phone,)).fetchone()):
                raise ValueError
            history = self.events(row)
            last = history[-1] if history else {}
            if (last.get('stage', 'open') != expected
                    or (expected in ('sending','awaiting','confirmed') and last.get('token') != token)
                    or last.get('actor', self.owner) != self.owner):
                raise ValueError
            self.db.execute("""CREATE TABLE IF NOT EXISTS confirmation_events(
                ticket TEXT, stage TEXT, actor TEXT, note TEXT, stamp REAL, token TEXT, reply TEXT)""")
            self.db.execute('INSERT INTO confirmation_events VALUES (?,?,?,?,?,?,?)',
                            (mid, stage, self.owner, note, time.time(), token, reply))
            if stage == 'resolved':
                self.db.execute("UPDATE tasks SET status='resolved' WHERE id=?", (mid,))

    def advance(self, mid, status, note='', token=''):
        if not isinstance(note, str) or len(note.strip()) > 500:
            raise ValueError
        note = note.strip()
        row = next((r for r in self.rows() if r['id'] == mid), None)
        if (not row or row['status'] != 'open' or row['step'] != 'verified'
                or not self.matches(json.loads(row['payload']), fresh=True)):
            raise ValueError
        history = self.events(row)
        last = history[-1] if history else {}
        prior = last.get('stage', 'open')
        if self.simulated and prior == 'awaiting' and status in ('resolved','needs_review'):
            if not token or token != last['token']:
                raise ValueError
            answer = 'YES' if status == 'resolved' else 'NO'
            result = decision(f'{answer} {token}', token)
            self.record(mid, prior, result, last['note'], token, 'demo')
            if result == 'confirmed':
                self.record(mid, 'confirmed', 'resolved', last['note'], token)
            return
        if not status or status != NEXT.get(prior):
            raise ValueError
        if status != 'awaiting':
            self.record(mid, prior, status, '')
            return
        if not note or any(ord(c) < 32 for c in note):
            raise ValueError
        code = secrets.token_hex(4).upper()
        if self.transport:
            cursor = self.db.execute('SELECT stamp FROM inbound_cursor WHERE phone=? AND agent=?',
                                     (self.phone,self.transport.agent)).fetchone()
            messages = self.transport.messages()
            if (not cursor or not messages or messages[-1][0] != timestamp(cursor[0])
                    or classify(messages[-1][2]) == 'stop'):
                raise ValueError
            self.record(mid, prior, 'sending', note, code)
            try:
                self.transport.send(note, code)
            except (RuntimeError, ValueError, OSError):
                self.record(mid, 'sending', 'uncertain', note, code)
                return
            prior = 'sending'
        elif not self.simulated:
            raise ValueError
        self.record(mid, prior, 'awaiting', note, code)

    def poll(self):
        if not self.transport:
            return
        for row in self.rows():
            if row['status'] != 'open' or row['step'] != 'verified':
                continue
            history = self.events(row)
            if not history:
                continue
            last = history[-1]
            if last['stage'] not in ('awaiting','confirmed') or last['actor'] != self.owner:
                continue
            mid, token, note = row['id'], last['token'], last['note']
            if self.db.execute('SELECT 1 FROM blocked WHERE phone=?', (self.phone,)).fetchone():
                continue
            sent = next((e for e in reversed(history)
                         if e['stage'] == 'sending' and e.get('token') == token), None)
            if not sent:
                continue
            reply = self.transport.response(token, sent['stamp'])
            if not reply:
                continue
            stage, message_id = reply
            if stage == 'needs_review':
                self.record(mid, last['stage'], stage, note, token, message_id)
                continue
            if last['stage'] == 'awaiting':
                self.record(mid, 'awaiting', stage, note, token, message_id)
            self.transport.close(json.loads(row['payload']))
            self.record(mid, 'confirmed', 'resolved', note, token)
            self.checked.clear()


class Server(HTTPServer):
    def __init__(self, queue, port=0):
        super().__init__(('127.0.0.1', port), OperationsHandler)
        self.queue = queue
        self.host = f'127.0.0.1:{self.server_port}'


    def service_actions(self):
        if self.queue.transport and time.monotonic() >= getattr(self, 'next_poll', 0):
            self.next_poll = time.monotonic() + 15
            try:
                self.queue.poll()
            except (RuntimeError, OSError, sqlite3.Error, ValueError, KeyError, TypeError):
                print('Customer check incomplete. Case remains open.', flush=True)


class OperationsHandler(Handler):
    def log_message(self, format, *args):
        pass

    def state(self):
        try:
            data = cast(Server, self.server).queue.snapshot()
        except (sqlite3.Error, ValueError, KeyError):
            return self.reply(b'{}', 'application/json', 503)
        self.reply(json.dumps(data).encode(), 'application/json')

    def do_GET(self):
        if self.headers.get('Host') != cast(Server, self.server).host:
            return self.send_error(404)
        if self.path == '/queue':
            return self.state()
        files = {'/': ('operations.html', 'text/html'), '/operations.js': ('operations.js', 'text/javascript'),
                 '/operations.css': ('operations.css', 'text/css')}
        if self.path not in files:
            return self.send_error(404)
        name, mime = files[self.path]
        self.reply(Path(__file__).with_name(name).read_bytes(), mime)

    def do_POST(self):
        server = cast(Server, self.server)
        if (self.path != '/queue' or self.headers.get('Host') != server.host
                or self.headers.get('Origin') != 'http://' + server.host
                or self.headers.get('X-Desk') != '1'
                or self.headers.get_content_type() != 'application/json'):
            return self.send_error(403)
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 8192:
                raise ValueError
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict) or not all(isinstance(data.get(k), str) for k in ('id','status')):
                raise ValueError
        except (ValueError, RecursionError):
            return self.reply(b'{}', 'application/json', 400)
        try:
            if data['status'] == 'reset' and server.queue.simulated:
                server.queue.db.close()
                server.queue = Queue.demo()
            else:
                server.queue.advance(data['id'], data['status'], data.get('note', ''), token=data.get('token', ''))
        except (ValueError, sqlite3.Error, RuntimeError, OSError, KeyError, TypeError):
            return self.reply(b'{}', 'application/json', 409)
        self.state()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--reviewer', default='Vikas Sharma')
    parser.add_argument('--approved-template', help='Enable authorized live confirmations and CMS closure')
    parser.add_argument('--port', type=int, default=0)
    args = parser.parse_args()
    queue = Queue.live(Path(__file__).with_name('support.db'), args.reviewer, args.approved_template) if args.live else Queue.demo()
    with Server(queue, args.port) as server:
        print(f'Operations at http://{server.host}/', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            queue.db.close()


