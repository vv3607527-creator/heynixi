"""The animated working layer: a floating, always-on-top "pill".

States:

* ``listening``  — pulsing dots, red — voice is being recorded
* ``transcribing`` — amber dots — Whisper is decoding locally
* ``working``    — moving dots plus the live step list — a task is running
* ``success``    — green check + summary, fades out after a short pause
* ``stopped``    — red status with the failing step and a Retry button
* ``messages``   — message pins from WhatsApp/Slack/Teams appear as cards

The window never takes keyboard focus (WS_EX_NOACTIVATE on Windows), so
dictation and tasks keep typing into whatever app the user already has in
front. All animation is a light 60–140 ms QTimer repaint.
"""

from __future__ import annotations

import ctypes
import html as html_lib
import sys

from PySide6.QtCore import QPointF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from localvoice.messaging import MessagePin
from localvoice.ui.theme import ThemePalette

MODE_IDLE = "idle"
MODE_LISTENING = "listening"
MODE_TRANSCRIBING = "transcribing"
MODE_WORKING = "working"
MODE_SUCCESS = "success"
MODE_STOPPED = "stopped"

_CORNER_OFFSET = 18

MODE_TITLES = {
    MODE_IDLE: "",
    MODE_LISTENING: "Listening…",
    MODE_TRANSCRIBING: "Transcribing locally…",
    MODE_WORKING: "Working…",
    MODE_SUCCESS: "Done",
    MODE_STOPPED: "Stopped",
}


class AnimatedDots(QWidget):
    """Three dots cooking over time; frame-driven so tests can advance."""

    def __init__(self, palette: ThemePalette, parent: QWidget | None = None):
        super().__init__(parent)
        self._palette = palette
        self._t = 0.0
        self._tick = QTimer(self)
        self._tick.setInterval(80)
        self._tick.timeout.connect(self._advance)
        self.setFixedSize(46, 22)

    def start(self) -> None:
        self._tick.start()

    def stop(self) -> None:
        self._tick.stop()
        self._t = 0.0
        self.update()

    @property
    def running(self) -> bool:
        return self._tick.isActive()

    def _advance(self) -> None:
        self._t = (self._t + 0.14) % 1.0
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: ANN001
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        for i, offset in enumerate((0.0, 0.12, 0.24)):
            phase = (self._t + offset) % 1.0
            lift = max(0.0, 1.0 - abs(phase * 2 - 1)) * 7.0
            color = QColor(self._palette.accent)
            if i == 1:
                color = color.lighter(118)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            painter.drawEllipse(QPointF(9 + 14 * i, 15 - lift), 3.4, 3.4)
        painter.end()


class MessageCard(QFrame):
    """One unread chat card: source app, unread count, quick actions."""

    reply_requested = Signal(object)   # MessagePin
    focus_requested = Signal(object)   # MessagePin
    dismissed = Signal(object)         # MessagePin

    def __init__(self, pin: MessagePin, palette: ThemePalette, parent=None):
        super().__init__(parent)
        self.pin = pin
        self.setObjectName("MessageCard")
        self.setStyleSheet(
            "QFrame#MessageCard {"
            f" background: {palette.card};"
            f" border: 1px solid {palette.border};"
            " border-radius: 12px;"
            " }"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 9)
        layout.setSpacing(5)

        head = QHBoxLayout()
        head.setSpacing(6)
        head_label = QLabel(f"{pin.app_label} · {pin.unread} unread")
        head_label.setStyleSheet("font-weight: 700;")
        head.addWidget(head_label)
        head.addStretch(1)
        close = QPushButton("×")
        close.setProperty("role", "ghost")
        close.setFixedWidth(22)
        close.clicked.connect(lambda: self.dismissed.emit(self.pin))
        head.addWidget(close)
        layout.addLayout(head)

        if pin.channel:
            channel = QLabel(_snippet(pin.channel, 44))
            channel.setWordWrap(True)
            channel.setStyleSheet(f"color: {palette.muted}; font-size: 10px;")
            layout.addWidget(channel)

        # Underlying message evidence when available, title otherwise.
        message = pin.text.strip() or pin.title
        if pin.sender:
            message = f"{pin.sender}: {message}"
        snippet = QLabel(_snippet(message, 150))
        snippet.setWordWrap(True)
        snippet.setStyleSheet(f"font-size: 11px; color: {palette.muted};")
        layout.addWidget(snippet)

        actions = QHBoxLayout()
        actions.setSpacing(6)
        reply = QPushButton("Reply…")
        reply.setProperty("role", "primary")
        reply.clicked.connect(lambda: self.reply_requested.emit(self.pin))
        actions.addWidget(reply)
        focus = QPushButton("Show")
        focus.clicked.connect(lambda: self.focus_requested.emit(self.pin))
        actions.addWidget(focus)
        actions.addStretch(1)
        layout.addLayout(actions)


def _snippet(title: str, limit: int = 120) -> str:
    return title if len(title) <= limit else title[: limit - 1].rstrip() + "…"


