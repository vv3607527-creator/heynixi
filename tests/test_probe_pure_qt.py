from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def test_plain_label(qapp):
    label = QLabel("hello")
    timer = QTimer()
    timer.setSingleShot(True)
    assert label.text() == "hello"
    assert timer.isActive() is False


def test_plain_label_two(qapp):
    label = QLabel("world")
    assert label.text() == "world"
