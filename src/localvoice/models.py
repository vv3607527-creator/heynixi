"""Explicit, resumable downloads. Model inference never calls these functions."""

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import urllib.parse
import urllib.request

SPEECH = {
    "Tiny · 75 MB": "tiny",
    "Base · 145 MB": "base",
    "Small · 485 MB": "small",
    "Medium · 1.5 GB": "medium",
    "Large v3 · 3.1 GB": "large-v3",
}
BRAINS = {
    "Qwen3.5 0.8B · 1.3 GB": "qwen3.5:0.8b",
    "Qwen3.5 2B · 2.7 GB": "qwen3.5:2b",
    "Qwen 2.5 1.5B · 1 GB": "qwen2.5:1.5b",
    "Qwen 2.5 3B · 1.9 GB": "qwen2.5:3b",
    "Vision · Gemma 3 4B · 3.3 GB": "gemma3:4b",
}
OLLAMA = "http://127.0.0.1:11434"


def read_json(url):
    with urllib.request.urlopen(url, timeout=12) as stream:
        return json.loads(stream.read(2_000_000))


def weather(city):
    query = urllib.parse.urlencode({"name": city, "count": 1, "language": "en"})
    match = read_json("https://geocoding-api.open-meteo.com/v1/search?" + query).get("results")
    if not match:
        raise ValueError("City not found")
    query = urllib.parse.urlencode(
        {
            "latitude": float(match[0]["latitude"]),
            "longitude": float(match[0]["longitude"]),
            "current": "temperature_2m,weather_code",
        }
    )
    data = read_json("https://api.open-meteo.com/v1/forecast?" + query)["current"]
    code = int(data["weather_code"])
    state = next(
        text
        for limit, text in [
            (0, "Clear"),
            (3, "Cloud"),
            (48, "Fog"),
            (67, "Rain"),
            (77, "Snow"),
            (82, "Rain"),
            (86, "Snow"),
            (999, "Storm"),
        ]
        if code <= limit
    )
    return f"{round(data['temperature_2m'])}° {state}"


def _download(url, dest, size, digest, progress, cancel):
    part = dest.with_suffix(dest.suffix + ".part")
    if dest.is_file() and dest.stat().st_size == size:
        if not digest or _sha256(dest) == digest:
            return
    start = part.stat().st_size if part.is_file() else 0
    if size - start > shutil.disk_usage(dest.parent).free:
        raise ValueError("Not enough free disk space for this model.")
    if start >= size:
        start = 0
    request = urllib.request.Request(url, headers={"Range": f"bytes={start}-"} if start else {})
    with urllib.request.urlopen(request, timeout=30) as stream:
        if not stream.geturl().startswith("https://"):
            raise ValueError("Model server did not return an HTTPS download.")
        if stream.status != 206:
            start = 0
        elif not stream.headers.get("Content-Range", "").startswith(f"bytes {start}-"):
            raise ValueError("The server did not return the expected file range.")
        with part.open("ab" if start else "wb") as f:
            while not cancel.is_set():
                block = stream.read(512 * 1024)
                if not block:
                    break
                if f.tell() + len(block) > size:
                    raise ValueError("Unexpected file size.")
                f.write(block)
                progress(f"{dest.name}   {f.tell() * 100 // size}%")
    if cancel.is_set() or part.stat().st_size != size:
        raise ValueError("Paused. Choose Download again to resume.")
    if digest and _sha256(part) != digest:
        part.unlink()
        raise ValueError("Model verification failed. Download again.")
    os.replace(part, dest)


def _sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def install_speech(model, root, progress, cancel):
    if model not in SPEECH.values():
        raise ValueError("Unknown speech model.")
    repo = "Systran/faster-whisper-" + model
    metadata = read_json("https://huggingface.co/api/models/" + repo + "?blobs=true")
    revision = metadata["sha"]
    if not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError("No valid model revision.")
    folder = Path(root) / ("whisper-" + model) / revision
    folder.mkdir(parents=True, exist_ok=True)
    files = {f["rfilename"]: f for f in metadata["siblings"]}
    vocabulary = next((n for n in ["vocabulary.json", "vocabulary.txt"] if n in files), None)
    names = ["config.json", "tokenizer.json", vocabulary, "model.bin"]
    if "preprocessor_config.json" in files:
        names.insert(0, "preprocessor_config.json")
    for name in names:
        if not name or name not in files:
            raise ValueError("The model repository is missing a required file.")
        if cancel.is_set():
            raise ValueError("Download paused.")
        file = files[name]
        digest = file.get("lfs", {}).get("sha256")
        if name == "model.bin" and not digest:
            raise ValueError("Missing model checksum.")
        _download(
            f"https://huggingface.co/{repo}/resolve/{revision}/{name}",
            folder / name,
            int(file["size"]),
            digest,
            progress,
            cancel,
        )
    return str(folder)


class LocalOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def install_brain(model, progress, cancel):
    if model not in BRAINS.values():
        raise ValueError("Unknown model.")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), LocalOnly())
    payload = json.dumps({"model": model, "stream": True}).encode()
    req = urllib.request.Request(
        OLLAMA + "/api/pull", data=payload, headers={"Content-Type": "application/json"}
    )
    try:
        with opener.open(req, timeout=40) as stream:
            for line in stream:
                if cancel.is_set():
                    raise ValueError("Download paused. Choose Download to resume.")
                msg = json.loads(line)
                if msg.get("error"):
                    raise ValueError(msg["error"])
                status = msg.get("status", "Downloading")
                if status == "success":
                    return model
                if msg.get("total"):
                    status = f"Downloading   {100 * msg.get('completed', 0) // msg['total']}%"
                progress(status)
    except OSError as exc:
        raise ValueError("Start Ollama on this PC, then select Download again.") from exc
    raise ValueError("Download interrupted. Choose Download to resume.")
