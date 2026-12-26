"""Explicit-only teleprompter window with manual scroll controls."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont, QTextCursor
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from localvoice.ui.widgets import heading, muted


class ScriptView(QTextEdit):
    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton and not self.textCursor().hasSelection():
            cursor = self.cursorForPosition(event.position().toPoint())
            cursor.select(QTextCursor.SelectionType.WordUnderCursor)
            self.setTextCursor(cursor)
            bar = self.verticalScrollBar()
            bar.setValue(bar.value() + self.cursorRect(cursor).top() - self.height() // 3)


class TeleprompterWindow(QWidget):
    def __init__(
        self,
        script: str,
        *,
        font_size: int = 38,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setWindowTitle("LocalVoice teleprompter")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.setObjectName("DialogRoot")
        self.resize(900, 560)
        self._font_size = max(18, min(96, int(font_size)))
        self._playing = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        header = QHBoxLayout()
        header.addWidget(heading("Teleprompter"))
        header.addWidget(muted("Local text only · no screen reading"), 1)
        layout.addLayout(header)

        controls = QHBoxLayout()
        self.play_button = QPushButton("Start")
        self.play_button.setProperty("role", "primary")
        self.play_button.clicked.connect(self._toggle_play)
        controls.addWidget(self.play_button)

        controls.addWidget(QLabel("Speed"))
        self.speed = QSlider(Qt.Orientation.Horizontal)
        self.speed.setRange(1, 12)
        self.speed.setValue(3)
        self.speed.setFixedWidth(120)
        controls.addWidget(self.speed)

        controls.addWidget(QLabel("Size"))
        smaller = QPushButton("A−")
        smaller.clicked.connect(lambda: self._change_font(-4))
        controls.addWidget(smaller)
        larger = QPushButton("A+")
        larger.clicked.connect(lambda: self._change_font(4))
        controls.addWidget(larger)

        self.spacing = QCheckBox("Large spacing")
        self.spacing.setToolTip("Increase line spacing for easier reading.")
        self.spacing.toggled.connect(self._apply_spacing)
        controls.addWidget(self.spacing)
        controls.addStretch(1)
        close = QPushButton("Close")
        close.clicked.connect(self.close)
        controls.addWidget(close)
        layout.addLayout(controls)

        self.text = ScriptView()
        self.text.setReadOnly(True)
        self.text.setPlainText(script)
        self.text.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        self.text.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        layout.addWidget(self.text, 1)
        bar = self.text.verticalScrollBar()
        scrub = QHBoxLayout()
        previous = QPushButton("Previous line")
        following = QPushButton("Next line")
        previous.clicked.connect(lambda: self._step(-1))
        following.clicked.connect(lambda: self._step(1))
        self.seek = QSlider(Qt.Orientation.Horizontal)
        self.seek.setRange(0, bar.maximum())
        bar.rangeChanged.connect(self.seek.setRange)
        bar.valueChanged.connect(self.seek.setValue)
        self.seek.valueChanged.connect(bar.setValue)
        scrub.addWidget(previous)
        scrub.addWidget(self.seek, 1)
        scrub.addWidget(following)
        layout.addLayout(scrub)

        self.hint = muted("Click a word to jump to it, or drag the slider.")
        layout.addWidget(self.hint)

        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._advance)
        self._apply_font()
        self.text.moveCursor(QTextCursor.MoveOperation.Start)
        self.text.setFocus()

    def _apply_font(self) -> None:
        font = QFont("Segoe UI", self._font_size)
        font.setWeight(QFont.Weight.Medium)
        self.text.setFont(font)
        self.text.document().setDefaultFont(font)
        self._apply_spacing()

    def _apply_spacing(self) -> None:
        spacing = 150 if self.spacing.isChecked() else 112
        self.text.setStyleSheet(
            f"QTextEdit {{ font-size:{self._font_size}pt; line-height: {spacing}%; padding: 14px 22px; }}"
        )

    def _step(self, direction):
        bar = self.text.verticalScrollBar()
        bar.setValue(bar.value() + direction * self.text.fontMetrics().lineSpacing())

    def _change_font(self, delta: int) -> None:
        self._font_size = max(18, min(96, self._font_size + delta))
        self._apply_font()

    def _toggle_play(self) -> None:
        self._playing = not self._playing
        if self._playing:
            self.play_button.setText("Pause")
            self._timer.start()
        else:
            self.play_button.setText("Start")
            self._timer.stop()

    def _advance(self) -> None:
        bar = self.text.verticalScrollBar()
        if bar.value() >= bar.maximum():
            self._timer.stop()
            self._playing = False
            self.play_button.setText("Start")
            self.hint.setText("End of script.")
            return
        bar.setValue(min(bar.maximum(), bar.value() + self.speed.value()))

    def closeEvent(self, event) -> None:  # noqa: ANN001
        self._timer.stop()
        super().closeEvent(event)
