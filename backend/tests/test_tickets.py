import csv
import io
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from tickets import TicketStore


def call(call_id="first"):
    return {
        "call_id": call_id,
        "lines": [
            {"text": "Hello", "source": "microphone", "time": "2026-01-01T10:00:00Z"},
            {"text": "Websites will not open.", "source": "microphone", "time": "2026-01-01T10:00:10Z"},
        ],
        "guidance": {
            "topic": "Web access",
            "question": "Can another device on the same Wi-Fi open websites?",
            "steps": ["Try a second device."],
            "keywords": ["websites"],
            "sources": [],
        },
    }


class TicketStoreTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "data" / "tickets.sqlite3"
        self.store = TicketStore(self.path)

    def test_persistence_summary_and_order(self):
        first = self.store.save(call(), "Awaiting caller reply.")
        second = self.store.save(call("second"))
        self.assertEqual(TicketStore(self.path).list_tickets(), [second, first])
        self.assertEqual(first["lines"], call()["lines"])
        self.assertEqual(first["guidance"], call()["guidance"])
        self.assertIn("Websites will not open.", first["summary"])
        self.assertIn(call()["guidance"]["question"], first["summary"])

    def test_repeat_save_preserves_identity_and_creation_date(self):
        initial = self.store.save(call())
        updated_call = call()
        updated_call["lines"].append({"text": "My phone works."})
        updated = self.store.save(updated_call, notes="Changed browser.", status="resolved")
        self.assertEqual((updated["id"], updated["created_at"]), (initial["id"], initial["created_at"]))
        self.assertEqual(updated["status"], "resolved")
        self.assertEqual(updated["notes"], "Changed browser.")
        self.assertEqual(self.store.list_tickets(), [updated])

    def test_parallel_requests_save_each_call_once(self):
        with ThreadPoolExecutor(max_workers=6) as pool:
            tickets = list(pool.map(lambda i: self.store.save(call(str(i % 2))), range(16)))
        self.assertEqual(len({ticket["id"] for ticket in tickets}), 2)
        self.assertEqual(len(self.store.list_tickets()), 2)

    def test_history_summaries_and_single_ticket_lookup(self):
        self.assertEqual(self.store.list_summaries(), [])
        first = self.store.save(call(), "Initial notes")
        self.store.save(call("second"))
        amended = call()
        amended["lines"].append({"text": "Opening another browser fixed it."})
        latest = self.store.save(amended, "Final notes", "resolved")
        reopened = TicketStore(self.path)
        summaries = reopened.list_summaries()
        self.assertEqual([row["call_id"] for row in summaries], ["second", "first"])
        expected = {key: value for key, value in latest.items() if key not in {"lines", "guidance"}}
        self.assertEqual(summaries[1], {**expected, "line_count": 3})
        self.assertEqual(reopened.get_by_call("first"), latest)
        self.assertEqual(reopened.get_ticket(first["id"]), latest)
        reopened.delete(first["id"])
        self.assertIsNone(reopened.get_by_call("first"))
        with self.assertRaises(KeyError):
            reopened.get_ticket(first["id"])

    def test_validation_does_not_change_history(self):
        for kwargs in ({"notes": 1}, {"status": "closed"}, {"notes": "x" * 10001}):
            with self.subTest(kwargs=tuple(kwargs)), self.assertRaises(ValueError):
                self.store.save(call(), **kwargs)
        snapshot = call()
        snapshot["lines"] = []
        with self.assertRaisesRegex(ValueError, "transcript"):
            self.store.save(snapshot)
        self.assertEqual(self.store.list_tickets(), [])

    def test_status_and_deletion(self):
        saved = self.store.save(call())
        with self.assertRaises(ValueError):
            self.store.set_status(saved["id"], "complete")
        self.assertEqual(self.store.set_status(saved["id"], "resolved")["status"], "resolved")
        self.store.delete(saved["id"])
        self.assertEqual(self.store.list_tickets(), [])
        with self.assertRaises(KeyError):
            self.store.set_status(saved["id"], "open")
        with self.assertRaises(KeyError):
            self.store.delete(saved["id"])

    def test_export_preserves_text_and_neutralizes_untrusted_formulas(self):
        snapshot = call()
        snapshot["lines"][0]["text"] = '=SUM(1,2), "hello"'
        snapshot["guidance"]["topic"] = "＝1+1"
        snapshot["guidance"]["question"] = " \t@SUM(1)"
        self.store.save(snapshot, notes='@cmd,"café"\nsecond line')
        rows = list(csv.DictReader(io.StringIO(self.store.export_csv(), newline="")))
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["Topic"], "'＝1+1")
        self.assertEqual(row["Technician notes"], "'@cmd,\"café\"\nsecond line")
        self.assertEqual(row["Suggested question"], "' \t@SUM(1)")
        self.assertTrue(row["Transcript"].startswith("'=SUM(1,2)"))
        self.assertIn("\nWebsites will not open.", row["Transcript"])


if __name__ == "__main__":
    unittest.main()
