from contextlib import closing
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from incident_index import iso
from stream_reports import Inbox
from watch_stream_reports import publish, readonly, scan, setup_queue


NOW = 1796272400
AT = NOW - 30


class WatchTests(unittest.TestCase):
    def setUp(self):
        fixture = tempfile.TemporaryDirectory()
        self.addCleanup(fixture.cleanup)
        root = Path(fixture.name)
        (root / "source").mkdir()
        self.inbox = Inbox(root / "source")
        self.queue = sqlite3.connect(root / "watch.sqlite3")
        self.addCleanup(self.queue.close)
        setup_queue(self.queue)
        self.mailbox = root / "Mailbox" / "Inbox"
        self.mailbox.mkdir(parents=True)
        (self.mailbox.parent / "Filed").mkdir()

    def receipt(self, code, reporter, report=None):
        report = report or {"edition": "browser", "glitchMarks": []}
        with closing(self.inbox.connect()) as db, db:
            db.execute("INSERT INTO reports VALUES (?, ?, ?, ?, ?, ?)",
                       (code, NOW, code, report["edition"], 1, json.dumps(report)))
            db.execute("INSERT INTO report_marks VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                       (code, 0, AT, reporter, "discord", "same", "Do not publish this name", "listener"))

    def run_scan(self):
        with closing(readonly(self.inbox.path)) as source, self.queue:
            scan(source, self.queue, NOW)
        with self.queue:
            publish(self.queue, self.mailbox)

    def test_deduplicate_same_checker_and_deliver_one_note_for_shared_marks(self):
        self.receipt("AAAABBBB01", "source-one")
        self.receipt("AAAABBBB02", "source-one")
        self.run_scan()
        self.assertEqual(list(self.mailbox.iterdir()), [])
        self.receipt("AAAABBBB03", "source-two")
        self.run_scan()
        note, = self.mailbox.glob("*.md")
        self.assertIn("2 distinct checker IDs", note.read_text())
        self.assertNotIn("source-one", note.read_text())
        self.assertNotIn("Do not publish this name", note.read_text())
        self.run_scan()
        self.assertEqual(list(self.mailbox.iterdir()), [note])
        self.assertEqual(self.queue.execute("SELECT COUNT(*) FROM alerts").fetchone()[0], 1)

    def test_report_with_one_failed_probe_and_unrelated_outage_stays_quiet(self):
        report = {
            "edition": "browser", "platform": "twitch",
            "glitchMarks": [{"time": iso(AT)}],
            "readings": [{"name": "Catnap web probe", "readings": [
                {"time": iso(AT - 40), "result": "ok", "tabVisible": True},
                {"time": iso(AT), "result": "timeout", "tabVisible": True},
            ]}],
            "serverContext": [{"markIndex": 0, "marked_at": AT, "state": "sampled", "provider_status": {
                "discord": {"at": AT, "components": {"Voice": "major_outage"}},
            }}],
        }
        self.receipt("AAAABBBB01", "source-one", report)
        self.run_scan()
        self.assertEqual(list(self.mailbox.iterdir()), [])

    def test_provider_and_browser_evidence_are_queued_and_retried(self):
        report = {
            "edition": "browser", "platform": "discord",
            "glitchMarks": [{"time": iso(AT)}],
            "readings": [{"name": "Catnap web probe", "readings": [
                {"time": iso(AT - 40), "result": "ok", "tabVisible": True},
                {"time": iso(AT), "result": "timeout", "tabVisible": True},
                {"time": iso(AT + 5), "result": "unreachable", "tabVisible": True},
            ]}],
            "serverContext": [{"markIndex": 0, "marked_at": AT, "state": "sampled", "provider_status": {
                "discord": {"at": AT, "components": {"Voice": "major_outage"}},
            }}],
        }
        self.receipt("AAAABBBB01", "source-one", report)
        with closing(readonly(self.inbox.path)) as source, self.queue:
            scan(source, self.queue, NOW)
        with self.assertRaises(OSError), self.queue:
            publish(self.queue, self.mailbox / "unavailable")
        self.assertEqual(self.queue.execute("SELECT COUNT(*) FROM alerts WHERE filed = 0").fetchone()[0], 2)
        self.run_scan()
        self.assertEqual(len(list(self.mailbox.glob("*.md"))), 2)
        self.assertEqual(self.queue.execute("SELECT COUNT(*) FROM alerts WHERE filed = 0").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
