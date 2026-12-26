"""TextInputBridge contract: paste + auto-enter, empty text rejected."""

from __future__ import annotations

import pytest

from localvoice.input_bridge import (
    BridgeError,
    FakeBridge,
    TextInputBridge,
    default_bridge,
)


def test_empty_delivery_is_rejected():
    with pytest.raises(BridgeError):
        TextInputBridge().type_and_send("   ", auto_enter=False)


def test_fake_bridge_pastes_and_presses_enter():
    bridge = FakeBridge()
    title = bridge.type_and_send("hello there", auto_enter=True)
    assert title == bridge.focused
    assert bridge.paste_calls == ["hello there"]
    assert len(bridge.enter_calls) == 1


def test_fake_bridge_no_enter_without_auto_send():
    bridge = FakeBridge()
    bridge.type_and_send("just paste", auto_enter=False)
    assert bridge.paste_calls == ["just paste"]
    assert bridge.enter_calls == []


def test_fake_bridge_failure_surfaces_as_bridge_error():
    bridge = FakeBridge(fail=True)
    with pytest.raises(BridgeError):
        bridge.type_and_send("hi", auto_enter=False)


def test_fake_bridge_focus_useful_for_pin_reply():
    bridge = FakeBridge(focused="3 unread messages - WhatsApp")
    assert bridge.focus_window("WhatsApp")
    assert bridge.focus_calls == ["WhatsApp"]


def test_bridge_ignores_whitespace_only_text():
    bridge = FakeBridge()
    with pytest.raises(BridgeError):
        bridge.type_and_send("     ", auto_enter=True)
    assert bridge.paste_calls == []
    assert bridge.enter_calls == []


def test_default_bridge_is_a_concrete_text_bridge():
    bridge = default_bridge()
    assert isinstance(bridge, TextInputBridge)


def test_default_fake_bridge_flag():
    fake = default_fake = FakeBridge()
    assert fake.is_fake() is True
