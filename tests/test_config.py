from __future__ import annotations

import json
from pathlib import Path

from localvoice.config import AppEntry, AssistantConfig


def test_safe_defaults_are_unconfigured() -> None:
    config = AssistantConfig()
    assert config.stt.backend == "disabled"
    assert config.stt.model_path == ""
    assert config.llm.backend == "disabled"
    assert config.llm.endpoint == ""
    assert config.llm.model == ""
    assert config.file_search.roots == []
    assert all(app.id for app in config.apps)
    assert config.validate() == []


def test_save_load_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    config = AssistantConfig()
    config.theme = "dark"
    config.always_on_top = False
    config.stt.backend = "faster_whisper"
    config.stt.model_path = str(tmp_path / "model")
    config.llm.backend = "openai_compatible"
    config.llm.endpoint = "http://127.0.0.1:8080/v1/chat/completions"
    config.llm.model = "local-model"
    config.file_search.roots = [str(tmp_path)]
    config.file_search.max_results = 10
    config.apps[0].enabled = False

    config.save(path)
    loaded = AssistantConfig.load(path)
    assert loaded.theme == "dark"
    assert loaded.always_on_top is False
    assert loaded.stt.backend == "faster_whisper"
    assert loaded.llm.endpoint == "http://127.0.0.1:8080/v1/chat/completions"
    assert loaded.file_search.max_results == 10
    assert loaded.apps[0].enabled is False
    assert path.read_text(encoding="utf-8").endswith("\n")


def test_invalid_json_falls_back_to_defaults(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text("{not json", encoding="utf-8")
    config = AssistantConfig.load(path)
    assert config.theme == "light"
    assert config.stt.backend == "disabled"
    assert config.load_warning is not None
    assert "Could not read" in config.load_warning


def test_validation_rejects_remote_and_incomplete_llm() -> None:
    config = AssistantConfig()
    config.llm.backend = "openai_compatible"
    config.llm.endpoint = "http://example.com/v1/chat/completions"
    errors = config.validate()
    assert any("loopback" in error for error in errors)
    assert any("model name" in error for error in errors)

    config.llm.endpoint = "http://127.0.0.1:8080/v1/chat/completions"
    config.llm.model = "local"
    assert config.validate() == []


def test_validation_rejects_unsafe_app_ids() -> None:
    config = AssistantConfig()
    config.apps.append(
        AppEntry(id="bad id; rm", label="Bad", executable="bad.exe")
    )
    config.apps.append(
        AppEntry(id="notepad", label="Duplicate", executable="notepad.exe")
    )
    errors = config.validate()
    assert any("safe allow-list id" in error for error in errors)
    assert any("Duplicate" in error for error in errors)


def test_unknown_fields_and_malformed_apps_are_tolerated(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            {
                "theme": "purple",
                "stt": {"backend": "remote_api", "beam_size": 999},
                "llm": {"backend": "openai_compatible", "timeout_seconds": 1},
                "apps": [{"id": "ok", "label": "OK", "executable": "ok.exe"}, {"bad": 1}],
                "unknown": True,
            }
        ),
        encoding="utf-8",
    )
    config = AssistantConfig.load(path)
    assert config.theme == "light"
    assert config.stt.backend == "disabled"
    assert config.stt.beam_size == 20
    assert [app.id for app in config.apps] == ["ok"]


def test_saving_creates_parent_directory(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "config.json"
    AssistantConfig().save(path)
    assert path.is_file()
