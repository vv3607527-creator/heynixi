"""Optional one-shot Claude Code PermissionRequest hook. No tools are executed here."""

from __future__ import annotations
import ctypes
import json
import os
import sys
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)
from localvoice.ui.face import Eyes


def review(payload):
    if not isinstance(payload, dict) or payload.get("hook_event_name") != "PermissionRequest":
        return 0
    tool = payload.get("tool_name")
    data = payload.get("tool_input")
    if not isinstance(tool, str) or not isinstance(data, dict):
        return 0
    dialog = QDialog()
    dialog.setWindowTitle("Nixi · Claude Code permission")
    dialog.setWindowFlags(
        Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
    )
    dialog.setStyleSheet("""
        QDialog{background:#000;color:#f5f6f8;}
        QLabel{color:#f5f6f8;font:600 15px 'Segoe UI';}
        QPlainTextEdit{background:#141518;color:#f5f6f8;border:0;border-radius:16px;padding:12px;font:13px 'Consolas';}
        QPushButton{background:#2a2c31;color:white;border:0;border-radius:15px;padding:7px 16px;font:600 13px 'Segoe UI';}
        QPushButton:hover{background:#464951;}
        QPushButton#approve{background:#3882F6;}
    """)
    dialog.resize(570, 356)
    dialog.move(QApplication.primaryScreen().availableGeometry().center().x() - 285, 0)
    layout = QVBoxLayout(dialog)
    head = QHBoxLayout()
    head.addWidget(Eyes(68, 38))
    head.addWidget(QLabel("Claude Code requests permission"))
    head.addStretch()
    layout.addLayout(head)
    text = QPlainTextEdit()
    text.setReadOnly(True)
    text.setPlainText(
        json.dumps(
            {"tool": tool, "folder": payload.get("cwd", ""), "input": data}, indent=2, ensure_ascii=True
        )
    )
    layout.addWidget(text)
    actions = QHBoxLayout()
    actions.addStretch()
    for title, code in [("Ask in Claude", 0), ("Deny", 41), ("Allow once", 40)]:
        button = QPushButton(title)
        button.setAutoDefault(False)
        if code == 40:
            button.setObjectName("approve")
        button.clicked.connect(lambda _, choice=code: dialog.done(choice))
        actions.addWidget(button)
    layout.addLayout(actions)
    QTimer.singleShot(90000, dialog, dialog.reject)
    return dialog.exec()


def main():
    try:
        if sys.platform != "win32":
            return 0
        import msvcrt

        get_input = ctypes.windll.kernel32.GetStdHandle
        get_input.restype = ctypes.c_void_p
        handle = get_input(-10)
        if not handle or ctypes.windll.kernel32.GetFileType(ctypes.c_void_p(handle)) != 3:
            return 0
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
        with os.fdopen(fd, "rb") as stream:
            data = stream.read(65537)
        if len(data) > 65536:
            return 0
        return review(json.loads(data.decode("utf-8-sig")))
    except Exception:
        # Missing/malformed input leaves the normal permission prompt in place.
        return 0
