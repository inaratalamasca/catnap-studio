'use strict';

// Change summary 1.4.2: show the last ten minutes of report activity.
const VERSION = '1.4.2';
const INBOX = '../api/reports';
const MARKS_API = '../api/marks';
const SCHEDULE_API = '../api/schedule';
const MAX_MARKS = 512;
const SUBMIT_TIMEOUT_MS = 15000;
const CAPTURE_LIMIT_MS = 2 * 60 * 60 * 1000;
const REQUEST_TIMEOUT_MS = 4000;
const DISCORD_COMPONENTS = ['API', 'Voice', 'Web'];
const STATUS_VALUES = new Set(['operational', 'degraded_performance', 'partial_outage', 'major_outage', 'under_maintenance']);
const started = new Date();
const startTick = performance.now();
const probes = [
  { id: 'catnap', url: '../live/probe.txt', name: 'Catnap web probe', period: 5000, readings: [] },
  { id: 'discord', url: 'https://discord.com/api/v10/gateway', name: 'Discord public API', period: 15000, readings: [] },
  { id: 'status', url: 'https://discordstatus.com/api/v2/summary.json', name: 'Discord status feed', period: 60000, readings: [] }
];
const marks = [];
const timers = [];
const markRequests = new Set();
let pendingReport;
let webRtc = [];
let lastVisibleTick = performance.now();
let lastTabLag = null;
const byId = id => document.getElementById(id);
const role = document.body.dataset.role === 'listener' ? 'listener' : 'host';
const markHint = 'Mark a glitch if you hear one.';

function reporterToken() {
  const key = 'catnap-check-source';
  const now = Date.now();
  try {
    const stored = JSON.parse(localStorage.getItem(key));
    if (/^[a-f0-9]{32}$/.test(stored?.id) && stored.expires > now) return stored.id;
  } catch {
    // Blocked browser storage still allows a report from this page.
  }
  const id = crypto.randomUUID().replaceAll('-', '');
  try { localStorage.setItem(key, JSON.stringify({ id, expires: now + 86400000 })); } catch {}
  return id;
}

const reporterId = reporterToken();

async function refreshSchedule() {
  const node = byId('scheduled-show');
  const name = byId('scheduled-show-name');
  const platform = byId('scheduled-show-platform');
  const activity = byId('recent-report-count');
  try {
    const reply = await fetch(SCHEDULE_API, {
      credentials: 'omit', cache: 'no-store', signal: AbortSignal.timeout(4000)
    });
    if (!reply.ok) throw new Error('Stream Check status unavailable.');
    const { scheduled, recentReports10m } = await reply.json();
    if (activity) {
      activity.hidden = !Number.isInteger(recentReports10m) || recentReports10m < 0;
      activity.textContent = activity.hidden ? '' : `${recentReports10m} ${recentReports10m === 1 ? 'report' : 'reports'} · last 10 min`;
    }
    if (!scheduled?.name) {
      node.hidden = true;
      return;
    }
    if (!name || !platform) {
      node.textContent = 'Scheduled on AIU · ' + scheduled.name;
    } else {
      const label = {
        discord: 'Discord',
        twitch: 'Twitch',
        catnap: 'Catnap Radio'
      }[scheduled.platform];
      name.textContent = scheduled.name;
      platform.textContent = label || '';
      platform.hidden = !label;
    }
    node.hidden = false;
  } catch {
    node.hidden = true;
    if (activity) activity.hidden = true;
  }
}

function stamp() {
  return { time: new Date().toISOString(), elapsedMs: Math.round(performance.now() - startTick), tabVisible: !document.hidden };
}

function discordComponents(body) {
  const result = {};
  for (const name of DISCORD_COMPONENTS) {
    const component = Array.isArray(body?.components) && body.components.find(item => item?.name === name);
    if (!STATUS_VALUES.has(component?.status)) return null;
    result[name] = component.status;
  }
  return result;
}

async function probe(target) {
  if (target.inFlight || performance.now() - startTick >= CAPTURE_LIMIT_MS) return;
  target.inFlight = true;
  target.lastStarted = performance.now();
  const reading = stamp();
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
  const t0 = performance.now();
  try {
    const url = target.id === 'catnap' ? target.url + '?t=' + Date.now() : target.url;
    const response = await fetch(url, { cache: 'no-store', credentials: 'omit', redirect: 'error',
      referrerPolicy: 'no-referrer', signal: controller.signal });
    reading.timeToHeadersMs = Math.round(performance.now() - t0);
    reading.http = response.status;
    reading.result = response.ok ? 'ok' : 'http_error';
    if (response.ok && target.id === 'status') {
      reading.components = discordComponents(await response.json());
      if (!reading.components) reading.result = 'status_unavailable';
    } else if (response.ok && target.id === 'catnap' && (await response.text()).trim() !== 'ok') {
      reading.result = 'unexpected_response';
    }
  } catch (error) {
    reading.result = error.name === 'AbortError' ? 'timeout' : 'unreachable';
  } finally {
    reading.totalMs = Math.round(performance.now() - t0);
    clearTimeout(timeout);
    target.readings.push(reading);
    target.inFlight = false;
    render();
  }
}

