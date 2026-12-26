"""The History window: the full picture of everything Nixi did.

F9 opens it (global). It shows every command, dictation, task step and
message event with its timestamp and result, plus an input box so the user
can type a fresh command straight into the history ("chat with Nixi").
"""

from __future__ import annotations

import html as html_lib

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from localvoice.storage import Event, Storage
from localvoice.timeutil import format_local
from localvoice.ui.theme import ThemePalette

_KIND_LABELS = {
    "command": "COMMAND",
    "dictation": "DICTATION",
    "task": "TASK",
    "message": "MESSAGE",
}

_KIND_COLORS = {
    "command": ("accent",),
    "dictation": ("success",),
    "task": ("accent",),
    "message": ("warning",),
}


class HistoryWindow(QDialog):
    """Non-blocking tool window; F9 toggles it."""

    command_submitted = Signal(str)

    def __init__(self, storage: Storage, palette: ThemePalette, parent=None):
        super().__init__(parent)
        self.storage = storage
        self._palette = palette
        self.setWindowTitle("Nixi — History")
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self.setMinimumSize(480, 520)
        self.resize(520, 620)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(9)

        header = QHBoxLayout()
        title = QLabel("History")
        title.setStyleSheet("font-size: 16px; font-weight: 700;")
        header.addWidget(title)
        header.addStretch(1)
        self.count_label = QLabel()
        self.count_label.setStyleSheet(f"color: {palette.muted}; font-size: 11px;")
        header.addWidget(self.count_label)
        clear = QPushButton("Clear")
        clear.setProperty("role", "ghost")
        clear.setToolTip("Delete the local history entries")
        clear.clicked.connect(self.clear_history)
        header.addWidget(clear)
        close = QPushButton("✕")
        close.setProperty("role", "ghost")
        close.clicked.connect(self.close)
        header.addWidget(close)
        root.addLayout(header)

        self.view = QTextEdit()
        self.view.setObjectName("Conversation")
        self.view.setReadOnly(True)
        root.addWidget(self.view, 1)

        input_row = QHBoxLayout()
        input_row.setSpacing(6)
        self.input = QLineEdit()
        self.input.setPlaceholderText("Type a task — e.g. open chrome and search for news")
        self.input.returnPressed.connect(self._submit)
        input_row.addWidget(self.input, 1)
        send = QPushButton("Run")
        send.setProperty("role", "primary")
        send.clicked.connect(self._submit)
        input_row.addWidget(send)
        root.addLayout(input_row)

        self.refresh()

    # -- data ------------------------------------------------------------
    def refresh(self) -> None:
        try:
            events = self.storage.list_events(limit=400)
        except Exception:
            events = []
        self._events = events
        self.count_label.setText(f"{len(events)} entries")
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
                f"<span style='color:{self._palette.muted}; font-size:10px;'>{when}</span> "
                f"<span style='color:{color}; font-size:10px; font-weight:700;'>{label}</span> "
                f"<span style='color:{status_color}; font-size:10px;'>{mark}</span><br>"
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
        self.command_submitted.emit(text)

    # -- behaviour ---------------------------------------------------------
    def showEvent(self, event) -> None:  # noqa: ANN001
        super().showEvent(event)
        self.refresh()

    def reject(self) -> None:  # Esc and the close button behave like a toggle
        self.hide()


__all__ = ["HistoryWindow", "Event"]
