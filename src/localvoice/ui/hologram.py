"""Interactive 3D viewer with live desktop thumbnails via the Windows compositor."""

from __future__ import annotations

import ctypes as ct
from ctypes import wintypes as wt
from math import cos, isfinite, pi, sin, sqrt
import os
from pathlib import Path
import struct
import sys

from PySide6.QtCore import QPointF, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF, QRadialGradient
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QMessageBox, QPushButton, QWidget


def glass(hwnd: int, enabled: bool) -> bool:
    """Use the compositor when supported. Qt still draws a translucent fallback."""
    if sys.platform != "win32":
        return False

    class Accent(ct.Structure):
        _fields_ = [(name, wt.DWORD) for name in ("state", "flags", "color", "animation")]

    class Attribute(ct.Structure):
        _fields_ = [("key", ct.c_int), ("data", ct.c_void_p), ("size", ct.c_size_t)]

    try:
        accent = Accent(3 if enabled else 0, 0, 0, 0)
        data = Attribute(19, ct.addressof(accent), ct.sizeof(accent))
        return bool(ct.windll.user32.SetWindowCompositionAttribute(wt.HWND(hwnd), ct.byref(data)))
    except (AttributeError, OSError):
        return False


def mesh(path: Path | None = None):
    """Return normalized vertices and faces. Read only geometry, never material links."""
    vertices, faces = [], []
    if path is None:
        # A faceted icosphere around the assistant's eyes.
        phi = (1 + sqrt(5)) / 2
        for a in [-1, 1]:
            for b in [-phi, phi]:
                vertices += [(0, a, b), (a, b, 0), (b, 0, a)]

        def adjacent(i, j):
            return sum((a - b) ** 2 for a, b in zip(vertices[i], vertices[j])) < 4.01

        faces = [
            (i, j, k)
            for i in range(12)
            for j in range(i)
            for k in range(j)
            if adjacent(i, j) and adjacent(i, k) and adjacent(j, k)
        ]
        return [(x / 1.902, y / 1.902, z / 1.902) for x, y, z in vertices], faces
    if path.stat().st_size > 12_000_000:
        raise ValueError("Choose a mesh under 12 MB.")
    if path.suffix.lower() == ".obj":
        with path.open(encoding="utf8", errors="replace") as stream:
            for line in stream:
                parts = line.partition("#")[0].split()
                if not parts:
                    continue
                if parts[0] == "v":
                    vertices.append(tuple(map(float, parts[1:4])))
                elif parts[0] == "f":
                    ids = [int(p.split("/")[0]) for p in parts[1:]]
                    faces.append(
                        tuple(k - 1 if k > 0 else len(vertices) + k if k < 0 else -1 for k in ids)
                    )
                if len(vertices) > 150000 or len(faces) > 25000:
                    raise ValueError("Choose a mesh with up to 25,000 faces.")
    elif path.suffix.lower() == ".stl":
        data = path.read_bytes()
        if len(data) >= 84 and len(data) == 84 + 50 * struct.unpack_from("<I", data, 80)[0]:
            vertices = [
                struct.unpack_from("<3f", data, i + j)
                for i in range(96, len(data), 50)
                for j in (0, 12, 24)
            ]
        else:
            for line in data.decode("ascii", errors="ignore").splitlines():
                parts = line.split()
                if parts and parts[0] == "vertex":
                    vertices.append(tuple(map(float, parts[1:4])))
        faces = [(i, i + 1, i + 2) for i in range(0, len(vertices), 3)]
    if (
        not vertices
        or not faces
        or len(faces) > 25000
        or any(len(v) != 3 or not all(isfinite(x) and abs(x) < 1e16 for x in v) for v in vertices)
        or any(not 3 <= len(f) <= 128 or min(f) < 0 or max(f) >= len(vertices) for f in faces)
    ):
        raise ValueError("Choose a valid OBJ or STL with up to 25,000 faces.")
    center = [(min(axis) + max(axis)) / 2 for axis in zip(*vertices)]
    vertices = [tuple(x - c for x, c in zip(v, center)) for v in vertices]
    radius = max(sqrt(sum(x * x for x in v)) for v in vertices)
    if radius < 1e-15:
        raise ValueError("This model has no visible surface.")
    return [tuple(a / radius for a in v) for v in vertices], faces


