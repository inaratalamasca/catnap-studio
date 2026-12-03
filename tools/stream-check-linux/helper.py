#!/usr/bin/env python3
"""Serve the private Linux Stream Check in a browser and collect Artemis diagnostics."""

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import fcntl
from hmac import compare_digest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
from threading import Lock
import time
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener
import webbrowser
import zipfile

from diagnostics import Monitor, brief, logs, snapshot, utc

VERSION = "1.0.1"
# v1.0.1: share the aggregate report count with the Artemis page.
STATIC = Path(__file__).resolve().parent
PORT = 37143
INBOX = "https://catnapradio.com/theatre/stream-check/api"
STATE = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "catnap-stream-check"
PERSPECTIVES = {"host_self": "host", "host_audience": "listener", "listener_self": "listener"}
PLATFORMS = {"unknown", "discord", "twitch", "catnap", "other"}
MAX_ZIP = 2_000_000


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


def call_api(route, data=None, key=None):
    headers = {"User-Agent": "Catnap-Stream-Check/1.0 (Linux)", "Accept": "application/json"}
    if data is not None:
        headers.update({"Content-Type": "application/json", "Origin": "https://catnapradio.com"})
    if key:
        headers["X-Catnap-Collector-Key"] = key
    request = Request(INBOX + route, data=data, headers=headers)
    with build_opener(NoRedirect()).open(request, timeout=16 if key else 5) as reply:
        return json.loads(reply.read(8192))


def dump_file(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=True, separators=(",", ":")) + "\n")
    temp.replace(path)


