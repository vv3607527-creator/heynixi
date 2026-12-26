"""SQLite storage for local notes, todos, and reminders.

The database stores only user-authored text and timestamps. Audio is never
persisted, and no telemetry or analytics tables exist.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable

from localvoice.timeutil import now_iso


@dataclass(frozen=True)
class Note:
    id: int
    title: str
    body: str
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class Todo:
    id: int
    text: str
    done: bool
    created_at: str
    completed_at: str | None


@dataclass(frozen=True)
class Reminder:
    id: int
    text: str
    due_at: str
    status: str
    created_at: str
    notified_at: str | None


@dataclass(frozen=True)
class Event:
    """One immutable entry in the assistant history.

    ``kind`` is one of ``command``, ``dictation``, ``task``, ``message``.
    ``status`` is one of ``ok``, ``failed``, ``running``.
    """

    id: int
    kind: str
    title: str
    detail: str
    status: str
    created_at: str


_SCHEMA = """
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS todos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL,
    done INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    completed_at TEXT
);
CREATE TABLE IF NOT EXISTS reminders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL,
    due_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'notified', 'done')),
    created_at TEXT NOT NULL,
    notified_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_reminders_due
    ON reminders (status, due_at);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL CHECK (kind IN ('command', 'dictation', 'task', 'message')),
    title TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'ok' CHECK (status IN ('ok', 'failed', 'running')),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_created ON events (created_at DESC, id DESC);
