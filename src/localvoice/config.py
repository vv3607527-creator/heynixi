"""User configuration and explicit model/endpoint settings.

The defaults are deliberately conservative: transcription and AI drafting are
disabled, no model is bundled, and no endpoint is configured.
"""

from __future__ import annotations

import copy
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from localvoice.local_endpoint import local_endpoint_error

import urllib.parse

THEMES = ("light", "dark")
EYE_COLORS = {
    "White": "#FFFFFF",
    "Blue": "#3882F6",
    "Green": "#34C759",
    "Yellow": "#FFD60A",
    "Orange": "#FF9F0A",
    "Pink": "#FF375F",
    "Purple": "#BF5AF2",
}
WIDGETS = (
    "America/New_York",
    "Europe/London",
    "Asia/Kolkata",
    "Asia/Tokyo",
    "America/Los_Angeles",
    "Asia/Singapore",
    "Australia/Sydney",
    "Europe/Paris",
    "To-dos",
    "Water",
    "Weather",
)
NOTCH_ACTIONS = (
    "Music",
    "Timer",
    "Note",
    "Shelf",
    "To-dos",
    "Focus",
    "Apps",
    "History",
    "Reminders",
    "Stopwatch",
    "Widgets",
    "Agent",
    "Hologram",
    "Look",
    "Weather",
    "Controls",
    "Explain this",
)
SURFACES = {
    "Black": "#000000",
    "Graphite": "#22242D",
    "Blue mist": "#21385B",
    "Lavender": "#42365B",
    "Sage": "#1F4039",
    "Rose": "#552F40",
    "Glass": "#121924",
}
OVERLAY_CORNERS = ("top-center", "top-left", "top-right", "bottom-left", "bottom-right")
STT_BACKENDS = ("disabled", "faster_whisper")
LLM_BACKENDS = ("disabled", "openai_compatible", "installed")

DEFAULT_SYSTEM_PROMPT = (
    "You are a concise local drafting assistant. Write clear, practical prose. "
    "Do not invent facts that the user did not provide."
)


@dataclass
class SttConfig:
    backend: str = "disabled"
    model_path: str = ""
    language: str = "en"
    device: str = "cpu"
    compute_type: str = "int8"
    beam_size: int = 5
    microphone: str = ""


@dataclass
class LlmConfig:
    backend: str = "disabled"
    endpoint: str = ""
    model: str = ""
    timeout_seconds: int = 60
    system_prompt: str = DEFAULT_SYSTEM_PROMPT
    vision_model: str = ""


@dataclass
class FileSearchConfig:
    roots: list[str] = field(default_factory=list)
    max_results: int = 25
    max_depth: int = 6


@dataclass
class AppEntry:
    id: str
    label: str
    executable: str
    args: list[str] = field(default_factory=list)
    platforms: list[str] = field(default_factory=lambda: ["win32"])
    enabled: bool = True
    search_url: str = ""


@dataclass
class HotkeyConfig:
    """System-wide trigger keys. Defaults match the documented shortcuts."""

    enabled: bool = True
    right_ctrl_command: bool = True
    right_alt_dictation: bool = True
    f9_history: bool = True


@dataclass
class VoiceConfig:
    """What happens after a voice capture finishes."""

    dictation_style: str = "clean"
    dictionary: str = ""
    replies: str = "Silent"
    preview: bool = True
    duck: bool = False
    auto_run_tasks: bool = True
    execute_open_apps: bool = True
    auto_send_messages: bool = False
    type_delay_ms: int = 900
    app_start_wait_ms: int = 2600


