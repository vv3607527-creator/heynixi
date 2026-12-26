"""Local speech-to-text and microphone capture adapters.

The only supported transcriber is an explicitly selected, local CTranslate2 /
faster-whisper model folder. The app validates that folder and constructs the
model with ``local_files_only=True``; it never downloads a model, never sends
audio anywhere, and never keeps a recording after transcription.
"""

from __future__ import annotations

import importlib.util
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from localvoice.config import SttConfig

STT_INSTALL_HINT = 'Install the optional local speech dependencies with: pip install -e ".[stt]"'


class SttError(RuntimeError):
    pass


@dataclass(frozen=True)
class SttStatus:
    ready: bool
    state: str
    detail: str


def stt_status(config: SttConfig) -> SttStatus:
    if config.backend == "disabled":
        return SttStatus(
            False,
            "disabled",
            "Disabled. Choose Faster-Whisper and an existing local model folder in "
            "Settings. No model is bundled or downloaded.",
        )
    if config.backend != "faster_whisper":
        return SttStatus(False, "error", "Unknown transcription backend.")

    model_path = Path(config.model_path).expanduser() if config.model_path else None
    if model_path is None or not config.model_path.strip():
        return SttStatus(
            False,
            "unconfigured",
            "Faster-Whisper is selected, but no local model folder is configured. "
            "LocalVoice will not download one.",
        )
    if not model_path.is_dir():
        return SttStatus(
            False,
            "unconfigured",
            f"Local model folder was not found: {model_path}",
        )
    if not (model_path / "model.bin").is_file():
        return SttStatus(
            False,
            "unconfigured",
            f"{model_path} is not a CTranslate2/faster-whisper model folder (model.bin is missing).",
        )

    # With an incomplete local folder Faster-Whisper can fall back to
    # Tokenizer.from_pretrained, even with local_files_only=True.
    if not (model_path / "tokenizer.json").is_file():
        return SttStatus(
            False,
            "unconfigured",
            "Missing tokenizer.json. Choose a complete local Whisper folder.",
        )

    missing = [
        package
        for package in ("faster_whisper", "sounddevice", "numpy")
        if importlib.util.find_spec(package) is None
    ]
    if missing:
        return SttStatus(
            False,
            "missing_dependency",
            f"Local model found, but optional packages are missing: "
            f"{', '.join(missing)}. {STT_INSTALL_HINT}",
        )
    return SttStatus(
        True,
        "ready",
        f"Ready. Local model: {model_path.name}. Audio is processed on this device.",
    )


class FasterWhisperTranscriber:
    """Lazily loaded local transcriber. The model is never fetched."""

    def __init__(self, config: SttConfig, temp_dir: str | Path):
        self.config = config
        self.temp_dir = Path(temp_dir)
        self._model: Any = None
        self._model_lock = threading.Lock()

    def _load_model(self) -> Any:
        status = stt_status(self.config)
        if not status.ready:
            raise SttError(status.detail)
        if self._model is not None:
            return self._model
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise SttError(STT_INSTALL_HINT) from exc

        try:
            self._model = WhisperModel(
                str(Path(self.config.model_path).expanduser()),
                device=self.config.device or "cpu",
                compute_type=self.config.compute_type or "int8",
                local_files_only=True,
            )
        except Exception as exc:  # CTranslate2 raises several concrete types.
            raise SttError(f"Could not load the local speech model: {exc}") from exc
        return self._model

    def check_model(self) -> None:
        """Load the selected local weights without recording any audio."""
        with self._model_lock:
            self._load_model()

    def transcribe(self, samples: Any, sample_rate: int) -> str:
        with self._model_lock:
            return self._decode(samples, sample_rate)

    def _decode(self, samples: Any, sample_rate: int) -> str:
        if sample_rate <= 0:
            raise SttError("The microphone returned an invalid sample rate.")
        try:
            import numpy as np
        except ImportError as exc:
            raise SttError(STT_INSTALL_HINT) from exc

        audio = np.asarray(samples)
        if audio.size == 0:
            raise SttError("No audio was recorded.")
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        audio = audio.astype(np.float32, copy=False)

        # Faster-Whisper accepts 16 kHz mono float32 directly. Keep captures
        # in memory and avoid the file decoder's version-specific PyAV API.
        if sample_rate != 16_000:
            length = max(1, round(audio.size * 16_000 / sample_rate))
            positions = np.arange(length) * (sample_rate / 16_000)
            audio = np.interp(positions, np.arange(audio.size), audio).astype(np.float32)
        audio = np.ascontiguousarray(np.clip(audio, -1.0, 1.0))
        try:
            model = self._load_model()
            language = None if self.config.language.casefold() == "auto" else self.config.language
            segments, _info = model.transcribe(
                audio,
                language=language,
                beam_size=max(1, int(self.config.beam_size)),
                vad_filter=True,
                condition_on_previous_text=False,
            )
            text = " ".join(segment.text.strip() for segment in segments).strip()
            if not text:
                raise SttError("No speech was detected in the recording.")
            return text
        except SttError:
            raise
        except Exception as exc:
            raise SttError(f"Local transcription failed: {exc}") from exc


