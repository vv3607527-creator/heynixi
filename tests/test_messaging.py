"""Unread-window-title parsing for the messaging pill cards."""

from __future__ import annotations

from localvoice.messaging import MessagePin, apply_toasts, parse_window_title


def test_unread_whatsapp_title_becomes_a_pin():
    pin = parse_window_title("(3) WhatsApp", watch=["WhatsApp"])
    assert pin is not None
    assert pin.app == "whatsapp"
    assert pin.app_label == "WhatsApp"
    assert pin.unread == 3
    assert pin.title == "(3) WhatsApp"


def test_zero_unread_is_not_a_pin():
    assert parse_window_title("(0) WhatsApp", watch=["WhatsApp"]) is None


def test_no_unread_marker_is_not_a_pin():
    assert parse_window_title("WhatsApp", watch=["WhatsApp"]) is None


def test_unrelated_window_is_not_a_pin():
    assert (
        parse_window_title(
            "Weather · Wikipedia — Google Chrome", watch=["WhatsApp", "Slack"]
        )
        is None
    )


def test_custom_watch_names_match_literally():
    pin = parse_window_title("(7) MyChat Pro — chats", watch=["MyChat Pro"])
    assert pin is not None
    assert pin.app.startswith("custom:")
    assert pin.unread == 7


def test_word_boundary_avoids_substring_accidents():
    # "WhatsappThing" must not count as WhatsApp.
    assert parse_window_title("(1) WhatsappThing", watch=["WhatsApp"]) is None
    # A real title with a word boundary and a marker counts.
    assert (
        parse_window_title("(1) WhatsApp Web beta", watch=["WhatsApp"]) is not None
    )


def test_slack_and_teams_supported():
    slack = parse_window_title("(2) Slack", watch=["Slack"])
    assert slack is not None and slack.app == "slack"
    teams = parse_window_title("(5) Microsoft Teams", watch=["Microsoft Teams"])
    assert teams is not None
    assert teams.app == "teams"
    assert teams.app_label == "Microsoft Teams"


def test_watch_list_without_marker_stays_silent():
    assert (
        parse_window_title("A conversation about Slack", watch=["Slack"]) is None
    )


def test_pin_dataclass_roundtrip():
    pin = MessagePin(app="whatsapp", app_label="WhatsApp", unread=4, title="t")
    assert pin.unread == 4
    assert pin.hwnd == 0
    assert pin.sender == ""
    assert pin.text == ""
    assert pin.channel == ""
    assert pin.at is None


# -- Windows toast-history reader (underlying message evidence) ------------

import sqlite3
import time

import pytest

from localvoice.toasts import (  # noqa: E402
    ToastInfo,
    clean_toast_text,
    filetime_to_unix,
    match_toast_app,
    parse_toast_texts,
    read_recent_toasts,
    split_message,
)


def test_filetime_to_unix():
    # 2026-11-04 real capture: 134383406131306707 ticks (~100ns since 1601).
    unix = filetime_to_unix(134383406131306707)
    assert unix == pytest.approx(
        134383406131306707 / 10_000_000 - 11_644_473_600
    )
    assert filetime_to_unix(None) is None
    assert filetime_to_unix("junk") is None
    assert filetime_to_unix(0) is None


def test_clean_toast_text_strips_bidi_marks():
    raw = "\u202a~\u202fVaibhav Sisinty\u200e\u2069"
    cleaned = clean_toast_text(raw)
    assert cleaned == "~ Vaibhav Sisinty"
    assert "\u200e" not in cleaned
    assert "\u202f" not in cleaned


def test_parse_toast_texts_handles_str_bytes_and_junk():
    xml = "<toast><text>Chat</text><text>Ana: hi\u200e</text></toast>"
    assert parse_toast_texts(xml) == ["Chat", "Ana: hi"]
    assert parse_toast_texts(xml.encode("utf-8")) == ["Chat", "Ana: hi"]
    assert parse_toast_texts("") == []
    assert parse_toast_texts(None) == []
    assert parse_toast_texts("<toast><text>broken") == []


def test_split_message_variants():
    assert split_message("~ Vaibhav Sisinty : hello world") == (
        "Vaibhav Sisinty",
        "hello world",
    )
    assert split_message("Ana\nping you later") == ("Ana", "ping you later")
    assert split_message("just a plain message") == ("", "just a plain message")
    assert split_message("") == ("", "")
    assert split_message("  ") == ("", "")


def test_match_toast_app_aumids_and_custom_tokens():
    assert (
        match_toast_app(
            "5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App", ["WhatsApp", "Slack"]
        )
        == "whatsapp"
    )
    assert (
        match_toast_app("91750D7E.Slack_8she8kybcnzg4!Slack", ["WhatsApp", "Slack"])
        == "slack"
    )
    assert match_toast_app("MSTeams_8wekyb3d8bbwe!MSTeams", ["teams"]) == "teams"
    assert match_toast_app("SystemToast.Nothing.ToMatch", ["Slack"]) is None
    # A custom watch name key, matching containment in the AUMID.
    assert match_toast_app("MyChat Pro Desktop!App", ["MyChat Pro"]) == (
        "custom:mychat pro"
    )
    assert match_toast_app(None, ["Slack"]) is None
    assert match_toast_app("91750D7E.Slack_8she8kybcnzg4!Slack", []) is None


