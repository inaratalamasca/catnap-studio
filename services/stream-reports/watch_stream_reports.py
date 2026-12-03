#!/usr/bin/env python3
"""Check Catnap receipts locally and queue only findings supported by the report data."""

from argparse import ArgumentParser
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import time
from zoneinfo import ZoneInfo

from incident_index import epoch, find_events

VERSION = "1.0.0"
# 1.0.0: Detect actionable observations, deduplicate, and deliver to Jah's Annex inbox.
LOOKBACK = 3 * 3600
RETENTION = 14 * 86400
RECEIPT = re.compile(r"[A-F0-9]{10}")
ALERT_ID = re.compile(r"[a-f0-9]{20}")
OUTAGE = {"partial_outage", "major_outage"}
PACIFIC = ZoneInfo("America/Los_Angeles")


@dataclass(frozen=True)
class Finding:
    kind: str
    key: str
    at: int
    receipts: tuple
    evidence: str
    next_step: str
    window: int = 90

    def document(self, alert_id):
        return {
            "id": alert_id,
            "category": self.kind,
            "when_utc": datetime.fromtimestamp(self.at, timezone.utc).isoformat(),
            "when_local": datetime.fromtimestamp(self.at, PACIFIC).strftime("%Y-%m-%d %I:%M:%S %p %Z"),
            "receipts": sorted(self.receipts),
            "evidence": self.evidence,
            "next_step": self.next_step,
        }


def readonly(path):
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
    db.row_factory = sqlite3.Row
    return db


def shared_findings(db, since):
    for event in find_events(db, since, 100):
        if not event["multipleReporters"]:
            continue
        first = epoch(event["firstMarkUtc"])
        last = epoch(event["lastMarkUtc"])
        receipts = tuple(code for code in event["receipts"] if RECEIPT.fullmatch(code))
        if len(receipts) < 2:
            continue
        scope = hashlib.sha256((event.get("show") or "").casefold().encode()).hexdigest()[:16]
        yield Finding(
            "Corroborated glitch", scope, first, receipts,
            f"{event['reporters']} distinct checker IDs marked a compatible glitch within {last - first} seconds. "
            "Checker IDs can represent different profiles on one device. This identifies a time to review.",
            "Compare the host's local recording with received stream audio at that timestamp.",
        )


def provider_findings(report, mark, context, code, at):
    platform = mark.get("platform", report.get("platform"))
    components = {
        "discord": ("Voice",),
        "twitch": ("Video (Watching)", "Video (Broadcasting)"),
    }.get(platform, ())
    if not components or context.get("state") != "sampled":
        return
    provider = context.get("provider_status", {}).get(platform, {})
    observed = provider.get("at")
    if type(observed) is not int or abs(observed - at) > 120:
        return
    states = provider.get("components", {})
    for component in components:
        if states.get(component) in OUTAGE:
            label = "Discord" if platform == "discord" else "Twitch"
            status = states[component].replace("_", " ")
            yield Finding(
                "Provider outage near a glitch", f"{platform}:{component}", at, (code,),
                f"{label} listed {component} as a {status} within two minutes of the mark.",
                f"Check the {label} incident timeline before changing the host setup.",
                window=900,
            )


def browser_stall(report, source, code, at):
    for probe in report.get("readings", []):
        if probe["name"] != "Catnap web probe":
            continue
        timed = sorted((epoch(row["time"]), row["result"]) for row in probe["readings"] if row["tabVisible"])
        if not any(at - 180 <= stamp < at - 25 and state == "ok" for stamp, state in timed):
            continue
        near = [(stamp, state) for stamp, state in timed if abs(stamp - at) <= 25]
        failed = {"timeout", "unreachable"}
        for (first, one), (last, two) in zip(near, near[1:]):
            if 0 < last - first <= 15 and one in failed and two in failed:
                return Finding(
                    "Browser connection stalled", source, at, (code,),
                    "Two consecutive Catnap web probes failed near the mark after a successful baseline. "
                    "The probes measure the checker's web connection.",
                    "On that device, check local connectivity and compare with a second listener at the same time.",
                )
    return None


def windows_audio(report, source, code, at):
    samples = report.get("samples", [])
    if not any(at - 45 <= epoch(row["time"]) < at - 7 and row["audio"] == "Present" for row in samples):
        return None
    if any(abs(epoch(row["time"]) - at) <= 7 and row["audio"] in ("Missing", "Changed") for row in samples):
        return Finding(
            "Windows audio device changed", source, at, (code,),
            "The Windows companion saw a missing or changed audio device within seven seconds of the mark, "
            "after a recent sample where the device was present.",
            "Check the selected input and output in Windows and the streaming app for a device switch.",
        )
    return None


def individual_findings(db, now, since):
    for code, body in db.execute("SELECT code, body FROM reports WHERE received >= ?", (since,)):
        if not RECEIPT.fullmatch(code):
            continue
        report = json.loads(body)
        contexts = {item["markIndex"]: item for item in report.get("serverContext", [])}
        source = report.get("reporterId") or code
        for index, mark in enumerate(report.get("glitchMarks", [])):
            context = contexts.get(index, {})
            at = context.get("marked_at", epoch(mark["time"]))
            if not since <= at <= now + 30:
                continue
            yield from provider_findings(report, mark, context, code, at)
            if report["edition"] == "browser":
                finding = browser_stall(report, source, code, at)
            elif report["edition"] == "windows":
                finding = windows_audio(report, source, code, at)
            else:
                finding = None
            if finding:
                yield finding


