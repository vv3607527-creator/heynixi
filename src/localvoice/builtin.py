"""Use existing Ollama GGUF layers with a local llama.cpp executable. No downloads."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
import json
import os
import re
import secrets
import atexit
import threading
import socket
import subprocess
import sys
import time
import urllib.request

from localvoice.models import LocalOnly


@dataclass(frozen=True)
class Installed:
    name: str
    weights: Path
    projector: Path | None = None

    @property
    def size(self):
        return self.weights.stat().st_size + (
            self.projector.stat().st_size if self.projector else 0
        )


def runtime():
    if sys.platform != "win32":
        return None
    # Search Jan's versioned backends and explicitly installed llama.cpp directories.
    path = os.environ.get("APPDATA")
    if path:
        root = Path(path) / "Jan" / "data" / "llamacpp" / "backends"
        for server in sorted(root.glob("b*/win-*-x64/build/bin/llama-server.exe"), reverse=True):
            if server.is_file() and re.fullmatch(r"b\d+", server.parents[3].name):
                return server
    for base in ("ProgramFiles", "LOCALAPPDATA"):
        if not os.environ.get(base):
            continue
        for folder in ("llama.cpp", "Programs/llama.cpp"):
            server = Path(os.environ[base]) / folder / "llama-server.exe"
            if server.is_file():
                return server
    return None


def _layer(root, entry):
    digest = entry.get("digest", "")
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", digest):
        raise ValueError("Invalid layer digest.")
    p = root / "blobs" / digest.replace(":", "-")
    if p.stat().st_size != entry["size"]:
        raise ValueError("Incomplete layer.")
    with p.open("rb") as f:
        if f.read(4) != b"GGUF":
            raise ValueError("Not GGUF.")
    return p


def installed(root=None):
    if root is None:
        root = Path(os.environ.get("OLLAMA_MODELS") or (Path.home() / ".ollama/models"))
    models = {}
    for base in (
        "manifests/registry.ollama.ai/library",
        "manifests-v2/ollama.com/library",
    ):
        for f in sorted((root / base).glob("*/*")):
            try:
                name = f"{f.parent.name}:{f.name}"
                if name in models or not f.is_file() or f.stat().st_size > 1_000_000:
                    continue
                spec = json.loads(f.read_text(encoding="utf8"))
                layers = {entry["mediaType"].rsplit(".", 1)[-1]: entry for entry in spec["layers"]}
                weights = _layer(root, layers["model"])
                vision = _layer(root, layers["projector"]) if "projector" in layers else None
                models[name] = Installed(name, weights, vision)
            except (
                ValueError,
                IndexError,
                KeyError,
                TypeError,
                OSError,
                AttributeError,
            ):
                continue
    return models


def speech_models(managed=None):
    """Discover complete local snapshots without invoking any download APIs."""
    folder = Path(os.environ.get("HF_HOME") or Path.home() / ".cache" / "huggingface")
    hub = Path(os.environ.get("HF_HUB_CACHE") or folder / "hub")
    candidates = [
        (p.parents[1].name.split("--")[-1], p)
        for p in hub.glob("models--*--faster-whisper-*/snapshots/*")
    ]
    if managed is not None:
        candidates.extend(("faster-" + p.parent.name, p) for p in Path(managed).glob("whisper-*/*"))
    results = {}
    for name, p in sorted(candidates):
        if all((p / k).is_file() for k in ("model.bin", "config.json", "tokenizer.json")):
            if name in results:
                name += " (" + p.name[:8] + ")"
            results[name] = p
    return results


_active = set()
_lock = threading.Lock()


def _stop_child(process):
    if process.poll() is None:
        try:
            process.terminate()
        except OSError:
            pass


def stop_inference():
    with _lock:
        for process in list(_active):
            _stop_child(process)


atexit.register(stop_inference)


@contextmanager
def inference(model, vision=False, cancel=None):
    """Run a private authenticated server only for the lifetime of a local request."""
    if cancel is not None and cancel.is_set():
        raise ValueError("Cancelled.")
    engine = runtime()
    entry = installed().get(model)
    if not entry or not engine:
        raise ValueError("Select an installed model and check the local llama.cpp engine in Setup.")
    if vision and not entry.projector:
        raise ValueError("Choose an installed model with a vision projector in Setup.")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    token = secrets.token_urlsafe(32)
    cmd = [
        str(engine),
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--api-key",
        token,
        "--model",
        str(entry.weights),
        "--alias",
        model,
        "--ctx-size",
        "4096",
        "--parallel",
        "1",
        "--offline",
        "--no-webui",
        "--reasoning",
        "off",
        "--no-warmup",
        "--threads",
        str(min(6, max(1, (os.cpu_count() or 4) // 2))),
    ]
    if vision:
        cmd.extend(["--mmproj", str(entry.projector)])
    else:
        cmd.append("--no-mmproj")
    env = {
        k: v for k, v in os.environ.items() if not k.upper().startswith(("LLAMA_", "GGML_", "HF_"))
    }
    env["HF_HUB_OFFLINE"] = "1"
    env["PATH"] = (
        str(engine.parent)
        + os.pathsep
        + os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
    )
    child = subprocess.Popen(
        cmd,
        env=env,
        cwd=engine.parent,
        shell=False,
        creationflags=subprocess.CREATE_NO_WINDOW,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    with _lock:
        _active.add(child)
    finished = threading.Event()
    if cancel is not None:

        def watch():
            while not finished.wait(0.15):
                if cancel.is_set():
                    _stop_child(child)
                    return

        threading.Thread(target=watch, daemon=True).start()
    try:
        address = f"http://127.0.0.1:{port}"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), LocalOnly())
        start = time.monotonic()
        while time.monotonic() - start < 70:
            if child.poll() is not None:
                raise ValueError(
                    f"Local model {model} could not start (exit {child.returncode}). Check the available memory and runtime."
                )
            try:
                req = urllib.request.Request(
                    address + "/health", headers={"Authorization": "Bearer " + token}
                )
                with opener.open(req, timeout=1) as response:
                    if response.status == 200 and child.poll() is None:
                        break
            except OSError:
                pass
            time.sleep(0.15)
        else:
            raise ValueError("The local model took too long to start.")
        yield address + "/v1/chat/completions", token
    finally:
        finished.set()
        _stop_child(child)
        try:
            child.wait(timeout=10)
        finally:
            with _lock:
                _active.discard(child)
