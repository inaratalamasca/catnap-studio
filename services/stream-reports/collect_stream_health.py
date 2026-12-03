#!/usr/bin/env python3
"""Collect bounded Catnap stream observations on Armin without exposing raw logs."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from aiu_schedule import refresh_schedule

VERSION = "1.1.0"
# 1.1.0: also keep a private cache of the public AIU calendar.
MAX_JSON = 1024 * 1024
MAX_EVENTS = 120
LIVE_URL = "https://listen.catnapradio.com/radio/live.mp3"
STATUS_PAGES = {
    "discord": ("https://discordstatus.com/api/v2/summary.json", ("API", "Voice", "Web")),
    "twitch": ("https://status.twitch.com/api/v2/summary.json", ("Video (Watching)", "Video (Broadcasting)", "Chat")),
    "cloudflare": ("https://www.cloudflarestatus.com/api/v2/summary.json", ("CDN/Cache", "DNS")),
}
WEB_ENDPOINTS = {
    "aiu_uploader": ("https://uploader.aiu.fm/", "GET"),
    "suno_home": ("https://suno.com/", "HEAD"),
    "youtube_home": ("https://www.youtube.com/", "HEAD"),
}
RRD_TARGETS = {
    "isp_hop": "/data/XfinityHops/Xfinity1.rrd",
    "cloudflare_dns": "/data/DNS/CloudflareDNS1.rrd",
    "google_dns": "/data/DNS/GoogleDNS1.rrd",
    "us_east": "/data/USA/MIT.rrd",
    "europe": "/data/Europe/Switzerland/CernIXP.rrd",
}
RADIO_CONTAINERS = {
    "live_gateway": "catnap-audio",
    "radio_source": "catnap-audio-radio",
    "radio_bridge": "catnap-audio-radio-bridge",
}
EVENT_CLASSES = (
    (r"source disconnected|publisher (?:disconnected|closed)|source (?:lost|ended|not ready)", "source_disconnected"),
    (r"is publishing|source connected|source is ready|starting source", "source_connected"),
    (r"buffer (?:overrun|underrun)|queue (?:is )?full|dropped (?:audio|packets?)|packets? lost", "buffer_or_loss"),
    (r"timed out|timeout|connection reset|broken pipe|connection refused", "connection_fault"),
    (r"\berror\b|\bERR\b|\bfailed\b", "error"),
)
STATUS_CODES = {"operational", "degraded_performance", "partial_outage", "major_outage", "under_maintenance"}
INDICATORS = {"none", "minor", "major", "critical", "maintenance"}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


def epoch():
    return int(datetime.now(timezone.utc).timestamp())


def command(args, *, timeout=8):
    try:
        proc = subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout + proc.stderr


def read_json(raw):
    if raw is None or len(raw) > MAX_JSON:
        return None
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else None
    except (ValueError, RecursionError):
        return None


def request(url, *, method="GET"):
    return build_opener(NoRedirect()).open(Request(
        url, method=method, headers={"User-Agent": "Catnap-Stream-Check/1.3", "Cache-Control": "no-cache"}
    ), timeout=4)


def status_page(url, names):
    result = {"at": epoch(), "state": "unavailable"}
    try:
        with request(url) as response:
            data = read_json(response.read(MAX_JSON + 1))
        if data is None:
            return result
        overall = data.get("status") or {}
        indicator = overall.get("indicator")
        by_name = {c.get("name"): c.get("status") for c in data.get("components", []) if isinstance(c, dict)}
        result["components"] = {name: by_name[name] for name in names if by_name.get(name) in STATUS_CODES}
        result["state"] = indicator if indicator in INDICATORS else "unavailable"
    except (OSError, URLError, TimeoutError, TypeError, AttributeError):
        pass
    return result


def web_reachability(url, method):
    result = {"at": epoch(), "state": "unavailable"}
    try:
        with request(url, method=method) as reply:
            result.update(http=reply.status, state="reachable")
    except HTTPError as error:
        result.update(http=error.code, state="redirect" if 300 <= error.code < 400 else "http_error")
        error.close()
    except (OSError, URLError, TimeoutError):
        pass
    return result


def public_audio():
    result = {"at": epoch(), "state": "unavailable"}
    try:
        with request(LIVE_URL) as reply:
            result["http"] = reply.status
            content_type = reply.headers.get_content_type()
            result["state"] = "audio_received" if content_type.startswith("audio/") and reply.read(1) else "no_audio"
    except HTTPError as error:
        result["http"] = error.code
        result["state"] = "off_air_or_unavailable" if error.code == 404 else "http_error"
        error.close()
    except (OSError, URLError, TimeoutError):
        pass
    return result


def local_api(container, port, route):
    value = command(["docker", "inspect", "--format", "{{.State.Pid}}", container])
    if value is None or not value.strip().isdigit() or int(value.strip()) < 2:
        return None
    return read_json(command([
        "nsenter", "-t", value.strip(), "-n", "curl", "-fsS", "--max-time", "4",
        "http://127.0.0.1:" + str(port) + route,
    ]))


def live_gateway():
    data = local_api(RADIO_CONTAINERS["live_gateway"], 9997, "/v3/paths/list")
    if data is None or "items" not in data or data["items"] is not None and not isinstance(data["items"], list):
        return {"state": "unavailable"}
    ready = sum(row.get("ready") is True for row in data["items"] or [] if isinstance(row, dict))
    return {"state": "live" if ready else "off_air", "ready_paths": ready}


def radio_source():
    data = local_api(RADIO_CONTAINERS["radio_source"], 8000, "/status-json.xsl")
    info = data.get("icestats") if data is not None else None
    if not isinstance(info, dict):
        return {"state": "unavailable"}
    return {"state": "live" if info.get("source") else "off_air"}


def radio_events(component, container):
    body = command(["docker", "logs", "--timestamps", "--since", "6m", "--tail", "180", container])
    if body is None:
        return {"available": False, "events": []}
    events = []
    for line in body.splitlines():
        timestamp, _, message = line.partition(" ")
        if not timestamp or not message:
            continue
        try:
            when = int(datetime.fromisoformat(timestamp.replace("Z", "+00:00")).timestamp())
        except ValueError:
            continue
        kind = next((label for rx, label in EVENT_CLASSES if re.search(rx, message, re.IGNORECASE)), None)
        if kind:
            # Never include source URLs, client addresses, keys, or raw log text.
            events.append({"at": when, "component": component, "kind": kind})
    return {"available": True, "events": events[-MAX_EVENTS:]}


def measurement(value):
    try:
        result = float(value)
        return result if math.isfinite(result) and result >= 0 else None
    except ValueError:
        return None


def parse_rrd(body, current_time):
    if not body or "median" not in body.splitlines()[0]:
        return {"state": "unavailable", "samples": []}
    columns = body.splitlines()[0].split()
    if "loss" not in columns:
        return {"state": "unavailable", "samples": []}
    probe_count = sum(re.fullmatch(r"ping[0-9]+", column) is not None for column in columns)
    records = []
    for line in body.splitlines()[1:]:
        timestamp, sep, row = line.partition(":")
        parts = row.split()
        if not sep or not timestamp.strip().isdigit() or len(parts) != len(columns):
            continue
        when = int(timestamp)
        if when > current_time:
            continue
        seconds = measurement(parts[columns.index("median")])
        loss = measurement(parts[columns.index("loss")])
        if seconds is None and loss is None:
            continue
        records.append({
            "at": when, "median_ms": None if seconds is None else round(seconds * 1000, 1),
            "lost_probes": loss, "probes": probe_count,
        })
    return {"state": "sampled" if records else "unavailable", "samples": records[-5:]}


def smokeping(path):
    current = epoch()
    body = command(["docker", "exec", "smokeping", "rrdtool", "fetch", path, "AVERAGE", "--start", "-900", "--end", "now"])
    return parse_rrd(body, current)


def collect():
    with ThreadPoolExecutor(max_workers=12) as executor:
        statuses = {name: executor.submit(status_page, *settings) for name, settings in STATUS_PAGES.items()}
        radio = {name: executor.submit(check) for name, check in {
            "live_gateway": live_gateway, "radio_source": radio_source, "public_radio": public_audio,
        }.items()}
        logs = {name: executor.submit(radio_events, name, container) for name, container in RADIO_CONTAINERS.items()}
        probes = {name: executor.submit(smokeping, path) for name, path in RRD_TARGETS.items()}
        websites = {name: executor.submit(web_reachability, *settings) for name, settings in WEB_ENDPOINTS.items()}
        snapshot = {
            "collector_version": VERSION,
            "provider_status": {name: future.result() for name, future in statuses.items()},
            "radio": {name: future.result() for name, future in radio.items()},
            "radio_logs": {name: future.result() for name, future in logs.items()},
            "smokeping": {name: future.result() for name, future in probes.items()},
            "web_reachability": {name: future.result() for name, future in websites.items()},
        }
        return {**snapshot, "collected_at": epoch()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--group", type=int)
    args = parser.parse_args()
    report = collect()
    refresh_schedule(args.output.with_name("aiu-schedule.json"), group=args.group)
    with tempfile.NamedTemporaryFile(dir=args.output.parent, prefix=".stream-health-", mode="w", delete=False) as f:
        temp = Path(f.name)
        try:
            json.dump(report, f, separators=(",", ":"))
            f.write("\n")
            f.flush()
            if args.group is not None:
                os.fchown(f.fileno(), -1, args.group)
            os.fchmod(f.fileno(), 0o640)
            os.replace(temp, args.output)
        finally:
            temp.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
