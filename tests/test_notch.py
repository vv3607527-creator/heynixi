import base64

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent, QMimeData, QRect, Qt
from PySide6.QtGui import QColor, QImage, QPixmap
from PySide6.QtWidgets import QApplication, QPushButton

from localvoice.config import AssistantConfig
from localvoice.hotkeys import (
    MODE_CONTINUE,
    MODE_RELEASE,
    VK_RCONTROL,
    VK_RMENU,
    HotkeyRouter,
)
from localvoice.input_bridge import FakeBridge
from localvoice.notch_tools import clean_dictation, web_action
from localvoice.paths import AppPaths
from localvoice.storage import Storage
from localvoice.ui.main_window import MainWindow
from localvoice.ui.overlay import MODE_LISTENING
from localvoice.ui.region import RegionPicker
from localvoice.ui.settings_dialog import SettingsDialog
from localvoice.ui.teleprompter import TeleprompterWindow


@pytest.fixture
def window(tmp_path):
    app = QApplication.instance() or QApplication([])
    paths = AppPaths.from_root(tmp_path).ensure()
    config = AssistantConfig()
    config.messaging.enabled = False
    w = MainWindow(config, Storage(paths.db_path), paths)
    w.text_bridge = FakeBridge()
    yield w
    w.close()
    w.deleteLater()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


def test_start_and_hover(window):
    window.start_desktop()
    o = window.overlay
    assert not window.isVisible() and o.isVisible()
    assert o.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus
    assert o.pos().y() == 0 and o.mini.isVisible() and not o.deck.isVisible()
    assert (o.width(), o.height()) == (272, 48)
    o.expand("Home")
    o._motion.setCurrentTime(300)
    assert (o.width(), o.height()) == (592, 168)
    assert o.deck.isVisible()
    buttons = {b.text(): b for b in o.deck.card.findChildren(QPushButton) if b.isVisible()}
    buttons["Take a note"].click()
    assert window.isVisible() and window.tabs.currentIndex() == 1
    window._tuck_workspace()
    assert o.isVisible() and not window.isVisible()


def test_disabled_notch_opens_workspace(window):
    window.config.overlay.enabled = False
    window.overlay.configure(window.config)
    window.start_desktop()
    assert window.isVisible()
    window._set_overlay(MODE_LISTENING, "Listening")
    assert not window.overlay.isVisible()


def test_appearance_persists(window):
    dialog = SettingsDialog(window.config, window.paths, window)
    dialog.assistant_name.setText("Nova")
    dialog.colors.buttons()[2].click()
    dialog.style_combo.setCurrentText("Polished")
    dialog.shortcuts[1].setCurrentText("Focus")
    dialog.widget_slots[0].setCurrentText("Tokyo")
    dialog.widget_sizes[0].setCurrentIndex(1)
    dialog.dictionary.setPlainText("new vah=Nova")
    dialog._save()
    saved = AssistantConfig.load(window.paths.config_path)
    assert saved.overlay.eye == "Green" and saved.overlay.name == "Nova"
    assert saved.overlay.shortcuts[1] == "Focus"
    assert saved.voice.dictation_style == "polished" and saved.voice.dictionary == "new vah=Nova"
    assert saved.overlay.corner == "top-center"
    assert saved.overlay.widgets[0] == "Asia/Tokyo"
    assert saved.overlay.widget_widths == {"Asia/Tokyo": 2}
    assert window.config.overlay.name == "Nixi"


def test_timer_actions_and_break(window):
    w = window
    w._deliver_command("Set a timer for ten minutes.")
    tools = w.desktop
    assert tools.sessions[0].seconds == 600
    tools.action("Pause timer")
    assert tools.sessions[0].paused is not None
    tools.action("Pause timer")
    assert tools.sessions[0].paused is None
    tools.action("Focus")
    assert tools.sessions[0].kind == "Focus"
    tools.sessions[0].start -= 1501
    tools.tick()
    assert tools.sessions[0].kind == "Break" and tools.sessions[0].seconds == 300
    tools.cycle()
    assert tools.sessions[0].kind == "Timer"
    tools.action("Stop timer")
    tools.action("Stop timer")
    assert not tools.sessions and not tools.clock.isActive()


