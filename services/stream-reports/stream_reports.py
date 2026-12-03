#!/usr/bin/env python3
"""Catnap's private Stream Check inbox, with a write-only HTTP endpoint."""

import argparse
import base64
import binascii
from hmac import compare_digest
from io import BytesIO
from contextlib import closing
from datetime import datetime, timezone
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import math
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
import zipfile

from aiu_schedule import current_slot, read_schedule, show_name
from incident_index import find_events, index_report, install_index

VERSION = "1.2.1"
# 1.2.1: publish a ten-minute aggregate count of accepted reports.
MAX_LINUX_ZIP = 2_000_000
MAX_LINUX_UNPACKED = 32 * 1024 * 1024
MAX_BODY = 4 * 1024 * 1024
MAX_STORED_BYTES = 128 * 1024 * 1024
MAX_REPORTS = 256
MAX_LINUX_REPORTS = 64
MAX_LINUX_STORED_BYTES = 32 * 1024 * 1024
RETENTION_DAYS = 14
ACTIVITY_WINDOW_SECONDS = 10 * 60
ORIGIN = "https://catnapradio.com"
MARK_RETENTION = 3 * 3600
MAX_PENDING_MARKS = 5000
MAX_CONTEXT_BYTES = 128 * 1024
TELEMETRY_FRESH_SECONDS = 150
LOG_WINDOW_SECONDS = 120
SYMPTOMS = ("dropout", "speed", "garble", "no_sound", "other")
LAST_CHANGES = ("left_fullscreen", "entered_fullscreen", "switched_view", "rejoined", "cleared", "other")
PLATFORMS = ("unknown", "catnap", "discord", "twitch", "other")
PERSPECTIVES = ("host_self", "host_audience", "listener_self")
NETWORK_TYPES = ("slow-2g", "2g", "3g", "4g")
RTC_METRICS = {
    "jitter", "packetsLost", "packetsReceived", "packetsSent", "concealedSamples",
    "silentConcealedSamples", "concealmentEvents", "jitterBufferDelay",
    "jitterBufferEmittedCount", "roundTripTime", "framesDropped", "freezeCount",
    "totalFreezesDuration", "audioLevel", "totalSamplesReceived",
}
RTC_TYPES = ("inbound-rtp", "outbound-rtp", "remote-inbound-rtp", "candidate-pair")
SNAPSHOT_ID = re.compile(r"[a-f0-9]{32}")
DURATION_MS = 7_260_000
WEB_RESULTS = ("ok", "http_error", "status_unavailable", "unexpected_response", "timeout", "unreachable")
COMPONENTS = ("API", "Voice", "Web")
COMPONENT_STATUS = ("operational", "degraded_performance", "partial_outage", "major_outage", "under_maintenance")
WEB_PROBES = {"Catnap web probe": 5000, "Discord public API": 15000, "Discord status feed": 60000}
WINDOWS_SITES = ("Discord", "Discord status", "Suno", "AIU Uploader")
PING_REASONS = (
    "Success", "NoReply", "TimedOut", "PingError", "Unavailable", "Unknown",
    "DestinationNetworkUnreachable", "DestinationHostUnreachable", "DestinationProtocolUnreachable",
    "DestinationPortUnreachable", "DestinationUnreachable", "DestinationScopeMismatch",
    "BadRoute", "PacketTooBig", "TtlExpired", "TtlReassemblyTimeExceeded", "TimeExceeded",
    "NoResources", "BadOption", "BadDestination", "ParameterProblem", "SourceQuench",
    "BadHeader", "UnrecognizedNextHeader", "IcmpError", "HardwareError", "HostUnreachable",
    "NetworkUnreachable", "NetworkDown", "ConnectionReset", "AccessDenied", "OperationAborted",
)
SITE_REASONS = (
    "Success", "NameResolutionFailure", "ConnectFailure", "ReceiveFailure", "SendFailure",
    "PipelineFailure", "RequestCanceled", "ProtocolError", "ConnectionClosed", "TrustFailure",
    "SecureChannelFailure", "ServerProtocolViolation", "KeepAliveFailure", "Pending",
    "Timeout", "ProxyNameResolutionFailure", "UnknownError", "MessageLengthLimitExceeded",
    "CacheEntryNotFound", "RequestProhibitedByCachePolicy", "RequestProhibitedByProxy",
    "ReadingUnavailable",
)
APPS = ("chrome", "msedge", "brave", "firefox", "opera", "vivaldi", "chromium", "zen",
        "discord", "discordcanary", "discordptb", "audiodg")