_WHATSAPP_TOAST_XML = (
    "<toast>"
    "<text>\u202aIND-146 | Staying Ahead Club\u200e</text>"
    "<text>~\u202fVaibhav Sisinty\u200e: The best AI in the world just scored zero."
    "</text>"
    "</toast>"
)


def _make_wpn_db(path, *, real_now: float) -> None:
    """A tiny synthetic wpndatabase mirroring the real schema."""
    ticks = lambda age_s: int(  # noqa: E731
        (real_now - age_s + 11_644_473_600) * 10_000_000
    )
    db = sqlite3.connect(str(path))
    db.executescript(
        """
        create table NotificationHandler (
            RecordId integer primary key, PrimaryId text
        );
        create table Notification (
            HandlerId integer, Payload blob, ArrivalTime integer, Type text
        );
        """
    )
    db.executemany(
        "insert into NotificationHandler values (?, ?)",
        [
            (1, "5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"),
            (2, "91750D7E.Slack_8she8kybcnzg4!Slack"),
            (3, "NVIDIACorp.NVIDIAControlPanel_56jybvy8sckqj!NVIDIAControlPanel"),
        ],
    )
    rows = [
        # Newest harmless signal first: an unrelated app.
        (3, "<toast><text>GPU fan spinning</text></toast>", ticks(10), "toast"),
        # Older WhatsApp toast, outside the 24h default window when compared
        # with a 100s-newer one: proves "newest per app wins".
        (
            1,
            _WHATSAPP_TOAST_XML,
            ticks(24 * 3600 + 7200),
            "toast",
        ),
        # Current WhatsApp toast.
        (1, _WHATSAPP_TOAST_XML, ticks(100), "toast"),
        # A WhatsApp badge row: Type filter must skip it.
        (1, "<badge/>", ticks(90), "badge"),
        # Slack, delivered as bytes (real DBs return both shapes).
        (
            2,
            b"<toast><text>Team standups</text><text>Ana\nping you later</text>"
            b"</toast>",
            ticks(200),
            "toast",
        ),
    ]
    db.executemany(
        "insert into Notification values (?, ?, ?, ?)", rows
    )
    db.commit()
    db.close()


def test_read_recent_toasts_from_synthetic_wpn_db(tmp_path):
    db = tmp_path / "wpndatabase.db"
    real_now = time.time()
    _make_wpn_db(db, real_now=real_now)

    toasts = read_recent_toasts(
        ["WhatsApp", "Slack"], db_path=str(db), now=real_now
    )

    assert set(toasts) == {"whatsapp", "slack"}

    wa = toasts["whatsapp"]
    assert wa.app == "whatsapp"
    assert wa.app_label == "WhatsApp"
    assert wa.channel == "IND-146 | Staying Ahead Club"
    assert wa.sender == "Vaibhav Sisinty"
    assert wa.body == "The best AI in the world just scored zero."
    assert wa.at == pytest.approx(real_now - 100, abs=0.05)

    slack = toasts["slack"]
    assert slack.sender == "Ana"
    assert slack.body == "ping you later"

    # The unrelated toast handler must never appear.
    assert not any("nvidia" in key for key in toasts)


def test_read_recent_toasts_respects_max_age(tmp_path):
    db = tmp_path / "wpndatabase.db"
    real_now = time.time()
    _make_wpn_db(db, real_now=real_now)
    assert read_recent_toasts(
        ["WhatsApp", "Slack"], db_path=str(db), now=real_now, max_age_s=10
    ) == {}


def test_read_recent_toasts_missing_db_is_empty(tmp_path):
    assert (
        read_recent_toasts(["Slack"], db_path=str(tmp_path / "nope.db")) == {}
    )
    assert read_recent_toasts([]) == {}


def test_apply_toasts_merges_evidence_and_passes_through():
    pins = [
        MessagePin(
            app="whatsapp", app_label="WhatsApp", unread=3, title="(3) WhatsApp"
        ),
        MessagePin(app="slack", app_label="Slack", unread=1, title="(1) Slack"),
    ]
    toasts = {
        "whatsapp": ToastInfo(
            app="whatsapp",
            app_label="WhatsApp",
            at=1234.5,
            channel="Family",
            sender="Ana",
            body="hello there",
        ),
        "slack": ToastInfo(app="slack", app_label="Slack", body=""),
    }
    merged = apply_toasts(pins, toasts)
    assert merged[0].channel == "Family"
    assert merged[0].sender == "Ana"
    assert merged[0].text == "hello there"
    assert merged[0].at == 1234.5
    assert merged[0].title == "(3) WhatsApp"
    assert merged[0].hwnd == 0
    # Slack toast had no body pin text: keep the pristine title pin.
    assert merged[1].text == "" and merged[1].sender == ""
