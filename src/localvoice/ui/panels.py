"""Notes, todos, and reminders panels backed by local SQLite."""

from __future__ import annotations

from datetime import datetime, timedelta

from PySide6.QtCore import QDateTime, Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QDateTimeEdit,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from localvoice.storage import Storage, StorageError
from localvoice.timeutil import format_local, to_iso_utc
from localvoice.ui.qt_utils import WeakShot
from localvoice.ui.widgets import muted, section


class NotesPanel(QWidget):
    def __init__(self, storage: Storage, parent: QWidget | None = None):
        super().__init__(parent)
        self.storage = storage
        self._current_id: int | None = None
        self._loading = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 4, 2, 2)
        layout.setSpacing(6)

        top = QHBoxLayout()
        top.addWidget(section("Notes"))
        top.addStretch(1)
        self.new_button = QPushButton("New")
        self.new_button.setProperty("role", "ghost")
        self.new_button.clicked.connect(self.new_note)
        top.addWidget(self.new_button)
        layout.addLayout(top)

        self.note_list = QListWidget()
        self.note_list.setMaximumHeight(96)
        self.note_list.currentItemChanged.connect(self._load_selected)
        layout.addWidget(self.note_list)

        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("Title (optional)")
        layout.addWidget(self.title_edit)

        self.body_edit = QPlainTextEdit()
        self.body_edit.setPlaceholderText("Write a local note…")
        self.body_edit.setMinimumHeight(100)
        layout.addWidget(self.body_edit)

        actions = QHBoxLayout()
        self.save_button = QPushButton("Save note")
        self.save_button.setProperty("role", "primary")
        self.save_button.clicked.connect(self.save_note)
        actions.addWidget(self.save_button)
        self.delete_button = QPushButton("Delete")
        self.delete_button.setProperty("role", "danger")
        self.delete_button.clicked.connect(self.delete_note)
        actions.addWidget(self.delete_button)
        self.status = muted("")
        actions.addWidget(self.status, 1)
        layout.addLayout(actions)

        self.refresh()

    def _clear_status(self) -> None:
        self.status.setText("")

    def refresh(self, select_id: int | None = None) -> None:
        if select_id is None:
            select_id = self._current_id
        self._loading = True
        self.note_list.clear()
        notes = self.storage.list_notes()
        for note in notes:
            item = QListWidgetItem(f"{note.title}    ·    {format_local(note.updated_at)}")
            item.setData(Qt.ItemDataRole.UserRole, note.id)
            item.setToolTip(note.body[:400])
            self.note_list.addItem(item)
            if note.id == select_id:
                self.note_list.setCurrentItem(item)
        self._loading = False
        if notes and (select_id is None or not any(n.id == select_id for n in notes)):
            self.note_list.setCurrentRow(0)
        elif not notes:
            self._current_id = None
            self.title_edit.clear()
            self.body_edit.clear()

    def _load_selected(self, current: QListWidgetItem | None, _previous=None) -> None:  # noqa: ANN001
        if self._loading or current is None:
            return
        note_id = current.data(Qt.ItemDataRole.UserRole)
        note = self.storage.get_note(int(note_id))
        if note is None:
            return
        self._current_id = note.id
        self.title_edit.setText(note.title)
        self.body_edit.setPlainText(note.body)
        self.status.setText("")

    def new_note(self) -> None:
        self._current_id = None
        self.note_list.clearSelection()
        self.title_edit.clear()
        self.body_edit.clear()
        self.title_edit.setFocus()
        self.status.setText("New note")

    def save_note(self) -> None:
        try:
            if self._current_id is None:
                note = self.storage.add_note(
                    self.body_edit.toPlainText(), self.title_edit.text()
                )
                self._current_id = note.id
            else:
                note = self.storage.update_note(
                    self._current_id,
                    self.body_edit.toPlainText(),
                    self.title_edit.text(),
                )
        except StorageError as exc:
            QMessageBox.warning(self, "Note not saved", str(exc))
            return
        self.title_edit.setText(note.title)
        self.refresh(select_id=note.id)
        self.status.setText("Saved locally")
        QTimer.singleShot(2500, WeakShot(self, "_clear_status"))

    def delete_note(self) -> None:
        if self._current_id is None:
            return
        answer = QMessageBox.question(
            self,
            "Delete note?",
            "This note will be removed from the local database. Continue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.storage.delete_note(self._current_id)
        self._current_id = None
        self.title_edit.clear()
        self.body_edit.clear()
        self.refresh()

    def current_note_text(self) -> str:
        if self.body_edit.toPlainText().strip():
            return self.body_edit.toPlainText()
        return ""


class TodosPanel(QWidget):
    def __init__(self, storage: Storage, parent: QWidget | None = None):
        super().__init__(parent)
        self.storage = storage
        self._loading = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 4, 2, 2)
        layout.setSpacing(6)

        top = QHBoxLayout()
        top.addWidget(section("To-dos"))
        top.addStretch(1)
        self.show_done = QCheckBox("Show completed")
        self.show_done.setChecked(True)
        self.show_done.toggled.connect(lambda _checked: self.refresh())
        top.addWidget(self.show_done)
        layout.addLayout(top)

        add_row = QHBoxLayout()
        self.input = QLineEdit()
        self.input.setPlaceholderText("Add a to-do…")
        self.input.returnPressed.connect(self.add_todo)
        add_row.addWidget(self.input, 1)
        self.add_button = QPushButton("Add")
        self.add_button.setProperty("role", "primary")
        self.add_button.clicked.connect(self.add_todo)
        add_row.addWidget(self.add_button)
        layout.addLayout(add_row)

        self.list = QListWidget()
        self.list.itemChanged.connect(self._toggle_done)
        layout.addWidget(self.list, 1)

        bottom = QHBoxLayout()
        self.count_label = muted("")
        bottom.addWidget(self.count_label, 1)
        self.delete_button = QPushButton("Delete selected")
        self.delete_button.setProperty("role", "danger")
        self.delete_button.clicked.connect(self.delete_todo)
        bottom.addWidget(self.delete_button)
        layout.addLayout(bottom)

        self.refresh()

    def refresh(self) -> None:
        selected_id = self._selected_id()
        self._loading = True
        self.list.clear()
        todos = self.storage.list_todos(include_done=self.show_done.isChecked())
        for todo in todos:
            label = ("✓  " if todo.done else "○  ") + todo.text
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, todo.id)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                Qt.CheckState.Checked if todo.done else Qt.CheckState.Unchecked
            )
            if todo.done:
                font = QFont(item.font())
                font.setStrikeOut(True)
                item.setFont(font)
            self.list.addItem(item)
            if todo.id == selected_id:
                self.list.setCurrentItem(item)
        self._loading = False
        pending = sum(1 for todo in self.storage.list_todos() if not todo.done)
        self.count_label.setText(f"{pending} open")

    def _selected_id(self) -> int | None:
        item = self.list.currentItem()
        if item is None:
            return None
        value = item.data(Qt.ItemDataRole.UserRole)
        return int(value) if value is not None else None

    def add_todo(self) -> None:
        text = self.input.text().strip()
        if not text:
            return
        try:
            todo = self.storage.add_todo(text)
        except StorageError as exc:
            QMessageBox.warning(self, "To-do not added", str(exc))
            return
        self.input.clear()
        self.refresh()
        for row in range(self.list.count()):
            item = self.list.item(row)
            if item.data(Qt.ItemDataRole.UserRole) == todo.id:
                self.list.setCurrentItem(item)
                break

    def _toggle_done(self, item: QListWidgetItem) -> None:
        if self._loading:
            return
        todo_id = item.data(Qt.ItemDataRole.UserRole)
        if todo_id is None:
            return
        done = item.checkState() == Qt.CheckState.Checked
        try:
            self.storage.set_todo_done(int(todo_id), done)
        except StorageError:
            pass
        self.refresh()

    def delete_todo(self) -> None:
        todo_id = self._selected_id()
        if todo_id is None:
            return
        self.storage.delete_todo(todo_id)
        self.refresh()