"""


class StorageError(RuntimeError):
    pass


class Storage:
    def __init__(self, db_path: str | Path):
        self.path = Path(db_path)
        if str(self.path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._closed = False
        self._conn = sqlite3.connect(
            str(self.path), check_same_thread=False, isolation_level=None
        )
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._conn.execute("PRAGMA busy_timeout=5000")
        self._conn.executescript(_SCHEMA)
        self._conn.execute(
            "INSERT OR IGNORE INTO meta (key, value) VALUES ('schema_version', '1')"
        )

    # -- notes ---------------------------------------------------------
    def add_note(self, body: str, title: str = "") -> Note:
        text = (body or "").strip()
        if not text:
            raise StorageError("A note needs some text.")
        clean_title = (title or "").strip() or _title_from(text)
        timestamp = now_iso()
        with self._lock:
            cursor = self._conn.execute(
                "INSERT INTO notes (title, body, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (clean_title, text, timestamp, timestamp),
            )
            note_id = int(cursor.lastrowid)
            row = self._conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
        return _note(row)

    def update_note(self, note_id: int, body: str, title: str = "") -> Note:
        text = (body or "").strip()
        if not text:
            raise StorageError("A note needs some text.")
        clean_title = (title or "").strip() or _title_from(text)
        with self._lock:
            cursor = self._conn.execute(
                "UPDATE notes SET title = ?, body = ?, updated_at = ? WHERE id = ?",
                (clean_title, text, now_iso(), note_id),
            )
            if cursor.rowcount == 0:
                raise StorageError("That note no longer exists.")
            row = self._conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
        return _note(row)

    def get_note(self, note_id: int) -> Note | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
        return _note(row) if row else None

    def list_notes(self) -> list[Note]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM notes ORDER BY updated_at DESC, id DESC"
            ).fetchall()
        return [_note(row) for row in rows]

    def delete_note(self, note_id: int) -> bool:
        with self._lock:
            cursor = self._conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
        return cursor.rowcount > 0

    # -- todos ---------------------------------------------------------
    def add_todo(self, text: str) -> Todo:
        clean = (text or "").strip()
        if not clean:
            raise StorageError("A to-do needs some text.")
        with self._lock:
            cursor = self._conn.execute(
                "INSERT INTO todos (text, done, created_at) VALUES (?, 0, ?)",
                (clean, now_iso()),
            )
            row = self._conn.execute(
                "SELECT * FROM todos WHERE id = ?", (int(cursor.lastrowid),)
            ).fetchone()
        return _todo(row)

    def list_todos(self, include_done: bool = True) -> list[Todo]:
        with self._lock:
            if include_done:
                rows = self._conn.execute(
                    "SELECT * FROM todos ORDER BY done ASC, created_at DESC, id DESC"
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM todos WHERE done = 0 ORDER BY created_at DESC, id DESC"
                ).fetchall()
        return [_todo(row) for row in rows]

    def set_todo_done(self, todo_id: int, done: bool) -> Todo:
        with self._lock:
            cursor = self._conn.execute(
                "UPDATE todos SET done = ?, completed_at = ? WHERE id = ?",
                (1 if done else 0, now_iso() if done else None, todo_id),
            )
            if cursor.rowcount == 0:
                raise StorageError("That to-do no longer exists.")
            row = self._conn.execute("SELECT * FROM todos WHERE id = ?", (todo_id,)).fetchone()
        return _todo(row)

    def delete_todo(self, todo_id: int) -> bool:
        with self._lock:
            cursor = self._conn.execute("DELETE FROM todos WHERE id = ?", (todo_id,))
        return cursor.rowcount > 0

    # -- reminders -----------------------------------------------------
    def add_reminder(self, text: str, due_at: str) -> Reminder:
        clean = (text or "").strip()
        if not clean:
            raise StorageError("A reminder needs some text.")
        if not (due_at or "").strip():
            raise StorageError("A reminder needs a due time.")
        with self._lock:
            cursor = self._conn.execute(
                "INSERT INTO reminders (text, due_at, status, created_at) "
                "VALUES (?, ?, 'pending', ?)",
                (clean, due_at, now_iso()),
            )
            row = self._conn.execute(
                "SELECT * FROM reminders WHERE id = ?", (int(cursor.lastrowid),)
            ).fetchone()
        return _reminder(row)

    def list_reminders(self, include_done: bool = True) -> list[Reminder]:
        with self._lock:
            if include_done:
                rows = self._conn.execute(
                    "SELECT * FROM reminders "
                    "ORDER BY CASE status WHEN 'pending' THEN 0 WHEN 'notified' THEN 1 "
                    "ELSE 2 END, due_at ASC, id ASC"
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM reminders WHERE status != 'done' "
                    "ORDER BY CASE status WHEN 'pending' THEN 0 ELSE 1 END, "
                    "due_at ASC, id ASC"
                ).fetchall()
        return [_reminder(row) for row in rows]

    def due_reminders(self, at_iso: str | None = None) -> list[Reminder]:
        moment = at_iso or now_iso()
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM reminders "
                "WHERE status = 'pending' AND due_at <= ? "
                "ORDER BY due_at ASC, id ASC",
                (moment,),
            ).fetchall()
        return [_reminder(row) for row in rows]

    def mark_reminder_notified(self, reminder_id: int) -> Reminder:
        with self._lock:
            cursor = self._conn.execute(
                "UPDATE reminders SET status = 'notified', notified_at = ? "
                "WHERE id = ? AND status = 'pending'",
                (now_iso(), reminder_id),
            )
            if cursor.rowcount == 0:
                raise StorageError("That reminder was already handled or no longer exists.")
            row = self._conn.execute(
                "SELECT * FROM reminders WHERE id = ?", (reminder_id,)
            ).fetchone()
        return _reminder(row)

    def mark_reminder_done(self, reminder_id: int) -> Reminder:
        with self._lock:
            cursor = self._conn.execute(
                "UPDATE reminders SET status = 'done' WHERE id = ?",
                (reminder_id,),
            )
            if cursor.rowcount == 0:
                raise StorageError("That reminder no longer exists.")
            row = self._conn.execute(
                "SELECT * FROM reminders WHERE id = ?", (reminder_id,)
            ).fetchone()
        return _reminder(row)

    def delete_reminder(self, reminder_id: int) -> bool:
        with self._lock:
            cursor = self._conn.execute(
                "DELETE FROM reminders WHERE id = ?", (reminder_id,)
            )
        return cursor.rowcount > 0

    # -- history events ------------------------------------------------
    def add_event(
        self,
        kind: str,
        title: str,
        detail: str = "",
        status: str = "ok",
        created_at: str | None = None,
    ) -> Event:
        if kind not in ("command", "dictation", "task", "message"):
            raise StorageError("Unknown history event kind.")
        clean_title = (title or "").strip()
        if not clean_title:
            raise StorageError("A history event needs a title.")
        if status not in ("ok", "failed", "running"):
            raise StorageError("Unknown history event status.")
        with self._lock:
            cursor = self._conn.execute(
                "INSERT INTO events (kind, title, detail, status, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (kind, clean_title, detail, status, created_at or now_iso()),
            )
            row = self._conn.execute(
                "SELECT * FROM events WHERE id = ?", (int(cursor.lastrowid),)
            ).fetchone()
        return _event(row)

    def list_events(self, limit: int = 300) -> list[Event]:
        bounded = max(1, min(int(limit), 2_000))
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM events ORDER BY id DESC LIMIT ?", (bounded,)
            ).fetchall()
        return [_event(row) for row in rows]

    def clear_events(self) -> int:
        with self._lock:
            removed = int(
                self._conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
            )
            self._conn.execute("DELETE FROM events")
        return removed

    # -- data controls -------------------------------------------------
    def counts(self) -> dict[str, int]:
        with self._lock:
            result: dict[str, int] = {}
            for table, label in (
                ("notes", "notes"),
                ("todos", "todos"),
                ("reminders", "reminders"),
                ("events", "events"),
            ):
                result[label] = int(
                    self._conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                )
        return result

    def export_data(self, settings: dict[str, Any] | None = None) -> dict[str, Any]:
        return {
            "format": "localvoice-export",
            "schema_version": 1,
            "exported_at": now_iso(),
            "notes": [asdict(note) for note in self.list_notes()],
            "todos": [asdict(todo) for todo in self.list_todos()],
            "reminders": [asdict(reminder) for reminder in self.list_reminders()],
            "settings": settings or {},
        }

    def export_to_file(
        self, destination: str | Path, settings: dict[str, Any] | None = None
    ) -> Path:
        target = Path(destination)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(target.suffix + ".tmp")
        payload = json.dumps(
            self.export_data(settings), indent=2, ensure_ascii=False
        ) + "\n"
        temporary.write_text(payload, encoding="utf-8")
        os.replace(temporary, target)
        return target

    def clear_all(self) -> dict[str, int]:
        removed = self.counts()
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                for table in ("notes", "todos", "reminders", "events"):
                    self._conn.execute(f"DELETE FROM {table}")
                self._conn.execute("COMMIT")
            except sqlite3.Error:
                self._conn.execute("ROLLBACK")
                raise
            self._conn.execute("VACUUM")
        return removed

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._conn.close()

    def __enter__(self) -> "Storage":
        return self

    def __exit__(self, *_: Iterable[Any]) -> None:
        self.close()


def _note(row: sqlite3.Row) -> Note:
    return Note(
        id=int(row["id"]),
        title=str(row["title"]),
        body=str(row["body"]),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def _todo(row: sqlite3.Row) -> Todo:
    return Todo(
        id=int(row["id"]),
        text=str(row["text"]),
        done=bool(row["done"]),
        created_at=str(row["created_at"]),
        completed_at=row["completed_at"],
    )


def _reminder(row: sqlite3.Row) -> Reminder:
    return Reminder(
        id=int(row["id"]),
        text=str(row["text"]),
        due_at=str(row["due_at"]),
        status=str(row["status"]),
        created_at=str(row["created_at"]),
        notified_at=row["notified_at"],
    )


def _event(row: sqlite3.Row) -> Event:
    return Event(
        id=int(row["id"]),
        kind=str(row["kind"]),
        title=str(row["title"]),
        detail=str(row["detail"]),
        status=str(row["status"]),
        created_at=str(row["created_at"]),
    )


def _title_from(body: str) -> str:
    first_line = body.strip().splitlines()[0].strip()
    if len(first_line) <= 64:
        return first_line
    return first_line[:61].rstrip() + "..."
