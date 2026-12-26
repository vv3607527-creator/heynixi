"""Native notch artwork shared by the desktop surface, settings and app icon."""

from __future__ import annotations

import math
import time

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QPushButton, QWidget

# Simple 24-unit line art. Rasterize at high DPI so stroke widths stay consistent.
_PATHS = {
    "command": "M5 2l15 12-7 .3 3.5 6-3.5 1.6-3.6-6.5L5 20z",
    "dictate": "M8 5a4 4 0 0 1 8 0v7a4 4 0 1 1-8 0z M4 11v1a8 8 0 0 0 16 0v-1 M12 20v3",
    "write": "M3 21v-5L16 3l5 5L8 21z M13 6l5 5",
    "shelf": "M2 14l2-10h16l2 10v5H2z M2 14h6l1 2h6l1-2h6",
    "history": "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M12 6v6l4 3",
    "menu": "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
    "close": "M6 6l12 12 M6 18L18 6",
    "pin": "M8 3h8v7l3 4v1H5v-1l3-4z M12 15v7",
    "down": "M5 9l7 7 7-7",
    "next": "M5 5l11 7-11 7z M19 5v14",
    "prev": "M19 5L8 12l11 7z M5 5v14",
    "play": "M6 4l13 8-13 8z",
    "pause": "M8 5v14 M16 5v14",
    "stop": "M6 6h12v12H6z",
    "check": "M4 12l5 5 11-11",
    "timer": "M21 14a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M9 1h6 M12 5V1 M12 14l3-4",
    "back": "M14 5l-7 7 7 7",
    "send": "M12 20V4 M5 11l7-7 7 7",
    "plus": "M5 12h14 M12 5v14",
    "settings": "M3 7h4m6 0h8 M3 17h9m6 0h3 M13 7a3 3 0 1 1-6 0 3 3 0 1 1 6 0 M18 17a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
    "music": "M9 17V6l11-3v12 M9 17a3.5 3 0 1 1-7 0 3.5 3 0 1 1 7 0 M20 15a3.5 3 0 1 1-7 0 3.5 3 0 1 1 7 0",
}


def line_icon(key: str, color: str = "#F5F6F8", size: int = 18) -> QIcon:
    svg = (
        f'<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">'
        f'<path d="{_PATHS[key]}" stroke="{color}" stroke-width="1.8" fill="none" '
        'stroke-linecap="round" stroke-linejoin="round"/></svg>'
    )
    pixels = QPixmap(size * 3, size * 3)
    pixels.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixels)
    QSvgRenderer(svg.encode()).render(painter)
    painter.end()
    pixels.setDevicePixelRatio(3)
    return QIcon(pixels)


def icon_button(key: str, title: str, size: int = 34, *, quiet: bool = False) -> QPushButton:
    button = QPushButton()
    button.setFixedSize(size, size)
    button.setIcon(line_icon(key, "#959CA7" if quiet else "#F5F6F8"))
    button.setIconSize(QSize(17, 17) if quiet else QSize(18, 18))
    button.setAccessibleName(title)
    button.setToolTip(title)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setProperty("role", "quiet" if quiet else "round")
    return button


def notch_path(w: float, h: float, floating: bool = False) -> QPainterPath:
    path = QPainterPath()
    if floating:
        path.addRoundedRect(QRectF(16, 0, w - 32, h), 23, 23)
        return path
    r = 20 if h <= 48 else 22
    k = 0.552285
    path.moveTo(0, 0)
    path.lineTo(w, 0)
    path.cubicTo(w - 16 * k, 0, w - 16, 16 * (1 - k), w - 16, 16)
    path.lineTo(w - 16, h - r)
    path.cubicTo(w - 16, h - r * (1 - k), w - 16 - r * (1 - k), h, w - 16 - r, h)
    path.lineTo(16 + r, h)
    path.cubicTo(16 + r * (1 - k), h, 16, h - r * (1 - k), 16, h - r)
    path.lineTo(16, 16)
    path.cubicTo(16, 16 * (1 - k), 16 * k, 0, 0, 0)
    path.closeSubpath()
    return path


def draw_eyes(
    p: QPainter, cx: float, cy: float, scale: float, color: str, blink: float = 1, mood: str = "ready"
) -> None:
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate(cx, cy)
    p.scale(scale, scale)
    p.setPen(Qt.PenStyle.NoPen)
    for x in (-22, 22):
        halo = QRadialGradient(QPointF(x, 0), 22)
        halo.setColorAt(0, QColor("#33" + color[1:]))
        halo.setColorAt(1, QColor("#00" + color[1:]))
        p.setBrush(halo)
        p.drawEllipse(QPointF(x, 0), 22, 22)
        if mood == "success":
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(color), 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(QRectF(x - 7, -4, 14, 16), 20 * 16, 140 * 16)
            p.setPen(Qt.PenStyle.NoPen)
            continue
        height = (22 if mood == "listening" else 19) * blink
        gradient = QLinearGradient(0, -9, 0, 10)
        gradient.setColorAt(0, QColor(color))
        gradient.setColorAt(1, QColor("#E8EEF8" if color == "#FFFFFF" else color))
        p.setBrush(gradient)
        p.drawRoundedRect(QRectF(x - 6, -height / 2, 12, height), 6, min(6, height / 2))
    p.restore()


class Eyes(QWidget):
    clicked = Signal()

    def __init__(self, width=96, height=50, *, capsule=False, color="#FFFFFF"):
        super().__init__()
        self.setFixedSize(width, height)
        self.capsule = capsule
        self.color = color
        self.mood = "idle"
        self._tick = QTimer(self)
        self._tick.setInterval(45)
        self._tick.timeout.connect(self.update)

    def showEvent(self, event):
        self._tick.start()

    def hideEvent(self, event):
        self._tick.stop()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        if self.capsule:
            p.setBrush(QColor("#1C1D21" if self.capsule == "card" else "#000000"))
            p.setPen(QColor("#2A2C31" if self.capsule == "card" else "#000000"))
            p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), h / 2, h / 2)
            if self.capsule == "card":
                p.setPen(QColor("#F5F6F8"))
                p.drawLine(w // 4, h - 1, 3 * w // 4, h - 1)
        t = time.monotonic()
        delta = self.mapFromGlobal(QCursor.pos()) - self.rect().center()
        dx, dy = math.tanh(delta.x() / 400), math.tanh(delta.y() / 400)
        shift = 5 * math.sin(t * 5) if self.mood in ("working", "transcribing") else 5 * dx
        blink = min(1.0, max(0.14, abs(t % 4.9 - 2.5) * 10))
        scale = (
            min(w / 100, h / 50) * 0.68
            if self.capsule
            else (0.77 if self.mood != "idle" else min(w / 74, h / 48))
        )
        draw_eyes(
            p, w / 2 + shift * scale, h * 0.47 + 3 * dy * scale, scale, self.color, blink, self.mood
        )
        p.end()
