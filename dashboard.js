'use strict';
const byId = id => document.getElementById(id);
const controls = [...document.querySelectorAll('button')];
const message = byId('message');
const consent = byId('consent');
function render(s) {
  for (const key of ['stage','tasks','duplicates','previews']) byId(key).textContent = s[key];
  byId('clock').textContent = '+' + s.minute + ' min';
  byId('submit').disabled = s.stage === 'Opted out';
  byId('reset').disabled = false;
  byId('next').disabled = !s.pending;
  byId('close').disabled = !s.tasks;
  byId('replay').disabled = !s.history.length;
  byId('stop').disabled = !s.history.length || s.stage === 'Opted out';
  let note = 'No reminders scheduled.';
  if (s.stage === 'Opted out') note = 'STOP received. Reset to start a new session.';
  else if (s.stage === 'Supervisor') note = 'A supervisor needs to review this request.';
  else if (s.stage === 'Delivery review') note = 'Check the courier scan against the customer report. Confirm a new delivery time with the customer before requesting a retry. No reminders scheduled.';
  else if (s.pending) note = s.pending === 'first' ? 'First reminder in 5 minutes.' : 'Final reminder in 60 minutes.';
  else if (s.tasks) note = s.consent ? 'Reminders complete. The task is still open.' : 'No permission for reminders. The task is open.';
  if (s.history[0]?.label === 'Replay') note = 'Duplicate ignored. ' + note;
  byId('note').textContent = note;
  byId('empty').hidden = s.history.length > 0;
  byId('events').replaceChildren(...s.history.map(entry => {
    const item = document.createElement('li');
    const label = document.createElement('span');
    label.textContent = '+' + entry.minute + ' min · ' + entry.label;
    item.append(label, document.createTextNode(entry.detail));
    return item;
  }));
  byId('events').scrollTop = 0;
}
let busy = false;
async function act(action) {
  if (busy) return;
  busy = true;
  controls.forEach(button => button.disabled = true);
  try {
    const response = await fetch('/practice', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body:JSON.stringify({action, text:message.value, consent:consent.checked})
    });
    if (!response.ok) throw new Error();
    render(await response.json());
    if (action === 'message' || action === 'reset') consent.checked = false;
    if (action === 'reset') {
      byId('example').selectedIndex = 0;
      message.value = byId('example').value;
    }
  } catch {
    byId('note').textContent = 'Refresh this page to check the session. Make sure dashboard.py is running.';
    byId('reset').disabled = false;
  } finally { busy = false; }
}
byId('form').onsubmit = event => {
  event.preventDefault();
  if (message.value.trim()) act('message');
  else message.focus();
};
byId('example').onchange = event => {
  message.value = event.target.value;
  consent.checked = false;
};
for (const action of ['next','close','replay','reset','stop']) byId(action).onclick = () => act(action);
act('state');
