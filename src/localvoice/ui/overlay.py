"""Persistent, non-activating voice notch and message cards."""

from __future__ import annotations

import ctypes
import math
import sys

from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QPointF,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import QColor, QPainter, QPen, QRegion
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from localvoice.config import SURFACES
from localvoice.ui.hologram import glass
from localvoice.messaging import MessagePin
from localvoice.ui.face import Eyes, icon_button, line_icon, notch_path
from localvoice.ui.notch_deck import NotchDeck, Ring, chip, clear_layout, label
from localvoice.ui.theme import ThemePalette, palette_for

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
        self.setFixedSize(28, 24)
        self.wave = False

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
        painter.setPen(Qt.PenStyle.NoPen)
        for i in range(5 if self.wave else 3):
            y = 0.5 + 0.5 * math.sin(self._t * math.tau - 1.9 * i)
            color = QColor("#F5F6F8")
            if self.wave:
                painter.setBrush(color)
                h = 6 + 16 * y
                painter.drawRoundedRect(QRectF(i * 6, 12 - h / 2, 3, h), 1.5, 1.5)
            else:
                color.setAlphaF(0.3 + 0.7 * y)
                painter.setBrush(color)
                painter.drawEllipse(QPointF(5 + 9 * i, 12), 2.5, 2.5)
        painter.end()


class MessageCard(QFrame):
    """One unread chat card: source app, unread count, quick actions."""

    reply_requested = Signal(object)  # MessagePin
    focus_requested = Signal(object)  # MessagePin
    dismissed = Signal(object)  # MessagePin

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
        close.setProperty("role", "quiet")
        close.setFixedSize(24, 24)
        close.clicked.connect(lambda: self.dismissed.emit(self.pin))
        head.addWidget(close)
        layout.addLayout(head)

        if pin.channel:
            channel = QLabel(_snippet(pin.channel, 44))
            channel.setTextFormat(Qt.TextFormat.PlainText)
            channel.setWordWrap(True)
            channel.setStyleSheet(f"color: {palette.muted}; font-size: 10px;")
            layout.addWidget(channel)

        # Underlying message evidence when available, title otherwise.
        message = pin.text.strip() or pin.title
        if pin.sender:
            message = f"{pin.sender}: {message}"
        snippet = QLabel(_snippet(message, 150))
        snippet.setTextFormat(Qt.TextFormat.PlainText)
        snippet.setWordWrap(True)
        snippet.setStyleSheet(f"font-size: 11px; color: {palette.muted};")
        layout.addWidget(snippet)

        actions = QHBoxLayout()
        actions.setSpacing(6)
        reply = QPushButton("Reply…")
        reply.setProperty("role", "primary")
        reply.clicked.connect(lambda: self.reply_requested.emit(self.pin))
        reply.setFixedHeight(28)
        actions.addWidget(reply)
        focus = QPushButton("Show")
        focus.clicked.connect(lambda: self.focus_requested.emit(self.pin))
        focus.setFixedHeight(28)
        actions.addWidget(focus)
        actions.addStretch(1)
        layout.addLayout(actions)


def _snippet(title: str, limit: int = 120) -> str:
    return title if len(title) <= limit else title[: limit - 1].rstrip() + "…"


