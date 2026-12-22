"""Loopback-only practice console. One shared fictional contact per process."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
from typing import cast

from practice import Practice


class Session:
    def __init__(self):
        self.desk = Practice()
        self.history = []
        self.duplicates = 0

    def act(self, data):
        if not isinstance(data, dict):
            raise ValueError
        action = data.get('action')
        desk = self.desk
        if action == 'reset':
            desk.desk.db.close()
            self.__init__()
        elif action == 'message':
            text = data.get('text')
            if not isinstance(text, str):
                raise ValueError
            result = desk.message(text.strip(), data.get('consent') is True)
            self.record(result, text.strip())
        elif action == 'replay' and desk.last:
            result = desk.replay()
            if result == 'duplicate':
                self.duplicates += 1
            self.record('Replay', result)
        elif action == 'next' and desk.snapshot()['pending']:
            self.record('Reminder preview', desk.advance().split(' | ')[-1])
        elif action == 'close' and desk.snapshot()['tasks']:
            self.record('Operator', desk.close_task())
        elif action == 'stop' and desk.last and desk.snapshot()['stage'] != 'Opted out':
            desk.message('STOP')
            self.record('Customer', 'STOP')
        elif action != 'state':
            raise ValueError
        return dict(**self.desk.snapshot(), history=self.history, duplicates=self.duplicates,
                    consent=bool(self.desk.last and self.desk.last['consent']))

    def record(self, label, detail):
        self.history.insert(0, dict(minute=self.desk.now // 60, label=label, detail=detail))
        del self.history[50:]


class LocalServer(HTTPServer):
    def __init__(self, port=0):
        super().__init__(('127.0.0.1', port), Handler)
        self.session = Session()
        self.host = f'127.0.0.1:{self.server_port}'

    def server_close(self):
        if hasattr(self, 'session'):
            self.session.desk.desk.db.close()
        super().server_close()


class Handler(BaseHTTPRequestHandler):
    timeout = 4

    def reply(self, data, mime, status=200):
        self.send_response(status)
        self.send_header('Content-Type', mime + '; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Security-Policy', "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        pages = {'/': ('dashboard.html', 'text/html'), '/dashboard.css': ('dashboard.css', 'text/css'),
                 '/dashboard.js': ('dashboard.js', 'text/javascript')}
        if self.headers.get('Host') != cast(LocalServer, self.server).host or self.path not in pages:
            return self.send_error(404)
        name, mime = pages[self.path]
        self.reply(Path(__file__).with_name(name).read_bytes(), mime)

    def do_POST(self):
        server = cast(LocalServer, self.server)
        if (self.path != '/practice' or self.headers.get('Host') != server.host
                or self.headers.get('Origin') != 'http://' + server.host
                or self.headers.get_content_type() != 'application/json'):
            return self.send_error(403)
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 16384:
                raise ValueError
            state = server.session.act(json.loads(self.rfile.read(size)))
        except (ValueError, RecursionError):
            return self.reply(b'{}', 'application/json', 400)
        self.reply(json.dumps(state).encode(), 'application/json')


if __name__ == '__main__':
    with LocalServer() as server:
        print(f'Offline practice at http://{server.host}/  |  Ctrl+C to end')
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
