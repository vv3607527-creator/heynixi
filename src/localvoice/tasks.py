"""Deterministic parsing of spoken or typed requests into task plans.

A task is a short list of concrete steps, for example:

    "open whatsapp and say hi there"
      -> launch(whatsapp), wait(startup), type("hi there")

    "open chrome and search for weather in vijayawada"
      -> launch(chrome), launch-with-arg(chrome, search url)

Parsing is pure text work: no Qt, no process launches, no network. A plan can
only ever reference apps that exist in the configured allow-list, so it is
impossible to turn a phrase into a shell command here.
"""

from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass, field
from typing import Any, Sequence

from localvoice.config import AppEntry

STEP_LAUNCH = "launch"
STEP_OPEN_SEARCH = "open_search"
STEP_TYPE = "type"
STEP_FOCUS = "focus"
STEP_WAIT = "wait"


@dataclass(frozen=True)
class TaskStep:
    kind: str
    label: str
    intent: str = ""
    app_id: str = ""
    text: str = ""
    url: str = ""


@dataclass(frozen=True)
class TaskPlan:
    ok: bool
    label: str
    steps: tuple[TaskStep, ...] = ()
    error: str = ""


@dataclass(frozen=True)
class AppRef:
    id: str
    label: str
    search_url: str = ""


def app_refs(config_apps: Sequence[AppEntry]) -> list[AppRef]:
    """Allow-listed, enabled apps as light references for planning."""
    return [
        AppRef(app.id, app.label, app.search_url or "")
        for app in config_apps
        if app.enabled
    ]


# Words commonly attached to a speak/typing phrase but not part of the text.
_TAIL_FILLER_RE = re.compile(
    r"\s+(?:inside|in|into|within|at|on)\s+"
    r"(?:the\s+)?(?P<target>.+?)$",
    re.IGNORECASE,
)
_TARGET_HINT_RE = re.compile(
    r"\s+(?:inside|in|into|within)\s+(?:the\s+)?(?P<target>[\w\s'-]+?)$",
    re.IGNORECASE,
)
_QUOTE_RE = re.compile(r"^[\u2018\u2019\u201c\u201d'\"](.+)[\u2018\u2019\u201c\u201d'\"]$")
_CHAIN_SPLIT_RE = re.compile(r",?\s+(?:and\s+then|then|and)\s+", re.IGNORECASE, )
_LAUNCH_RE = re.compile(
    r"^(?:please\s+)?(?:open|launch|start|switch\s+to|bring\s+up)\s+"
    r"(?:the\s+|up\s+)?(?P<app>.+?)$",
    re.IGNORECASE,
)
_SEARCH_RE = re.compile(
    r"^(?:search|look\s+up|google|find)\s+(?:for\s+|up\s+)?(?P<query>.+?)$",
    re.IGNORECASE,
)
_SAY_RE = re.compile(
    r"^(?:say|type|write|tell\s+them)\s+(?:to\s+(?:them\s+)?)?(?P<text>.+?)$",
    re.IGNORECASE,
)
# A "write it in the tab/app/this window" tail refers to the app the task is
# already working with, not to a separate allow-listed application.
_GENERIC_TARGET_RE = re.compile(
    r"^(?:the\s+)?(?:tab|this|it|that|them|app|application|window|chat|"
    r"conversation|their|there)$",
    re.IGNORECASE,
)
_FOCUS_RE = re.compile(
    r"^(?:focus|switch|go)\s+(?:to|on|into)\s+(?P<app>.+?)$",
    re.IGNORECASE,
)


def build_search_url(search_url: str, query: str) -> str | None:
    """Fill an allow-listed ``search_url`` template with a query.

    Returns ``None`` when the template is missing, not https, or the query
    would inject another scheme.
    """
    template = (search_url or "").strip()
    if not template:
        return None
    parts = urllib.parse.urlsplit(template)
    if parts.scheme != "https" or not parts.netloc:
        return None
    query = " ".join((query or "").split()).strip()
    if not query:
        return None
    if ":" in query and not query.startswith(("http://", "https://")):
        query = query.replace(":", " ")
    if query.startswith(("http://", "https://")):
        return None
    parts = urllib.parse.urlsplit(template)
    # Replace any existing query with the fresh search terms.
    netloc = parts.netloc
    path = parts.path or "/"
    return urllib.parse.urlunsplit(
        (
            parts.scheme,
            netloc,
            path,
            urllib.parse.urlencode({"q": query}),
            "",
        )
    )


