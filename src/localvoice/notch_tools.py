"""Local helpers for the notch. No timers, keyboard hooks or network on import."""

from __future__ import annotations

import ctypes
import math
import re
import sys
import time
from dataclasses import dataclass
from urllib.parse import quote_plus


def clean_dictation(text: str, dictionary: str = "") -> str:
    """Format explicit spoken punctuation, lists and single-word corrections."""
    text = re.sub(r"(?i)(?<!\w)(?:uh+|um+|erm+|hmm+)\b[ ,]*", "", text).strip()
    text = re.sub(r"(?i)\b[\w'-]+[, ]+actually[, ]+(?:make that[, ]+)?(?=\w)", "", text)
    for line in dictionary.splitlines():
        heard, _, spelling = line.partition("=")
        heard, spelling = heard.strip(), spelling.strip() or heard.strip()
        if heard:
            text = re.sub(r"(?i)(?<!\w)" + re.escape(heard) + r"(?!\w)", lambda _: spelling, text)
    punctuation = {
        "new paragraph": "\n\n",
        "new line": "\n",
        "question mark": "?",
        "exclamation mark": "!",
        "full stop": ".",
        "period": ".",
        "comma": ",",
        "colon": ":",
        "semicolon": ";",
        "bullet point": "\n• ",
    }
    for key, token in punctuation.items():
        text = re.sub(
            r"(?i)[ \t]*\b" + key + r"\b[, ]*",
            token + (" " if len(token) == 1 and token != "\n" else ""),
            text,
        )
    numbers = ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]
    if re.search(r"(?i)\bstep (?:two|2)\b", text):
        for index, name in enumerate(numbers, 1):
            text = re.sub(rf"(?i)[ ,]*\bstep (?:{name}|{index})\b[, ]*", f"\n{index}. ", text)
    text = re.sub(r"[ \t]+([.,!?])", r"\1", text)
    text = re.sub(r"([.!?])\1+", r"\1", text)
    return re.sub(r"[ \t]+", " ", text).strip()


def web_action(text: str) -> str | None:
    """Resolve only named sites or an explicitly requested search."""
    sites = {
        "youtube": "https://www.youtube.com/",
        "gmail": "https://mail.google.com/",
        "google": "https://www.google.com/",
        "spotify": "https://open.spotify.com/",
        "a new google doc": "https://docs.new/",
        "a new google sheet": "https://sheets.new/",
        "a new google slides": "https://slides.new/",
        "github": "https://github.com/",
        "google docs": "https://docs.google.com/",
    }
    if text.lower().startswith("open "):
        target = text[5:].lower()
        if target in sites:
            return sites[target]
        if re.fullmatch(r"(?:[a-z0-9][a-z0-9-]*\.)+[a-z]{2,24}", target):
            return "https://" + target + "/"
    query = re.fullmatch(r"search (?:the )?(web|google|youtube) for (.+)", text, re.I)
    if query:
        prefix = (
            "https://www.youtube.com/results?search_query="
            if query[1].lower() == "youtube"
            else "https://www.google.com/search?q="
        )
        return prefix + quote_plus(query[2])
    return None


def format_clock(seconds: float) -> str:
    h, remainder = divmod(int(max(0, seconds)), 3600)
    m, s = divmod(remainder, 60)
    return (f"{h}:" if h else "") + f"{m:02d}:{s:02d}"


@dataclass
class Session:
    kind: str
    seconds: int
    start: float
    paused: float | None = None

    def elapsed(self) -> float:
        return (self.paused if self.paused is not None else time.monotonic()) - self.start

    def toggle(self):
        now = time.monotonic()
        if self.paused is None:
            self.paused = now
        else:
            self.start += now - self.paused
            self.paused = None

    @property
    def display(self):
        elapsed = self.elapsed()
        return format_clock(math.ceil(self.seconds - elapsed) if self.seconds else elapsed)

    @property
    def fraction(self):
        if not self.seconds:
            return self.elapsed() % 60 / 60
        return max(0, 1 - self.elapsed() / self.seconds)

    @property
    def color(self):
        return {"Focus": "#FF453A", "Break": "#34C759", "Timer": "#FF9F0A"}.get(self.kind, "#3882F6")


def keep_awake(enabled: bool) -> bool:
    if sys.platform != "win32":
        return False
    # ES_CONTINUOUS, plus SYSTEM_REQUIRED and DISPLAY_REQUIRED while active.
    return bool(ctypes.windll.kernel32.SetThreadExecutionState(0x80000003 if enabled else 0x80000000))


def media_key(name: str) -> bool:
    keys = {
        "Mute": 0xAD,
        "Quieter": 0xAE,
        "Louder": 0xAF,
        "Next": 0xB0,
        "Previous": 0xB1,
        "Play / pause": 0xB3,
    }
    if sys.platform != "win32" or name not in keys:
        return False
    for flag in (0, 2):
        ctypes.windll.user32.keybd_event(keys[name], 0, flag, 0)
    return True
