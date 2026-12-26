"""Execution of explicitly confirmed, allow-listed system actions.

Nothing in this module accepts an arbitrary command string from the user. The
only executable action is launching an entry from the configured app
allow-list, with ``shell=False`` and an argument list.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from dataclasses import dataclass
from typing import Callable, Sequence

from localvoice.commands import Proposal
from localvoice.config import AppEntry, AssistantConfig


class ActionError(RuntimeError):
    pass


@dataclass(frozen=True)
class ActionResult:
    message: str
    app_id: str
    command: tuple[str, ...]


class SystemActions:
    def __init__(
        self,
        config: AssistantConfig,
        *,
        platform: str | None = None,
        popen: Callable[..., object] = subprocess.Popen,
        which: Callable[[str], str | None] = shutil.which,
    ):
        self.config = config
        self.platform = platform or sys.platform
        self._popen = popen
        self._which = which

    def available_apps(self) -> list[AppEntry]:
        return [
            app
            for app in self.config.apps
            if app.enabled and _supported(app, self.platform)
        ]

    def open_app(
        self, app_id: str, *, arguments: Sequence[str] | None = None
    ) -> ActionResult:
        """Launch an allow-listed app, optionally with extra plain arguments.

        ``arguments`` are never merged into a shell string; each item must be
        a clean string (no NUL bytes) and is appended to the fixed argument
        list from the allow-list entry. This is how search URLs reach an
        allow-listed browser without any shell involvement.
        """
        app = next(
            (
                candidate
                for candidate in self.config.apps
                if candidate.id == app_id
                and candidate.enabled
                and _supported(candidate, self.platform)
            ),
            None,
        )
        if app is None:
            raise ActionError(
                "That app is not enabled in the allow-list for this platform."
            )

        executable = app.executable.strip()
        if not executable or "\x00" in executable:
            raise ActionError("The allow-listed executable is invalid.")

        extra: list[str] = []
        if arguments is not None:
            for item in arguments:
                if not isinstance(item, str) or not item.strip() or "\x00" in item:
                    raise ActionError(
                        "The requested arguments are invalid for this app."
                    )
                extra.append(item)

        command = [executable, *app.args, *extra]
        if any(not isinstance(part, str) or "\x00" in part for part in command):
            raise ActionError("The allow-listed command contains invalid arguments.")

        resolved = self._resolve_executable(executable)
        if resolved is None:
            raise ActionError(
                f"Could not find {executable!r}. The app must already be installed "
                "or have an absolute path in the allow-list configuration."
            )
        command[0] = resolved

        try:
            self._popen(command, shell=False, close_fds=True)
        except OSError as exc:
            raise ActionError(f"Could not open {app.label}: {exc}") from exc
        return ActionResult(
            message=f"Opened {app.label}.", app_id=app.id, command=tuple(command)
        )

    def execute(self, proposal: Proposal) -> ActionResult:
        if proposal.action == "open_app":
            app_id = proposal.payload.get("app_id")
            if not isinstance(app_id, str):
                raise ActionError("The confirmation did not include a valid app id.")
            return self.open_app(app_id)
        raise ActionError(
            f"Action {proposal.action!r} cannot be executed by the system action layer."
        )

    def _resolve_executable(self, executable: str) -> str | None:
        # Restrict allow-listed executables to a name or an existing absolute
        # file. Relative paths are resolved through PATH, never the CWD.
        if "/" in executable or "\\" in executable:
            from pathlib import Path

            candidate = Path(executable).expanduser()
            if candidate.is_absolute() and candidate.is_file():
                return str(candidate)
            return None
        return self._which(executable)


def _supported(app: AppEntry, platform: str) -> bool:
    platforms = {item.casefold() for item in app.platforms}
    return "all" in platforms or platform.casefold() in platforms


def validate_proposal(proposal: Proposal, allowed_actions: Sequence[str]) -> None:
    if proposal.action not in allowed_actions:
        raise ActionError("This action is not on the confirmation allow-list.")
