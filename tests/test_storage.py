from __future__ import annotations

import json
from pathlib import Path

import pytest

from localvoice.storage import Storage, StorageError


@pytest.fixture()
def storage(tmp_path: Path) -> Storage:
    db = Storage(tmp_path / "test.sqlite3")
    yield db
    db.close()


def test_note_crud_and_title_fallback(storage: Storage) -> None:
    note = storage.add_note("Buy milk\nAnd bread")
    assert note.title == "Buy milk"
    assert note.body == "Buy milk\nAnd bread"
    assert note.id > 0

    updated = storage.update_note(note.id, "Buy oat milk", "Groceries")
    assert updated.title == "Groceries"
    assert updated.body == "Buy oat milk"

    assert [item.id for item in storage.list_notes()] == [note.id]
    assert storage.delete_note(note.id) is True
    assert storage.list_notes() == []
    assert storage.delete_note(note.id) is False


def test_note_requires_text(storage: Storage) -> None:
    with pytest.raises(StorageError):
        storage.add_note("   ")
    with pytest.raises(StorageError):
        storage.update_note(999, "text")


def test_notes_are_persisted(tmp_path: Path) -> None:
    db_path = tmp_path / "persist.sqlite3"
    first = Storage(db_path)
    note = first.add_note("Survives restart", "Persistent")
    first.close()

    second = Storage(db_path)
    try:
        loaded = second.get_note(note.id)
        assert loaded is not None
        assert loaded.body == "Survives restart"
    finally:
        second.close()


def test_todos_toggle_and_order(storage: Storage) -> None:
    first = storage.add_todo("First")
    second = storage.add_todo("Second")
    assert first.done is False
    assert [todo.id for todo in storage.list_todos()] == [second.id, first.id]

    completed = storage.set_todo_done(first.id, True)
    assert completed.done is True
    assert completed.completed_at is not None
    assert [todo.id for todo in storage.list_todos(include_done=False)] == [second.id]

    reopened = storage.set_todo_done(first.id, False)
    assert reopened.completed_at is None
    assert storage.delete_todo(second.id) is True
    assert [todo.id for todo in storage.list_todos()] == [first.id]


def test_reminders_due_and_status_transitions(storage: Storage) -> None:
    due = storage.add_reminder("Stretch", "2026-10-23T12:00:00+00:00")
    later = storage.add_reminder("Later", "2026-10-23T13:00:00+00:00")

    assert [item.id for item in storage.due_reminders("2026-10-23T11:59:00+00:00")] == []
    assert [item.id for item in storage.due_reminders("2026-10-23T12:30:00+00:00")] == [
        due.id
    ]
    assert [item.id for item in storage.list_reminders()] == [due.id, later.id]

    notified = storage.mark_reminder_notified(due.id)
    assert notified.status == "notified"
    assert notified.notified_at is not None
    assert storage.due_reminders("2026-10-23T12:30:00+00:00") == []

    done = storage.mark_reminder_done(due.id)
    assert done.status == "done"
    assert [item.id for item in storage.list_reminders(include_done=False)] == [later.id]

    with pytest.raises(StorageError):
        storage.mark_reminder_notified(due.id)


def test_export_and_clear(storage: Storage, tmp_path: Path) -> None:
    storage.add_note("Export me", "Note")
    storage.add_todo("Task")
    storage.add_reminder("Reminder", "2026-10-24T09:00:00+00:00")

    data = storage.export_data(settings={"theme": "dark"})
    assert data["format"] == "localvoice-export"
    assert data["settings"] == {"theme": "dark"}
    assert len(data["notes"]) == 1
    assert len(data["todos"]) == 1
    assert len(data["reminders"]) == 1

    target = tmp_path / "export.json"
    written = storage.export_to_file(target, settings={"theme": "dark"})
    assert written == target
    loaded = json.loads(target.read_text(encoding="utf-8"))
    assert loaded["notes"][0]["body"] == "Export me"

    removed = storage.clear_all()
    assert removed == {"notes": 1, "todos": 1, "reminders": 1, "events": 0}
    assert storage.counts() == {
        "notes": 0, "todos": 0, "reminders": 0, "events": 0,
    }
    assert storage.list_notes() == []
    assert storage.list_todos() == []
    assert storage.list_reminders() == []


def test_close_is_idempotent(tmp_path: Path) -> None:
    db = Storage(tmp_path / "close.sqlite3")
    db.close()
    db.close()
