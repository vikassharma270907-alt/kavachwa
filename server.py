"""One process, one worker. Put behind TLS for a controlled test."""
import hmac
import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import cast

from workflow import Desk


class DeskServer(HTTPServer):
    auth: bytes
    desk: Desk


class Handler(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, format, *args):
        pass

    def do_POST(self):
        if self.path != '/request':
            return self.send_error(404)
        auth = self.headers.get('Authorization', '').encode()
        server = cast(DeskServer, self.server)
        authorized = hmac.compare_digest(auth, server.auth)
        try:
            size = int(self.headers.get('Content-Length', 0))
            if not 0 < size <= 16384:
                raise ValueError
            # Closing with unread POST bytes can reset the socket on Windows.
            # Consume only a bounded body and authenticate before parsing it.
            body = self.rfile.read(size)
            if not authorized:
                return self.send_error(401)
            event = json.loads(body)
            status = server.desk.receive(event, int(time.time()))
        except (ValueError, RecursionError):
            return self.send_error(400 if authorized else 401)
        body = json.dumps({'status': status}).encode()
        self.send_response(202 if status == 'queued' else 200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def create_server(desk, token, port=8080):
    if len(token) < 24 or not token.isascii():
        raise ValueError('Set WEBHOOK_TOKEN to a random ASCII secret (24+ characters)')
    server = DeskServer(('127.0.0.1', port), Handler)
    server.auth = ('Bearer ' + token).encode()
    server.desk = desk
    server.timeout = 0.5
    return server


if __name__ == '__main__':
    live = sys.argv[1:] == ['--live']
    support = sys.argv[1:] == ['--support']
    if sys.argv[1:] and not (live or support):
        sys.exit('Usage: python server.py [--live | --support]')
    if live or support:
        from kipps import Kipps
        desk = Desk('support.db' if support else 'live.db', Kipps(support_only=support),
                    support_only=support)
    else:
        from demo import Simulator

        class Console(Simulator):
            def save(self, event, stage):
                print('Mock CMS:', stage)

            def send(self, event, number):
                super().send(event, number)
                print('Mock WhatsApp:', self.messages[-1][1])

        desk = Desk('sandbox.db', Console(), (5, 10))
    with create_server(desk, os.getenv('WEBHOOK_TOKEN', '')) as server:
        print('LIVE CMS ONLY' if support else 'LIVE' if live else 'SANDBOX', 'http://127.0.0.1:8080/request')
        try:
            while True:
                server.handle_request()
                desk.tick(int(time.time()))
        finally:
            desk.db.close()