def test_task_list_and_reminder(window):
    window._deliver_command("Hey Nixi, add milk to my list.")
    assert window.overlay.deck.page == "To-dos"
    todo = window.storage.list_todos()[0]
    assert todo.text == "milk"
    window.desktop.toggle_todo(todo.id, True)
    assert window.storage.list_todos()[0].done
    window.execute_text("make a shopping list with apples, bananas and bread")
    assert len(window.storage.list_todos()) == 4
    window._deliver_command("Remind me at six to call Mom.")
    assert window.storage.list_reminders()[0].text == "call Mom"


def test_shelf_accepts_only_explicit_items(window):
    data = QMimeData()
    data.setText("Sample text")
    deck = window.overlay.deck
    deck.receive(data)
    assert deck.shelf == ["Sample text"]
    deck._paste_or_clear()
    assert deck.shelf == []


def test_hotkey_hold_and_double_tap():
    for key in (VK_RCONTROL, VK_RMENU):
        router = HotkeyRouter()
        router.push(key, is_down=True, at=1)
        assert router.push(key, is_down=False, at=1.8)[0].mode == MODE_RELEASE
    router = HotkeyRouter()
    router.push(VK_RCONTROL, is_down=True, at=0)
    router.push(VK_RCONTROL, is_down=False, at=0.1)
    assert router.push(VK_RCONTROL, is_down=True, at=0.2)[0].mode == MODE_CONTINUE


def test_cleaning_and_dictionary():
    assert (
        clean_dictation("Um, call nick see comma please full stop", "nick see=Nixi")
        == "call Nixi, please."
    )
    assert clean_dictation("Thursday, actually Friday.") == "Friday."
    assert clean_dictation("bullet point bread bullet point milk") == "• bread\n• milk"
    assert clean_dictation("step one mix step two bake") == "1. mix\n2. bake"


def test_wake_gate_discards_unrelated_speech(window):
    assert not window._hands_free
    window._hands_free = "wake"
    window._on_transcribed("add milk to my list")
    assert not window.storage.list_todos() and not window.storage.list_events()
    window._on_transcribed("Hey Nixi, add milk to my list.")
    assert window.storage.list_todos()[0].text == "milk"
    assert window._voice_request("stop listening") == ""
    assert not window._hands_free and not window.recorder.active


def test_compact_entry_and_history(window):
    window.toggle_history()
    dialog = window.history
    assert dialog.panel.isHidden()
    dialog.input.setText("note: test")
    dialog._submit()
    assert not dialog.isVisible()
    assert window.storage.list_notes()[0].body == "test"
    window.toggle_history(expanded=True)
    assert dialog.panel.isVisible()
    assert "note: test" in dialog.view.toPlainText()


def test_only_selected_pixels_are_encoded(window):
    base = QPixmap(100, 80)
    base.fill(QColor("blue"))
    base.setDevicePixelRatio(2)
    picker = RegionPicker(base, QRect(0, 0, 50, 40))
    picker.selection = QRect(4, 5, 12, 13)
    image = QImage.fromData(base64.b64decode(picker.encoded().split(",")[1]))
    assert image.width() == 24 and image.height() == 26


def test_web_commands_require_approval(window, monkeypatch):
    assert web_action("open example.com") == "https://example.com/"
    assert web_action("open file:///C:/abc") is None
    assert web_action("search the web for a & b").endswith("a+%26+b")
    monkeypatch.setattr(window, "_confirm", lambda *args: False)
    window.execute_text("open youtube")
    assert "cancelled" in window._messages[-1][1]


def test_teleprompter_seek(window):
    widget = TeleprompterWindow("A long script.\n" * 90)
    widget.show()
    QApplication.processEvents()
    widget._step(1)
    assert widget.seek.value() > 0
    widget.seek.setValue(55)
    assert widget.text.verticalScrollBar().value() == 55
    widget.close()
    widget.deleteLater()