class WorkingOverlay(QFrame):
    """Top-edge surface. Tool windows remain non-activating even during capture."""

    retry_requested = Signal()
    stop_requested = Signal()
    mic_clicked = Signal()
    pin_reply = Signal(object)
    pin_focus = Signal(object)
    pin_dismiss = Signal(object)
    open_history = Signal()
    action = Signal(str)

    def __init__(self, palette, *, corner="top-center", parent=None):
        super().__init__(parent)
        self.setObjectName("WorkingOverlay")
        self.setWindowTitle("Nixi — Notch")
        self._palette = palette_for("dark")
        self._corner = corner
        self.enabled = True
        self._mode = MODE_IDLE
        self._steps = []
        self._pins = []
        self._glass = False
        self._floating = None
        self._drag = None
        self._expanded = False
        self._retryable = False
        self._target = QSize(272, 48)
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAcceptDrops(True)
        self.setStyleSheet("""
            #WorkingOverlay #MessageCard QLabel { color:#F5F6F8; }
            #WorkingOverlay QFrame#NotchCard { background:#141518; border-radius:20px; }
            #WorkingOverlay QPushButton { color:#F5F6F8; background:#2A2C31; padding:0 11px;
                border:0; border-radius:14px; font-size:13px; font-weight:600; }
            #WorkingOverlay QPushButton[role=round] { padding:0; background:#1D1D1D; border-radius:17px; }
            #WorkingOverlay QPushButton[role=quiet] { padding:0; background:transparent; border-radius:12px; }
            #WorkingOverlay QPushButton[role=tile] { padding:0 4px; background:#1D1F23; font-size:11px; }
            #WorkingOverlay QPushButton[role=todo], #WorkingOverlay QPushButton[role=complete] {
                text-align:left; padding:0 8px; border-radius:8px; font-size:12px; background:#1D1F23; }
            #WorkingOverlay QPushButton[role=complete] { background:#193B2B; color:#A7ADB6; text-decoration:line-through; }
            #WorkingOverlay QPushButton[role=stop] { background:#D93630; }
            #WorkingOverlay QPushButton[role=primary], #WorkingOverlay QPushButton[role=blue] { background:#3882F6; }
            #WorkingOverlay QPushButton:hover, #WorkingOverlay QPushButton[role=quiet]:hover,
            #WorkingOverlay QPushButton[role=round]:hover { background:#41444D; }
            #WorkingOverlay QPushButton:pressed { background:#3882F6; }
            #WorkingOverlay QSlider::groove:horizontal { background:#2A2C31; height:4px; border-radius:2px; }
            #WorkingOverlay QSlider::sub-page:horizontal { background:white; }
            #WorkingOverlay QSlider::handle:horizontal { background:white; width:10px; margin:-3px 0; border-radius:5px; }
        """)
        self.deck = NotchDeck(self)
        self.deck.action.connect(self.action.emit)
        self.deck.hide()
        self.mini = QWidget(self)
        self.eyes = Eyes(98, 48)
        self.eyes.setParent(self.mini)
        self.eyes.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.state_label = label("", size=15, bold=True)
        self.detail_label = label("", size=12, color="#A7ADB6")
        self.steps_label = label("", size=12, color="#8E939C")
        self.indicator = QWidget(self.mini)
        row = QHBoxLayout(self.indicator)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        info = QVBoxLayout()
        info.setSpacing(0)
        info.setContentsMargins(0, 0, 0, 0)
        info.addWidget(self.state_label)
        info.addWidget(self.detail_label)
        row.addLayout(info, 1)
        self.ring = Ring(24)
        row.addWidget(self.ring)
        self.dots = AnimatedDots(self._palette)
        row.addWidget(self.dots)
        self.check = QLabel()
        self.check.setPixmap(line_icon("check", "#3882F6", 22).pixmap(22, 22))
        row.addWidget(self.check)
        self.stop_button = chip("Stop", self.stop_requested.emit, "stop")
        self.retry_button = chip("Retry", self.retry_requested.emit, "blue")
        self.dismiss_button = icon_button("close", "Dismiss", 24, quiet=True)
        self.dismiss_button.clicked.connect(self.collapse)
        for button in (self.stop_button, self.retry_button, self.dismiss_button):
            row.addWidget(button)
        self.cards_host = QWidget()
        layout = QVBoxLayout(self.cards_host)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.cards = QScrollArea(self)
        self.cards.setWidget(self.cards_host)
        self.cards.setWidgetResizable(True)
        self.cards.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.cards.setStyleSheet(
            "QScrollArea, QScrollArea > QWidget > QWidget {background:transparent;border:0}"
        )
        self.cards.hide()
        self._autohide = QTimer(self, singleShot=True)
        self._autohide.timeout.connect(self.collapse)
        self._leave = QTimer(self, singleShot=True)
        self._leave.timeout.connect(self._tuck)
        self._motion = QVariantAnimation(self)
        self._motion.setDuration(300)
        self._motion.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._motion.valueChanged.connect(self._size)
        self._motion.finished.connect(self._finish)
        self.setFixedSize(272, 48)
        self.set_mode(MODE_IDLE)

    @property
    def mode(self):
        return self._mode

    def configure(self, config):
        self.enabled = config.overlay.enabled
        self.deck.config = config.overlay
        self.deck.apps = [
            a.label
            for a in config.apps
            if a.enabled and (sys.platform in a.platforms or "all" in a.platforms)
        ]
        self.eyes.color = config.overlay.eye_color
        self.setWindowOpacity(config.overlay.opacity / 100)
        self.deck.card.setStyleSheet(
            "QFrame#NotchCard{background:rgba(25,30,40,146);border-radius:20px;}"
            if config.overlay.surface == "Glass"
            else ""
        )
        self._apply_glass()
        self.deck.configure()
        if config.overlay.corner != self._corner:
            self._corner = config.overlay.corner
            self._floating = None
        if self.enabled:
            self.collapse()
        else:
            self.hide()

    def set_mode(self, mode, detail="", *, auto_hide_ms=0):
        self._autohide.stop()
        self._leave.stop()
        self._mode = mode
        self._expanded = False
        self.eyes.mood = "session" if mode == MODE_IDLE and self.deck.session else mode
        self.deck.hide()
        self.cards.hide()
        self.mini.show()
        idle = mode == MODE_IDLE
        session = self.deck.session if idle else None
        self.ring.session = session
        self.ring.setVisible(session is not None)
        self.check.setVisible(mode == MODE_SUCCESS)
        self.stop_button.setVisible(
            mode in (MODE_WORKING, MODE_LISTENING)
            or bool(self.deck.voice_mode and mode == MODE_TRANSCRIBING)
        )
        self.stop_button.setText(
            "Done" if mode == MODE_LISTENING and not self.deck.voice_mode else "Stop"
        )
        self.retry_button.setVisible(mode == MODE_STOPPED and self._retryable)
        self.dismiss_button.setVisible(mode == MODE_STOPPED)
        busy = mode in (MODE_LISTENING, MODE_TRANSCRIBING, MODE_WORKING)
        self.dots.setVisible(busy)
        self.dots.wave = mode == MODE_LISTENING
        if busy:
            self.dots.start()
        else:
            self.dots.stop()
        self.indicator.setVisible(not idle or session is not None)
        self.detail_label.setVisible(mode in (MODE_STOPPED, MODE_WORKING))
        self.detail_label.setWordWrap(mode == MODE_STOPPED)
        self.detail_label.setText(detail)
        self.indicator.setToolTip(detail)
        title = MODE_TITLES[mode]
        if session:
            title = f"{session.kind}   {session.display}"
        elif mode in (MODE_SUCCESS, MODE_LISTENING):
            title = detail or title
        self.state_label.setText(
            self.state_label.fontMetrics().elidedText(
                title, Qt.TextElideMode.ElideRight, 310 if mode == MODE_SUCCESS else 210
            )
        )
        if idle:
            w = 272 if not session else 292
        elif mode == MODE_STOPPED:
            w = 512
        else:
            w = 472
        height = 48
        if mode == MODE_STOPPED:
            height = min(160, max(68, 38 + self.detail_label.heightForWidth(290)))
        self.mini.setFixedSize(w - 32, height)
        self.eyes.move((w - 130) // 2 if idle and not session else -15, (height - 48) // 2)
        self.indicator.setGeometry(74, 0, w - 122, height)
        self._resize_to(w, height)
        if auto_hide_ms:
            self._autohide.start(auto_hide_ms)
        elif mode == MODE_STOPPED:
            self._autohide.start(10000)

    def tick(self):
        session = self.deck.session
        if session is not None:
            self.deck.tick()
            if self._mode == MODE_IDLE and not self._expanded:
                self.state_label.setText(f"{session.kind}   {session.display}")
                self.ring.update()

    def expand(self, name="Home", *, timeout=0):
        if self._mode in (MODE_LISTENING, MODE_TRANSCRIBING, MODE_WORKING):
            return
        self._autohide.stop()
        self._leave.stop()
        self._mode = MODE_IDLE
        self._expanded = True
        self.mini.hide()
        self.deck.show_page(name)
        self.deck.show()
        extra = 0
        if self._pins and name == "Home":
            extra = min(360, self.cards_host.sizeHint().height() + 6)
            self.cards.setGeometry(26, self.deck.height() - 4, 540, extra - 6)
            self.cards.show()
        else:
            self.cards.hide()
        self._resize_to(592, self.deck.height() + extra)
        self.show_pill()
        if timeout:
            self._leave.start(timeout)

    def collapse(self):
        self.set_mode(MODE_IDLE)

    def _tuck(self):
        if self._expanded and not self.underMouse() and self._drag is None:
            self.collapse()

    def enterEvent(self, event):
        self._leave.stop()
        if self._mode == MODE_IDLE and not self._expanded:
            self.expand("Session" if self.deck.session else "Home")
        super().enterEvent(event)

    def leaveEvent(self, event):
        if self._expanded:
            self._leave.start(360)
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton:
            self.expand("Menu")
        elif event.button() == Qt.MouseButton.LeftButton:
            self._drag = event.globalPosition().toPoint(), self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if self._drag:
            start, origin = self._drag
            delta = event.globalPosition().toPoint() - start
            if delta.manhattanLength() > QApplication.startDragDistance():
                self._floating = origin + delta + QPoint(self.width() // 2, 0)
                self._mask_glass()
                self._position()
                self.update()

    def mouseReleaseEvent(self, event):
        if self._drag:
            distance = (event.globalPosition().toPoint() - self._drag[0]).manhattanLength()
            self._drag = None
            if distance < QApplication.startDragDistance():
                if self.mode == MODE_LISTENING:
                    self.mic_clicked.emit()
                elif self.mode == MODE_IDLE:
                    self.expand("Home" if self._expanded else "Menu")
            elif self.pos().y() <= self.screen().availableGeometry().top() + 8:
                self.dock()
            if not self.underMouse():
                self._leave.start(350)

    def dock(self):
        self._floating = None
        self._corner = "top-center"
        self._mask_glass()
        self.collapse()
        self._position()
        self.update()

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() or event.mimeData().hasText():
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
            self.expand("Shelf")

    def dragLeaveEvent(self, event):
        self._leave.start(500)

    def dropEvent(self, event):
        self.deck.receive(event.mimeData())
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()
        self._leave.start(3500)

    def show_plan_steps(self, labels):
        self._steps = list(labels)
        self._retryable = True
        self.steps_label.setText(" → ".join(labels))
        self.set_mode(MODE_WORKING, f"{len(labels)} steps")

    def begin_step(self, index, total, label):
        self.detail_label.setText(f"[{index + 1}/{total}] {label}")
        self.indicator.setToolTip(self.steps_label.text())

    def finish_step(self, index, detail):
        self.set_mode(MODE_WORKING, str(detail))

    def fail_step(self, index, label, message):
        self._retryable = True
        self.set_mode(MODE_STOPPED, f"Stopped at step [{index + 1}]: {label}\n{message}")

    def report_success(self, summary, steps):
        self._retryable = False
        self.set_mode(MODE_SUCCESS, summary, auto_hide_ms=2800)

    def set_pins(self, pins):
        self._pins = list(pins)
        clear_layout(self.cards_host.layout())
        for pin in self._pins:
            card = MessageCard(pin, self._palette, self.cards_host)
            card.reply_requested.connect(self.pin_reply.emit)
            card.focus_requested.connect(self.pin_focus.emit)
            card.dismissed.connect(self.pin_dismiss.emit)
            self.cards_host.layout().addWidget(card)
            card.show()
        if self._pins and self.mode == MODE_IDLE:
            self.expand("Home", timeout=7000)
        elif not self._pins:
            self.cards.hide()

    def card_for_pin(self, pin):
        layout = self.cards_host.layout()
        for index in range(layout.count()):
            card = layout.itemAt(index).widget()
            if card.pin is pin:
                return card
        return None

    def _maybe_auto_hide_cards(self):
        if not self._pins and self.mode == MODE_IDLE:
            self.collapse()

    def _resize_to(self, width, height):
        self._motion.stop()
        self._target = QSize(width, height)
        if not self.isVisible() or self.size() == self._target:
            self._finish()
            return
        self._motion.setEasingCurve(
            QEasingCurve.Type.OutBack if self._expanded else QEasingCurve.Type.OutCubic
        )
        if self._expanded:
            curve = self._motion.easingCurve()
            curve.setOvershoot(0.65)
            self._motion.setEasingCurve(curve)
        self._motion.setStartValue(self.size())
        self._motion.setEndValue(self._target)
        self._motion.start()

    def _finish(self):
        self._size(self._target)

    def _size(self, size):
        self.setFixedSize(size)
        self._mask_glass()
        for child in (self.deck, self.mini):
            child.move((size.width() - child.width()) // 2, 0)
        # Hide the controls during the narrow part of the transition.
        self.deck.setVisible(self._expanded and size.width() > 550 and size.height() > 135)
        self._position()
        self.update()

    def _position(self):
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        if self._floating is not None:
            area = (QApplication.screenAt(self._floating) or screen).availableGeometry()
            x = self._floating.x() - self.width() // 2
            y = self._floating.y()
        elif self._corner == "top-center":
            x, y = area.center().x() + 1 - self.width() // 2, area.top()
        else:
            x = area.left() + 12 if self._corner.endswith("left") else area.right() - self.width() - 12
            y = area.top() + 12 if self._corner.startswith("top") else area.bottom() - self.height() - 12
        self.move(
            max(area.left(), min(x, area.right() + 1 - self.width())),
            max(area.top(), min(y, area.bottom() + 1 - self.height())),
        )

    def showEvent(self, event):
        super().showEvent(event)
        self._prevent_focus()
        self._apply_glass()
        self._position()

    def show_pill(self):
        if self.enabled:
            self._position()
            self.show()
            self.raise_()

    def closeEvent(self, event):
        # Windows may close the tool directly when the workspace is tucked away.
        if self.parent() and not self.parent().isVisible():
            self.action.emit("Quit")
        super().closeEvent(event)

    def _outline(self):
        floating = (
            self._floating is not None
            or self._corner != "top-center"
            or self.deck.config.shape == "Capsule"
        )
        return notch_path(self.width(), self.height(), floating)

    def _mask_glass(self):
        if self._glass:
            self.setMask(QRegion(self._outline().toFillPolygon().toPolygon()))

    def _apply_glass(self):
        if self.deck.config.surface == "Glass" and self.isVisible():
            self._glass = glass(int(self.winId()), True)
            self._mask_glass()
        elif self._glass:
            glass(int(self.winId()), False)
            self._glass = False
            self.clearMask()
        self.update()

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
            user32.SetWindowLongPtrW.argtypes = [ctypes.c_ssize_t, ctypes.c_int, ctypes.c_ssize_t]
            current = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
            user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, current | WS_EX_NOACTIVATE | WS_EX_TOPMOST)
        except Exception:
            pass

    def paintEvent(self, _event) -> None:  # noqa: ANN001
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor(SURFACES.get(self.deck.config.surface, "#000000"))
        path = self._outline()
        if self.deck.config.surface == "Glass":
            color.setAlpha(132 if self._glass else 195)
            p.setPen(QPen(QColor(255, 255, 255, 80), 1.3))
            p.drawPath(path)
        p.fillPath(path, color)
        p.end()
