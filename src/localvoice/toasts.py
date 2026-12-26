"""Underlying-message evidence from the Windows toast-notification database.

When WhatsApp, Slack or Teams shows an unread badge, the window title only
carries ``(N)`` — the message text itself lives in the Windows toast history
database:

``%LOCALAPPDATA%\\Microsoft\\Windows\\Notifications\\wpndatabase.db``

That database is held by the notification service, so the file is copied to a
temporary directory (together with ``-wal`` / ``-shm``) and read from there —
no new dependencies, everything stays local. Per watched app the newest toast
within ``max_age_s`` wins, yielding a :data:`ToastInfo` with the channel/chat
title, the sender and the message body. Missing or unreadable databases
degrade gracefully to ``{}``; the title-snippet fallback in the pill keeps
working.
"""

from __future__ import annotations

import os
import re
import shutil
import sqlite3
import tempfile
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

# FILETIME: 100-ns ticks since 1601-01-01 (Windows notification ArrivalTime).
FILETIME_TICKS = 10_000_000
FILETIME_EPOCH_OFFSET = 11_644_473_600

# Messaging apps Nixi already knows, mapped by substring of the toast
# handler's ``PrimaryId`` (an AUMID). Casefolded containment, checked in
# insertion order so more specific tokens win.
_AUMID_HINTS: tuple[tuple[str, str, str], ...] = (
    ("whatsapp", "whatsapp", "WhatsApp"),
    ("slack", "slack", "Slack"),
    ("msteams", "teams", "Microsoft Teams"),
    ("telegram", "telegram", "Telegram"),
    ("discord", "discord", "Discord"),
    ("outlook", "outlook", "Outlook"),
    ("gmail", "gmail", "Gmail"),
    ("messenger", "messenger", "Messenger"),
)

#: Canonical app key -> display label (inverse view of ``_AUMID_HINTS``).
_CANONICAL_LABELS: dict[str, str] = {
    app_key: label for _hint, app_key, label in _AUMID_HINTS
}

# Invisible Unicode in toast payloads: LRM/RLM, bidi isolates and controls,
# plus narrow/no-break spaces that show up inside sender names.
_BIDI_MARKS_RE = re.compile(
    "[\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069]"
)


@dataclass(frozen=True)
class ToastInfo:
    """The newest captured message from one watched app."""

    app: str
    app_label: str
    at: float | None = None
    channel: str = ""
    sender: str = ""
    body: str = ""


def filetime_to_unix(value: object) -> float | None:
    """Convert a Windows FILETIME stamp to Unix seconds (``None`` if absent)."""
    try:
        stamp = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if stamp <= 0:
        return None
    return stamp / FILETIME_TICKS - FILETIME_EPOCH_OFFSET


def clean_toast_text(raw: object) -> str:
    """Strip noise from one toast XML ``<text>`` element.

    Removes invisible bidi marks, turns narrow/no-break spaces into normal
    spaces and trims. Newlines are preserved (they separate sender/body).
    """
    text = raw if isinstance(raw, str) else "" if raw is None else str(raw)
    text = _BIDI_MARKS_RE.sub("", text)
    text = text.replace("\u202f", " ").replace("\u00a0", " ")
    return text.strip()


def parse_toast_texts(payload: object) -> list[str]:
    """Return the cleaned ``<text>`` elements of a toast XML payload.

    Payloads arrive as ``str`` or ``bytes`` depending on the column shape;
    anything unparsable yields ``[]`` and callers fall back to the title.
    """
    if isinstance(payload, bytes):
        text = payload.decode("utf-8", errors="replace")
    else:
        text = str(payload or "")
    if not text.strip():
        return []
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return []
    return [clean_toast_text(el.text) for el in root.iter("text")]


def split_message(text: str) -> tuple[str, str]:
    """Split one toast message line into ``(sender, body)``.

    Observed payloads are ``"~ Vaibhav Sisinty : message"``,
    ``"Sender\\nmessage"`` or a plain ``"message"``. Returns ``("", text)``
    when nothing confident is found — the caller then shows the text as is.
    """
    text = text.strip()
    if not text:
        return "", ""
    if "\n" in text:
        head, rest = text.split("\n", 1)
        head = head.strip()
        rest = rest.strip()
        if head and rest:
            return head.lstrip("~ ").rstrip(":").strip(), rest
        return "", rest
    match = re.match(r"^(.{1,80}?):\s+(.+)$", text, re.S)
    if match:
        sender = match.group(1).lstrip("~ ").rstrip()[:64].strip()
        if sender:
            return sender, match.group(2).strip()
    return "", text