def scan(source, queue, now):
    since = now - LOOKBACK
    findings = list(shared_findings(source, since))
    findings.extend(individual_findings(source, now, since))
    for item in sorted(findings, key=lambda finding: finding.at):
        if queue.execute(
            "SELECT 1 FROM alerts WHERE kind = ? AND scope = ? AND happened BETWEEN ? AND ?",
            (item.kind, item.key, item.at - item.window, item.at + item.window),
        ).fetchone():
            continue
        raw_id = f"{item.kind}/{item.key}/{item.at}"
        alert_id = hashlib.sha256(raw_id.encode()).hexdigest()[:20]
        doc = json.dumps(item.document(alert_id), separators=(",", ":"))
        queue.execute(
            "INSERT OR IGNORE INTO alerts (id, kind, scope, happened, document) VALUES (?, ?, ?, ?, ?)",
            (alert_id, item.kind, item.key, item.at, doc),
        )
    queue.execute("DELETE FROM alerts WHERE happened < ?", (now - RETENTION,))
    queue.execute(
        "INSERT INTO status VALUES ('last_scan', ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
        (now,),
    )


def mailbox_note(document, target):
    text = (
        "# Catnap Stream Check finding\n\n"
        f"**{document['category']}** at {document['when_local']}.\n\n"
        f"{document['evidence']}\n\n"
        f"**Next check**\n\n{document['next_step']}\n\n"
        f"**Stream Check receipts**\n\n`{', '.join(document['receipts'])}`\n\n"
        f"Alert ID `{document['id']}`\n"
    ).encode()
    with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".catnap-watch-", delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(text)
            handle.flush()
            parent = target.parent.stat()
            if os.geteuid() == 0:
                os.fchown(handle.fileno(), parent.st_uid, parent.st_gid)
            os.fchmod(handle.fileno(), 0o660)
            os.fsync(handle.fileno())
            try:
                os.link(temporary, target)
            except FileExistsError:
                pass
        finally:
            temporary.unlink(missing_ok=True)


def publish(queue, inbox):
    if not inbox.is_dir() or inbox.is_symlink():
        raise OSError("Jah inbox is unavailable")
    filed = inbox.parent / "Filed"
    for alert_id, happened, raw in queue.execute(
        "SELECT id, happened, document FROM alerts WHERE filed = 0 ORDER BY happened"
    ).fetchall():
        stamp = datetime.fromtimestamp(happened, timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        name = f"Catnap Stream Check - {stamp} - {alert_id}.md"
        if not (inbox / name).exists() and not any(filed.glob(f"*/*{name}")):
            mailbox_note(json.loads(raw), inbox / name)
        queue.execute("UPDATE alerts SET filed = 1 WHERE id = ?", (alert_id,))


def setup_queue(queue):
    queue.executescript("""
      CREATE TABLE IF NOT EXISTS alerts (
        id TEXT PRIMARY KEY, kind TEXT NOT NULL, scope TEXT NOT NULL, happened INTEGER NOT NULL,
        document TEXT NOT NULL, filed INTEGER NOT NULL DEFAULT 0, reviewed INTEGER
      );
      CREATE INDEX IF NOT EXISTS alert_match ON alerts(kind, scope, happened);
      CREATE TABLE IF NOT EXISTS status (key TEXT PRIMARY KEY, value INTEGER NOT NULL);
    """)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=VERSION)
    parser.add_argument("--data", required=True, type=Path)
    sub = parser.add_subparsers(dest="command", required=True)
    poll = sub.add_parser("scan")
    poll.add_argument("--inbox", required=True, type=Path)
    sub.add_parser("pending")
    sub.add_parser("status")
    reviewed = sub.add_parser("ack")
    reviewed.add_argument("id", nargs="+")
    args = parser.parse_args()

    os.umask(0o077)
    args.data.mkdir(mode=0o700, exist_ok=True)
    now = int(time.time())
    with closing(sqlite3.connect(args.data / "watch.sqlite3", timeout=10)) as queue:
        setup_queue(queue)
        if args.command == "scan":
            try:
                with closing(readonly(args.data.parent / "data" / "reports.sqlite3")) as source, queue:
                    scan(source, queue, now)
                with queue:
                    publish(queue, args.inbox)
            except OSError as error:
                parser.exit(1, f"Catnap watch could not publish its queued findings: {error.strerror or error}.\n")
        elif args.command == "pending":
            print(json.dumps([json.loads(raw) for raw, in queue.execute(
                "SELECT document FROM alerts WHERE reviewed IS NULL ORDER BY happened LIMIT 20"
            )], indent=2))
        elif args.command == "ack":
            if not all(ALERT_ID.fullmatch(value) for value in args.id):
                parser.error("invalid alert ID")
            with queue:
                queue.executemany("UPDATE alerts SET reviewed = ? WHERE id = ?", [(now, value) for value in args.id])
        else:
            last = queue.execute("SELECT value FROM status WHERE key = 'last_scan'").fetchone()
            pending, undelivered = queue.execute(
                "SELECT COUNT(*) FILTER (WHERE reviewed IS NULL), COUNT(*) FILTER (WHERE filed = 0) FROM alerts"
            ).fetchone()
            print(json.dumps({"last_scan_utc": datetime.fromtimestamp(last[0], timezone.utc).isoformat() if last else None,
                              "pending_review": pending, "pending_mailbox_delivery": undelivered}))


if __name__ == "__main__":
    main()
