"""Render the same Qt capsule artwork as the application at Windows icon sizes."""
from pathlib import Path
import struct

from PySide6.QtCore import QBuffer, QIODevice, QRectF, Qt
from PySide6.QtGui import QImage, QPainter, QColor

from localvoice.ui.face import draw_eyes


def render(size):
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size / 256, size / 256)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#000000"))
    p.drawRoundedRect(QRectF(0, 60, 256, 136), 68, 68)
    draw_eyes(p, 128, 125, 2, "#FFFFFF")
    p.end()
    data = QBuffer()
    data.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(data, "PNG")
    return bytes(data.data())


def main():
    assets = Path(__file__).resolve().parents[1] / "src" / "localvoice" / "assets"
    sizes = (16, 24, 32, 48, 64, 128, 256)
    header = struct.pack("<HHH", 0, 1, len(sizes))
    pixels = bytearray()
    for size in sizes:
        png = render(size)
        offset = 6 + len(sizes)*16 + len(pixels)
        header += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(png), offset)
        pixels += png
    (assets / "localvoice.png").write_bytes(png)
    (assets / "localvoice.ico").write_bytes(header + pixels)


if __name__ == "__main__":
    main()
