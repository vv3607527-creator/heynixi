"""TaskRunner threading: step order, failure point, cancel, event logging."""

from __future__ import annotations

import time
import threading

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from localvoice.config import AssistantConfig  # noqa: E402
from localvoice.paths import AppPaths  # noqa: E402
from localvoice.storage import Storage  # noqa: E402
from localvoice.task_runner import TaskRunner  # noqa: E402
from localvoice.tasks import (  # noqa: E402
    STEP_LAUNCH,
    STEP_TYPE,
    TaskPlan,
    TaskStep,
)


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def recorder(fail_on: str | None = None):
    calls: list[str] = []

    class _Executor:
        def execute(self, step: TaskStep, config) -> str:  # noqa: ANN001
            if fail_on is not None and step.kind == fail_on:
                raise RuntimeError("boom on purpose")
            calls.append(step.kind)
            return f"did {step.kind}"

    return calls, _Executor()


def two_step_plan():
    return TaskPlan(
        True,
        "Open Notepad → Type hello",
        steps=(
            TaskStep(kind=STEP_LAUNCH, label="Open Notepad", app_id="notepad",
                     intent="launch:notepad"),
            TaskStep(kind=STEP_TYPE, label="Type hello", app_id="notepad",
                     text="hello", intent="type"),
        ),
    )


def test_success_emits_steps_in_order_and_logs(qapp, tmp_path):
    paths = AppPaths.from_root(tmp_path / "success").ensure()
    storage = Storage(paths.db_path)
    calls, executor = recorder()
    runner = TaskRunner(two_step_plan(), executor, AssistantConfig(),
                        storage=storage)
    seen = {"started": [], "finished": [], "succeeded": [], "failed": []}
    runner.step_started.connect(lambda i, l: seen["started"].append((i, l)))
    runner.step_finished.connect(lambda i, d: seen["finished"].append((i, d)))
    runner.succeeded.connect(lambda s, n: seen["succeeded"].append((s, n)))
    runner.failed.connect(lambda e, i, l: seen["failed"].append((e, i, l)))

    runner.start()
    assert runner.wait(8000)
    for _ in range(6):
        qapp.processEvents()

    assert calls == ["launch", "type"]
    assert seen["started"] == [(0, "Open Notepad"), (1, "Type hello")]
    assert [i for i, _ in seen["finished"]] == [0, 1]
    assert len(seen["succeeded"]) == 1
    assert seen["succeeded"][0][1] == 2  # completed step count
    assert seen["failed"] == []

    events = storage.list_events(limit=50)
    assert len(events) == 2
    assert {event.kind for event in events} == {"task"}
    assert {event.status for event in events} == {"ok"}
    storage.close()


def test_failure_stops_at_the_failing_step(qapp, tmp_path):
    paths = AppPaths.from_root(tmp_path / "failure").ensure()
    storage = Storage(paths.db_path)
    calls, executor = recorder(fail_on=STEP_TYPE)
    runner = TaskRunner(two_step_plan(), executor, AssistantConfig(),
                        storage=storage)
    seen = {"started": [], "failed": [], "step_failed": [], "succeeded": []}
    runner.step_started.connect(lambda i, l: seen["started"].append((i, l)))
    runner.step_failed.connect(lambda i, l, m: seen["step_failed"].append(i))
    runner.failed.connect(lambda e, i, l: seen["failed"].append((e, i, l)))
    runner.succeeded.connect(lambda s, n: seen["succeeded"].append(n))

    runner.start()
    assert runner.wait(8000)
    for _ in range(6):
        qapp.processEvents()

    # The type step raised, so the plan stops there.
    assert calls == ["launch"]
    assert seen["step_failed"] == [1]
    assert len(seen["failed"]) == 1
    fail_error, fail_index, fail_label = seen["failed"][0]
    assert fail_index == 1
    assert fail_label == "Type hello"
    assert "boom on purpose" in fail_error
    assert seen["succeeded"] == []

    events = storage.list_events(limit=50)
    statuses = {(event.title, event.status) for event in events}
    assert ("Open Notepad", "ok") in statuses
    assert ("Type hello", "failed") in statuses
    storage.close()


def test_cancel_before_start_never_executes(qapp):
    calls, executor = recorder()
    runner = TaskRunner(two_step_plan(), executor, AssistantConfig())
    seen = {"failed": [], "started": [], "succeeded": []}
    runner.failed.connect(lambda e, i, l: seen["failed"].append((i, l)))
    runner.step_started.connect(lambda i, l: seen["started"].append(i))
    runner.succeeded.connect(lambda s, n: seen["succeeded"].append(n))

    runner.cancel()
    runner.start()
    assert runner.wait(4000)
    for _ in range(6):
        qapp.processEvents()

    assert calls == []
    assert seen["started"] == []
    assert seen["succeeded"] == []
    assert len(seen["failed"]) == 1
    assert seen["failed"][0] == (0, "Open Notepad")


def test_cancel_during_execution_stops_the_plan(qapp):
    calls: list[str] = []
    started = threading.Event()

    class _SlowExecutor:
        def execute(self, step, config):  # noqa: ANN001
            if step.kind == STEP_LAUNCH:
                started.set()
                time.sleep(0.3)  # give the test a deterministic cancel window
            elif step.kind == STEP_TYPE:
                time.sleep(0.3)
            calls.append(step.kind)
            return "did step"

    runner = TaskRunner(two_step_plan(), _SlowExecutor(), AssistantConfig())
    runner.start()
    assert started.wait(2.0)  # the launch step is definitely running
    runner.cancel()
    assert runner.wait(8000)
    for _ in range(6):
        qapp.processEvents()
    # No step after the cancellation got executed.
    assert calls == ["launch"]
