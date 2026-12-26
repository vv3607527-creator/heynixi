"""Routes the expanded notch, typed requests and voice to the same tools."""

from __future__ import annotations

import re
import time
from urllib.parse import quote_plus
from PySide6.QtGui import QImageReader, QImageWriter
from PySide6.QtCore import QSaveFile, QIODevice
from localvoice.ui.background import Background
from localvoice.languages import named_sites
from localvoice.models import weather
from localvoice import windows_tools as native
from localvoice.ui.qt_utils import WeakShot
from datetime import date
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog

from localvoice.commands import parse_duration
from localvoice.hotkeys import MODE_COMMAND, MODE_DICTATION
from localvoice.notch_tools import Session, keep_awake, media_key, web_action
from localvoice.storage import StorageError
from localvoice.ui.overlay import (
    MODE_IDLE,
    MODE_STOPPED,
    MODE_SUCCESS,
    MODE_TRANSCRIBING,
)

_SYSTEM = {
    "Wi-Fi": "network-wifi",
    "Bluetooth": "bluetooth",
    "Sound": "sound",
    "Display": "display",
    "Night light": "nightlight",
}
_SPOKEN = {
    "show widgets": "Widgets",
    "send a file": "Share file",
    "share a file": "Share file",
    "change brightness": "Brightness",
    "open agent": "Agent",
    "agent": "Agent",
    "open setup": "Setup",
    "show weather": "Weather",
    "what's the weather": "Weather",
    "show music": "Music",
    "show lyrics": "Lyrics",
    "show hologram": "Hologram",
    "hologram mode": "Hologram",
    "open hologram": "Hologram",
    "show controls": "Controls",
    "open sites": "Sites",
    "show apps": "Apps",
    "show my notes": "Notes",
    "open notes": "Notes",
    "show my reminders": "Reminders",
    "show my tasks": "To-dos",
    "show my todos": "To-dos",
    "show my shopping list": "To-dos",
    "show clocks": "Widgets",
    "show menu": "Menu",
    "open menu": "Menu",
    "show my list": "To-dos",
    "show my to-do list": "To-dos",
    "open my list": "To-dos",
    "show timers": "Timers",
    "open settings": "Settings",
    "show history": "History",
    "show notes": "Notes",
    "show reminders": "Reminders",
    "explain this": "Explain this",
    "show shelf": "Shelf",
    "start a stopwatch": "Stopwatch",
    "start stopwatch": "Stopwatch",
    "start a focus timer": "Focus",
    "start focus": "Focus",
    "keep my pc awake": "Keep awake",
    "stop timer": "Stop timer",
    "stop the timer": "Stop timer",
    "stop stopwatch": "Stop timer",
    "pause timer": "Pause timer",
    "resume timer": "Resume timer",
    "pause the music": "Play / pause",
    "play music": "Play / pause",
    "next song": "Next",
    "previous song": "Previous",
    "mute": "Mute",
    "volume up": "Louder",
    "volume down": "Quieter",
    "turn the volume down": "Quieter",
    "turn the volume up": "Louder",
    "log a glass of water": "Log glass",
    "remind me to drink water": "Water",
}