WINDOWS_INFO = re.compile(
    r"(?:Windows(?: 10| 11)?(?: (?:[0-9]{2}H[12]|[0-9]{4}))? \(build [0-9]+\.[0-9]+\)"
    r"|Windows build unavailable) \| [0-9]{1,5} logical CPUs"
)
APP_LOADS = re.compile(
    r"(?:(?:" + "|".join(APPS) + r")(?:=[0-9]{1,6}(?:\.[0-9])?%|\(CPU n/a\))(?: |$)){0,12}"
)
LINK = re.compile(
    r"(?:Unavailable|No IPv4 route|(?:Wi-Fi|Ethernet-type|Tunnel/PPP|Other adapter)"
    r"/(?:Up|Down|Testing|Unknown|Dormant|NotPresent|LowerLayerDown))"
)


class InvalidReport(ValueError):
    """A supplied value falls outside the report schema."""


class InboxFull(RuntimeError):
    """The inbox has reached a storage limit."""


def mapping(value):
    if not isinstance(value, dict):
        raise InvalidReport("Expected a JSON object.")
    return value


def items(value, limit):
    if not isinstance(value, list) or len(value) > limit:
        raise InvalidReport("Invalid reading list.")
    return value


def choice(value, allowed):
    if not isinstance(value, str) or value not in allowed:
        raise InvalidReport("Unknown diagnostic value.")
    return value


def number(value, maximum, *, nullable=False, integer=False, minimum=0):
    if value is None and nullable:
        return None
    if type(value) not in ((int,) if integer else (int, float)) or not minimum <= value <= maximum:
        raise InvalidReport("Invalid measurement.")
    if isinstance(value, float) and not math.isfinite(value):
        raise InvalidReport("Invalid measurement.")
    return value


def flag(value):
    if type(value) is not bool:
        raise InvalidReport("Invalid flag.")
    return value


def timestamp(value):
    if not isinstance(value, str) or len(value) > 35:
        raise InvalidReport("Invalid timestamp.")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.utcoffset() is None or not 2020 <= parsed.year <= 2100:
            raise ValueError
        return parsed.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    except (ValueError, OverflowError) as error:
        raise InvalidReport("Invalid timestamp.") from error


def match(value, pattern, maximum):
    if not isinstance(value, str) or len(value) > maximum or pattern.fullmatch(value) is None:
        raise InvalidReport("Invalid diagnostic value.")
    return value


def sample_stamp(row, *, browser=False):
    result = {
        "time": timestamp(row.get("time")),
        "elapsedMs": number(row.get("elapsedMs"), DURATION_MS, integer=True),
    }
    if browser:
        result["tabVisible"] = flag(row.get("tabVisible"))
    return result


def components(value):
    row = mapping(value)
    return {name: choice(row.get(name), COMPONENT_STATUS) for name in COMPONENTS}


def web_reading(value, status_probe):
    row = mapping(value)
    result = {
        **sample_stamp(row, browser=True),
        "http": number(row.get("http"), 599, nullable=True, integer=True),
        "timeToHeadersMs": number(row.get("timeToHeadersMs"), 600_000, nullable=True, integer=True),
        "totalMs": number(row.get("totalMs"), 600_000, integer=True),
        "result": choice(row.get("result"), WEB_RESULTS),
    }
    if status_probe and row.get("components") is not None:
        result["components"] = components(row["components"])
    return result


