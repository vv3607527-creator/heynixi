from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from localvoice.config import LlmConfig
from localvoice.llm import LlmError, LocalLlmClient, llm_status
from localvoice.local_endpoint import local_endpoint_error


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://127.0.0.1:8080/v1/chat/completions",
        "http://localhost:11434/v1/chat/completions",
        "http://[::1]:8080/v1/chat/completions",
        "https://127.0.0.1:8443/custom",
    ],
)
def test_loopback_endpoints_accepted(endpoint: str) -> None:
    assert local_endpoint_error(endpoint) is None


@pytest.mark.parametrize(
    "endpoint",
    [
        "",
        "ftp://127.0.0.1/model",
        "http://example.com/v1/chat/completions",
        "http://192.168.1.10:8080/v1/chat/completions",
        "http://user:pass@127.0.0.1:8080/v1/chat/completions",
        "http://127.0.0.1:8080/path#fragment",
        "not-a-url",
    ],
)
def test_non_loopback_or_invalid_endpoints_rejected(endpoint: str) -> None:
    assert local_endpoint_error(endpoint) is not None


def test_llm_status_honest_defaults() -> None:
    disabled = llm_status(LlmConfig())
    assert disabled.configured is False
    assert "Disabled" in disabled.detail

    configured = llm_status(
        LlmConfig(
            backend="openai_compatible",
            endpoint="http://127.0.0.1:8080/v1/chat/completions",
            model="local-model",
        )
    )
    assert configured.configured is True
    assert "local-model" in configured.detail


def test_disabled_client_never_calls_network() -> None:
    client = LocalLlmClient(LlmConfig())
    with pytest.raises(LlmError) as excinfo:
        client.draft("hello")
    assert "disabled" in str(excinfo.value).lower()


class _Handler(BaseHTTPRequestHandler):
    response_body: dict | None = None
    status = 200
    location: str | None = None
    received: dict | None = None

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        type(self).received = json.loads(raw.decode("utf-8"))
        if self.location:
            self.send_response(302)
            self.send_header("Location", self.location)
            self.end_headers()
            return
        body = json.dumps(self.response_body or {}).encode("utf-8")
        self.send_response(self.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # noqa: ANN002
        return


@pytest.fixture()
def local_server():
    _Handler.received = None
    _Handler.location = None
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_local_draft_request_and_response(local_server) -> None:
    _Handler.response_body = {
        "choices": [{"message": {"content": "  A local draft.  "}}]
    }
    port = local_server.server_address[1]
    config = LlmConfig(
        backend="openai_compatible",
        endpoint=f"http://127.0.0.1:{port}/v1/chat/completions",
        model="test-model",
        timeout_seconds=5,
    )
    client = LocalLlmClient(config)
    assert client.draft("Write a status") == "A local draft."
    assert _Handler.received is not None
    assert _Handler.received["model"] == "test-model"
    assert _Handler.received["messages"][-1]["content"] == "Write a status"
    assert _Handler.received["stream"] is False


def test_local_region_request(local_server):
    _Handler.response_body = {"choices": [{"message": {"content": "A chart."}}]}
    port = local_server.server_address[1]
    client = LocalLlmClient(LlmConfig(
        backend="openai_compatible",
        endpoint=f"http://127.0.0.1:{port}/v1/chat/completions", model="vision"
    ))
    client.image = "data:image/png;base64,ZmFrZQ=="
    assert client.draft("What is this?") == "A chart."
    content = _Handler.received["messages"][-1]["content"]
    assert content[1]["image_url"]["url"] == client.image


def test_redirects_are_rejected(local_server) -> None:
    _Handler.location = "http://example.com/collect"
    port = local_server.server_address[1]
    config = LlmConfig(
        backend="openai_compatible",
        endpoint=f"http://127.0.0.1:{port}/v1/chat/completions",
        model="test-model",
        timeout_seconds=5,
    )
    with pytest.raises(LlmError):
        LocalLlmClient(config).draft("hello")
    assert _Handler.received is not None


def test_invalid_json_and_empty_choices(local_server) -> None:
    _Handler.response_body = {"unexpected": "shape"}
    port = local_server.server_address[1]
    config = LlmConfig(
        backend="openai_compatible",
        endpoint=f"http://127.0.0.1:{port}/v1/chat/completions",
        model="test-model",
        timeout_seconds=5,
    )
    with pytest.raises(LlmError):
        LocalLlmClient(config).draft("hello")
