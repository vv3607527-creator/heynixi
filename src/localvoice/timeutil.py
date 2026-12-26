"""Time helpers.

All persisted timestamps are timezone-aware UTC ISO-8601 strings. User input
and display use the machine's local timezone.
"""

from __future__ import annotations

from datetime import datetime, timezone


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def to_iso_utc(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.astimezone()
    return value.astimezone(timezone.utc).isoformat(timespec="seconds")


def now_iso() -> str:
    return to_iso_utc(utc_now())


def parse_iso(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def format_local(value: str, *, date_only: bool = False) -> str:
    try:
        parsed = parse_iso(value).astimezone()
    except (TypeError, ValueError):
        return value
    if date_only:
        return parsed.strftime("%Y-%m-%d")
    return parsed.strftime("%Y-%m-%d %H:%M")


def local_timezone_label() -> str:
    return datetime.now().astimezone().tzname() or "local time"