def strip_target_hint(text: str) -> tuple[str, str]:
    """Split ``"say hi in WhatsApp"`` into (``hi``, ``WhatsApp``)."""
    match = _TARGET_HINT_RE.search(text.strip())
    if not match:
        return text.strip(), ""
    return text[: match.start()].strip(), match.group("target").strip()


def _strip_quotes(value: str) -> str:
    match = _QUOTE_RE.match(value.strip())
    return match.group(1).strip() if match else value.strip()


def _match_app(app_name: str, refs: Sequence[AppRef]) -> AppRef | None:
    name = " ".join(app_name.split()).strip().casefold()
    name = re.sub(r"^(the|my)\s+", "", name)
    name = re.sub(r"\s+(app|application|tab|window|browser)$", "", name).strip()
    if not name:
        return None
    aliases = _aliases_for(name)
    candidates = {name}
    candidates.update(aliases)
    for ref in refs:
        ref_name = ref.label.casefold().strip()
        if ref.id.casefold() in candidates or ref_name in candidates:
            return ref
    for ref in refs:
        ref_name = ref.label.casefold().strip()
        if name in ref_name or ref_name in name or ref.id.casefold() in name:
            return ref
    return None


_ALIAS_MAP: dict[str, tuple[str, ...]] = {
    "chrome": ("google chrome", "chromium"),
    "edge": ("microsoft edge", "msedge"),
    "whatsapp": ("whatsapp web",),
    "teams": ("microsoft teams", "ms teams"),
    "slack": ("slack app",),
    "telegram": ("telegram desktop",),
    "vscode": ("visual studio code", "vs code", "code"),
    "calculator": ("calc", "calc app"),
    "files": ("file explorer", "explorer", "my files", "files app"),
    "paint": ("mspaint", "paint 3d"),
    "notepad": ("notepad app", "notes"),
    "obsidian": ("obsidian notes",),
    "music": ("spotify", "youtube music"),
}


def _aliases_for(name: str) -> tuple[str, ...]:
    """Expand ``name`` to itself plus related app names.

    ``chromium`` -> chrome aliases even though the word does not literally
    contain ``chrome``; both directions of the alias map are consulted.
    """
    result: list[str] = [name]
    for key, aliases in _ALIAS_MAP.items():
        if name == key or key in name or name in aliases:
            result.extend([key, *aliases])
    return tuple(dict.fromkeys(result))


def _wait_step(app_id: str, app_label: str) -> TaskStep:
    return TaskStep(
        kind=STEP_WAIT,
        label=f"Wait for {app_label} to appear",
        app_id=app_id,
        intent=f"wait:{app_id}",
    )


