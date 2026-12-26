"""Real end-to-end task proof on the live desktop (Windows).

Phases:

1. Environment report: interactive input desktop + current foreground title.
2. Notepad flow with the *real* SystemStepExecutor + WindowsBridge:
   plan "open notepad and say Nixi live end-to-end test" from the real user
   config, launch → focus → paste (auto_send=False). Asserts the paste
   target title contains "notepad". Kills only Notepad processes it started.
3. WhatsApp launch-only through the allow-list (AUMID), verifying a visible
   "WhatsApp" window exists afterwards. It never types into a real chat.
4. Hotkey drain (only when an interactive input desktop is attached):
   start the real low-level hook listener, inject one Right Ctrl press with
   SendInput, assert the feed yields a MODE_COMMAND event, stop.

Exit code 0 means every phase that ran in this environment passed.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time

os.environ.pop("LOCALVOICE_DISABLE_HOTKEYS", None)

from localvoice.actions import SystemActions  # noqa: E402
from localvoice.config import AssistantConfig  # noqa: E402
from localvoice.input_bridge import WindowsBridge  # noqa: E402
from localvoice.messaging import _visible_window_titles  # noqa: E402
from localvoice.paths import AppPaths  # noqa: E402
from localvoice.task_runner import SystemStepExecutor  # noqa: E402
from localvoice.tasks import app_refs, plan_from_text  # noqa: E402

PHRASE = "open notepad and say Nixi live end-to-end test"
TYPE_TEXT = "Nixi live end-to-end test"


def notepad_pids() -> set[str]:
    out = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq Notepad.exe", "/FO", "CSV", "/NH"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    pids: set[str] = set()
    for line in out.splitlines():
        parts = (line.strip() or "").split(",")
        if len(parts) >= 2 and "notepad.exe" in parts[0].lower():
            pids.add(parts[1].strip('"').strip())
    return pids


def kill_pids(pids: set[str]) -> int:
    killed = 0
    for pid in sorted(pids):
        result = subprocess.run(
            ["taskkill", "/PID", pid, "/F"],
            capture_output=True,
            text=True,
            check=False,
        )
        killed += 0 if result.returncode else 1
    return killed


def main() -> int:
    config = AssistantConfig.load(AppPaths.default().config_path)
    bridge = WindowsBridge()
    ok = True

    from localvoice.hotkeys import _has_input_desktop

    interactive = _has_input_desktop()
    print("PHASE 0 environment")
    print("  input_desktop:", interactive)
    print("  foreground now:", repr(bridge.focused_title()))

    labels = {app.id: app.label for app in config.apps}
    refs = app_refs(config.apps)

    # -- Phase 2: real Notepad end-to-end ---------------------------------
    if interactive:
        print("PHASE 1 notepad end-to-end")
        before = notepad_pids()
        plan = plan_from_text(PHRASE, refs)
        print("  plan:", [step.label for step in plan.steps])
        if not plan.steps:
            print("  FAIL: planner produced no steps for the phrase.")
            ok = False
        else:
            executor = SystemStepExecutor(
                SystemActions(config),
                bridge,
                focus_label_lookup=labels.get,
                auto_send=False,
            )
            type_detail = None
            try:
                for index, step in enumerate(plan.steps):
                    detail = executor.execute(step, config)
                    print(f"  step[{index}] {step.label} -> {detail}")
                    if step.kind == "type":
                        type_detail = detail
            except Exception as exc:  # noqa: BLE001 - report honestly
                print("  step error:", exc)
                ok = False

            if type_detail is None or "notepad" not in type_detail.casefold():
                print("  FAIL: paste did not land in Notepad:", type_detail)
                ok = False
            else:
                print("  PASS: paste landed in", type_detail)

            new = notepad_pids() - before
            print("  new notepad pids:", sorted(new))
            if new:
                print(f"  cleanup killed {kill_pids(new)} new notepad pid(s).")
    else:
        print("PHASE 1 skipped: no interactive input desktop in this session;")
        print("  launch/focus/paste cannot be proven honestly from here.")

    # -- Phase 3: WhatsApp launch-only --------------------------------------
    print("PHASE 2 whatsapp launch-only")
    try:
        result = SystemActions(config).open_app("whatsapp")
        print("  launch:", result.message, result.command)
        time.sleep(6.0)
        titles = [t for _hwnd, t in _visible_window_titles()]
        matches = [t for t in titles if "whatsapp" in t.casefold()]
        print("  visible WhatsApp titles:", matches or "none")
        if not matches:
            print("  FAIL: no WhatsApp window visible after launch.")
            ok = False
        else:
            print("  PASS: WhatsApp window present (no message was typed).")
    except Exception as exc:  # noqa: BLE001 - report honestly
        print("  WhatsApp launch error:", exc)
        ok = False

    # -- Phase 4: hotkey drain, only with an input desktop ------------------
    print("PHASE 3 hotkey drain (Right Ctrl -> command event)")
    if not interactive:
        print("  skipped: no input desktop; the hook guard applies.")
    else:
        try:
            from localvoice.hotkeys import (
                MODE_COMMAND,
                HotkeyListener,
            )
            import ctypes

            listener = HotkeyListener()
            feed = listener.start()
            if not listener.available:
                print("  listener not available:", listener.detail)
                ok = False
            else:
                time.sleep(0.35)
                user32 = ctypes.windll.user32
                user32.keybd_event(0xA3, 0, 0, 0)     # Right Ctrl down
                user32.keybd_event(0xA3, 0, 2, 0)     # Right Ctrl up
                time.sleep(0.45)
                events = feed.drain()
                listener.stop()
                modes = [event.mode for event in events]
                print("  drained modes:", modes)
                if MODE_COMMAND in modes:
                    print("  PASS: command mode event captured.")
                else:
                    print("  FAIL: no MODE_COMMAND event drained.")
                    ok = False
        except Exception as exc:  # noqa: BLE001 - report honestly
            print("  hotkey phase error:", exc)
            ok = False

    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
