"""Local ticket history for the Live Assist AI workstation."""

import csv
import io
import json
import sqlite3
import unicodedata
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


def _status(value):
    if value not in ("open", "resolved"):
        raise ValueError("Choose open or resolved for the ticket status.")
    return value


def _text(value, label, limit, *, required=False):
    if not isinstance(value, str):
        raise ValueError(f"{label} must be text.")
    value = value.strip()
    if required and not value:
        raise ValueError(f"{label} is missing.")
    if len(value) > limit:
        raise ValueError(f"{label} must be {limit:,} characters or fewer.")
    return value


def _summary(lines, guidance):
    keywords = [word.casefold() for word in guidance.get("keywords", []) if isinstance(word, str) and word.strip()]
    symptom = next((line["text"] for line in lines if any(word in line["text"].casefold() for word in keywords)), lines[0]["text"])
    if len(symptom) > 240:
        symptom = symptom[:237].rstrip() + "…"
    summary = f"Caller said “{symptom}”."
    question = guidance.get("question")
    if question:
        summary += f" Ask “{question}”"
    return summary


def _csv_cell(value):
    # Quoting protects field boundaries. The apostrophe keeps spreadsheet
    # programs from interpreting caller or technician text as a formula.
    if not isinstance(value, str):
        return value
    normalized = unicodedata.normalize("NFKC", value).lstrip(" \ufeff")
    if normalized.startswith(("\t", "\r", "\n")) or normalized.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


class TicketStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("""
                CREATE TABLE IF NOT EXISTS tickets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    call_id TEXT NOT NULL UNIQUE,
                    created_at TEXT NOT NULL,
                    topic TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('open', 'resolved')),
                    notes TEXT NOT NULL,
                    lines_json TEXT NOT NULL,
                    guidance_json TEXT NOT NULL
                )
            """)

    @contextmanager
    def _connection(self):
        # Each HTTP handler gets its own connection. SQLite waits up to ten
        # seconds for a concurrent writer and commits or rolls back as a unit.
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _ticket(row):
        ticket = dict(row)
        ticket["lines"] = json.loads(ticket.pop("lines_json"))
        ticket["guidance"] = json.loads(ticket.pop("guidance_json"))
        return ticket

    def list_tickets(self):
        with self._connection() as db:
            rows = db.execute("SELECT * FROM tickets ORDER BY created_at DESC, id DESC")
            return [self._ticket(row) for row in rows]

    def list_summaries(self):
        with self._connection() as db:
            rows = db.execute("""
                SELECT id, call_id, created_at, topic, summary, status, notes,
                       json_array_length(lines_json) AS line_count
                FROM tickets ORDER BY created_at DESC, id DESC
            """)
            return [dict(row) for row in rows]

    def get_ticket(self, ticket_id):
        with self._connection() as db:
            row = db.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
            if row is None:
                raise KeyError(ticket_id)
            return self._ticket(row)

    def get_by_call(self, call_id):
        with self._connection() as db:
            row = db.execute("SELECT * FROM tickets WHERE call_id = ?", (call_id,)).fetchone()
            return self._ticket(row) if row is not None else None

    def save(self, snapshot, notes="", status="open"):
        if not isinstance(snapshot, dict):
            raise ValueError("A call is required.")
        call_id = _text(snapshot.get("call_id"), "Call ID", 160, required=True)
        notes = _text(notes, "Notes", 10000)
        status = _status(status)
        if not isinstance(snapshot.get("lines"), list) or not snapshot["lines"]:
            raise ValueError("Add a transcript line before saving a ticket.")

        lines = []
        for line in snapshot["lines"]:
            if not isinstance(line, dict):
                raise ValueError("Each transcript line must include text.")
            text = _text(line.get("text"), "Transcript line", 32000, required=True)
            lines.append({**line, "text": text})
        guidance = snapshot.get("guidance")
        if not isinstance(guidance, dict):
            raise ValueError("The call is missing its guidance.")
        topic = _text(guidance.get("topic"), "Topic", 240, required=True)
        summary = _summary(lines, guidance)
        created_at = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        with self._connection() as db:
            db.execute("""
                INSERT INTO tickets (call_id, created_at, topic, summary, status, notes, lines_json, guidance_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(call_id) DO UPDATE SET
                    topic = excluded.topic, summary = excluded.summary, status = excluded.status,
                    notes = excluded.notes, lines_json = excluded.lines_json,
                    guidance_json = excluded.guidance_json
            """, (call_id, created_at, topic, summary, status, notes,
                  json.dumps(lines, ensure_ascii=False), json.dumps(guidance, ensure_ascii=False)))
            row = db.execute("SELECT * FROM tickets WHERE call_id = ?", (call_id,)).fetchone()
            return self._ticket(row)

    def set_status(self, ticket_id, status):
        status = _status(status)
        with self._connection() as db:
            changed = db.execute("UPDATE tickets SET status = ? WHERE id = ?", (status, ticket_id))
            if not changed.rowcount:
                raise KeyError(ticket_id)
            return self._ticket(db.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone())

    def delete(self, ticket_id):
        with self._connection() as db:
            changed = db.execute("DELETE FROM tickets WHERE id = ?", (ticket_id,))
            if not changed.rowcount:
                raise KeyError(ticket_id)

    def export_csv(self):
        destination = io.StringIO(newline="")
        writer = csv.writer(destination, quoting=csv.QUOTE_ALL)
        writer.writerow(["Ticket ID", "Created (UTC)", "Topic", "Status", "Summary",
                         "Technician notes", "Suggested question", "Transcript"])
        for ticket in self.list_tickets():
            transcript = "\n".join(line["text"] for line in ticket["lines"])
            fields = [ticket["id"], ticket["created_at"], ticket["topic"], ticket["status"],
                      ticket["summary"], ticket["notes"], ticket["guidance"].get("question", ""), transcript]
            writer.writerow([_csv_cell(value) for value in fields])
        return destination.getvalue()
