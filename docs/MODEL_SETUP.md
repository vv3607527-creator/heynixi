# Local model setup

Speech recognition and AI are independent options.

1. **Local speech-to-text** using Faster-Whisper / CTranslate2 and a microphone.
2. **Local AI** for writing, agent plans and screen questions using local model files or a compatible server on this computer.

Both are disabled by default. No models are bundled or downloaded when you start LocalVoice.

## Setup in the Windows app

### Use existing models

1. Open **Settings → Setup** and press **Rescan** if necessary. LocalVoice checks local folders. Scanning neither starts a model nor contacts a registry.
2. Select **Speech**, **Writing and agent** and **Screen questions**. A working combination is Whisper Small, Qwen 2.5 3B and Gemma 3 4B. The screen selector lists only models that include a separate vision projector.
3. Press **Test models** to load Whisper, ask the writing model for a short answer and ask the vision model about a generated blue square. This test leaves the microphone and screen alone. It does not change saved settings or perform any actions from the reply.
4. Choose **Use selected models**, then **Save settings**. For multilingual dictation, select a multilingual Whisper model and enter `auto` under **Transcription**. For English-only models use `en`.
5. To turn off writing and vision, choose **Disabled** under **Local AI** and save. Speech has a separate switch under **Transcription**.

The speech selector checks the Hugging Face cache (`HF_HUB_CACHE` or the hub under `HF_HOME`) and the LocalVoice models folder. For a folder elsewhere, browse under **Transcription**. Incomplete folders without `tokenizer.json` are rejected to prevent a tokenizer fetch.

On Windows the AI selectors read existing GGUF files under `OLLAMA_MODELS` or `%USERPROFILE%\.ollama\models`. The app checks manifest entries, file sizes and GGUF signatures. Keep the files and their manifests together. A local llama.cpp engine is also required. LocalVoice detects Jan’s versioned Windows x64 backends, or `llama-server.exe` in the llama.cpp folders under Program Files or LocalAppData. The engine must support offline mode and the selected model architecture. The installed-model option works with Ollama closed.

### Optional downloads

Open **Optional downloads** only if you want new files. GPU support depends on your hardware and installed drivers.

1. For speech select a multilingual model and **Download Whisper**. Setup gets the selected revision from Systran’s Faster-Whisper repositories on Hugging Face. It checks disk space and verifies the model weights against the repository’s SHA-256 checksum. A partial file can resume when you select Download again. The models folder lives under the LocalVoice data folder.
2. For writing and job planning, start [Ollama](https://ollama.com/download/windows) on this computer. Choose the model and press **Download AI**. Vision uses Gemma 3 4B and supports image questions. Ollama handles model storage and downloads through its local pull API. You can also use an existing compatible server under **Local AI**.
3. **Save settings** activates the selected models. Cancel leaves the settings unchanged. Files already downloaded remain on disk. Large models may take time to load. The first request can be slow on CPU.

To set up your own folders and server manually, follow the steps below.

The data folder is normally `%LOCALAPPDATA%\LocalVoice`. Configuration lives in `config.json` there. Most settings can be changed through **Settings**; close the app before hand-editing the JSON.

## Part 1: local speech-to-text

### 1. Install the optional Python packages

From the repository root in PowerShell:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[stt]"
```

This installs `faster-whisper`, `sounddevice`, and `numpy`. On Windows, `sounddevice` includes a PortAudio binary for microphone access. A working microphone and Windows microphone permission are still required.

### 2. Obtain an existing local model folder

LocalVoice expects a **CTranslate2 / Faster-Whisper model directory that already exists on disk**. Choose a complete folder with `model.bin`, `tokenizer.json`, `config.json` and the associated vocabulary.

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
- Audio is passed to the model in memory as mono float32 at 16 kHz. No recording files are created.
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

LocalVoice ships without a language model or llama.cpp engine. With **Installed models** selected, each request starts an existing local engine in offline mode with a temporary loopback address and a fresh API key. LocalVoice stops the engine when the request finishes. The following instructions cover your own separately running server.

### Endpoint requirements

The endpoint must:

- be an exact `http://` or `https://` URL, including the path;
- use a loopback host: `localhost`, `127.0.0.1`, or `::1`;
- serve an OpenAI-compatible `POST` chat-completions response;
- be reachable without URL credentials or API-key headers.

LocalVoice rejects non-loopback hosts, credentials in the URL, fragments, redirects, and proxy use. It does not call an endpoint at startup. Local AI requests come from Write, selected screen explanations, agent planning and drafting, and opt-in Polished dictation.

The response may contain:

- `choices[0].message.content` (preferred);
- `choices[0].text`;
- a top-level `response` string.

Responses are limited to 4 MiB. Explain this sends a selected image and a question to a compatible vision model. Streaming and direct model tool calls are disabled.

### Example: Ollama

Install Ollama separately, pull a model you have chosen, and keep the server bound to loopback. For example, if your installation exposes the OpenAI-compatible API on port 11434:

```text
Endpoint: http://127.0.0.1:11434/v1/chat/completions
Model:    llama3.2
```

Use the actual model name reported by your Ollama installation. Setup requests an Ollama pull only when you explicitly choose **Download AI**.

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
| `AI off` / "Disabled" | Use Setup to select installed models, or save an endpoint and model under Local AI |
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
