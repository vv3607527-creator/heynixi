"""Small interactive Windows-style backdrop used for the empty conversation."""

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath
from PySide6.QtWidgets import QLabel, QWidget

from localvoice.ui.face import Eyes, notch_path


class Welcome(QWidget):
    clicked = Signal()

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(155)
        self.setCursor(Qt.CursorShape.IBeamCursor)
        self.eyes = Eyes(74, 48)
        self.eyes.setParent(self)
        self.eyes.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.title = QLabel(self)
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setStyleSheet(
            "color:#101114; font-size:36px; font-weight:700; letter-spacing:-1.5px;"
        )
        self.subtitle = QLabel("Try “Set a timer for 10 minutes”", self)
        self.subtitle.setStyleSheet("color:#354E70; font-size:14px; font-weight:500;")

    def resizeEvent(self, event):
        self.eyes.move(self.width() // 2 - 37, 0)
        self.title.setGeometry(23, self.height() - 92, self.width() - 38, 48)
        self.subtitle.setGeometry(25, self.height() - 46, self.width() - 38, 23)

    def mouseReleaseEvent(self, event):
        self.clicked.emit()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, w, h), 18, 18)
        p.setClipPath(path)
        bg = QLinearGradient(0, 0, 0, h)
        bg.setColorAt(0, QColor("#DCE7F6"))
        bg.setColorAt(1, QColor("#C6D8EF"))
        p.fillPath(path, bg)
        p.setPen(Qt.PenStyle.NoPen)
        p.translate(w * 0.98, h * 1.05)
        p.rotate(-30)
        for i, color in enumerate(("#B5D0F9", "#92BAF7", "#6498EF", "#285BC4")):
            rx, ry = w * (0.46 - 0.066 * i), h * (0.63 - 0.114 * i)
            p.setBrush(QColor(color))
            p.drawEllipse(QRectF(-rx, -ry, 2 * rx, 2 * ry))
        p.resetTransform()
        p.translate((w - 272) / 2, 0)
        p.fillPath(notch_path(272, 48), QColor("#000000"))
        p.end()
