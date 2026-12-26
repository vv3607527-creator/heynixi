"""Small reusable widgets: the push-to-talk button, state pills, and toasts."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from localvoice.ui.qt_utils import WeakShot
from localvoice.ui.theme import ThemePalette


class MicButton(QWidget):
    """Hold-to-talk microphone. Clicking is always explicit; no wake word."""

    pressed = Signal()
    released = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(94, 94)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Push to talk")
        self.setToolTip("Hold to record. Release to transcribe locally.")
        self._recording = False
        self._hover = False
        self._available = True
        self._pulse = 0.0
        self._palette = ThemePalette(
            "light", "#eef1f5", "#ffffff", "#f7f8fa", "#f5f7fa", "#17202b",
            "#5d6b7c", "#d7dde6", "#2563eb", "#1d4ed8", "#e4edff",
            "#b42318", "#157347", "#9a6700",
        )
        self._timer = QTimer(self)
        self._timer.setInterval(60)
        self._timer.timeout.connect(self._advance_pulse)

    def set_palette_colors(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.update()

    def set_available(self, available: bool) -> None:
        self._available = available
        self.update()

    def set_recording(self, recording: bool) -> None:
        if self._recording == recording:
            return
        self._recording = recording
        if recording:
            self._timer.start()
        else:
            self._timer.stop()
            self._pulse = 0.0
        self.update()

    @property
    def recording(self) -> bool:
        return self._recording

    def _advance_pulse(self) -> None:
        self._pulse = (self._pulse + 0.12) % 1.0
        self.update()

    def mousePressEvent(self, event) -> None:  # noqa: ANN001
        if event.button() == Qt.MouseButton.LeftButton:
            self.setFocus()
            if not self._recording:
                self.pressed.emit()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: ANN001
        if event.button() == Qt.MouseButton.LeftButton:
            if self._recording:
                self.released.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: ANN001
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not event.isAutoRepeat() and not self._recording:
                self.pressed.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:  # noqa: ANN001
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not event.isAutoRepeat() and self._recording:
                self.released.emit()
            event.accept()
            return
        super().keyReleaseEvent(event)

    def enterEvent(self, event) -> None:  # noqa: ANN001
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: ANN001
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: ANN001
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        center = QPointF(self.width() / 2, self.height() / 2)
        radius = 36.0

        if self._recording:
            for offset, alpha in ((8.0, 45), (15.0, 20)):
                ring = QColor(self._palette.danger)
                ring.setAlpha(int(alpha * (1.0 - self._pulse * 0.6)))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(ring)
                ring_radius = radius + offset + self._pulse * 7
                painter.drawEllipse(center, ring_radius, ring_radius)

        color = QColor(self._palette.danger if self._recording else self._palette.accent)
        if not self._available:
            color = QColor(self._palette.muted)
        if self._hover and not self._recording:
            color = color.lighter(112)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(center, radius, radius)

        # Microphone glyph drawn with primitives (no image assets required).
        painter.setPen(
            QPen(QColor(self._palette.on_accent), 3.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        )
        painter.setBrush(QColor(self._palette.on_accent))
        capsule = QRectF(center.x() - 5.5, center.y() - 17, 11, 21)
        painter.drawRoundedRect(capsule, 5.5, 5.5)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawArc(
            QRectF(center.x() - 12, center.y() - 13, 24, 23), 180 * 16, 180 * 16
        )
        painter.drawLine(
            QPointF(center.x(), center.y() + 10),
            QPointF(center.x(), center.y() + 16),
        )
        painter.drawLine(
            QPointF(center.x() - 7, center.y() + 16),
            QPointF(center.x() + 7, center.y() + 16),
        )
        painter.end()


class StatePill(QLabel):
    def __init__(self, text: str = "", parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setProperty("role", "pill")
        self.setState("off")

    def setState(self, state: str, tooltip: str = "") -> None:  # noqa: N802
        self.setProperty("state", state)
        self.setToolTip(tooltip)
        self.style().unpolish(self)
        self.style().polish(self)


class Toast(QFrame):
    """Non-modal, auto-dismissing local notification used for reminders."""

    def __init__(
        self,
        title: str,
        message: str,
        palette: ThemePalette,
        timeout_ms: int = 10_000,
    ):
        super().__init__(None)
        self.setObjectName("Toast")
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setFixedWidth(340)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 11, 14, 12)
        outer.setSpacing(4)
        header = QHBoxLayout()
        header.setSpacing(8)
        title_label = QLabel(title)
        title_label.setStyleSheet("font-weight: 700;")
        header.addWidget(title_label, 1)
        close_button = QPushButton("×")
        close_button.setProperty("role", "ghost")
        close_button.setFixedWidth(26)
        close_button.clicked.connect(self.close)
        header.addWidget(close_button)
        outer.addLayout(header)
        body = QLabel(message)
        body.setWordWrap(True)
        body.setProperty("muted", "true")
        outer.addWidget(body)

        screen = QApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            self.adjustSize()
            self.move(
                area.right() - self.width() - 18,
                area.bottom() - self.height() - 18,
            )
        QTimer.singleShot(timeout_ms, WeakShot(self, "close"))
        self.show()

    def mousePressEvent(self, event) -> None:  # noqa: ANN001
        self.close()
        super().mousePressEvent(event)


def heading(text: str) -> QLabel:
    label = QLabel(text)
    label.setProperty("role", "title")
    return label


def muted(text: str = "") -> QLabel:
    label = QLabel(text)
    label.setProperty("muted", "true")
    label.setWordWrap(True)
    return label


def section(text: str) -> QLabel:
    label = QLabel(text.upper())
    label.setProperty("role", "section")
    return label
