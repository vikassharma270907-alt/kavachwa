"""Customer confirmation transport. The caller persists the send attempt first."""
from datetime import datetime, timezone
from uuid import UUID

from kipps import CONTACTS, TEMPLATES, Kipps
from routing import classify


def prompt(note, token):
    return f'KavachWA update: {note} Kya issue solve ho gaya? Reply YES {token} ya NO {token}.'


def decision(text, token):
    parts = text.strip().upper().split()
    if len(parts) == 2 and parts[1] == token:
        if parts[0] in ('YES', 'HAAN', 'हाँ'):
            return 'confirmed'
        if parts[0] in ('NO', 'NAHI', 'नहीं'):
            return 'needs_review'
    return None


def timestamp(value):
    stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if stamp.tzinfo is None:
        raise ValueError('Missing time zone')
    return stamp.astimezone(timezone.utc).timestamp()


class Confirmation:
    def __init__(self, api, phone, agent, reviewer, template):
        self.api, self.phone, self.agent = api, phone, agent
        self.reviewer, self.template = reviewer, template

    def messages(self):
        data = self.api._request('GET', '/integrations/whatsapp-conversation-by-number/?search='
                                 + self.phone[1:])
        [chat] = data['results']
        if (data.get('next') or str(chat['phone_number']).removeprefix('+') != self.phone[1:]
                or chat['whatsapp_agent_uuid'] != self.agent):
            raise ValueError('Unexpected conversation')
        return sorted((timestamp(m['created_at']), m['message_id'], m['content'] or '')
                      for m in chat['messages'] if m['role'] == 'user')

    def send(self, note, token):
        body = [{'type': 'text', 'text': v} for v in (note, token, token)]
        self.api._request('POST', TEMPLATES, {
            'agent_uuid': self.agent, 'to': self.phone, 'template_name': self.template,
            'template_components': [{'type': 'body', 'parameters': body}]})

    def response(self, token, since):
        recent = [(mid, text) for stamp, mid, text in self.messages() if stamp > since]
        if not recent or any(classify(t) in ('stop', 'delivery_dispute') for _, t in recent):
            return None
        for mid, text in reversed(recent):
            result = decision(text, token)
            if mid and result:
                return result, mid
            # Ignore courtesy follow-ups only. Ambiguous updates hold closure.
            if text.strip().casefold().strip('!. ') not in ('thanks', 'thank you', 'धन्यवाद', 'shukriya'):
                return None
        return None

    def close(self, event):
        row = self.api._find(self.phone)
        if not row or row.get('assignee') != self.reviewer or event['phone'] != self.phone:
            raise ValueError('Reviewer mismatch')
        fields = row.get('custom_fields')
        for stage in ('Closed', 'Delivery review'):
            expected = Kipps._fields(event, stage)
            if isinstance(fields, dict) and all(fields.get(k) == v for k,v in expected.items()):
                if stage == 'Closed':
                    return
                contact = UUID(str(row['id']))
                self.api._request('PATCH', f'{CONTACTS}{contact}/',
                                  {'custom_fields': fields | {'request_stage': 'Closed'}})
                self.api.verify(event, 'Closed')
                return
        raise ValueError('Case changed')
