"""Settings dialog for explicit, local-only configuration."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from localvoice.config import THEMES, AssistantConfig
from localvoice.llm import llm_status
from localvoice.paths import AppPaths
from localvoice.stt import stt_status
from localvoice.ui.widgets import heading, muted, section


class SettingsDialog(QDialog):
    def __init__(
        self,
        config: AssistantConfig,
        paths: AppPaths,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.paths = paths
        self.config = config.clone()
        self.saved = False
        self.setWindowTitle("LocalVoice settings")
        self.setMinimumSize(640, 600)
        self.resize(680, 640)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 16, 18, 14)
        outer.setSpacing(10)

        header = QVBoxLayout()
        header.setSpacing(2)
        header.addWidget(heading("Settings"))
        header.addWidget(
            muted(
                "Everything below is optional. Unconfigured features stay disabled "
                "and no model is downloaded automatically."
            )
        )
        outer.addLayout(header)

        tabs = QTabWidget()
        tabs.addTab(self._build_appearance_tab(), "Appearance")
        tabs.addTab(self._build_voice_tab(), "Transcription")
        tabs.addTab(self._build_ai_tab(), "Local AI")
        tabs.addTab(self._build_files_tab(), "File search")
        tabs.addTab(self._build_apps_tab(), "Allowed apps")
        tabs.addTab(self._build_habits_tab(), "Voice & hotkeys")
        tabs.addTab(self._build_about_tab(), "Data & privacy")
        outer.addWidget(tabs, 1)

        footer = QHBoxLayout()
        footer.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        footer.addWidget(cancel)
        save = QPushButton("Save settings")
        save.setProperty("role", "primary")
        save.clicked.connect(self._save)
        footer.addWidget(save)
        outer.addLayout(footer)

        self._sync_status()

    # -- tabs ----------------------------------------------------------
    def _build_appearance_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 12, 10, 10)
        layout.setSpacing(10)

        form = QFormLayout()
        form.setSpacing(10)
        self.theme_combo = QComboBox()
        self.theme_combo.addItem("Light", "light")
        self.theme_combo.addItem("Dark", "dark")
        self.theme_combo.setCurrentIndex(
            max(0, self.theme_combo.findData(self.config.theme))
        )
        form.addRow("Theme", self.theme_combo)

        self.on_top_check = QCheckBox("Keep the assistant above other windows")
        self.on_top_check.setChecked(self.config.always_on_top)
        form.addRow("Floating", self.on_top_check)
        layout.addLayout(form)

        theme_note = muted(
            "The sun/moon button in the header switches themes immediately. "
            "The choice is saved in the local configuration file."
        )
        layout.addWidget(theme_note)
        layout.addStretch(1)
        return page

    def _build_voice_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 12, 10, 10)
        layout.setSpacing(8)

        form = QFormLayout()
        form.setSpacing(8)
        self.stt_backend = QComboBox()
        self.stt_backend.addItem("Disabled (default)", "disabled")
        self.stt_backend.addItem("Faster-Whisper, local model folder", "faster_whisper")
        self.stt_backend.setCurrentIndex(
            max(0, self.stt_backend.findData(self.config.stt.backend))
        )
        self.stt_backend.currentIndexChanged.connect(self._sync_status)
        form.addRow("Transcription", self.stt_backend)

        model_row = QHBoxLayout()
        self.stt_model = QLineEdit(self.config.stt.model_path)
        self.stt_model.setPlaceholderText(r"C:\models\faster-whisper-small")
        self.stt_model.textChanged.connect(self._sync_status)
        model_row.addWidget(self.stt_model, 1)
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse_stt_model)
        model_row.addWidget(browse)
        form.addRow("Model folder", model_row)

        self.stt_language = QLineEdit(self.config.stt.language)
        self.stt_language.setPlaceholderText("en, de, … or auto")
        form.addRow("Language", self.stt_language)

        self.stt_device = QComboBox()
        self.stt_device.setEditable(True)
        for item in ("cpu", "cuda", "auto"):
            self.stt_device.addItem(item)
        self.stt_device.setCurrentText(self.config.stt.device)
        form.addRow("Device", self.stt_device)

        self.stt_compute = QComboBox()
        self.stt_compute.setEditable(True)
        for item in ("int8", "int8_float16", "float16", "float32"):
            self.stt_compute.addItem(item)
        self.stt_compute.setCurrentText(self.config.stt.compute_type)
        form.addRow("Compute type", self.stt_compute)

        self.stt_beam = QSpinBox()
        self.stt_beam.setRange(1, 20)
        self.stt_beam.setValue(self.config.stt.beam_size)
        form.addRow("Beam size", self.stt_beam)
        layout.addLayout(form)

        self.stt_status_label = muted("")
        self.stt_status_label.setWordWrap(True)
        layout.addWidget(self.stt_status_label)

        check_row = QHBoxLayout()
        check = QPushButton("Check local configuration")
        check.clicked.connect(self._sync_status)
        check_row.addWidget(check)
        check_row.addStretch(1)
        layout.addLayout(check_row)

        layout.addWidget(
            muted(
                "LocalVoice never downloads models and never uploads audio. "
                "The folder must already contain a CTranslate2 faster-whisper model "
                "(model.bin, config.json, tokenizer files). Install optional "
                "dependencies with: pip install -e \".[stt]\""
            )
        )
        layout.addStretch(1)
        return page

    def _build_ai_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 12, 10, 10)
        layout.setSpacing(8)

        form = QFormLayout()
        form.setSpacing(8)
        self.llm_backend = QComboBox()
        self.llm_backend.addItem("Disabled (default)", "disabled")
        self.llm_backend.addItem("OpenAI-compatible local server", "openai_compatible")
        self.llm_backend.setCurrentIndex(
            max(0, self.llm_backend.findData(self.config.llm.backend))
        )
        self.llm_backend.currentIndexChanged.connect(self._sync_status)
        form.addRow("Drafting", self.llm_backend)

        self.llm_endpoint = QLineEdit(self.config.llm.endpoint)
        self.llm_endpoint.setPlaceholderText(
            "http://127.0.0.1:8080/v1/chat/completions"
        )
        self.llm_endpoint.textChanged.connect(self._sync_status)
        form.addRow("Endpoint", self.llm_endpoint)

        self.llm_model = QLineEdit(self.config.llm.model)
        self.llm_model.setPlaceholderText("Model name served by your local process")
        self.llm_model.textChanged.connect(self._sync_status)
        form.addRow("Model", self.llm_model)

        self.llm_timeout = QSpinBox()
        self.llm_timeout.setRange(5, 600)
        self.llm_timeout.setSuffix(" s")
        self.llm_timeout.setValue(self.config.llm.timeout_seconds)
        form.addRow("Timeout", self.llm_timeout)
        layout.addLayout(form)

        self.llm_status_label = muted("")
        self.llm_status_label.setWordWrap(True)
        layout.addWidget(self.llm_status_label)
        layout.addWidget(
            muted(
                "Only loopback endpoints (localhost, 127.0.0.1, ::1) are accepted. "
                "LocalVoice sends a prompt only when you press Draft; it never calls "
                "an endpoint at startup and does not follow redirects."
            )
        )
        layout.addStretch(1)
        return page

    def _build_files_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 12, 10, 10)
        layout.setSpacing(8)

        layout.addWidget(section("Approved search folders"))
        self.roots_list = QListWidget()
        self.roots_list.setMinimumHeight(150)
        for root in self.config.file_search.roots:
            self.roots_list.addItem(root)
        layout.addWidget(self.roots_list)

        buttons = QHBoxLayout()
        add = QPushButton("Add folder…")
        add.clicked.connect(self._add_root)
        buttons.addWidget(add)
        remove = QPushButton("Remove selected")
        remove.clicked.connect(self._remove_root)
        buttons.addWidget(remove)
        buttons.addStretch(1)
        layout.addLayout(buttons)

        form = QFormLayout()
        self.max_results = QSpinBox()
        self.max_results.setRange(1, 200)
        self.max_results.setValue(self.config.file_search.max_results)
        form.addRow("Maximum results", self.max_results)
        self.max_depth = QSpinBox()
        self.max_depth.setRange(1, 20)
        self.max_depth.setValue(self.config.file_search.max_depth)
        form.addRow("Maximum depth", self.max_depth)
        layout.addLayout(form)

        layout.addWidget(
            muted(
                "File search is read-only and limited to these folders. Hidden "
                "folders, symlinks, and common dependency folders are skipped. "
                "File contents are never read."
            )
        )
        layout.addStretch(1)
        return page

    def _build_apps_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 12, 10, 10)
        layout.setSpacing(8)
        layout.addWidget(
            muted(
                "Only these explicitly allow-listed entries can be launched after a "
                "confirmation dialog. The app never accepts arbitrary shell commands. "
                "Add or remove entries in config.json, then reopen Settings."
            )
        )
        self.apps_list = QListWidget()
        for app in self.config.apps:
            platforms = ", ".join(app.platforms)
            item = QListWidgetItem(f"{app.label}  ·  {app.executable}  [{platforms}]")
            item.setData(Qt.ItemDataRole.UserRole, app.id)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                Qt.CheckState.Checked if app.enabled else Qt.CheckState.Unchecked
            )
            item.setToolTip(f"id: {app.id}\nargs: {app.args or 'none'}")
            self.apps_list.addItem(item)
        layout.addWidget(self.apps_list, 1)

        open_config = QPushButton("Open data folder")
        open_config.clicked.connect(self._open_data_folder)
        layout.addWidget(open_config, 0, Qt.AlignmentFlag.AlignLeft)
        return page

    def _build_habits_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 12, 10, 10)
        layout.setSpacing(10)

        hotkeys = self.config.hotkeys
        voice = self.config.voice
        overlay = self.config.overlay
        messaging = self.config.messaging

        hotkeys_group = QVBoxLayout()
        hotkeys_group.addWidget(section("Global hotkeys"))
        self.hotkeys_enabled = QCheckBox(
            "Enable system-wide hotkeys (work while any app is focused)"
        )
        self.hotkeys_enabled.setChecked(hotkeys.enabled)
        hotkeys_group.addWidget(self.hotkeys_enabled)
        self.hotkeys_rc = QCheckBox("Right Ctrl — voice command (run tasks)")
        self.hotkeys_rc.setChecked(hotkeys.right_ctrl_command)
        hotkeys_group.addWidget(self.hotkeys_rc)
        self.hotkeys_ra = QCheckBox("Right Alt — dictation into the focused app (Right Alt + F9 also works)")
        self.hotkeys_ra.setChecked(hotkeys.right_alt_dictation)
        hotkeys_group.addWidget(self.hotkeys_ra)
        self.hotkeys_f9 = QCheckBox("F9 — open the full history window")
        self.hotkeys_f9.setChecked(hotkeys.f9_history)
        hotkeys_group.addWidget(self.hotkeys_f9)
        layout.addLayout(hotkeys_group)

        voice_group = QVBoxLayout()
        voice_group.addWidget(section("Voice behaviour"))
        self.voice_auto_run = QCheckBox(
            "Voice commands run tasks immediately (\"open WhatsApp\" executes)"
        )
        self.voice_auto_run.setChecked(voice.auto_run_tasks)
        voice_group.addWidget(self.voice_auto_run)
        self.voice_auto_send = QCheckBox(
            "Press Enter automatically after dictated/task text is inserted"
        )
        self.voice_auto_send.setChecked(voice.auto_send_messages)
        voice_group.addWidget(self.voice_auto_send)
        self.voice_type_delay = QSpinBox()
        self.voice_type_delay.setRange(0, 10_000)
        self.voice_type_delay.setValue(voice.type_delay_ms)
        self.voice_type_delay.setSuffix(" ms")
        form_extra = QFormLayout()
        form_extra.addRow(
            "Delay between launch and typing", self.voice_type_delay
        )
        voice_group.addLayout(form_extra)
        voice_group.addWidget(
            muted(
                "Task text insertion pastes a local transcript into the app that "
                "already has keyboard focus. Nothing is typed remotely."
            )
        )
        layout.addLayout(voice_group)

        overlay_group = QVBoxLayout()
        overlay_group.addWidget(section("Working animation overlay"))
        self.overlay_enabled = QCheckBox(
            "Show the floating animation pill while listening, working, or stopped"
        )
        self.overlay_enabled.setChecked(overlay.enabled)
        overlay_group.addWidget(self.overlay_enabled)
        corner_row = QHBoxLayout()
        corner_row.setSpacing(8)
        self.overlay_corner = QComboBox()
        for corner in ("top-right", "top-left", "bottom-right", "bottom-left"):
            self.overlay_corner.addItem(corner.replace("-", " ").title(), corner)
        self.overlay_corner.setCurrentIndex(
            max(0, self.overlay_corner.findData(overlay.corner))
        )
        corner_row.addWidget(QLabel("Position"))
        corner_row.addWidget(self.overlay_corner)
        corner_row.addStretch(1)
        overlay_group.addLayout(corner_row)
        layout.addLayout(overlay_group)

        message_group = QVBoxLayout()
        message_group.addWidget(section("Unread message cards (WhatsApp, Slack, Teams…)"))
        self.messaging_enabled = QCheckBox(
            "Show unread-message cards in the pill so replies stay accessible"
        )
        self.messaging_enabled.setChecked(messaging.enabled)
        message_group.addWidget(self.messaging_enabled)
        self.messaging_poll = QSpinBox()
        self.messaging_poll.setRange(5, 600)
        self.messaging_poll.setValue(messaging.poll_seconds)
        self.messaging_poll.setSuffix(" s")
        poll_form = QFormLayout()
        poll_form.addRow("Scan every", self.messaging_poll)
        message_group.addLayout(poll_form)
        message_group.addWidget(
            muted(
                "Nixi only reads the window titles of top-level windows (for "
                "example \"(3) WhatsApp\") to know unread counts. It never reads "
                "chat contents."
            )
        )
        layout.addLayout(message_group)

        layout.addStretch(1)
        return page

    def _build_about_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 12, 10, 10)
        layout.setSpacing(8)
        layout.addWidget(heading("Local by default"))
        layout.addWidget(
            muted(
                "No telemetry, analytics, crash upload, update check, or default remote "
                "API exists in this application. Notes, todos, reminders, settings, and "
                "screenshots stay in the data folder below. Audio recordings are held "
                "in memory for transcription and are not saved."
            )
        )
        path_label = QLabel(str(self.paths.root))
        path_label.setWordWrap(True)
        path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        path_label.setProperty("role", "pill")
        layout.addWidget(path_label)
        layout.addWidget(
            muted(
                "The Privacy & data dialog in the assistant can export all user data "
                "as JSON or permanently clear it. Use the arrow button in the header."
            )
        )
        layout.addStretch(1)
        return page

    # -- actions -------------------------------------------------------
    def _browse_stt_model(self) -> None:
        selected = QFileDialog.getExistingDirectory(
            self, "Choose an existing faster-whisper model folder", self.stt_model.text()
        )
        if selected:
            self.stt_model.setText(selected)

    def _add_root(self) -> None:
        selected = QFileDialog.getExistingDirectory(
            self, "Choose a folder to allow for filename search"
        )
        if selected:
            existing = {
                self.roots_list.item(index).text()
                for index in range(self.roots_list.count())
            }
            if selected not in existing:
                self.roots_list.addItem(selected)

    def _remove_root(self) -> None:
        row = self.roots_list.currentRow()
        if row >= 0:
            self.roots_list.takeItem(row)

    def _open_data_folder(self) -> None:
        self.paths.ensure()
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.paths.root)))

    def _candidate(self) -> AssistantConfig:
        candidate = self.config
        candidate.theme = str(self.theme_combo.currentData())
        candidate.always_on_top = self.on_top_check.isChecked()
        candidate.stt.backend = str(self.stt_backend.currentData())
        candidate.stt.model_path = self.stt_model.text().strip()
        candidate.stt.language = self.stt_language.text().strip() or "en"
        candidate.stt.device = self.stt_device.currentText().strip() or "cpu"
        candidate.stt.compute_type = self.stt_compute.currentText().strip() or "int8"
        candidate.stt.beam_size = self.stt_beam.value()
        candidate.llm.backend = str(self.llm_backend.currentData())
        candidate.llm.endpoint = self.llm_endpoint.text().strip()
        candidate.llm.model = self.llm_model.text().strip()
        candidate.llm.timeout_seconds = self.llm_timeout.value()
        candidate.file_search.roots = [
            self.roots_list.item(index).text()
            for index in range(self.roots_list.count())
        ]
        candidate.file_search.max_results = self.max_results.value()
        candidate.file_search.max_depth = self.max_depth.value()
        enabled_ids = {
            str(self.apps_list.item(index).data(Qt.ItemDataRole.UserRole))
            for index in range(self.apps_list.count())
            if self.apps_list.item(index).checkState() == Qt.CheckState.Checked
        }
        for app in candidate.apps:
            app.enabled = app.id in enabled_ids

        candidate.hotkeys.enabled = self.hotkeys_enabled.isChecked()
        candidate.hotkeys.right_ctrl_command = self.hotkeys_rc.isChecked()
        candidate.hotkeys.right_alt_dictation = self.hotkeys_ra.isChecked()
        candidate.hotkeys.f9_history = self.hotkeys_f9.isChecked()
        candidate.voice.auto_run_tasks = self.voice_auto_run.isChecked()
        candidate.voice.auto_send_messages = self.voice_auto_send.isChecked()
        candidate.voice.type_delay_ms = self.voice_type_delay.value()
        candidate.overlay.enabled = self.overlay_enabled.isChecked()
        data_corner = self.overlay_corner.currentData()
        candidate.overlay.corner = str(data_corner) if isinstance(data_corner, str) else "top-right"
        candidate.messaging.enabled = self.messaging_enabled.isChecked()
        candidate.messaging.poll_seconds = self.messaging_poll.value()
        return candidate

    def _sync_status(self) -> None:
        from localvoice.ui.theme import palette_for

        candidate = self._candidate()
        theme = palette_for(candidate.theme)
        status = stt_status(candidate.stt)
        self.stt_status_label.setText(status.detail)
        self.stt_status_label.setStyleSheet(
            f"color: {theme.success};" if status.ready else ""
        )
        ai = llm_status(candidate.llm)
        self.llm_status_label.setText(ai.detail)
        self.llm_status_label.setStyleSheet(
            f"color: {theme.success};" if ai.configured else ""
        )

    def _save(self) -> None:
        candidate = self._candidate()
        errors = candidate.validate()

        if candidate.stt.backend != "disabled":
            model = Path(candidate.stt.model_path).expanduser()
            if not candidate.stt.model_path:
                errors.append("Choose an existing local transcription model folder.")
            elif not model.is_dir() or not (model / "model.bin").is_file():
                errors.append(
                    f"Transcription model folder must contain model.bin: {model}"
                )

        if errors:
            QMessageBox.warning(
                self,
                "Settings not saved",
                "\n".join(f"• {error}" for error in errors),
            )
            return

        try:
            candidate.save(self.paths.config_path)
        except OSError as exc:
            QMessageBox.warning(
                self, "Settings not saved", f"Could not write the local config: {exc}"
            )
            return

        self.config = candidate
        self.saved = True
        self.accept()
