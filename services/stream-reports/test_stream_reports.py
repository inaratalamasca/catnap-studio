import http.client
from contextlib import closing
import json
import tempfile
import threading
import unittest
from unittest.mock import patch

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

    def test_retention_and_capacity(self):
        data = normalize(browser_report())
        with patch("stream_reports.now_utc", return_value=0):
            first = self.inbox.save(data)
        with patch("stream_reports.MAX_REPORTS", 1):
            with self.assertRaises(InboxFull):
                self.inbox.save({**data, "version": "1.2.1"})
        self.inbox.expire()
        self.assertIsNone(self.inbox.get(first))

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
