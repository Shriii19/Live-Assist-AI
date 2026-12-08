"""Exercise the normal launch, call, ticket and export routes with an isolated database."""

import csv
from http.cookiejar import CookieJar
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import time
import unittest
from urllib.error import HTTPError
from urllib.request import build_opener, HTTPCookieProcessor, ProxyHandler, Request

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from main import Workstation


class WorkstationTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.app = Workstation(0, Path(temp.name))
        thread = Thread(target=self.app.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.app.server_close)
        self.addCleanup(self.app.shutdown)
        self.browser = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))
        with self.browser.open(self.app.launch_url) as response:
            self.assertEqual(response.status, 200)

    def api(self, path, data=None):
        request = Request(self.app.origin + "/api/" + path)
        if data is not None:
            request.data = json.dumps(data).encode()
            request.add_header("Content-Type", "application/json")
            request.add_header("X-LiveAssist", "1")
            request.add_header("Origin", self.app.origin)
        with self.browser.open(request) as response:
            return json.load(response)

    def test_live_call_to_ticket(self):
        initial = self.api("live")
        self.assertEqual(initial["mode"], "idle")
        self.assertEqual(initial["lines"], [])
        self.api("start", {"source": "sample", "record_audio": True})
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            live = self.api("live")
            if live["mode"] == "idle":
                break
            time.sleep(.1)
        self.assertEqual(live["mode"], "idle")
        self.assertFalse(live["error"])
        self.assertEqual(live["guidance"]["question"], "Can another device on the same Wi-Fi open websites?")
        audio_url = self.app.origin + "/api/recordings/" + live["recordings"][0]["id"] + ".wav"
        with self.browser.open(audio_url) as audio:
            self.assertEqual(audio.read(4), b"RIFF")
        reply = self.api("line", {"text": "My phone can open websites on the same Wi-Fi."})
        self.assertIn("browser", reply["guidance"]["question"].lower())
        ticket = self.api("tickets", {"call_id": live["call_id"], "notes": "Checked phone", "status": "open"})["ticket"]
        self.assertTrue(ticket["lines"])
        ticket_id = ticket["id"]
        self.api(f"tickets/{ticket_id}/status", {"status": "resolved"})
        reset = self.api("reset", {})
        self.assertNotEqual(live["call_id"], reset["call_id"])
        self.assertFalse(reset["lines"])
        with self.assertRaises(HTTPError) as expired:
            self.browser.open(audio_url)
        self.assertEqual(expired.exception.code, 404)
        expired.exception.close()
        self.assertEqual(self.api("tickets")["tickets"][0]["status"], "resolved")
        with self.browser.open(self.app.origin + "/api/tickets.csv") as export:
            rows = list(csv.reader(io.StringIO(export.read().decode("utf-8-sig"))))
        self.assertIn("Checked phone", rows[1])
        self.api(f"tickets/{ticket_id}/delete", {})
        self.assertFalse(self.api("tickets")["tickets"])

    def test_local_session_and_catalog(self):
        guest = build_opener(ProxyHandler({}))
        with self.assertRaises(HTTPError) as blocked:
            guest.open(self.app.origin + "/api/tickets")
        self.assertEqual(blocked.exception.code, 403)
        blocked.exception.close()
        self.assertGreaterEqual(len(self.api("articles")["articles"]), 4)
        with self.assertRaises(HTTPError) as empty:
            self.api("tickets", {"call_id": self.api("live")["call_id"]})
        self.assertEqual(empty.exception.code, 400)
        empty.exception.close()
        with self.assertRaises(HTTPError) as stale:
            self.api("tickets", {"call_id": "previous-call"})
        self.assertEqual(stale.exception.code, 409)
        stale.exception.close()

    def test_unchanged_poll_and_outdated_tab(self):
        url = self.app.origin + "/api/live"
        with self.browser.open(url) as first:
            original = json.load(first)
            tag = first.headers["ETag"]
        conditional = Request(url, headers={"If-None-Match": tag})
        with self.assertRaises(HTTPError) as cached:
            self.browser.open(conditional)
        with cached.exception as unchanged:
            self.assertEqual(unchanged.code, 304)
            self.assertEqual(unchanged.headers["ETag"], tag)
            self.assertEqual(unchanged.read(), b"")
        replacement = self.api("reset", {"call_id": original["call_id"]})
        with self.browser.open(conditional) as changed:
            self.assertNotEqual(changed.headers["ETag"], tag)
            self.assertEqual(json.load(changed)["call_id"], replacement["call_id"])
        for path, fields in [("line", {"text": "An old reply"}), ("start", {"source": "sample"}),
                             ("stop", {}), ("reset", {})]:
            with self.subTest(path=path):
                with self.assertRaises(HTTPError) as failed:
                    self.api(path, {**fields, "call_id": original["call_id"]})
                with failed.exception as conflict:
                    self.assertEqual(conflict.code, 409)
        current = self.api("live")
        self.assertEqual(current["call_id"], replacement["call_id"])
        self.assertEqual(current["lines"], [])
        self.assertEqual(current["mode"], "idle")

    def test_history_summary_and_single_ticket_reads(self):
        call = self.api("line", {"text": "My printer is offline."})
        self.assertIsNone(self.api("tickets/by-call/" + call["call_id"])["ticket"])
        saved = self.api("tickets", {"call_id": call["call_id"], "notes": "Check the printer queue."})["ticket"]
        summary = self.api("tickets?view=summary")["tickets"][0]
        self.assertEqual(summary["id"], saved["id"])
        self.assertEqual(summary["line_count"], 1)
        self.assertNotIn("lines", summary)
        self.assertNotIn("guidance", summary)
        self.assertEqual(self.api("tickets/by-call/" + call["call_id"])["ticket"], saved)
        self.assertEqual(self.api(f"tickets/{saved['id']}")["ticket"], saved)
        self.assertEqual(self.api("tickets")["tickets"], [saved])
        with self.assertRaises(HTTPError) as missing:
            self.api("tickets/987654")
        with missing.exception as response:
            self.assertEqual(response.code, 404)


if __name__ == "__main__":
    unittest.main()
