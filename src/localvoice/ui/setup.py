"""Setup and model management shared with the Settings window."""

import ctypes
import sys
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QFormLayout,
    QComboBox,
    QHBoxLayout,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from localvoice.builtin import installed, runtime, speech_models
from localvoice.models import BRAINS, OLLAMA, SPEECH, install_brain, install_speech
from localvoice.ui.background import Background
from localvoice.ui.widgets import muted, section


def memory():
    if sys.platform == "win32":
        info = (ctypes.c_uint64 * 8)()
        info[0] = ctypes.sizeof(info)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(info)):
            return round(info[1] / 2**30)
    return 0


def check_models(speech, text, vision, progress, cancel):
    """Test only installed models with public, synthetic inputs."""
    from localvoice.config import LlmConfig
    from localvoice.llm import LocalLlmClient
    from localvoice.stt import FasterWhisperTranscriber

    passed = []
    if speech:
        progress("Loading Whisper on this PC…")
        FasterWhisperTranscriber(speech, speech.model_path).check_model()
        passed.append("Speech loaded")
    for model, visual in ((text, False), (vision, True)):
        if cancel.is_set():
            raise ValueError("Test stopped.")
        if not model:
            continue
        progress(f"Testing {model} on this PC…")
        ai = LocalLlmClient(LlmConfig(backend="installed", model=model, timeout_seconds=120))
        ai.cancel = cancel
        if visual:
            from PySide6.QtCore import QBuffer, QIODevice
            from PySide6.QtGui import QColor, QImage

            sample = QImage(256, 256, QImage.Format.Format_RGB32)
            sample.fill(QColor("#0033FF"))
            buffer = QBuffer()
            buffer.open(QIODevice.OpenModeFlag.WriteOnly)
            sample.save(buffer, "PNG")
            ai.image = "data:image/png;base64," + bytes(buffer.data().toBase64()).decode("ascii")
            answer = ai.draft("What is the main color of this image? One word.")
            if "blue" not in answer.casefold():
                raise ValueError(f"{model} responded but did not recognize the blue test image.")
            passed.append("Vision passed")
        else:
            ai.draft("Respond with only the single word Ready.")
            passed.append("Writing responded")
    if not passed:
        raise ValueError("Select a local model to test first.")
    return "   ·   ".join(passed)


