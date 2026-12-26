"""Offline discovery and routing using only synthetic model metadata."""

from contextlib import contextmanager
import json
import threading

import pytest

from localvoice import builtin
from localvoice.config import AssistantConfig, LlmConfig
from localvoice.llm import LocalLlmClient, llm_status


def layer(root, name, payload):
    import hashlib

    digest = hashlib.sha256(payload).hexdigest()
    path = root / "blobs" / ("sha256-" + digest)
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(payload)
    return {
        "mediaType": "application/vnd.ollama.image." + name,
        "size": len(payload),
        "digest": "sha256:" + digest,
    }


@pytest.fixture
def library(tmp_path, monkeypatch):
    monkeypatch.setenv("OLLAMA_MODELS", str(tmp_path))
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path))
    model = layer(tmp_path, "model", b"GGUFsynthetic model")
    vision = layer(tmp_path, "projector", b"GGUFsynthetic projector")
    for folder in ("manifests/registry.ollama.ai/library", "manifests-v2/ollama.com/library"):
        for name, layers in {
            "text/3b": [model],
            "image/4b": [model, vision],
            "partial/1b": [dict(model, size=9000)],
            "bad/1b": [dict(model, digest="../../invalid")],
            "missing/1b": [model, dict(vision, digest="sha256:" + "0" * 64)],
            "wrong/1b": [layer(tmp_path, "model", b"Bad magic")],
        }.items():
            p = tmp_path / folder / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps({"layers": layers}), encoding="utf8")
        (tmp_path / folder / "text/broken").write_text("[")
    complete = tmp_path / "models--example--faster-whisper-small/snapshots/abc"
    incomplete = tmp_path / "models--example--faster-whisper-base/snapshots/def"
    for folder in (complete, incomplete):
        folder.mkdir(parents=True)
        (folder / "model.bin").write_bytes(b"example")
        (folder / "config.json").write_text("{}")
    (complete / "tokenizer.json").write_text("{}")
    return complete


def test_incomplete_models_filtered(library, tmp_path):
    models = builtin.installed()
    assert set(models) == {"image:4b", "text:3b"}
    assert models["image:4b"].projector and not models["text:3b"].projector
    assert builtin.speech_models() == {"faster-whisper-small": library}
    import shutil

    shutil.copytree(library, tmp_path / "whisper-base/version")
    assert set(builtin.speech_models(tmp_path)) == {"faster-whisper-base", "faster-whisper-small"}


def test_does_not_run_unavailable_models(library, monkeypatch):
    config = LlmConfig(backend="installed", model="text:3b")
    monkeypatch.setattr(builtin, "runtime", lambda: None)
    assert not llm_status(config).configured
    monkeypatch.setattr(builtin, "runtime", lambda: library / "test.exe")
    assert llm_status(config).configured
    with pytest.raises(ValueError, match="vision projector"):
        with builtin.inference("text:3b", vision=True):
            pytest.fail("Text-only model selected for vision")
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(ValueError, match="Cancelled"):
        with builtin.inference("image:4b", cancel=cancel):
            pytest.fail("Cancelled request started a process")


def test_installed_client_routes_images_separately(library, monkeypatch):
    monkeypatch.setattr(builtin, "runtime", lambda: library / "test.exe")
    calls = []

    @contextmanager
    def fake(model, vision=False, cancel=None):
        calls.append((model, vision))
        yield "http://127.0.0.1:9999/v1/chat/completions", "random-key"

    monkeypatch.setattr(builtin, "inference", fake)
    cfg = LlmConfig(backend="installed", model="text:3b", vision_model="image:4b")
    client = LocalLlmClient(cfg)
    monkeypatch.setattr(client, "_request", lambda prompt, url, model, token: (model, token))
    assert client.draft("text") == ("text:3b", "random-key")
    client.image = "data:image/png;base64,AA=="
    assert client.draft("image") == ("image:4b", "random-key")
    assert calls == [("text:3b", False), ("image:4b", True)]


def test_setup_can_validate_then_persist_choices(library, monkeypatch, tmp_path):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication, QMessageBox
    from localvoice.ui import setup
    from localvoice.ui.settings_dialog import SettingsDialog
    from localvoice.paths import AppPaths
    from localvoice.stt import FasterWhisperTranscriber

    app = QApplication.instance() or QApplication([])
    paths = AppPaths.from_root(tmp_path / "test-data").ensure()
    for module in (setup, builtin):
        monkeypatch.setattr(module, "runtime", lambda: library / "fake-runtime.exe")
    monkeypatch.setattr(QMessageBox, "warning", lambda d, t, msg: pytest.fail(msg))
    cfg = AssistantConfig()
    d = SettingsDialog(cfg, paths)
    s = d.setup
    assert s.text_model.count() == 3 and s.vision_model.count() == 2
    s.local_speech.setCurrentIndex(1)
    s.text_model.setCurrentIndex(s.text_model.findData("text:3b"))
    s.vision_model.setCurrentIndex(1)
    monkeypatch.setattr(FasterWhisperTranscriber, "check_model", lambda self: None)
    monkeypatch.setattr(
        LocalLlmClient, "draft", lambda self, prompt: "blue" if self.image else "Ready"
    )

    def test_job(fn):
        s.ready(fn(lambda msg: None, threading.Event()))

    monkeypatch.setattr(s.job, "start", test_job)
    s.check.click()
    assert "Vision passed" in s.report.text() and s.check.isEnabled()
    assert cfg.llm.backend == "disabled" and not paths.config_path.exists()
    s.choose.click()
    assert cfg.llm.backend == "disabled" and not paths.config_path.exists()
    d._save()
    saved = AssistantConfig.load(paths.config_path)
    assert saved.stt.model_path == str(library)
    assert saved.llm.model == "text:3b" and saved.llm.vision_model == "image:4b"
    assert saved.llm.backend == "installed" and not saved.llm.endpoint
    reopened = SettingsDialog(saved, paths)
    assert reopened.setup.vision_model.currentData() == "image:4b"
    assert reopened.setup.text_model.currentData() == "text:3b"
    assert reopened.setup.local_speech.currentData() == str(library)
    reopened.reject()
    app.processEvents()
