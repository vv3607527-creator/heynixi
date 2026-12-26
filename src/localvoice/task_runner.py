"""Threaded execution of a task plan with honest progress reporting.

The runner walks :class:`localvoice.tasks.TaskPlan` steps on a Qt worker
thread while the GUI shows an animated overlay. Each step either succeeds or
stops the run at the exact step — the failure is reported with the step
index so the overlay can show "where it stopped" together with a retry.
``launch`` uses the allow-listed SystemActions layer only; ``type``/``focus``
go through the TextInputBridge.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, Protocol

from PySide6.QtCore import QThread, Signal  # type: ignore[import-untyped]

from localvoice.actions import ActionError, SystemActions
from localvoice.config import AssistantConfig
from localvoice.input_bridge import BridgeError, TextInputBridge
from localvoice.tasks import (
    STEP_FOCUS,
    STEP_LAUNCH,
    STEP_OPEN_SEARCH,
    STEP_TYPE,
    STEP_WAIT,
    TaskPlan,
    TaskStep,
)
from localvoice.storage import Storage, StorageError


@dataclass
class StepResult:
    index: int
    ok: bool
    detail: str


class StepExecutor(Protocol):
    """Executes one step; implementations are injected for testability."""

    def execute(self, step: TaskStep, config: AssistantConfig) -> str:
        """Perform the step and return a short human-readable detail."""


class SystemStepExecutor:
    """Real executor on top of SystemActions and the TextInputBridge."""

    def __init__(
        self,
        actions: SystemActions,
        bridge: TextInputBridge,
        *,
        app_start_wait_ms: int = 2_600,
        auto_send: bool = False,
        focus_label_lookup: Callable[[str], str] | None = None,
    ):
        self.actions = actions
        self.bridge = bridge
        self.app_start_wait_ms = max(0, int(app_start_wait_ms))
        self.auto_send = auto_send
        self._labels = focus_label_lookup or (lambda app_id: app_id)

    def execute(self, step: TaskStep, config: AssistantConfig) -> str:
        config = self._config_for(config, step)
        if step.kind == STEP_LAUNCH:
            result = self.actions.open_app(step.app_id)
            time.sleep(self.app_start_wait_ms / 1000)
            detail = self._focus_after_start(step.app_id)
            if detail:
                return f"{result.message} ({detail})"
            return result.message
        if step.kind == STEP_OPEN_SEARCH:
            result = self.actions.open_app(step.app_id, arguments=[step.url])
            time.sleep(self.app_start_wait_ms / 1000)
            detail = self._focus_after_start(step.app_id)
            note = f"{result.message} ({step.text})"
            if detail:
                return f"{note} ({detail})"
            return note
        if step.kind == STEP_FOCUS:
            label = self._labels(step.app_id)
            if self.bridge.focus_window(label) or self._try_title_fallback(label):
                time.sleep(0.15)
                return f"{label} is focused."
            return (
                f"{label} was not found among the open windows; Nixi will try "
                "typing there anyway."
            )
        if step.kind == STEP_TYPE:
            title = self.bridge.type_and_send(
                step.text, auto_enter=self.auto_send
            )
            return f"Typed into the focused window ({title})."
        if step.kind == STEP_WAIT:
            return "Waited briefly for the app to come up."
        raise ActionError(f"Unknown task step: {step.kind}")

    def _try_title_fallback(self, label: str) -> bool:
        return False

    def _focus_after_start(self, app_id: str) -> str:
        """Best-effort foreground the freshly launched app.

        A background process launching an app is not guaranteed the
        foreground (Windows foreground-activation rules), and a type step
        would otherwise paste into whatever the user had focused. Failures
        are silent: typing continues into the focused window as before.
        """
        try:
            label = self._labels(app_id)
            if self.bridge.focus_window(label):
                time.sleep(0.15)
                return f"{label} focused"
        except Exception:  # noqa: BLE001 - focus is best-effort only
            return ""
        return ""

    def _config_for(
        self, config: AssistantConfig, step: TaskStep
    ) -> AssistantConfig:
        _ = step
        return config


class TaskRunner(QThread):
    step_started = Signal(int, str)        # index, label
    step_finished = Signal(int, str)       # index, detail
    step_failed = Signal(int, str, str)    # index, label, error
    succeeded = Signal(str, int)           # summary, step count
    failed = Signal(str, int, str)         # error, failing step index, label

    def __init__(
        self,
        plan: TaskPlan,
        executor: StepExecutor,
        config: AssistantConfig,
        *,
        storage: Storage | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.plan = plan
        self.executor = executor
        self.config = config
        self.storage = storage
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        total = len(self.plan.steps)
        for index, step in enumerate(self.plan.steps):
            if self._cancelled:
                self.failed.emit("The task was cancelled.", index, step.label)
                return
            self.step_started.emit(index, step.label)
            try:
                detail = self.executor.execute(step, self.config)
            except ActionError as exc:
                self._report_failure(index, step, str(exc))
                return
            except BridgeError as exc:
                self._report_failure(
                    index, step, f"{exc} Text delivery needs a desktop focus."
                )
                return
            except Exception as exc:  # Defensive: never kill the thread hard.
                self._report_failure(index, step, f"Unexpected step error: {exc}")
                return
            self.step_finished.emit(index, detail)
            if self.storage is not None:
                self._log_step(step, detail)

        summary = f"Completed {total} step{'s' if total != 1 else ''}: {self.plan.label}"
        self.succeeded.emit(summary, total)

    def _report_failure(self, index: int, step: TaskStep, message: str) -> None:
        self.step_failed.emit(index, step.label, message)
        self.failed.emit(message, index, step.label)
        if self.storage is not None:
            self._log_step(step, message, failed=True)

    def _log_step(
        self, step: TaskStep, detail: str, *, failed: bool = False
    ) -> None:
        try:
            self.storage.add_event(
                kind="task",
                title=f"{step.label}",
                detail=detail,
                status="failed" if failed else "ok",
            )
        except (StorageError, Exception):  # noqa: B014 - history must never crash
            pass


__all__ = [
    "StepExecutor",
    "StepResult",
    "SystemStepExecutor",
    "TaskRunner",
    "STEP_FOCUS",
    "STEP_LAUNCH",
    "STEP_OPEN_SEARCH",
    "STEP_TYPE",
    "STEP_WAIT",
]
