"""Explicit local AI drafting dialog with a background request thread."""

from __future__ import annotations

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from localvoice.llm import LlmError, LocalLlmClient, llm_status
from localvoice.ui.widgets import heading, muted


class DraftWorker(QThread):
    succeeded = Signal(str)
    failed = Signal(str)

    def __init__(self, client: LocalLlmClient, prompt: str, parent=None):
        super().__init__(parent)
        self.client = client
        self.prompt = prompt

    def run(self) -> None:
        try:
            text = self.client.draft(self.prompt)
        except LlmError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # Defensive: keep worker failures local and visible.
            self.failed.emit(f"Unexpected local drafting error: {exc}")
        else:
            self.succeeded.emit(text)


class DraftDialog(QDialog):
    def __init__(
        self,
        client: LocalLlmClient,
        *,
        initial_prompt: str = "",
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.client = client
        self._worker: DraftWorker | None = None
        explain = bool(client.image)
        self.setWindowTitle("Explain this" if explain else "Write")
        self.setMinimumSize(600, 520)
        self.resize(640, 560)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(9)
        layout.addWidget(heading("Explain this" if explain else "Write"))
        status = llm_status(client.config)
        detail = status.detail
        if explain and client.config.backend == "installed" and client.config.vision_model:
            detail = client.config.vision_model + "   ·   Vision on this PC"
        layout.addWidget(muted(detail))

        layout.addWidget(QLabel("Prompt"))
        self.prompt = QPlainTextEdit()
        self.prompt.setPlaceholderText(
            "What would you like to know about this area?"
            if explain
            else "Describe what you want to write."
        )
        self.prompt.setPlainText(initial_prompt)
        self.prompt.setMinimumHeight(110)
        layout.addWidget(self.prompt)

        actions = QHBoxLayout()
        self.draft_button = QPushButton("Explain" if explain else "Draft")
        self.draft_button.setProperty("role", "primary")
        self.draft_button.clicked.connect(self._start_draft)
        actions.addWidget(self.draft_button)
        self.status_label = muted(
            "Explain sends the selection to your local vision model."
            if explain
            else "Nothing is sent until you press Draft."
        )
        actions.addWidget(self.status_label, 1)
        layout.addLayout(actions)

        layout.addWidget(QLabel("Result"))
        self.result = QPlainTextEdit()
        self.result.setReadOnly(True)
        self.result.setPlaceholderText(
            "Your answer will appear here." if explain else "Your draft will appear here."
        )
        layout.addWidget(self.result, 1)

        footer = QHBoxLayout()
        self.copy_button = QPushButton("Copy result")
        self.copy_button.setEnabled(False)
        self.copy_button.clicked.connect(self._copy_result)
        footer.addWidget(self.copy_button)
        self.insert_button = QPushButton("Insert in app")
        self.insert_button.setEnabled(False)
        self.insert_button.clicked.connect(self.accept)
        footer.addWidget(self.insert_button)
        footer.addStretch(1)
        close = QPushButton("Close")
        close.clicked.connect(self.reject)
        footer.addWidget(close)
        layout.addLayout(footer)

        if initial_prompt:
            self.prompt.setFocus()

    def _start_draft(self) -> None:
        prompt = self.prompt.toPlainText().strip()
        if not prompt:
            QMessageBox.information(self, "Prompt needed", "Enter a prompt first.")
            return
        error = self.client.configuration_error()
        if error:
            QMessageBox.warning(self, "Local AI not configured", error)
            return
        if self._worker is not None and self._worker.isRunning():
            return
        self.result.clear()
        self.copy_button.setEnabled(False)
        self.insert_button.setEnabled(False)
        self.draft_button.setEnabled(False)
        self.status_label.setText("Asking the local model…")
        self._worker = DraftWorker(self.client, prompt, self)
        self._worker.succeeded.connect(self._on_success)
        self._worker.failed.connect(self._on_failure)
        self._worker.finished.connect(self._on_finished)
        self._worker.start()

    def _on_success(self, text: str) -> None:
        self.result.setPlainText(text)
        self.copy_button.setEnabled(True)
        self.insert_button.setEnabled(True)
        self.status_label.setText("Response ready.")

    def _on_failure(self, message: str) -> None:
        self.status_label.setText(message)
        QMessageBox.warning(self, "Draft failed", message)

    def _on_finished(self) -> None:
        self.draft_button.setEnabled(True)
        if self._worker is not None:
            self._worker.deleteLater()
            self._worker = None

    def _copy_result(self) -> None:
        text = self.result.toPlainText()
        if text:
            QApplication.clipboard().setText(text)

    def reject(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            QMessageBox.information(
                self,
                "Local request in progress",
                "Wait for the local model to finish before closing.",
            )
            return
        super().reject()

    def closeEvent(self, event) -> None:  # noqa: ANN001
        if self._worker is not None and self._worker.isRunning():
            event.ignore()
            return
        super().closeEvent(event)
