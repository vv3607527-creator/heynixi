from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from localvoice.config import AssistantConfig  # noqa: E402
from localvoice.paths import AppPaths  # noqa: E402
from localvoice.storage import Storage  # noqa: E402
from localvoice.ui.main_window import MainWindow  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture()
def window(qapp, tmp_path):
    paths = AppPaths.from_root(tmp_path / "data").ensure()
    config = AssistantConfig()
    storage = Storage(paths.db_path)
    win = MainWindow(config, storage, paths)
    yield win
    win.close()
    win.deleteLater()
    # Run deferred deletions synchronously so no Qt object outlives the app.
    loop = QEventLoop()
    QTimer.singleShot(0, loop.quit)
    loop.exec()
    qapp.processEvents()
    if not win._storage_closed:
        storage.close()


def test_window_constructs_with_honest_defaults(window: MainWindow) -> None:
    assert "STT off" in window.stt_pill.text()
    assert "AI off" in window.ai_pill.text()
    assert "disabled" in window.stt_hint.text().lower()
    assert window.notes_panel is not None


def test_theme_toggle_persists(window: MainWindow) -> None:
    assert window.config.theme == "light"
    window._toggle_theme()
    assert window.config.theme == "dark"
    assert window.theme_button.text() == "☀"
    saved = AssistantConfig.load(window.paths.config_path)
    assert saved.theme == "dark"


def test_command_creates_todo_and_note(window: MainWindow) -> None:
    window.command_input.setText("todo: smoke test")
    window._submit_command()
    todos = window.storage.list_todos()
    assert [todo.text for todo in todos] == ["smoke test"]

    window.command_input.setText("note: a local note")
    window._submit_command()
    assert window.storage.list_notes()[0].body == "a local note"


def test_open_app_requires_confirmation_not_auto_executed(
    window: MainWindow, monkeypatch
) -> None:
    window.core.platform = "win32"
    window.system_actions.platform = "win32"
    monkeypatch.setattr(window, "_confirm", lambda *args, **kwargs: False)

    def must_not_run(*args, **kwargs):  # noqa: ANN002, ANN003
        raise AssertionError("open_app executed without confirmation")

    monkeypatch.setattr(window.system_actions, "_popen", must_not_run)
    window.command_input.setText("open notepad")
    window._submit_command()
    assert window._messages[-1][0] == "system"
    assert "cancelled" in window._messages[-1][1].lower()
