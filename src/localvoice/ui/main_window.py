"""Floating LocalVoice (Nixi) assistant window.

Voice pipeline:

* Right Ctrl   -> global voice **command** capture; the transcript becomes a
  task plan ("open WhatsApp and say hi") that actually executes.
* Right Alt    -> global **dictation**; the transcript is pasted straight
  into whatever app the user focused (WhatsApp chat, editor, …).
* F9           -> toggle the full **history** window (commands, dictations,
  task steps, messages) with a chat input to run new tasks.

The animated overlay ("pill") shows listening / working / stopped states and
hosts live message cards from WhatsApp / Slack / Teams. Its window never
steals focus, so typing keeps going to the user's app.
"""

from __future__ import annotations

import html
import os
from datetime import datetime

from PySide6.QtCore import QPoint, QThread, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizeGrip,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from localvoice.actions import ActionError, SystemActions
from localvoice.commands import AssistantCore, Proposal, Response
from localvoice.config import AssistantConfig
from localvoice.hotkeys import (
    MODE_COMMAND,
    MODE_DICTATION,
    MODE_HISTORY,
    HotkeyListener,
)
from localvoice.input_bridge import BridgeError, default_bridge
from localvoice.llm import LocalLlmClient, llm_status
from localvoice.messaging import MessagePin, WindowTitleScanner
from localvoice.paths import AppPaths
from localvoice.stt import (
    FasterWhisperTranscriber,
    MicrophoneRecorder,
    SttError,
    stt_status,
)
from localvoice.storage import Storage, StorageError
from localvoice.task_runner import SystemStepExecutor, TaskRunner
from localvoice.tasks import TaskPlan, app_refs, plan_from_text
from localvoice.ui.draft_dialog import DraftDialog
from localvoice.ui.history_window import HistoryWindow
from localvoice.ui.overlay import (
    MODE_IDLE,
    MODE_LISTENING,
    MODE_STOPPED,
    MODE_SUCCESS,
    MODE_TRANSCRIBING,
    MODE_WORKING,
    WorkingOverlay,
)
from localvoice.ui.panels import NotesPanel, RemindersPanel, TodosPanel
from localvoice.ui.privacy_dialog import PrivacyDialog
from localvoice.ui.qt_utils import WeakShot
from localvoice.ui.settings_dialog import SettingsDialog
from localvoice.ui.teleprompter import TeleprompterWindow
from localvoice.ui.theme import apply_theme, palette_for
from localvoice.ui.widgets import MicButton, StatePill, Toast, heading, muted


class TranscribeThread(QThread):
    succeeded = Signal(str)
    failed = Signal(str)

    def __init__(self, transcriber, samples, sample_rate: int, parent=None):
        super().__init__(parent)
        self.transcriber = transcriber
        self.samples = samples
        self.sample_rate = sample_rate

    def run(self) -> None:
        try:
            text = self.transcriber.transcribe(self.samples, self.sample_rate)
        except SttError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # Defensive: keep local failures visible.
            self.failed.emit(f"Unexpected transcription error: {exc}")
        else:
            self.succeeded.emit(text)