class Session:
    def __init__(self, root):
        self.root = root
        self.token = secrets.token_hex(24)
        self.reporter = self.reporter_token()
        self.started = time.time()
        self.touched = time.monotonic()
        self.lock = Lock()
        self.send_lock = Lock()
        self.mon = Monitor()
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="capture")
        self.web_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="server-mark")
        self.folder = root / "captures" / (utc(self.started).replace(":", "-") + "-" + self.token[:8])
        self.folder.mkdir(parents=True)
        self.marks = []
        self.schedule = None
        self.recent_reports = None
        self.schedule_checked = 0
        self.pending = None
        self.receipt = None

    def reporter_token(self):
        path = self.root / "reporter.json"
        try:
            value = json.loads(path.read_text())
            if value["expires"] > time.time() and re.fullmatch(r"[a-f0-9]{32}", value["id"]):
                return value["id"]
        except (OSError, KeyError, TypeError, ValueError):
            pass
        token = secrets.token_hex(16)
        dump_file(path, {"id": token, "expires": int(time.time()) + 86400})
        return token

    def schedule_info(self):
        now = time.monotonic()
        with self.lock:
            if self.schedule_checked and now - self.schedule_checked < 60:
                return {"scheduled": self.schedule, "recentReports10m": self.recent_reports}
            self.schedule_checked = now
        try:
            info = call_api("/schedule")
            slot = info.get("scheduled")
            count = info.get("recentReports10m")
        except (OSError, ValueError, URLError):
            slot, count = None, None
        with self.lock:
            self.schedule = slot if isinstance(slot, dict) else None
            self.recent_reports = count if type(count) is int and count >= 0 else None
            return {"scheduled": self.schedule, "recentReports10m": self.recent_reports}

    def status(self):
        samples = self.mon.samples()
        latest = samples[-1] if samples else {}
        with self.lock:
            count = len(self.marks)
            ready = sum(entry["job"].done() for entry in self.marks)
        return {"count": count, "ready": ready, "latest": brief(latest, {}, {}), "receipt": self.receipt}

    def mark(self, data):
        choice = data.get("perspective")
        platform = data.get("platform", "unknown")
        show = data.get("show", "")
        if (choice not in PERSPECTIVES or platform not in PLATFORMS or not isinstance(show, str) or len(show) > 96):
            raise ValueError("Pick a glitch button and try again.")
        now = time.time()
        with self.lock:
            if len(self.marks) >= 8:
                raise ValueError("Eight glitches marked. Send or save the report before starting another set.")
            if self.marks and now - self.marks[-1]["epoch"] < 0.75:
                return
            number = len(self.marks) + 1
            mark = {"time": utc(now), "elapsedMs": min(7260000, round((now - self.started) * 1000)),
                    "perspective": choice, "heardBy": PERSPECTIVES[choice], "platform": platform}
            if show.strip():
                mark["show"] = " ".join(show.split())
            entry = {"epoch": now, "mark": mark, "path": self.folder / f"mark-{number:02}.json"}
            dump_file(entry["path"], {"mark": mark, "state": "collecting"})
            entry["context"] = self.web_pool.submit(call_api, "/marks", b"{}")
            entry["job"] = self.pool.submit(self.capture, entry, self.mon.samples(), self.schedule)
            self.marks.append(entry)
            self.pending = None

    def capture(self, entry, before, schedule):
        mark = entry["mark"]
        details = {"mark": mark, "scheduledShow": schedule or self.schedule_info()["scheduled"], "before": before, "atMark": snapshot()}
        # Preserve an early snapshot even if the browser or computer stops before the later sample.
        dump_file(entry["path"], details)
        time.sleep(max(0, entry["epoch"] + 5 - time.time()))
        after = snapshot()
        messages = logs(self.root, entry["epoch"])
        samples = self.mon.samples()
        details.update(afterMark=after, laterSamples=samples[-3:], logs=messages)
        mark["linuxSummary"] = brief((before or samples or [{}])[-1], details["atMark"], messages)
        try:
            captured = entry["context"].result(timeout=5).get("contextId")
            if re.fullmatch(r"[a-f0-9]{32}", captured or ""):
                mark["contextId"] = captured
        except (TypeError, ValueError, OSError, URLError, TimeoutError):
            pass
        dump_file(entry["path"], details)
        return mark

    def pack(self, entries, saved):
        marks = []
        for entry in entries:
            try:
                marks.append(entry["job"].result(timeout=18))
            except Exception:
                marks.append(entry["mark"])
        metadata = {"edition": "linux", "version": VERSION, "startedUtc": utc(self.started), "savedUtc": saved,
                    "reporterId": self.reporter, "glitchMarks": marks}
        bundle = BytesIO()
        with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            archive.writestr("session.json", json.dumps(metadata, indent=2))
            for entry in entries:
                archive.write(entry["path"], entry["path"].name)
        return metadata, bundle.getvalue()

    def export(self):
        with self.lock:
            entries = self.marks[:]
        if not entries:
            raise ValueError("Mark a glitch first.")
        _, bundle = self.pack(entries, utc())
        path = self.folder / "stream-check.zip"
        path.write_bytes(bundle)
        return bundle

    def send(self):
        if not self.send_lock.acquire(blocking=False):
            raise ValueError("The last report is still sending.")
        try:
            return self.send_batch()
        finally:
            self.send_lock.release()

    def send_batch(self):
        with self.lock:
            entries = self.marks[:]
            pending = self.pending
        if not entries:
            raise ValueError("Mark a glitch first.")
        try:
            key = (self.root / "upload-key").read_text().strip()
        except OSError:
            raise ValueError("Upload key missing. Use Save a copy.") from None
        if not re.fullmatch(r"[a-f0-9]{64}", key):
            raise ValueError("Upload key missing. Use Save a copy.")
        if pending is None:
            metadata, bundle = self.pack(entries, utc())
            local = self.folder / "stream-check.zip"
            local.write_bytes(bundle)
            if len(bundle) > MAX_ZIP:
                raise ValueError("This report is too big to send. Use Save a copy.")
            pending = json.dumps({**metadata, "linuxArchive": base64.b64encode(bundle).decode("ascii")},
                                 separators=(",", ":")).encode()
            with self.lock:
                if self.marks == entries:
                    self.pending = pending
        try:
            code = call_api("/reports", pending, key).get("code")
            if re.fullmatch(r"[A-F0-9]{10}", code or "") is None:
                raise ValueError
        except HTTPError as error:
            if error.code == 403:
                raise ValueError("Upload key rejected. Your copy is saved.") from None
            if error.code == 429:
                raise ValueError("Inbox is busy. Try again in a moment.") from None
            raise ValueError("Couldn’t send. Try again or save a copy.") from None
        except (OSError, ValueError, URLError):
            raise ValueError("Couldn’t send. Try again or save a copy.") from None
        with self.lock:
            self.receipt = code
        return code

    def reset(self):
        with self.lock:
            if any(not entry["job"].done() for entry in self.marks) or self.send_lock.locked():
                raise ValueError("Wait for the current capture to finish.")
            self.marks = []
            self.pending = None
            self.receipt = None
            self.folder = self.root / "captures" / (utc().replace(":", "-") + "-" + secrets.token_hex(4))
            self.folder.mkdir(parents=True)


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(8)
        super().setup()

    def log_message(self, *_):
        return

    def send_data(self, status, body, kind, filename=None):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
                         "connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(body)

    def as_json(self, status, body):
        self.send_data(status, json.dumps(body).encode("utf-8"), "application/json")

    def valid_host(self):
        return self.headers.get("Host") == self.server.host_header

    def do_GET(self):
        if not self.valid_host():
            return self.as_json(403, {"error": "Access denied."})
        files = {
            "/": ("index.html", "text/html; charset=utf-8"), "/app.css": ("app.css", "text/css"),
            "/app.js": ("app.js", "text/javascript"), "/catnap-mark.png": ("catnap-mark.png", "image/png"),
        }
        spec = files.get(self.path)
        if spec is None:
            return self.as_json(404, {"error": "Page not found."})
        self.send_data(200, (STATIC / spec[0]).read_bytes(), spec[1])

    def do_POST(self):
        session = self.server.session
        if (not self.valid_host() or self.headers.get("Origin") != self.server.origin
                or not compare_digest(self.headers.get("Authorization", ""), f"Bearer {session.token}")):
            return self.as_json(403, {"error": "Open Catnap Stream Check again to reconnect."})
        sizes = self.headers.get_all("Content-Length", [])
        if (self.headers.get_content_type() != "application/json" or self.headers.get("Transfer-Encoding")
                or len(sizes) != 1 or not re.fullmatch(r"[1-9][0-9]{0,3}", sizes[0])):
            return self.as_json(400, {"error": "Invalid request."})
        session.touched = time.monotonic()
        try:
            data = json.loads(self.rfile.read(int(sizes[0])))
            if not isinstance(data, dict):
                raise ValueError("Invalid request.")
            if self.path == "/api/status":
                result = session.status()
            elif self.path == "/api/schedule":
                result = session.schedule_info()
            elif self.path == "/api/mark":
                session.mark(data)
                result = session.status()
            elif self.path == "/api/send":
                result = {"code": session.send()}
            elif self.path == "/api/save":
                return self.send_data(200, session.export(), "application/zip", "Catnap-Linux-Stream-Check.zip")
            elif self.path == "/api/reset":
                session.reset()
                result = session.status()
            else:
                return self.as_json(404, {"error": "Page not found."})
        except (ValueError, OSError) as error:
            return self.as_json(422, {"error": str(error) if isinstance(error, ValueError) else "Couldn’t save the report."})
        self.as_json(200, result)


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, *_):
        # A browser tab may cancel a poll during navigation.
        pass


def open_page(url, state):
    config = state / "open-profile-ina"
    if config.is_file():
        subprocess.Popen(["brave-browser", "--profile-directory=Profile Ina", url],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        webbrowser.open(url)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=STATE)
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--no-open", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    args.state.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock = (args.state / "helper.lock").open("a")
    address = args.state / "active-url"
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        if not args.no_open:
            for _ in range(20):
                if address.exists():
                    open_page(address.read_text(), args.state)
                    return
                time.sleep(0.1)
        return
    with LocalServer(("127.0.0.1", args.port), Handler) as server:
        server.host_header = f"127.0.0.1:{server.server_port}"
        server.origin = "http://" + server.host_header
        server.session = Session(args.state)
        server.timeout = 2
        url = f"{server.origin}/#{server.session.token}"
        address.write_text(url)
        if not args.no_open:
            open_page(url, args.state)
        try:
            while time.monotonic() - server.session.touched < 900:
                server.handle_request()
        finally:
            server.session.mon.stopped.set()
            server.session.pool.shutdown(wait=True)
            server.session.web_pool.shutdown(wait=True)
            address.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
