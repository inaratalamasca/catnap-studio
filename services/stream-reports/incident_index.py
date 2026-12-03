"""Index nearby reported glitches in the private Catnap inbox."""

from datetime import datetime, timezone

from aiu_schedule import current_slot

VERSION = "1.0.0"
# v1.0.0: group reports by timing, platform and the scheduled or entered show.
WINDOW_SECONDS = 90


def install_index(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS report_marks (
            receipt TEXT NOT NULL REFERENCES reports(code) ON DELETE CASCADE,
            mark_no INTEGER NOT NULL,
            happened INTEGER NOT NULL,
            reporter TEXT,
            platform TEXT NOT NULL,
            show_key TEXT NOT NULL,
            show_name TEXT,
            perspective TEXT NOT NULL,
            PRIMARY KEY (receipt, mark_no)
        )
    """)
    db.execute("CREATE INDEX IF NOT EXISTS mark_time ON report_marks(happened)")


def epoch(iso):
    return int(datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp())


def iso(when):
    return datetime.fromtimestamp(when, timezone.utc).isoformat()


def index_report(db, code, report, received, schedule):
    contexts = {item["markIndex"]: item["marked_at"] for item in report.get("serverContext", [])}
    annotations = []
    report_platform = report.get("platform", "unknown")
    for index, mark in enumerate(report["glitchMarks"]):
        client = epoch(mark["time"])
        observed = contexts.get(index)
        happened = observed if observed is not None and abs(observed - client) > 20 else client
        if not received - 14 * 86400 <= happened <= received + 60:
            continue
        platform = mark.get("platform", report_platform)
        slot = current_slot(schedule, happened, platform)
        override = mark.get("show")
        name = override or (slot["name"] if slot else None)
        if name:
            annotations.append({"markIndex": index, "name": name, "source": "entered" if override else "schedule",
                                **({"scheduledStartUtc": iso(slot["start"])} if slot else {})})
        db.execute("INSERT OR IGNORE INTO report_marks VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                   (code, index, happened, report.get("reporterId"), platform, name.casefold() if name else "",
                    name, mark.get("perspective", mark["heardBy"])))
    return annotations


def related(left, right):
    if left["show_key"] and right["show_key"] and left["show_key"] != right["show_key"]:
        return False
    return "unknown" in (left["platform"], right["platform"]) or left["platform"] == right["platform"]


def find_events(db, since, limit, receipt=None):
    rows = db.execute("""
        SELECT * FROM report_marks WHERE happened >= ? ORDER BY happened, receipt, mark_no
    """, (since,))
    groups = []
    active = []
    for row in rows:
        happened = row["happened"]
        active = [group for group in active if happened - group["first"] <= WINDOW_SECONDS]
        candidates = [group for group in active if all(related(previous, row) for previous in group["hints"])]
        if len(candidates) == 1:
            group = candidates[0]
        else:
            group = {"first": happened, "last": happened, "hints": [], "receipts": set(), "reporters": set(),
                     "perspectives": set(), "name": None, "unidentified": set()}
            active.append(group)
            groups.append(group)
        group["last"] = happened
        if row["show_key"] or row["platform"] != "unknown":
            hint = (row["show_key"], row["platform"])
            if not any((item["show_key"], item["platform"]) == hint for item in group["hints"]):
                group["hints"].append(row)
        group["receipts"].add(row["receipt"])
        if row["reporter"]:
            group["reporters"].add(row["reporter"])
        else:
            group["unidentified"].add(row["receipt"])
        group["perspectives"].add(row["perspective"])
        group["name"] = group["name"] or row["show_name"]

    events = []
    for group in sorted(groups, key=lambda item: item["last"], reverse=True):
        if receipt and receipt not in group["receipts"]:
            continue
        if len(group["receipts"]) < 2:
            continue
        identified = len(group["reporters"])
        events.append({
            "firstMarkUtc": iso(group["first"]), "lastMarkUtc": iso(group["last"]),
            "show": group["name"], "receipts": sorted(group["receipts"]), "reporters": identified,
            "unidentifiedReceipts": len(group["unidentified"]),
            "multipleReporters": identified >= 2, "perspectives": sorted(group["perspectives"]),
        })
        if len(events) >= limit:
            break
    return events
