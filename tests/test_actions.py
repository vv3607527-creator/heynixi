from __future__ import annotations

import pytest

from localvoice.actions import ActionError, SystemActions
from localvoice.commands import Proposal
from localvoice.config import AppEntry, AssistantConfig


class FakePopen:
    calls: list[tuple[tuple[str, ...], dict]] = []

    def __init__(self, command, **kwargs):
        FakePopen.calls.append((tuple(command), kwargs))


@pytest.fixture()
def config() -> AssistantConfig:
    cfg = AssistantConfig()
    cfg.apps = [
        AppEntry(
            id="demo",
            label="Demo App",
            executable="demo-app",
            args=["--safe"],
            platforms=["linux"],
        ),
        AppEntry(
            id="disabled",
            label="Disabled",
            executable="disabled-app",
            platforms=["linux"],
            enabled=False,
        ),
    ]
    return cfg


def test_open_allowed_app_uses_list_and_no_shell(config: AssistantConfig) -> None:
    FakePopen.calls = []
    actions = SystemActions(
        config,
        platform="linux",
        popen=FakePopen,
        which=lambda name: f"/fake/{name}",
    )
    result = actions.open_app("demo")
    assert result.message == "Opened Demo App."
    assert result.command == ("/fake/demo-app", "--safe")
    assert len(FakePopen.calls) == 1
    command, kwargs = FakePopen.calls[0]
    assert command == ("/fake/demo-app", "--safe")
    assert kwargs["shell"] is False
    assert kwargs["close_fds"] is True


def test_unknown_or_disabled_app_is_rejected(config: AssistantConfig) -> None:
    actions = SystemActions(config, platform="linux", popen=FakePopen, which=lambda n: n)
    with pytest.raises(ActionError):
        actions.open_app("nope")
    with pytest.raises(ActionError):
        actions.open_app("disabled")
    with pytest.raises(ActionError):
        actions.open_app("demo; calc")


def test_platform_mismatch_is_rejected(config: AssistantConfig) -> None:
    actions = SystemActions(config, platform="win32", popen=FakePopen, which=lambda n: n)
    with pytest.raises(ActionError):
        actions.open_app("demo")


def test_missing_executable_is_rejected(config: AssistantConfig) -> None:
    actions = SystemActions(
        config, platform="linux", popen=FakePopen, which=lambda _name: None
    )
    with pytest.raises(ActionError) as excinfo:
        actions.open_app("demo")
    assert "Could not find" in str(excinfo.value)


def test_only_open_app_action_is_executable(config: AssistantConfig) -> None:
    actions = SystemActions(config, platform="linux", popen=FakePopen, which=lambda n: n)
    with pytest.raises(ActionError):
        actions.execute(Proposal("screenshot", "Capture", "detail"))


def test_open_app_proposal_from_core_executes(config: AssistantConfig, tmp_path) -> None:
    from localvoice.commands import AssistantCore
    from localvoice.storage import Storage

    storage = Storage(tmp_path / "actions.sqlite3")
    core = AssistantCore(config, storage, platform="linux")
    try:
        response = core.handle("open demo app")
        assert response.proposal is not None

        FakePopen.calls = []
        actions = SystemActions(
            config,
            platform="linux",
            popen=FakePopen,
            which=lambda name: f"/fake/{name}",
        )
        result = actions.execute(response.proposal)
        assert result.app_id == "demo"
        assert FakePopen.calls[0][0] == ("/fake/demo-app", "--safe")
    finally:
        storage.close()
