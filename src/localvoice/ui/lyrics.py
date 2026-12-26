"""Display user-selected LRC files against an active media player's clock."""

from __future__ import annotations
from bisect import bisect_right
from dataclasses import dataclass
from pathlib import Path
import re
import time

from PySide6.QtCore import Qt, QTimer, QRectF, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget
from localvoice.ui.face import icon_button

STAMP = r"(\d{1,3}):([0-5]\d(?:[.:]\d{1,3})?)"
LINE = re.compile(r"\[" + STAMP + r"\]")
WORD = re.compile("<" + STAMP + ">")


def seconds(match):
    return int(match[1]) * 60 + float(match[2].replace(":", "."))


@dataclass(frozen=True)
class Cue:
    start: float
    text: str
    words: tuple[tuple[float, int], ...]


def parse_lrc(data):
    offset = re.search(r"\[offset:\s*([+-]?\d{1,8})\]", data, re.I)
    shift = int(offset[1]) / 1000 if offset else 0
    cues = []
    for line in data.splitlines():
        times = list(LINE.finditer(line))
        if not times:
            continue
        raw = line[times[-1].end() :].strip()
        text = ""
        cursor = 0
        words = []
        for m in WORD.finditer(raw):
            text += raw[cursor : m.start()]
            cursor = m.end()
            words.append((seconds(m) - shift, len(text)))
        text += raw[cursor:]
        for stamp in times:
            cues.append(Cue(seconds(stamp) - shift, text, tuple(words)))
    if not cues:
        raise ValueError("Choose a timed LRC file with [mm:ss.xx] line stamps.")
    return sorted(cues, key=lambda c: c.start)


def progress(cue, now, end):
    stamps = [(cue.start, 0), *cue.words, (end, len(cue.text))]
    for (t, a), (u, b) in zip(stamps, stamps[1:]):
        if now < u:
            return max(0, min(1, (a + (b - a) * (now - t) / max(0.001, u - t)) / max(1, len(cue.text))))
    return 1


class LyricLine(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.text = ""
        self.fill = 0.0
        self.setFixedHeight(36)

    def paintEvent(self, event):
        p = QPainter(self)
        font = QFont("Segoe UI", 14, QFont.Weight.DemiBold)
        p.setFont(font)
        while p.fontMetrics().horizontalAdvance(self.text) > self.width() - 12 and font.pointSize() > 9:
            font.setPointSize(font.pointSize() - 1)
            p.setFont(font)
        text = p.fontMetrics().elidedText(self.text, Qt.TextElideMode.ElideRight, self.width() - 12)
        width = p.fontMetrics().horizontalAdvance(text)
        p.setPen(QColor("#959CA7"))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, text)
        start = (self.width() - width) / 2
        p.setClipRect(QRectF(start, 0, width * self.fill, self.height()))
        p.setPen(QColor("#FFFFFF"))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, text)
        p.end()


class Lyrics(QWidget):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle("Nixi · Lyrics")
        self.cues = []
        self.track = None
        self.anchor = 0
        self.playing = False
        self.slim = False
        self.drag = None
        self.setFixedSize(540, 136)
        row = QHBoxLayout(self)
        row.setContentsMargins(18, 10, 14, 10)
        col = QVBoxLayout()
        self.before = QLabel()
        self.line = LyricLine()
        self.after = QLabel()
        for item in (self.before, self.line, self.after):
            if isinstance(item, QLabel):
                item.setTextFormat(Qt.TextFormat.PlainText)
                item.setStyleSheet("color:#a0a5af;font-size:13px;")
                item.setAlignment(Qt.AlignmentFlag.AlignCenter)
            item.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            col.addWidget(item)
        row.addLayout(col, 1)
        for key, name, fn in (
            ("down", "Switch card or strip", self.toggle),
            ("close", "Close lyrics", self.hide),
        ):
            b = icon_button(key, name, 24, quiet=True)
            b.setStyleSheet("padding:0;border:0;background:transparent;")
            b.clicked.connect(fn)
            row.addWidget(b)
        self.timer = QTimer(self, interval=40)
        self.timer.timeout.connect(self.tick)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(QColor(10, 11, 14, 243))
        p.setPen(QColor("#32343B"))
        p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 22, 22)
        p.end()

    def toggle(self):
        self.slim = not self.slim
        self.before.setVisible(not self.slim)
        self.after.setVisible(not self.slim)
        self.setFixedHeight(58 if self.slim else 136)

    def mousePressEvent(self, event):
        self.drag = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event):
        if self.drag is not None:
            self.move(event.globalPosition().toPoint() - self.drag)

    def mouseReleaseEvent(self, event):
        self.drag = None

    def load(self, path, track):
        if Path(path).stat().st_size > 1_000_000:
            raise ValueError("Choose a file smaller than 1 MB.")
        self.cues = parse_lrc(Path(path).read_text(encoding="utf-8-sig"))
        self.times = [c.start for c in self.cues]
        self.track = track
        self.playing = False
        self.anchor = 0
        self.tick()
        area = self.screen().availableGeometry()
        self.move(area.center().x() - self.width() // 2, area.bottom() - self.height() - 55)
        self.show()
        self.timer.start()
        self.changed.emit()

    def sync(self, track, pos, playing):
        if self.track is None:
            self.track = track
        if self.track != track:
            self.hide()
            return
        self.playing = playing
        self.anchor = pos - (time.monotonic() if playing else 0)
        self.tick()

    def tick(self):
        now = self.anchor + (time.monotonic() if self.playing else 0)
        idx = bisect_right(self.times, now) - 1
        cue = self.cues[idx] if idx >= 0 else Cue(0, "…", ())
        nxt = self.cues[idx + 1] if idx + 1 < len(self.cues) else None
        self.before.setText(self.cues[idx - 1].text if idx > 0 else "")
        self.after.setText(nxt.text if nxt else "")
        self.line.text = cue.text
        self.line.fill = progress(cue, now, nxt.start if nxt else cue.start + 4)
        self.line.update()

    def hideEvent(self, event):
        self.timer.stop()
        self.changed.emit()
