"""Offline replay. Never reads production settings."""
import json
from pathlib import Path
from workflow import Desk

SAMPLE = json.loads(Path(__file__).with_name('sample.json').read_text())
MESSAGES = ["Your callback request is in the queue. Is now a good time? Reply STOP to opt out.",
            "Still need a call? Reply with a convenient time or STOP to opt out."]


class Simulator:
    def __init__(self):
        self.contacts = {}
        self.messages = []

    def save(self, event, stage):
        self.contacts[event['phone']] = (event['text'], stage)

    def send(self, event, number):
        self.messages.append((event['phone'], MESSAGES[number-1]))


if __name__ == '__main__':
    api = Simulator()
    desk = Desk(':memory:', api)
    print('OFFLINE | simulated agent classification and APIs | accelerated clock')
    print('WhatsApp:', SAMPLE['text'])
    print('Agent intent:', SAMPLE['intent'])
    print('Inbound:', desk.receive(SAMPLE, 0), '| Replay:', desk.receive(SAMPLE, 0))
    for t in (0, 1, 301, 3901):
        desk.tick(t)
        print(f'+{t}s | CMS:', api.contacts[SAMPLE['phone']][1],
              '| next:', desk.db.execute('SELECT step FROM requests').fetchone()[0])
        if t == 0:
            print('Task:', dict(desk.db.execute('SELECT * FROM tasks').fetchone()))
        if api.messages:
            print('WhatsApp:', api.messages[-1][1])
    desk.db.close()
