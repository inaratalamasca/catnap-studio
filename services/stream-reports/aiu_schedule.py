"""Read the public AIU calendar without keeping its account identifiers."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
import time
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

VERSION = "1.0.0"
# v1.0.0: share AIU's weekly Eastern-time slots between the inbox and desktop app.
URL = "https://calendar.aiu.fm/api/calendar"
EASTERN = ZoneInfo("America/New_York")
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
TIME = re.compile(r"(1[0-2]|0?[1-9]):([0-5][0-9]) (AM|PM)", re.IGNORECASE)
SHOW_WINDOW = timedelta(hours=4)
MAX_AGE = 12 * 3600


def show_name(value):
    if not isinstance(value, str):
        return ""
    return " ".join("".join(c for c in value[:240] if c.isprintable() or c.isspace()).split())[:96]


def parse_calendar(rows):
    if not isinstance(rows, list):
        return []
    result = []
    seen = set()
    for row in rows[:150]:
        if not isinstance(row, dict):
            continue
        name = show_name(row.get("event"))
        day = row.get("day")
        platform = row.get("platform")
        start = TIME.fullmatch(str(row.get("edt", "")).strip())
        if not name or day not in DAYS or platform not in ("discord", "twitch", "catnap") or not start:
            continue
        hour = int(start[1]) % 12 + (12 if start[3].upper() == "PM" else 0)
        minute = int(start[2])
        key = (DAYS.index(day), hour, minute, platform, name.casefold())
        if key in seen:
            continue
        seen.add(key)
        # The weekday and NY column are the calendar's local start. The show ID and
        # HK/UK rollover badges sometimes still reflect a previous weekly slot.
        result.append({"name": name, "weekday": key[0], "hour": hour, "minute": minute, "platform": platform})
    return result


def read_schedule(path):
    try:
        with Path(path).open("rb") as f:
            raw = f.read(128 * 1024 + 1)
        if len(raw) <= 128 * 1024:
            data = json.loads(raw)
            if 0 <= int(time.time()) - data["fetched_at"] <= MAX_AGE and isinstance(data["slots"], list):
                return data
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return {}


def refresh_schedule(path, interval=600, group=None):
    path = Path(path)
    cached = read_schedule(path)
    now = int(time.time())
    if cached and now - cached["fetched_at"] < interval:
        return cached
    try:
        headers = {"User-Agent": "Catnap-Stream-Check/1.4", "Accept": "application/json"}
        with urlopen(Request(URL, headers=headers), timeout=5) as response:
            raw = response.read(128 * 1024 + 1)
        if len(raw) > 128 * 1024:
            return cached
        rows = parse_calendar(json.loads(raw))
        if not rows:
            return cached
        data = {"fetched_at": now, "slots": rows}
        with NamedTemporaryFile(dir=path.parent, prefix=".aiu-calendar-", mode="w", delete=False) as f:
            temp = Path(f.name)
            try:
                json.dump(data, f, ensure_ascii=True, separators=(",", ":"))
                f.flush()
                if group is not None:
                    import os
                    os.fchown(f.fileno(), -1, group)
                temp.chmod(0o640 if group is not None else 0o600)
                temp.replace(path)
            finally:
                temp.unlink(missing_ok=True)
        return data
    except (OSError, ValueError, TypeError):
        return cached


def current_slot(schedule, at, platform="unknown"):
    now = datetime.fromtimestamp(at, timezone.utc).astimezone(EASTERN)
    slots = []
    for row in schedule.get("slots", []):
        if platform != "unknown" and row["platform"] != platform:
            continue
        days_ago = (now.weekday() - row["weekday"]) % 7
        day = now - timedelta(days=days_ago)
        start = day.replace(hour=row["hour"], minute=row["minute"], second=0, microsecond=0)
        if start.timestamp() > at:
            start -= timedelta(days=7)
        start_epoch = int(start.timestamp())
        if 0 <= at - start_epoch < SHOW_WINDOW.total_seconds():
            slots.append((start_epoch, row["name"], row["platform"]))
    if not slots:
        return None
    start, name, service = max(slots)
    return {"name": name, "platform": service, "start": start}
