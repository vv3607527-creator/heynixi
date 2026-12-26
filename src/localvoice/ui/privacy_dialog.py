"""Privacy, export, and erase controls."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QUrl, Qt, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from localvoice.config import AssistantConfig
from localvoice.paths import AppPaths
from localvoice.storage import Storage
from localvoice.ui.widgets import heading, muted, section


class PrivacyDialog(QDialog):
    data_cleared = Signal(bool)  # settings reset?

    def __init__(
        self,
        config: AssistantConfig,
        storage: Storage,
        paths: AppPaths,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.config = config
        self.storage = storage
        self.paths = paths
        self.setWindowTitle("Privacy & data")
        self.setMinimumWidth(540)
        self.resize(560, 600)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 16, 18, 14)
        outer.setSpacing(10)
        outer.addWidget(heading("Privacy & data"))
        outer.addWidget(
            muted(
                "LocalVoice has no telemetry, analytics, crash upload, updater, or "
                "default remote API. Everything listed here stays on this device."
            )
        )

        location_card = QFrame()
        location_card.setObjectName("Card")
        location_layout = QVBoxLayout(location_card)
        location_layout.setContentsMargins(12, 10, 12, 10)
        location_layout.setSpacing(4)
        location_layout.addWidget(section("Data folder"))
        path_label = QLabel(str(self.paths.root))
        path_label.setWordWrap(True)
        path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        path_label.setProperty("role", "pill")
        location_layout.addWidget(path_label)
        open_button = QPushButton("Open data folder")
        open_button.clicked.connect(self._open_folder)
        location_layout.addWidget(open_button, 0, Qt.AlignmentFlag.AlignLeft)
        outer.addWidget(location_card)

        self.counts_card = QFrame()
        self.counts_card.setObjectName("Card")
        self.counts_layout = QVBoxLayout(self.counts_card)
        self.counts_layout.setContentsMargins(12, 10, 12, 10)
        self.counts_layout.setSpacing(4)
        self.counts_layout.addWidget(section("Stored data"))
        self.counts_label = QLabel("")
        self.counts_label.setWordWrap(True)
        self.counts_layout.addWidget(self.counts_label)
        self.files_label = muted("")
        self.files_label.setWordWrap(True)
        self.counts_layout.addWidget(self.files_label)
        outer.addWidget(self.counts_card)

        self.reset_check = QCheckBox("Also reset settings to their safe defaults")
        self.reset_check.setToolTip(
            "Removes the local endpoint/model configuration and theme choice. "
            "Models and other files in the data folder are not touched by reset."
        )
        outer.addWidget(self.reset_check)

        clear_note = muted(
            "Clear removes notes, to-dos, reminders, history, screenshots, exports, and "
            "temporary files. It does not uninstall the app or delete any model you "
            "stored elsewhere. This cannot be undone."
        )
        outer.addWidget(clear_note)

        buttons = QHBoxLayout()
        export_button = QPushButton("Export data as JSON…")
        export_button.setProperty("role", "primary")
        export_button.clicked.connect(self._export)
        buttons.addWidget(export_button)
        buttons.addStretch(1)
        clear_button = QPushButton("Clear local data…")
        clear_button.setProperty("role", "danger")
        clear_button.clicked.connect(self._clear)
        buttons.addWidget(clear_button)
        outer.addLayout(buttons)

        close_button = QPushButton("Close")
        close_button.clicked.connect(self.accept)
        outer.addWidget(close_button, 0, Qt.AlignmentFlag.AlignRight)

        self._refresh_counts()

    def _refresh_counts(self) -> None:
        counts = self.storage.counts()
        screenshots = self._count_files(self.paths.screenshots_dir)
        exports = self._count_files(self.paths.exports_dir)
        self.counts_label.setText(
            f"{counts['notes']} notes  ·  {counts['todos']} to-dos  ·  "
            f"{counts['reminders']} reminders\n"
            f"{screenshots} screenshots  ·  {exports} exported files"
        )
        self.files_label.setText(
            "No audio recordings are saved. Transcription audio is held in memory "
            "and a short-lived temporary WAV, which is deleted after transcription."
        )

    @staticmethod
    def _count_files(directory: Path) -> int:
        if not directory.exists():
            return 0
        try:
            return sum(1 for entry in directory.iterdir() if entry.is_file())
        except OSError:
            return 0

    def _open_folder(self) -> None:
        self.paths.ensure()
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.paths.root)))

    def _export(self) -> None:
        self.paths.ensure()
        default = self.paths.exports_dir / (
            "localvoice-export-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".json"
        )
        destination, _filter = QFileDialog.getSaveFileName(
            self,
            "Export local user data",
            str(default),
            "JSON files (*.json);;All files (*)",
        )
        if not destination:
            return
        target = Path(destination)
        if target.suffix.casefold() != ".json":
            target = target.with_suffix(".json")
        try:
            written = self.storage.export_to_file(
                target, settings=self.config.to_dict()
            )
        except OSError as exc:
            QMessageBox.warning(self, "Export failed", str(exc))
            return
        self._refresh_counts()
        QMessageBox.information(
            self,
            "Export complete",
            f"User data was exported locally to:\n{written}\n\n"
            "The JSON file includes notes, to-dos, reminders, and settings. "
            "It contains no audio or screenshots.",
        )

    def _clear(self) -> None:
        counts = self.storage.counts()
        answer = QMessageBox.warning(
            self,
            "Permanently clear local data?",
            "This will erase:\n"
            f"• {counts['notes']} notes\n"
            f"• {counts['todos']} to-dos\n"
            f"• {counts['reminders']} reminders\n"
            "• screenshots, exported files, and temporary audio\n\n"
            "This cannot be undone. Settings are kept unless you checked the reset box.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        reset_settings = self.reset_check.isChecked()
        try:
            self.storage.clear_all()
            self.paths.clear_generated_files()
            if reset_settings:
                replacement = AssistantConfig()
                replacement.save(self.paths.config_path)
        except (OSError, RuntimeError) as exc:
            QMessageBox.warning(
                self, "Local data not fully cleared", f"Some data could not be removed: {exc}"
            )
            self._refresh_counts()
            return

        self._refresh_counts()
        self.data_cleared.emit(reset_settings)
        QMessageBox.information(
            self,
            "Local data cleared",
            "The local database and generated files were cleared."
            + (" Settings were reset to safe defaults." if reset_settings else ""),
        )
