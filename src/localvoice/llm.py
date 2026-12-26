"""Explicit local drafting via an OpenAI-compatible loopback endpoint.

No endpoint or model is configured by default. The client is only constructed
and called for drafting, selected regions and opt-in polished dictation, never at
startup. Redirects and proxies are disabled so a loopback request cannot be
silently forwarded to a remote host.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from localvoice.config import LlmConfig
from localvoice.local_endpoint import local_endpoint_error

MAX_RESPONSE_BYTES = 4 * 1024 * 1024


class LlmError(RuntimeError):
    pass


@dataclass(frozen=True)
class LlmStatus:
    configured: bool
    detail: str


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        return None


def llm_status(config: LlmConfig) -> LlmStatus:
    if config.backend == "disabled":
        return LlmStatus(
            False,
            "Disabled. No local model endpoint is configured, and nothing is sent.",
        )
    if config.backend == "installed":
        from localvoice.builtin import installed, runtime

        if runtime() is None:
            return LlmStatus(False, "A local llama.cpp engine is required. Check Setup.")
        if config.model not in installed():
            return LlmStatus(False, "Choose a complete model under Setup.")
        return LlmStatus(True, f"{config.model}   ·   On this PC via llama.cpp")
    if config.backend != "openai_compatible":
        return LlmStatus(False, "Unknown local AI backend.")
    error = local_endpoint_error(config.endpoint)
    if error:
        return LlmStatus(False, error)
    if not config.model.strip():
        return LlmStatus(False, "A model name is required.")
    host = urllib.parse.urlsplit(config.endpoint).hostname or "loopback"
    return LlmStatus(
        True,
        f"Ready for explicit drafts using model '{config.model.strip()}' at {host}.",
    )


class LocalLlmClient:
    def __init__(self, config: LlmConfig, *, opener: urllib.request.OpenerDirector | None = None):
        self.config = config
        self.image: str | None = None
        self.cancel = None
        self._opener = opener or urllib.request.build_opener(
            urllib.request.ProxyHandler({}), _NoRedirects()
        )

    def configuration_error(self) -> str | None:
        if self.config.backend == "disabled":
            return (
                "Local AI drafting is disabled. Choose installed models in Setup "
                "or a loopback server under Local AI."
            )
        if self.config.backend == "installed":
            status = llm_status(self.config)
            return None if status.configured else status.detail
        if self.config.backend != "openai_compatible":
            return "Unknown local AI backend."
        endpoint_error = local_endpoint_error(self.config.endpoint)
        if endpoint_error:
            return endpoint_error
        if not self.config.model.strip():
            return "A local model name is required."
        return None

    def draft(self, prompt: str) -> str:
        error = self.configuration_error()
        if error:
            raise LlmError(error)
        clean_prompt = (prompt or "").strip()
        if not clean_prompt:
            raise LlmError("Enter a prompt to draft.")

        if self.config.backend == "installed":
            from localvoice.builtin import inference

            model = (self.config.vision_model or self.config.model) if self.image else self.config.model
            try:
                with inference(model, vision=bool(self.image), cancel=self.cancel) as (endpoint, token):
                    return self._request(clean_prompt, endpoint, model, token)
            except (OSError, ValueError) as exc:
                raise LlmError(str(exc)) from exc
        return self._request(clean_prompt, self.config.endpoint.strip(), self.config.model.strip())

    def _request(self, clean_prompt, endpoint, model, token=""):
        content = clean_prompt
        if self.image:
            content = [
                {"type": "text", "text": clean_prompt},
                {"type": "image_url", "image_url": {"url": self.image}},
            ]
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": self.config.system_prompt.strip()},
                {"role": "user", "content": content},
            ],
            "temperature": 0.4,
            "stream": False,
        }
        if token:
            payload.update(max_tokens=700, temperature=0.15)
        request = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                **({"Authorization": "Bearer " + token} if token else {}),
            },
            method="POST",
        )
        try:
            with self._opener.open(request, timeout=max(5, int(self.config.timeout_seconds))) as response:
                final_url = response.geturl()
                final_error = local_endpoint_error(final_url)
                if final_error:
                    raise LlmError("The local endpoint attempted to leave loopback; response ignored.")
                raw = response.read(MAX_RESPONSE_BYTES + 1)
        except urllib.error.HTTPError as exc:
            message = (exc.reason or "HTTP error") if exc.reason else "HTTP error"
            raise LlmError(f"Local model returned HTTP {exc.code}: {message}") from exc
        except urllib.error.URLError as exc:
            raise LlmError(
                f"Could not reach the local endpoint: {exc.reason}. "
                "Check that your local server is running."
            ) from exc
        except TimeoutError as exc:
            raise LlmError("The local model request timed out.") from exc

        if len(raw) > MAX_RESPONSE_BYTES:
            raise LlmError("The local model response was too large.")
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise LlmError("The local model returned an invalid JSON response.") from exc

        text = _extract_text(data)
        if not text:
            raise LlmError(
                "The local endpoint returned no text. Use an OpenAI-compatible chat-completions endpoint."
            )
        return text


def _extract_text(data: object) -> str:
    if not isinstance(data, dict):
        return ""
    choices = data.get("choices")
    if isinstance(choices, list) and choices:
        first = choices[0]
        if isinstance(first, dict):
            message = first.get("message")
            if isinstance(message, dict):
                content = message.get("content")
                if isinstance(content, str) and content.strip():
                    return content.strip()
            text = first.get("text")
            if isinstance(text, str) and text.strip():
                return text.strip()
    response = data.get("response")
    if isinstance(response, str) and response.strip():
        return response.strip()
    return ""
