"""Interactive, offline callback rehearsal with one fictional customer."""
from demo import SAMPLE, Simulator
from routing import classify
from workflow import Desk


class Practice:
    def __init__(self):
        self.api = Simulator()
        self.desk = Desk(':memory:', self.api)
        self.now = 0
        self.last = None
        self.serial = 0

    def message(self, text, consent=False):
        if not text.strip() or len(text) > 2000:
            raise ValueError('Enter 1 to 2000 characters.')
        self.serial += 1
        self.last = dict(phone=SAMPLE['phone'], text=text, intent=classify(text),
                         consent=consent, message_id=f'practice-{self.serial}')
        result = self.desk.receive(self.last, self.now)
        self.desk.tick(self.now)
        self.desk.tick(self.now)
        return f"{self.last['intent']} / {result}"

    def replay(self):
        if self.last is None:
            return 'No message to replay.'
        return self.desk.receive(self.last, self.now)

    def advance(self):
        row = self.desk.db.execute(
            "SELECT due FROM requests WHERE step IN ('first','second') ORDER BY due LIMIT 1"
        ).fetchone()
        if row is None:
            return 'No reminder scheduled.'
        self.now = row['due']
        self.desk.tick(self.now)
        return f'+{self.now // 60} min | Preview only | {self.api.messages[-1][1]}'

    def close_task(self):
        db = self.desk.db
        with db:
            task = db.execute("SELECT id FROM tasks WHERE status='open'").fetchone()
            if task is None:
                return 'No open task.'
            db.execute("UPDATE tasks SET status='closed' WHERE id=?", task)
            db.execute("UPDATE requests SET step='cancelled' WHERE id=? AND step IN ('first','second')", task)
        phone = SAMPLE['phone']
        self.api.contacts[phone] = (self.api.contacts[phone][0], 'Closed')
        return 'Task closed. Remaining reminders cancelled.'

    def snapshot(self):
        stage = self.api.contacts.get(SAMPLE['phone'], ('', 'New'))[1]
        tasks = self.desk.db.execute("SELECT count(*) FROM tasks WHERE status='open'").fetchone()[0]
        pending = self.desk.db.execute(
            "SELECT step FROM requests WHERE step IN ('first','second')"
        ).fetchone()
        return dict(stage=stage, tasks=tasks, pending=pending[0] if pending else None,
                    previews=len(self.api.messages), minute=self.now // 60)

    def status(self):
        state = self.snapshot()
        return (f"Contact: {state['stage']} | Open tasks: {state['tasks']} | "
                f"Next reminder: {state['pending'] or 'none'} | Previews: {state['previews']}")


def main():
    print('Callback Desk | offline rules | fictional customer | no network')
    print('Type a message, e.g. Please call me today')
    print('/next advances to a reminder, /replay repeats the last ID, /close finishes the task, /quit exits.')
    session = Practice()
    commands = {'/next': session.advance, '/replay': session.replay, '/close': session.close_task}
    try:
        while True:
            text = input('Customer > ').strip()
            if text == '/quit':
                break
            if text in commands:
                print(commands[text]())
            elif text.startswith('/'):
                print('Unknown command.')
            else:
                consent = False
                if classify(text) in ('callback', 'urgent'):
                    consent = input('Explicit permission for two reminders? [y/N] ').strip().lower() == 'y'
                try:
                    print(session.message(text, consent))
                except ValueError as exc:
                    print(exc)
            print(session.status())
    except (EOFError, KeyboardInterrupt):
        print()
    finally:
        session.desk.db.close()


if __name__ == '__main__':
    main()