class Setup(QWidget):
    def __init__(self, dialog):
        super().__init__()
        self.dialog = dialog
        self.job = Background(self)
        self.job.progress.connect(self.status)
        self.job.failure.connect(self.failed)
        self.job.success.connect(self.ready)
        dialog.finished.connect(lambda _: self.job.abort.set())
        layout = QVBoxLayout(self)
        layout.setSpacing(9)
        layout.addWidget(
            muted(
                "Hover over the eyes to open the notch. Hold Right Ctrl for commands, Right Alt for dictation or use F9 to type."
            )
        )
        ram = memory()
        layout.addWidget(section("On this PC"))
        self.summary = muted("")
        layout.addWidget(self.summary)
        form = QFormLayout()
        self.local_speech = QComboBox()
        self.text_model = QComboBox()
        self.vision_model = QComboBox()
        for word, box in [
            ("Speech", self.local_speech),
            ("Writing and agent", self.text_model),
            ("Screen questions", self.vision_model),
        ]:
            box.setMinimumContentsLength(17)
            box.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
            form.addRow(word, box)
        layout.addLayout(form)
        self.scan = QPushButton("Rescan")
        self.scan.clicked.connect(self.reload)
        self.choose = QPushButton("Use selected models")
        self.choose.setProperty("role", "primary")
        self.choose.clicked.connect(self.apply_models)
        self.check = QPushButton("Test models")
        self.check.setToolTip(
            "Load Whisper, request a short reply and identify a generated color. No microphone or screen capture."
        )
        self.check.clicked.connect(self.test_models)
        buttons = QHBoxLayout()
        for button in (self.scan, self.check, self.choose):
            buttons.addWidget(button)
        layout.addLayout(buttons)
        self.report = muted("Select existing models and save settings. Everything runs locally.")
        self.report.setTextFormat(Qt.TextFormat.PlainText)
        self.report.setWordWrap(True)
        layout.addWidget(self.report)
        self.reload()
        extra = QPushButton("Optional downloads…")
        extra.setCheckable(True)
        layout.addWidget(extra)
        group = QWidget()
        layout.addWidget(group)
        group.hide()
        extra.toggled.connect(group.setVisible)
        layout.addStretch()
        layout = QVBoxLayout(group)
        layout.setContentsMargins(0, 6, 0, 6)
        layout.addWidget(section("Optional model downloads"))
        layout.addWidget(
            muted(
                "Whisper uses Hugging Face. Additional AI models use an existing Ollama server. Downloads start only when you press a Download button."
            )
        )
        self.speech = QComboBox()
        self.speech.addItems(SPEECH)
        self.speech.setCurrentIndex(2 if ram >= 8 else 1)
        self.get_speech = QPushButton("Download Whisper")
        self.get_speech.clicked.connect(lambda: self.begin("speech"))
        layout.addLayout(self.row(self.speech, self.get_speech))
        self.brain = QComboBox()
        self.brain.addItems(BRAINS)
        self.brain.setCurrentIndex(int(ram >= 12))
        self.get_ai = QPushButton("Download AI")
        self.get_ai.clicked.connect(lambda: self.begin("brain"))
        layout.addLayout(self.row(self.brain, self.get_ai))
        ollama = QPushButton("Get Ollama ↗")
        ollama.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl("https://ollama.com/download/windows"))
        )
        self.stop = QPushButton("Pause")
        self.stop.clicked.connect(self.pause)
        self.stop.hide()
        layout.addLayout(self.row(ollama, self.stop))

    def reload(self):
        cfg = self.dialog.config
        self.local_speech.clear()
        self.local_speech.addItem("Keep current speech settings", "")
        for name, path in speech_models(self.dialog.paths.root / "models").items():
            self.local_speech.addItem(
                name.replace("faster-whisper-", "Whisper ").title(), str(path)
            )
            if (
                cfg.stt.backend == "faster_whisper"
                and path.as_posix().casefold()
                == cfg.stt.model_path.replace(chr(92), "/").casefold()
            ):
                self.local_speech.setCurrentIndex(self.local_speech.count() - 1)
        self.text_model.clear()
        self.vision_model.clear()
        self.text_model.addItem("Keep current AI settings", "")
        self.vision_model.addItem("Use writing model if supported", "")
        models = installed()
        engine = runtime()
        for item in models.values():
            label = f"{item.name}    ·    {item.size / 1e9:.1f} GB"
            self.text_model.addItem(label, item.name)
            if item.projector:
                self.vision_model.addItem(label, item.name)
        if engine and cfg.llm.backend == "installed":
            for box, existing in [
                (self.text_model, cfg.llm.model),
                (self.vision_model, cfg.llm.vision_model),
            ]:
                box.setCurrentIndex(max(0, box.findData(existing)))
        self.text_model.setEnabled(bool(engine and models))
        self.vision_model.setEnabled(bool(engine and self.vision_model.count() > 1))
        self.check.setEnabled(self.local_speech.count() > 1 or self.text_model.isEnabled())
        info = "llama.cpp available" if engine else "No local llama.cpp engine"
        self.summary.setText(
            f"{self.local_speech.count() - 1} speech models   ·   {len(models)} AI models   ·   {info}"
        )
        self.summary.setToolTip(str(engine or "Use Local AI for an existing loopback server."))
        self.report.setText("Use selected models, then save settings. No downloads required.")

    def test_models(self):
        from dataclasses import replace

        if self.job.active:
            self.job.abort.set()
            self.status("Stopping the local test…")
            return
        folder = self.local_speech.currentData()
        speech = (
            replace(
                self.dialog._candidate().stt,
                backend="faster_whisper",
                model_path=folder,
            )
            if folder
            else None
        )
        text = self.text_model.currentData()
        vision = self.vision_model.currentData()
        self.kind = "test"
        self.status("Preparing local test…")
        self.busy(True)
        self.job.start(
            lambda progress, cancel: check_models(speech, text, vision, progress, cancel)
        )

    def apply_models(self):
        d = self.dialog
        if self.vision_model.currentData() and not self.text_model.currentData():
            self.status("Select a writing model to use with your screen questions model.")
            return
        folder = self.local_speech.currentData()
        if folder:
            d.stt_model.setText(folder)
            d.stt_backend.setCurrentIndex(1)
            if folder.endswith(".en") or "tiny.en" in folder:
                d.stt_language.setText("en")
        model = self.text_model.currentData()
        if model and self.text_model.isEnabled():
            d.llm_model.setText(model)
            d.llm_endpoint.clear()
            d.llm_backend.setCurrentIndex(d.llm_backend.findData("installed"))
            d.config.llm.vision_model = self.vision_model.currentData()
            d.llm_timeout.setValue(max(120, d.llm_timeout.value()))
        self.status("Selected. Save settings to use the models.")

    def row(self, first, last):
        row = QHBoxLayout()
        row.addWidget(first, 1)
        row.addWidget(last)
        return row

    def status(self, msg):
        self.report.setText(msg)

    def busy(self, active):
        for control in (
            self.speech,
            self.brain,
            self.get_ai,
            self.get_speech,
            self.dialog.save_button,
        ):
            control.setEnabled(not active)
        testing = active and self.kind == "test"
        self.stop.setVisible(active and not testing)
        self.check.setText("Stop test" if testing else "Test models")
        self.local_speech.setEnabled(not active)
        self.text_model.setEnabled(not active and self.text_model.count() > 1 and bool(runtime()))
        self.vision_model.setEnabled(
            not active and self.vision_model.count() > 1 and bool(runtime())
        )
        self.check.setEnabled(
            testing
            or (not active and (self.local_speech.count() > 1 or self.text_model.isEnabled()))
        )
        self.scan.setEnabled(not active)
        self.choose.setEnabled(not active)

    def pause(self):
        self.job.abort.set()
        self.status("Pausing after this network request…")

    def begin(self, kind):
        self.kind = kind
        self.busy(True)
        self.status("Connecting…")
        if kind == "speech":
            model = SPEECH[self.speech.currentText()]
            root = self.dialog.paths.root / "models"
            self.job.start(lambda progress, cancel: install_speech(model, root, progress, cancel))
        else:
            model = BRAINS[self.brain.currentText()]
            self.job.start(lambda progress, cancel: install_brain(model, progress, cancel))

    def failed(self, msg):
        if self.kind == "test" and self.job.abort.is_set():
            msg = "Test stopped."
        self.busy(False)
        self.status(msg)

    def ready(self, value):
        if self.kind == "test":
            self.busy(False)
            self.status("Test stopped." if self.job.abort.is_set() else value)
            return
        d = self.dialog
        if self.kind == "speech":
            d.stt_model.setText(value)
            d.stt_backend.setCurrentIndex(1)
            d.stt_language.setText("auto")
        else:
            d.llm_model.setText(value)
            d.llm_endpoint.setText(OLLAMA + "/v1/chat/completions")
            d.llm_backend.setCurrentIndex(1)
            d.llm_timeout.setValue(max(120, d.llm_timeout.value()))
        self.busy(False)
        self.status("Model ready. Save settings to use it.")