def match_toast_app(primary_id: object, tokens: Sequence[str]) -> str | None:
    """Map a handler ``PrimaryId`` (AUMID) to a messaging app key.

    Known apps map to their canonical key (``whatsapp``, ``slack``…). A
    custom watch name matches literally by casefolded containment, keyed as
    ``custom:<name>`` to line up with :mod:`localvoice.messaging` pins.
    """
    folded = str(primary_id or "").casefold()
    if not folded:
        return None
    for name in (item.strip() for item in tokens):
        folded_name = name.casefold()
        if not folded_name:
            continue
        for hint, app_key, _label in _AUMID_HINTS:
            if folded_name == app_key and hint in folded:
                return app_key
        if folded_name in folded:
            return f"custom:{folded_name}"
    return None


def _label_for(app: str, tokens: Sequence[str]) -> str:
    """Display label: canonical messaging name or the custom watch token."""
    label = _CANONICAL_LABELS.get(app)
    if label is not None:
        return label
    custom = app.removeprefix("custom:")
    for name in tokens:
        if name.strip().casefold() == custom:
            return name.strip()
    return custom


def recent_toasts_dir() -> Path:
    """Path of the live toast database (may not exist)."""
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData/Local")
    return Path(base) / "Microsoft/Windows/Notifications/wpndatabase.db"


def read_recent_toasts(
    tokens: Sequence[str],
    *,
    max_age_s: float = 24 * 3600,
    now: float | None = None,
    db_path: str | None = None,
) -> dict[str, ToastInfo]:
    """Read the newest toast per watched app from the notification database.

    The live database is locked by the notification service, so it is copied
    (with ``-wal``/``-shm`` sidecars) into a temporary directory and read
    there; the copies are removed afterwards. Errors return ``{}``.
    """
    if not tokens:
        return {}
    src = Path(db_path) if db_path else recent_toasts_dir()
    if not src.exists():
        return {}

    now = time.time() if now is None else now
    workdir = tempfile.mkdtemp(prefix="nixi-wpn-")
    try:
        for suffix in ("", "-wal", "-shm"):
            side = Path(str(src) + suffix)
            if side.exists():
                shutil.copy2(side, Path(workdir) / side.name)
        return _read_copied(Path(workdir) / src.name, tokens, max_age_s=max_age_s, now=now)
    except (OSError, sqlite3.Error, ValueError, TypeError):
        return {}
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def _read_copied(
    copy: Path,
    tokens: Sequence[str],
    *,
    max_age_s: float,
    now: float,
) -> dict[str, ToastInfo]:
    db = sqlite3.connect(str(copy))
    db.row_factory = sqlite3.Row
    try:
        handlers: dict[str, str] = {}
        try:
            for row in db.execute(
                "select RecordId, PrimaryId from NotificationHandler"
            ):
                handlers[str(row["RecordId"])] = str(row["PrimaryId"] or "")
        except sqlite3.Error:
            pass
        rows = db.execute(
            "select HandlerId, Payload, ArrivalTime from Notification "
            "where Type = 'toast' order by ArrivalTime desc"
        ).fetchall()
    finally:
        db.close()

    best: dict[str, ToastInfo] = {}
    for row in rows:
        primary = handlers.get(str(row["HandlerId"]), "")
        app = match_toast_app(primary, tokens)
        if app is None or app in best:
            continue
        stamp = filetime_to_unix(row["ArrivalTime"])
        if stamp is not None and now - stamp > max_age_s:
            continue
        texts = parse_toast_texts(row["Payload"])
        if not texts:
            continue
        if len(texts) < 2:
            channel, sender, body = texts[0], "", ""
        else:
            channel = texts[0]
            sender, body = split_message(texts[1])
        best[app] = ToastInfo(
            app=app,
            app_label=_label_for(app, tokens),
            at=stamp,
            channel=channel,
            sender=sender,
            body=body,
        )
    return best


__all__ = [
    "ToastInfo",
    "filetime_to_unix",
    "clean_toast_text",
    "parse_toast_texts",
    "split_message",
    "match_toast_app",
    "recent_toasts_dir",
    "read_recent_toasts",
]
