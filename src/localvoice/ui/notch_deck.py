"""Expanded notch, including the quick actions, shelf and desktop widgets."""

from __future__ import annotations

import asyncio
import sys
from datetime import datetime, timezone
from pathlib import Path

from PySide6.QtCore import (
    QDateTime,
    QMimeData,
    Qt,
    QThread,
    QTimer,
    QTimeZone,
    QUrl,
    Signal,
)
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from localvoice.config import OverlayConfig
from localvoice.ui.lyrics import Lyrics
from localvoice.notch_tools import format_clock
from localvoice.ui.face import Eyes, icon_button, line_icon


def label(text, *, size=13, color="#F5F6F8", bold=False):
    widget = QLabel()
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setText(text)
    widget.setStyleSheet(f"color: {color}; font-size: {size}px; font-weight: {600 if bold else 400};")
    return widget


def chip(title, callback, role="chip"):
    button = QPushButton(title)
    button.setProperty("role", role)
    button.setFixedHeight(28)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.clicked.connect(callback)
    return button


def clear_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget() is not None:
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout() is not None:
            clear_layout(item.layout())


class Ring(QWidget):
    def __init__(self, size=78):
        super().__init__()
        self.setFixedSize(size, size)
        self.session = None

    def paintEvent(self, event):
        session = self.session
        if session is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        small = self.width() < 40
        p.scale(self.width() / 78, self.height() / 78)
        for color, fraction in [("#2A2C31", 1), (session.color, session.fraction)]:
            p.setPen(
                QPen(QColor(color), 8 if small else 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            )
            p.drawArc(5, 5, 68, 68, 90 * 16, -round(fraction * 360 * 16))
        icon = "pause" if session.paused is not None else "timer"
        line_icon(icon, session.color, 32).paint(p, 23, 23, 32, 32)
        p.end()


class MediaSession(QThread):
    """Query the active Windows media session only while the music view is open."""

    changed = Signal(str, str, float, int, bool)

    def __init__(self, parent):
        super().__init__(parent)
        self.seek = None

    def run(self):
        try:
            asyncio.run(asyncio.wait_for(self._read(), 3))
        except Exception:
            self.changed.emit("Media controls", "Use your active media player", 0, 0, False)

    async def _read(self):
        from winrt.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager as Manager,
        )

        manager = await Manager.request_async()
        current = manager.get_current_session()
        if not current:
            self.changed.emit("Nothing playing", "Start a song in your player", 0, 0, False)
            return
        if self.seek is not None:
            value, self.seek = self.seek, None
            await current.try_change_playback_position_async(value * 10_000_000)
        track = await current.try_get_media_properties_async()
        timeline = current.get_timeline_properties()
        pos = timeline.position.total_seconds()
        end = int(timeline.end_time.total_seconds())
        playback = current.get_playback_info()
        playing = int(playback.playback_status) == 4
        if playing:
            updated = timeline.last_updated_time
            if updated.tzinfo is None:
                updated = updated.replace(tzinfo=timezone.utc)
            age = (datetime.now(timezone.utc) - updated).total_seconds()
            if 0 < age < 86400:
                pos += age * (getattr(playback, "playback_rate", None) or 1)
        pos = max(0, min(end, pos)) if end else max(0, pos)
        self.changed.emit(track.title or "Media", track.artist, pos, end, playing)


SHORT_LABEL = {
    "Music": "Play music",
    "Timer": "Set a timer",
    "Note": "Take a note",
    "Shelf": "Send a file",
    "To-dos": "My list",
}
MENU = (
    ("Notes", "To-dos", "Reminders", "Timers", "Music"),
    ("Apps", "Controls", "Widgets", "Explain this", "Capture"),
    ("Agent", "Hologram", "Look", "Sites", "Setup"),
    ("Workspace", "Settings", "Voice", "Dock", "Quit"),
)


