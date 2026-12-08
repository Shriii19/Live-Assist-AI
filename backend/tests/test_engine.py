from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from audio.live import LiveCall, SPEECH, StaleCallError


SYMPTOM = "My laptop is connected to Wi-Fi, but websites will not open."


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.call = LiveCall()
        self.addCleanup(self.call.close)

    def question(self, *lines):
        for line in lines:
            result = self.call.add_line(line)
        return result["guidance"]["question"]

    def wait_until_idle(self):
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            state = self.call.snapshot()
            if state["mode"] == "idle":
                self.assertEqual(state["error"], "")
                return state
            time.sleep(0.03)
        self.fail("The speech worker did not return to idle.")

    def test_web_followups(self):
        self.assertEqual(self.question(SYMPTOM), "Can another device on the same Wi-Fi open websites?")
        self.assertEqual(self.question("My phone can open websites."), "Can the laptop open the same website in a different browser?")
        self.assertIn("different website", self.question("Actually my phone cannot open websites either."))

    def test_excludes_unrelated_negation_and_questions(self):
        self.question("There is no problem opening websites.")
        self.assertEqual(self.call.snapshot()["guidance"]["topic"], "Awaiting symptoms")
        self.question("The internet works but my printer is offline.")
        self.assertEqual(self.call.snapshot()["guidance"]["topic"], "Printer connection")
        self.question(SYMPTOM, "Can another device on the same Wi-Fi open websites?", "My phone works on mobile data.")
        self.assertEqual(self.call.snapshot()["guidance"]["question"], "Can another device on the same Wi-Fi open websites?")

    def test_comparison_phone_answers(self):
        cases = (
            ("My phone doesn't work on this Wi-Fi either.", "different website"),
            ("It doesn't work either.", "different website"),
            ("My phone doesn't have a problem opening websites.", "different browser"),
            ("Yes, the website loads.", "different browser"),
            ("My phone can connect to Wi-Fi but I haven't tried a website.", "another device"),
            ("My phone is not on this Wi-Fi.", "another device"),
            ("My phone isn't on that network.", "another device"),
        )
        for reply, expected in cases:
            with self.subTest(reply=reply):
                self.call.reset()
                self.assertIn(expected, self.question("I'm connected to Wi-Fi but can't open websites.", reply))
                self.assertEqual(self.call.snapshot()["guidance"]["topic"], "Website access")

    def test_clarifying_question_is_not_a_reported_failure(self):
        self.question("Does the printer show an offline error?")
        self.assertEqual(self.call.snapshot()["guidance"]["topic"], "Awaiting symptoms")
        self.assertIn("another device", self.question("Can't open websites."))

    def test_other_support_scenarios(self):
        cases = [
            ("My printer will not print.", "There is a job stuck in the queue.", "oldest job"),
            ("The speakers have no sound.", "Yes", "volume mixer"),
            ("I have no audio.", "No", "output device"),
            ("I have no audio.", "The sound does not work in another app.", "output device"),
            ("My external monitor is blank.", "It says no signal.", "selected input"),
            ("My Wi-Fi will not connect.", "I cannot see the network. It is missing.", "another device"),
            ("My Wi-Fi will not connect.", "I cannot see the network.", "another device"),
            ("My second monitor is blank.", "I can't see its menu.", "power light"),
            ("The printer is offline.", "Actually, the printer is not offline.", "status does Windows show"),
        ]
        for symptom, answer, expected in cases:
            with self.subTest(symptom=symptom):
                self.call.reset()
                self.assertIn(expected, self.question(symptom, answer))

    def test_change_tag_avoids_copying_identical_transcripts(self):
        tag, initial = self.call.poll_snapshot()
        self.assertEqual(initial, self.call.snapshot())
        self.call.heartbeat()
        with patch.object(self.call, "snapshot", side_effect=AssertionError("Unchanged poll copied transcript")):
            self.assertEqual(self.call.poll_snapshot(tag), (tag, None))
        self.question(SYMPTOM)
        new_tag, result = self.call.poll_snapshot(tag)
        self.assertNotEqual(new_tag, tag)
        self.assertEqual(result["lines"][0]["text"], SYMPTOM)
        with self.call.for_call(initial["call_id"]):
            self.call.reset()
        with self.assertRaises(StaleCallError), self.call.for_call(initial["call_id"]):
            self.fail("A stale tab cannot update the replacement call")
        final_tag, clean = self.call.poll_snapshot(new_tag)
        self.assertNotEqual(new_tag, final_tag)
        self.assertFalse(clean["lines"])

    def test_keywords_and_articles(self):
        advice = self.call.add_line(SYMPTOM)["guidance"]
        self.assertEqual(set(advice["keywords"]), {"laptop", "Wi-Fi", "websites"})
        for article in self.call.articles():
            self.assertTrue(article["steps"] and article["keywords"])
            self.assertTrue(article["sources"][0]["url"].startswith("https://support.microsoft.com/"))

    def test_reset_and_snapshot_isolation(self):
        saved = self.call.add_line(SYMPTOM)
        saved["lines"][0]["text"] = "changed"
        self.assertEqual(self.call.snapshot()["lines"][0]["text"], SYMPTOM)
        empty = self.call.reset()
        self.assertNotEqual(saved["call_id"], empty["call_id"])
        self.assertEqual(empty["lines"], [])
        for value in ("", None, "a" * 8001):
            with self.assertRaises(ValueError):
                self.call.add_line(value)

    @unittest.skipUnless(sys.platform == "win32", "The bundled offline engine targets Windows x64.")
    def test_sample_speech_pipeline(self):
        with patch("audio.live.Recording.reserve", side_effect=AssertionError("Recording needs opt-in")):
            snap = self.call.start("sample")
        self.assertEqual(snap["mode"], "loading")
        with self.assertRaises(ValueError):
            self.call.start("sample")
        with self.assertRaises(ValueError):
            self.call.reset()
        snap = self.wait_until_idle()
        self.assertEqual(snap["guidance"]["question"], "Can another device on the same Wi-Fi open websites?")
        self.assertIn("websites", snap["lines"][0]["text"].lower())
        self.assertEqual(snap["lines"][0]["source"], "sample")
        self.assertEqual(snap["recordings"], [])
        print("Sample transcript:", snap["lines"][0]["text"])
        self.call.start("sample")
        self.call.stop()
        self.wait_until_idle()

    @unittest.skipUnless(sys.platform == "win32", "The bundled offline engine targets Windows x64.")
    def test_opt_in_recordings_and_downloads(self):
        ids = []
        for _ in range(2):
            self.call.start("sample", record_audio=True)
            results = self.wait_until_idle()["recordings"]
            ids.append(results[-1]["id"])
            self.assertEqual([segment["id"] for segment in results], ids)
        self.assertNotEqual(*ids)
        segment = results[-1]
        self.assertEqual(segment["source"], "sample")
        self.assertEqual(self.call._recordings[ids[0]][0].path.stat().st_size, results[0]["bytes"])
        first_path = self.call._recordings[ids[0]][0].path
        with self.call.recording(segment["id"]) as audio:
            path = Path(audio.name)
            with wave.open(audio, "rb") as saved, wave.open(str(SPEECH / "practice.wav"), "rb") as original:
                self.assertEqual(saved.getparams(), original.getparams())
                self.assertAlmostEqual(segment["duration_seconds"], original.getnframes() / original.getframerate(), places=3)
                self.assertEqual(saved.readframes(saved.getnframes()), original.readframes(original.getnframes()))
            # A download in progress may finish even when the operator starts a new call.
            self.assertEqual(self.call.reset()["recordings"], [])
            self.assertFalse(first_path.exists())
            self.assertTrue(path.exists())
            with self.assertRaises(ValueError), self.call.recording(segment["id"]):
                self.fail("A new download must not start after reset")
        self.assertFalse(path.exists())
        self.call.start("sample", record_audio=True)
        latest = self.wait_until_idle()["recordings"][0]
        with self.call.recording(latest["id"]) as audio:
            path = Path(audio.name)
        self.call.close()
        self.assertFalse(path.exists())

    def test_failed_recording_is_discarded(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch("audio.live.SPEECH", Path(folder)), patch("audio.live.tempfile.tempdir", folder):
                self.call.start("sample", record_audio=True)
                self.call._reader.join(10)
                self.assertFalse(self.call._reader.is_alive())
                snap = self.call.snapshot()
                self.assertTrue(snap["error"])
                self.assertEqual(snap["recordings"], [])
                self.assertEqual(list(Path(folder).iterdir()), [])

    def test_lease_and_shutdown(self):
        # Model a lost browser heartbeat without opening an audio device.
        with patch.object(self.call, "stop") as stop:
            self.call._source = "microphone"
            self.call._mode = "loading"
            self.call.heartbeat()
            self.call.expire_if_idle()
            stop.assert_not_called()
            self.call._last_heartbeat -= 46
            self.call.expire_if_idle()
            stop.assert_called_once()
        self.call.close()
        with self.assertRaises(ValueError):
            self.call.start("sample")


if __name__ == "__main__":
    unittest.main()
