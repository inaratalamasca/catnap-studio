#!/usr/bin/env python3
"""Catnap's private Stream Check inbox, with a write-only HTTP endpoint."""

import argparse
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

VERSION = "1.0.0"
# 1.0.0: validate browser and Windows reports and provide a local-only inbox reader.
MAX_BODY = 4 * 1024 * 1024
MAX_STORED_BYTES = 128 * 1024 * 1024
MAX_REPORTS = 256
RETENTION_DAYS = 14
ORIGIN = "https://catnapradio.com"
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


def number(value, maximum, *, nullable=False, integer=False):
    if value is None and nullable:
        return None
    if type(value) not in ((int,) if integer else (int, float)) or not 0 <= value <= maximum:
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
                         for r in items(row.get("readings"), DURATION_MS // interval + 2)],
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


def normalize(value):
    source = mapping(value)
    edition = choice(source.get("edition"), ("browser", "windows"))
    result = {
        "edition": edition,
        "version": match(source.get("version"), re.compile(r"[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}"), 11),
        "startedUtc": timestamp(source.get("startedUtc")),
        "savedUtc": timestamp(source.get("savedUtc")),
        "glitchMarks": [],
    }
    for value in items(source.get("glitchMarks"), 512):
        mark = mapping(value)
        result["glitchMarks"].append({
            **sample_stamp(mark, browser=edition == "browser"),
            "heardBy": choice(mark.get("heardBy"), ("host", "listener")),
        })
    if edition == "browser":
        result["readings"] = browser_readings(source)
    else:
        result["system"] = match(source.get("system"), WINDOWS_INFO, 90)
        result["samples"] = [windows_sample(r) for r in items(source.get("samples"), 3605)]
        result["services"] = [windows_site(r) for r in items(source.get("services"), 512)]
    # Rebuild from known fields. Client-supplied notes, names and other free text are discarded.
    return result


def now_utc():
    return int(time.time())


class Inbox:
    def __init__(self, directory):
        self.path = Path(directory) / "reports.sqlite3"
        with closing(self.connect()) as db:
            db.execute("PRAGMA auto_vacuum=INCREMENTAL")
            db.execute("""
                CREATE TABLE IF NOT EXISTS reports (
                    code TEXT PRIMARY KEY, received INTEGER NOT NULL, digest TEXT NOT NULL UNIQUE,
                    edition TEXT NOT NULL, marks INTEGER NOT NULL, body BLOB NOT NULL
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS received ON reports(received)")
            db.commit()

    def connect(self):
        db = sqlite3.connect(self.path, timeout=4)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA secure_delete=ON")
        return db

    def expire(self):
        with closing(self.connect()) as db, db:
            db.execute("DELETE FROM reports WHERE received < ?", (now_utc() - RETENTION_DAYS * 86400,))
            db.execute("PRAGMA incremental_vacuum(100)")

    def save(self, report):
        body = json.dumps(report, separators=(",", ":"), ensure_ascii=True, sort_keys=True).encode("ascii")
        if len(body) > MAX_BODY:
            raise InvalidReport("Report exceeds the size limit.")
        digest = hashlib.sha256(body).hexdigest()
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            found = db.execute("SELECT code FROM reports WHERE digest = ?", (digest,)).fetchone()
            if found is not None:
                return found["code"]
            count, used = db.execute("SELECT COUNT(*), COALESCE(SUM(length(body)), 0) FROM reports").fetchone()
            if count >= MAX_REPORTS or used + len(body) > MAX_STORED_BYTES:
                raise InboxFull
            code = secrets.token_hex(5).upper()
            while db.execute("SELECT 1 FROM reports WHERE code = ?", (code,)).fetchone():
                code = secrets.token_hex(5).upper()
            db.execute("INSERT INTO reports VALUES (?, ?, ?, ?, ?, ?)",
                       (code, now_utc(), digest, report["edition"], len(report["glitchMarks"]), body))
        return code

    def recent(self, limit):
        with closing(self.connect()) as db:
            return [self.summary(row) for row in db.execute(
                "SELECT code, received, edition, marks FROM reports ORDER BY received DESC, rowid DESC LIMIT ?", (limit,)
            )]

    def get(self, code):
        with closing(self.connect()) as db:
            row = db.execute("SELECT * FROM reports WHERE code = ?", (code.upper(),)).fetchone()
        if row is None:
            return None
        return {**self.summary(row), "report": json.loads(row["body"])}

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
        if self.path != "/reports":
            return self.respond(404, {"error": "not_found"})
        if self.headers.get("Origin") not in (None, ORIGIN):
            return self.respond(403, {"error": "invalid_origin"})
        if self.headers.get_content_type() != "application/json" or self.headers.get("Content-Encoding"):
            return self.respond(415, {"error": "json_required"})
        lengths = self.headers.get_all("Content-Length", [])
        if self.headers.get("Transfer-Encoding") or len(lengths) != 1 or re.fullmatch(r"[0-9]{1,8}", lengths[0]) is None:
            return self.respond(411, {"error": "length_required"})
        size = int(lengths[0])
        if not 0 < size <= MAX_BODY:
            return self.respond(413, {"error": "size_limit"})
        try:
            value = json.loads(self.rfile.read(size).decode("utf-8"))
            code = self.server.inbox.save(normalize(value))
        except (ValueError, UnicodeError, RecursionError):
            return self.respond(422, {"error": "invalid_report"})
        except (InboxFull, sqlite3.Error, OSError):
            return self.respond(503, {"error": "inbox_unavailable"})
        return self.respond(201, {"code": code})

    def do_GET(self):  # noqa: N802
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
    args = parser.parse_args()

    os.umask(0o077)
    inbox = Inbox(args.data)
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
    else:
        inbox.expire()
        found = inbox.get(args.code)
        if found is None:
            parser.exit(1, "Report not found or expired.\n")
        print(json.dumps(found, indent=2))


if __name__ == "__main__":
    main()
