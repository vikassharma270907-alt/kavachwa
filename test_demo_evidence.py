import json
import subprocess
import sys
import unittest
from pathlib import Path

from demo_evidence import render


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(label='Test A', language='Hindi', received='कोई नहीं आया',
                        reply='Test reply', delivery='delivery_failed', code='131037',
                        cms='Verified', task='Open', assignment='Unassigned')
        self.report = dict(tests=[self.row], checked='2026-12-20 10:30 IST')

    def test_cli_preserves_utf8_and_statuses(self):
        self.report['tests'] = [self.row, dict(self.row, label='Test B', delivery='Delivered', code='')]
        result = subprocess.run([sys.executable, str(Path(__file__).with_name('demo_evidence.py'))],
                                input=json.dumps(self.report, ensure_ascii=False).encode('utf-8'),
                                capture_output=True, check=True)
        page = result.stdout.decode('utf-8')
        for value in (*self.row.values(), self.report['checked'], 'Delivered', 'Test B'):
            self.assertIn(value, page)
        self.assertEqual(page.count('<article>'), 2)

    def test_escape_and_exclude_unknown_fields(self):
        self.row.update(reply='<script>alert(1)</script>', phone='+12025550101')
        page = render(self.report)
        self.assertIn('&lt;script&gt;', page)
        self.assertNotIn('<script>', page)
        self.assertNotIn(self.row['phone'], page)

    def test_bad_records_and_identifiers(self):
        for value in ('+1 (202) 555-0101', 'wamid.test', 'demo@example.com', None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                render(dict(tests=[dict(self.row, reply=value)], checked=''))
        with self.assertRaises(ValueError):
            render(dict(tests=[], checked=''))