@dataclass
class OverlayConfig:
    enabled: bool = True
    corner: str = "top-center"
    eye: str = "White"
    eye_hex: str = ""
    surface: str = "Black"
    opacity: int = 100
    shape: str = "Notch"
    song_bar: bool = True
    song_change: bool = False
    clipboard: bool = False
    indicators: bool = False
    city: str = ""
    websites: str = ""

    @property
    def eye_color(self):
        return self.eye_hex or EYE_COLORS.get(self.eye, "#FFFFFF")

    widgets: list[str] = field(
        default_factory=lambda: ["Europe/London", "Asia/Kolkata", "To-dos", "Water"]
    )
    widget_widths: dict[str, int] = field(default_factory=dict)
    name: str = "Nixi"
    shortcuts: list[str] = field(default_factory=lambda: list(NOTCH_ACTIONS[:4]))


@dataclass
class MessagingConfig:
    enabled: bool = True
    apps: list[str] = field(
        default_factory=lambda: [
            "WhatsApp",
            "Slack",
            "Microsoft Teams",
            "Telegram",
            "Discord",
            "Outlook",
        ]
    )
    poll_seconds: int = 15


def default_apps() -> list[AppEntry]:
    """Small, explicit allow-list. Arbitrary shell commands are never exposed."""
    return [
        AppEntry(id="notepad", label="Notepad", executable="notepad.exe"),
        AppEntry(id="calculator", label="Calculator", executable="calc.exe"),
        AppEntry(id="files", label="File Explorer", executable="explorer.exe"),
        AppEntry(id="paint", label="Paint", executable="mspaint.exe"),
    ]


