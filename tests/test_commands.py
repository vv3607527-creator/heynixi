from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from localvoice.commands import (
    AssistantCore,
    IntentKind,
    format_duration,
    parse_command,
    parse_duration,
    parse_when,
)
from localvoice.config import AssistantConfig
from localvoice.storage import Storage


@pytest.fixture()
def config(tmp_path: Path) -> AssistantConfig:
    cfg = AssistantConfig()
    cfg.file_search.roots = [str(tmp_path)]
    return cfg


@pytest.fixture()
def core(tmp_path: Path, config: AssistantConfig):
    storage = Storage(tmp_path / "commands.sqlite3")
    fixed = datetime(2026, 10, 23, 12, 0, tzinfo=timezone.utc)
    yield AssistantCore(
        config, storage, platform="win32", clock=lambda: fixed
    )
    storage.close()


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("5 minutes", 300),
        ("5m", 300),
        ("1h 30m", 5400),
        ("90 seconds", 90),
        ("2 hours 5 mins 3 secs", 7503),
    ],
)
def test_parse_duration(value: str, expected: int) -> None:
    assert parse_duration(value) == expected


@pytest.mark.parametrize("value", ["", "five minutes", "0 minutes", "25 hours"])
def test_parse_duration_rejects(value: str) -> None:
    assert parse_duration(value) is None


def test_format_duration() -> None:
    assert format_duration(300) == "5 minutes"
    assert format_duration(3660) == "1 hour 1 minute"
    assert format_duration(30) == "30 seconds"


@pytest.mark.parametrize(
    ("text", "seconds"),
    [
        ("timer 5 minutes", 300),
        ("set a timer for 1h 30m", 5400),
        ("5 minute timer", 300),
    ],
)
def test_timer_parsing(text: str, seconds: int) -> None:
    intent = parse_command(text)
    assert intent.kind is IntentKind.TIMER
    assert intent.seconds == seconds


def test_note_and_todo_commands(core: AssistantCore) -> None:
    note_response = core.handle("note: call the dentist")
    assert note_response.ok is True
    assert note_response.kind is IntentKind.NOTE_ADD
    assert core.storage.list_notes()[0].body == "call the dentist"

    todo_response = core.handle("todo: buy stamps")
    assert todo_response.ok is True
    assert core.storage.list_todos()[0].text == "buy stamps"

    timer = core.handle("timer 10 minutes")
    assert timer.ok is True
    assert timer.payload["seconds"] == 600


def test_reminder_relative(core: AssistantCore) -> None:
    response = core.handle("remind me to stretch in 10 minutes")
    assert response.ok is True
    reminder = core.storage.list_reminders()[0]
    assert reminder.text == "stretch"
    assert reminder.due_at == "2026-10-23T12:10:00+00:00"


def test_reminder_absolute_local_time(core: AssistantCore) -> None:
    response = core.handle("remind me to call Sam at 2026-10-24 09:00")
    assert response.ok is True
    reminder = core.storage.list_reminders()[0]
    expected = datetime(2026, 10, 24, 9, 0).astimezone(timezone.utc)
    assert reminder.due_at == expected.isoformat(timespec="seconds")
    assert reminder.text == "call Sam"


def test_reminder_without_time_is_honest(core: AssistantCore) -> None:
    response = core.handle("remind me to stretch")
    assert response.ok is False
    assert "due time" in response.message
    assert core.storage.list_reminders() == []


def test_reminder_in_past_rejected(core: AssistantCore) -> None:
    response = core.handle("remind me to stretch at 2026-01-01 09:00")
    assert response.ok is False
    assert "past" in response.message


def test_parse_when_time_only_rolls_forward() -> None:
    now = datetime(2026, 10, 23, 20, 0).astimezone()
    parsed = parse_when("9:30 am", now)
    assert parsed is not None
    local = parsed.astimezone()
    assert local.hour == 9 and local.minute == 30
    assert local.date() > now.date()


def test_file_search_command(core: AssistantCore, tmp_path: Path) -> None:
    (tmp_path / "Invoice-October.pdf").write_text("x", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("x", encoding="utf-8")

    response = core.handle("find file invoice")
    assert response.ok is True
    assert response.kind is IntentKind.FILE_SEARCH
    assert len(response.payload["hits"]) == 1
    assert "Invoice-October.pdf" in response.payload["hits"][0]["path"]


def test_file_search_without_roots(tmp_path: Path) -> None:
    config = AssistantConfig()
    storage = Storage(tmp_path / "no-roots.sqlite3")
    core = AssistantCore(config, storage, platform="win32")
    try:
        response = core.handle("find file anything")
        assert response.ok is False
        assert "No search folders" in response.message
    finally:
        storage.close()


def test_open_app_requires_confirmation(core: AssistantCore) -> None:
    response = core.handle("open notepad")
    assert response.ok is True
    assert response.requires_confirmation is True
    assert response.proposal is not None
    assert response.proposal.action == "open_app"
    assert response.proposal.payload["app_id"] == "notepad"
    assert "notepad.exe" in response.proposal.detail


def test_unknown_app_is_rejected(core: AssistantCore) -> None:
    response = core.handle("open powershell")
    assert response.ok is False
    assert response.proposal is None
    assert "allow-list" in response.message


def test_screenshot_is_a_confirmed_proposal(core: AssistantCore) -> None:
    response = core.handle("take a screenshot")
    assert response.requires_confirmation is True
    assert response.proposal is not None
    assert response.proposal.action == "screenshot"


def test_teleprompter_and_draft_states(core: AssistantCore) -> None:
    tele = core.handle("teleprompter")
    assert tele.kind is IntentKind.TELEPROMPTER
    assert tele.requires_confirmation is False

    draft = core.handle("draft a short update")
    assert draft.ok is False
    assert "disabled" in draft.message


def test_help_and_unknown(core: AssistantCore) -> None:
    help_response = core.handle("help")
    assert "Local commands" in help_response.message
    assert help_response.payload["examples"]

    unknown = core.handle("please delete everything")
    assert unknown.ok is False
    assert "arbitrary shell" in unknown.message


def test_search_patterns() -> None:
    assert parse_command("search files for report").text == "report"
    assert parse_command("find invoice").text == "invoice"
    assert parse_command("find file invoice").text == "invoice"
    assert parse_command("find a file named invoice").text == "invoice"
    assert parse_command('find file "quarterly report"').text == "quarterly report"


def test_platform_filters_apps(core: AssistantCore) -> None:
    core.platform = "linux"
    response = core.handle("open notepad")
    assert response.ok is False
    assert "Available apps: none" in response.message
