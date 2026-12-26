"""The History window: the full picture of everything Nixi did.

F9 opens it (global). It shows every command, dictation, task step and
message event with its timestamp and result, plus an input box so the user
can type a fresh command straight into the history ("chat with Nixi").
"""

from __future__ import annotations

import html as html_lib

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

from localvoice.storage import Event, Storage
from localvoice.timeutil import format_local
from localvoice.ui.face import Eyes, icon_button
from localvoice.ui.theme import ThemePalette

_KIND_LABELS = {
    "command": "COMMAND",
    "dictation": "DICTATION",
    "task": "TASK",
    "message": "MESSAGE",
}


class HistoryWindow(QDialog):
    """Non-blocking tool window; F9 toggles it."""

    command_submitted = Signal(str)

    def __init__(self, storage: Storage, palette: ThemePalette, parent=None):
        super().__init__(parent)
        self.storage = storage
        self._palette = palette
        self.setWindowTitle("Nixi — History")
        self.setWindowFlags(
            Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(560)
        self.setStyleSheet("""
            QFrame#Prompt { background:#000; border-radius:25px; }
            QFrame#Prompt QLineEdit { background:#141518; border:none; color:#F5F6F8;
                border-radius:20px; font-size:15px; padding:0 16px; }
            QFrame#Prompt QPushButton { color:#C9CCD2; background:#212226;
                border:none; border-radius:16px; padding:0 12px; }
            QFrame#Prompt QPushButton[role=quiet] { padding:0; background:transparent; }
            QFrame#Prompt QPushButton[role=round] { padding:0; background:#3882F6; border-radius:18px; }
            QFrame#Prompt QPushButton:hover { background:#313338; }
            QFrame#Prompt QPushButton:focus { border:1px solid #3882F6; }
            QFrame#Prompt QTextEdit { border-radius:16px; padding:12px; }
        """)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        frame = QFrame()
        frame.setObjectName("Prompt")
        outer.addWidget(frame)
        root = QVBoxLayout(frame)
        root.setContentsMargins(12, 11, 12, 12)
        root.setSpacing(10)
        header = QHBoxLayout()
        header.setSpacing(8)
        self.face = Eyes(62, 34, capsule=True)
        header.addWidget(self.face)
        self.input = QLineEdit()
        self.input.setPlaceholderText("Type a command…")
        self.input.setFixedHeight(40)
        self.input.returnPressed.connect(self._submit)
        header.addWidget(self.input, 1)
        send = icon_button("send", "Run command", 36)
        send.clicked.connect(self._submit)
        header.addWidget(send)
        self.toggle = icon_button("history", "Show or hide history", 30, quiet=True)
        self.toggle.clicked.connect(self.toggle_list)
        header.addWidget(self.toggle)
        close = icon_button("close", "Close", 26, quiet=True)
        close.clicked.connect(self.hide)
        header.addWidget(close)
        for b in (send, self.toggle, close):
            b.setAutoDefault(False)
        root.addLayout(header)
        self.panel = QFrame()
        body = QVBoxLayout(self.panel)
        body.setContentsMargins(0, 0, 0, 0)
        info = QHBoxLayout()
        self.count_label = QLabel()
        self.count_label.setStyleSheet("color:#C9CCD2; font-size:13px; padding-left:10px;")
        info.addWidget(self.count_label)
        info.addStretch()
        clear = QPushButton("Clear history")
        clear.setAutoDefault(False)
        clear.setFixedHeight(32)
        clear.clicked.connect(self._confirm_clear)
        info.addWidget(clear)
        body.addLayout(info)
        self.view = QTextEdit()
        self.view.setObjectName("Conversation")
        self.view.setReadOnly(True)
        body.addWidget(self.view, 1)
        root.addWidget(self.panel, 1)
        self.panel.hide()
        self.setFixedHeight(63)
        self.refresh()

    def toggle_list(self):
        show = self.panel.isHidden()
        self.panel.setVisible(show)
        self.setFixedHeight(min(500, self.screen().availableGeometry().height() - 110) if show else 63)
        self.focus_input()

    # -- data ------------------------------------------------------------
    def refresh(self) -> None:
        try:
            events = self.storage.list_events(limit=400)
        except Exception:
            events = []
        self._events = events
        self.count_label.setText(f"History    ·    {len(events)} entries")
        colors = {
            "command": self._palette.accent,
            "dictation": self._palette.success,
            "task": self._palette.accent,
            "message": self._palette.warning,
        }
        statuses = {"ok": "✓", "failed": "✗", "running": "•"}
        parts: list[str] = []
        for event in events:
            color = colors.get(event.kind, self._palette.text)
            label = _KIND_LABELS.get(event.kind, event.kind.upper())
            mark = statuses.get(event.status, "✓")
            safe_title = html_lib.escape(event.title)
            safe_detail = html_lib.escape(event.detail)
            when = html_lib.escape(format_local(event.created_at))
            status_color = (
                self._palette.danger
                if event.status == "failed"
                else (color if event.status == "ok" else self._palette.muted)
            )
            parts.append(
                "<div style='margin-top: 6px;'>"
                f"<span style='color:{self._palette.muted}; font-size:11px;'>{when}</span> "
                f"<span style='color:{color}; font-size:11px; font-weight:700;'>{label}</span> "
                f"<span style='color:{status_color}; font-size:11px;'>{mark}</span><br>"
                f"<span style='color:{self._palette.text};'>{safe_title}</span>"
                + (
                    f"<br><span style='color:{self._palette.muted}; font-size:11px;'>{safe_detail}</span>"
                    if safe_detail
                    else ""
                )
                + "</div>"
            )
        if not parts:
            parts.append(
                f"<span style='color:{self._palette.muted};'>"
                "Nothing yet. Dictate or run a task and it will be logged here "
                "locally.</span>"
            )
        self.view.setHtml("".join(parts))

    def _confirm_clear(self):
        answer = QMessageBox.question(
            self,
            "Clear history?",
            "Delete all local history entries?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.clear_history()

    def clear_history(self) -> None:
        try:
            self.storage.clear_events()
        except Exception:
            pass
        self.refresh()

    def focus_input(self) -> None:
        self.input.setFocus()

    def _submit(self) -> None:
        text = self.input.text().strip()
        if not text:
            return
        self.input.clear()
        self.hide()
        self.command_submitted.emit(text)

    # -- behaviour ---------------------------------------------------------
    def showEvent(self, event) -> None:  # noqa: ANN001
        super().showEvent(event)
        screen = QApplication.primaryScreen().availableGeometry()
        self.move(screen.center().x() - self.width() // 2, screen.top() + 72)
        self.refresh()

    def reject(self) -> None:  # Esc and the close button behave like a toggle
        self.hide()


__all__ = ["HistoryWindow", "Event"]
