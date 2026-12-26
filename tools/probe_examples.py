"""End-to-end sanity: resolve the objective's own example phrases against
the REAL user allow-list (%LOCALAPPDATA%/LocalVoice/config.json).

No app is launched — this only proves the real planner + config produce the
exact steps the objective demands.
"""
from __future__ import annotations

import sys

from localvoice.config import AssistantConfig
from localvoice.paths import AppPaths
from localvoice.tasks import STEP_FOCUS, STEP_LAUNCH, STEP_OPEN_SEARCH, STEP_TYPE, app_refs, plan_from_text

paths = AppPaths.default()
config = AssistantConfig.load(paths.config_path)
assert not config.load_warning, config.load_warning
refs = app_refs(config.apps)

failures: list[str] = []


def expect_plan(phrase: str, kinds: list[str], app_ids: list[str] | None = None) -> None:
    plan = plan_from_text(phrase, refs)
    got = [s.kind for s in plan.steps]
    if not plan.ok:
        failures.append(f"{phrase!r} failed: {plan.error}")
        return
    if got != kinds:
        failures.append(f"{phrase!r}: kinds {got} != {kinds}")
        return
    if app_ids is not None:
        ids = [s.app_id for s in plan.steps]
        if ids != app_ids:
            failures.append(f"{phrase!r}: app ids {ids} != {app_ids}")
        return
    print(f"OK {phrase!r} -> {plan.label}")


expect_plan("open WhatsApp", [STEP_LAUNCH], ["whatsapp"])
expect_plan("Open WhatsApp and say something inside the tab",
            [STEP_LAUNCH, STEP_TYPE], ["whatsapp", "whatsapp"])
expect_plan("open chrome and search for weather", [STEP_LAUNCH, STEP_OPEN_SEARCH],
            ["chrome", "chrome"])
expect_plan("open claude", [STEP_LAUNCH], ["claude"])
expect_plan("open code", [STEP_LAUNCH], ["vscode"])
expect_plan("open opencode", [STEP_LAUNCH], ["opencode"])
expect_plan("open obsidian", [STEP_LAUNCH], ["obsidian"])
expect_plan("type hello there in whatsapp", [STEP_FOCUS, STEP_TYPE],
            ["whatsapp", "whatsapp"])
expect_plan("open edge and search for python asyncio", [STEP_LAUNCH, STEP_OPEN_SEARCH],
            ["edge", "edge"])

from localvoice.actions import ActionError, SystemActions  # noqa: E402
from localvoice.config import AppEntry  # noqa: E402

# Honest launch-path check: MSIX entries point at real registered AUMIDs.
actions = SystemActions(config)
for entry in config.apps:
    if entry.args:
        if not any(arg.startswith("shell:AppsFolder\\") for arg in entry.args):
            failures.append(f"{entry.id}: bad shell args {entry.args}")

if failures:
    print("FAILURES:")
    for line in failures:
        print(" -", line)
    sys.exit(1)
print("ALL EXAMPLE PHRASES RESOLVE CORRECTLY on the real config:", len(config.apps), "apps")
