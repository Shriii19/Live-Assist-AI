"""Start the single-technician, loopback-only Live Assist AI web app."""

import argparse
from hmac import compare_digest
from http.cookies import SimpleCookie, CookieError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import webbrowser
from urllib.parse import parse_qs, urlsplit

from audio.live import LiveCall, StaleCallError
from tickets import TicketStore


PROJECT = Path(__file__).resolve().parents[2]
PUBLIC = PROJECT / "frontend" / "public"
MAX_REQUEST = 80_000


class Workstation(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port, data_dir):
        self.call = LiveCall()
        self.tickets = TicketStore(data_dir / "tickets.sqlite3")
        self.key = secrets.token_urlsafe(32)
        super().__init__(("127.0.0.1", port), Handler)
        self.host = f"127.0.0.1:{self.server_port}"
        self.origin = f"http://{self.host}"
        self.cookie_name = f"liveassist_{self.server_port}"

    @property
    def launch_url(self):
        return f"{self.origin}/open/{self.key}"

    def service_actions(self):
        self.call.expire_if_idle()

    def server_close(self):
        self.call.close()
        super().server_close()


class Handler(BaseHTTPRequestHandler):
    server_version = "LiveAssist"
    sys_version = ""

    def log_message(self, fmt, *args):
        # Call content and local launch credentials stay out of the console.
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(12)

    def response_headers(self, status, size, content_type, headers):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        if status != 304:
            self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; "
                         "style-src 'self' 'unsafe-inline'; font-src 'self'; img-src 'self' data:; "
                         "connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()

    def reply(self, status, body=b"", content_type="text/plain; charset=utf-8", headers=()):
        self.response_headers(status, len(body), content_type, headers)
        if body:
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

    def send_json(self, value, status=200, headers=()):
        self.reply(status, json.dumps(value, ensure_ascii=False).encode(), "application/json; charset=utf-8", headers)

    def error(self, status, message):
        self.send_json({"error": message}, status)

    def valid_host(self):
        if self.headers.get("Host") == self.server.host:
            return True
        self.error(403, "Open the address printed by the local launcher.")
        return False

    def authenticated(self):
        jar = SimpleCookie()
        try:
            jar.load(self.headers.get("Cookie", ""))
        except CookieError:
            return False
        value = jar.get(self.server.cookie_name)
        return value is not None and compare_digest(value.value.encode(), self.server.key.encode())

    def do_GET(self):
        try:
            self.get_resource()
        except sqlite3.Error:
            self.error(503, "Could not read ticket history. Check the project data folder and retry.")
        except KeyError:
            self.error(404, "Ticket not found.")

    def get_resource(self):
        if not self.valid_host():
            return
        url = urlsplit(self.path)
        path = url.path
        if path.startswith("/open/"):
            if not compare_digest(path[6:].encode(), self.server.key.encode()):
                self.error(403, "Use the current launch link from the Live Assist AI console.")
                return
            cookie = f"{self.server.cookie_name}={self.server.key}; Path=/; HttpOnly; SameSite=Strict"
            self.reply(303, headers=[("Set-Cookie", cookie), ("Location", "/")])
            return
        if not self.authenticated():
            self.reply(403, b"Open Start Live Assist AI.cmd in the project folder to access your local workspace.")
            return
        if path == "/api/live":
            self.server.call.heartbeat()
            tag, snapshot = self.server.call.poll_snapshot(self.headers.get("If-None-Match"))
            if snapshot is None:
                self.reply(304, headers=[("ETag", tag)])
            else:
                self.send_json(snapshot, headers=[("ETag", tag)])
        elif path == "/api/articles":
            self.send_json({"articles": self.server.call.articles()})
        elif path == "/api/tickets":
            store = self.server.tickets
            summaries = parse_qs(url.query).get("view") == ["summary"]
            self.send_json({"tickets": store.list_summaries() if summaries else store.list_tickets()})
        elif match := re.fullmatch(r"/api/tickets/by-call/([A-Za-z0-9_-]{1,160})", path):
            self.send_json({"ticket": self.server.tickets.get_by_call(match[1])})
        elif match := re.fullmatch(r"/api/tickets/(\d+)", path):
            self.send_json({"ticket": self.server.tickets.get_ticket(int(match[1]))})
        elif path == "/api/tickets.csv":
            data = self.server.tickets.export_csv().encode("utf-8-sig")
            self.reply(200, data, "text/csv; charset=utf-8",
                       [("Content-Disposition", 'attachment; filename="live-assist-tickets.csv"')])
        elif match := re.fullmatch(r"/api/recordings/([A-Za-z0-9_-]{1,64})\.wav", path):
            self.recording_file(match[1])
        elif path.startswith("/api/"):
            self.error(404, "Unknown API route.")
        else:
            self.static_file(path)

    def recording_file(self, recording_id):
        try:
            with self.server.call.recording(recording_id) as audio:
                size = audio.seek(0, 2)
                audio.seek(0)
                self.response_headers(200, size, "audio/wav", [
                    ("Content-Disposition", f'attachment; filename="live-assist-{recording_id}.wav"')])
                shutil.copyfileobj(audio, self.wfile)
        except (ValueError, FileNotFoundError):
            self.error(404, "This recording is no longer available.")
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def static_file(self, path):
        relative = "index.html" if path == "/" else path.lstrip("/")
        if not re.fullmatch(r"[a-zA-Z0-9_./-]+", relative):
            self.error(404, "File not found.")
            return
        asset = (PUBLIC / relative).resolve()
        if PUBLIC not in asset.parents or not asset.is_file():
            self.error(404, "File not found.")
            return
        mime = mimetypes.guess_type(asset.name)[0] or "application/octet-stream"
        if asset.suffix == ".js":
            mime = "text/javascript"
        self.reply(200, asset.read_bytes(), mime)

    def read_json(self):
        if self.headers.get_content_type() != "application/json":
            raise ValueError("Expected JSON.")
        size = int(self.headers.get("Content-Length", "0"))
        if size < 1 or size > MAX_REQUEST:
            raise ValueError("Request is empty or too large.")
        data = json.loads(self.rfile.read(size))
        if not isinstance(data, dict):
            raise ValueError("Expected a JSON object.")
        return data

    def do_POST(self):
        if not self.valid_host():
            return
        if (not self.authenticated() or self.headers.get("Origin", self.server.origin) != self.server.origin
                or self.headers.get("X-LiveAssist") != "1"):
            self.error(403, "Reopen the workspace from the local launcher.")
            return
        try:
            data = self.read_json()
            self.update(urlsplit(self.path).path, data)
        except StaleCallError as exc:
            self.error(409, str(exc))
        except (ValueError, TypeError, UnicodeError) as exc:
            self.error(400, str(exc))
        except KeyError:
            self.error(404, "Ticket not found.")
        except sqlite3.Error:
            self.error(503, "Could not write the ticket database. Check the project data folder and retry.")

    def change_call(self, call, path, data):
        if path == "/api/start":
            record = data.get("record_audio", False)
            if not isinstance(record, bool):
                raise ValueError("Recording must be on or off.")
            return call.start(data.get("source"), record_audio=record)
        if path == "/api/stop":
            return call.stop()
        if path == "/api/line":
            text = data.get("text")
            if not isinstance(text, str) or not (1 <= len(text.strip()) <= 4000):
                raise ValueError("Enter a caller reply of 1 to 4,000 characters.")
            return call.add_line(text)
        return call.reset()

    def update(self, path, data):
        call, store = self.server.call, self.server.tickets
        if path in ("/api/start", "/api/stop", "/api/line", "/api/reset"):
            with call.for_call(data.get("call_id")):
                snapshot = self.change_call(call, path, data)
            self.send_json(snapshot)
        elif path == "/api/tickets":
            snapshot = call.snapshot()
            if snapshot["call_id"] != data.get("call_id"):
                self.error(409, "The call has changed. Review the current call before saving.")
            elif snapshot["mode"] != "idle":
                self.error(409, "Stop the audio and wait for the last words before saving.")
            else:
                ticket = store.save(snapshot, data.get("notes", ""), data.get("status", "open"))
                self.send_json({"ticket": ticket})
        elif match := re.fullmatch(r"/api/tickets/(\d+)/(status|delete)", path):
            ticket_id = int(match[1])
            if match[2] == "status":
                self.send_json({"ticket": store.set_status(ticket_id, data.get("status"))})
            else:
                store.delete(ticket_id)
                self.send_json({"ok": True})
        else:
            self.error(404, "Unknown API route.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=0, help="local port; default chooses an available port")
    parser.add_argument("--data-dir", type=Path, default=PROJECT / "data", help="ticket database directory")
    parser.add_argument("--no-browser", action="store_true", help="print the local link without opening it")
    args = parser.parse_args()
    with Workstation(args.port, args.data_dir) as server:
        print("Live Assist AI is ready. Keep this window open while you use the app.", flush=True)
        print(server.launch_url, flush=True)
        print("Press Ctrl+C here to stop the local server.", flush=True)
        if not args.no_browser:
            webbrowser.open(server.launch_url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
