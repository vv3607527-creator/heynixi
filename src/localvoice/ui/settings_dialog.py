"""Settings dialog for explicit, local-only configuration."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QColorDialog,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from localvoice.config import (
    EYE_COLORS,
    NOTCH_ACTIONS,
    OVERLAY_CORNERS,
    SURFACES,
    WIDGETS,
    AssistantConfig,
)
from localvoice.llm import llm_status
from localvoice.paths import AppPaths
from localvoice.stt import stt_status
from localvoice.ui.face import Eyes
from localvoice.ui.setup import Setup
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
        self.setWindowTitle("Settings")
        self.setMinimumSize(730, 530)
        self.resize(840, 636)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 22, 20, 18)
        outer.setSpacing(15)
        row = QHBoxLayout()
        row.setSpacing(20)
        outer.addLayout(row, 1)
        nav = QVBoxLayout()
        nav.setSpacing(16)
        nav.addWidget(heading("Settings"))
        self.nav = QListWidget()
        self.nav.setObjectName("SettingsNav")
        self.nav.setFixedWidth(174)
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        nav.addWidget(self.nav, 1)
        row.addLayout(nav)
        sheet = QFrame()
        sheet.setObjectName("SettingsSheet")
        content = QVBoxLayout(sheet)
        content.setContentsMargins(16, 18, 16, 16)
        self.page_title = heading("Appearance")
        content.addWidget(self.page_title)
        stack = QStackedWidget()
        content.addWidget(stack)
        row.addWidget(sheet, 1)
        self.names = []
        for name, create in [
            ("Appearance", self._build_appearance_tab),
            ("Look", self._look),
            ("Setup", self._setup),
            ("Widgets", self._widgets),
            ("Dictation", self._dictation),
            ("Transcription", self._build_voice_tab),
            ("Local AI", self._build_ai_tab),
            ("File search", self._build_files_tab),
            ("Allowed apps", self._build_apps_tab),
            ("Sites", self._sites),
            ("Voice & hotkeys", self._build_habits_tab),
            ("Data & privacy", self._build_about_tab),
        ]:
            area = QScrollArea()
            area.setWidgetResizable(True)
            area.setWidget(create())
            area.setFrameShape(QFrame.Shape.NoFrame)
            stack.addWidget(area)
            self.nav.addItem(name)
            self.names.append(name)
        self.nav.currentRowChanged.connect(stack.setCurrentIndex)
        self.nav.currentTextChanged.connect(self.page_title.setText)
        self.select_page("Appearance")
        footer = QHBoxLayout()
        footer.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        footer.addWidget(cancel)
        self.save_button = save = QPushButton("Save settings")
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

        settings = self.config.overlay
        self.preview = Eyes(138, 72, capsule=True, color=settings.eye_color)
        layout.addWidget(self.preview, 0, Qt.AlignmentFlag.AlignCenter)
        colors = QHBoxLayout()
        colors.addStretch()
        self.custom_color = settings.eye_hex
        self.colors = QButtonGroup(self)
        for name, color in EYE_COLORS.items():
            dot = QPushButton()
            dot.setToolTip(name)
            dot.setAccessibleName(name)
            dot.setProperty("eye", name)
            dot.setFixedSize(30, 30)
            dot.setCheckable(True)
            dot.setChecked(name == settings.eye)
            dot.setCursor(Qt.CursorShape.PointingHandCursor)
            dot.setStyleSheet(f"""
                QPushButton {{ background:{color}; border:1px solid #B9C0CB; border-radius:15px; padding:0; }}
                QPushButton:checked {{ border: 3px solid #3882F6; }}
                QPushButton:hover {{ border: 2px solid #8A919B; }}
            """)
            self.colors.addButton(dot)
            colors.addWidget(dot)
        colors.addStretch()
        self.colors.buttonClicked.connect(self._change_eye)
        self.custom_eye = QPushButton("+")
        self.custom_eye.setFixedSize(30, 30)
        self.custom_eye.setToolTip("Any eye color")
        self.custom_eye.setAccessibleName("Custom eye color")
        self.custom_eye.clicked.connect(self._pick_color)
        self._style_custom()
        colors.insertWidget(colors.count() - 1, self.custom_eye)
        layout.addLayout(colors)
        layout.addSpacing(6)
        form = QFormLayout()
        form.setSpacing(10)
        self.assistant_name = QLineEdit(settings.name)
        self.assistant_name.setMaxLength(24)
        form.addRow("Assistant name", self.assistant_name)
        self.theme_combo = QComboBox()
        self.theme_combo.addItem("Light", "light")
        self.theme_combo.addItem("Dark", "dark")
        self.theme_combo.setCurrentIndex(max(0, self.theme_combo.findData(self.config.theme)))
        form.addRow("Window theme", self.theme_combo)
        self.overlay_corner = QComboBox()
        for corner in OVERLAY_CORNERS:
            self.overlay_corner.addItem(corner.replace("-", " ").title(), corner)
        self.overlay_corner.setCurrentIndex(max(0, self.overlay_corner.findData(settings.corner)))
        form.addRow("Position", self.overlay_corner)
        layout.addLayout(form)
        layout.addWidget(section("Notch shortcuts"))
        buttons = QGridLayout()
        self.shortcuts = []
        for i, name in enumerate(settings.shortcuts):
            combo = QComboBox()
            combo.addItems(NOTCH_ACTIONS)
            combo.setCurrentText(name)
            buttons.addWidget(combo, i // 2, i % 2)
            self.shortcuts.append(combo)
        layout.addLayout(buttons)
        self.on_top_check = QCheckBox("Keep the workspace above other windows")
        self.on_top_check.setChecked(self.config.always_on_top)
        layout.addWidget(self.on_top_check)
        self.overlay_enabled = QCheckBox("Show the notch")
        self.overlay_enabled.setChecked(settings.enabled)
        layout.addWidget(self.overlay_enabled)
        layout.addStretch()
        return page

    def _pick_color(self):
        from PySide6.QtGui import QColor

        shade = QColorDialog.getColor(QColor(self.preview.color), self, "Choose eye color")
        if shade.isValid():
            self.custom_color = shade.name().upper()
            self.preview.color = self.custom_color
            self._style_custom()
            self.preview.update()

    def _style_custom(self):
        surface = self.custom_color or "#3882F6"
        self.custom_eye.setStyleSheet(
            f"background:{surface};color:white;border-radius:15px;padding:0;"
        )

    def _setup(self):
        self.setup = Setup(self)
        return self.setup

    def _look(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(11)
        settings = self.config.overlay
        self.surface = QComboBox()
        self.surface.addItems(list(SURFACES))
        self.surface.setCurrentText(settings.surface)
        self.shape = QComboBox()
        self.shape.addItems(["Notch", "Capsule"])
        self.shape.setCurrentText(settings.shape)
        self.opacity = QSpinBox()
        self.opacity.setRange(45, 100)
        self.opacity.setValue(settings.opacity)
        self.opacity.setSuffix("%")
        form = QFormLayout()
        form.addRow("Surface", self.surface)
        form.addRow("Shape", self.shape)
        form.addRow("Opacity", self.opacity)
        layout.addLayout(form)
        layout.addWidget(
            muted(
                "Glass uses Windows desktop blur where available. Other systems show a translucent surface."
            )
        )
        self.options = {}
        for key, title in [
            ("song_bar", "Show the song progress bar"),
            ("song_change", "Open when the song changes"),
            ("indicators", "Show system changes in the notch"),
            ("clipboard", "Keep recent copied text and files on the shelf"),
        ]:
            box = QCheckBox(title)
            box.setChecked(getattr(settings, key))
            self.options[key] = box
            layout.addWidget(box)
        layout.addWidget(
            muted(
                "Song alerts read your active media session. Clipboard history stays in memory and may include sensitive text. Clear the shelf to remove it."
            )
        )
        layout.addStretch()
        return page

    def _sites(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(section("Your sites"))
        layout.addWidget(
            muted(
                "Give a website a short name, one per line. Say “Open calendar” to review its address and open it in your browser."
            )
        )
        self.websites = QPlainTextEdit()
        self.websites.setPlainText(self.config.overlay.websites)
        self.websites.setPlaceholderText("calendar=https://calendar.google.com")
        layout.addWidget(self.websites)
        return page

    def _widgets(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(14)
        layout.addWidget(
            muted("Choose up to four widgets in display order. Find them under Menu → Widgets.")
        )
        self.widget_slots = []
        self.widget_sizes = []
        for i in range(4):
            row = QHBoxLayout()
            row.setSpacing(14)
            row.addWidget(QLabel(str(i + 1)))
            slot = QComboBox()
            slot.addItem("Empty", "")
            for key in WIDGETS:
                slot.addItem(key.split("/")[-1].replace("_", " "), key)
            slot.setCurrentIndex(0)
            size = QComboBox()
            size.addItem("Regular", 1)
            size.addItem("Wide", 2)
            if i < len(self.config.overlay.widgets):
                key = self.config.overlay.widgets[i]
                slot.setCurrentIndex(slot.findData(key))
                size.setCurrentIndex(self.config.overlay.widget_widths.get(key, 1) - 1)
            self.widget_slots.append(slot)
            self.widget_sizes.append(size)
            row.addWidget(slot, 1)
            row.addWidget(size)
            layout.addLayout(row)
        layout.addWidget(section("Weather"))
        self.city = QLineEdit(self.config.overlay.city)
        self.city.setPlaceholderText("Enter a city, then choose the Weather widget")
        layout.addWidget(self.city)
        layout.addWidget(
            muted(
                "Opening Weather sends this city and its coordinates to Open-Meteo for the current conditions."
            )
        )
        layout.addStretch()
        return page

    def _change_eye(self, button):
        self.custom_color = ""
        self._style_custom()
        self.preview.color = EYE_COLORS[button.property("eye")]
        self.preview.update()

    def select_page(self, name):
        self.nav.setCurrentRow(self.names.index(name))

    def _dictation(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(12)
        layout.addWidget(
            muted(
                "Hold Right Alt and speak into the focused app. Release to finish, or tap twice to start and stop."
            )
        )
        self.style_combo = QComboBox()
        for name in ("Raw", "Clean", "Polished"):
            self.style_combo.addItem(name, name.lower())
        self.style_combo.setCurrentIndex(
            self.style_combo.findData(self.config.voice.dictation_style)
        )
        layout.addWidget(self.style_combo)
        layout.addWidget(
            muted(
                "Raw keeps the transcript. Clean removes fillers and formats spoken punctuation and lists. Polished also uses your local AI model, if configured."
            )
        )
        layout.addSpacing(10)
        layout.addWidget(section("Personal dictionary"))
        layout.addWidget(
            muted(
                "Use one spelling per line, or write the sound and spelling together, like nick see=Nixi."
            )
        )
        self.dictionary = QPlainTextEdit()
        self.dictionary.setPlainText(self.config.voice.dictionary)
        self.dictionary.setPlaceholderText("nick see=Nixi")
        layout.addWidget(self.dictionary, 1)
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
        self.stt_backend.setCurrentIndex(max(0, self.stt_backend.findData(self.config.stt.backend)))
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

        from localvoice.languages import LANGUAGES

        self.language_picker = QComboBox()
        self.language_picker.addItem("Choose language…")
        for code, name in LANGUAGES.items():
            self.language_picker.addItem(name, code)
        self.language_picker.activated.connect(
            lambda _: self.stt_language.setText(self.language_picker.currentData() or "auto")
        )
        form.addRow("Quick selection", self.language_picker)
        self.microphone = QComboBox()
        self.microphone.addItem("Windows default", "")
        if self.config.stt.microphone:
            self.microphone.addItem(self.config.stt.microphone, self.config.stt.microphone)
            self.microphone.setCurrentIndex(1)
        devices = QHBoxLayout()
        devices.addWidget(self.microphone, 1)
        scan = QPushButton("Find inputs")
        scan.clicked.connect(self._devices)
        devices.addWidget(scan)
        form.addRow("Microphone", devices)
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
                "Use Setup to download a multilingual model. Choose auto to detect the language, or enter a Whisper language code."
            )
        )
        layout.addStretch()
        return page

    def _devices(self):
        try:
            import sounddevice as sd

            for d in sd.query_devices():
                if d["max_input_channels"] and self.microphone.findData(d["name"]) < 0:
                    self.microphone.addItem(d["name"], d["name"])
            if self.microphone.count() == 1:
                self.stt_status_label.setText(
                    "No input found. Check Windows Settings → Sound → Input."
                )
        except Exception as e:
            self.stt_status_label.setText(f"Microphone check failed. {e}")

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
        self.llm_backend.addItem("Installed models · llama.cpp", "installed")
        self.llm_backend.setCurrentIndex(max(0, self.llm_backend.findData(self.config.llm.backend)))
        self.llm_backend.currentIndexChanged.connect(self._sync_status)
        form.addRow("Drafting", self.llm_backend)

        self.llm_endpoint = QLineEdit(self.config.llm.endpoint)
        self.llm_endpoint.setPlaceholderText("http://127.0.0.1:8080/v1/chat/completions")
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
                "For installed models, use Setup to select writing and vision models. For a separate server, only loopback addresses are accepted. "
                "Write, Explain this and Polished dictation use this model. "
                "Screen selections need a vision model."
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
                "Drag to reorder. The first eight enabled apps appear on the notch."
            )
        )
        self.apps_list = QListWidget()
        self.apps_list.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        for app in self.config.apps:
            platforms = ", ".join(app.platforms)
            item = QListWidgetItem(f"{app.label}  ·  {app.executable}  [{platforms}]")
            item.setData(Qt.ItemDataRole.UserRole, app.id)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if app.enabled else Qt.CheckState.Unchecked)
            item.setToolTip(f"id: {app.id}\nargs: {app.args or 'none'}")
            self.apps_list.addItem(item)
        layout.addWidget(self.apps_list, 1)

        add_app = QPushButton("Add Windows app…")
        add_app.clicked.connect(self._add_app)
        layout.addWidget(add_app, 0, Qt.AlignmentFlag.AlignLeft)
        open_config = QPushButton("Open data folder")
        open_config.clicked.connect(self._open_data_folder)
        layout.addWidget(open_config, 0, Qt.AlignmentFlag.AlignLeft)
        return page

    def _add_app(self):
        from localvoice.config import AppEntry
        from uuid import uuid4

        path, _ = QFileDialog.getOpenFileName(
            self, "Choose a Windows application", "", "Windows apps (*.exe)"
        )
        if not path:
            return
        entry = AppEntry("user-" + uuid4().hex[:12], Path(path).stem, path)
        self.config.apps.append(entry)
        item = QListWidgetItem(f"{entry.label}  ·  {entry.executable}")
        item.setData(Qt.ItemDataRole.UserRole, entry.id)
        item.setCheckState(Qt.CheckState.Checked)
        self.apps_list.insertItem(0, item)

    def _build_habits_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 12, 10, 10)
        layout.setSpacing(10)

        hotkeys = self.config.hotkeys
        voice = self.config.voice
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
        self.hotkeys_ra = QCheckBox(
            "Right Alt — dictation into the focused app (Right Alt + F9 also works)"
        )
        self.hotkeys_ra.setChecked(hotkeys.right_alt_dictation)
        hotkeys_group.addWidget(self.hotkeys_ra)
        self.hotkeys_f9 = QCheckBox("F9 — type a command or view history")
        self.hotkeys_f9.setChecked(hotkeys.f9_history)
        hotkeys_group.addWidget(self.hotkeys_f9)
        layout.addLayout(hotkeys_group)

        voice_group = QVBoxLayout()
        voice_group.addWidget(section("Voice behaviour"))
        self.voice_auto_run = QCheckBox(
            'Voice commands run tasks immediately ("open WhatsApp" executes)'
        )
        self.voice_auto_run.setChecked(voice.auto_run_tasks)
        voice_group.addWidget(self.voice_auto_run)
        self.live = QCheckBox("Show words while holding a voice shortcut")
        self.live.setChecked(voice.preview)
        voice_group.addWidget(self.live)
        self.duck = QCheckBox("Lower media volume during push-to-talk")
        self.duck.setChecked(voice.duck)
        voice_group.addWidget(self.duck)
        self.replies = QComboBox()
        self.replies.addItems(["Silent", "System voice", "Recorded voice"])
        self.replies.setCurrentText(voice.replies)
        voice_group.addWidget(section("Spoken replies"))
        voice_group.addWidget(self.replies)
        voice_group.addWidget(
            muted(
                "System voice speaks short replies. Recorded voice plays your own done.wav or error.wav in the data folder. Hands-free sessions stay silent."
            )
        )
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
        form_extra.addRow("Delay between launch and typing", self.voice_type_delay)
        voice_group.addLayout(form_extra)
        voice_group.addWidget(
            muted(
                "Task text insertion pastes a local transcript into the app that "
                "already has keyboard focus. Nothing is typed remotely."
            )
        )
        layout.addLayout(voice_group)

        message_group = QVBoxLayout()
        message_group.addWidget(section("Unread message cards (WhatsApp, Slack, Teams…)"))
        self.messaging_enabled = QCheckBox("Show unread messages in the notch")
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
                "The notch can show window titles, unread counts and local Windows notification previews."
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
                "Open Workspace → Privacy to export notes, to-dos, reminders and "
                "settings or clear local data."
            )
        )
        layout.addStretch(1)
        return page

    # -- actions -------------------------------------------------------
    def _browse_stt_model(self) -> None:
        selected = QFileDialog.getExistingDirectory(
            self,
            "Choose an existing faster-whisper model folder",
            self.stt_model.text(),
        )
        if selected:
            self.stt_model.setText(selected)

    def _add_root(self) -> None:
        selected = QFileDialog.getExistingDirectory(
            self, "Choose a folder to allow for filename search"
        )
        if selected:
            existing = {
                self.roots_list.item(index).text() for index in range(self.roots_list.count())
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
        candidate.stt.microphone = self.microphone.currentData() or ""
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
            self.roots_list.item(index).text() for index in range(self.roots_list.count())
        ]
        candidate.file_search.max_results = self.max_results.value()
        candidate.file_search.max_depth = self.max_depth.value()
        enabled_ids = {
            str(self.apps_list.item(index).data(Qt.ItemDataRole.UserRole))
            for index in range(self.apps_list.count())
            if self.apps_list.item(index).checkState() == Qt.CheckState.Checked
        }
        order = {
            self.apps_list.item(i).data(Qt.ItemDataRole.UserRole): i
            for i in range(self.apps_list.count())
        }
        candidate.apps.sort(key=lambda app: order.get(app.id, len(order)))
        for app in candidate.apps:
            app.enabled = app.id in enabled_ids

        candidate.hotkeys.enabled = self.hotkeys_enabled.isChecked()
        candidate.hotkeys.right_ctrl_command = self.hotkeys_rc.isChecked()
        candidate.hotkeys.right_alt_dictation = self.hotkeys_ra.isChecked()
        candidate.hotkeys.f9_history = self.hotkeys_f9.isChecked()
        candidate.voice.auto_run_tasks = self.voice_auto_run.isChecked()
        candidate.voice.auto_send_messages = self.voice_auto_send.isChecked()
        candidate.voice.type_delay_ms = self.voice_type_delay.value()
        candidate.overlay.name = self.assistant_name.text().strip() or "Nixi"
        candidate.overlay.eye = self.colors.checkedButton().property("eye")
        candidate.overlay.eye_hex = self.custom_color
        candidate.overlay.surface = self.surface.currentText()
        candidate.overlay.shape = self.shape.currentText()
        candidate.overlay.opacity = self.opacity.value()
        candidate.overlay.city = self.city.text().strip()[:100]
        candidate.overlay.websites = self.websites.toPlainText().strip()[:5000]
        for key, box in self.options.items():
            setattr(candidate.overlay, key, box.isChecked())
        candidate.voice.replies = self.replies.currentText()
        candidate.voice.preview = self.live.isChecked()
        candidate.voice.duck = self.duck.isChecked()
        candidate.overlay.widgets = list(
            dict.fromkeys(c.currentData() for c in self.widget_slots if c.currentData())
        )
        candidate.overlay.widget_widths = {
            c.currentData(): s.currentData()
            for c, s in zip(self.widget_slots, self.widget_sizes)
            if c.currentData() and s.currentData() > 1
        }
        candidate.overlay.shortcuts = [c.currentText() for c in self.shortcuts]
        candidate.voice.dictation_style = self.style_combo.currentData()
        candidate.voice.dictionary = self.dictionary.toPlainText()[:5000]
        candidate.overlay.enabled = self.overlay_enabled.isChecked()
        data_corner = self.overlay_corner.currentData()
        candidate.overlay.corner = (
            str(data_corner) if isinstance(data_corner, str) else "top-center"
        )
        candidate.messaging.enabled = self.messaging_enabled.isChecked()
        candidate.messaging.poll_seconds = self.messaging_poll.value()
        return candidate

    def _sync_status(self) -> None:
        from localvoice.ui.theme import palette_for

        candidate = self._candidate()
        theme = palette_for(candidate.theme)
        using_installed = candidate.llm.backend == "installed"
        self.llm_endpoint.setEnabled(not using_installed)
        self.llm_endpoint.setPlaceholderText(
            "Automatic on this PC"
            if using_installed
            else "http://127.0.0.1:8080/v1/chat/completions"
        )
        self.llm_model.setReadOnly(using_installed)
        status = stt_status(candidate.stt)
        self.stt_status_label.setText(status.detail)
        self.stt_status_label.setStyleSheet(f"color: {theme.success};" if status.ready else "")
        ai = llm_status(candidate.llm)
        self.llm_status_label.setText(ai.detail)
        self.llm_status_label.setStyleSheet(f"color: {theme.success};" if ai.configured else "")

    def _save(self) -> None:
        candidate = self._candidate()
        errors = candidate.validate()
        if candidate.llm.backend == "installed" and not llm_status(candidate.llm).configured:
            errors.append("Select existing models in Setup, or use another Local AI backend.")
        from localvoice.languages import named_sites

        try:
            named_sites(candidate.overlay.websites)
        except ValueError as e:
            errors.append(str(e))
        if not candidate.overlay.widgets:
            errors.append("Choose at least one widget.")
        if len(candidate.overlay.widgets) != sum(bool(c.currentData()) for c in self.widget_slots):
            errors.append("Choose a different widget for each position or use Empty.")

        if candidate.stt.backend != "disabled":
            model = Path(candidate.stt.model_path).expanduser()
            if not candidate.stt.model_path:
                errors.append("Choose an existing local transcription model folder.")
            elif not model.is_dir() or not (model / "model.bin").is_file():
                errors.append(f"Transcription model folder must contain model.bin: {model}")
            elif not (model / "tokenizer.json").is_file():
                errors.append("Choose a complete Whisper folder that includes tokenizer.json.")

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
