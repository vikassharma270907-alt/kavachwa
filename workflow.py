"""Single-worker contact desk. Times are Unix seconds."""
import json
import re
import sqlite3

from routing import classify

ROUTES = {"callback": "Callback desk", "urgent": "Priority desk",
          "delivery_dispute": "Delivery review",
          "human": "Supervisor", "stop": "Opted out", "resolved": "Closed"}


class Desk:
    def __init__(self, path, api, delays=(300, 3600), *, support_only=False):
        self.support_only = support_only
        self.api, self.delays = api, delays
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS requests(
                id TEXT PRIMARY KEY, phone TEXT, payload TEXT, step TEXT,
                due INTEGER, failures INTEGER DEFAULT 0, error TEXT);
            CREATE TABLE IF NOT EXISTS tasks(
                id TEXT PRIMARY KEY, desk TEXT, status TEXT DEFAULT 'open');
            CREATE TABLE IF NOT EXISTS blocked(phone TEXT PRIMARY KEY);
        """)
        # An interrupted send may already have reached the provider.
        with self.db:
            self.db.execute("UPDATE requests SET step='review', error=step WHERE step LIKE 'sending%'")

    def receive(self, data, now):
        if not isinstance(data, dict):
            raise ValueError
        e = {k: data.get(k, '') for k in ('message_id', 'phone', 'text', 'intent')}
        if not all(isinstance(v, str) and v.strip() for v in e.values()):
            raise ValueError
        mid, phone = e['message_id'], e['phone']
        if (not re.fullmatch(r'[+][1-9][0-9]{7,14}', phone)
                or len(mid) > 256 or len(e['text']) > 2000 or e['intent'] not in ROUTES):
            raise ValueError
        # Protect the HTTP path even when the agent suggests a callback.
        detected = classify(e['text'])
        if e['intent'] != 'stop' and detected in ('stop', 'delivery_dispute'):
            e['intent'] = detected
        e['consent'] = data.get('consent') is True
        with self.db:
            sql = self.db.execute
            if sql("SELECT 1 FROM requests WHERE id=?", (mid,)).fetchone():
                return 'duplicate'
            if e['intent'] == 'stop':
                sql("INSERT OR IGNORE INTO blocked VALUES (?)", (phone,))
            elif sql("SELECT 1 FROM blocked WHERE phone=?", (phone,)).fetchone():
                return 'blocked'
            # One current conversation per sender. Keep history for the operator.
            sql("""UPDATE tasks SET status='superseded' WHERE status='open'
                   AND id IN (SELECT id FROM requests WHERE phone=?)""", (phone,))
            sql("""UPDATE requests SET step='cancelled' WHERE phone=?
                   AND step IN ('save','route','verify','first','second')""", (phone,))
            sql("INSERT INTO requests(id,phone,payload,step,due) VALUES (?,?,?,'save',?)",
                (mid, phone, json.dumps(e), now))
        return 'queued'

    def tick(self, now):
        rows = self.db.execute("""SELECT * FROM requests WHERE due<=?
            AND step IN ('save','route','verify','first','second') ORDER BY due LIMIT 20""", (now,)).fetchall()
        for row in rows:
            self.advance(row, now)

    def advance(self, row, now):
        mid, step = row['id'], row['step']
        e = json.loads(row['payload'])
        route = ROUTES[e['intent']]
        follow = e['consent'] and e['intent'] in ('callback', 'urgent')
        sending = step in ('first', 'second')
        delay = 0
        try:
            if step == 'save':
                self.api.save(e, 'Received')
                with self.db:
                    if e['intent'] not in ('stop', 'resolved'):
                        self.db.execute("INSERT OR IGNORE INTO tasks(id,desk) VALUES (?,?)", (mid, route))
                nxt = 'route'
            elif step == 'route':
                self.api.save(e, route)
                if self.support_only:
                    nxt = 'verify'
                else:
                    nxt, delay = ('first', self.delays[0]) if follow else ('done', 0)
            elif step == 'verify':
                self.api.verify(e, route)
                nxt = 'verified'
            else:
                number = 1 if step == 'first' else 2
                with self.db:
                    self.db.execute("UPDATE requests SET step=? WHERE id=?", ('sending'+str(number), mid))
                self.api.send(e, number)
                nxt, delay = ('second', self.delays[1]) if number == 1 else ('done', 0)
        except (RuntimeError, OSError) as exc:
            count = row['failures'] + 1
            nxt = 'review' if sending or count >= 3 else step
            with self.db:
                self.db.execute("UPDATE requests SET step=?,due=?,failures=?,error=? WHERE id=?",
                                (nxt, now + 5 * count, count, step + ' ' + type(exc).__name__, mid))
            return
        with self.db:
            self.db.execute("UPDATE requests SET step=?,due=?,failures=0,error=NULL WHERE id=?",
                            (nxt, now + delay, mid))
