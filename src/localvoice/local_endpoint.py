"""Validation for explicitly configured local HTTP endpoints.

Only loopback addresses are accepted. This is a hard guard for the local LLM
adapter: the application has no default remote endpoint and cannot silently be
pointed at an internet service through this setting.
"""

from __future__ import annotations

import ipaddress
from urllib.parse import urlsplit


def local_endpoint_error(endpoint: str) -> str | None:
    """Return a human-readable error, or ``None`` for a valid loopback URL."""
    value = (endpoint or "").strip()
    if not value:
        return "An endpoint is required."

    try:
        parts = urlsplit(value)
    except ValueError:
        return "The endpoint is not a valid URL."

    if parts.scheme.lower() not in {"http", "https"}:
        return "Use an http:// or https:// endpoint."
    if parts.username or parts.password:
        return "Credentials are not allowed in the endpoint URL."
    if parts.fragment:
        return "Fragments are not allowed in the endpoint URL."
    if not parts.hostname:
        return "The endpoint must include a host."

    host = parts.hostname.strip().lower()
    if host == "localhost":
        return None

    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return (
            "Only loopback endpoints are accepted (localhost, 127.0.0.1, or ::1). "
            "LocalVoice is local-first and has no remote AI service."
        )

    if not address.is_loopback:
        return (
            "Only loopback endpoints are accepted (localhost, 127.0.0.1, or ::1). "
            "LocalVoice is local-first and has no remote AI service."
        )
    return None
