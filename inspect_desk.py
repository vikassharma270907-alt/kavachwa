"""Read only the local work queue, without printing phone numbers or messages."""
import sqlite3
import sys

if __name__ == '__main__':
    if sys.argv[1:] not in ([], ['--live'], ['--support']):
        sys.exit('Usage: python inspect_desk.py [--live | --support]')
    support = sys.argv[1:] == ['--support']
    name = 'support.db' if support else 'live.db' if sys.argv[1:] else 'sandbox.db'
    db = sqlite3.connect(f'file:{name}?mode=ro', uri=True)
    try:
        print('Request | Desk | Task | Next step | Error')
        for row in db.execute("""SELECT r.id, t.desk, t.status, r.step, r.error
            FROM requests r LEFT JOIN tasks t ON r.id=t.id
            WHERE t.status='open' OR r.step='review' OR (? AND r.step='verified')
            ORDER BY r.rowid DESC""", (support,)):
            print(' | '.join(ascii(v) if v else '-' for v in row))
    finally:
        db.close()
