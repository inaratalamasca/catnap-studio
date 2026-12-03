'use strict';

// v1.0.1: render the ten-minute report count from the local helper.
const VERSION = '1.0.1';
const byId = name => document.getElementById(name);
const buttons = Array.from(document.querySelectorAll('[data-mark]'));
const fragment = location.hash.slice(1);
if (/^[a-f0-9]{48}$/.test(fragment)) {
  sessionStorage.setItem('catnap-pairing', fragment);
  history.replaceState(null, '', '/');
}
const pairing = sessionStorage.getItem('catnap-pairing');
let state = null;
let busy = false;

async function api(path, data = {}, binary = false) {
  if (!pairing) throw new Error('Open Catnap Stream Check from the app menu.');
  const reply = await fetch('/api/' + path, {
    method: 'POST', headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + pairing },
    body: JSON.stringify(data), cache: 'no-store', redirect: 'error', signal: AbortSignal.timeout(55000)
  });
  if (!reply.ok) {
    const problem = await reply.json();
    throw new Error(problem.error || 'Couldn’t reach the helper.');
  }
  return binary ? reply.blob() : reply.json();
}

function render() {
  const count = state?.count ?? 0;
  const ready = count > 0 && state?.ready === count;
  for (const el of buttons) el.disabled = busy || !state || count >= 8;
  byId('save').disabled = busy || !ready;
  byId('send').disabled = busy || !ready;
  byId('reset').hidden = !ready;
  byId('reset').disabled = busy;
  const signal = byId('connection');
  signal.textContent = state ? 'Checking Artemis' : 'Helper disconnected';
  signal.dataset.state = state ? 'good' : 'bad';

  for (const [id, value] of [['cpu', state?.latest.cpuPct], ['memory', state?.latest.memoryPct]]) {
    byId(id).value = value ?? 0;
    byId(id + '-text').textContent = value == null ? '—' : Math.round(value) + '%';
  }
  const ping = state?.latest.cloudPingMs;
  byId('ping').textContent = ping == null ? '—' : Math.round(ping) + ' ms';
}

async function update() {
  try {
    const next = await api('status');
    if (state?.ready < next.count && next.ready === next.count && !busy) {
      byId('status').textContent = next.count === 1 ? '1 glitch ready to send.' : next.count + ' glitches ready to send.';
    }
    state = next;
  } catch (error) {
    state = null;
    if (!busy) byId('status').textContent = error.message;
  }
  render();
}

async function schedule() {
  const activity = byId('recent-report-count');
  try {
    const { scheduled, recentReports10m } = await api('schedule');
    activity.hidden = !Number.isInteger(recentReports10m) || recentReports10m < 0;
    activity.textContent = activity.hidden ? '' : `${recentReports10m} ${recentReports10m === 1 ? 'report' : 'reports'} · last 10 min`;
    byId('show').placeholder = scheduled?.name || 'No AIU slot listed';
    byId('scheduled').textContent = scheduled?.name ? 'AIU schedule · ' + scheduled.name : 'Type a show name if you know it.';
  } catch {
    byId('show').placeholder = 'Type a show name';
    byId('scheduled').textContent = 'AIU schedule unavailable';
    activity.hidden = true;
  }
}

async function action(path, data) {
  if (busy) return;
  busy = true;
  render();
  try {
    if (path === 'mark') {
      state = await api(path, data);
      byId('status').textContent = 'Glitch marked. Gathering audio details…';
    } else if (path === 'send') {
      byId('status').textContent = 'Sending to Catnap…';
      const { code } = await api(path);
      byId('status').textContent = 'Sent to Catnap. Code ' + code;
    } else if (path === 'save') {
      const file = await api(path, {}, true);
      const url = URL.createObjectURL(file);
      const link = document.createElement('a');
      link.href = url;
      link.download = 'Catnap-Linux-Stream-Check.zip';
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      byId('status').textContent = 'Full report saved.';
    } else {
      state = await api('reset');
      byId('status').textContent = 'Ready for the next glitch.';
    }
  } catch (error) {
    byId('status').textContent = error.message;
  } finally {
    busy = false;
    render();
  }
}

for (const button of buttons) {
  button.addEventListener('click', () => action('mark', {
    perspective: button.dataset.mark, platform: byId('platform').value, show: byId('show').value.trim()
  }));
}
for (const id of ['send', 'save', 'reset']) byId(id).addEventListener('click', () => action(id));
update();
schedule();
setInterval(update, 3000);
setInterval(schedule, 60000);