function lights() {
  const [catnap, discord, status] = probes.map(target => target.readings[target.readings.length - 1]);
  const values = Object.values(status?.components || {});
  const recent = probes[0].readings.slice(-4);
  const good = reading => reading?.result === 'ok';
  let webLight = ['waiting', 'Checking…'];
  if (!navigator.onLine || (recent.length >= 2 && recent.slice(-2).every(reading => !good(reading)))) {
    webLight = ['bad', 'Web check failed'];
  } else if (catnap && !good(catnap)) {
    webLight = ['warn', 'Missed a reply'];
  } else if (recent.filter(reading => good(reading) && reading.timeToHeadersMs >= 800).length >= 2) {
    webLight = ['warn', 'Slow replies'];
  } else if (good(catnap)) {
    webLight = ['good', catnap.timeToHeadersMs + ' ms'];
  }
  const discordLight = !discord ? ['waiting', 'Checking…']
    : good(discord) ? ['good', 'Site reached']
    : ['warn', 'Site check missed'];
  const statusLight = !status ? ['waiting', 'Checking…']
    : values.some(value => value.endsWith('_outage')) ? ['bad', 'Outage reported']
    : values.some(value => value !== 'operational') ? ['warn', 'Trouble reported']
    : values.length ? ['good', 'No trouble listed']
    : ['warn', 'Couldn’t check'];
  return { webLight, discordLight, statusLight, time: good(catnap) ? catnap.timeToHeadersMs : null };
}

function render() {
  const { webLight, discordLight, statusLight, time } = lights();
  for (const [id, [signal, text]] of [['catnap', webLight], ['discord', discordLight], ['status', statusLight]]) {
    byId(id + '-light').dataset.signal = signal;
    byId(id + '-value').textContent = text;
  }
  const meter = byId('web-speed');
  meter.hidden = time === null;
  meter.value = time ?? 0;
  byId('web-time').textContent = time === null ? '—' : time + ' ms';

  let title = 'Checking your connection';
  let hint = role === 'listener' ? 'Keep this open while you listen.' : 'Keep this open while you stream.';
  if (webLight[0] === 'bad') {
    title = 'The web check can’t connect';
    hint = 'See if other websites still open.';
  } else if (statusLight[0] === 'bad' || statusLight[0] === 'warn' && statusLight[1] === 'Trouble reported') {
    title = 'Discord reports trouble';
    hint = markHint;
  } else if (webLight[0] === 'warn') {
    title = 'Web replies are uneven';
    hint = markHint;
  } else if ([webLight, discordLight, statusLight].every(light => light[0] === 'good')) {
    title = 'Web checks look steady';
    hint = markHint;
  } else if (discordLight[0] === 'warn') {
    title = 'The Discord site check missed';
    hint = markHint;
  } else if (webLight[0] === 'good' && statusLight[0] === 'warn') {
    title = 'Web check looks steady';
    hint = markHint;
  }
  if (performance.now() - startTick >= CAPTURE_LIMIT_MS) {
    title = 'Check finished';
    hint = 'Send your report to Catnap.';
  }
  if (byId('headline').textContent !== title) byId('headline').textContent = title;
  if (byId('hint').textContent !== hint) byId('hint').textContent = hint;
}

function extraBrowserDetail() {
  const net = navigator.connection;
  return {
    online: navigator.onLine,
    effectiveType: ['slow-2g', '2g', '3g', '4g'].includes(net?.effectiveType) ? net.effectiveType : null,
    rttMs: net?.rtt ?? null,
    downlinkMbps: net?.downlink ?? null,
    saveData: net?.saveData ?? null,
    recentTabLagMs: document.hidden ? null : lastTabLag
  };
}

async function captureContext(entry) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 4500);
  try {
    const response = await fetch(MARKS_API, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}',
      credentials: 'omit', redirect: 'error', signal: controller.signal
    });
    if (response.ok) {
      const result = await response.json();
      if (/^[a-f0-9]{32}$/.test(result.contextId)) entry.contextId = result.contextId;
    }
  } catch {
    // Keep the local mark even if the server cannot add context.
  } finally {
    clearTimeout(timeout);
  }
}

function mark(who) {
  if (marks.length >= MAX_MARKS || performance.now() - startTick >= CAPTURE_LIMIT_MS) return;
  pendingReport = null;
  const entry = { ...stamp(), heardBy: who };
  if (byId('platform')?.value) entry.platform = byId('platform').value;
  const symptom = document.querySelector('input[name="symptom"]:checked');
  if (symptom) entry.symptom = symptom.value;
  if (byId('browser-detail').checked) entry.browserDetail = extraBrowserDetail();
  marks.push(entry);
  const request = captureContext(entry);
  markRequests.add(request);
  request.finally(() => markRequests.delete(request));
  for (const target of probes) {
    if (performance.now() - (target.lastStarted ?? 0) >= target.period * 0.8) probe(target);
  }
  byId('feedback').textContent = marks.length + (marks.length === 1 ? ' glitch marked.' : ' glitches marked.') + ' Click Send report.';
}

