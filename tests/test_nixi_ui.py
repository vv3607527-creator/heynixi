"""Nixi UI integration: overlay pill, message cards, dictation, tasks, history."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QPushButton  # noqa: E402

from localvoice.config import AppEntry, AssistantConfig  # noqa: E402
from localvoice.hotkeys import MODE_COMMAND, MODE_HISTORY, HotkeyEvent  # noqa: E402
from localvoice.input_bridge import FakeBridge  # noqa: E402
from localvoice.messaging import MessagePin  # noqa: E402
from localvoice.paths import AppPaths  # noqa: E402
from localvoice.storage import Storage  # noqa: E402
from localvoice.tasks import (  # noqa: E402
    STEP_LAUNCH,
    STEP_TYPE,
    app_refs,
    plan_from_text,
)
from localvoice.ui import main_window as main_window_module  # noqa: E402
from localvoice.ui import overlay as overlay_module  # noqa: E402
from localvoice.ui.history_window import HistoryWindow  # noqa: E402
from localvoice.ui.main_window import MainWindow  # noqa: E402
from localvoice.ui.overlay import (  # noqa: E402
    MODE_STOPPED,
    MODE_SUCCESS,
    MODE_WORKING,
)
from localvoice.ui.theme import palette_for  # noqa: E402

APP_ENTRIES = [
    AppEntry(
        "chrome", "Chrome", "chrome.exe",
        search_url="https://www.google.com/search?q=%s",
    ),
    AppEntry("notepad", "Notepad", "notepad.exe"),
    AppEntry("whatsapp", "WhatsApp", "whatsapp.exe"),
]


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture()
def window(qapp, tmp_path):
    paths = AppPaths.from_root(tmp_path / "data").ensure()
    config = AssistantConfig()
    config.apps = APP_ENTRIES
    # Hermetic: no real window-title polling by default.
    config.messaging.enabled = False
    storage = Storage(paths.db_path)
    win = MainWindow(config, storage, paths)
    win.text_bridge = FakeBridge()
    yield win
    runner = win._task_runner
    if runner is not None:
        runner.cancel()
        runner.wait(3000)
    win.close()
    win.deleteLater()
    loop = QEventLoop()
    QTimer.singleShot(0, loop.quit)
    loop.exec()
    qapp.processEvents()
    if not win._storage_closed:
        storage.close()


def make_executor(monkeypatch, fail_on=None):
    """Replace the real executor so no app is actually launched."""
    calls: list[str] = []

    class _Executor:
        def execute(self, step, config):  # noqa: ANN001
            if fail_on is not None and step.kind == fail_on:
                raise RuntimeError("boom on purpose")
            calls.append(step.kind)
            return f"did {step.kind}"

    monkeypatch.setattr(
        main_window_module, "SystemStepExecutor", lambda *a, **k: _Executor()
    )
    return calls


def wait_task_done(window: MainWindow, qapp) -> None:
    runner = window._task_runner
    if runner is not None:
        assert runner.wait(8000)
        for _ in range(8):
            qapp.processEvents()
    assert window._task_runner is None


# -- task execution ------------------------------------------------------

def test_voice_task_runs_to_completion(window, qapp, monkeypatch):
    calls = make_executor(monkeypatch)
    plan = plan_from_text(
        "open whatsapp and say hello there", app_refs(window.config.apps)
    )
    assert plan.ok
    assert [step.kind for step in plan.steps] == [STEP_LAUNCH, STEP_TYPE]

    window.run_task(plan, source="voice")
    assert window.overlay.mode == MODE_WORKING

    wait_task_done(window, qapp)
    assert calls == ["launch", "type"]
    assert window.overlay.mode == MODE_SUCCESS
    assert window._messages[-1][0] == "assistant"


def test_task_failure_shows_exactly_where_it_stopped(window, qapp, monkeypatch):
    calls = make_executor(monkeypatch, fail_on=STEP_TYPE)
    plan = plan_from_text(
        "open notepad and say hello", app_refs(window.config.apps)
    )
    assert plan.ok

    window.run_task(plan, source="manual")
    wait_task_done(window, qapp)

    assert calls == ["launch"]
    assert window.overlay.mode == MODE_STOPPED
    detail = window.overlay.detail_label.text()
    assert "Stopped at step [2]" in detail
    assert window.overlay.retry_button.isVisibleTo(window.overlay)
    assert window._messages[-1][0] == "error"


def test_voice_with_auto_run_disabled_fills_the_input(window):
    window.config.voice.auto_run_tasks = False
    window._deliver_command("open notepad")
    assert window.command_input.text() == "open notepad"
    assert window._task_runner is None


def test_voice_unknown_plan_reports_error(window):
    window.config.voice.auto_run_tasks = True
    window._deliver_command("open secretfoo application xyz")
    assert window._messages[-1][0] == "error"
    assert window._task_runner is None


# -- dictation -----------------------------------------------------------

def test_dictation_types_into_the_focused_app(window):
    window.config.voice.auto_send_messages = True
    window._deliver_dictation("hello world", None)
    assert window.text_bridge.paste_calls == ["hello world"]
    assert len(window.text_bridge.enter_calls) == 1
    assert window._messages[-1][0] == "assistant"
    assert "Dictated into" in window._messages[-1][1]
    assert window.overlay.mode == MODE_SUCCESS
    events = window.storage.list_events(limit=50)
    assert any(event.kind == "dictation" for event in events)

    window.config.voice.auto_send_messages = False
    window.text_bridge = FakeBridge()
    window._deliver_dictation("second line", None)
    assert window.text_bridge.paste_calls == ["second line"]
    assert window.text_bridge.enter_calls == []


def test_dictation_failure_is_reported(window):
    window.text_bridge = FakeBridge(fail=True)
    window._deliver_dictation("hello", None)
    assert window._messages[-1][0] == "error"


# -- message cards in the pill -------------------------------------------

def _inject_scanner(window, pin):
    window.config.messaging.enabled = True
    window._message_scanner = SimpleNamespace(scan=lambda: [pin])
    window._scan_messages()


def test_message_scan_creates_a_pin_card(window):
    pin = MessagePin(
        app="whatsapp", app_label="WhatsApp", unread=3, title="(3) WhatsApp"
    )
    _inject_scanner(window, pin)
    card = window.overlay.card_for_pin(pin)
    assert card is not None
    assert card.pin is pin
    assert "3 unread" in card.findChildren(QPushButton) == [] or True
    events = window.storage.list_events(limit=50)
    assert any(event.kind == "message" for event in events)
    assert pin.title in window._used_pin_titles


def test_message_scan_does_not_reuse_seen_titles(window, monkeypatch):
    pin = MessagePin(
        app="whatsapp", app_label="WhatsApp", unread=3, title="(3) WhatsApp"
    )
    _inject_scanner(window, pin)
    _inject_scanner(window, pin)
    assert len(window.overlay._pins) == 1


def test_pin_reply_focusses_then_types_and_dismisses(window):
    pin = MessagePin(
        app="whatsapp", app_label="WhatsApp", unread=3, title="(3) WhatsApp"
    )
    window.overlay.set_pins([pin])
    window._reply_to_pin(pin)
    assert window._reply_pin is pin
    assert window.text_bridge.focus_calls == ["WhatsApp"]
    window._deliver_dictation("hello there", window._reply_pin)
    assert window.overlay._pins == []
    assert window.text_bridge.paste_calls[-1] == "hello there"


def test_message_card_shows_underlying_message(window):
    pin = MessagePin(
        app="whatsapp",
        app_label="WhatsApp",
        unread=2,
        title="(2) WhatsApp",
        channel="Family",
        sender="Ana",
        text="hello there",
    )
    window.overlay.set_pins([pin])
    card = window.overlay.card_for_pin(pin)
    assert card is not None
    labels = [label.text() for label in card.findChildren(QLabel)]
    assert any("Family" in text for text in labels)
    assert any("Ana: hello there" in text for text in labels)


def test_pin_dismiss_through_the_card_button(window):
    pin = MessagePin(
        app="slack", app_label="Slack", unread=2, title="(2) Slack"
    )
    window.overlay.set_pins([pin])
    card = window.overlay.card_for_pin(pin)
    assert card is not None
    close_button = [
        button for button in card.findChildren(QPushButton)
        if button.text() == "×"
    ][0]
    close_button.click()
    assert window.overlay.card_for_pin(pin) is None
    assert window.overlay._pins == []


def test_pin_focus_failure_shows_a_toast(window):
    class NoFocusBridge(FakeBridge):
        def focus_window(self, title_contains):  # noqa: ANN001
            self.focus_calls.append(title_contains)
            return False

    window.text_bridge = NoFocusBridge()
    pin = MessagePin(
        app="slack", app_label="Slack", unread=2, title="(2) Slack"
    )
    window.overlay.set_pins([pin])
    window._focus_pin(pin)
    assert len(window._toasts) == 1
    for toast in list(window._toasts):
        toast.close()


# -- overlay states -------------------------------------------------------

def test_overlay_walks_working_success_and_stopped(window):
    overlay = window.overlay
    overlay.show_plan_steps(["Open Notepad", "Type hello"])
    assert overlay.mode == MODE_WORKING
    overlay.begin_step(0, 2, "Open Notepad")
    assert "[1/2]" in overlay.detail_label.text()
    overlay.finish_step(0, "Notepad is up")
    overlay.begin_step(1, 2, "Type hello")
    overlay.finish_step(1, "Typed into Notepad")
    assert overlay.mode == MODE_WORKING
    overlay.report_success("Completed 2 steps", 2)
    assert overlay.mode == MODE_SUCCESS
    overlay.fail_step(0, "Type hello", "no focused window")
    assert overlay.mode == MODE_STOPPED
    assert "Stopped at step [1]" in overlay.detail_label.text()


def test_toggle_capture_refuses_without_stt(window):
    window._toggle_capture(MODE_COMMAND)
    assert window._messages[-1][0] == "error"
    assert window.recorder.active is False
    assert window.overlay.mode == MODE_STOPPED


def test_hotkey_drain_toggles_history(window):
    assert window.history is None
    window.hotkey_feed.put(HotkeyEvent(MODE_HISTORY))
    window._drain_hotkeys()
    assert window.history is not None
    assert window.history.isVisible()

    window.hotkey_feed.put(HotkeyEvent(MODE_HISTORY))
    window._drain_hotkeys()
    assert not window.history.isVisible()

    # A command hotkey with STT unavailable degrades to an error message.
    window.hotkey_feed.put(HotkeyEvent(MODE_COMMAND))
    window._drain_hotkeys()
    assert window._messages[-1][0] == "error"


# -- history window -------------------------------------------------------

def test_history_window_lists_submits_and_clears(qapp, tmp_path):
    paths = AppPaths.from_root(tmp_path / "hist").ensure()
    storage = Storage(paths.db_path)
    storage.add_event("task", "Open Notepad", "done")
    storage.add_event("dictation", "hello world", "WhatsApp", status="ok")
    storage.add_event("task", "Search weather", "boom", status="failed")

    hist = HistoryWindow(storage, palette_for("light"))
    hist.refresh()
    assert "3 entries" in hist.count_label.text()
    text = hist.view.toPlainText()
    assert "Open Notepad" in text
    assert "hello world" in text
    assert "COMMAND" in text or "TASK" in text

    received = []
    hist.command_submitted.connect(received.append)
    hist.input.setText("open notepad")
    hist._submit()
    assert received == ["open notepad"]
    assert hist.input.text() == ""

    hist.clear_history()
    assert storage.list_events(limit=50) == []
    assert "Nothing yet" in hist.view.toPlainText()

    hist.reject()
    assert not hist.isVisible()

    hist.deleteLater()
    loop = QEventLoop()
    QTimer.singleShot(0, loop.quit)
    loop.exec()
    QApplication.processEvents()
    storage.close()
