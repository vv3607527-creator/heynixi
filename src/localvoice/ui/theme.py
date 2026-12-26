"""Light and dark themes for the LocalVoice desktop UI."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from string import Template

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication


@dataclass(frozen=True)
class ThemePalette:
    name: str
    bg: str
    card: str
    card2: str
    input: str
    text: str
    muted: str
    border: str
    accent: str
    accent_hover: str
    accent_soft: str
    danger: str
    success: str
    warning: str
    on_accent: str = "#ffffff"


PALETTES = {
    "light": ThemePalette(
        name="light",
        bg="#F6F6F9",
        card="#ffffff",
        card2="#F6F6F9",
        input="#FFFFFF",
        text="#101114",
        muted="#626972",
        border="#E3E5E8",
        accent="#3882F6",
        accent_hover="#2868CE",
        accent_soft="#EAF2FE",
        danger="#b42318",
        success="#157347",
        warning="#9a6700",
    ),
    "dark": ThemePalette(
        name="dark",
        bg="#101114",
        card="#191A1E",
        card2="#26282D",
        input="#141518",
        text="#F5F6F8",
        muted="#9CA2AD",
        border="#303238",
        accent="#3882F6",
        accent_hover="#3b82f6",
        accent_soft="#1E3353",
        danger="#ff7b72",
        success="#3fb950",
        warning="#d29922",
    ),
}

_QSS = Template(
    """
    * {
        font-family: "Segoe UI Variable Display", "Segoe UI", "Noto Sans", sans-serif;
        font-size: 13px;
        outline: none;
    }
    QWidget {
        color: $text;
    }
    QWidget#Root {
        background: $bg;
        border: 1px solid $border;
        border-radius: 26px;
    }
    QScrollArea {
        background: transparent;
        border: none;
    }
    QScrollArea > QWidget > QWidget {
        background: transparent;
    }
    QDialog {
        background: $bg;
    }
    QWidget#DialogRoot {
        background: $bg;
    }
    QFrame#Card {
        background: $card;
        border: 1px solid $border;
        border-radius: 14px;
    }
    QFrame#SoftCard {
        background: $card2;
        border: 1px solid $border;
        border-radius: 10px;
    }
    QLabel {
        background: transparent;
    }
    QLabel[muted="true"] {
        color: $muted;
    }
    QLabel[role="title"] {
        font-size: 27px;
        font-weight: 700;
        letter-spacing: -1px;
    }
    QLabel[role="section"] {
        font-size: 12px;
        font-weight: 600;
        color: $muted;
    }
    QLabel[role="pill"] {
        background: $card2;
        border: 1px solid $border;
        border-radius: 9px;
        padding: 2px 8px;
        font-size: 11px;
        color: $muted;
    }
    QLabel[role="pill"][state="on"] {
        background: $accent_soft;
        border-color: $accent_soft;
        color: $accent;
    }
    QLabel[role="pill"][state="warn"] {
        background: $card2;
        border-color: $warning;
        color: $warning;
    }
    QLabel#Wordmark {
        font-size: 24px;
        font-weight: 700;
        letter-spacing: -1.1px;
    }
    QLineEdit#Command {
        border-radius: 23px;
        padding: 0 18px;
        font-size: 15px;
        background: $bg;
    }
    QPushButton[role="send"] {
        border-radius: 22px;
        padding: 0;
        background: $accent;
        border: none;
    }
    QPushButton[role="send"]:hover { background: $accent_hover; }
    QPushButton[role="ghost"]:checked { background: $accent_soft; }
    QPushButton:focus { border-color: $accent; }
    QListWidget#SettingsNav {
        border: none;
        padding: 0;
        background: transparent;
    }
    QListWidget#SettingsNav::item {
        padding: 10px 14px;
        font-size: 14px;
        border-radius: 12px;
        margin: 1px;
    }
    QListWidget#SettingsNav::item:selected { background: $accent; color: white; }
    QListWidget#SettingsNav::item:hover:!selected { background: $card; }
    QFrame#SettingsSheet { background: $card; border-radius: 20px; }
    QTextEdit#Conversation {
        background: $input;
        border: 1px solid $border;
        border-radius: 10px;
        padding: 8px;
        selection-background-color: $accent;
        selection-color: $on_accent;
    }
    QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QSpinBox, QDateTimeEdit {
        background: $input;
        border: 1px solid $border;
        border-radius: 8px;
        padding: 7px 10px;
        selection-background-color: $accent;
        selection-color: $on_accent;
    }
    QComboBox::drop-down { border: none; width: 25px; }
    QComboBox::down-arrow { image: url($chevron); width: 14px; height: 14px; }
    QSpinBox::up-button, QSpinBox::down-button { border: none; width: 22px; }
    QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus,
    QSpinBox:focus, QDateTimeEdit:focus {
        border: 1px solid $accent;
    }
    QLineEdit:disabled, QPlainTextEdit:disabled, QTextEdit:disabled,
    QComboBox:disabled, QSpinBox:disabled, QDateTimeEdit:disabled {
        color: $muted;
        background: $card2;
    }
    QPushButton {
        background: $card2;
        border: 1px solid $border;
        border-radius: 16px;
        padding: 7px 13px;
        font-weight: 600;
        color: $text;
    }
    QPushButton:hover {
        background: $card;
        border-color: $accent;
    }
    QPushButton:pressed {
        background: $accent_soft;
    }
    QPushButton[role="primary"] {
        background: $accent;
        border: 1px solid $accent;
        color: $on_accent;
        font-weight: 600;
    }
    QPushButton[role="primary"]:hover {
        background: $accent_hover;
        border-color: $accent_hover;
    }
    QPushButton[role="ghost"] {
        background: transparent;
        border: 1px solid transparent;
        padding: 5px 7px;
        color: $muted;
    }
    QPushButton[role="ghost"]:hover {
        background: $card2;
        color: $text;
        border-color: $border;
    }
    QPushButton[role="danger"] {
        color: $danger;
    }
    QPushButton:disabled {
        color: $muted;
        background: $card2;
        border-color: $border;
    }
    QToolButton {
        background: transparent;
        border: 1px solid transparent;
        border-radius: 7px;
        padding: 4px;
        color: $muted;
    }
    QToolButton:hover {
        background: $card2;
        border-color: $border;
        color: $text;
    }
    QTabWidget::pane {
        border: 1px solid $border;
        border-radius: 20px;
        background: $card;
        top: 0px;
        padding: 6px;
    }
    QTabWidget::tab-bar {
        alignment: left;
    }
    QTabBar::tab {
        background: transparent;
        color: $muted;
        padding: 7px 16px;
        margin-bottom: 10px;
        font-weight: 600;
        border-radius: 16px;
        margin-right: 3px;
    }
    QTabBar::tab:hover {
        color: $text;
        background: $card2;
    }
    QTabBar::tab:selected {
        color: $bg;
        background: $text;
        font-weight: 600;
    }
    QListWidget, QTableWidget {
        background: $input;
        border: 1px solid $border;
        border-radius: 8px;
        padding: 3px;
        alternate-background-color: $card2;
    }
    QListWidget::item {
        padding: 5px 6px;
        border-radius: 6px;
        color: $text;
    }
    QListWidget::item:hover {
        background: $card2;
    }
    QListWidget::item:selected {
        background: $accent_soft;
        color: $accent;
    }
    QCheckBox {
        spacing: 7px;
        color: $text;
    }
    QCheckBox::indicator {
        width: 15px;
        height: 15px;
        border: 1px solid $border;
        border-radius: 4px;
        background: $input;
    }
    QCheckBox::indicator:checked {
        image: url($check);
        background: $accent;
        border-color: $accent;
    }
    QScrollBar:vertical {
        background: transparent;
        width: 9px;
        margin: 2px;
    }
    QScrollBar::handle:vertical {
        background: $border;
        min-height: 24px;
        border-radius: 4px;
    }
    QScrollBar::handle:vertical:hover {
        background: $muted;
    }
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
        background: transparent;
        height: 0;
    }
    QScrollBar:horizontal {
        background: transparent;
        height: 9px;
    }
    QScrollBar::handle:horizontal {
        background: $border;
        min-width: 24px;
        border-radius: 4px;
    }
    QToolTip {
        background: $card;
        color: $text;
        border: 1px solid $border;
        padding: 5px;
    }
    QGroupBox {
        border: 1px solid $border;
        border-radius: 10px;
        margin-top: 13px;
        padding-top: 9px;
        font-weight: 600;
    }
    QGroupBox::title {
        subcontrol-origin: margin;
        left: 10px;
        padding: 0 4px;
        color: $muted;
    }
    QMenu {
        background: $card;
        border: 1px solid $border;
        padding: 4px;
    }
    QMenu::item {
        padding: 6px 18px;
        border-radius: 5px;
    }
    QMenu::item:selected {
        background: $accent_soft;
        color: $accent;
    }
    QWidget#Toast {
        background: $card;
        border: 1px solid $accent;
        border-radius: 12px;
    }
    QFrame#ToastTitle {
        background: transparent;
    }
    """
)


def palette_for(mode: str) -> ThemePalette:
    return PALETTES.get(mode, PALETTES["light"])


def build_qss(mode: str) -> str:
    assets = Path(__file__).resolve().parent.parent / "assets"
    icons = {name: "'" + (assets / (name + ".svg")).as_posix() + "'" for name in ("chevron", "check")}
    return _QSS.substitute({**palette_for(mode).__dict__, **icons})


def apply_theme(app: QApplication, mode: str) -> ThemePalette:
    palette = palette_for(mode)
    app.setStyleSheet(build_qss(mode))

    qt_palette = QPalette()
    qt_palette.setColor(QPalette.ColorRole.Window, QColor(palette.bg))
    qt_palette.setColor(QPalette.ColorRole.WindowText, QColor(palette.text))
    qt_palette.setColor(QPalette.ColorRole.Base, QColor(palette.input))
    qt_palette.setColor(QPalette.ColorRole.AlternateBase, QColor(palette.card2))
    qt_palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(palette.card))
    qt_palette.setColor(QPalette.ColorRole.ToolTipText, QColor(palette.text))
    qt_palette.setColor(QPalette.ColorRole.Text, QColor(palette.text))
    qt_palette.setColor(QPalette.ColorRole.Button, QColor(palette.card2))
    qt_palette.setColor(QPalette.ColorRole.ButtonText, QColor(palette.text))
    qt_palette.setColor(QPalette.ColorRole.BrightText, QColor(palette.danger))
    qt_palette.setColor(QPalette.ColorRole.Highlight, QColor(palette.accent))
    qt_palette.setColor(QPalette.ColorRole.HighlightedText, QColor(palette.on_accent))
    qt_palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(palette.muted))
    app.setPalette(qt_palette)
    return palette