class NotchDeck(QWidget):
    action = Signal(str)
    cycle_session = Signal()
    selected_todo = Signal(int, bool)

    def __init__(self, parent):
        super().__init__(parent)
        self.config = OverlayConfig()
        self.apps = []
        self.todos = []
        self.shelf = []
        self.page = "Home"
        self.session = None
        self.glasses = 0
        self.water_on = False
        self.voice_mode = ""
        self.weather = "Set city"
        self.last_track = None
        self.lyrics = Lyrics()
        self.lyrics.changed.connect(self._sync_poll)
        self._media = MediaSession(self)
        self._media.changed.connect(self._update_media)
        self._poll = QTimer(self, interval=1100)
        self._poll.timeout.connect(self._read_media)
        self._clock = QTimer(self, interval=10000)
        self._clock.timeout.connect(self._update_clock)
        self._clock.start()
        head = QWidget(self)
        head.setGeometry(14, 8, 532, 40)
        row = QHBoxLayout(head)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        for key, title in [("command", "Command"), ("dictate", "Dictate"), ("write", "Write")]:
            btn = icon_button(key, title)
            btn.clicked.connect(lambda checked=False, name=title: self.action.emit(name))
            row.addWidget(btn)
        row.addStretch(1)
        self.clock = label("", size=12, color="#C9CCD2")
        self.clock.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._update_clock()
        row.addWidget(self.clock)
        row.addSpacing(3)
        for key, title in [("shelf", "Shelf"), ("history", "History"), ("menu", "Menu")]:
            btn = icon_button(key, title, 26, quiet=True)
            btn.clicked.connect(
                lambda checked=False, name=title: self.action.emit("Home" if self.page == name else name)
            )
            row.addWidget(btn)
        self.card = QFrame(self)
        self.card.setObjectName("NotchCard")
        self.body = QHBoxLayout(self.card)
        self.body.setContentsMargins(20, 10, 20, 10)
        self.body.setSpacing(18)
        self.show_page("Home")

    def configure(self):
        self._sync_poll()

    def _sync_poll(self):
        if (
            self.config.song_change
            or self.lyrics.isVisible()
            or (self.isVisible() and self.page == "Music")
        ):
            self._poll.start(750 if self.lyrics.isVisible() else 1400)
        else:
            self._poll.stop()

    def _update_clock(self):
        now = datetime.now()
        self.clock.setText(f"{now:%a} {now.day} {now:%b  %H:%M}")
        if self.page == "Widgets" and self.isVisible():
            self._world_time()

    def show_page(self, name):
        self.page = name
        self._sync_poll()
        clear_layout(self.body)
        height = 230 if name == "Menu" else 168
        self.setFixedSize(560, height)
        self.card.setGeometry(10, 54, 540, height - 64)
        if name == "Home":
            self._home()
        elif name in ("Menu", "Apps", "Controls", "Timers"):
            self._grid(name)
        elif name == "Session" and self.session:
            self._session()
        elif name == "Shelf":
            self._shelf()
        elif name == "To-dos":
            self._todos()
        elif name == "Music":
            self._music()
        elif name == "Widgets":
            self._widgets()
        elif name == "Water":
            self._water()
        elif name == "Voice":
            self.body.addLayout(
                self._actions(["Wake word", "Keep listening", "Voice settings", "Privacy"])
            )
        else:
            self._home()

    def _home(self):
        self.face = Eyes(capsule="card", color=self.config.eye_color)
        self.face.setToolTip("Open history and type a command")
        self.face.setCursor(Qt.CursorShape.PointingHandCursor)
        self.face.clicked.connect(lambda: self.action.emit("History"))
        self.body.addWidget(self.face)
        info = QVBoxLayout()
        info.setSpacing(9)
        info.addStretch()
        greeting = "Ready. Say Hey" if self.voice_mode == "wake" else "Ready. Ask"
        title = label(f"{greeting} {self.config.name}.", size=16, bold=True)
        title.setMaximumWidth(374)
        info.addWidget(title)
        info.addLayout(self._actions(self.config.shortcuts))
        info.addStretch()
        self.body.addLayout(info, 1)

    def _actions(self, names):
        row = QHBoxLayout()
        row.setSpacing(6)
        for name in names:
            title = SHORT_LABEL.get(name, name) if self.page == "Home" else name
            action = "Share file" if self.page == "Home" and name == "Shelf" else name
            btn = chip(title, lambda checked=False, n=action: self.action.emit(n))
            row.addWidget(btn)
        row.addStretch()
        return row

    def _grid(self, name):
        if name == "Menu":
            groups = MENU
        elif name == "Controls":
            groups = [
                ("Quieter", "Mute", "Louder", "Keep awake", "Brightness"),
                ("Wi-Fi", "Bluetooth", "Night light", "Sound", "Display"),
            ]
        elif name == "Timers":
            groups = [
                ("1 min", "5 min", "10 min", "15 min", "30 min"),
                ("Focus", "Stopwatch", "Custom", "Water", "Keep awake"),
            ]
        else:
            groups = [self.apps[:4], self.apps[4:8]]
            if not self.apps:
                groups = [("Allowed apps",)]
        grid = QGridLayout()
        grid.setSpacing(6)
        for i, group in enumerate(groups):
            for j, title in enumerate(group):
                action = "app:" + title if name == "Apps" and self.apps else title
                btn = chip(title, lambda checked=False, a=action: self.action.emit(a))
                if name == "Apps":
                    btn.setToolTip(title)
                    btn.setText(btn.fontMetrics().elidedText(title, Qt.TextElideMode.ElideRight, 94))
                grid.addWidget(btn, i, j)
        self.body.addLayout(grid, 1)

    def _session(self):
        session = self.session
        self.ring = Ring()
        self.ring.session = session
        self.body.addWidget(self.ring)
        info = QVBoxLayout()
        info.setSpacing(0)
        info.addStretch()
        self.time = label(session.display, size=32, bold=True)
        info.addWidget(self.time)
        info.addWidget(label(session.kind, size=12, color="#8E939C"))
        info.addStretch()
        self.body.addLayout(info, 1)
        if session.kind != "Awake":
            self.body.addWidget(
                chip(
                    "Resume" if session.paused is not None else "Pause",
                    lambda: self.action.emit("Pause timer"),
                )
            )
        self.body.addWidget(chip("Stop", lambda: self.action.emit("Stop timer"), "stop"))
        more = icon_button("next", "Switch timer", 28, quiet=True)
        more.clicked.connect(self.cycle_session.emit)
        self.body.addWidget(more)

    def tick(self):
        if self.page == "Session" and self.session:
            self.ring.update()
            self.time.setText(self.session.display)

    def _shelf(self):
        for item in self.shelf[:4]:
            is_path = isinstance(item, Path)
            title = item.name if is_path else item
            btn = chip("", lambda checked=False, value=item: self._copy(value), "tile")
            btn.setText(btn.fontMetrics().elidedText(title, Qt.TextElideMode.ElideMiddle, 85))
            btn.setToolTip(f"Copy {str(item)[:120]}")
            btn.setIcon(line_icon("shelf" if is_path else "write"))
            btn.setFixedHeight(50)
            self.body.addWidget(btn, 1)
        if not self.shelf:
            self.body.addWidget(label("Drop files or text here", size=16, bold=True), 1)
        actions = QVBoxLayout()
        actions.addWidget(chip("Add file", lambda: self.action.emit("Add file")))
        actions.addWidget(chip("Clear" if self.shelf else "Paste", self._paste_or_clear))
        self.body.addLayout(actions)

    def _paste_or_clear(self):
        if self.shelf:
            self.shelf.clear()
            self.show_page("Shelf")
        else:
            self.receive(QApplication.clipboard().mimeData())

    def receive(self, data):
        if data is None:
            return
        if data.hasUrls():
            for url in data.urls():
                if url.isLocalFile():
                    self.add_item(Path(url.toLocalFile()))
        elif data.hasText() and data.text().strip():
            self.add_item(data.text()[:10000])
        self.show_page("Shelf")

    def add_item(self, value):
        self.shelf = [value] + [x for x in self.shelf if x != value][:3]

    def _copy(self, value):
        data = QMimeData()
        if isinstance(value, Path):
            data.setUrls([QUrl.fromLocalFile(str(value))])
        else:
            data.setText(value)
        QApplication.clipboard().setMimeData(data)
        self.action.emit("Copied")

    def _todos(self):
        completed = sum(todo.done for todo in self.todos)
        stats = QVBoxLayout()
        stats.setSpacing(0)
        stats.addWidget(label(f"{completed}/{len(self.todos)}", size=32, bold=True))
        stats.addWidget(label("Completed", size=12, color="#8E939C"))
        self.body.addLayout(stats)
        rows = QVBoxLayout()
        rows.setSpacing(4)
        for todo in self.todos[:3]:
            button = chip(
                "",
                lambda checked=False, t=todo: self.selected_todo.emit(t.id, not t.done),
                "complete" if todo.done else "todo",
            )
            button.setFixedHeight(23)
            title = ("✓   " if todo.done else "○   ") + todo.text
            button.setText(button.fontMetrics().elidedText(title, Qt.TextElideMode.ElideRight, 285))
            button.setToolTip(todo.text)
            rows.addWidget(button)
        if not self.todos:
            rows.addWidget(label("Your list is empty", size=15, bold=True))
        self.body.addLayout(rows, 1)
        self.body.addWidget(chip("Edit list", lambda: self.action.emit("Edit list")))

    def _music(self):
        icon = QLabel()
        icon.setPixmap(line_icon("music", "#FFFFFF", 38).pixmap(38, 38))
        left = QVBoxLayout()
        left.addWidget(icon, 0, Qt.AlignmentFlag.AlignCenter)
        left.addWidget(chip("Lyrics", lambda: self.action.emit("Lyrics")))
        self.body.addLayout(left)
        info = QVBoxLayout()
        info.setSpacing(1)
        self.track = label("Media controls", size=15, bold=True)
        self.artist = label("Windows", size=12, color="#A0A5AF")
        info.addWidget(self.track)
        info.addWidget(self.artist)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setEnabled(False)
        self.slider.sliderReleased.connect(self._seek_media)
        info.addWidget(self.slider)
        self.slider.setVisible(self.config.song_bar)
        self.body.addLayout(info, 1)
        for key, command in [("prev", "Previous"), ("play", "Play / pause"), ("next", "Next")]:
            btn = icon_button(key, command)
            btn.clicked.connect(lambda checked=False, action=command: self.action.emit(action))
            if key == "play":
                self.play = btn
            self.body.addWidget(btn)
        self._read_media()
        self._poll.start()

    def _read_media(self):
        if sys.platform == "win32" and not self._media.isRunning():
            self._media.start()

    def _seek_media(self):
        self._media.seek = self.slider.value()
        self._read_media()

    def _update_media(self, title, artist, pos, end, playing):
        available = title not in ("Nothing playing", "Media controls")
        if available:
            track = (title, artist)
            if self.lyrics.isVisible():
                self.lyrics.sync(track, pos, playing)
            changed = self.last_track is not None and self.last_track != track
            self.last_track = track
            if changed and self.config.song_change and not self.isVisible():
                self.action.emit("Music")
        elif self.lyrics.isVisible():
            self.lyrics.hide()
        if self.page != "Music" or not self.isVisible():
            return
        for widget, text in [(self.track, title), (self.artist, artist)]:
            widget.setToolTip(text)
            widget.setText(QFontMetrics(widget.font()).elidedText(text, Qt.TextElideMode.ElideRight, 270))
        self.play.setIcon(line_icon("pause" if playing else "play"))
        if not self.slider.isSliderDown():
            self.slider.setEnabled(end > 0)
            self.slider.setRange(0, max(1, end))
            self.slider.setValue(int(pos))
            self.slider.setToolTip(format_clock(pos) + " / " + format_clock(end))

    def _widgets(self):
        self.widgets = []
        for name in self.config.widgets:
            btn = chip(
                "",
                lambda checked=False, key=name: self.action.emit(
                    key if key in ("To-dos", "Water", "Weather") else "Widget settings"
                ),
                "tile",
            )
            btn.setFixedHeight(74)
            btn.setMinimumWidth(0)
            btn.setStyleSheet("font-size:12px;")
            self.body.addWidget(btn, self.config.widget_widths.get(name, 1))
            self.widgets.append((name, btn))
        self._world_time()

    def _world_time(self):
        for name, btn in self.widgets:
            if name == "Weather":
                value = self.weather
            elif name == "Water":
                value = f"{self.glasses} glasses"
            elif name == "To-dos":
                value = f"{sum(not t.done for t in self.todos)} left"
            else:
                zone = QTimeZone(name.encode())
                value = QDateTime.currentDateTimeUtc().toTimeZone(zone).toString("HH:mm")
            city = name.split("/")[-1].replace("_", " ")
            if name == "Weather" and self.config.city:
                city = self.config.city.split(",")[0][:14]
            btn.setText(f"{city}\n{value}")

    def _water(self):
        self.body.addWidget(label(str(self.glasses), size=32, color="#57A0FF", bold=True))
        self.body.addWidget(label("Glasses today", size=15, bold=True), 1)
        self.body.addWidget(chip("Log glass", lambda: self.action.emit("Log glass"), "blue"))
        self.body.addWidget(
            chip(
                "Stop reminders" if self.water_on else "Remind hourly",
                lambda: self.action.emit("Toggle water"),
            )
        )

    def hideEvent(self, event):
        if not self.config.song_change and not self.lyrics.isVisible():
            self._poll.stop()

    def showEvent(self, event):
        self._sync_poll()
        if self.page == "Music":
            self._read_media()

    def shutdown(self):
        self.lyrics.close()
        self._poll.stop()
        self._media.wait()