class MicrophoneRecorder:
    """Float32 mono microphone capture with a local frame buffer."""

    def __init__(self, *, sample_rate: int = 16000, max_seconds: int = 180):
        self.sample_rate = int(sample_rate)
        self.max_seconds = int(max_seconds)
        self._lock = threading.Lock()
        self._stream: Any = None
        self._frames: list[Any] = []
        self._frame_count = 0
        self._active = False
        self.microphone = ""
        self.overflow = False

    @property
    def active(self) -> bool:
        return self._active

    def start(self) -> None:
        if self._active:
            return
        try:
            import sounddevice as sd
        except ImportError as exc:
            raise SttError(STT_INSTALL_HINT) from exc

        self._frames = []
        self._frame_count = 0
        self.overflow = False
        self._last_speech = 0
        max_frames = self.sample_rate * self.max_seconds

        def callback(indata: Any, _frames: int, _time: Any, status: Any) -> None:
            del status
            with self._lock:
                if not self._active:
                    return
                if self._frame_count >= max_frames:
                    self.overflow = True
                    return
                self._frames.append(indata.copy())
                self._frame_count += int(indata.shape[0])
                if float((indata * indata).mean()) > 0.00008:
                    self._last_speech = self._frame_count

        self._active = True
        stream = None
        try:
            device = None
            if self.microphone:
                device = next(
                    (
                        i
                        for i, d in enumerate(sd.query_devices())
                        if d["max_input_channels"] and d["name"] == self.microphone
                    ),
                    None,
                )
                if device is None:
                    raise ValueError(
                        "Saved microphone disconnected. Choose another input in Transcription."
                    )
            stream = sd.InputStream(
                device=device,
                samplerate=self.sample_rate,
                channels=1,
                dtype="float32",
                callback=callback,
            )
            stream.start()
        except Exception as exc:
            self._active = False
            if stream is not None:
                try:
                    stream.close()
                except Exception:
                    pass
            raise SttError(
                f"Could not start the microphone: {exc}. Check Windows Settings → Privacy & security → Microphone and Sound → Input."
            ) from exc

        self._stream = stream

    def preview_samples(self):
        import numpy as np

        with self._lock:
            if not self._active or self._frame_count < self.sample_rate or not self._last_speech:
                return None
            frames = []
            count = 0
            for frame in reversed(self._frames):
                frames.append(frame)
                count += len(frame)
                if count > 7 * self.sample_rate:
                    break
        return np.concatenate(frames[::-1], axis=0)

    def speech_boundary(self) -> tuple[bool, bool]:
        """Return (speech ended, silent buffer full) for hands-free capture."""
        with self._lock:
            silent = self._frame_count - self._last_speech
            return (
                bool(
                    self._last_speech
                    and (
                        silent > 0.95 * self.sample_rate
                        or self._frame_count > 24 * self.sample_rate
                    )
                ),
                bool(not self._last_speech and self._frame_count > 12 * self.sample_rate),
            )

    def stop(self) -> tuple[Any, int]:
        with self._lock:
            self._active = False
        stream = self._stream
        self._stream = None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception as exc:
                raise SttError(f"Could not close the microphone: {exc}") from exc

        with self._lock:
            frames = self._frames
            self._frames = []
        if not frames:
            raise SttError("No audio was recorded. Check the microphone and try again.")
        try:
            import numpy as np
        except ImportError as exc:
            raise SttError(STT_INSTALL_HINT) from exc
        return np.concatenate(frames, axis=0), self.sample_rate

    def cancel(self) -> None:
        with self._lock:
            self._active = False
        stream = self._stream
        self._stream = None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
        with self._lock:
            self._frames = []
