# Local model setup

LocalVoice has two independent optional integrations:

1. **Local speech-to-text** using Faster-Whisper / CTranslate2 and a microphone.
2. **Local AI drafting** using an OpenAI-compatible server on loopback.

Both are disabled by default. LocalVoice does not bundle, download, or update models. You choose and manage every model and local server yourself. Nothing in this document is downloaded or executed by the application.

The data folder is normally `%LOCALAPPDATA%\LocalVoice`. Configuration lives in `config.json` there. Most settings can be changed through **Settings**; close the app before hand-editing the JSON.

## Part 1: local speech-to-text

### 1. Install the optional Python packages

From the repository root in PowerShell:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[stt]"
```

This installs `faster-whisper`, `sounddevice`, and `numpy`. On Windows, `sounddevice` includes a PortAudio binary for microphone access. A working microphone and Windows microphone permission are still required.

### 2. Obtain an existing local model folder

LocalVoice expects a **CTranslate2 / Faster-Whisper model directory that already exists on disk**. The folder must contain `model.bin`. A normal converted Whisper model also contains files such as `config.json`, `tokenizer.json`, and a preprocessor configuration.

Choose one of these approaches:

- Obtain a pre-converted Faster-Whisper model from a source you trust, verify its provenance/checksum, and store it outside the LocalVoice data folder.
- Convert a Whisper model yourself with the external CTranslate2 converter. The converter may download the source model from Hugging Face; that download is your action, not LocalVoice's.

Example conversion, for reference only:

```powershell
python -m pip install "ctranslate2>=4" transformers
ct2-transformers-converter `
    --model openai/whisper-small `
    --output_dir C:\models\faster-whisper-small `
    --copy_files tokenizer.json preprocessor_config.json `
    --quantization int8
```

That command belongs to the external CTranslate2 tooling. Review the model's license and the converter's behavior before using it. Do not point LocalVoice at a Git repository, a Hugging Face cache ID, or a half-downloaded folder; it requires a real directory containing `model.bin`.

### 3. Configure LocalVoice

1. Open **Settings → Transcription**.
2. Set **Transcription** to `Faster-Whisper, local model folder`.
3. Select the existing folder with **Browse…**.
4. Set language (`en`, another language code, or `auto`).
5. Keep `cpu` + `int8` unless you have a working GPU setup.
6. Save, then check the status pill in the assistant. It should say `STT ready`.

The model is loaded only when transcription is first needed, and is opened with `local_files_only=True`. If the folder or package is missing, LocalVoice reports the reason and does not attempt a download.

### Device and compute type

| Setting | Use |
|---|---|
| `cpu` + `int8` | Default and most portable |
| `cpu` + `float32` | Slower, more memory; useful for troubleshooting |
| `cuda` + `float16` / `int8_float16` | Requires a compatible NVIDIA GPU, CUDA/cuDNN, and a CTranslate2 build that supports it |
| `auto` | Lets CTranslate2 choose; verify it actually works on your machine |

CPU `int8` is the safest starting point. GPU failures are reported as local model-load errors; they are not retried remotely.

### Recording behavior

- Hold the microphone button, then release to transcribe.
- `Ctrl+Space` toggles recording while the LocalVoice window is focused. This is not a global hotkey.
- Audio is mono float32 at 16 kHz, held in memory and written to a temporary WAV only for local decoding.
- The temporary WAV is deleted after transcription. No recording history is kept.
- A recording is capped at three minutes. If you hit the cap, only the captured portion is transcribed.
- The transcript appears in the command field. It is never executed automatically.

### Speech troubleshooting

| Symptom | Check |
|---|---|
| `STT off` and "disabled" | Select the Faster-Whisper backend in Settings and save |
| "no local model folder is configured" | Choose a directory, not a model file |
| "model.bin is missing" | The folder is not a CTranslate2 model; convert/download a proper model |
| "optional packages are missing" | Reinstall with `pip install -e ".[stt]"` in the same environment used to launch LocalVoice |
| "Could not start the microphone" | Windows microphone permission, selected input device, and whether another app has exclusive access |
| "No speech was detected" | Move closer, check input level, and confirm the correct default microphone |
| CUDA/model-load error | Return to `cpu` + `int8`, or install the exact CUDA/cuDNN versions required by your CTranslate2 version |
| Slow first transcription | Model loading is lazy; the first request also warms the model |

## Part 2: local AI drafting

LocalVoice is a client only. It does **not** ship an inference engine or a language model. You run an OpenAI-compatible chat-completions server on the same machine.

### Endpoint requirements

The endpoint must:

- be an exact `http://` or `https://` URL, including the path;
- use a loopback host: `localhost`, `127.0.0.1`, or `::1`;
- serve an OpenAI-compatible `POST` chat-completions response;
- be reachable without URL credentials or API-key headers.

LocalVoice rejects non-loopback hosts, credentials in the URL, fragments, redirects, and proxy use. It does not call an endpoint at startup. A request is made only when you press **Draft** in the explicit drafting dialog.

The response may contain:

