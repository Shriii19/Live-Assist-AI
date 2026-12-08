"""One local call session shared by the technician's browser and the speech worker."""

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from uuid import uuid4
import wave

from recommendation.catalog import Advice, library


SPEECH = Path(__file__).resolve().parents[1] / "transcription"
MICROPHONE_LEASE_SECONDS = 45


class StaleCallError(ValueError):
    """The browser is trying to change a previous call."""


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


@dataclass
class Recording:
    id: str
    source: str
    created_at: str
    path: Path
    readers: int = 0

    @classmethod
    def reserve(cls, source):
        with tempfile.NamedTemporaryFile(prefix="liveassist-", suffix=".wav", delete=False) as file:
            return cls(str(uuid4()), source, timestamp(), Path(file.name))

    def describe(self):
        """A worker that stops during model loading may produce no audio."""
        size = self.path.stat().st_size
        if not size:
            return None
        with wave.open(str(self.path), "rb") as wav:
            frames = wav.getnframes()
            if not frames:
                return None
            wav.setpos(frames - 1)
            if len(wav.readframes(1)) != wav.getsampwidth() * wav.getnchannels():
                raise ValueError("The recording ended before the WAV was complete.")
            duration = frames / wav.getframerate()
        return {
            "id": self.id, "source": self.source, "created_at": self.created_at,
            "bytes": size, "duration_seconds": round(duration, 3),
            "filename": f"LiveAssist-{self.source}-{self.id[:8]}.wav",
        }