class DesktopTools(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.win = window
        self.overlay = window.overlay
        self.deck = self.overlay.deck if self.overlay else None
        self.sessions = []
        self.hologram = None
        self.agent = None
        self.voice = native.VoiceOutput()
        self.conditions = Background(self)
        self.conditions.success.connect(self._conditions)
        self.conditions.failure.connect(self._no_conditions)
        self.city = ""
        self.updated = 0
        self.indicators = QTimer(self, interval=1100)
        self.indicators.timeout.connect(self._status)
        self.previous = {}
        self.sensor = Background(self)
        self.sensor.success.connect(self._brightness_changed)
        self.configure()
        if self.deck:
            QApplication.clipboard().dataChanged.connect(self._clipboard)
        self.today = date.today()
        self.water = QTimer(self, interval=3600000)
        self.water.timeout.connect(self.water_due)
        self.clock = QTimer(self, interval=250)
        self.clock.timeout.connect(self.tick)
        if self.deck:
            self.overlay.action.connect(self.action)
            self.deck.cycle_session.connect(self.cycle)
            self.deck.selected_todo.connect(self.toggle_todo)

    def configure(self):
        self.previous = {}
        self._missing_sensor = False
        self._last_brightness = None
        self.sensor.cancel()
        if self.deck and self.win.config.overlay.indicators:
            self.indicators.start()
        else:
            self.indicators.stop()
        if self.city != self.win.config.overlay.city:
            self.conditions.cancel()
            self.updated = 0
            self.city = self.win.config.overlay.city
            if self.deck:
                self.deck.weather = "Set city" if not self.city else "Refresh"

    def _brightness_changed(self, value):
        if value is None:
            self._missing_sensor = True
            return
        if (
            self._last_brightness is not None
            and self._last_brightness != value
            and self.overlay.mode == MODE_IDLE
            and not self.overlay._expanded
        ):
            self.win._set_overlay(MODE_SUCCESS, f"Brightness    {value}%", 1550)
        self._last_brightness = value

    def _status(self):
        if not self._missing_sensor and not self.sensor.active:
            self.sensor.start(lambda progress, cancel: native.brightness())
        values = native.system_status()
        if (
            self.previous
            and self.overlay.mode == MODE_IDLE
            and not self.overlay._expanded
            and not self.sessions
        ):
            for key, value in values.items():
                if key in self.previous and value != self.previous[key]:
                    self.win._set_overlay(MODE_SUCCESS, key + "   " + value, 1550)
                    break
        self.previous = values

    def _clipboard(self):
        if not self.deck or not self.win.config.overlay.clipboard:
            return
        data = QApplication.clipboard().mimeData()
        if not data or data.hasFormat(
            'application/x-qt-windows-mime;value="ExcludeClipboardContentFromMonitorProcessing"'
        ):
            return
        if data.hasUrls():
            for url in data.urls()[:4]:
                if url.isLocalFile():
                    self.deck.add_item(Path(url.toLocalFile()))
        elif data.hasText() and data.text().strip():
            self.deck.add_item(data.text()[:10000])
        if self.deck.isVisible() and self.deck.page == "Shelf":
            self.deck.show_page("Shelf")

    def _conditions(self, value):
        self.updated = time.monotonic()
        self.deck.weather = value
        if self.deck.page == "Widgets":
            self.deck._world_time()
        if self.show_weather:
            self.win._set_overlay(MODE_SUCCESS, f"{self.city}   {value}", 3500)

    def _no_conditions(self, _reason):
        self.deck.weather = "Retry"
        self.updated = 0
        if self.deck.page == "Widgets":
            self.deck._world_time()
        self.win._show_toast("Weather", "Check the city in Widgets and your connection to Open-Meteo.")

    def forecast(self, show=False):
        if not self.city:
            if show:
                self.win._open_settings("Widgets")
            return
        if self.updated and time.monotonic() - self.updated < 900:
            if show:
                self.win._set_overlay(MODE_SUCCESS, f"{self.city}   {self.deck.weather}", 3500)
            return
        self.show_weather = show
        if not self.conditions.active:
            self.deck.weather = "Loading…"
            city = self.city
            self.conditions.start(lambda progress, cancel: weather(city))

    def open_agent(self, prompt=""):
        from localvoice.ui.agent import AgentDialog

        if self.win._hands_free:
            self.win.stop_hands_free()
        if self.overlay:
            self.overlay.collapse()
        if self.agent is None:
            self.agent = AgentDialog(self.win, prompt)
        elif prompt and not self.agent.running:
            self.agent.prompt.setPlainText(prompt)
            self.agent.preview()
        self.agent.show()
        self.agent.raise_()
        self.agent.activateWindow()
        self.agent.prompt.setFocus()

    def shutdown(self):
        self.voice.restore()
        self.voice.stop()
        self.indicators.stop()
        self.conditions.cancel()
        self.sensor.cancel()
        if self.agent:
            self.agent.cancel()
            self.agent.close()
        if self.hologram:
            self.hologram.close()
        if self.deck:
            QApplication.clipboard().dataChanged.disconnect(self._clipboard)
        self.clock.stop()
        self.water.stop()
        if any(s.kind == "Awake" for s in self.sessions):
            keep_awake(False)
        if self.deck:
            self.deck.shutdown()

    def cycle(self):
        if len(self.sessions) > 1:
            self.sessions.append(self.sessions.pop(0))
            self.sync()
            self.page("Session")
        else:
            self.page("Timers")

    def sync(self):
        if self.deck:
            self.deck.session = self.sessions[0] if self.sessions else None
            if self.overlay.mode == MODE_IDLE and not self.overlay._expanded:
                self.overlay.collapse()
        if not self.sessions:
            self.clock.stop()

    def start(self, kind, seconds):
        if kind == "Awake":
            if not keep_awake(True):
                self.win._show_toast("Keep awake", "This control requires Windows.")
                return
            self.sessions = [s for s in self.sessions if s.kind != "Awake"]
        self.sessions.insert(0, Session(kind, seconds, time.monotonic()))
        self.clock.start()
        self.sync()
        self.page("Session")
        if not self.overlay or not self.overlay.enabled:
            self.win._show_toast(kind, "Started " + self.sessions[0].display)

    def tick(self):
        for session in tuple(self.sessions):
            if not session.seconds or session.elapsed() < session.seconds:
                continue
            self.sessions.remove(session)
            if session.kind == "Awake":
                keep_awake(False)
            if session.kind == "Focus":
                self.start("Break", 300)
                self.win._show_toast("Focus finished", "Time for a five-minute break.")
            elif session.kind == "Timer":
                self.win._timer_finished(session.seconds)
            else:
                QApplication.beep()
                self.win._show_toast(session.kind, f"{session.kind} finished.")
            if self.deck:
                self.sync()
                if self.deck.page == "Session" and self.overlay._expanded:
                    self.page("Session" if self.sessions else "Home")
        if self.overlay:
            self.overlay.tick()
        if not self.sessions:
            self.clock.stop()

    def toggle_todo(self, item_id, done):
        try:
            self.win.storage.set_todo_done(item_id, done)
            self.win.todos_panel.refresh()
            self.page("To-dos")
        except StorageError as exc:
            self.win._show_toast("Could not update list", str(exc))

    def water_due(self):
        self.win._show_toast("Time for water", "Log a glass in the notch.")
        self.page("Water")

    def page(self, name):
        if not self.deck or not self.overlay.enabled:
            return
        if name == "Widgets" and "Weather" in self.win.config.overlay.widgets:
            self.forecast()
        if name in ("To-dos", "Widgets"):
            self.deck.todos = self.win.storage.list_todos()
        if name == "Water" and date.today() != self.today:
            self.today, self.deck.glasses = date.today(), 0
        if self.overlay.mode == MODE_TRANSCRIBING and not self.win.recorder.active:
            self.overlay.collapse()
        self.overlay.expand(name, timeout=4500)

    def action(self, name):
        w = self.win
        if name in (
            "Home",
            "Menu",
            "Timers",
            "Music",
            "To-dos",
            "Apps",
            "Water",
            "Controls",
            "Shelf",
            "Voice",
            "Widgets",
        ):
            self.page(name)
        elif name == "Agent":
            self.open_agent()
        elif name in ("Setup", "Sites", "Look"):
            if self.overlay:
                self.overlay.collapse()
            w._open_settings(name)
        elif name == "Hologram":
            from localvoice.ui.hologram import Hologram

            if self.overlay:
                self.overlay.collapse()
            if self.hologram is None:
                self.hologram = Hologram()
            self.hologram.showFullScreen()
            self.hologram.raise_()
            self.hologram.activateWindow()
        elif name == "Weather" and self.deck:
            self.forecast(True)
        elif name == "Lyrics" and self.deck:
            if self.deck.lyrics.isVisible():
                self.deck.lyrics.toggle()
            else:
                file, _ = QFileDialog.getOpenFileName(
                    w, "Pin lyrics for the current track", "", "Timed lyrics (*.lrc)"
                )
                if file:
                    try:
                        self.deck.lyrics.load(file, self.deck.last_track)
                        self.deck._read_media()
                    except (ValueError, OSError) as e:
                        w._set_overlay(MODE_STOPPED, str(e))
        elif name == "Timer":
            self.page("Timers")
        elif name == "Dock":
            w.config.overlay.corner = "top-center"
            try:
                w.config.save(w.paths.config_path)
            except OSError:
                w._show_toast("Docked", "Could not save the new position.")
            self.overlay.dock()
        elif name == "Quit":
            w.close()
        elif name in ("Command", "Dictate"):
            w._toggle_capture(MODE_COMMAND if name == "Command" else MODE_DICTATION)
        elif name in ("Note", "Notes", "Edit list", "Reminders", "Workspace"):
            w.open_workspace({"Note": 1, "Notes": 1, "Edit list": 2, "Reminders": 3}.get(name, 0))
            if name == "Note":
                w.notes_panel.new_note()
                w.notes_panel.body_edit.setFocus()
        elif name == "History":
            self.overlay.collapse()
            w.toggle_history(expanded=True)
        elif name in ("Settings", "Allowed apps"):
            self.overlay.collapse()
            w._open_settings("Allowed apps" if name == "Allowed apps" else "Appearance")
        elif name in ("Wake word", "Keep listening"):
            self.overlay.collapse()
            w.start_hands_free("wake" if name == "Wake word" else "continue")
        elif name == "Widget settings":
            self.overlay.collapse()
            w._open_settings("Widgets")
        elif name == "Voice settings":
            self.overlay.collapse()
            w._open_settings("Voice & hotkeys")
        elif name == "Privacy":
            self.overlay.collapse()
            w._open_privacy()
        elif name == "Capture":
            self.overlay.collapse()
            w._request_screenshot()
        elif name == "Explain this":
            self.overlay.collapse()
            w._explain_screen()
        elif name == "Write":
            self.overlay.collapse()
            w._open_draft()
        elif name.startswith("app:"):
            self.overlay.collapse()
            w.execute_text("open " + name[4:])
        elif name == "Share file":
            self.share()
        elif name == "Brightness":
            value, ok = QInputDialog.getInt(w, "Brightness", "Built-in display (%)", 65, 1, 100)
            if ok:
                self.brightness(value)
        elif name == "Add file":
            files, _ = QFileDialog.getOpenFileNames(w, "Add files to the shelf")
            for path in files:
                self.deck.add_item(Path(path))
            self.page("Shelf")
        elif name == "Copied":
            w._set_overlay(MODE_SUCCESS, "Copied to clipboard", 1600)
        elif name == "Toggle water":
            if self.water.isActive():
                self.water.stop()
            else:
                self.water.start()
            self.deck.water_on = self.water.isActive()
            self.page("Water")
        elif name == "Log glass" and self.deck:
            self.page("Water")
            self.deck.glasses += 1
            self.page("Water")
        elif name in ("Pause timer", "Resume timer", "Stop timer") and self.sessions:
            session = self.sessions[0]
            if name == "Stop timer":
                self.sessions.pop(0)
                if session.kind == "Awake":
                    keep_awake(False)
            elif session.kind != "Awake":
                session.toggle()
            self.sync()
            self.page("Session" if self.sessions else "Timers")
        elif name in ("Stopwatch", "Focus", "Keep awake"):
            kind = "Awake" if name == "Keep awake" else name
            self.start(kind, {"Stopwatch": 0, "Focus": 1500, "Awake": 3600}[kind])
        elif name == "Custom":
            minutes, ok = QInputDialog.getInt(w, "Set a timer", "Minutes", 10, 1, 1440)
            if ok:
                self.start("Timer", minutes * 60)
        elif name.endswith(" min"):
            self.start("Timer", int(name.split()[0]) * 60)
        elif name in _SYSTEM:
            QDesktopServices.openUrl(QUrl("ms-settings:" + _SYSTEM[name]))
        elif name in ("Play / pause", "Previous", "Next", "Quieter", "Louder", "Mute"):
            if not media_key(name):
                w._show_toast("Media controls", "These controls require Windows.")

    def share(self):
        w = self.win
        bridge = w.text_bridge
        title = bridge.focused_title()
        hwnd = native.foreground()
        file, _ = QFileDialog.getOpenFileName(w, "Choose a file to share")
        if not file or not self.deck:
            return
        self.deck.add_item(Path(file))
        if not (
            title
            and hwnd
            and hasattr(bridge, "_press")
            and w._confirm(
                "Attach file to " + title + "?",
                "Paste "
                + Path(file).name
                + " in the focused app. This may upload the attachment. You can review and send it there.",
                "Attach once",
            )
        ):
            self.page("Shelf")
            return
        if native.foreground() != hwnd or bridge.focused_title() != title:
            self.page("Shelf")
            w._show_toast(
                "File on shelf", "The target changed. Copy the file from the shelf to attach it yourself."
            )
            return
        self.deck._copy(Path(file))
        if native.foreground() == hwnd:
            try:
                bridge._press([(0x11, False), (0x56, False), (0x56, True), (0x11, True)])
                w._set_overlay(MODE_SUCCESS, "Review attachment in " + title, 2800)
            except Exception:
                w._set_overlay(MODE_STOPPED, "Could not paste. The file is on the shelf.")

    def brightness(self, value):
        if not 1 <= value <= 100:
            self.win._set_overlay(MODE_STOPPED, "Choose a brightness from 1 to 100.")
            return
        if native.brightness(value):
            self.win._set_overlay(MODE_SUCCESS, f"Brightness    {value}%", 1800)
        else:
            self.win._set_overlay(MODE_STOPPED, "Use the display controls on this monitor.")
            self.action("Display")

    def picture(self, request):
        source = next(
            (
                item
                for item in (self.deck.shelf if self.deck else [])
                if isinstance(item, Path)
                and item.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".bmp")
            ),
            None,
        )
        if not source:
            self.win._set_overlay(MODE_STOPPED, "Drop a picture onto the shelf first.")
            return
        fmt = "png" if "png" in request else "jpg" if "jp" in request else source.suffix[1:].lower()
        reader = QImageReader(str(source))
        reader.setAutoTransform(True)
        size = reader.size()
        if not size.isValid() or size.width() * size.height() > 40_000_000:
            self.win._set_overlay(MODE_STOPPED, "Choose an image under 40 megapixels.")
            return
        shrink = "smaller" in request or "resize" in request
        if shrink:
            reader.setScaledSize(size * 0.5)
        dest, _ = QFileDialog.getSaveFileName(
            self.win,
            "Save a copy",
            str(source.with_name(source.stem + ("-small." if shrink else "-copy.") + fmt)),
            f"Image (*.{fmt})",
        )
        if not dest:
            return
        if Path(dest).resolve() == source.resolve():
            self.win._set_overlay(MODE_STOPPED, "Choose a different name to keep the original.")
            return
        output = QSaveFile(dest)
        if not output.open(QIODevice.OpenModeFlag.WriteOnly):
            self.win._set_overlay(MODE_STOPPED, output.errorString())
            return
        writer = QImageWriter(output, fmt.encode())
        if not writer.write(reader.read()) or not output.commit():
            self.win._set_overlay(MODE_STOPPED, "Could not save this picture.")
            return
        self.deck.add_item(Path(dest))
        self.page("Shelf")

    def check_close(self, target, name):
        if self.win._storage_closed:
            return
        if native.closed(target):
            self.win._set_overlay(MODE_SUCCESS, f"Closed {name}", 1800)
        else:
            self.win._set_overlay(MODE_STOPPED, "The window is still open. Check for a save prompt.")

    def dispatch(self, text):
        """Return True for a handled built-in command, including cancelled actions."""
        w = self.win
        request = text.strip().rstrip(".!?")
        key = request.casefold()
        url = web_action(request)
        try:
            site = named_sites(w.config.overlay.websites).get(key.removeprefix("open "))
        except ValueError:
            site = None
        url = site or url
        if match := re.fullmatch("play (.+) on spotify", key):
            url = "https://open.spotify.com/search/" + quote_plus(match[1])
        if key in ("open my liked songs", "show my liked songs"):
            url = "https://open.spotify.com/collection/tracks"
        if key in ("open a new word document", "new word document"):
            url = "https://word.new/"
        action = _SPOKEN.get(key)
        if self.overlay and self.overlay.mode == MODE_TRANSCRIBING:
            self.overlay.collapse()
        if m := re.fullmatch(r"(?:set (?:the )?)?brightness (?:to )?(\d{1,3})%?", key):
            self.brightness(int(m[1]))
            return True
        if key.startswith(("agent ", "agent:", "plan a job ")):
            self.open_agent(re.sub(r"^(?:agent:?|plan a job)\s*", "", request, flags=re.I))
            return True
        if key in (
            "make it smaller",
            "resize image",
            "convert it to png",
            "convert it to jpg",
            "convert it to jpeg",
        ):
            self.picture(key)
            return True
        if key in ("summarize this page", "summarize my screen", "explain my screen"):
            w._explain_screen(
                "Summarize the visible page."
                if key.startswith("summarize")
                else "Explain the selected area."
            )
            return True
        if key in (
            "scroll all the way down",
            "scroll all the way up",
            "scroll down",
            "scroll up",
            "click the search box",
        ):
            try:
                result = native.navigate(key, w.text_bridge)
                w._set_overlay(MODE_SUCCESS, result, 1600)
            except Exception as e:
                w._set_overlay(MODE_STOPPED, str(e))
            return True
        if key.startswith("close "):
            app = next(
                (
                    a
                    for a in w.system_actions.available_apps()
                    if a.label.casefold() == key[6:] or a.id.casefold() == key[6:]
                ),
                None,
            )
            target = native.close_window(app) if app else None
            if not target:
                w._set_overlay(MODE_STOPPED, "No matching window found in Allowed apps.")
            elif w._confirm(
                "Close " + app.label + "?", "Windows may ask you to save changes.", "Close window"
            ):
                try:
                    native.request_close(target)
                    QTimer.singleShot(1300, WeakShot(self, "check_close", target, app.label))
                except ValueError as e:
                    w._set_overlay(MODE_STOPPED, str(e))
            return True
        if key in (
            "what version are you",
            "who made you",
            "what model are you",
            "what model are you using",
        ):
            from localvoice import __version__

            result = (
                "LocalVoice " + __version__ + " · Independent Windows assistant"
                if "model" not in key
                else (w.config.llm.model or "Local AI is disabled")
            )
            w._set_overlay(MODE_SUCCESS, result, 3800)
        elif key.startswith(("show me how", "how do i")):
            guide = next(
                (
                    line
                    for word, line in [
                        (
                            "list",
                            "Say “Add milk to my list”. Open Menu → To-dos, then tap a row to check it off.",
                        ),
                        (
                            "timer",
                            "Open Menu → Timers, choose a duration and hover over the countdown to pause it.",
                        ),
                        ("model", "Open Settings → Setup, download a model and save settings."),
                        (
                            "dictat",
                            "Place the cursor in the target app. Hold Right Alt, speak and release.",
                        ),
                        ("glass", "Open Menu → Look. Choose Glass, then save settings."),
                        (
                            "lyric",
                            "Open Music from the notch. Select Lyrics and choose the timed LRC file for your track.",
                        ),
                    ]
                    if word in key
                ),
                None,
            )
            if not guide and w.config.llm.backend != "disabled":
                w._show_draft("Give me step-by-step instructions. " + request)
                return True
            result = (
                guide
                or "Hover over the eyes. Open Menu → Setup for voice and AI, or press F9 to type a command."
            )
            w.open_workspace()
        elif url:
            if not w._confirm("Open your browser?", url, "Open once"):
                w._add_message("system", "Opening the website was cancelled.")
                return True
            if not QDesktopServices.openUrl(QUrl(url)):
                w._add_message("error", "Could not open the browser.")
                return True
            result = "Opened in your browser"
        elif action:
            if action in ("Pause timer", "Resume timer", "Stop timer"):
                if not self.sessions:
                    w._set_overlay(MODE_STOPPED, "No timer is running.")
                    return True
                if (
                    action == "Pause timer"
                    and self.sessions[0].paused is not None
                    or action == "Resume timer"
                    and self.sessions[0].paused is None
                ):
                    self.page("Session")
                    return True
            if self.deck is None and action in ("History", "Settings", "Explain this"):
                {
                    "History": w.toggle_history,
                    "Settings": w._open_settings,
                    "Explain this": w._explain_screen,
                }[action]()
            else:
                self.action(action)
            result = action
        elif match := re.fullmatch(r"(?:set (?:the )?volume (?:to )?|volume )(\d{1,3})%?", key):
            level = int(match[1])
            if level > 100:
                w._set_overlay(MODE_STOPPED, "Use a volume between 0 and 100.")
                return True
            try:
                from pycaw.pycaw import AudioUtilities

                AudioUtilities.GetSpeakers().EndpointVolume.SetMasterVolumeLevelScalar(level / 100, None)
            except Exception:
                w._set_overlay(MODE_STOPPED, "Windows audio controls are unavailable.")
                return True
            result = f"Volume   {level}%"
            w._set_overlay(MODE_SUCCESS, result, 2200)
        elif match := re.fullmatch(r"(keep my pc awake|start (?:a )?focus(?: timer)?) for (.+)", key):
            seconds = parse_duration(match[2])
            if not seconds:
                w._set_overlay(MODE_STOPPED, "Try a length like 20 minutes.")
                return True
            result = "Awake" if key.startswith("keep") else "Focus"
            self.start(result, seconds)
        elif key in ("turn on dark mode", "turn on light mode"):
            if w.config.theme != key.split()[2]:
                w._toggle_theme()
            result = w.config.theme.title() + " mode"
            w._set_overlay(MODE_SUCCESS, result, 1600)
        else:
            return False
        w.speak(result)
        w._add_message("assistant", result)
        w._log_event("command", request, result)
        return True