class Thumbnail(ct.Structure):
    _fields_ = [
        ("flags", wt.DWORD),
        ("dest", wt.RECT),
        ("source", wt.RECT),
        ("opacity", ct.c_ubyte),
        ("visible", wt.BOOL),
        ("client", wt.BOOL),
    ]


def windows(target):
    if sys.platform != "win32":
        return []
    user, dwm = ct.windll.user32, ct.windll.dwmapi
    entries = []

    @ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def add(handle, _):
        hwnd = wt.HWND(handle)
        pid = wt.DWORD()
        user.GetWindowThreadProcessId(hwnd, ct.byref(pid))
        if pid.value == os.getpid() or not user.IsWindowVisible(hwnd) or user.IsIconic(hwnd):
            return True
        title = ct.create_unicode_buffer(240)
        if not user.GetWindowTextW(hwnd, title, len(title)) or title.value == "Program Manager":
            return True
        cloaked = wt.DWORD()
        dwm.DwmGetWindowAttribute(hwnd, 14, ct.byref(cloaked), 4)
        if cloaked.value or user.GetWindowLongW(hwnd, -20) & 0x80:
            return True
        thumb = wt.HANDLE()
        if dwm.DwmRegisterThumbnail(wt.HWND(target), hwnd, ct.byref(thumb)) == 0:
            sz = wt.SIZE()
            dwm.DwmQueryThumbnailSourceSize(thumb, ct.byref(sz))
            entries.append((hwnd, thumb, title.value, sz.cx / max(1, sz.cy)))
        return len(entries) < 8

    user.EnumWindows(add, 0)
    return entries