class TitleBar(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._drag_offset: QPoint | None = None

    def mousePressEvent(self, event) -> None:  # noqa: ANN001
        if event.button() == Qt.MouseButton.LeftButton:
            window = self.window()
            handle = window.windowHandle()
            if handle is not None and handle.startSystemMove():
                event.accept()
                return
            self._drag_offset = (
                event.globalPosition().toPoint() - window.frameGeometry().topLeft()
            )
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: ANN001
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.window().move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: ANN001
        self._drag_offset = None
        super().mouseReleaseEvent(event)


class MainWindow(QWidget):
    def __init__(
        self,
        config: AssistantConfig,
        storage: Storage,
        paths: AppPaths,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.config = config
        self.storage = storage
        self.paths = paths
        self.paths.ensure()
        self.core = AssistantCore(config, storage)
        self.system_actions = SystemActions(config)
        self.recorder = MicrophoneRecorder()
        self.transcriber = FasterWhisperTranscriber(config.stt, paths.temp_dir)
        self.palette = palette_for(config.theme)
        self._messages: list[tuple[str, str]] = []
        self._stt_thread: TranscribeThread | None = None
        self._teleprompter: TeleprompterWindow | None = None
        self._toasts: list[Toast] = []
        self._positioned = False
        self._storage_closed = False

        # -- Nixi voice / task / messaging state ---------------------------
        self._capture_mode = MODE_COMMAND  # command | dictation
        self._task_runner: TaskRunner | None = None
        self._pending_plan: TaskPlan | None = None
        self._reply_pin: MessagePin | None = None
        self._used_pin_titles: set[str] = set()
        self._log_busy = False
        self.text_bridge = default_bridge()
        disable_overlay = os.environ.get("LOCALVOICE_DISABLE_OVERLAY") == "1"
        self.overlay = (
            None
            if disable_overlay
            else WorkingOverlay(
                self.palette, corner=config.overlay.corner, parent=self
            )
        )
        self._wire_overlay()
        self.history: HistoryWindow | None = None
        self.hotkeys = HotkeyListener()

        self.setWindowTitle("LocalVoice")
        self.setMinimumSize(470, 680)
        self.resize(500, 760)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._apply_window_flags()
        self._build_ui()

        self._ptt_shortcut = QShortcut(QKeySequence("Ctrl+Space"), self)
        self._ptt_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._ptt_shortcut.activated.connect(self._toggle_recording)
        self._apply_palette()

        self._reminder_timer = QTimer(self)
        self._reminder_timer.setInterval(max(5, config.reminder_check_seconds) * 1000)
        self._reminder_timer.timeout.connect(self._check_reminders)
        self._reminder_timer.start()
        QTimer.singleShot(600, WeakShot(self, "_check_reminders"))

        self._apply_hotkeys()
        disable_hotkey_timer = os.environ.get("LOCALVOICE_DISABLE_HOTTIMER") == "1"
        self._hotkey_timer = QTimer(self)
        self._hotkey_timer.setInterval(110)
        self._hotkey_timer.timeout.connect(self._drain_hotkeys)
        if not disable_hotkey_timer:
            self._hotkey_timer.start()

        self._start_message_scanner()

        self._update_status()
        self._render_conversation()
        self._add_message(
            "assistant",
            "Welcome to Nixi (LocalVoice). This is a local-first assistant.\n\n"
            "• Right Ctrl (anywhere): voice command — say “open WhatsApp”, "
            "“open Chrome and search for news” and it actually runs.\n"
            "• Right Alt (+ F9): dictation — the words are typed into the app "
            "you are focused on.\n"
            "• F9 (alone): open the full history window.\n\n"
            "System actions come from the allow-list; nothing is uploaded.",
        )
        if config.load_warning:
            self._add_message("error", config.load_warning)
        if config.stt.backend == "disabled":
            self._add_message(
                "system",
                "Transcription is disabled by default. Configure a local model "
                "in Settings; no models are bundled or downloaded.",
            )

    # -- construction --------------------------------------------------
    def _wire_overlay(self) -> None:
        """Connect the pill's buttons to the window actions.

        The overlay is the always-on-top control surface: its Stop/Retry/
        History buttons and every message-card action (Reply, Show, Dismiss)
        must reach MainWindow even though the pill never takes focus.
        """
        overlay = self.overlay
        if overlay is None:
            return
        overlay.pin_reply.connect(self._reply_to_pin)
        overlay.pin_focus.connect(self._focus_pin)
        overlay.pin_dismiss.connect(self._dismiss_pin)
        overlay.retry_requested.connect(self.retry_task)
        overlay.stop_requested.connect(self.cancel_task)
        overlay.open_history.connect(self.toggle_history)
        overlay.mic_clicked.connect(self._toggle_recording)

    def _apply_window_flags(self) -> None:
        flags = Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint
        if self.config.always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)
        root = QFrame()
        root.setObjectName("Root")
        outer.addWidget(root)

        layout = QVBoxLayout(root)
        layout.setContentsMargins(14, 12, 14, 10)
        layout.setSpacing(9)

        # Header
        header = TitleBar()
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(7)
        mark = QLabel("LV")
        mark.setObjectName("BrandMark")
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        mark.setFixedSize(32, 32)
        mark.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        header_layout.addWidget(mark)
        brand = QVBoxLayout()
        brand.setSpacing(0)
        title = QLabel("LocalVoice")
        title.setStyleSheet("font-size: 16px; font-weight: 700;")
        title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        brand.addWidget(title)
        subtitle = muted("local-first · voice + tasks")
        subtitle.setStyleSheet("font-size: 11px;")
        subtitle.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        brand.addWidget(subtitle)
        header_layout.addLayout(brand)
        header_layout.addStretch(1)

        self.pin_button = QPushButton("Top")
        self.pin_button.setProperty("role", "ghost")
        self.pin_button.setCheckable(True)
        self.pin_button.setChecked(self.config.always_on_top)
        self.pin_button.setToolTip("Keep the assistant above other windows")
        self.pin_button.clicked.connect(self._toggle_pin)
        header_layout.addWidget(self.pin_button)

        self.theme_button = QPushButton("☾")
        self.theme_button.setProperty("role", "ghost")
        self.theme_button.setFixedWidth(32)
        self.theme_button.setToolTip("Switch light/dark theme")
        self.theme_button.clicked.connect(self._toggle_theme)
        header_layout.addWidget(self.theme_button)

        self.history_button = QPushButton("History")
        self.history_button.setProperty("role", "ghost")
        self.history_button.setToolTip("Full history (F9)")
        self.history_button.clicked.connect(self.toggle_history)
        header_layout.addWidget(self.history_button)

        privacy_button = QPushButton("Data")
        privacy_button.setProperty("role", "ghost")
        privacy_button.setToolTip("Privacy & data — export or clear local data")
        privacy_button.clicked.connect(self._open_privacy)
        header_layout.addWidget(privacy_button)

        settings_button = QPushButton("⚙")
        settings_button.setProperty("role", "ghost")
        settings_button.setFixedWidth(32)
        settings_button.setToolTip("Settings")
        settings_button.clicked.connect(self._open_settings)
        header_layout.addWidget(settings_button)

        close_button = QPushButton("✕")
        close_button.setProperty("role", "ghost")
        close_button.setFixedWidth(30)
        close_button.setToolTip("Close LocalVoice")
        close_button.clicked.connect(self.close)
        header_layout.addWidget(close_button)
        layout.addWidget(header)

        # Assistant card
        card = QFrame()
        card.setObjectName("Card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(12, 10, 12, 11)
        card_layout.setSpacing(8)

        pills = QHBoxLayout()
        pills.setSpacing(6)
        self.stt_pill = StatePill("STT off")
        self.ai_pill = StatePill("AI off")
        pills.addWidget(self.stt_pill)
        pills.addWidget(self.ai_pill)
        pills.addStretch(1)
        self.mode_label = muted("Right Ctrl = command · Right Alt = dictation")
        self.mode_label.setStyleSheet("font-size: 11px;")
        pills.addWidget(self.mode_label)
        card_layout.addLayout(pills)

        self.conversation = QTextEdit()
        self.conversation.setObjectName("Conversation")
        self.conversation.setReadOnly(True)
        self.conversation.setMinimumHeight(115)
        self.conversation.setMaximumHeight(170)
        card_layout.addWidget(self.conversation)

        mic_row = QHBoxLayout()
        mic_row.setSpacing(12)
        self.mic = MicButton()
        self.mic.pressed.connect(lambda: self._start_recording(MODE_COMMAND))
        self.mic.released.connect(self._stop_recording)
        mic_row.addWidget(self.mic, 0, Qt.AlignmentFlag.AlignVCenter)

        mic_text = QVBoxLayout()
        mic_text.setSpacing(3)
        self.state_label = QLabel("Ready")
        self.state_label.setStyleSheet("font-size: 15px; font-weight: 600;")
        mic_text.addWidget(self.state_label)
        self.stt_hint = muted("")
        self.stt_hint.setWordWrap(True)
        mic_text.addWidget(self.stt_hint)
        ptt_hint = muted("Hold to talk · Ctrl+Space toggles · hotkeys work anywhere")
        ptt_hint.setStyleSheet("font-size: 11px;")
        mic_text.addWidget(ptt_hint)
        mic_row.addLayout(mic_text, 1)
        card_layout.addLayout(mic_row)

        command_row = QHBoxLayout()
        command_row.setSpacing(6)
        self.command_input = QLineEdit()
        self.command_input.setPlaceholderText(
            "Type a task — try “open chrome and search for news” or “help”"
        )
        self.command_input.returnPressed.connect(self._submit_command)
        command_row.addWidget(self.command_input, 1)
        run_button = QPushButton("Run")
        run_button.setProperty("role", "primary")
        run_button.clicked.connect(self._submit_command)
        command_row.addWidget(run_button)
        card_layout.addLayout(command_row)

        quick_row = QHBoxLayout()
        quick_row.setSpacing(6)
        draft_button = QPushButton("Draft…")
        draft_button.setToolTip("Draft text with your explicitly configured local model")
        draft_button.clicked.connect(self._open_draft)
        quick_row.addWidget(draft_button)
        screen_button = QPushButton("Capture screen…")
        screen_button.setToolTip("Explicit one-time screen capture with confirmation")
        screen_button.clicked.connect(self._request_screenshot)
        quick_row.addWidget(screen_button)
        tele_button = QPushButton("Teleprompter")
        tele_button.setToolTip("Show the selected note in a local, always-on-top window")
        tele_button.clicked.connect(self._open_teleprompter)
        quick_row.addWidget(tele_button)
        card_layout.addLayout(quick_row)

        layout.addWidget(card)

        self.tabs = QTabWidget()
        self.tabs.setMinimumHeight(190)
        self.notes_panel = NotesPanel(self.storage)
        self.todos_panel = TodosPanel(self.storage)
        self.reminders_panel = RemindersPanel(self.storage)
        self.tabs.addTab(self._scrollable(self.notes_panel), "Notes")
        self.tabs.addTab(self._scrollable(self.todos_panel), "To-dos")
        self.tabs.addTab(self._scrollable(self.reminders_panel), "Reminders")
        layout.addWidget(self.tabs, 1)

        footer = QHBoxLayout()
        footer.setSpacing(6)
        footer.addWidget(
            muted("Local only · no telemetry · reminders alert while running")
        )
        footer.addStretch(1)
        footer.addWidget(QSizeGrip(self))
        layout.addLayout(footer)

    @staticmethod
    def _scrollable(panel: QWidget) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(panel)
        return scroll

    # -- hotkeys / timers ---------------------------------------------
    def _apply_hotkeys(self) -> None:
        self.hotkeys.set_plain_right_alt(self.config.hotkeys.right_alt_dictation)
        if not self.hotkeys.available:
            feed = self.hotkeys.start(
                enabled=self.config.hotkeys.enabled,
                plain_right_alt=self.config.hotkeys.right_alt_dictation,
            )
            detail = self.hotkeys.detail
        else:
            feed = self.hotkeys.feed
            detail = self.hotkeys.detail
        self.hotkey_feed = feed
        if self.overlay is not None:
            self.overlay.set_mode(MODE_IDLE, detail if detail else "")
            self.overlay.hide()
        if self.history is not None and self.history.isVisible():
            self.history.refresh()

    def _drain_hotkeys(self) -> None:
        feed = getattr(self, "hotkey_feed", None)
        events = feed.drain() if feed is not None else []
        for event in events:
            if event.mode == MODE_COMMAND:
                self._toggle_capture(MODE_COMMAND)
            elif event.mode == MODE_DICTATION:
                self._toggle_capture(MODE_DICTATION)
            elif event.mode == MODE_HISTORY:
                self.toggle_history()

    def _toggle_capture(self, mode: str) -> None:
        if self.recorder.active and self._capture_mode == mode:
            self._stop_recording()
            return
        if self.recorder.active:
            self._stop_recording()
            return
        self._start_recording(mode)

    # -- messaging scanner ----------------------------------------------
    def _start_message_scanner(self) -> None:
        if not self.config.messaging.enabled or os.environ.get(
            "LOCALVOICE_DISABLE_MESSAGING"
        ) == "1":
            self._message_timer = None
            return
        self._message_scanner = WindowTitleScanner(self.config.messaging.apps)
        self._message_timer = QTimer(self)
        self._message_timer.setInterval(self.config.messaging.poll_seconds * 1000)
        self._message_timer.timeout.connect(self._scan_messages)
        self._message_timer.start()
        QTimer.singleShot(1500, WeakShot(self, "_scan_messages"))

    def _scan_messages(self) -> None:
        if not self.config.messaging.enabled:
            return
        pending: list[MessagePin] = []
        for pin in self._message_scanner.scan():
            if pin.title in self._used_pin_titles:
                continue
            pending.append(pin)
            self._used_pin_titles.add(pin.title)
            self._log_event(
                "message",
                f"{pin.app_label}: {pin.unread} unread",
                pin.title,
                status="ok",
            )
        if self.overlay is not None and pending:
            current = self._overlay_pins()
            self.overlay.set_pins(current + pending)
            self.overlay.show_pill()

    def _overlay_pins(self) -> list[MessagePin]:
        if self.overlay is None:
            return []
        if self.overlay._mode not in (MODE_IDLE,):
            return list(getattr(self.overlay, "_pins", []))
        return list(getattr(self.overlay, "_pins", []))

    def _focus_pin(self, pin: MessagePin) -> None:
        if self.text_bridge.focus_window(pin.app_label):
            self._log_event("message", f"Focused {pin.app_label}", pin.title)
            if self.overlay is not None:
                self.overlay.set_mode(
                    MODE_SUCCESS, f"{pin.app_label} is in front", auto_hide_ms=2200
                )
        else:
            self._show_toast(
                "Nixi",
                f"Could not focus {pin.app_label}; open it from the taskbar.",
            )

    def _dismiss_pin(self, pin: MessagePin) -> None:
        if self.overlay is not None:
            remaining = [item for item in self.overlay._pins if item is not pin]
            self.overlay.set_pins(remaining)
            if not remaining:
                self.overlay.set_mode(MODE_IDLE, "")
                self.overlay._maybe_auto_hide_cards()

    def _reply_to_pin(self, pin: MessagePin) -> None:
        self._focus_pin(pin)
        self._reply_pin = pin
        QTimer.singleShot(350, WeakShot(self, "_start_recording", MODE_DICTATION))

    # -- theme / status ------------------------------------------------
    def _update_theme_button(self) -> None:
        self.theme_button.setText("☀" if self.config.theme == "dark" else "☾")

    def _apply_palette(self) -> None:
        self.palette = apply_theme(QApplication.instance(), self.config.theme)
        self.mic.set_palette_colors(self.palette)
        self._render_conversation()
        self._update_theme_button()

    def _toggle_theme(self) -> None:
        self.config.theme = "dark" if self.config.theme == "light" else "light"
        self._apply_palette()
        try:
            self.config.save(self.paths.config_path)
        except OSError as exc:
            self._add_message("error", f"Theme changed for this session only: {exc}")

    def _toggle_pin(self) -> None:
        self.config.always_on_top = self.pin_button.isChecked()
        self._apply_window_flags()
        self.show()
        try:
            self.config.save(self.paths.config_path)
        except OSError as exc:
            self._add_message("error", f"Could not save pin preference: {exc}")

    def _update_status(self) -> None:
        voice = stt_status(self.config.stt)
        if voice.ready:
            self.stt_pill.setText("STT ready")
            self.stt_pill.setState("on", voice.detail)
            self.stt_hint.setText(
                "Local transcription ready. Audio is processed on this device."
            )
            self.mic.set_available(True)
        else:
            self.stt_pill.setText("STT off")
            self.stt_pill.setState(
                "warn" if self.config.stt.backend != "disabled" else "off",
                voice.detail,
            )
            if self.config.stt.backend == "disabled":
                self.stt_hint.setText(
                    "Transcription is disabled. Configure a local model in Settings; "
                    "nothing is downloaded automatically."
                )
            else:
                self.stt_hint.setText(voice.detail)
            self.mic.set_available(False)

        ai = llm_status(self.config.llm)
        if ai.configured:
            self.ai_pill.setText("AI ready")
            self.ai_pill.setState("on", ai.detail)
        else:
            self.ai_pill.setText("AI off")
            self.ai_pill.setState(
                "warn" if self.config.llm.backend != "disabled" else "off", ai.detail
            )

        self.state_label.setText("Ready")
        self.mode_label.setText("Right Ctrl = command · Right Alt = dictation")

    # -- conversation --------------------------------------------------
    def _add_message(self, role: str, text: str) -> None:
        self._messages.append((role, text))
        if len(self._messages) > 80:
            self._messages = self._messages[-80:]
        self._render_conversation()

    def _render_conversation(self) -> None:
        colors = {
            "user": self.palette.accent,
            "assistant": self.palette.text,
            "system": self.palette.muted,
            "error": self.palette.danger,
        }
        labels = {
            "user": "YOU",
            "assistant": "NIXI",
            "system": "SYSTEM",
            "error": "NEEDS ATTENTION",
        }
        parts: list[str] = []
        for role, text in self._messages:
            color = colors.get(role, self.palette.text)
            label = labels.get(role, role.upper())
            safe = html.escape(text).replace("\n", "<br>")
            parts.append(
                f'<div style="margin-bottom:9px;">'
                f'<span style="color:{color}; font-size:10px; font-weight:700;">'
                f"{label}</span><br>"
                f'<span style="color:{color};">{safe}</span></div>'
            )
        self.conversation.setHtml("".join(parts))
        bar = self.conversation.verticalScrollBar()
        bar.setValue(bar.maximum())

    # -- transcribe ----------------------------------------------------
    def _start_recording(self, mode: str = MODE_COMMAND) -> None:
        if self._stt_thread is not None:
            self._set_overlay(
                MODE_STOPPED,
                "A transcription is still running. Try again in a moment.",
                flash=False,
            )
            return
        if self.recorder.active:
            return
        status = stt_status(self.config.stt)
        if not status.ready:
            self._log_event("command", "Voice capture refused", status.detail, status="failed")
            self._set_overlay(MODE_STOPPED, "Transcription is not available.\n" + status.detail, flash=False)
            self._add_message("error", "Transcription is not available. " + status.detail)
            self._update_status()
            return
        try:
            self.recorder.start()
        except SttError as exc:
            self._log_event("command", "Microphone failed", str(exc), status="failed")
            self._set_overlay(MODE_STOPPED, str(exc), flash=False)
            self._add_message("error", str(exc))
            return
        self._capture_mode = mode
        self.mic.set_recording(True)
        self.state_label.setText("Listening…")
        self.mode_label.setText(
            "Command voice"
            if mode == MODE_COMMAND
            else "Dictation voice"
        )
        self.stt_hint.setText("Speak now; press the same key or release to stop.")
        if self.overlay is not None:
            self.overlay.set_mode(
                MODE_LISTENING,
                "Voice command"
                if mode == MODE_COMMAND
                else "Dictation — will type into your focused app",
            )
            self.overlay.show_pill()

    def _stop_recording(self) -> None:
        if not self.recorder.active:
            self.mic.set_recording(False)
            return
        self.mic.set_recording(False)
        self.state_label.setText("Working…")
        self.mode_label.setText("Transcribing")
        try:
            samples, sample_rate = self.recorder.stop()
        except SttError as exc:
            self.stt_hint.setText("Release to talk when transcription is ready.")
            self._set_overlay(MODE_STOPPED, str(exc), flash=False)
            self._update_status()
            self._add_message("error", str(exc))
            return
        if self.recorder.overflow:
            self._add_message(
                "system",
                "Recording reached the 3-minute limit; only the captured portion "
                "will be transcribed.",
            )
        self.transcriber.config = self.config.stt
        self._set_overlay(
            MODE_TRANSCRIBING,
            "Decoding with the local Whisper model…",
        )
        self._stt_thread = TranscribeThread(
            self.transcriber, samples, sample_rate, self
        )
        self._stt_thread.succeeded.connect(self._on_transcribed)
        self._stt_thread.failed.connect(self._on_transcription_failed)
        self._stt_thread.finished.connect(self._on_transcription_finished)
        self._stt_thread.start()

    def _on_transcribed(self, text: str) -> None:
        mode = self._capture_mode
        self._capture_mode = MODE_COMMAND
        reply_pin = self._reply_pin
        self._reply_pin = None
        self._add_message("user", text)
        if mode == MODE_DICTATION or reply_pin is not None:
            self._deliver_dictation(text, reply_pin)
        else:
            self._deliver_command(text)
        self._update_status()

    def _on_transcription_failed(self, message: str) -> None:
        self._log_event("command", "Transcription failed", message, status="failed")
        self._set_overlay(MODE_STOPPED, message, flash=False)
        self._add_message("error", message)

    def _on_transcription_finished(self) -> None:
        if self._stt_thread is not None:
            self._stt_thread.deleteLater()
            self._stt_thread = None

    def _toggle_recording(self) -> None:
        if self.recorder.active:
            self._stop_recording()
        else:
            self._start_recording(MODE_COMMAND)

    # -- voice deliveries -----------------------------------------------
    def _deliver_command(self, text: str) -> None:
        self._log_event("command", text)
        if not self.config.voice.auto_run_tasks:
            # Manual-review behaviour (kept for users who disable auto-run).
            self.command_input.setText(text)
            self.command_input.setFocus()
            self._add_message(
                "assistant",
                "Transcript ready. Review it in the command field, then press Run.",
            )
            return

        refs = app_refs(self.config.apps)
        plan = plan_from_text(text, refs)
        if not plan.ok:
            self._log_event("task", plan.label, plan.error, status="failed")
            self._set_overlay(MODE_STOPPED, plan.error, flash=False)
            self._add_message("error", plan.error)
            return
        self._add_message("assistant", f"Task planned: {plan.label}")
        self.run_task(plan, source="voice")

    def run_task(self, plan: TaskPlan, *, source: str = "manual") -> None:
        """Execute a task plan on the worker thread with overlay feedback."""
        if self._task_runner is not None and self._task_runner.isRunning():
            self._set_overlay(MODE_STOPPED, "Another task is already running.", flash=False)
            return
        if source == "voice":
            self._log_event("task", plan.label, detail="", status="running")
        executor = SystemStepExecutor(
            self.system_actions,
            self.text_bridge,
            app_start_wait_ms=self.config.voice.app_start_wait_ms,
            auto_send=self.config.voice.auto_send_messages,
        )
        runner = TaskRunner(
            plan,
            executor,
            self.config,
            storage=self.storage,
            parent=self,
        )
        self._pending_plan = plan
        self._task_runner = runner
        runner.step_started.connect(self._on_step_started)
        runner.step_finished.connect(self._on_step_finished)
        runner.step_failed.connect(self._on_step_failed)
        runner.succeeded.connect(self._on_task_succeeded)
        runner.failed.connect(self._on_task_failed)
        # The QThread is parented to this window (Qt owns the C++ object), so
        # dropping the Python reference while the last byte of run() is still
        # executing can never destroy a live thread. schedule the C++ cleanup
        # for after the thread has really finished.
        runner.finished.connect(runner.deleteLater)
        total = len(plan.steps)
        if self.overlay is not None:
            self.overlay.show_plan_steps([step.label for step in plan.steps])
            self.overlay.set_mode(MODE_WORKING, plan.label)
            self.overlay.show_pill()
        _ = total
        runner.start()

    def _on_step_started(self, index: int, label: str) -> None:
        if self.overlay is not None:
            self.overlay.begin_step(index, len(self._pending_plan.steps if self._pending_plan else []), label)
        self.state_label.setText(f"Step {index + 1}: {label}")

    def _on_step_finished(self, _index: int, detail: str) -> None:
        if self.overlay is not None:
            self.overlay.finish_step(_index, detail)
        self.state_label.setText("Ready")

    def _on_step_failed(self, index: int, label: str, message: str) -> None:
        _ = index, label
        if self.overlay is not None:
            self.overlay.fail_step(index, label, message)
            self.overlay.show_pill()

    def _on_task_succeeded(self, summary: str, steps: int) -> None:
        self._log_event("task", summary, f"{steps} steps completed")
        if self.overlay is not None:
            self.overlay.report_success(summary, steps)
        self._add_message("assistant", summary)
        self._task_runner = None
        self._pending_plan = None

    def _on_task_failed(self, message: str, index: int, label: str) -> None:
        self._log_event(
            "task",
            f"Stopped: {label}",
            f"Step {index + 1}: {message}",
            status="failed",
        )
        if self.overlay is not None:
            self.overlay.set_mode(
                MODE_STOPPED,
                f"Stopped at step [{index + 1}] {label}:\n{message}",
            )
            self.overlay.show_pill()
        self._add_message("error", f"Task stopped at step {index + 1} ({label}): {message}")
        self._task_runner = None

    def cancel_task(self) -> None:
        runner = self._task_runner
        if runner is not None:
            runner.cancel()
            if self.overlay is not None:
                self.overlay.set_mode(MODE_STOPPED, "Stopping the task…", flash=False)

    def retry_task(self) -> None:
        plan = self._pending_plan
        if plan is not None:
            self.run_task(plan, source="retry")

    def _deliver_dictation(self, text: str, reply_pin: MessagePin | None) -> None:
        try:
            title = self.text_bridge.type_and_send(
                text,
                auto_enter=self.config.voice.auto_send_messages,
            )
        except BridgeError as exc:
            self._log_event("dictation", text, str(exc), status="failed")
            self._set_overlay(MODE_STOPPED, str(exc), flash=False)
            self._add_message("error", f"Dictation could not be delivered: {exc}")
            return
        except Exception as exc:  # Defensive
            self._log_event("dictation", text, f"Unexpected: {exc}", status="failed")
            self._set_overlay(MODE_STOPPED, f"Dictation failed: {exc}", flash=False)
            self._add_message("error", f"Dictation failed: {exc}")
            return

        self._log_event("dictation", text, title)
        if self.overlay is not None:
            self.overlay.set_mode(
                MODE_SUCCESS,
                f"Dictated into {title}",
                auto_hide_ms=2600,
            )
            self.overlay.show_pill()
        self._add_message("assistant", f"Dictated into {title}")
        if reply_pin is not None:
            self._dismiss_pin(reply_pin)

    # -- overlay helper ---------------------------------------------------
    def _set_overlay(
        self, mode: str, detail: str = "", auto_hide_ms: int = 0, flash: bool = True
    ) -> None:
        if self.overlay is None:
            return
        self.overlay.set_mode(mode, detail, auto_hide_ms=auto_hide_ms)
        if flash:
            self.overlay.show_pill()

    # -- history -------------------------------------------------------
    def toggle_history(self) -> None:
        if self.history is None:
            self.history = HistoryWindow(self.storage, self.palette, parent=self)
            self.history.command_submitted.connect(self._submit_history_command)
        if self.history.isVisible():
            self.history.hide()
        else:
            self.history.refresh()
            self.history.show()
            self.history.raise_()
            self.history.activateWindow()
            self.history.focus_input()
            self._log_event("command", "Opened the history window")

    def _submit_history_command(self, text: str) -> None:
        self._log_event("command", text)
        refs = app_refs(self.config.apps)
        plan = plan_from_text(text, refs)
        if not plan.ok:
            self._log_event("task", plan.label, plan.error, status="failed")
            self._show_toast("Nixi", plan.error)
            return
        self.run_task(plan, source="history")

    # -- typed commands --------------------------------------------------
    def _submit_command(self) -> None:
        text = self.command_input.text().strip()
        if not text:
            return
        self.command_input.clear()
        self._add_message("user", text)
        try:
            response = self.core.handle(text)
        except StorageError as exc:
            self._add_message("error", f"Local storage error: {exc}")
            return
        self._add_message("error" if not response.ok else "assistant", response.message)
        self._after_response(response)
        self._log_event(
            "command",
            text,
            response.message[:180],
            status="ok" if response.ok else "failed",
        )
        self.refresh_history_if_open()

    def _after_response(self, response: Response) -> None:
        if response.requires_confirmation:
            if response.proposal is not None:
                self._confirm_proposal(response.proposal)
            return

        if response.kind.value == "timer":
            seconds = int(response.payload.get("seconds", 0))
            if seconds > 0:
                self._start_timer(seconds)
        elif response.kind.value == "teleprompter":
            self._open_teleprompter()
        elif response.kind.value == "draft":
            prompt = str(response.payload.get("prompt", ""))
            self._show_draft(prompt)
        elif response.kind.value == "note_add":
            self.notes_panel.refresh(response.payload.get("note_id"))
        elif response.kind.value == "todo_add":
            self.todos_panel.refresh()
        elif response.kind.value == "reminder_add":
            self.reminders_panel.refresh()

    def refresh_history_if_open(self) -> None:
        if self.history is not None and self.history.isVisible():
            self.history.refresh()

    def _start_timer(self, seconds: int) -> None:
        self._show_toast(
            "Timer started",
            f"Nixi will alert you in {seconds // 60} min {seconds % 60} sec."
            if seconds >= 60
            else f"Nixi will alert you in {seconds} seconds.",
        )
        QTimer.singleShot(seconds * 1000, WeakShot(self, "_timer_finished", seconds))

    def _timer_finished(self, seconds: int) -> None:
        if seconds >= 60:
            text = f"{seconds // 60} minute timer finished."
        else:
            text = f"{seconds} second timer finished."
        QApplication.beep()
        self._show_toast("Timer finished", text)
        self._add_message("assistant", text)

    # -- confirmations -------------------------------------------------
    def _confirm(self, title: str, detail: str, allow_label: str) -> bool:
        box = QMessageBox(self)
        box.setWindowTitle("Confirm system action")
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText(title)
        box.setInformativeText(detail)
        allow = box.addButton(allow_label, QMessageBox.ButtonRole.AcceptRole)
        cancel = box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel)
        box.exec()
        return box.clickedButton() is allow

    def _confirm_proposal(self, proposal: Proposal) -> None:
        if proposal.action == "open_app":
            if not self._confirm(proposal.title, proposal.detail, "Open once"):
                self._log_event(
                    "command",
                    "Opening was cancelled",
                    proposal.title,
                    status="failed",
                )
                self._add_message("system", "Opening the app was cancelled.")
                return
            try:
                result = self.system_actions.execute(proposal)
                self._log_event("task", result.message, "Opened once (confirmed)")
            except ActionError as exc:
                self._log_event("task", "Open failed", str(exc), status="failed")
                self._add_message("error", str(exc))
                return
            self._add_message("assistant", result.message)
            return

        if proposal.action == "screenshot":
            self._capture_screen(proposal)
            return

        self._add_message("error", "This action type is not confirmable in this build.")

    # -- screen / teleprompter ----------------------------------------
    def _request_screenshot(self) -> None:
        proposal = Proposal(
            action="screenshot",
            title="Capture the primary screen?",
            detail=(
                "Nixi will capture the primary screen once and save a PNG in "
                "the local data folder. Nothing is uploaded. This is the only time "
                "screen contents are read."
            ),
        )
        self._capture_screen(proposal)

    def _capture_screen(self, proposal: Proposal) -> None:
        if not self._confirm(proposal.title, proposal.detail, "Capture once"):
            self._add_message("system", "Screen capture was cancelled.")
            return
        screen = QApplication.primaryScreen()
        if screen is None:
            self._add_message("error", "No primary screen is available to capture.")
            return
        pixmap = screen.grabWindow(0)
        if pixmap.isNull():
            self._add_message("error", "The screen capture returned no image.")
            return
        self.paths.screenshots_dir.mkdir(parents=True, exist_ok=True)
        filename = "screen-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".png"
        target = self.paths.screenshots_dir / filename
        if not pixmap.save(str(target), "PNG"):
            self._add_message("error", f"Could not save the screenshot to {target}.")
            return
        self._add_message(
            "assistant",
            f"Screen captured once and saved locally to:\n{target}\n"
            "Use Privacy & data to review or clear exported files.",
        )
        self._show_toast("Screen captured", str(target))

    def _open_teleprompter(self) -> None:
        script = self.notes_panel.current_note_text().strip()
        if not script:
            self._add_message(
                "system",
                "Select or write a note first. The teleprompter only displays text "
                "you provide and never reads the screen.",
            )
            QMessageBox.information(
                self,
                "Select a note first",
                "Choose or write a note in the Notes tab, then open the teleprompter.",
            )
            return
        if self._teleprompter is not None:
            self._teleprompter.close()
        self._teleprompter = TeleprompterWindow(script)
        self._teleprompter.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._teleprompter.destroyed.connect(self._teleprompter_destroyed)
        self._teleprompter.show()
        self._teleprompter.raise_()
        self._teleprompter.activateWindow()
        self._add_message(
            "system", "Teleprompter opened with the selected note. Starting the scroll is manual."
        )

    def _teleprompter_destroyed(self) -> None:
        self._teleprompter = None

    # -- drafting ------------------------------------------------------
    def _open_draft(self) -> None:
        self._show_draft("")

    def _show_draft(self, prompt: str) -> None:
        ai = llm_status(self.config.llm)
        if not ai.configured:
            self._add_message(
                "error",
                "Local AI drafting is not configured. " + ai.detail,
            )
            return
        client = LocalLlmClient(self.config.llm)
        dialog = DraftDialog(client, initial_prompt=prompt, parent=self)
        dialog.exec()

    # -- settings / privacy -------------------------------------------
    def _open_settings(self) -> None:
        dialog = SettingsDialog(self.config, self.paths, self)
        if dialog.exec() != QDialog.DialogCode.Accepted or not dialog.saved:
            return
        theme_changed = dialog.config.theme != self.config.theme
        self.config = dialog.config
        self.core = AssistantCore(self.config, self.storage)
        self.system_actions = SystemActions(self.config)
        self.transcriber = FasterWhisperTranscriber(
            self.config.stt, self.paths.temp_dir
        )
        self.pin_button.setChecked(self.config.always_on_top)
        self._apply_window_flags()
        self.show()
        if theme_changed:
            self._apply_palette()
        else:
            self._update_theme_button()
        self._update_status()
        self.reminders_panel.refresh()
        self.hotkeys.stop()
        self._apply_hotkeys()
        self._restart_message_scanner()
        self._add_message("system", "Settings saved locally.")

    def _restart_message_scanner(self) -> None:
        timer = getattr(self, "_message_timer", None)
        if timer is not None:
            timer.stop()
        self._used_pin_titles.clear()
        self._start_message_scanner()

    def _open_privacy(self) -> None:
        dialog = PrivacyDialog(self.config, self.storage, self.paths, self)
        dialog.data_cleared.connect(self._on_data_cleared)
        dialog.exec()

    def _on_data_cleared(self, reset_settings: bool) -> None:
        if reset_settings:
            self.config = AssistantConfig()
            try:
                self.config.save(self.paths.config_path)
            except OSError:
                pass
            self.core = AssistantCore(self.config, self.storage)
            self.system_actions = SystemActions(self.config)
            self.transcriber = FasterWhisperTranscriber(
                self.config.stt, self.paths.temp_dir
            )
            self.pin_button.setChecked(self.config.always_on_top)
            self._apply_window_flags()
            self.show()
            self._apply_palette()
        self.notes_panel.refresh()
        self.todos_panel.refresh()
        self.reminders_panel.refresh()
        self._update_status()
        self._messages.clear()
        self._render_conversation()
        self._add_message(
            "system",
            "Local data was cleared."
            + (" Settings were reset to safe defaults." if reset_settings else ""),
        )

    # -- reminders -----------------------------------------------------
    def _check_reminders(self) -> None:
        try:
            due = self.storage.due_reminders()
        except StorageError:
            return
        changed = False
        for reminder in due:
            try:
                self.storage.mark_reminder_notified(reminder.id)
            except StorageError:
                continue
            changed = True
            QApplication.beep()
            self._show_toast("Reminder", reminder.text)
            self._add_message(
                "assistant", f"Reminder: {reminder.text} (due {reminder.due_at})"
            )
        if changed:
            self.reminders_panel.refresh()

    def _show_toast(self, title: str, message: str) -> None:
        toast = Toast(title, message, self.palette)
        self._toasts.append(toast)
        toast.destroyed.connect(lambda: self._forget_toast(toast))

    def _forget_toast(self, toast: Toast) -> None:
        if toast in self._toasts:
            self._toasts.remove(toast)

    # -- history events -------------------------------------------------
    def _log_event(
        self,
        kind: str,
        title: str,
        detail: str = "",
        *,
        status: str = "ok",
    ) -> None:
        if self._log_busy:
            return
        try:
            self.storage.add_event(kind, title, detail, status=status)
        except StorageError:
            pass
        self.refresh_history_if_open()

    # -- window lifecycle ---------------------------------------------
    def showEvent(self, event) -> None:  # noqa: ANN001
        super().showEvent(event)
        if self._positioned:
            return
        self._positioned = True
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        width = min(self.width(), max(470, area.width() - 40))
        height = min(self.height(), max(680, area.height() - 40))
        self.resize(width, height)
        self.move(
            area.right() - self.width() - 24,
            area.top() + max(20, (area.height() - self.height()) // 2),
        )

    def closeEvent(self, event) -> None:  # noqa: ANN001
        if self._stt_thread is not None and self._stt_thread.isRunning():
            QMessageBox.information(
                self,
                "Local transcription in progress",
                "Wait for the local transcription to finish before closing.",
            )
            event.ignore()
            return
        runner = self._task_runner
        if runner is not None:
            runner.cancel()
            # Never destroy the window (the thread's Qt parent) while the
            # worker is still running.
            runner.wait(3000)
        self._reminder_timer.stop()
        hotkey_timer = getattr(self, "_hotkey_timer", None)
        if hotkey_timer is not None:
            hotkey_timer.stop()
        message_timer = getattr(self, "_message_timer", None)
        if message_timer is not None:
            message_timer.stop()
        if self.recorder.active:
            self.recorder.cancel()
        if self._teleprompter is not None:
            self._teleprompter.close()
        for toast in list(self._toasts):
            toast.close()
        if self.history is not None:
            self.history.deleteLater()
            self.history = None
        if self.overlay is not None:
            self.overlay.deleteLater()
            self.overlay = None
        try:
            self.hotkeys.stop()
        except Exception:
            pass
        if not self._storage_closed:
            try:
                self.storage.close()
            except Exception:
                pass
            self._storage_closed = True
        super().closeEvent(event)
