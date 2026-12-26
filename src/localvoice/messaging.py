"""Live unread-message awareness for desktop messaging apps.

Windows apps such as WhatsApp and Slack expose unread counts in their window
title, for example ``(3) WhatsApp``. Nixi polls visible top-level windows and
turns those titles into :class:`MessagePin` cards. Every Win32 call is
wrapped; non-Windows systems and headless sessions just get no pins.

The pure parsing lives in :func:`parse_window_title` and is fully tested.
"""

from __future__ import annotations

import re
import sys
import time
from dataclasses import dataclass, replace
from typing import Sequence

UNREAD_RE = re.compile(r"\(\s*(\d{1,3})\s*\)")

# Key -> (display label(s) that may appear inside terminals, canonical label).
# Matching is word-boundary aware, and list order puts longer official names
# first so "Microsoft Teams" wins before a generic "Teams" inside a title.
KNOWN_MESSAGING_APPS: dict[str, tuple[tuple[str, ...], str]] = {
    "whatsapp": (("WhatsApp",), "WhatsApp"),
    "slack": (("Slack",), "Slack"),
    "teams": (("Microsoft Teams", "MSTeams"), "Microsoft Teams"),
    "telegram": (("Telegram",), "Telegram"),
    "discord": (("Discord",), "Discord"),
    "outlook": (("Outlook",), "Outlook"),
    "gmail": (("Gmail",), "Gmail"),
    "messenger": (("Messenger",), "Messenger"),
}


@dataclass(frozen=True)
class MessagePin:
    app: str
    app_label: str
    unread: int
    title: str
    hwnd: int = 0
    # Underlying-message evidence, filled from the Windows toast history:
    # ``channel`` is the chat/group title, ``sender`` the author, ``text``
    # the message body and ``at`` the Unix timestamp (``None`` if unknown).
    channel: str = ""
    sender: str = ""
    text: str = ""
    at: float | None = None


def parse_window_title(
    title: str,
    *,
    watch: Sequence[str] | None = None,
) -> MessagePin | None:
    """Reduce a top-level window title to a message pin, when unread.

    A pin requires a match against a watched messaging app *and* an explicit
    ``(N)`` unread marker in the title. Titles without an unread marker are
    deliberately ignored to avoid false positives (dictionaries, browsers…).
    """
    clean = " ".join((title or "").split()).strip()
    if len(clean) < 2:
        return None

    watch_names = [item.strip() for item in (watch or []) if item.strip()]
    patterns: list[tuple[str, str, re.Pattern[str]]] = []
    for name in watch_names:
        folded = name.casefold()
        matched = False
        for app_key, (labels, canonical) in KNOWN_MESSAGING_APPS.items():
            if folded in [label.casefold() for label in labels] or folded == app_key:
                pattern_names = labels
                if not _seen(patterns, app_key):
                    patterns.append(
                        (app_key, canonical, _app_pattern(pattern_names))
                    )
                matched = True
                break
        if not matched:
            # A custom name from Settings: match it literally.
            if not _seen(patterns, f"custom:{folded}"):
                patterns.append(
                    (
                        f"custom:{folded}",
                        name,
                        re.compile(
                            r"(?<![A-Za-z])"
                            + re.escape(name)
                            + r"(?![A-Za-z])",
                            re.IGNORECASE,
                        ),
                    )
                )

    for app_key, app_label, pattern in patterns:
        if pattern.search(clean) is None:
            continue
        unread_match = UNREAD_RE.search(clean)
        if unread_match is None:
            return None
        unread = int(unread_match.group(1))
        if unread < 1:
            return None
        return MessagePin(
            app=app_key,
            app_label=app_label,
            unread=unread,
            title=clean,
        )
    return None


def _seen(
    patterns: list[tuple[str, str, "re.Pattern[str]"]], app_key: str
) -> bool:
    return any(item[0] == app_key for item in patterns)