class LiveCall:
    def __init__(self):
        self._lock = threading.RLock()
        self._worker = None
        self._reader = None
        self._closed = False
        self._source = None
        self._mode = "idle"
        self._record_audio = False
        self._last_heartbeat = time.monotonic()
        self._recordings = {}
        self._last_signature = None
        self._revision = 0
        self.reset()

    @contextmanager
    def for_call(self, expected_id=None):
        """Run an action against the call that the technician actually saw."""
        with self._lock:
            if expected_id is not None and expected_id != self._id:
                raise StaleCallError("The call has changed. Refresh the current call and try again.")
            yield self

    def poll_snapshot(self, if_none_match=None):
        with self._lock:
            # Lines and completed recordings only grow during a given call.
            # Guidance changes with new lines. Heartbeats do not alter the display.
            signature = (self._id, len(self._lines), len(self._recordings), self._partial,
                         self._mode, self._record_audio, self._error)
            if signature != self._last_signature:
                self._last_signature = signature
                self._revision += 1
            tag = f'"{self._id}-{self._revision}"'
            return tag, None if tag == if_none_match else self.snapshot()

    def snapshot(self):
        with self._lock:
            return {
                "call_id": self._id,
                "started_at": self._started,
                "lines": [line.copy() for line in self._lines],
                "partial": self._partial,
                "mode": self._mode,
                "record_audio": self._record_audio,
                "error": self._error,
                "guidance": self._advice.card(),
                "recordings": [meta.copy() for _, meta in self._recordings.values()],
            }

    def articles(self):
        return library()

    def heartbeat(self):
        with self._lock:
            self._last_heartbeat = time.monotonic()

    def expire_if_idle(self):
        with self._lock:
            expired = time.monotonic() - self._last_heartbeat > MICROPHONE_LEASE_SECONDS
            if expired and self._source == "microphone" and self._mode in ("loading", "microphone"):
                self._error = "Microphone stopped because the live call page was inactive."
                self.stop()

    def reset(self):
        with self._lock:
            if self._closed:
                raise ValueError("The call desk is closed.")
            if self._worker is not None:
                raise ValueError("Stop audio capture before starting a new call.")
            self._clear_recordings()
            self._id = str(uuid4())
            self._started = timestamp()
            self._lines = []
            self._partial = ""
            self._error = ""
            self._advice = Advice()
            return self.snapshot()

    def _clear_recordings(self):
        for segment, _ in self._recordings.values():
            if not segment.readers:
                segment.path.unlink(missing_ok=True)
        self._recordings.clear()

    @contextmanager
    def recording(self, recording_id):
        with self._lock:
            if recording_id not in self._recordings:
                raise ValueError("This recording is no longer available.")
            segment, _ = self._recordings[recording_id]
            stream = segment.path.open("rb")
            segment.readers += 1
        try:
            with stream:
                yield stream
        finally:
            with self._lock:
                segment.readers -= 1
                if not segment.readers and segment.id not in self._recordings:
                    segment.path.unlink(missing_ok=True)

    def add_line(self, text):
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Enter the caller's reply first.")
        if len(text) > 8000:
            raise ValueError("Split the reply into lines shorter than 8,001 characters.")
        with self._lock:
            if self._closed:
                raise ValueError("The call desk is closed.")
            self._append(text.strip(), "typed")
            return self.snapshot()

    def _append(self, text, source):
        self._lines.append({"text": text, "source": source, "time": timestamp()})
        self._advice.add(text)

    def start(self, source, record_audio=False):
        if source not in ("microphone", "sample"):
            raise ValueError("Choose microphone or sample audio.")
        if type(record_audio) is not bool:
            raise ValueError("Choose whether to keep a recording.")
        with self._lock:
            if self._closed:
                raise ValueError("The call desk is closed.")
            if self._worker is not None:
                raise ValueError("Audio capture is already active.")
            executable = Path(sys.executable)
            if executable.name.lower() == "pythonw.exe":
                executable = executable.with_name("python.exe")
            args = [str(executable), "-B", "-u", str(SPEECH / "recognize.py")]
            if source == "sample":
                args += ["--wav", str(SPEECH / "practice.wav"), "--control-stdin"]
            segment = None
            try:
                if record_audio:
                    segment = Recording.reserve(source)
                    args.extend(["--record-to", str(segment.path)])
                worker = subprocess.Popen(
                    args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    encoding="utf-8", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except OSError as error:
                if segment:
                    segment.path.unlink(missing_ok=True)
                self._error = f"Could not start the speech engine. {error}"
                raise ValueError(self._error) from error
            self._source = source
            self._record_audio = bool(segment)
            self._worker = worker
            self._mode = "loading"
            self._error = ""
            self._partial = ""
            self._last_heartbeat = time.monotonic()
            self._reader = threading.Thread(target=self._read, args=(worker, source, segment), daemon=True)
            self._reader.start()
            return self.snapshot()

    def _read(self, worker, source, segment):
        completed = False
        try:
            for line in worker.stdout:
                event = json.loads(line)
                kind = event["kind"]
                text = event.get("text", "").strip()
                with self._lock:
                    if kind == "ready" and self._mode == "loading":
                        self._mode = source
                    elif kind == "partial":
                        self._partial = text
                    elif kind == "final":
                        self._partial = ""
                        if text:
                            self._append(text, source)
                    elif kind == "error":
                        self._error = text
                    elif kind == "stopped":
                        completed = True
        except (OSError, ValueError, KeyError) as error:
            with self._lock:
                self._error = f"Could not read the speech stream. {error}"
            self._terminate(worker)
        finally:
            worker.stdout.close()
            exit_code = worker.wait()
            with self._lock:
                try:
                    worker.stdin.close()
                except OSError:
                    pass
                if exit_code and self._mode != "stopping" and not self._error:
                    self._error = "The speech engine stopped unexpectedly. Check your audio input and try again."
                if segment:
                    try:
                        meta = segment.describe() if completed and not exit_code and not self._closed else None
                        if meta:
                            self._recordings[segment.id] = segment, meta
                    except (EOFError, OSError, ValueError, wave.Error) as error:
                        self._error = f"The WAV recording could not be finalized. {error}"
                    finally:
                        if segment.id not in self._recordings:
                            segment.path.unlink(missing_ok=True)
                self._worker = None
                self._source = None
                self._record_audio = False
                self._mode = "idle"
                self._partial = ""

    @staticmethod
    def _terminate(worker):
        if worker.poll() is None:
            try:
                worker.terminate()
            except OSError:
                pass

    def stop(self):
        with self._lock:
            worker = self._worker
            if worker and self._mode != "stopping":
                self._mode = "stopping"
                try:
                    worker.stdin.write("stop\n")
                    worker.stdin.flush()
                except OSError:
                    pass
                # An unplugged device can block its native read past an ordinary stop.
                deadline = threading.Timer(3, self._terminate, args=(worker,))
                deadline.daemon = True
                deadline.start()
            return self.snapshot()

    def close(self):
        with self._lock:
            self._closed = True
            self.stop()
            reader = self._reader
        if reader is not None:
            reader.join(timeout=5)
        with self._lock:
            self._clear_recordings()
