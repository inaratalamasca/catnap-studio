import base64
import http.client
from io import BytesIO
from contextlib import closing
from pathlib import Path
import json
import tempfile
import threading
import unittest
import zipfile
from unittest.mock import patch

from aiu_schedule import current_slot, parse_calendar
from stream_reports import Handler, Inbox, InboxFull, InvalidReport, ORIGIN, Server, normalize

STAMP = "2026-12-03T01:28:12.345Z"


def browser_report():
    marks = {"time": STAMP, "elapsedMs": 1500, "tabVisible": True}
    return {
        "edition": "browser", "version": "1.2.0", "startedUtc": STAMP, "savedUtc": STAMP,
        "glitchMarks": [{**marks, "heardBy": "listener"}],
        "readings": [
            {
                "name": name, "intervalMs": period,
                "readings": [{**marks, "http": 200, "result": "ok", "totalMs": 22, "timeToHeadersMs": 20}],
            }
            for name, period in (("Catnap web probe", 5000), ("Discord public API", 15000),
                                 ("Discord status feed", 60000))
        ],
    }


class InboxTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.inbox = Inbox(folder.name)

    def test_round_trip_privacy_and_deduplication(self):
        raw = browser_report()
        raw["notes"] = "Text outside the diagnostic schema"
        raw["glitchMarks"][0]["username"] = "Field outside the schema"
        normalized = normalize(raw)
        first = self.inbox.save(normalized)
        self.assertRegex(first, r"^[A-F0-9]{10}$")
        self.assertEqual(self.inbox.save(normalized), first)
        self.assertEqual(len(self.inbox.recent(5)), 1)
        self.assertEqual(self.inbox.get(first)["report"]["glitchMarks"][0]["heardBy"], "listener")
        self.assertNotIn("Field outside the schema", json.dumps(self.inbox.get(first)))
        self.assertNotIn("Text outside the diagnostic schema", json.dumps(self.inbox.get(first)))

    def test_bad_values_and_missing_series(self):
        data = browser_report()
        data["glitchMarks"][0]["heardBy"] = "a username"
        with self.assertRaises(InvalidReport):
            normalize(data)
        data = browser_report()
        data["readings"].pop()
        with self.assertRaises(InvalidReport):
            normalize(data)

    def test_report_activity_counts_receipts_in_rolling_ten_minutes(self):
        report = normalize(browser_report())
        for acquired, version in ((400, "1.2.0"), (401, "1.2.1"), (1000, "1.2.2"), (1001, "1.2.3")):
            with patch("stream_reports.now_utc", return_value=acquired):
                payload = {**report, "version": version}
                self.assertEqual(self.inbox.save(payload), self.inbox.save(payload))
        self.assertEqual(self.inbox.recent_count(1000), 2)

    def test_retention_and_capacity(self):
        data = normalize(browser_report())
        with patch("stream_reports.now_utc", return_value=0):
            first = self.inbox.save(data)
        with patch("stream_reports.MAX_REPORTS", 1):
            with self.assertRaises(InboxFull):
                self.inbox.save({**data, "version": "1.2.1"})
        self.inbox.expire()
        self.assertIsNone(self.inbox.get(first))

    def test_listener_report_keeps_sanitized_mark_context(self):
        sampled = 1796268270
        path = self.inbox.path.with_name("snapshot.json")
        self.inbox.telemetry = path
        health = {
            "collected_at": sampled,
            "radio": {"radio_source": {"state": "live"}},
            "radio_logs": {"radio_source": {"available": True, "events": [
                {"at": sampled - 300, "kind": "source_connected"},
                {"at": sampled - 10, "kind": "buffer_or_loss"},
            ]}},
        }
        path.write_text(json.dumps(health))
        with patch("stream_reports.now_utc", return_value=sampled + 10):
            context = self.inbox.capture_mark()
        health["collected_at"] = sampled + 45
        health["radio_logs"]["radio_source"]["events"].append(
            {"at": sampled + 25, "kind": "source_disconnected"}
        )
        path.write_text(json.dumps(health))
        data = browser_report()
        data.update(version="1.3.0", role="listener", platform="discord", lastChange="left_fullscreen")
        data["glitchMarks"][0].update(symptom="garble", contextId=context)
        data["webRtc"] = [{
            "type": "inbound-rtp", "track": 1, "media": "audio", "timestampBasis": "sampled",
            "metric": "packetsLost", "samples": [[sampled * 1000, -1]],
            "url": "https://discord.com/private-channel",
        }]
        report = normalize(data)
        with patch("stream_reports.now_utc", return_value=sampled + 50):
            code = self.inbox.save(report)
        saved = self.inbox.get(code)["report"]
        mark, = saved["serverContext"]
        self.assertEqual((mark["markIndex"], mark["marked_at"], mark["state"]), (0, sampled + 10, "sampled"))
        self.assertEqual(saved["glitchMarks"][0]["symptom"], "garble")
        self.assertEqual(saved["lastChange"], "left_fullscreen")
        self.assertEqual(mark["radio_logs"]["radio_source"]["events"], [{"at": sampled - 10, "kind": "buffer_or_loss"}])
        self.assertEqual(mark["followup_radio_logs"]["radio_source"]["events"][-1]["kind"], "source_disconnected")
        self.assertNotIn("private-channel", json.dumps(saved))

    def test_stale_or_expired_mark(self):
        path = self.inbox.path.with_name("snapshot.json")
        self.inbox.telemetry = path
        path.write_text(json.dumps({"collected_at": 100, "radio_logs": {}}))
        with patch("stream_reports.now_utc", return_value=400):
            self.assertEqual(self.inbox.read_telemetry(400), {"state": "stale", "collected_at": 100})
            context = self.inbox.capture_mark()
        data = browser_report()
        data["glitchMarks"][0]["contextId"] = context
        with patch("stream_reports.now_utc", return_value=400 + 4 * 3600):
            self.assertEqual(self.inbox.get(self.inbox.save(normalize(data)))["report"]["serverContext"], [])

    def test_nearby_marks_require_distinct_checkers(self):
        from datetime import datetime
        now = int(datetime.fromisoformat(STAMP.replace("Z", "+00:00")).timestamp())
        with patch("stream_reports.now_utc", return_value=now + 45):
            one = browser_report()
            one.update(platform="discord", reporterId="1" * 32)
            a = self.inbox.save(normalize(one))
            one["savedUtc"] = STAMP.replace("12.345", "13.345")
            b = self.inbox.save(normalize(one))
            event, = self.inbox.events(180, 10)
            self.assertEqual(set(event["receipts"]), {a, b})
            self.assertFalse(event["multipleReporters"])

            one["reporterId"] = "2" * 32
            c = self.inbox.save(normalize(one))
            one["reporterId"] = "3" * 32
            one["platform"] = "twitch"
            other = self.inbox.save(normalize(one))
            event, = self.inbox.get(c)["relatedEvents"]
            self.assertEqual(set(event["receipts"]), {a, b, c})
            self.assertEqual(event["reporters"], 2)
            self.assertTrue(event["multipleReporters"])
            self.assertEqual(self.inbox.get(other)["relatedEvents"], [])

    def test_calendar_uses_eastern_start_and_no_account_ids(self):
        from datetime import datetime
        calendar = parse_calendar([{"day": "Wednesday", "event": "AI Garfunkel", "platform": "twitch",
                                    "edt": "8:00 PM", "edtSub": "+ Day", "host_ids": "1234"}])
        now = int(datetime.fromisoformat("2026-12-03T02:30:00+00:00").timestamp())
        slot = current_slot({"slots": calendar}, now)
        self.assertEqual(slot["name"], "AI Garfunkel")
        self.assertEqual(datetime.fromtimestamp(slot["start"], datetime.fromisoformat(
            "2026-12-03T02:30:00+00:00").tzinfo).isoformat(), "2026-12-03T01:00:00+00:00")
        self.assertNotIn("1234", json.dumps(calendar))
        self.assertIsNone(current_slot({"slots": calendar}, now, "discord"))

    def test_linux_archive_has_auth_boundary_and_private_export(self):
        self.inbox.key_file = self.inbox.path.with_name("linux-upload-key")
        self.inbox.key_file.write_text("a" * 64 + "\n")
        file = BytesIO()
        with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("session.json", "{}")
            archive.writestr("mark-01.json", '{"wireplumber":"private data"}')
        source = browser_report()
        source["edition"] = "linux"
        source["linuxArchive"] = base64.b64encode(file.getvalue()).decode()
        source["glitchMarks"][0]["perspective"] = "host_audience"
        source["glitchMarks"][0]["linuxSummary"] = {"audioNodes": 12}
        body = json.dumps(source)
        with Server(("127.0.0.1", 0), Handler) as server:
            server.inbox = self.inbox
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                def submit(key):
                    headers = {"Origin": ORIGIN, "Content-Type": "application/json"}
                    if key:
                        headers["X-Catnap-Collector-Key"] = key
                    with closing(http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=4)) as conn:
                        conn.request("POST", "/reports", body, headers)
                        response = conn.getresponse()
                        return response.status, json.loads(response.read())
                self.assertEqual(submit(None)[0], 403)
                self.assertEqual(submit("b" * 64)[0], 403)
                status, receipt = submit("a" * 64)
                self.assertEqual(status, 201)
                normal = self.inbox.get(receipt["code"])["report"]
                self.assertNotIn("linuxArchive", normal)
                self.assertEqual(normal["linuxArchiveBytes"], len(file.getvalue()))
                self.assertEqual(self.inbox.get(receipt["code"], include_archive=True)["report"]["linuxArchive"],
                                 source["linuxArchive"])
            finally:
                server.shutdown()
                worker.join()

    def test_public_endpoint_accepts_only_writes(self):
        with Server(("127.0.0.1", 0), Handler) as server:
            server.inbox = self.inbox
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                def request(method, path, origin, body=None):
                    with closing(http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=4)) as conn:
                        conn.request(method, path, body, {"Origin": origin, "Content-Type": "application/json"})
                        response = conn.getresponse()
                        return response.status, response.read()

                self.assertEqual(request("POST", "/marks", "https://example.org", "{}")[0], 403)
                self.assertEqual(request("POST", "/marks", ORIGIN, '{"arbitrary":1}')[0], 422)
                status, data = request("POST", "/marks", ORIGIN, "{}")
                self.assertEqual(status, 201)
                result = json.loads(data)
                self.assertEqual(set(result), {"contextId"})
                self.assertRegex(result["contextId"], r"^[a-f0-9]{32}$")
                self.assertEqual(request("GET", "/marks", ORIGIN)[0], 405)
                payload = json.dumps(browser_report())
                self.assertEqual(request("POST", "/reports", "https://example.org", payload)[0], 403)
                status, data = request("POST", "/reports", ORIGIN, payload)
                self.assertEqual(status, 201)
                self.assertEqual(request("GET", "/reports", ORIGIN)[0], 405)
                self.assertEqual(request("GET", "/reports/" + json.loads(data)["code"], ORIGIN)[0], 405)
            finally:
                server.shutdown()
                worker.join()


if __name__ == "__main__":
    unittest.main()
