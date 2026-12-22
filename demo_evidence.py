"""Render pre-redacted demo records from UTF-8 JSON stdin to standalone HTML stdout."""
import json
import re
import sys
from html import escape


FIELDS = ('label', 'language', 'received', 'reply', 'delivery', 'code', 'cms', 'task', 'assignment')
STATUS = (
    ('delivery', 'WhatsApp delivery'), ('code', 'Provider code'),
    ('cms', 'Kipps CMS'), ('task', 'Review task'), ('assignment', 'Staff assignment'),
)

STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#f5f6ee;color:#143e35;font:16px/1.5 "Segoe UI",sans-serif}
main,header>div{width:min(1060px,92%);margin:auto}
header{background:#103b33;color:white;padding:24px 0}
header>div,section{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
strong,dt{font-weight:650}
strong{font-size:24px;letter-spacing:-.04em}
header span{color:#d4ec98}
h1,h2,p,dl,dd{margin:0}
h1{font-size:clamp(30px,5vw,50px);line-height:1.15;letter-spacing:-.045em;margin:34px 0 8px}
main>p,dt,footer{color:#50645b;font-size:14px}
article{margin:22px 0;border:1px solid #d9e0d5;border-radius:16px;background:white;overflow:hidden}
section,.messages,.outcome{padding:18px clamp(16px,3vw,28px)}
section{background:#e6eddf}
h2{letter-spacing:-.03em;font-size:22px}
dl{display:grid;gap:20px}
.messages{grid-template-columns:2fr 3fr}
.outcome{border-top:1px solid #d9e0d5;grid-template-columns:repeat(5,1fr);font-weight:600}
dd{margin-top:6px}
.warn{color:#9a3412}
bdi{white-space:pre-wrap;overflow-wrap:anywhere}
footer{padding:6px 0 34px}
@media(max-width:760px){.messages{grid-template-columns:1fr}.outcome{grid-template-columns:1fr 1fr}}
@media print{body{background:white;font-size:11pt}header,header span{background:white;color:#103b33}
header{padding:0}article{break-inside:avoid}h1{font-size:24pt}main,header>div{width:100%}}
"""


def text(value):
    if not isinstance(value, str):
        raise ValueError('Expected a string')
    # Reject common identifiers instead of silently altering evidence. Review names before use.
    if re.search(r'(?i)wamid\.|\S+@\S+\.\S+|\b(?:bearer|api-key)\s+\S+|\d{10,}|\+\d[ ()-]*(?:\d[ ()-]*){9,}', value):
        raise ValueError('Redact private identifiers before rendering')
    return f'<bdi>{escape(value)}</bdi>'


def case(row):
    if not isinstance(row, dict) or not set(FIELDS).issubset(row):
        raise ValueError('Missing test fields')
    data = {key: text(row[key]) for key in FIELDS}
    outcomes = []
    for key, label in STATUS:
        warning = re.search(r'fail|error|reject|blocked|undelivered|not delivered', row[key], re.I)
        css = ' class="warn"' if warning else ''
        outcomes.append(f'<div><dt>{label}</dt><dd{css}>{data[key]}</dd></div>')
    return f"""<article>
<section><h2>{data['label']}</h2><span>{data['language']}</span></section>
<dl class="messages">
<div><dt>Received</dt><dd>{data['received']}</dd></div>
<div><dt>First agent message</dt><dd>{data['reply']}</dd></div>
</dl><dl class="outcome">{''.join(outcomes)}</dl>
</article>"""


def render(report):
    if not isinstance(report, dict) or not isinstance(report.get('tests'), list) or not report['tests']:
        raise ValueError('Expected a nonempty tests list')
    checked = text(report['checked'])
    rows = '\n'.join(case(row) for row in report['tests'])
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>KavachWA | Delivery dispute evidence</title><style>{STYLE}</style></head>
<body><header><div><strong>KavachWA</strong><span>WhatsApp support · Live demo test sender</span></div></header>
<main><h1>Delivery dispute evidence</h1><p>Checked {checked}</p>
{rows}
<footer>Delivery, CMS verification and staff assignment are separate checks. A generated reply can fail to reach WhatsApp.</footer>
</main></body></html>"""


if __name__ == '__main__':
    try:
        html = render(json.loads(sys.stdin.buffer.read().decode('utf-8-sig')))
    except (KeyError, ValueError, TypeError):
        raise SystemExit('Invalid input. Check the required fields and redact private identifiers.') from None
    sys.stdout.buffer.write(html.encode('utf-8'))