def browser_readings(source):
    result = {}
    for value in items(source.get("readings"), len(WEB_PROBES)):
        row = mapping(value)
        name = choice(row.get("name"), WEB_PROBES)
        interval = WEB_PROBES[name]
        if name in result or row.get("intervalMs") != interval:
            raise InvalidReport("Invalid browser probe.")
        result[name] = {
            "name": name,
            "intervalMs": interval,
            "readings": [web_reading(r, name == "Discord status feed")
                         for r in items(row.get("readings"), DURATION_MS // interval + 514)],
        }
    if set(result) != set(WEB_PROBES):
        raise InvalidReport("Missing browser probes.")
    return list(result.values())


def ping(value):
    row = mapping(value)
    state = choice(row.get("state"), ("Reply", "NoReply", "Unavailable"))
    result = {"state": state, "milliseconds": number(row.get("milliseconds"), 600_000, integer=True)}
    reason = row.get("reason")
    if isinstance(reason, str) and reason in PING_REASONS:
        result["reason"] = reason
    return result


def windows_sample(value):
    row = mapping(value)
    return {
        **sample_stamp(row),
        "cpu": number(row.get("cpu"), 100, nullable=True),
        "core": number(row.get("core"), 100, nullable=True),
        "memory": number(row.get("memory"), 100, nullable=True, integer=True),
        "freeMiB": number(row.get("freeMiB"), 64 * 1024 * 1024, nullable=True, integer=True),
        "upMbps": number(row.get("upMbps"), 10_000_000, nullable=True),
        "downMbps": number(row.get("downMbps"), 10_000_000, nullable=True),
        "errors": number(row.get("errors"), 2**63 - 1, nullable=True, integer=True),
        "discards": number(row.get("discards"), 2**63 - 1, nullable=True, integer=True),
        "link": match(row.get("link"), LINK, 32),
        "apps": match(row.get("apps"), APP_LOADS, 280),
        "audio": choice(row.get("audio"), ("Unavailable", "Present", "Missing", "Changed")),
        "routeChanged": flag(row.get("routeChanged")),
        "splitRoute": flag(row.get("splitRoute")),
        "collectorSlow": flag(row.get("collectorSlow")),
        "router": ping(row.get("router")),
        "cloudflare": ping(row.get("cloudflare")),
        "google": ping(row.get("google")),
    }


def windows_site(value):
    row = mapping(value)
    site = choice(row.get("site"), WINDOWS_SITES)
    result = {
        "site": site,
        "time": timestamp(row.get("time")),
        "http": number(row.get("http"), 599, nullable=True, integer=True),
        "milliseconds": number(row.get("milliseconds"), 600_000, integer=True),
        "outcome": choice(row.get("outcome"), ("ok", "limited", "http_error", "unreachable")),
    }
    reason = row.get("reason")
    if isinstance(reason, str) and reason in SITE_REASONS:
        result["reason"] = reason
    if site == "Discord status" and row.get("components") is not None:
        result["components"] = components(row["components"])
    return result


def browser_detail(value):
    row = mapping(value)
    return {
        "online": flag(row.get("online")),
        "effectiveType": None if row.get("effectiveType") is None else choice(row["effectiveType"], NETWORK_TYPES),
        "rttMs": number(row.get("rttMs"), 600_000, nullable=True),
        "downlinkMbps": number(row.get("downlinkMbps"), 100_000, nullable=True),
        "saveData": None if row.get("saveData") is None else flag(row["saveData"]),
        "recentTabLagMs": number(row.get("recentTabLagMs"), 600_000, nullable=True),
    }


def rtc_readings(values):
    result = []
    for value in items(values, 48):
        row = mapping(value)
        series = {
            "type": choice(row.get("type"), RTC_TYPES),
            "metric": choice(row.get("metric"), RTC_METRICS),
            "track": number(row.get("track"), 200_000, integer=True),
            "media": choice(row.get("media"), ("audio", "video", "unknown")),
            "timestampBasis": choice(row.get("timestampBasis"), ("sampled", "estimated")),
            "samples": [],
        }
        for point in items(row.get("samples"), 90):
            pair = items(point, 2)
            if len(pair) != 2:
                raise InvalidReport("Invalid media sample.")
            series["samples"].append([
                number(pair[0], 4_102_444_800_000, integer=True),
                number(pair[1], 10**15, minimum=-10**15 if series["metric"] == "packetsLost" else 0),
            ])
        result.append(series)
    return result


def linux_summary(value):
    row = mapping(value)
    fields = {"cpuPct": 100, "memoryPct": 100, "cloudPingMs": 10000, "routerPingMs": 10000,
              "pipewireErrors": 10**12, "audioNodes": 10000, "logWarnings": 10000}
    return {field: number(row.get(field), maximum, nullable=True) for field, maximum in fields.items()}


def normalize_mark(value, edition):
    mark = mapping(value)
    result = {
        **sample_stamp(mark, browser=edition == "browser"),
        "heardBy": choice(mark.get("heardBy"), ("host", "listener")),
    }
    if edition == "linux":
        result["perspective"] = choice(mark.get("perspective"), PERSPECTIVES)
        result["linuxSummary"] = linux_summary(mark.get("linuxSummary", {}))
    if edition in ("browser", "linux"):
        if mark.get("platform") is not None:
            result["platform"] = choice(mark["platform"], PLATFORMS)
        if edition == "linux" and (name := show_name(mark.get("show"))):
            result["show"] = name
        if mark.get("symptom") is not None:
            result["symptom"] = choice(mark["symptom"], SYMPTOMS)
        if mark.get("contextId") is not None:
            result["contextId"] = match(mark["contextId"], SNAPSHOT_ID, 32)
        if edition == "browser" and mark.get("browserDetail") is not None:
            result["browserDetail"] = browser_detail(mark["browserDetail"])
    return result


def linux_archive(value):
    maximum = (MAX_LINUX_ZIP + 2) // 3 * 4
    if not isinstance(value, str) or len(value) > maximum:
        raise InvalidReport("Invalid Linux archive size.")
    try:
        archive = base64.b64decode(value, validate=True)
        if len(archive) > MAX_LINUX_ZIP or not archive.startswith(b"PK\x03\x04"):
            raise InvalidReport("Invalid Linux archive.")
        with zipfile.ZipFile(BytesIO(archive)) as src:
            entries = src.infolist()
            if not 1 <= len(entries) <= 9 or sum(entry.file_size for entry in entries) > MAX_LINUX_UNPACKED:
                raise InvalidReport("Invalid Linux archive contents.")
            names = {entry.filename for entry in entries}
            if len(names) != len(entries) or "session.json" not in names:
                raise InvalidReport("Invalid Linux archive names.")
            for entry in entries:
                if (not re.fullmatch(r"session\.json|mark-[0-9]{2}\.json", entry.filename)
                        or entry.flag_bits & 1 or entry.compress_type != zipfile.ZIP_DEFLATED):
                    raise InvalidReport("Invalid Linux archive entry.")
    except (binascii.Error, zipfile.BadZipFile, NotImplementedError) as error:
        raise InvalidReport("Invalid Linux archive.") from error
    return value


def normalize(value):
    source = mapping(value)
    edition = choice(source.get("edition"), ("browser", "windows", "linux"))
    result = {
        "edition": edition,
        "version": match(source.get("version"), re.compile(r"[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}"), 11),
        "startedUtc": timestamp(source.get("startedUtc")),
        "savedUtc": timestamp(source.get("savedUtc")),
        "glitchMarks": [],
    }
    result["glitchMarks"] = [normalize_mark(mark, edition)
                             for mark in items(source.get("glitchMarks"), 512)]
    if edition in ("browser", "linux"):
        result["platform"] = choice(source.get("platform", "unknown"), PLATFORMS)
        if source.get("reporterId") is not None:
            result["reporterId"] = match(source["reporterId"], SNAPSHOT_ID, 32)
    if edition == "browser":
        result["role"] = choice(source.get("role", "host"), ("host", "listener"))
        result["readings"] = browser_readings(source)
        if source.get("lastChange") is not None:
            result["lastChange"] = choice(source["lastChange"], LAST_CHANGES)
        if source.get("webRtc") is not None:
            result["webRtc"] = rtc_readings(source["webRtc"])
    elif edition == "linux":
        result["linuxArchive"] = linux_archive(source.get("linuxArchive"))
    elif edition == "windows":
        result["system"] = match(source.get("system"), WINDOWS_INFO, 90)
        result["samples"] = [windows_sample(r) for r in items(source.get("samples"), 3605)]
        result["services"] = [windows_site(r) for r in items(source.get("services"), 512)]
    # Rebuild from known fields. Client-supplied notes, names and other free text are discarded.
    return result


def now_utc():
    return int(time.time())


def windowed_logs(radio_logs, marked):
    result = {}
    for label, log in radio_logs.items():
        events = [event for event in log["events"] if abs(event["at"] - marked) <= LOG_WINDOW_SECONDS]
        result[label] = {"available": log["available"], "events": events}
    return result


class Inbox:
    def __init__(self, directory, telemetry=None):
        self.path = Path(directory) / "reports.sqlite3"
        self.telemetry = Path(telemetry) if telemetry else None
        self.schedule_file = self.telemetry.with_name("aiu-schedule.json") if self.telemetry else None
        self.key_file = self.telemetry.with_name("linux-upload-key") if self.telemetry else None
        with closing(self.connect()) as db:
            db.execute("PRAGMA auto_vacuum=INCREMENTAL")
            db.execute("""
                CREATE TABLE IF NOT EXISTS reports (
                    code TEXT PRIMARY KEY, received INTEGER NOT NULL, digest TEXT NOT NULL UNIQUE,
                    edition TEXT NOT NULL, marks INTEGER NOT NULL, body BLOB NOT NULL
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS received ON reports(received)")
            db.execute("""
                CREATE TABLE IF NOT EXISTS mark_context (
                    id TEXT PRIMARY KEY, captured INTEGER NOT NULL, body BLOB NOT NULL
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS captured ON mark_context(captured)")
            install_index(db)
            db.commit()

    def connect(self):
        db = sqlite3.connect(self.path, timeout=4)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA secure_delete=ON")
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def accepts_collector(self, supplied):
        if not self.key_file or not supplied or re.fullmatch(r"[a-f0-9]{64}", supplied) is None:
            return False
        try:
            with self.key_file.open() as handle:
                expected = handle.read(128).strip()
        except OSError:
            return False
        return compare_digest(expected, supplied)

    def calendar(self):
        return read_schedule(self.schedule_file) if self.schedule_file else {}

    def events(self, minutes, limit, receipt=None):
        with closing(self.connect()) as db:
            return find_events(db, now_utc() - minutes * 60, limit, receipt)

    def expire(self):
        with closing(self.connect()) as db, db:
            db.execute("DELETE FROM reports WHERE received < ?", (now_utc() - RETENTION_DAYS * 86400,))
            db.execute("DELETE FROM mark_context WHERE captured < ?", (now_utc() - MARK_RETENTION,))
            db.execute("PRAGMA incremental_vacuum(100)")

    def read_telemetry(self, when, *, window_center=None):
        if self.telemetry is None:
            return {"state": "unavailable"}
        try:
            with self.telemetry.open("rb") as handle:
                raw = handle.read(MAX_CONTEXT_BYTES + 1)
            if len(raw) > MAX_CONTEXT_BYTES:
                return {"state": "unavailable"}
            observed = json.loads(raw)
            age = when - observed["collected_at"]
            if age < -5 or age > TELEMETRY_FRESH_SECONDS:
                return {"state": "stale", "collected_at": observed["collected_at"]}
            return {"state": "sampled", **observed,
                    "radio_logs": windowed_logs(observed["radio_logs"], when if window_center is None else window_center)}
        except (OSError, KeyError, TypeError, ValueError, RecursionError):
            return {"state": "unavailable"}

    def capture_mark(self):
        now = now_utc()
        context = {"marked_at": now, **self.read_telemetry(now)}
        body = json.dumps(context, separators=(",", ":")).encode("ascii")
        code = secrets.token_hex(16)
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM mark_context WHERE captured < ?", (now - MARK_RETENTION,))
            if db.execute("SELECT COUNT(*) FROM mark_context").fetchone()[0] >= MAX_PENDING_MARKS:
                raise InboxFull
            db.execute("INSERT INTO mark_context VALUES (?, ?, ?)", (code, now, body))
        return code

    def attach_context(self, db, report):
        requested = {mark["contextId"] for mark in report["glitchMarks"] if "contextId" in mark}
        if not requested:
            return report
        original = self.encode(report)
        available = MAX_BODY - len(original) - 1024
        result = []
        for index, mark in enumerate(report["glitchMarks"]):
            code = mark.get("contextId")
            if code not in requested:
                continue
            requested.remove(code)
            row = db.execute("SELECT body FROM mark_context WHERE id = ? AND captured >= ?",
                             (code, now_utc() - MARK_RETENTION)).fetchone()
            if row is not None:
                context = {"markIndex": index, **json.loads(row["body"])}
                marked = context["marked_at"]
                now = now_utc()
                if 0 <= now - marked <= LOG_WINDOW_SECONDS + TELEMETRY_FRESH_SECONDS:
                    followup = self.read_telemetry(now, window_center=marked)
                    if (followup["state"] == "sampled"
                            and marked < followup["collected_at"] <= marked + LOG_WINDOW_SECONDS + 60):
                        context["followup_radio_logs"] = followup["radio_logs"]
                        context["followup_collected_at"] = followup["collected_at"]
                required = len(self.encode(context)) + 1
                if required > available:
                    break
                available -= required
                result.append(context)
        return {**report, "serverContext": result}

    @staticmethod
    def encode(report):
        return json.dumps(report, separators=(",", ":"), ensure_ascii=True, sort_keys=True).encode("ascii")

    def save(self, report):
        body = self.encode(report)
        if len(body) > MAX_BODY:
            raise InvalidReport("Report exceeds the size limit.")
        digest = hashlib.sha256(body).hexdigest()
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            found = db.execute("SELECT code FROM reports WHERE digest = ?", (digest,)).fetchone()
            if found is not None:
                return found["code"]
            report = self.attach_context(db, report)
            body = self.encode(report)
            linux = report["edition"] == "linux"
            max_reports = MAX_LINUX_REPORTS if linux else MAX_REPORTS
            max_bytes = MAX_LINUX_STORED_BYTES if linux else MAX_STORED_BYTES
            count, used = db.execute(
                "SELECT COUNT(*), COALESCE(SUM(length(body)), 0) FROM reports WHERE (edition = 'linux') = ?",
                (linux,),
            ).fetchone()
            if count >= max_reports or used + len(body) > max_bytes:
                raise InboxFull
            code = secrets.token_hex(5).upper()
            while db.execute("SELECT 1 FROM reports WHERE code = ?", (code,)).fetchone():
                code = secrets.token_hex(5).upper()
            received = now_utc()
            db.execute("INSERT INTO reports VALUES (?, ?, ?, ?, ?, ?)",
                       (code, received, digest, report["edition"], len(report["glitchMarks"]), body))
            shows = index_report(db, code, report, received, self.calendar())
            if shows:
                annotated = self.encode({**report, "scheduledShows": shows})
                if len(annotated) <= MAX_BODY and used + len(annotated) <= max_bytes:
                    db.execute("UPDATE reports SET body = ? WHERE code = ?", (annotated, code))
        return code

    def recent_count(self, now):
        with closing(self.connect()) as db:
            return db.execute(
                "SELECT COUNT(*) FROM reports WHERE received > ? AND received <= ?",
                (now - ACTIVITY_WINDOW_SECONDS, now),
            ).fetchone()[0]

    def recent(self, limit):
        with closing(self.connect()) as db:
            return [self.summary(row) for row in db.execute(
                "SELECT code, received, edition, marks FROM reports ORDER BY received DESC, rowid DESC LIMIT ?", (limit,)
            )]

    def get(self, code, include_archive=False):
        with closing(self.connect()) as db:
            row = db.execute("SELECT * FROM reports WHERE code = ?", (code.upper(),)).fetchone()
        if row is None:
            return None
        report = json.loads(row["body"])
        if not include_archive and "linuxArchive" in report:
            b64 = report.pop("linuxArchive")
            report["linuxArchiveBytes"] = len(b64) // 4 * 3 - b64.count("=", -2)
        return {**self.summary(row), "report": report,
                "relatedEvents": self.events(14 * 1440, 10, row["code"])}

    @staticmethod
    def summary(row):
        return {
            "code": row["code"],
            "receivedUtc": datetime.fromtimestamp(row["received"], timezone.utc).isoformat(),
            "edition": row["edition"],
            "marks": row["marks"],
        }


class Handler(BaseHTTPRequestHandler):
    server_version = "Catnap-Reports"

    def setup(self):
        self.request.settimeout(6)
        super().setup()

    def do_POST(self):  # noqa: N802 -- name defined by BaseHTTPRequestHandler
        if self.path not in ("/reports", "/marks"):
            return self.respond(404, {"error": "not_found"})
        if self.headers.get("Origin") not in (None, ORIGIN):
            return self.respond(403, {"error": "invalid_origin"})
        if self.headers.get_content_type() != "application/json" or self.headers.get("Content-Encoding"):
            return self.respond(415, {"error": "json_required"})
        lengths = self.headers.get_all("Content-Length", [])
        if self.headers.get("Transfer-Encoding") or len(lengths) != 1 or re.fullmatch(r"[0-9]{1,8}", lengths[0]) is None:
            return self.respond(411, {"error": "length_required"})
        size = int(lengths[0])
        limit = 64 if self.path == "/marks" else MAX_BODY
        if not 0 < size <= limit:
            return self.respond(413, {"error": "size_limit"})
        try:
            value = json.loads(self.rfile.read(size).decode("utf-8"))
            if self.path == "/marks":
                if value != {}:
                    raise InvalidReport("Unexpected mark data.")
                return self.respond(201, {"contextId": self.server.inbox.capture_mark()})
            if isinstance(value, dict) and value.get("edition") == "linux":
                if not self.server.inbox.accepts_collector(self.headers.get("X-Catnap-Collector-Key")):
                    return self.respond(403, {"error": "collector_key_required"})
            code = self.server.inbox.save(normalize(value))
        except (ValueError, UnicodeError, RecursionError):
            return self.respond(422, {"error": "invalid_report"})
        except (InboxFull, sqlite3.Error, OSError):
            return self.respond(503, {"error": "inbox_unavailable"})
        return self.respond(201, {"code": code})

    def do_GET(self):  # noqa: N802
        if self.path == "/schedule" and self.command in ("GET", "HEAD"):
            now = now_utc()
            inbox = self.server.inbox
            slot = current_slot(inbox.calendar(), now)
            return self.respond(200, {"scheduled": slot, "recentReports10m": inbox.recent_count(now)})
        self.respond(405, {"error": "post_only"})

    do_HEAD = do_GET
    do_OPTIONS = do_GET
    do_DELETE = do_GET

    def respond(self, status, payload):
        body = json.dumps(payload, separators=(",", ":")).encode("ascii")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def log_message(self, *_args):
        # Do not log bodies, receipts or sender information.
        return


class Server(HTTPServer):
    def handle_error(self, _request, _client_address):
        # Reverse proxy handles timeouts. Avoid logging client addresses in errors.
        return


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", default=os.environ.get("REPORT_DATA", "/data"))
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve")
    serve.add_argument("--host", default="0.0.0.0")
    serve.add_argument("--port", type=int, default=8080)
    recent = commands.add_parser("recent")
    recent.add_argument("--limit", type=int, default=5)
    get = commands.add_parser("get")
    get.add_argument("code")
    archive = commands.add_parser("archive")
    archive.add_argument("code")
    archive.add_argument("path", type=Path)
    events = commands.add_parser("events")
    events.add_argument("--minutes", type=int, default=180)
    events.add_argument("--limit", type=int, default=20)
    args = parser.parse_args()

    os.umask(0o077)
    inbox = Inbox(args.data, os.environ.get("REPORT_TELEMETRY", "/telemetry/snapshot.json"))
    if args.command == "serve":
        with Server((args.host, args.port), Handler) as server:
            server.inbox = inbox
            server.timeout = 30
            next_expiry = 0
            while True:
                if time.monotonic() >= next_expiry:
                    inbox.expire()
                    next_expiry = time.monotonic() + 1800
                server.handle_request()
    elif args.command == "recent":
        inbox.expire()
        print(json.dumps(inbox.recent(max(1, min(30, args.limit))), indent=2))
    elif args.command == "events":
        inbox.expire()
        print(json.dumps(inbox.events(max(1, min(14 * 1440, args.minutes)), max(1, min(100, args.limit))), indent=2))
    else:
        inbox.expire()
        found = inbox.get(args.code, include_archive=args.command == "archive")
        if found is None:
            parser.exit(1, "Report not found or expired.\n")
        if args.command == "archive":
            data = found["report"].get("linuxArchive")
            if data is None:
                parser.exit(1, "This report has no Linux archive.\n")
            with args.path.open("xb") as f:
                f.write(base64.b64decode(data))
        else:
            print(json.dumps(found, indent=2))


if __name__ == "__main__":
    main()