function buildReport() {
  return {
    tool: 'Catnap Radio Stream Check',
    edition: 'browser',
    version: VERSION,
    role,
    reporterId,
    platform: byId('platform')?.value ?? 'unknown',
    ...(byId('change')?.value ? { lastChange: byId('change').value } : {}),
    ...(webRtc.length ? { webRtc } : {}),
    startedUtc: started.toISOString(),
    savedUtc: new Date().toISOString(),
    glitchMarks: marks,
    readings: probes.map(({ name, period, readings }) => ({ name, intervalMs: period, readings })),
    lastLights: lights(),
    limits: ['HTTPS response times, not ICMP ping or stream transport.',
      'The browser cannot read system CPU, RAM, router ping or audio devices.',
      'Background tabs can take longer between checks. A published Discord status can lag problems.',
      'Nearby server readings and SmokePing history are attached only to reports sent to Catnap. They describe the Catnap server’s connection.'],
    howToRead: 'Compare each glitch with nearby HTTPS samples. Look at host vs listener marks. Identify the strongest pattern, say what cannot be ruled out, and suggest one next test that distinguishes the likely causes.'
  };
}

function saveReport() {
  const url = URL.createObjectURL(new Blob([JSON.stringify(buildReport(), null, 2) + '\n'], { type: 'application/json' }));
  const download = document.createElement('a');
  download.href = url;
  download.download = 'Stream-Check-Browser-' + started.toISOString().slice(0, 19).replaceAll(':', '-') + 'Z.json';
  document.body.append(download);
  download.click();
  download.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  byId('feedback').textContent = 'Report downloaded. Send that file.';
}

async function sendReport() {
  const button = byId('send-report');
  button.disabled = true;
  byId('feedback').textContent = 'Sending report…';
  await Promise.allSettled(markRequests);
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), SUBMIT_TIMEOUT_MS);
  // Keep the same snapshot on a retry so a lost response cannot leave a duplicate.
  const body = pendingReport ?? JSON.stringify(buildReport());
  pendingReport = body;
  try {
    const response = await fetch(INBOX, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body,
      credentials: 'omit',
      redirect: 'error',
      signal: controller.signal
    });
    if (!response.ok) throw new Error('Report was not accepted.');
    const receipt = await response.json();
    if (!/^[A-F0-9]{10}$/.test(receipt.code)) throw new Error('Missing receipt.');
    if (pendingReport === body) pendingReport = null;
    byId('feedback').textContent = 'Sent to Catnap. Code: ' + receipt.code;
  } catch {
    byId('feedback').textContent = 'Couldn’t send. Try again or save a copy.';
  } finally {
    clearTimeout(timeout);
    button.disabled = false;
  }
}

byId('send-report').addEventListener('click', sendReport);
byId('mark-local')?.addEventListener('click', () => mark('host'));
byId('mark-listener').addEventListener('click', () => mark('listener'));
byId('save-report').addEventListener('click', saveReport);
for (const id of ['platform', 'change']) {
  byId(id)?.addEventListener('change', () => { pendingReport = null; });
}
byId('rtc-file').addEventListener('change', async event => {
  const file = event.target.files[0];
  const output = byId('rtc-feedback');
  webRtc = [];
  pendingReport = null;
  output.textContent = file ? 'Reading the call stats…' : '';
  if (!file) return;
  let series = [];
  try {
    series = await readWebRtcDump(file, marks);
  } catch {
    if (event.target.files[0] === file) output.textContent = 'Couldn’t open this file. You can still send the report.';
    return;
  }
  if (event.target.files[0] !== file) return;
  webRtc = series;
  pendingReport = null;
  output.textContent = series.length ? 'Call stats added.' : 'No supported call stats found. You can still send the report.';
});
timers.push(setInterval(() => {
  const now = performance.now();
  lastTabLag = !document.hidden && byId('browser-detail').checked
    ? Math.min(600000, Math.max(0, Math.round(now - lastVisibleTick - 1000))) : null;
  lastVisibleTick = now;
}, 1000));
document.addEventListener('visibilitychange', () => {
  lastVisibleTick = performance.now();
  lastTabLag = null;
});
for (const button of document.querySelectorAll('button:disabled')) button.disabled = false;
for (const target of probes) {
  probe(target);
  timers.push(setInterval(() => probe(target), target.period));
}
for (const event of ['online', 'offline']) window.addEventListener(event, render);
refreshSchedule();
timers.push(setInterval(refreshSchedule, 60000));
setTimeout(() => {
  for (const timer of timers) clearInterval(timer);
  for (const id of ['mark-local', 'mark-listener']) {
    if (byId(id)) byId(id).disabled = true;
  }
  render();
}, CAPTURE_LIMIT_MS);