class RemindersPanel(QWidget):
    def __init__(self, storage: Storage, parent: QWidget | None = None):
        super().__init__(parent)
        self.storage = storage

        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 4, 2, 2)
        layout.setSpacing(6)

        top = QHBoxLayout()
        top.addWidget(section("Reminders"))
        top.addStretch(1)
        layout.addLayout(top)

        self.input = QLineEdit()
        self.input.setPlaceholderText("Remind me to…")
        layout.addWidget(self.input)

        add_row = QHBoxLayout()
        self.when = QDateTimeEdit()
        self.when.setCalendarPopup(True)
        self.when.setDisplayFormat("yyyy-MM-dd HH:mm")
        self.when.setDateTime(QDateTime.currentDateTime().addSecs(3600))
        self.when.setMinimumDateTime(QDateTime.currentDateTime().addSecs(60))
        add_row.addWidget(self.when, 1)
        self.add_button = QPushButton("Add")
        self.add_button.setProperty("role", "primary")
        self.add_button.clicked.connect(self.add_reminder)
        add_row.addWidget(self.add_button)
        layout.addLayout(add_row)

        self.list = QListWidget()
        layout.addWidget(self.list, 1)

        bottom = QHBoxLayout()
        self.hint = muted("Reminders alert while LocalVoice is running.")
        bottom.addWidget(self.hint, 1)
        self.done_button = QPushButton("Mark done")
        self.done_button.clicked.connect(self.mark_done)
        bottom.addWidget(self.done_button)
        self.delete_button = QPushButton("Delete")
        self.delete_button.setProperty("role", "danger")
        self.delete_button.clicked.connect(self.delete_reminder)
        bottom.addWidget(self.delete_button)
        layout.addLayout(bottom)

        self.refresh()

    def refresh(self) -> None:
        selected_id = self._selected_id()
        self.list.clear()
        reminders = self.storage.list_reminders()
        for reminder in reminders:
            marker = {
                "pending": "◷",
                "notified": "!",
                "done": "✓",
            }.get(reminder.status, "·")
            item = QListWidgetItem(
                f"{marker}  {format_local(reminder.due_at)}  ·  {reminder.text}"
            )
            item.setData(Qt.ItemDataRole.UserRole, reminder.id)
            item.setToolTip(f"Status: {reminder.status}")
            if reminder.status == "done":
                font = QFont(item.font())
                font.setStrikeOut(True)
                item.setFont(font)
            self.list.addItem(item)
            if reminder.id == selected_id:
                self.list.setCurrentItem(item)

    def _selected_id(self) -> int | None:
        item = self.list.currentItem()
        if item is None:
            return None
        value = item.data(Qt.ItemDataRole.UserRole)
        return int(value) if value is not None else None

    def add_reminder(self) -> None:
        text = self.input.text().strip()
        if not text:
            return
        when = self.when.dateTime().toPython()
        if when.tzinfo is None:
            when = when.astimezone()
        if when <= datetime.now().astimezone():
            QMessageBox.warning(self, "Reminder not added", "Choose a future time.")
            return
        self.storage.add_reminder(text, to_iso_utc(when))
        self.input.clear()
        self.when.setDateTime(QDateTime.currentDateTime().addSecs(3600))
        self.refresh()

    def mark_done(self) -> None:
        reminder_id = self._selected_id()
        if reminder_id is None:
            return
        try:
            self.storage.mark_reminder_done(reminder_id)
        except StorageError:
            pass
        self.refresh()

    def delete_reminder(self) -> None:
        reminder_id = self._selected_id()
        if reminder_id is None:
            return
        self.storage.delete_reminder(reminder_id)
        self.refresh()


def _future_default() -> datetime:
    return datetime.now().astimezone() + timedelta(hours=1)
