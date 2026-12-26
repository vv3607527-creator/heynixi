"""Task-plan parsing: pure text work, allow-listed apps only."""

from __future__ import annotations

from localvoice.config import AppEntry
from localvoice.tasks import (
    STEP_FOCUS,
    STEP_LAUNCH,
    STEP_OPEN_SEARCH,
    STEP_TYPE,
    app_refs,
    build_search_url,
    describe_plan,
    plan_from_text,
    plan_to_payload,
    step_progress_text,
    strip_target_hint,
)


def apps() -> list[AppEntry]:
    return [
        AppEntry(
            "chrome", "Chrome", "chrome.exe",
            search_url="https://www.google.com/search?q=%s",
        ),
        AppEntry(
            "edge", "Microsoft Edge", "msedge.exe",
            search_url="https://www.bing.com/search?q=%s",
        ),
        AppEntry("whatsapp", "WhatsApp", "whatsapp.exe"),
        AppEntry("slack", "Slack", "slack.exe"),
        AppEntry("notepad", "Notepad", "notepad.exe"),
    ]


def refs():
    return [
        ref for ref in app_refs(apps())
        if ref.id in {"chrome", "edge", "whatsapp", "slack", "notepad"}
    ]


def test_open_whatsapp_launches():
    plan = plan_from_text("open whatsapp", refs())
    assert plan.ok
    assert len(plan.steps) == 1
    step = plan.steps[0]
    assert step.kind == STEP_LAUNCH
    assert step.app_id == "whatsapp"


def test_open_chrome_and_search_runs_two_steps():
    plan = plan_from_text("open chrome and search for weather", refs())
    assert plan.ok
    kinds = [s.kind for s in plan.steps]
    assert kinds == [STEP_LAUNCH, STEP_OPEN_SEARCH]
    search = plan.steps[1]
    assert search.app_id == "chrome"
    assert search.text == "weather"
    assert search.url.startswith("https://www.google.com/search")
    assert "q=weather" in search.url


def test_open_whatsapp_and_say_types_without_extra_focus():
    plan = plan_from_text("open whatsapp and say hi there", refs())
    assert plan.ok
    kinds = [s.kind for s in plan.steps]
    assert kinds == [STEP_LAUNCH, STEP_TYPE]
    assert plan.steps[1].text == "hi there"
    assert "hi there" in plan.label


def test_say_with_target_without_launch_focuses_first():
    plan = plan_from_text("say hello in slack", refs())
    assert plan.ok
    kinds = [s.kind for s in plan.steps]
    assert kinds == [STEP_FOCUS, STEP_TYPE]
    assert plan.steps[0].app_id == "slack"
    assert plan.steps[1].text == "hello"


def test_say_with_the_target_hint_works():
    plan = plan_from_text("say hello in the slack", refs())
    assert plan.ok
    assert [s.kind for s in plan.steps] == [STEP_FOCUS, STEP_TYPE]


def test_open_whatsapp_and_say_inside_the_tab():
    """The literal objective phrase: a generic 'inside the tab' tail refers
    to the app the task is already opening, never to a new allow-listed app."""
    plan = plan_from_text("open whatsapp and say something inside the tab", refs())
    assert plan.ok
    kinds = [s.kind for s in plan.steps]
    assert kinds == [STEP_LAUNCH, STEP_TYPE]
    assert plan.steps[0].app_id == "whatsapp"
    assert plan.steps[1].text == "something"


def test_unknown_app_is_rejected_with_allow_list_error():
    plan = plan_from_text("open mysecretapp", refs())
    assert not plan.ok
    assert "mysecretapp" in plan.error
    assert "allow-list" in plan.error
    assert plan.steps == ()


def test_injection_segments_are_rejected():
    plan = plan_from_text("open notepad and run del C: drive", refs())
    assert not plan.ok
    # The offending segment must be reported and never become executable
    # work: no typing step, nothing injected into url/text.
    assert "run del" in plan.error
    for step in plan.steps:
        assert step.kind != STEP_TYPE
        assert "del " not in step.text
        assert "del " not in step.url


def test_typing_into_unknown_app_is_rejected():
    plan = plan_from_text("say hi in mysecretapp", refs())
    assert not plan.ok
    assert "allow-list" in plan.error


def test_search_without_search_capable_app_fails():
    plan = plan_from_text("search for the weather outside", refs())
    assert not plan.ok
    assert "search app" in plan.error or "Chrome" in plan.error


def test_search_named_in_the_tail_selects_app() -> None:
    plan = plan_from_text("search for weather in chrome", refs())
    assert plan.ok
    kinds = [s.kind for s in plan.steps]
    assert kinds == [STEP_LAUNCH, STEP_OPEN_SEARCH]
    assert plan.steps[1].app_id == "chrome"


def test_search_inherits_last_launch():
    plan = plan_from_text("open edge and search for news", refs())
    assert plan.ok
    kinds = [s.kind for s in plan.steps]
    assert kinds == [STEP_LAUNCH, STEP_OPEN_SEARCH]
    assert plan.steps[1].app_id == "edge"
    assert "q=news" in plan.steps[1].url


def test_empty_command_fails_cleanly():
    plan = plan_from_text("   ", refs())
    assert not plan.ok
    assert "empty" in plan.error


def test_alias_chromium_opens_chrome():
    plan = plan_from_text("open chromium browser", refs())
    assert plan.ok
    assert plan.steps[0].app_id == "chrome"


def test_build_search_url_guards():
    assert build_search_url("", "weather") is None
    assert build_search_url("http://example.com/search?q=%s", "x") is None
    assert build_search_url("https://www.google.com", "") is None
    # Scheme injection in the query is refused.
    assert (
        build_search_url("https://www.google.com/search?q=%s", "http://evil.test")
        is None
    )


def test_build_search_url_encodes_query():
    url = build_search_url(
        "https://www.google.com/search?q=%s", "weather in vijayawada"
    )
    assert url == "https://www.google.com/search?q=weather+in+vijayawada"


def test_strip_target_hint():
    assert strip_target_hint("hi in WhatsApp") == ("hi", "WhatsApp")
    assert strip_target_hint("hi") == ("hi", "")


def test_plan_helpers():
    plan = plan_from_text("open notepad", refs())
    assert describe_plan(plan) == plan.label
    payload = plan_to_payload(plan)
    assert payload["ok"] is True
    assert len(payload["steps"]) == len(plan.steps)
    step = plan.steps[0]
    assert step_progress_text(0, 3, step) == f"[1/3] {step.label}"


def test_app_refs_filters_disabled():
    entries = apps()
    entries[0].enabled = False
    identifiers = [ref.id for ref in app_refs(entries)]
    assert "chrome" not in identifiers
    assert "whatsapp" in identifiers