class WorkingOverlay(QFrame):
    """The floating pill.

    The overlay is parented to the application window at runtime so its
    lifetime is deterministic (destroyed with the parent, never after the
    QApplication). Construct with ``corner`` to pick the screen corner.
    """

    retry_requested = Signal()
    stop_requested = Signal()
    mic_clicked = Signal()
    pin_reply = Signal(object)
    pin_focus = Signal(object)
    pin_dismiss = Signal(object)
    open_history = Signal()

    def __init__(
        self,
        palette: ThemePalette,
        *,
        corner: str = "top-right",
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setObjectName("WorkingOverlay")
        self._palette = palette
        self._corner = corner
        self._mode = MODE_IDLE
        self._detail = ""
        self._steps: list[str] = []
        self._pins: list[MessagePin] = []
        self.setFixedSize(320, 120)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

        flags = (
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)

        body = QFrame()
        body.setObjectName("OverlayBody")
        self._body = body
        outer.addWidget(body)

        layout = QVBoxLayout(body)
        layout.setContentsMargins(14, 10, 12, 11)
        layout.setSpacing(7)

        head = QHBoxLayout()
        head.setSpacing(8)
        self.dots = AnimatedDots(palette)
        head.addWidget(self.dots)
        self.state_label = QLabel()
        self.state_label.setStyleSheet("font-weight: 700; font-size: 13px;")
        head.addWidget(self.state_label, 1)

        self.history_button = QPushButton("History")
        self.history_button.setProperty("role", "ghost")
        self.history_button.clicked.connect(self.open_history.emit)
        head.addWidget(self.history_button)

        self.stop_button = QPushButton("Stop")
        self.stop_button.setProperty("role", "danger")
        self.stop_button.clicked.connect(self.stop_requested.emit)
        self.stop_button.setVisible(False)
        head.addWidget(self.stop_button)

        self.retry_button = QPushButton("Retry")
        self.retry_button.setProperty("role", "primary")
        self.retry_button.clicked.connect(self.retry_requested.emit)
        self.retry_button.setVisible(False)
        head.addWidget(self.retry_button)
        layout.addLayout(head)

        self.detail_label = QLabel()
        self.detail_label.setWordWrap(True)
        self.detail_label.setStyleSheet("font-size: 12px;")
        layout.addWidget(self.detail_label)

        self.steps_label = QLabel()
        self.steps_label.setWordWrap(True)
        self.steps_label.setStyleSheet(f"font-size: 11px; color: {palette.muted};")
        layout.addWidget(self.steps_label)

        self.cards_host = QWidget()
        cards_layout = QVBoxLayout(self.cards_host)
        cards_layout.setContentsMargins(0, 2, 0, 0)
        cards_layout.setSpacing(6)
        layout.addWidget(self.cards_host)

        self._autohide = QTimer(self)
        self._autohide.setSingleShot(True)
        self._autohide.timeout.connect(self.hide)

        self._hide_cards_later = QTimer(self)
        self._hide_cards_later.setSingleShot(True)
        self._hide_cards_later.timeout.connect(self._maybe_auto_hide_cards)

        # The body styling depends on mode; keep a neutral default.
        self._apply_mode(MODE_IDLE)
        self._position()

    # -- mode handling ---------------------------------------------------
    @property
    def mode(self) -> str:
        return self._mode

    def set_mode(
        self,
        mode: str,
        detail: str = "",
        *,
        auto_hide_ms: int = 0,
    ) -> None:
        self._apply_mode(mode)
        self._detail = detail
        self.detail_label.setText(detail)
        if auto_hide_ms > 0:
            self._autohide.start(auto_hide_ms)
        elif mode in (MODE_IDLE,):
            self._autohide.stop()

    def _apply_mode(self, mode: str) -> None:
        palette = self._palette
        self._mode = mode
        accent = palette.accent
        if mode == MODE_LISTENING:
            accent = palette.danger
        elif mode == MODE_TRANSCRIBING:
            accent = palette.warning
        elif mode == MODE_SUCCESS:
            accent = palette.success
        elif mode == MODE_STOPPED:
            accent = palette.danger

        self._body.setStyleSheet(
            "QFrame#OverlayBody {"
            f" background: {palette.card};"
            f" border: 2px solid {accent};"
            " border-radius: 16px;"
            " }"
        )
        title = MODE_TITLES.get(mode, "")
        self.state_label.setText(title)
        self.state_label.setStyleSheet(
            f"font-weight: 700; font-size: 13px; color: {accent};"
        )
        if mode in (MODE_LISTENING, MODE_TRANSCRIBING, MODE_WORKING):
            self.dots.start()
        else:
            self.dots.stop()

        self.stop_button.setVisible(mode == MODE_WORKING)
        self.retry_button.setVisible(mode == MODE_STOPPED)
        self.history_button.setText("Hide" if self.isVisible() else "History")

    # -- steps -----------------------------------------------------------
    def show_plan_steps(self, labels: list[str]) -> None:
        self._steps = list(labels)
        if labels:
            self.set_mode(
                MODE_WORKING,
                f"{len(labels)} step{'s' if len(labels) != 1 else ''} planned.",
            )
            self._render_steps()

    def _render_steps(self) -> None:
        if not self._steps:
            self.steps_label.setText("")
            return
        joined = html_lib.escape(" → ".join(self._steps))
        self.steps_label.setText(joined)

    def begin_step(self, index: int, total: int, label: str) -> None:
        esc = html_lib.escape(label)
        self.detail_label.setText(f"<b>[{index + 1}/{total}]</b> {esc}")

    def finish_step(self, index: int, detail: str) -> None:
        if index == len(self._steps) - 1:
            self._steps = []
            self._render_steps()
        if not isinstance(detail, str):
            detail = str(detail)
        self.set_mode(MODE_WORKING, detail)

    def fail_step(self, index: int, label: str, message: str) -> None:
        self._steps = []
        self._render_steps()
        self.set_mode(
            MODE_STOPPED,
            f"Stopped at step [{index + 1}]: {label}\n{message}",
        )
        self._position()

    def report_success(self, summary: str, steps: int) -> None:
        _ = steps
        self.set_mode(MODE_SUCCESS, summary, auto_hide_ms=2800)
        self._position()

    # -- message pins ------------------------------------------------------
    def set_pins(self, pins: list[MessagePin]) -> None:
        self._pins = list(pins)
        self._refresh_pins()

    def _refresh_pins(self) -> None:
        while self.cards_host.layout().count():
            item = self.cards_host.layout().takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        for pin in self._pins:
            card = MessageCard(pin, self._palette, self.cards_host)
            card.reply_requested.connect(self.pin_reply.emit)
            card.focus_requested.connect(self.pin_focus.emit)
            card.dismissed.connect(self.pin_dismiss.emit)
            self.cards_host.layout().addWidget(card)

        has_cards = bool(self._pins)
        self.cards_host.setVisible(has_cards)
        if has_cards and self._mode not in (
            MODE_WORKING,
            MODE_LISTENING,
            MODE_TRANSCRIBING,
        ):
            self.set_mode(MODE_IDLE, "New messages are waiting.")
        self._resize()

    def card_for_pin(self, pin: MessagePin | None) -> MessageCard | None:
        if pin is None:
            return None
        for index in range(self.cards_host.layout().count()):
            widget = self.cards_host.layout().itemAt(index).widget()
            if isinstance(widget, MessageCard) and widget.pin is pin:
                return widget
        return None

    def _maybe_auto_hide_cards(self) -> None:
        if not self._pins and self._mode == MODE_IDLE:
            self.hide()

    # -- geometry ----------------------------------------------------------
    def _position(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        margin = _CORNER_OFFSET
        if self._corner == "top-left":
            self.move(area.left() + margin, area.top() + margin)
        elif self._corner == "bottom-left":
            self.move(
                area.left() + margin,
                area.bottom() - self.height() - margin,
            )
        elif self._corner == "bottom-right":
            self.move(
                area.right() - self.width() - margin,
                area.bottom() - self.height() - margin,
            )
        else:
            self.move(
                area.right() - self.width() - margin,
                area.top() + margin,
            )

    def set_corner(self, corner: str) -> None:
        self._corner = corner
        self._position()

    def _resize(self) -> None:
        total = 0
        for index in range(self.cards_host.layout().count()):
            widget = self.cards_host.layout().itemAt(index).widget()
            if widget is not None:
                total += widget.sizeHint().height() + 6
        cards_height = total
        base = 118 if cards_height == 0 else max(96, 74 + int(cards_height) + 16)
        self.setFixedSize(self.width(), base)
        self._position()

    # -- window niceties -----------------------------------------------------
    def showEvent(self, event) -> None:  # noqa: ANN001
        super().showEvent(event)
        self._prevent_focus()
        self._position()
        self.history_button.setText("Hide")

    def hideEvent(self, event) -> None:  # noqa: ANN001
        super().hideEvent(event)
        self.history_button.setText("History")

    def show_pill(self) -> None:
        self._position()
        self.show()
        self.raise_()

    def toggle(self) -> None:
        if self.isVisible():
            self.hide()
        else:
            self.show_pill()

    def _prevent_focus(self) -> None:  # pragma: no cover - real desktop only
        if sys.platform != "win32":
            return
        try:
            hwnd = int(self.winId())
            GWL_EXSTYLE = -20
            WS_EX_NOACTIVATE = 0x08000000
            WS_EX_TOPMOST = 0x00000008
            user32 = ctypes.windll.user32
            # LONG_PTR is pointer-sized; default c_int restypes would
            # truncate style bits on x64.
            user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
            user32.GetWindowLongPtrW.argtypes = [ctypes.c_ssize_t, ctypes.c_int]
            user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
            user32.SetWindowLongPtrW.argtypes = [
                ctypes.c_ssize_t, ctypes.c_int, ctypes.c_ssize_t
            ]
            current = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
            user32.SetWindowLongPtrW(
                hwnd, GWL_EXSTYLE, current | WS_EX_NOACTIVATE | WS_EX_TOPMOST
            )
        except Exception:
            pass

    def paintEvent(self, _event) -> None:  # noqa: ANN001
        # The rounded translucent frame is painted by the #OverlayBody child;
        # nothing extra is needed here, but we must consume the event.
        pass
