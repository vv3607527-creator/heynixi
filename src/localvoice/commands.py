"""Deterministic command parsing and local command handling.

This module contains no Qt code and no shell execution, which keeps the command
logic testable. Destructive or system-level actions are returned as proposals
that require an explicit confirmation in the UI.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Callable

from localvoice.config import AppEntry, AssistantConfig
from localvoice.file_search import search_files
from localvoice.storage import Storage
from localvoice.timeutil import format_local, parse_iso, to_iso_utc, utc_now


class IntentKind(str, Enum):
    HELP = "help"
    TIMER = "timer"
    FILE_SEARCH = "file_search"
    OPEN_APP = "open_app"
    NOTE_ADD = "note_add"
    TODO_ADD = "todo_add"
    REMINDER_ADD = "reminder_add"
    DRAFT = "draft"
    SCREENSHOT = "screenshot"
    TELEPROMPTER = "teleprompter"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Intent:
    kind: IntentKind
    raw: str
    text: str = ""
    seconds: int | None = None
    due_at: str | None = None


@dataclass(frozen=True)
class Proposal:
    action: str
    title: str
    detail: str
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass
class Response:
    kind: IntentKind
    message: str
    ok: bool = True
    proposal: Proposal | None = None
    payload: dict[str, Any] = field(default_factory=dict)

    @property
    def requires_confirmation(self) -> bool:
        return self.proposal is not None


TIMER_RE = re.compile(
    r"^(?:set\s+(?:a\s+)?timer|start\s+(?:a\s+)?timer|timer|countdown)"
    r"(?:\s+for)?\s+(.+)$",
    re.IGNORECASE,
)
TIMER_SUFFIX_RE = re.compile(r"^(.+?)\s+timer$", re.IGNORECASE)
REMINDER_RE = re.compile(r"^remind\s+me\s+(?:to\s+)?(.+)$", re.IGNORECASE)
NOTE_RE = re.compile(r"^(?:add\s+)?note(?:\s*[:\-]\s*|\s+)(.+)$", re.IGNORECASE)
TODO_RE = re.compile(r"^(?:add\s+)?(?:todo|task)(?:\s*[:\-]\s*|\s+)(.+)$", re.IGNORECASE)
OPEN_RE = re.compile(r"^(?:open|launch|start)\s+(.+)$", re.IGNORECASE)
DRAFT_RE = re.compile(r"^(?:draft|compose|write)\s+(.+)$", re.IGNORECASE)
SCREENSHOT_RE = re.compile(
    r"^(?:(?:take|grab)\s+(?:a\s+)?)?(?:screenshot|screen\s?shot|capture\s+(?:the\s+)?screen)$",
    re.IGNORECASE,
)
TELEPROMPTER_RE = re.compile(r"^(?:(?:start|open|show)\s+)?(?:the\s+)?teleprompter$", re.IGNORECASE)
SEARCH_PATTERNS = (
    re.compile(
        r"^(?:find|locate)\s+(?:me\s+)?(?:a\s+)?files?\s+(?:named|called|for)\s+(.+)$",
        re.IGNORECASE,
    ),
    re.compile(r"^find\s+(?:me\s+)?(?:a\s+)?file\s+(.+)$", re.IGNORECASE),
    re.compile(
        r"^search\s+(?:for\s+)?files?\s+(?:named|called|for)?\s*(.+)$",
        re.IGNORECASE,
    ),
    re.compile(r"^search\s+for\s+(.+)$", re.IGNORECASE),
    re.compile(r"^(?:find|search)\s+(.+)$", re.IGNORECASE),
)
DURATION_TOKEN_RE = re.compile(
    r"(\d+)\s*(hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b", re.IGNORECASE
)
TIME_ONLY_RE = re.compile(r"^(\d{1,2})(?::(\d{2}))?\s*(am|pm)?$", re.IGNORECASE)


def parse_command(raw: str, *, now: datetime | None = None) -> Intent:
    text = " ".join((raw or "").strip().split())
    if not text:
        return Intent(IntentKind.UNKNOWN, raw=raw)
    lowered = text.casefold()

    if lowered in {"help", "commands", "what can you do", "what can you do?"}:
        return Intent(IntentKind.HELP, raw=raw)

    if SCREENSHOT_RE.match(text):
        return Intent(IntentKind.SCREENSHOT, raw=raw)

    if TELEPROMPTER_RE.match(text):
        return Intent(IntentKind.TELEPROMPTER, raw=raw)

    # Normalize spoken durations only for time-based requests.
    if re.match(r"(?i)^(?:remind me|(?:set |start )?(?:a )?timer|countdown)\b", text):
        names = dict(
            zip(
                "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split(),
                range(1, 21),
            )
        )
        names.update(thirty=30, forty=40, fifty=50, sixty=60)
        text = re.sub(
            r"(?i)\b(" + "|".join(names) + r")(?=\s+(?:hours?|minutes?|seconds?|am|pm|to)\b)",
            lambda m: str(names[m[1].casefold()]),
            text,
        )
    text = re.sub(r"(?i)^remind me (at|in) (.+?) to (.+)$", r"remind me to \3 \1 \2", text)
    text = re.sub(r"(?i)^add (.+) to (?:my |the )?(?:shopping |to-do )?list$", r"todo: \1", text)
    text = re.sub(r"(?i)^(?:take|make) a note(?: that| of)?[ :,]+", "note: ", text)
    reminder = REMINDER_RE.match(text)
    if reminder:
        return _parse_reminder(reminder.group(1), raw=raw, now=now or _local_now())

    timer = TIMER_RE.match(text)
    if timer:
        duration_text = timer.group(1)
        return Intent(
            IntentKind.TIMER,
            raw=raw,
            text=duration_text,
            seconds=parse_duration(duration_text),
        )
    timer_suffix = TIMER_SUFFIX_RE.match(text)
    if timer_suffix:
        duration_text = timer_suffix.group(1)
        return Intent(
            IntentKind.TIMER,
            raw=raw,
            text=duration_text,
            seconds=parse_duration(duration_text),
        )

    note = NOTE_RE.match(text)
    if note:
        return Intent(IntentKind.NOTE_ADD, raw=raw, text=note.group(1).strip())

    shopping = re.match(r"(?i)^(?:make|create) (?:a )?shopping list (?:with|of) (.+)$", text)
    if shopping:
        return Intent(IntentKind.TODO_ADD, raw=raw, text=shopping[1])
    todo = TODO_RE.match(text)
    if todo:
        return Intent(IntentKind.TODO_ADD, raw=raw, text=todo.group(1).strip())

    for pattern in SEARCH_PATTERNS:
        match = pattern.match(text)
        if match:
            query = match.group(1).strip().strip('"').strip("'")
            return Intent(IntentKind.FILE_SEARCH, raw=raw, text=query)

    open_match = OPEN_RE.match(text)
    if open_match:
        target = open_match.group(1).strip()
        if target.casefold().startswith("app "):
            target = target[4:].strip()
        return Intent(IntentKind.OPEN_APP, raw=raw, text=target)

    draft = DRAFT_RE.match(text)
    if draft:
        return Intent(IntentKind.DRAFT, raw=raw, text=draft.group(1).strip())

    return Intent(IntentKind.UNKNOWN, raw=raw)


def parse_duration(value: str, *, max_seconds: int = 24 * 3600) -> int | None:
    """Parse integer durations such as ``1h 30m`` or ``90 seconds``."""
    text = (value or "").strip()
    if not text:
        return None
    matches = list(DURATION_TOKEN_RE.finditer(text))
    if not matches:
        return None

    total = 0
    for match in matches:
        amount = int(match.group(1))
        unit = match.group(2).casefold()
        if unit.startswith("h"):
            total += amount * 3600
        elif unit.startswith("m"):
            total += amount * 60
        else:
            total += amount
    if total <= 0 or total > max_seconds:
        return None
    return total


def format_duration(seconds: int) -> str:
    seconds = max(0, int(seconds))
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    parts: list[str] = []
    if hours:
        parts.append(f"{hours} hour{'s' if hours != 1 else ''}")
    if minutes:
        parts.append(f"{minutes} minute{'s' if minutes != 1 else ''}")
    if secs and not hours:
        parts.append(f"{secs} second{'s' if secs != 1 else ''}")
    return " ".join(parts) or "0 seconds"


def format_size(size: int) -> str:
    value = float(max(0, size))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"


class AssistantCore:
    """Dispatch commands against local storage and an explicit app allow-list."""

    def __init__(
        self,
        config: AssistantConfig,
        storage: Storage,
        *,
        platform: str | None = None,
        clock: Callable[[], datetime] = utc_now,
        searcher: Callable[..., Any] = search_files,
    ):
        self.config = config
        self.storage = storage
        self.platform = platform or sys.platform
        self.clock = clock
        self.searcher = searcher

    def handle(self, raw: str) -> Response:
        intent = parse_command(raw, now=self.clock().astimezone())
        if intent.kind is IntentKind.UNKNOWN:
            return Response(
                intent.kind,
                'I did not recognize that command. Type "help" for the supported '
                "local commands. LocalVoice never runs arbitrary shell commands.",
                ok=False,
            )
        if intent.kind is IntentKind.HELP:
            return Response(intent.kind, _help_text(), payload={"examples": _examples()})
        if intent.kind is IntentKind.TIMER:
            if not intent.seconds:
                return Response(
                    intent.kind,
                    "Tell me the timer length in whole units, for example "
                    '"timer 5 minutes" or "timer 1h 30m".',
                    ok=False,
                )
            return Response(
                intent.kind,
                f"Timer started for {format_duration(intent.seconds)}. It runs while LocalVoice is open.",
                payload={"seconds": intent.seconds},
            )
        if intent.kind is IntentKind.NOTE_ADD:
            note = self.storage.add_note(intent.text)
            return Response(
                intent.kind,
                f"Saved note: {note.title}",
                payload={"note_id": note.id},
            )
        if intent.kind is IntentKind.TODO_ADD:
            if re.match(r"(?i)^(?:make|create) (?:a )?shopping list ", raw.strip()):
                values = [
                    v.strip() for v in re.split(r",|\s+and\s+", intent.text, flags=re.I) if v.strip()
                ]
                todos = [self.storage.add_todo(value) for value in values]
                return Response(
                    intent.kind,
                    f"Added {len(todos)} items to your list.",
                    payload={"todo_ids": [todo.id for todo in todos]},
                )
            todo = self.storage.add_todo(intent.text)
            return Response(intent.kind, f"Added to-do: {todo.text}", payload={"todo_id": todo.id})
        if intent.kind is IntentKind.REMINDER_ADD:
            return self._handle_reminder(intent)
        if intent.kind is IntentKind.FILE_SEARCH:
            return self._handle_search(intent)
        if intent.kind is IntentKind.OPEN_APP:
            return self._handle_open_app(intent)
        if intent.kind is IntentKind.SCREENSHOT:
            return Response(
                intent.kind,
                "Screen capture requires a confirmation step.",
                proposal=Proposal(
                    action="screenshot",
                    title="Capture the primary screen?",
                    detail=(
                        "LocalVoice will capture the primary screen once and save the "
                        "PNG in its local data folder. Nothing is uploaded."
                    ),
                ),
            )
        if intent.kind is IntentKind.TELEPROMPTER:
            return Response(
                intent.kind,
                "Opening the local teleprompter. It only displays text you provide.",
                payload={"source": "command"},
            )
        if intent.kind is IntentKind.DRAFT:
            if self.config.llm.backend == "disabled":
                return Response(
                    intent.kind,
                    "Local AI drafting is disabled. Choose installed models in Setup "
                    "or a loopback server under Local AI.",
                    ok=False,
                )
            if (
                self.config.llm.backend != "installed" and not self.config.llm.endpoint
            ) or not self.config.llm.model:
                return Response(
                    intent.kind,
                    "Local AI drafting is enabled but incomplete. Set both the local "
                    "endpoint and model name in Settings.",
                    ok=False,
                )
            return Response(
                intent.kind,
                "Draft prompt ready. Review it before sending it to your local model.",
                payload={"prompt": intent.text},
            )

        return Response(intent.kind, "Unsupported command.", ok=False)

    def _handle_reminder(self, intent: Intent) -> Response:
        if intent.due_at is None:
            return Response(
                intent.kind,
                'I need a due time. Try "remind me to stretch in 10 minutes" or '
                '"remind me to call Sam at 2026-10-24 09:00".',
                ok=False,
                payload={"text": intent.text},
            )
        due = parse_iso(intent.due_at)
        if due <= self.clock().astimezone(timezone.utc):
            return Response(
                intent.kind,
                "That reminder time is in the past. Choose a future time.",
                ok=False,
                payload={"text": intent.text},
            )
        reminder = self.storage.add_reminder(intent.text, to_iso_utc(due))
        return Response(
            intent.kind,
            f"Reminder set for {format_local(reminder.due_at)}: {reminder.text}. "
            "Reminders alert while LocalVoice is running.",
            payload={"reminder_id": reminder.id, "due_at": reminder.due_at},
        )

    def _handle_search(self, intent: Intent) -> Response:
        settings = self.config.file_search
        result = self.searcher(
            settings.roots,
            intent.text,
            max_results=settings.max_results,
            max_depth=settings.max_depth,
        )
        if not result.hits:
            details = "; ".join(result.errors)
            message = f'No files matching "{intent.text}" were found in the configured folders.'
            if details:
                message += f" {details}"
            return Response(
                intent.kind,
                message,
                ok=False,
                payload={
                    "hits": [],
                    "errors": result.errors,
                    "truncated": result.truncated,
                },
            )

        lines = [
            f'Found {len(result.hits)} file(s) for "{intent.text}" '
            f"within {len(result.roots)} configured folder(s):"
        ]
        for hit in result.hits:
            lines.append(f"- {hit.path}  ({format_size(hit.size)})")
        if result.truncated:
            lines.append("Results were limited; refine the search to see more.")
        if result.errors:
            lines.append("Some folders could not be read: " + "; ".join(result.errors))
        return Response(
            intent.kind,
            "\n".join(lines),
            payload={
                "hits": [hit.__dict__ for hit in result.hits],
                "errors": result.errors,
                "truncated": result.truncated,
            },
        )

    def _handle_open_app(self, intent: Intent) -> Response:
        apps = [app for app in self.config.apps if _app_supported(app, self.platform)]
        enabled = [app for app in apps if app.enabled]
        target = intent.text.casefold().strip()
        target = target[4:].strip() if target.startswith("the ") else target
        match = next(
            (app for app in enabled if app.id.casefold() == target or app.label.casefold() == target),
            None,
        )
        if match is None:
            available = ", ".join(app.label for app in enabled) or "none"
            return Response(
                intent.kind,
                f'"{intent.text}" is not in the app allow-list. Available apps: '
                f"{available}. Add apps explicitly in the configuration file.",
                ok=False,
            )
        return Response(
            intent.kind,
            f"Confirmation required before opening {match.label}.",
            proposal=Proposal(
                action="open_app",
                title=f"Open {match.label}?",
                detail=(
                    f"LocalVoice will launch the allow-listed executable "
                    f'"{match.executable}". No shell is used, and no other app or '
                    "command can be launched from this action."
                ),
                payload={"app_id": match.id},
            ),
        )


def _parse_reminder(body: str, *, raw: str, now: datetime) -> Intent:
    text = body.strip()
    due: datetime | None = None

    at_match = re.search(r"\s+(?:at|on)\s+(.+)$", text, re.IGNORECASE)
    if at_match:
        parsed = parse_when(at_match.group(1), now)
        if parsed is not None:
            due = parsed
            text = text[: at_match.start()].strip()

    if due is None:
        in_match = re.search(r"\s+in\s+(.+)$", text, re.IGNORECASE)
        if in_match:
            seconds = parse_duration(in_match.group(1), max_seconds=365 * 24 * 3600)
            if seconds:
                due = now + timedelta(seconds=seconds)
                text = text[: in_match.start()].strip()

    return Intent(
        IntentKind.REMINDER_ADD,
        raw=raw,
        text=text or body.strip(),
        due_at=to_iso_utc(due) if due else None,
    )


def parse_when(value: str, now: datetime) -> datetime | None:
    """Parse a reminder time as local time. Returns an aware datetime."""
    clean = " ".join((value or "").strip().split())
    if not clean:
        return None
    local_now = now.astimezone()

    try:
        parsed = datetime.fromisoformat(clean)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=local_now.tzinfo)
        return parsed.astimezone(timezone.utc)
    except ValueError:
        pass

    time_match = TIME_ONLY_RE.match(clean)
    if time_match:
        hour = int(time_match.group(1))
        minute = int(time_match.group(2) or 0)
        meridiem = (time_match.group(3) or "").casefold()
        if minute > 59:
            return None
        if meridiem:
            if hour < 1 or hour > 12:
                return None
            if meridiem == "am":
                hour = 0 if hour == 12 else hour
            else:
                hour = 12 if hour == 12 else hour + 12
        if hour > 23:
            return None
        candidate = local_now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if candidate <= local_now:
            candidate += timedelta(days=1)
        return candidate.astimezone(timezone.utc)

    return None


def _local_now() -> datetime:
    return datetime.now().astimezone()


def _app_supported(app: AppEntry, platform: str) -> bool:
    platforms = {item.casefold() for item in app.platforms}
    return "all" in platforms or platform.casefold() in platforms


def _help_text() -> str:
    return (
        "Local commands:\n"
        "- timer 5 minutes / timer 1h 30m\n"
        "- start a focus timer / start a stopwatch / pause timer\n"
        "- show widgets / show menu / show my list\n"
        "- add milk to my list / take a note buy stamps\n"
        "- search the web for sunsets / open example.com\n"
        "- set volume to 30 / next song / show shelf\n"
        "- find file invoice / search files for report\n"
        "- open notepad (asks for confirmation)\n"
        "- note: text / todo: text\n"
        "- remind me to stretch in 10 minutes\n"
        "- remind me to call Sam at 2026-10-24 09:00\n"
        "- draft a short status update (requires a configured local model)\n"
        "- screenshot / teleprompter (explicit actions)\n"
        "File search is limited to folders you approve in Settings. Apps come "
        "from a fixed allow-list. Anything else stays unsupported."
    )


def _examples() -> list[str]:
    return [
        "timer 10 minutes",
        "find file invoice",
        "todo: send the draft",
        "remind me to stretch in 20 minutes",
        "open notepad",
        "screenshot",
    ]