@dataclass
class AssistantConfig:
    version: int = 2
    theme: str = "light"
    always_on_top: bool = True
    stt: SttConfig = field(default_factory=SttConfig)
    llm: LlmConfig = field(default_factory=LlmConfig)
    file_search: FileSearchConfig = field(default_factory=FileSearchConfig)
    apps: list[AppEntry] = field(default_factory=default_apps)
    hotkeys: HotkeyConfig = field(default_factory=HotkeyConfig)
    voice: VoiceConfig = field(default_factory=VoiceConfig)
    overlay: OverlayConfig = field(default_factory=OverlayConfig)
    messaging: MessagingConfig = field(default_factory=MessagingConfig)
    reminder_check_seconds: int = 30
    load_warning: str | None = field(default=None, compare=False, repr=False)

    def to_dict(self, *, include_internal: bool = False) -> dict[str, Any]:
        data: dict[str, Any] = {
            "version": self.version,
            "theme": self.theme,
            "always_on_top": self.always_on_top,
            "stt": {
                "backend": self.stt.backend,
                "model_path": self.stt.model_path,
                "language": self.stt.language,
                "device": self.stt.device,
                "compute_type": self.stt.compute_type,
                "beam_size": self.stt.beam_size,
                "microphone": self.stt.microphone,
            },
            "llm": {
                "backend": self.llm.backend,
                "endpoint": self.llm.endpoint,
                "model": self.llm.model,
                "vision_model": self.llm.vision_model,
                "timeout_seconds": self.llm.timeout_seconds,
                "system_prompt": self.llm.system_prompt,
            },
            "file_search": {
                "roots": list(self.file_search.roots),
                "max_results": self.file_search.max_results,
                "max_depth": self.file_search.max_depth,
            },
            "apps": [
                {
                    "id": app.id,
                    "label": app.label,
                    "executable": app.executable,
                    "args": list(app.args),
                    "platforms": list(app.platforms),
                    "enabled": app.enabled,
                    "search_url": app.search_url,
                }
                for app in self.apps
            ],
            "hotkeys": {
                "enabled": self.hotkeys.enabled,
                "right_ctrl_command": self.hotkeys.right_ctrl_command,
                "right_alt_dictation": self.hotkeys.right_alt_dictation,
                "f9_history": self.hotkeys.f9_history,
            },
            "voice": {
                "dictation_style": self.voice.dictation_style,
                "dictionary": self.voice.dictionary,
                "replies": self.voice.replies,
                "preview": self.voice.preview,
                "duck": self.voice.duck,
                "auto_run_tasks": self.voice.auto_run_tasks,
                "execute_open_apps": self.voice.execute_open_apps,
                "auto_send_messages": self.voice.auto_send_messages,
                "type_delay_ms": self.voice.type_delay_ms,
                "app_start_wait_ms": self.voice.app_start_wait_ms,
            },
            "overlay": {
                "enabled": self.overlay.enabled,
                "corner": self.overlay.corner,
                "eye": self.overlay.eye,
                "eye_hex": self.overlay.eye_hex,
                "surface": self.overlay.surface,
                "shape": self.overlay.shape,
                "opacity": self.overlay.opacity,
                "song_bar": self.overlay.song_bar,
                "song_change": self.overlay.song_change,
                "clipboard": self.overlay.clipboard,
                "indicators": self.overlay.indicators,
                "city": self.overlay.city,
                "websites": self.overlay.websites,
                "widgets": list(self.overlay.widgets),
                "widget_widths": dict(self.overlay.widget_widths),
                "name": self.overlay.name,
                "shortcuts": list(self.overlay.shortcuts),
            },
            "messaging": {
                "enabled": self.messaging.enabled,
                "apps": list(self.messaging.apps),
                "poll_seconds": self.messaging.poll_seconds,
            },
            "reminder_check_seconds": self.reminder_check_seconds,
        }
        if include_internal and self.load_warning:
            data["load_warning"] = self.load_warning
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AssistantConfig":
        if not isinstance(data, dict):
            return cls(load_warning="Configuration was not a JSON object; defaults were used.")

        stt_data = data.get("stt") if isinstance(data.get("stt"), dict) else {}
        llm_data = data.get("llm") if isinstance(data.get("llm"), dict) else {}
        search_data = data.get("file_search") if isinstance(data.get("file_search"), dict) else {}

        stt = SttConfig(
            backend=_choice(stt_data.get("backend"), STT_BACKENDS, "disabled"),
            model_path=_text(stt_data.get("model_path")),
            language=_text(stt_data.get("language"), "en"),
            device=_text(stt_data.get("device"), "cpu"),
            compute_type=_text(stt_data.get("compute_type"), "int8"),
            microphone=_text(stt_data.get("microphone"))[:256],
            beam_size=_int(stt_data.get("beam_size"), 5, 1, 20),
        )
        llm = LlmConfig(
            backend=_choice(llm_data.get("backend"), LLM_BACKENDS, "disabled"),
            endpoint=_text(llm_data.get("endpoint")),
            model=_text(llm_data.get("model")),
            vision_model=_text(llm_data.get("vision_model")),
            timeout_seconds=_int(llm_data.get("timeout_seconds"), 60, 5, 600),
            system_prompt=_text(llm_data.get("system_prompt"), DEFAULT_SYSTEM_PROMPT),
        )
        search = FileSearchConfig(
            roots=_list(search_data.get("roots")),
            max_results=_int(search_data.get("max_results"), 25, 1, 200),
            max_depth=_int(search_data.get("max_depth"), 6, 1, 20),
        )

        apps = default_apps()
        raw_apps = data.get("apps")
        if isinstance(raw_apps, list):
            parsed: list[AppEntry] = []
            for raw in raw_apps:
                if not isinstance(raw, dict):
                    continue
                app_id = _text(raw.get("id")).strip()
                label = _text(raw.get("label")).strip()
                executable = _text(raw.get("executable")).strip()
                if not app_id or not label or not executable:
                    continue
                parsed.append(
                    AppEntry(
                        id=app_id,
                        label=label,
                        executable=executable,
                        args=_list(value=raw.get("args")),
                        platforms=[
                            item for item in _list(value=raw.get("platforms"), default=["win32"]) if item
                        ],
                        enabled=bool(raw.get("enabled", True)),
                        search_url=_text(raw.get("search_url")),
                    )
                )
            apps = parsed

        hotkeys_data = data.get("hotkeys") if isinstance(data.get("hotkeys"), dict) else {}
        voice_data = data.get("voice") if isinstance(data.get("voice"), dict) else {}
        overlay_data = data.get("overlay") if isinstance(data.get("overlay"), dict) else {}
        messaging_data = data.get("messaging") if isinstance(data.get("messaging"), dict) else {}

        hotkeys = HotkeyConfig(
            enabled=bool(hotkeys_data.get("enabled", True)),
            right_ctrl_command=bool(hotkeys_data.get("right_ctrl_command", True)),
            right_alt_dictation=bool(hotkeys_data.get("right_alt_dictation", True)),
            f9_history=bool(hotkeys_data.get("f9_history", True)),
        )
        voice = VoiceConfig(
            dictation_style=_choice(
                voice_data.get("dictation_style"), ("raw", "clean", "polished"), "clean"
            ),
            replies=_choice(
                voice_data.get("replies"), ("Silent", "System voice", "Recorded voice"), "Silent"
            ),
            preview=voice_data.get("preview", True) is True,
            duck=voice_data.get("duck") is True,
            dictionary=str(voice_data.get("dictionary", ""))[:5000],
            auto_run_tasks=bool(voice_data.get("auto_run_tasks", True)),
            execute_open_apps=bool(voice_data.get("execute_open_apps", True)),
            auto_send_messages=bool(voice_data.get("auto_send_messages", False)),
            type_delay_ms=_int(voice_data.get("type_delay_ms"), 900, 0, 10_000),
            app_start_wait_ms=_int(voice_data.get("app_start_wait_ms"), 2600, 0, 30_000),
        )
        shortcuts = _list(overlay_data.get("shortcuts"), list(NOTCH_ACTIONS[:4]))
        # Before the persistent notch, top-right was the transient toast default.
        corner = _choice(overlay_data.get("corner"), OVERLAY_CORNERS, "top-center")
        if "eye" not in overlay_data and corner == "top-right":
            corner = "top-center"
        widget_names = _list(overlay_data.get("widgets"))
        widths = overlay_data.get("widget_widths")
        custom_eye = _text(overlay_data.get("eye_hex"))
        overlay = OverlayConfig(
            eye_hex=custom_eye if re.fullmatch("#[0-9a-fA-F]{6}", custom_eye) else "",
            surface=_choice(overlay_data.get("surface"), tuple(SURFACES), "Black"),
            shape=_choice(overlay_data.get("shape"), ("Notch", "Capsule"), "Notch"),
            opacity=_int(overlay_data.get("opacity"), 100, 45, 100),
            song_bar=overlay_data.get("song_bar", True) is True,
            song_change=overlay_data.get("song_change") is True,
            clipboard=overlay_data.get("clipboard") is True,
            indicators=overlay_data.get("indicators") is True,
            city=_text(overlay_data.get("city"))[:100],
            websites=_text(overlay_data.get("websites"))[:5000],
            widgets=list(dict.fromkeys(w for w in widget_names if w in WIDGETS))[:4]
            or OverlayConfig().widgets,
            widget_widths={w: _int(v, 1, 1, 2) for w, v in widths.items() if w in WIDGETS}
            if isinstance(widths, dict)
            else {},
            enabled=bool(overlay_data.get("enabled", True)),
            corner=corner,
            eye=_choice(overlay_data.get("eye"), tuple(EYE_COLORS), "White"),
            name=str(overlay_data.get("name", "Nixi")).strip()[:24] or "Nixi",
            shortcuts=[s for s in shortcuts if s in NOTCH_ACTIONS][:4] or list(NOTCH_ACTIONS[:4]),
        )
        messaging = MessagingConfig(
            enabled=bool(messaging_data.get("enabled", True)),
            apps=_list(
                value=messaging_data.get("apps"),
                default=[
                    "WhatsApp",
                    "Slack",
                    "Microsoft Teams",
                    "Telegram",
                    "Discord",
                    "Outlook",
                ],
            ),
            poll_seconds=_int(messaging_data.get("poll_seconds"), 15, 5, 600),
        )

        return cls(
            version=_int(data.get("version"), 2, 1, 100),
            theme=_choice(data.get("theme"), THEMES, "light"),
            always_on_top=bool(data.get("always_on_top", True)),
            stt=stt,
            llm=llm,
            file_search=search,
            apps=apps,
            hotkeys=hotkeys,
            voice=voice,
            overlay=overlay,
            messaging=messaging,
            reminder_check_seconds=_int(data.get("reminder_check_seconds"), 30, 5, 3600),
        )

    @classmethod
    def load(cls, path: str | Path) -> "AssistantConfig":
        config_path = Path(path)
        if not config_path.exists():
            return cls()
        try:
            raw = json.loads(config_path.read_text(encoding="utf-8"))
            config = cls.from_dict(raw)
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            return cls(load_warning=f"Could not read configuration ({exc}); defaults were used.")
        config.load_warning = None
        return config

    def save(self, path: str | Path) -> None:
        config_path = Path(path)
        config_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = config_path.with_suffix(config_path.suffix + ".tmp")
        payload = json.dumps(self.to_dict(), indent=2, ensure_ascii=False) + "\n"
        temporary.write_text(payload, encoding="utf-8")
        os.replace(temporary, config_path)

    def validate(self) -> list[str]:
        errors: list[str] = []
        if self.theme not in THEMES:
            errors.append(f"Theme must be one of: {', '.join(THEMES)}.")
        if self.stt.backend not in STT_BACKENDS:
            errors.append("Unknown transcription backend.")
        if self.llm.backend not in LLM_BACKENDS:
            errors.append("Unknown local AI backend.")
        if self.llm.endpoint:
            error = local_endpoint_error(self.llm.endpoint)
            if error:
                errors.append(f"Local AI endpoint: {error}")
        if self.llm.backend != "disabled":
            if self.llm.backend != "installed" and not self.llm.endpoint:
                errors.append("Local AI drafting requires an explicit loopback endpoint.")
            if not self.llm.model:
                errors.append("Local AI drafting requires an explicit model name.")
        if self.llm.timeout_seconds < 5 or self.llm.timeout_seconds > 600:
            errors.append("Local AI timeout must be between 5 and 600 seconds.")
        if self.file_search.max_results < 1 or self.file_search.max_results > 200:
            errors.append("File search results must be between 1 and 200.")
        if self.file_search.max_depth < 1 or self.file_search.max_depth > 20:
            errors.append("File search depth must be between 1 and 20.")

        seen: set[str] = set()
        for app in self.apps:
            if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,40}", app.id):
                errors.append(f"App id {app.id!r} is not a safe allow-list id.")
            if app.id in seen:
                errors.append(f"Duplicate app id {app.id!r}.")
            seen.add(app.id)
            if not app.executable.strip():
                errors.append(f"App {app.id!r} has no executable.")
            if app.search_url and not _valid_search_url(app.search_url):
                errors.append(f"App {app.id!r} search_url must be https://.")
        if self.messaging.poll_seconds < 5 or self.messaging.poll_seconds > 600:
            errors.append("Messaging scan interval must be between 5 and 600 seconds.")
        return errors

    def clone(self) -> "AssistantConfig":
        clone = copy.deepcopy(self)
        clone.load_warning = None
        return clone


def _text(value: Any, default: str = "") -> str:
    return value if isinstance(value, str) else default


def _int(value: Any, default: int, minimum: int, maximum: int) -> int:
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return max(minimum, min(maximum, value))
    return default


def _choice(value: Any, choices: tuple[str, ...], default: str) -> str:
    return value if isinstance(value, str) and value in choices else default


def _list(value: Any, default: list[str] | None = None) -> list[str]:
    """Coerce a JSON list to a list of non-empty strings."""
    if not isinstance(value, list):
        return list(default or [])
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]


def _valid_search_url(value: str) -> bool:
    try:
        parts = urllib.parse.urlsplit(value)
    except ValueError:
        return False
    return parts.scheme == "https" and bool(parts.netloc)