def _app_pattern(labels: tuple[str, ...]) -> "re.Pattern[str]":
    ordered = sorted(labels, key=len, reverse=True)
    joined = "|".join(re.escape(label) for label in ordered)
    return re.compile(r"(?<![A-Za-z])" + joined + r"(?![A-Za-z])", re.IGNORECASE)


class WindowTitleScanner:  # pragma: no cover - real desktop only
    """Enumerates visible top-level window titles using ctypes.

    When unread pins are found, the Windows toast history is consulted (with
    a :mod:`localvoice.toasts.read_recent_toasts` cache refreshed at most
    every ``toast_refresh_s``) so pins carry the underlying message text.
    """

    def __init__(
        self,
        watch: Sequence[str],
        *,
        use_toasts: bool = True,
        toast_refresh_s: float = 15.0,
    ):
        self.watch = [item for item in watch if item.strip()]
        self.use_toasts = use_toasts
        self.toast_refresh_s = toast_refresh_s
        self._toasts: dict[str, object] = {}
        self._toasts_monotonic = 0.0
        self._toasts_dirty = True

    def scan(self) -> list[MessagePin]:
        if sys.platform != "win32":
            return []
        titles = _visible_window_titles()
        if not titles:
            return []

        pins: list[MessagePin] = []
        seen: set[tuple[str, str]] = set()
        for hwnd, title in titles:
            pin = parse_window_title(title, watch=self.watch)
            if pin is None:
                continue
            key = (pin.app, pin.title)
            if key in seen:
                continue
            seen.add(key)
            pins.append(
                MessagePin(
                    app=pin.app,
                    app_label=pin.app_label,
                    unread=pin.unread,
                    title=pin.title,
                    hwnd=hwnd,
                )
            )
        if not pins:
            return []
        if self.use_toasts:
            self._refresh_toasts()
            pins = apply_toasts(pins, self._toasts)  # type: ignore[arg-type]
        return pins

    def _refresh_toasts(self) -> None:
        monotonic = time.monotonic()
        if (
            not self._toasts_dirty
            and monotonic - self._toasts_monotonic < self.toast_refresh_s
        ):
            return
        from localvoice.toasts import read_recent_toasts

        try:
            self._toasts = read_recent_toasts(self.watch)
        except Exception:
            self._toasts = {}
        self._toasts_monotonic = monotonic
        self._toasts_dirty = False


def apply_toasts(
    pins: Sequence[MessagePin],
    toasts: dict[str, "object"],
) -> list[MessagePin]:
    """Merge :class:`localvoice.toasts.ToastInfo` evidence into fresh pins.

    Toast entries are keyed by app key exactly as pins are; unmatched pins
    pass through unchanged so the title snippet fallback still renders.
    """
    enriched: list[MessagePin] = []
    for pin in pins:
        info = toasts.get(pin.app)
        if info is None or not getattr(info, "body", ""):
            enriched.append(pin)
            continue
        enriched.append(
            replace(
                pin,
                channel=getattr(info, "channel", "") or pin.channel,
                sender=getattr(info, "sender", ""),
                text=getattr(info, "body", ""),
                at=getattr(info, "at", None),
            )
        )
    return enriched


def _visible_window_titles() -> list[tuple[int, str]]:
    try:
        import ctypes

        user32 = ctypes.windll.user32
        titles: list[tuple[int, str]] = []
        enum_proc = ctypes.WINFUNCTYPE(
            ctypes.c_ssize_t, ctypes.c_ssize_t, ctypes.c_ssize_t
        )

        @enum_proc
        def callback(hwnd: int, _lparam: int) -> bool:
            if user32.IsWindowVisible(hwnd):
                length = user32.GetWindowTextLengthW(hwnd)
                if length > 0:
                    buff = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, buff, length + 1)
                    value = buff.value or ""
                    if value.strip():
                        titles.append((int(hwnd), value))
            return True

        user32.EnumWindows(callback, 0)
        return titles
    except Exception:
        return []


__all__ = ["MessagePin", "KNOWN_MESSAGING_APPS", "parse_window_title", "WindowTitleScanner"]