- `choices[0].message.content` (preferred);
- `choices[0].text`;
- a top-level `response` string.

Responses are limited to 4 MiB. Streaming, tool calling, and multimodal input are not implemented.

### Example: Ollama

Install Ollama separately, pull a model you have chosen, and keep the server bound to loopback. For example, if your installation exposes the OpenAI-compatible API on port 11434:

```text
Endpoint: http://127.0.0.1:11434/v1/chat/completions
Model:    llama3.2
```

Use the actual model name reported by your Ollama installation. Pulling the model is an external network action you choose; LocalVoice never performs it.

### Example: llama.cpp server

Start a local `llama-server` with a model you already have, bound to loopback:

```powershell
llama-server -m C:\models\your-model.gguf --host 127.0.0.1 --port 8080
```

Then configure:

```text
Endpoint: http://127.0.0.1:8080/v1/chat/completions
Model:    the model name or alias your server serves
```

Do not bind the server to `0.0.0.0` for LocalVoice. Binding a model server to all interfaces can expose it to your local network and is outside this app's threat model.

### Configure and test

1. Open **Settings → Local AI**.
2. Set the backend to `OpenAI-compatible local server`.
3. Enter the full endpoint and model name.
4. Set a timeout between 5 and 600 seconds.
5. Save. The pill should read `AI ready`.
6. Press **Draft…**, enter a prompt, and press **Draft** in the dialog. Nothing is sent before that press.

The optional system prompt is sent with each request. Keep it short and local. Do not include secrets you would not put in the local server's logs.

### AI troubleshooting

| Symptom | Check |
|---|---|
| `AI off` / "Disabled" | Select the backend and save an endpoint and model |
| "Only loopback endpoints are accepted" | Use `127.0.0.1`, `localhost`, or `::1`; not a LAN IP or DNS name |
| "Credentials are not allowed" | Remove username/password from the URL; LocalVoice has no auth-header setting |
| "Could not reach the local endpoint" | Is the server running, on the right port, and using the full `/v1/chat/completions` path? |
| HTTP 404 | The path is wrong or the server does not implement OpenAI chat completions |
| HTTP 401/403 | The server requires authentication, which this MVP does not support; run a loopback-only unauthenticated instance |
| "returned no text" | Use an OpenAI chat-completions response shape or check the server logs |
| Timeout | Increase the timeout, or use a smaller/faster local model |
| Ready but slow | Local generation can be slow; the timeout applies to the request's connection and read waits |

## Configuration reference

Settings saves `config.json` atomically. Do not edit it while LocalVoice is running. Invalid JSON causes LocalVoice to fall back to defaults with a warning; unknown/invalid values are conservatively normalized.

A partial example of the relevant sections:

```json
{
  "stt": {
    "backend": "faster_whisper",
    "model_path": "C:\\models\\faster-whisper-small",
    "language": "en",
    "device": "cpu",
    "compute_type": "int8",
    "beam_size": 5
  },
  "llm": {
    "backend": "openai_compatible",
    "endpoint": "http://127.0.0.1:11434/v1/chat/completions",
    "model": "llama3.2",
    "timeout_seconds": 60,
    "system_prompt": "You are a concise local drafting assistant."
  },
  "file_search": {
    "roots": ["C:\\Users\\you\\Documents"],
    "max_results": 25,
    "max_depth": 6
  }
}
```

All keys are normally present in the generated file. Backslashes in Windows paths must be escaped in JSON (`\\`).

### App allow-list

The app allow-list is edited only in `config.json`, then reopened in Settings. Each entry needs a safe id, label, executable, optional arguments, and platform list:

```json
{
  "id": "vscode",
  "label": "Visual Studio Code",
  "executable": "C:\\Users\\you\\AppData\\Local\\Programs\\Microsoft VS Code\\Code.exe",
  "args": [],
  "platforms": ["win32"],
  "enabled": true
}
```

Use `"platforms": ["all"]` only for an executable that actually works cross-platform. Executables are resolved via `PATH` or an absolute path; relative paths are rejected. Every launch still asks for confirmation.

### File-search folders

Approved roots are full directory paths. Search never reads file contents, never leaves those roots, and skips hidden entries, symlinks, and common dependency folders such as `.git`, `.venv`, and `node_modules`. Add only folders you are comfortable having LocalVoice enumerate by filename.

## Backups and model storage

The LocalVoice data folder is not a model repository. Keep models elsewhere (for example `C:\models\...`) and configure their paths. Exporting LocalVoice data as JSON does **not** copy model files. Clearing LocalVoice data does **not** delete models outside its data folder.

For backups, close LocalVoice, then copy the data folder. The SQLite database uses WAL mode, so copying only the main `.sqlite3` file while the app is running can produce an inconsistent snapshot.

## What LocalVoice will not do

- Discover or download models automatically.
- Send a model ID to a remote service.
- Add an API key or cloud provider for you.
- Start a local server or microphone capture on its own.
- Upload audio, prompts, notes, screenshots, or local paths.
- Treat a transcript as an approved command without review.