def plan_from_text(raw: str, refs: Sequence[AppRef]) -> TaskPlan:
    """Turn a spoken/typed request into a TaskPlan against the allow-list."""
    text = " ".join((raw or "").strip().split())
    if not text:
        return TaskPlan(False, "", error="The command was empty.")

    segments = [seg.strip() for seg in _CHAIN_SPLIT_RE.split(text) if seg.strip()]
    if not segments:
        segments = [text]

    steps: list[TaskStep] = []
    labels: list[str] = []
    last_app: AppRef | None = None
    search_capable: AppRef | None = None

    def fail(message: str) -> TaskPlan:
        return TaskPlan(False, " ".join(labels) or text, steps=tuple(steps), error=message)

    for index, segment in enumerate(segments):
        lowered = segment.casefold()

        # -- search ------------------------------------------------------
        search = _SEARCH_RE.match(segment)
        if search and not _LAUNCH_RE.match(segment):
            query = _strip_quotes(search.group("query"))
            target = search_capable
            # Allow "search weather in chrome" phrasing.
            if target is None:
                expanded = _expand_search_tail(query, refs)
                if expanded is not None:
                    ref, query = expanded
                    steps.append(
                        TaskStep(
                            kind=STEP_LAUNCH,
                            label=f"Open {ref.label}",
                            app_id=ref.id,
                            intent=f"launch:{ref.id}",
                        )
                    )
                    labels.append(f"Open {ref.label}")
                    target = ref
                else:
                    return fail(
                        "A web search needs an allow-listed search app such as "
                        "Chrome or Edge. Enable one in Settings → Allowed apps."
                    )
            url = build_search_url(target.search_url, query)
            if url is None:
                return fail(
                    f"{target.label} has no search URL configured. "
                    "Set an https search_url for it in Settings → Allowed apps."
                )
            steps.append(
                TaskStep(
                    kind=STEP_OPEN_SEARCH,
                    label=f"Search \"{query}\" in {target.label}",
                    app_id=target.id,
                    text=query,
                    url=url,
                    intent=f"search:{target.id}",
                )
            )
            labels.append(f"Search \"{query}\"")
            last_app = target
            continue

        # -- speak/type ---------------------------------------------------
        say = _SAY_RE.match(segment)
        if say:
            body, target_name = strip_target_hint(say.group("text"))
            body = _strip_quotes(body)
            target = None
            if target_name:
                target = _match_app(target_name, refs)
                if (
                    target is None
                    and last_app is not None
                    and _GENERIC_TARGET_RE.match(target_name)
                ):
                    # "…inside the tab" = the app this task is already using.
                    target = last_app
                if target is None:
                    return fail(
                        f"\"{target_name}\" is not in the app allow-list, so Nixi "
                        "cannot type there."
                    )
            if target is None and last_app is not None:
                target = last_app
            if target is None:
                return fail(
                    "Say which app the text should go to, for example "
                    "\"say hi in WhatsApp\"."
                )
            if not steps or steps[-1].app_id != target.id:
                steps.append(
                    TaskStep(
                        kind=STEP_FOCUS,
                        label=f"Open {target.label}",
                        app_id=target.id,
                        intent=f"focus:{target.id}",
                    )
                )
                labels.append(f"Open {target.label}")
            steps.append(
                TaskStep(
                    kind=STEP_TYPE,
                    label=f"Type \"{body}\" in {target.label}",
                    app_id=target.id,
                    text=body,
                    intent="type",
                )
            )
            labels.append(f"Type \"{body}\"")
            last_app = target
            continue

        # -- focus an app without typing ----------------------------------
        focus = _FOCUS_RE.match(segment)
        if focus and not _LAUNCH_RE.match(segment):
            ref = _match_app(focus.group("app"), refs)
            if ref is None:
                return fail(_allow_list_error(focus.group("app"), refs))
            steps.append(
                TaskStep(
                    kind=STEP_FOCUS,
                    label=f"Switch to {ref.label}",
                    app_id=ref.id,
                    intent=f"focus:{ref.id}",
                )
            )
            labels.append(f"Switch to {ref.label}")
            last_app = ref
            if ref.search_url:
                search_capable = ref
            continue

        # -- open / launch -------------------------------------------------
        launch = _LAUNCH_RE.match(segment)
        if launch:
            ref = _match_app(launch.group("app"), refs)
            if ref is None:
                return fail(_allow_list_error(launch.group("app"), refs))
            steps.append(
                TaskStep(
                    kind=STEP_LAUNCH,
                    label=f"Open {ref.label}",
                    app_id=ref.id,
                    intent=f"launch:{ref.id}",
                )
            )
            labels.append(f"Open {ref.label}")
            last_app = ref
            if ref.search_url:
                search_capable = ref
            continue

        _ = lowered  # kept for readability of the flow above
        return fail(_allow_list_error(segment, refs))

    if not steps:
        return TaskPlan(False, text, error="Nothing in that phrase became a task step.")

    label = " → ".join(labels) if labels else text
    return TaskPlan(True, label, steps=tuple(steps))


def _expand_search_tail(
    query: str, refs: Sequence[AppRef]
) -> tuple[AppRef, str] | None:
    """Handle ``search weather in chrome`` — app named at the end of query."""
    match = re.search(r"\s+(?:on|in|with|using)\s+(.+)$", query, re.IGNORECASE)
    if not match:
        return None
    ref = _match_app(match.group(1), refs)
    if ref is None or not ref.search_url:
        return None
    return ref, query[: match.start()].strip()


def _allow_list_error(app_name: str, refs: Sequence[AppRef]) -> str:
    available = ", ".join(ref.label for ref in refs) or "none"
    return (
        f"\"{app_name}\" is not in the app allow-list. Available apps: {available}. "
        "Add more apps in Settings → Allowed apps."
    )


def describe_plan(plan: TaskPlan) -> str:
    if not plan.ok:
        return plan.error or "This request could not be turned into a task."
    return plan.label


def step_progress_text(index: int, total: int, step: TaskStep) -> str:
    return f"[{index + 1}/{total}] {step.label}"


def plan_to_payload(plan: TaskPlan) -> dict[str, Any]:
    return {
        "label": plan.label,
        "ok": plan.ok,
        "error": plan.error,
        "steps": [
            {
                "kind": step.kind,
                "label": step.label,
                "app_id": step.app_id,
                "text": step.text,
                "url": step.url,
                "intent": step.intent,
            }
            for step in plan.steps
        ],
    }
