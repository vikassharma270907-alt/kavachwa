"""Single-sender, inbound-only demo. Run one worker exclusively on support.db."""
from datetime import datetime
import json
import os
import re
import time
from uuid import UUID

from kipps import CONTACTS, Kipps
from routing import classify
from workflow import Desk, ROUTES

POLL_ERRORS = (RuntimeError, ValueError, KeyError, TypeError, OSError)


def log(*parts):
    print(time.strftime('%H:%M:%S'), *parts, flush=True)


def resolve_reviewer(api, name):
    if not name.strip():
        raise ValueError('Set KIPPS_REVIEWER to an exact staff name')
    staff = api._request('GET', CONTACTS + 'assignees/', expect_list=True)
    matches = [person for person in staff if person.get('name') == name]
    if len(matches) != 1:
        raise ValueError('Expected exactly one matching Kipps reviewer')
    return str(UUID(str(matches[0]['id'])))


class Worker:
    def __init__(self, api, phone, agent, path='support.db', *, reviewer=None):
        if not re.fullmatch(r'\+[1-9][0-9]{7,14}', phone) or not agent:
            raise ValueError('Configure KIPPS_TEST_PHONE and KIPPS_AGENT_UUID')
        self.api, self.phone, self.agent = api, phone, agent
        self.reviewer = reviewer
        self.last_reply = None
        self.desk = Desk(path, self, support_only=True)
        self.db = self.desk.db
        self.db.execute("""CREATE TABLE IF NOT EXISTS inbound_cursor(
            phone TEXT, agent TEXT, stamp TEXT, PRIMARY KEY(phone, agent))""")

    def check_contact(self, event):
        if event['phone'] != self.phone:
            raise RuntimeError('Unexpected sender')
        row = self.api._find(self.phone)
        fields = row.get('custom_fields') if row else None
        if not isinstance(fields, dict):
            raise RuntimeError('Missing test contact')
        prior = self.db.execute("""SELECT id,payload FROM requests WHERE phone=?
            AND step='verified' ORDER BY rowid DESC LIMIT 1""", (self.phone,)).fetchone()
        allowed = [Kipps._fields(event, stage) for stage in ('Received', ROUTES[event['intent']])]
        if prior:
            old = json.loads(prior['payload'])
            allowed.append(Kipps._fields(old, ROUTES[old['intent']]))
            if self.db.execute("SELECT 1 FROM tasks WHERE id=? AND status='resolved'",
                               (prior['id'],)).fetchone():
                allowed.append(Kipps._fields(old, 'Closed'))
        elif not any(fields.get(k) for k in allowed[0]):
            return row
        if not any(all(fields.get(k) == v for k, v in case.items()) for case in allowed):
            raise RuntimeError('CMS case changed')
        return row

    def save(self, event, stage):
        row = self.check_contact(event)
        try:
            contact = UUID(str(row.get('id')))
        except ValueError:
            raise RuntimeError('Invalid contact ID') from None
        data = {'custom_fields': row['custom_fields'] | Kipps._fields(event, stage)}
        if self.reviewer and event['intent'] == 'delivery_dispute':
            if row.get('assignee') not in (None, self.reviewer):
                raise RuntimeError('Another reviewer owns this contact')
            if stage == ROUTES['delivery_dispute']:
                data['assignee'] = self.reviewer
        self.api._request('PATCH', f'{CONTACTS}{contact}/', data)

    def verify(self, event, stage):
        self.api.verify(event, stage)
        if self.reviewer and event['intent'] == 'delivery_dispute':
            contact = self.api._find(self.phone)
            if not contact or contact.get('assignee') != self.reviewer:
                raise RuntimeError('Reviewer readback mismatch')
            log('Kipps contact reviewer verified')

    def observe_reply(self, messages):
        # Replies and receipts can arrive after the inbound cursor has advanced.
        # Never log message contents, customer details or untrusted error strings.
        def timestamp(message):
            try:
                return datetime.fromisoformat(message['created_at'].replace('Z', '+00:00')).timestamp()
            except (AttributeError, KeyError, TypeError, ValueError, OSError, OverflowError):
                return float('-inf')

        reply = max((m for m in messages if m.get('role') == 'assistant'),
                    key=timestamp, default=None)
        if not reply:
            return
        body = ' '.join(str(reply.get('content') or '').lower().split())
        result = 'text present' if body else 'empty'
        if 'something went wrong while processing your message' in body:
            result = 'processing error'
        status = reply.get('delivery_status')
        if status not in ('sent', 'delivered', 'read', 'delivery_failed', 'failed', 'pending'):
            status = 'unknown'
        state = (reply.get('message_id'), reply.get('created_at'), result, status)
        if state != self.last_reply:
            log('WhatsApp assistant', result, 'delivery', status)
            self.last_reply = state

    def intake(self):
        result = self.api._request('GET', '/integrations/whatsapp-conversation-by-number/?search='
                                   + self.phone[1:])
        if result.get('next') or len(result['results']) != 1:
            raise ValueError('Ambiguous chat')
        chat = result['results'][0]
        if (str(chat['phone_number']).removeprefix('+') != self.phone[1:]
                or chat['whatsapp_agent_uuid'] != self.agent):
            raise ValueError('Wrong chat')
        self.observe_reply(chat['messages'])
        messages = sorted(
            ((datetime.fromisoformat(m['created_at'].replace('Z', '+00:00')), m)
             for m in chat['messages'] if m['role'] == 'user'), key=lambda pair: pair[0])
        if not messages:
            raise ValueError('Expected existing test conversation')
        cursor = self.db.execute('SELECT stamp FROM inbound_cursor WHERE phone=? AND agent=?',
                                 (self.phone, self.agent)).fetchone()
        latest = messages[-1][0]
        if cursor:
            since = datetime.fromisoformat(cursor[0])
            if latest <= since:
                return
            events = []
            for stamp, message in messages:
                if stamp <= since:
                    continue
                text = message.get('content') or ''
                intent = classify(text)
                if intent in ('stop', 'delivery_dispute'):
                    events.append(dict(message_id=message['message_id'], text=text, phone=self.phone,
                                       intent=intent, consent=False))
            if events:
                event = next((e for e in events if e['intent'] == 'stop'), events[-1])
                # STOP must take effect locally even if the CMS cannot be reached.
                # Worker.save still checks ownership and field consistency before writing.
                if event['intent'] != 'stop':
                    self.check_contact(event)
                log('Inbound', event['intent'], self.desk.receive(event, int(time.time())))
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO inbound_cursor VALUES (?,?,?)',
                            (self.phone, self.agent, latest.isoformat()))
        if not cursor:
            log('Ready. Existing conversation baselined.')

    def poll(self):
        try:
            self.intake()
        except POLL_ERRORS:
            # A trusted voice case does not depend on WhatsApp availability.
            # Preserve the intake failure for the main loop's retry reporting.
            self._advance_pending(voice_only=True)
            raise
        self._advance_pending()

    def _advance_pending(self, *, voice_only=False):
        scope = """AND id GLOB 'voice:?*'
                   AND json_extract(payload, '$.intent')='delivery_dispute'
                   AND NOT EXISTS (SELECT 1 FROM blocked WHERE phone=requests.phone)
                """ if voice_only else ''
        for _ in range(3):
            now = int(time.time())
            row = self.db.execute(f"""SELECT * FROM requests WHERE phone=? AND due<=?
                AND step IN ('save','route','verify') {scope} ORDER BY rowid LIMIT 1""",
                                  (self.phone, now)).fetchone()
            if not row:
                break
            self.desk.advance(row, now)
            status = self.db.execute("""SELECT step, desk, status FROM requests
                LEFT JOIN tasks USING(id) WHERE requests.id=?""", (row['id'],)).fetchone()
            log('CMS', status['step'], '| Task', status['desk'] or '-', status['status'] or '-')


if __name__ == '__main__':
    client = Kipps(support_only=True)
    owner = resolve_reviewer(client, os.environ.get('KIPPS_REVIEWER', ''))
    worker = Worker(client, os.environ['KIPPS_TEST_PHONE'],
                    os.environ['KIPPS_AGENT_UUID'], reviewer=owner)
    log('Reviewer matched. Starting automatic intake.')
    try:
        while True:
            try:
                worker.poll()
            except POLL_ERRORS as exc:
                log('Check failed, retrying', type(exc).__name__)
            time.sleep(8)
    except KeyboardInterrupt:
        pass
    finally:
        worker.db.close()
