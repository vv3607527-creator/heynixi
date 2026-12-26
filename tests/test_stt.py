from __future__ import annotations

import importlib.util
from pathlib import Path

from localvoice.config import SttConfig
from localvoice.stt import FasterWhisperTranscriber, SttError, stt_status


def test_disabled_by_default() -> None:
    status = stt_status(SttConfig())
    assert status.ready is False
    assert status.state == "disabled"
    assert "download" in status.detail.lower()


def test_missing_model_folder_is_not_ready(tmp_path: Path) -> None:
    status = stt_status(SttConfig(backend="faster_whisper", model_path=str(tmp_path / "missing")))
    assert status.ready is False
    assert status.state == "unconfigured"


def test_model_folder_requires_model_bin(tmp_path: Path) -> None:
    status = stt_status(SttConfig(backend="faster_whisper", model_path=str(tmp_path)))
    assert status.ready is False
    assert "model.bin" in status.detail


def test_offline_load_rejects_missing_tokenizer(tmp_path):
    import pytest

    (tmp_path / "model.bin").write_bytes(b"synthetic")
    config = SttConfig(backend="faster_whisper", model_path=str(tmp_path))
    with pytest.raises(SttError, match="tokenizer.json"):
        FasterWhisperTranscriber(config, tmp_path).check_model()


def test_ready_status_checks_optional_dependencies(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "model.bin").write_bytes(b"not a real model")
    (tmp_path / "tokenizer.json").write_text("{}")
    original = importlib.util.find_spec

    def all_present(name, package=None):  # noqa: ANN001
        if name in {"faster_whisper", "sounddevice", "numpy"}:
            return object()
        return original(name, package)

    monkeypatch.setattr(importlib.util, "find_spec", all_present)
    status = stt_status(SttConfig(backend="faster_whisper", model_path=str(tmp_path)))
    assert status.ready is True
    assert status.state == "ready"


def test_missing_dependencies_are_reported(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "model.bin").write_bytes(b"not a real model")
    (tmp_path / "tokenizer.json").write_text("{}")
    original = importlib.util.find_spec

    def missing(name, package=None):  # noqa: ANN001
        if name == "faster_whisper":
            return None
        return original(name, package)

    monkeypatch.setattr(importlib.util, "find_spec", missing)
    status = stt_status(SttConfig(backend="faster_whisper", model_path=str(tmp_path)))
    assert status.ready is False
    assert status.state == "missing_dependency"
    assert "faster_whisper" in status.detail


def test_transcriber_refuses_unconfigured_model(tmp_path: Path) -> None:
    transcriber = FasterWhisperTranscriber(SttConfig(), tmp_path)
    try:
        transcriber._load_model()
    except SttError as exc:
        assert "Disabled" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("Expected SttError")


def test_speech_uses_in_memory_mono_samples(tmp_path: Path, monkeypatch) -> None:
    from types import SimpleNamespace
    import pytest

    np = pytest.importorskip("numpy")
    calls = []

    def transcribe(audio, **kwargs):
        calls.append(audio)
        assert list(tmp_path.iterdir()) == []
        return [SimpleNamespace(text=" Set a timer for 10 minutes. ")], None

    model = SimpleNamespace(transcribe=transcribe)
    transcriber = FasterWhisperTranscriber(SttConfig(), tmp_path)
    monkeypatch.setattr(transcriber, "_load_model", lambda: model)
    stereo = np.tile([0.25, 0.75], (4800, 1))
    assert transcriber.transcribe(stereo, 48000) == "Set a timer for 10 minutes."
    assert calls[0].shape == (1600,)
    assert calls[0].dtype == np.float32
    np.testing.assert_allclose(calls[0], 0.5)
    transcriber.transcribe(np.array([[-2.0], [0.0], [2.0]]), 16000)
    np.testing.assert_array_equal(calls[1], [-1.0, 0.0, 1.0])
