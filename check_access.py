"""Read-only preflight. Does not read contacts or send messages."""
import os
from kipps import Kipps


def check():
    api = Kipps(support_only=True)
    fields = api._request('GET', '/api/v1/contacts/custom-fields/', expect_list=True)
    missing = {'request_id', 'request_text', 'request_stage'} - {
        f.get('name') for f in fields if f.get('type') == 'text'}
    if missing:
        raise RuntimeError('Missing CMS text fields: ' + ', '.join(sorted(missing)))
    print('CMS read access verified. All three fields found.')
    agents = api._request('GET', '/integrations/external/whatsapp/agents/', expect_list=True)
    if not agents:
        raise RuntimeError('Zero WhatsApp agents visible. Check workspace, linked number and API permissions.')
    expected = os.getenv('KIPPS_AGENT_UUID', '').strip()
    if not expected:
        raise RuntimeError('Set KIPPS_AGENT_UUID to verify the intended agent.')
    for agent in agents:
        if agent.get('id') == expected:
            print('Agent visible. Template count:', int(agent.get('template_count', 0)))
            return
    raise RuntimeError('Agent not visible through the WhatsApp API. Check number and permissions.')


if __name__ == '__main__':
    try:
        check()
    except RuntimeError as error:
        raise SystemExit(str(error)) from None
