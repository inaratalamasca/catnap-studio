'use strict';

// 1.3.0: extract numerical WebRTC counters in the browser from a user-selected Chrome dump.
const RTC_IMPORT_TYPES = new Set(['inbound-rtp', 'outbound-rtp', 'remote-inbound-rtp', 'candidate-pair']);
const RTC_IMPORT_METRICS = new Set([
  'jitter', 'packetsLost', 'packetsReceived', 'packetsSent', 'concealedSamples',
  'silentConcealedSamples', 'concealmentEvents', 'jitterBufferDelay', 'jitterBufferEmittedCount',
  'roundTripTime', 'framesDropped', 'freezeCount', 'totalFreezesDuration', 'audioLevel', 'totalSamplesReceived'
]);
const RTC_SITES = ['discord.com', 'discordapp.com', 'twitch.tv', 'listen.catnapradio.com'];
const RTC_TIME_MAX = 4102444800000;
const RTC_IMPORT_BYTES = 16 * 1024 * 1024;

function rtcSupportedSite(url) {
  try {
    const parsed = new URL(url);
    return parsed.protocol === 'https:' && RTC_SITES.some(
      site => parsed.hostname === site || parsed.hostname.endsWith('.' + site)
    );
  } catch {
    return false;
  }
}

async function rtcReadFile(file) {
  if (file.size > RTC_IMPORT_BYTES) throw new Error('Call stats file is too large.');
  const header = new Uint8Array(await file.slice(0, 2).arrayBuffer());
  if (header[0] !== 31 || header[1] !== 139) return file.text();
  const reader = file.stream().pipeThrough(new DecompressionStream('gzip')).getReader();
  const decoder = new TextDecoder();
  const parts = [];
  let size = 0;
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > RTC_IMPORT_BYTES) throw new Error('Call stats file is too large.');
      parts.push(decoder.decode(value, { stream: true }));
    }
  } finally {
    await reader.cancel().catch(() => {});
  }
  return parts.join('') + decoder.decode();
}

function rtcValues(series) {
  if (typeof series?.values !== 'string') return [];
  try {
    const values = JSON.parse(series.values);
    return Array.isArray(values) ? values : [];
  } catch {
    return [];
  }
}

function rtcTimestamp(value) {
  return typeof value === 'number' && Number.isFinite(value) && value > 0 && value <= RTC_TIME_MAX;
}

function rtcPoints(row, timestampRow, markedTimes, metric) {
  const values = rtcValues(row);
  const start = Date.parse(row.startTime);
  const end = Date.parse(row.endTime);
  if (!values.length || !rtcTimestamp(start) || !rtcTimestamp(end) || end < start) return null;
  const times = rtcValues(timestampRow);
  const measured = times.length === values.length && Math.trunc(times[0]) === start
    && Math.trunc(times[times.length - 1]) === end && times.every(rtcTimestamp);
  const points = [];
  for (const [index, value] of values.entries()) {
    if (!Number.isFinite(value) || Math.abs(value) > 1e15 || value < 0 && metric !== 'packetsLost') continue;
    const at = measured ? times[index] : start + (end - start) * index / Math.max(1, values.length - 1);
    points.push([Math.round(at), value]);
  }
  if (!points.length) return null;
  const nearby = points.filter(([at]) => markedTimes.some(mark => Math.abs(mark - at) <= 45000));
  const count = nearby.length > 90 ? 90 : nearby.length;
  const samples = count
    ? Array.from({ length: count }, (_, index) => nearby[Math.round(index * (nearby.length - 1) / Math.max(1, count - 1))])
    : points.slice(-90);
  return { samples, timestampBasis: measured ? 'sampled' : 'estimated' };
}

async function readWebRtcDump(file, marks) {
  const dump = JSON.parse(await rtcReadFile(file));
  const markedTimes = marks.map(mark => Date.parse(mark.time));
  const candidates = [];
  let track = 0;
  for (const peer of Object.values(dump?.PeerConnections ?? {})) {
    if (!rtcSupportedSite(peer?.url) || !peer.stats) continue;
    const tracks = new Map();
    for (const [key, row] of Object.entries(peer.stats)) {
      const split = key.lastIndexOf('-');
      const metric = key.slice(split + 1);
      if (split < 0 || !RTC_IMPORT_METRICS.has(metric) || !RTC_IMPORT_TYPES.has(row?.statsType)) continue;
      const id = key.slice(0, split);
      const points = rtcPoints(row, peer.stats[id + '-timestamp'], markedTimes, metric);
      if (!points) continue;
      if (!tracks.has(id)) tracks.set(id, ++track);
      const kind = rtcValues(peer.stats[id + '-kind']).at(-1);
      candidates.push({
        track: tracks.get(id),
        type: row.statsType,
        media: kind === 'audio' || kind === 'video' ? kind : 'unknown',
        metric,
        ...points
      });
    }
  }
  // Give audio and transport measurements priority when a dump contains many tracks.
  const priority = row => row.media === 'audio' ? 0 : row.type === 'candidate-pair' ? 1 : 2;
  return candidates.sort((a, b) => priority(a) - priority(b)).slice(0, 48);
}