class Hologram(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Nixi · Hologram")
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.vertices, self.faces = mesh()
        self.default = True
        self.angle, self.pitch, self.orbit, self.zoom = 0.0, 0.15, 0.0, 1.0
        self.last = None
        self.regions = []
        self.entries = []
        self.bar = QWidget(self)
        layout = QHBoxLayout(self.bar)
        self.bar.setStyleSheet("""
          QPushButton{background:#262930;color:#f5f6f8;border-radius:17px;padding:8px 16px;border:0;}
          QPushButton:hover{background:#383e4a;}
          QPushButton:checked{background:#3882F6;}
        """)
        for title, callback in [
            ("Open 3D model", self.load),
            ("Windows", self.refresh),
            ("Rotate", self.animate),
            ("Reset", self.reset),
            ("Exit", self.close),
        ]:
            btn = QPushButton(title)
            btn.clicked.connect(callback)
            if title == "Rotate":
                self.rotate = btn
                btn.setCheckable(True)
                btn.setChecked(True)
            layout.addWidget(btn)
        self.bar.adjustSize()
        self.frame = QTimer(self, interval=33)
        self.frame.timeout.connect(self.step)

    def reset(self):
        self.vertices, self.faces = mesh()
        self.default = True
        self.angle, self.pitch, self.orbit, self.zoom = 0, 0.15, 0, 1
        self.update()

    def animate(self):
        self.frame.start() if self.rotate.isChecked() else self.frame.stop()

    def step(self):
        if self.last is None:
            self.angle += 0.009
            self.update()

    def load(self):
        name, _ = QFileDialog.getOpenFileName(self, "Open a model", "", "3D models (*.obj *.stl)")
        if name:
            try:
                self.vertices, self.faces = mesh(Path(name))
                self.default = False
                self.zoom = 1
                self.update()
            except (OSError, ValueError) as e:
                QMessageBox.warning(self, "Cannot open this model", str(e))

    def showEvent(self, event):
        self.animate()
        self.refresh()

    def release(self):
        for _, thumb, _, _ in self.entries:
            ct.windll.dwmapi.DwmUnregisterThumbnail(thumb)
        self.entries = []

    def hideEvent(self, event):
        self.frame.stop()
        self.release()

    def refresh(self):
        self.release()
        self.entries = windows(int(self.winId()))
        self.update()

    def resizeEvent(self, event):
        self.bar.move((self.width() - self.bar.width()) // 2, self.height() - self.bar.height() - 25)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        elif event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            self.orbit += (
                (-1 if event.key() == Qt.Key.Key_Left else 1) * 2 * pi / max(1, len(self.entries))
            )
            self.update()
        else:
            super().keyPressEvent(event)

    def wheelEvent(self, event):
        self.zoom = min(2.6, max(0.25, self.zoom * (1.12 if event.angleDelta().y() > 0 else 0.89)))
        self.update()

    def mousePressEvent(self, event):
        for rect, hwnd in self.regions:
            if rect.contains(event.position().toPoint()) and event.button() == Qt.MouseButton.LeftButton:
                self.close()
                ct.windll.user32.SetForegroundWindow(hwnd)
                return
        self.last = event.position()

    def mouseMoveEvent(self, event):
        if self.last is not None:
            d = event.position() - self.last
            self.last = event.position()
            if event.buttons() & Qt.MouseButton.RightButton:
                self.orbit += d.x() * 0.008
            else:
                self.angle += d.x() * 0.012
                self.pitch += d.y() * 0.012
            self.update()

    def mouseReleaseEvent(self, event):
        self.last = None

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        center = QPointF(w / 2, h * 0.48)
        r = min(h * 0.205, w * 0.14) * self.zoom
        bg = QRadialGradient(center, w * 0.57)
        bg.setColorAt(0, QColor("#142445"))
        bg.setColorAt(1, QColor("#08090D"))
        p.fillRect(self.rect(), bg)
        p.setPen(QPen(QColor("#283D61"), 1))
        for i in range(1, 5):
            p.drawEllipse(center, r * 1.25 + i * 13, r * 0.29 + i * 5)
        a, b = cos(self.angle), sin(self.angle)
        c, d = cos(self.pitch), sin(self.pitch)
        pts = []
        depth = []
        for x, y, z in self.vertices:
            x, z = a * x + b * z, a * z - b * x
            y, z = c * y - d * z, c * z + d * y
            scale = 4 * r / (4 - z)
            pts.append(center + QPointF(x * scale, -y * scale))
            depth.append(z)
        stride = max(1, len(self.faces) // 3000)
        faces = sorted(((sum(depth[k] for k in f) / len(f), f) for f in self.faces[::stride]))
        p.setPen(QPen(QColor(134, 193, 255, 160 if self.default else 98), 1.45 if self.default else 0.65))
        for z, f in faces:
            p.setBrush(QColor(51, 124, 247, int(30 + 24 * z)))
            p.drawPolygon(QPolygonF([pts[k] for k in f]))
        if self.default:
            from localvoice.ui.face import draw_eyes

            draw_eyes(p, center.x(), center.y(), r / 52, "#FFFFFF")
        p.setFont(QFont("Segoe UI", 12, QFont.Weight.DemiBold))
        p.setPen(QColor("#F5F6F8"))
        p.drawText(QRect(32, 23, w - 64, 30), Qt.AlignmentFlag.AlignLeft, "nixi    /    Hologram")
        p.setPen(QColor("#A9B8D3"))
        p.setFont(QFont("Segoe UI", 10))
        p.drawText(
            QRect(0, h - 110, w, 25),
            Qt.AlignmentFlag.AlignCenter,
            "Drag to rotate    ·    Scroll to zoom    ·    Right-drag to orbit windows    ·    Esc to exit",
        )
        self.regions = []
        for i, (hwnd, thumb, title, ratio) in enumerate(self.entries):
            t = self.orbit + 2 * pi * i / len(self.entries)
            tw = int(min(w * 0.20, h * 0.34))
            th = int(min(tw / max(0.3, ratio), h * 0.145))
            tw = int(min(tw, max(0.3, ratio) * th))
            rect = QRect(
                int(w / 2 + cos(t) * w * 0.352 - tw / 2),
                int(h * 0.466 + sin(t) * h * 0.295 - th / 2),
                tw,
                th,
            )
            self.regions.append((rect, hwnd))
            p.setBrush(QColor("#161A22"))
            p.setPen(QColor("#3C4658"))
            p.drawRoundedRect(rect.adjusted(-7, -7, 7, 28), 10, 10)
            p.setPen(QColor("#F5F6F8"))
            p.drawText(
                rect.x(),
                rect.bottom() + 19,
                p.fontMetrics().elidedText(title, Qt.TextElideMode.ElideRight, tw),
            )
            scaled = wt.RECT(
                *(
                    round(x * self.devicePixelRatioF())
                    for x in (rect.x(), rect.y(), rect.right() + 1, rect.bottom() + 1)
                )
            )
            props = Thumbnail(1 | 4 | 8, scaled, wt.RECT(), 255, True, False)
            ct.windll.dwmapi.DwmUpdateThumbnailProperties(thumb, ct.byref(props))
        p.end()
