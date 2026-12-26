"""Primary-screen selection for an explicitly requested local explanation."""

from PySide6.QtCore import QBuffer, QIODevice, QRect, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QDialog


class RegionPicker(QDialog):
    def __init__(self, desktop, geometry):
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setGeometry(geometry)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.desktop = desktop
        self.origin = None
        self.selection = QRect()
        self.trace = QPainterPath()
        self.freehand = False

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            self.reject()
            return
        self.origin = event.position().toPoint()
        self.trace = QPainterPath(event.position())
        self.freehand = False

    def mouseMoveEvent(self, event):
        if self.origin is not None:
            self.trace.lineTo(event.position())
            bounds = self.trace.boundingRect()
            distance = (self.origin - event.position().toPoint()).manhattanLength()
            self.freehand = min(bounds.width(), bounds.height()) > 8 and distance < max(
                12, (bounds.width() + bounds.height()) * 0.28
            )
            self.selection = (
                bounds.toAlignedRect()
                if self.freehand
                else QRect(self.origin, event.position().toPoint()).normalized()
            ) & self.rect()
            self.update()

    def mouseReleaseEvent(self, event):
        self.mouseMoveEvent(event)
        self.origin = None
        if min(self.selection.width(), self.selection.height()) >= 6:
            self.accept()

    def paintEvent(self, event):
        p = QPainter(self)
        p.drawPixmap(0, 0, self.desktop)
        p.fillRect(self.rect(), QColor(8, 10, 15, 136))
        if self.selection.isValid():
            p.save()
            if self.freehand:
                p.setClipPath(self.trace)
            else:
                p.setClipRect(self.selection)
            p.drawPixmap(0, 0, self.desktop)
            p.restore()
            p.setPen(QPen(QColor("#3882F6"), 2))
            p.drawPath(self.trace) if self.freehand else p.drawRect(self.selection)
            if not self.freehand:
                p.drawPath(self.trace)
        else:
            p.setPen(Qt.GlobalColor.white)
            p.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                "Circle an object or drag a box   ·   Esc to cancel",
            )
        p.end()

    def encoded(self):
        scale = self.desktop.devicePixelRatio()
        rect = self.selection
        area = QRect(*(round(x * scale) for x in (rect.x(), rect.y(), rect.width(), rect.height())))
        selected = self.desktop.copy(area)
        if self.freehand:
            clipped = QPixmap(selected.size())
            clipped.setDevicePixelRatio(scale)
            clipped.fill(QColor("#141518"))
            p = QPainter(clipped)
            p.setClipPath(self.trace.translated(-rect.x(), -rect.y()))
            p.drawPixmap(0, 0, selected)
            p.end()
            selected = clipped
        if max(selected.width(), selected.height()) > 1600:
            selected = selected.scaled(
                1600,
                1600,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        if not selected.save(buffer, "PNG"):
            return None
        return "data:image/png;base64," + bytes(buffer.data().toBase64()).decode("ascii")


def select_region():
    screen = QApplication.primaryScreen()
    if screen is None:
        return None
    desktop = screen.grabWindow(0)
    if desktop.isNull():
        return None
    picker = RegionPicker(desktop, screen.geometry())
    if picker.exec() == QDialog.DialogCode.Accepted:
        return picker.encoded()
    return None
