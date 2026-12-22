"""Import one operator-confirmed inbound Kipps dispute. Never send messages."""
from datetime import datetime
import json
import os
import re
import time

from kipps import Kipps
from routing import classify
from workflow import Desk


def fetch_event(api, phone, agent, expected):
    if not re.fullmatch(r'\+[1-9][0-9]{7,14}', phone) or not agent:
        raise ValueError('Expected E.164 sender and configured agent')
    if classify(expected) != 'delivery_dispute':
        raise ValueError('Expected a disputed delivery')
    result = api._request('GET', '/integrations/whatsapp-conversation-by-number/?search=' + phone[1:])
    if result.get('next') or len(result['results']) != 1:
        raise ValueError('Expected a unique conversation')
    chat = result['results'][0]
    if (str(chat['phone_number']).removeprefix('+') != phone[1:]
            or chat['whatsapp_agent_uuid'] != agent):
        raise ValueError('Sender or agent mismatch')
    inbound = [m for m in chat['messages'] if m['role'] == 'user']
    matches = [m for m in inbound if m['content'] == expected]
    if len(matches) != 1 or not matches[0].get('message_id'):
        raise ValueError('Expected one matching inbound message with provider ID')
    message = matches[0]
    # Kipps also returns offset-free timestamps within a single conversation.
    def timestamp(m):
        return datetime.fromisoformat(m['created_at'].removesuffix('Z') + (
            '+00:00' if m['created_at'].endswith('Z') else ''))

    when = timestamp(message)
    if any((timestamp(m).tzinfo is None) != (when.tzinfo is None) for m in inbound):
        raise ValueError('Mixed timestamp formats require review')
    if any(m is not message and timestamp(m) >= when for m in inbound):
        raise ValueError('A newer or simultaneous inbound message requires manual review')
    return dict(phone=phone, message_id=message['message_id'], text=message['content'],
                intent='delivery_dispute', consent=False)


def run(api, event, path='support.db'):
    contact = api._find(event['phone'])
    fields = contact.get('custom_fields') if contact else None
    if not isinstance(fields, dict):
        raise ValueError('Expected an existing contact with readable custom fields')
    if any(fields.get(k) for k in ('request_id', 'request_text', 'request_stage')):
        if (fields.get('request_id') != event['message_id'] or fields.get('request_text') != event['text']
                or fields.get('request_stage') not in ('Received', 'Delivery review')):
            raise ValueError('Existing case requires manual review')
    desk = Desk(path, api, support_only=True)
    try:
        mid = event['message_id']
        prior = desk.db.execute('SELECT payload FROM requests WHERE id=?', (mid,)).fetchone()
        if prior and json.loads(prior['payload']) != event:
            raise ValueError('Provider ID belongs to another request')
        if not prior and fields.get('request_stage'):
            raise ValueError('Existing CMS record has no local history')
        if desk.db.execute('SELECT 1 FROM requests WHERE phone=? AND id<>?',
                           (event['phone'], mid)).fetchone():
            raise ValueError('Sender already has local history')
        result = desk.receive(event, int(time.time()))
        if result == 'blocked':
            raise ValueError('Sender opted out')
        for _ in range(3):
            row = desk.db.execute('SELECT * FROM requests WHERE id=?', (mid,)).fetchone()
            if row['step'] not in ('save', 'route', 'verify') or row['due'] > time.time():
                break
            desk.advance(row, int(time.time()))
        status = desk.db.execute('SELECT step, error FROM requests WHERE id=?', (mid,)).fetchone()
        task = desk.db.execute('SELECT desk, status FROM tasks WHERE id=?', (mid,)).fetchone()
        print('Intake', result, '| CMS', status['step'], status['error'] or '',
              '| Task', tuple(task) if task else 'none')
        if status['step'] != 'verified' or not task or tuple(task) != ('Delivery review', 'open'):
            raise RuntimeError('Incomplete import. Inspect the queue before retrying.')
        api.verify(event, 'Delivery review')
    finally:
        desk.db.close()


if __name__ == '__main__':
    client = Kipps(support_only=True)
    run(client, fetch_event(client, input('Test sender (+countrycode...): ').strip(),
                            os.environ['KIPPS_AGENT_UUID'], input('Exact test dispute: ')))
