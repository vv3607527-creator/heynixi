"""Hotkey routing: pure rules plus the guarded listener lifecycle."""

from __future__ import annotations

from localvoice.hotkeys import (
    MODE_COMMAND,
    MODE_DICTATION,
    MODE_HISTORY,
    HotkeyEvent,
    HotkeyFeed,
    HotkeyListener,
    HotkeyRouter,
    VK_F9,
    VK_MENU,
    VK_RCONTROL,
    VK_RMENU,
)


def test_right_ctrl_press_is_command():
    router = HotkeyRouter()
    events = router.push(VK_RCONTROL, is_down=True)
    assert [event.mode for event in events] == [MODE_COMMAND]
    # Key-up produces no event.
    assert router.push(VK_RCONTROL, is_down=False) == []


def test_right_ctrl_repeat_ignored():
    router = HotkeyRouter()
    assert router.push(VK_RCONTROL, is_down=True, is_repeat=True, at=1.0) == []


def test_right_ctrl_double_press_guarded():
    router = HotkeyRouter()
    assert router.push(VK_RCONTROL, is_down=True, at=100.0)
    # A second press within the guard window is skipped.
    assert router.push(VK_RCONTROL, is_down=True, at=100.2) == []
    assert router.push(VK_RCONTROL, is_down=True, at=101.0)  # after guard


def test_right_alt_is_dictation():
    router = HotkeyRouter()
    events = router.push(VK_RMENU, is_down=True, at=5.0)
    assert [event.mode for event in events] == [MODE_DICTATION]
    router.push(VK_RMENU, is_down=False, at=5.2)
    assert router.right_menu_down is False


def test_left_alt_is_ignored():
    router = HotkeyRouter()
    assert router.push(VK_MENU, is_down=True, extended=False, at=2.0) == []


def test_extended_menu_counts_as_right_alt():
    router = HotkeyRouter()
    events = router.push(VK_MENU, is_down=True, extended=True, at=2.0)
    assert [event.mode for event in events] == [MODE_DICTATION]


def test_right_alt_f9_is_single_dictation_not_history():
    router = HotkeyRouter()
    events = router.push(VK_RMENU, is_down=True, at=10.0)
    assert [event.mode for event in events] == [MODE_DICTATION]
    # F9 while Right Alt is held adds no new activation.
    assert router.push(VK_F9, is_down=True, at=10.05) == []
    router.push(VK_RMENU, is_down=False, at=10.1)
    # F9 alone right after the combo is still inside the guard window…
    assert router.push(VK_F9, is_down=True, at=10.2) == []
    # …but a later standalone F9 is the history toggle.
    events = router.push(VK_F9, is_down=True, at=11.0)
    assert [event.mode for event in events] == [MODE_HISTORY]


def test_f9_alone_is_history():
    router = HotkeyRouter()
    router.push(VK_F9, is_down=True, at=1.0)  # warm the guard clock
    events = router.push(VK_F9, is_down=True, at=2.0)
    assert [event.mode for event in events] == [MODE_HISTORY]


def test_plain_right_alt_can_be_disabled():
    router = HotkeyRouter(plain_right_alt=False)
    assert router.push(VK_RMENU, is_down=True, at=1.0) == []
    assert router.right_menu_down is True  # state tracked even when muted
    # F9 while Right Alt is physically held is the combo slot: suppressed.
    assert router.push(VK_F9, is_down=True, at=1.1) == []
    assert router.push(VK_F9, is_down=False, at=1.15) == []
    router.push(VK_RMENU, is_down=False, at=1.2)
    # Right Alt released: F9 alone toggles history (after the guard window).
    events = router.push(VK_F9, is_down=True, at=2.0)
    assert [event.mode for event in events] == [MODE_HISTORY]
    assert router.push(VK_F9, is_down=False, at=2.1) == []
    events = router.push(VK_F9, is_down=True, at=3.0)
    assert [event.mode for event in events] == [MODE_HISTORY]


def test_feed_filters_auto_repeat():
    feed = HotkeyFeed()
    feed.attach(HotkeyRouter())
    assert feed.offer_key(VK_RCONTROL, is_down=True, extended=False, at=100.0)
    # Auto-repeat: same physical key still down.
    assert feed.offer_key(VK_RCONTROL, is_down=True, extended=False, at=100.01) == []
    assert feed.offer_key(VK_RCONTROL, is_down=False, extended=False, at=100.05) == []
    assert feed.offer_key(VK_RCONTROL, is_down=True, extended=False, at=101.0)


def test_feed_queues_events_for_the_main_thread():
    feed = HotkeyFeed()
    feed.put(HotkeyEvent(MODE_HISTORY))
    feed.put(HotkeyEvent(MODE_COMMAND))
    assert [event.mode for event in feed.drain()] == [MODE_HISTORY, MODE_COMMAND]
    assert feed.drain() == []


def test_listener_degrades_without_a_desktop():
    """In tests (and services/offscreen) the hook stays off but harmless."""
    listener = HotkeyListener()
    feed = listener.start(enabled=True, plain_right_alt=True)
    assert feed is not None
    assert listener.available is False
    assert "disabled" in listener.detail


def test_listener_respects_the_settings_flag():
    listener = HotkeyListener()
    listener.start(enabled=False, plain_right_alt=True)
    assert "Settings" in listener.detail or "disabled" in listener.detail
