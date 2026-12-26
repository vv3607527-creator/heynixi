# LocalVoice

LocalVoice is an original, local-first desktop assistant MVP for Windows. It combines a floating PySide6 window, explicit push-to-talk, local notes/to-dos/reminders, deterministic commands, optional local speech-to-text, optional local AI drafting, explicit screen capture, and a teleprompter.

It is deliberately not a cloud assistant, an always-listening wake-word app, or an arbitrary automation tool. Notes, tasks, settings, screenshots, and generated files stay local by default in a per-user data folder. There is no telemetry, analytics, crash upload, updater, or default remote API.

This is an original implementation based only on public high-level product ideas. It does not include third-party application code, branding, assets, models, or installer payloads.

> **Build validation status:** the application and its automated test suite were run and passed on **Windows** (Python 3.14, PySide6 6.12). The PyInstaller packaging step and a clean-machine install are still to be validated end to end; see [Windows build and remaining checks](#windows-build-and-remaining-checks).

## Feature status

| Feature | Status | Notes |
|---|---|---|
| Floating assistant window | Implemented | Frameless, draggable, resizable, optional always-on-top |
| Light and dark themes | Implemented | Header toggle and Settings; choice persists locally |
| Push-to-talk | Implemented, conditional | Hold the microphone button; `Ctrl+Space` toggles while the window is focused |
| Global voice hotkeys | Implemented | Right Ctrl = command voice, Right Alt = dictation, F9 = history — work in **any** app via a low-level keyboard hook; plain `Control` keys never trigger it |
| Voice dictation into other apps | Implemented | Transcript is pasted into the app you have focused (clipboard + Ctrl+V), optional auto-Enter |
| Task auto-execution from voice | Implemented | "open WhatsApp and say hi", "open Chrome and search for news" run as multi-step plans with per-step progress |
| Working overlay (the pill) | Implemented | Animated states: listening / transcribing / working / done / stopped where it stopped, with Stop and Retry; message cards from WhatsApp, Slack, Teams with Reply / Show / Dismiss; never steals focus |
| History window (F9) | Implemented | Every command, dictation, task step and message with timestamps, plus a chat input that runs new tasks |
| Unread message awareness | Implemented | Polls window titles of watched messaging apps for `(N)` unread markers and shows card(s) in the pill; the card also shows the **underlying message** (chat/channel, sender and text) read from the local Windows toast-notification database |
| Local speech-to-text | Optional | Faster-Whisper adapter; requires an existing model folder and optional packages |
| Local AI drafting | Optional | Loopback-only OpenAI-compatible endpoint and model must be configured |
| Notes, to-dos, reminders | Implemented | SQLite under `%LOCALAPPDATA%\LocalVoice` |
| Deterministic commands | Implemented | Timers, notes, to-dos, reminders, file search, allow-listed apps, drafts, task plans |
| Allow-listed app launching | Implemented | Typed commands still confirm once; voice task plans run directly; `shell=False`; no arbitrary commands |
| Filename search | Implemented | Read-only, bounded, only in user-approved folders |
| Screen capture | Implemented | Explicit confirmation every time; primary screen only |
| Teleprompter | Implemented | Displays only local note text; scrolling starts manually |
| Export / clear local data | Implemented | JSON export, selective clear, optional settings reset |
| Installer / auto-update | Not included | A one-folder PyInstaller ZIP is the intended MVP artifact |
| Wake word / background listening | Not included | Voice capture always needs an explicit key press or mic button |
| OS-level notifications | Not included | Timers and reminders beep and show an in-app toast while running |
| Model auto-download / telemetry | Not included | Models are never fetched by LocalVoice; no telemetry exists |

## Requirements

- Windows 10 or 11 x64 is the intended target for the packaged app.
- Python 3.10+ for source installs. The test environment used Python 3.12.
- A microphone only if local transcription is configured.
- A separately obtained local Faster-Whisper model if transcription is desired.
- A separately running local OpenAI-compatible server if AI drafting is desired.

Linux and macOS can run the Python application for development and tests, but the definite product target is Windows. The default app allow-list is Windows-only, so app launching is unavailable on other platforms unless configured.

## Quick start from source (Windows PowerShell)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m localvoice
```

If `py` is unavailable, substitute `python`. The equivalent console entry point is `localvoice` after activating the environment.

For Linux development:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
.venv/bin/python -m localvoice
```

Optional local speech dependencies:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[stt]"
```

Installing packages uses the network when you run `pip`; the application itself does not download dependencies or models at runtime.

## First run and data location

LocalVoice creates its data folder on first launch:

```text
%LOCALAPPDATA%\LocalVoice\
    config.json
    localvoice.sqlite3        (+ SQLite -wal / -shm files)
    screenshots\
    exports\
    tmp\
```

Set `LOCALVOICE_DATA_DIR` to an absolute path before launch to use a different location, for example for portable testing.

Safe defaults on first run:

- Transcription is **disabled**; no model is bundled or downloaded.
- AI drafting is **disabled**; no endpoint or model is configured.
- File search has **no approved folders**.
- The app allow-list contains Notepad, Calculator, File Explorer, and Paint on Windows.
- The theme is light, and the assistant is always on top.

All settings are editable in Settings, except the app allow-list entries themselves, which are edited in `config.json` and then shown in Settings. The app validates configuration values and falls back conservatively if the file is corrupt.

## Voice input

LocalVoice never listens in the background and has no wake word.

1. Install the optional speech packages (`pip install -e ".[stt]"`).
2. Obtain or convert a Faster-Whisper / CTranslate2 model and store it in an existing local folder that contains `model.bin`.
3. Open **Settings → Transcription**, select **Faster-Whisper, local model folder**, choose the folder, and save.
4. Check the `STT ready` status in the assistant. If something is missing, the UI explains what.
5. Hold the microphone button to record; release to transcribe. `Ctrl+Space` toggles recording only while the LocalVoice window is focused.

The model is opened with `local_files_only=True`. Audio is kept in memory for the local transcription and a short-lived temporary WAV is deleted after processing. Recordings are not retained as history. A single recording is capped at three minutes.

Voice transcripts become **task plans that actually run** (see [Voice shortcuts & tasks](#voice-shortcuts--tasks)): "open WhatsApp and say hi" opens WhatsApp and types the text; "open Chrome and search for weather" opens Chrome with the search. If you prefer to review every transcript before it runs, turn **Auto-run voice tasks** off in Settings → Voice & hotkeys; drafts land in the command field for review.

Detailed model setup and troubleshooting are in [docs/MODEL_SETUP.md](docs/MODEL_SETUP.md).

## Voice shortcuts & tasks

These global shortcuts work while **any** application has focus (a low-level
keyboard hook is installed only in an interactive Windows desktop session;
plain `Control` keys never trigger it):

| Key | What it does |
|---|---|
| **Right Ctrl** | Toggle **voice command** capture. The transcript is parsed into a multi-step task plan that executes immediately, with a live animated pill showing step progress. |
| **Right Alt** | Toggle **dictation** capture. The transcript is typed into the app you already have focused (clipboard paste + Ctrl+V; optional Enter with auto-send). |
| **Right Alt + F9** | Same dictation trigger — F9 is suppressed while Right Alt is held, so the combo never double-fires and never opens history. |
| **F9** | Toggle the **history** window: every command, dictation, task step, and message with timestamps, plus a chat input that runs new tasks. |
| `Ctrl+Space` | In-app push-to-talk toggle (window focused). |

Task phrases the parser understands (apps must be in the allow-list):

- `open WhatsApp` → launch WhatsApp.
- `open chrome and search for weather in vijayawada` → launch Chrome with `weather in vijayawada` pre-filled in its search URL.
- `open whatsapp and say Good evening!` → launch WhatsApp, focus it, type `Good evening!` (Enter sent only if auto-send is enabled).
- Multi-step phrases chain on `and` / `and then` / `then` / commas.
- `type hello in slack` / `switch to vscode` work without an explicit launch step.
- Unknown apps, non-https search templates, and scheme-injection in search queries or dictated text are refused — a task can only ever touch allow-listed apps.

Every step's success or failure is logged to the history; the pill shows
**exactly which step stopped** and offers **Stop** and **Retry** buttons.

### The overlay pill

The floating pill mirrors what Nixi is doing without stealing focus:

- **Listening** (red pulse) and **transcribing** (amber) while you speak.
- **Working** — the full step list with animated progress and a Stop button.
- **Stopped** — the failing step and reason, with a Retry button.
- **Message cards** — when WhatsApp, Slack, or Teams (or any custom watched app) has `(N)` unread messages in its window title, a card appears in the pill with **Reply…** (focus the app and start dictation), **Show** (bring it forward), and **Dismiss**. The card shows the underlying message so replying stays contextual: the chat/channel name, the sender, and the text come from the newest toast notification belonged to that app (read from `%LOCALAPPDATA%\Microsoft\Windows\Notifications\wpndatabase.db`, which Windows itself maintains). The database is **copied to a temporary directory and read there** — it is never opened in place — and when no toast matches, the card falls back to the window-title snippet. Read-only, local-only, nothing leaves the machine.

The pill's corner is configurable in Settings, and hotkeys/dictation/overlay/messaging can each be disabled there.

## Local AI drafting

AI drafting is disabled until both an endpoint and a model name are configured in **Settings → Local AI**.

- Only loopback endpoints are accepted: `localhost`, `127.0.0.1`, or `::1`.
- The endpoint must be an `http://` or `https://` OpenAI-compatible chat-completions URL.
- LocalVoice does not follow redirects, disables proxy handlers, and rejects credentials in the URL.
- Nothing is contacted at startup. A prompt is sent only after you press **Draft** in the draft dialog.
- There is no streaming, no tool calling, and no remote fallback. The response size is capped.
- The local server is separate software. Its authentication, logging, and model behavior are outside LocalVoice's control.

A typical local endpoint is `http://127.0.0.1:11434/v1/chat/completions` for an Ollama OpenAI-compatible API, or the equivalent URL for llama.cpp's server. Use the model name your server actually serves. See [docs/MODEL_SETUP.md](docs/MODEL_SETUP.md).

## Commands

Type a command and press **Run** (or Enter), or dictate a transcript and review it first. A command that is not recognized is rejected; arbitrary shell commands are never executed.

| Command | Behavior |
|---|---|
| `help` | Show the supported command list |
| `timer 5 minutes` | Beep and show an in-app toast when the timer ends; runs while the app is open |
| `timer 1h 30m` | Timer with hours/minutes/seconds, up to 24 hours |
| `note: text` / `note text` | Save a note in the local database |
| `todo: text` / `task text` | Add a to-do |
| `remind me to stretch in 10 minutes` | Save a reminder; alerts while LocalVoice is running |
| `remind me to call Sam at 2026-10-24 09:00` | Reminder at a future local date/time |
| `find file invoice` | Search filenames in approved folders |
| `search files for report` | Same filename search with another phrasing |
| `open notepad` | Ask for confirmation, then launch an allow-listed app |
| `draft a short status update` | Open the local draft dialog with the prompt prefilled |
| `screenshot` | Ask for confirmation, then capture the primary screen once |
| `teleprompter` | Show the selected/written note in the teleprompter window |

Additional behavior:

- Timers and reminder due checks use local time but reminder due times are stored in UTC.
- Timers are in memory and are lost if LocalVoice exits.
- Reminders persist in SQLite, but they only alert while the app is running.
- Reminders that came due while the app was closed are shown after the next reminder check.
- App names are matched against the explicit allow-list by id or label; unknown apps are refused.
- App launching uses an argument list with `shell=False`. Relative executables are resolved through `PATH`, never through the current directory.
- Screen capture is limited to the primary screen, saved as PNG under `screenshots\`, and confirmed each time.
- The teleprompter reads only the note text you selected or typed; it does not read the screen.

## Privacy

LocalVoice is local by default:

- No telemetry, analytics, crash reports, update checks, or default remote APIs.
- No audio, screenshots, notes, to-dos, reminders, or settings are uploaded.
- The only outbound HTTP request LocalVoice constructs is the explicit local drafting request to a configured loopback endpoint.
- File search is read-only, filename-only, bounded, and confined to approved folders. Hidden entries, symlinks, and common dependency folders are skipped.
- Exported JSON contains notes, to-dos, reminders, and settings (including configured paths and endpoint/model names). It contains no audio or screenshots and no secret/auth fields.
- Clear removes database rows, screenshots, exports, and temporary files. It does not delete models stored outside the data folder, and it does not provide cryptographic erasure guarantees.

See [PRIVACY.md](PRIVACY.md) for the full data inventory and threat-model notes.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

The suite covers storage CRUD and export/clear, command parsing and safety, file search bounds, allow-listed actions, loopback LLM validation, configuration validation, the STT adapter's honest disabled/error states, and headless UI construction.

Current local result: **150 passed** on Windows with Python 3.14 and PySide6 6.12.0. UI tests use Qt's `offscreen` platform, and the global hotkey hook is force-disabled under pytest (`tests/conftest.py`), so the suite is deterministic and never grabs real keyboard hooks.

## Windows build and remaining checks

The build workflow is:

```powershell
# Normal build; runs tests and creates a one-folder ZIP
.\build\windows\build.ps1

# Include the optional local speech stack in the bundle
.\build\windows\build.ps1 -WithStt -Clean
```

The script creates/reuses `.venv`, installs `.[dev,build]` (plus `stt` when requested), runs pytest, and invokes PyInstaller with [build/windows/localvoice.spec](build/windows/localvoice.spec). Outputs:

```text
build\windows\dist\LocalVoice\LocalVoice.exe
build\windows\dist\LocalVoice-windows-x64.zip
```

The build script also places `README.md`, `PRIVACY.md`, `LICENSE`, and `docs\MODEL_SETUP.md` beside the executable so the distributed folder carries its user documentation and license notice.

Useful switches: `-SkipTests`, `-Clean`, and `-PythonExe <path-to-python>`. The GitHub Actions workflow at [.github/workflows/windows-build.yml](.github/workflows/windows-build.yml) runs the same build on `windows-latest` and uploads the unsigned ZIP.

The optional STT data is collected only when `faster_whisper` is installed in the build environment. Models are never included. If a local model is installed outside the application folder, it remains a user-managed dependency.

To sign a build, sign the executable (and any files your release policy requires) with your own code-signing certificate, then recreate the ZIP so the signed binary is what ships. For example:

```powershell
signtool sign /fd SHA256 /td SHA256 /tr <timestamp-server-url> /a .\build\windows\dist\LocalVoice\LocalVoice.exe
Compress-Archive -Path .\build\windows\dist\LocalVoice -DestinationPath .\build\windows\dist\LocalVoice-windows-x64.zip -Force
```

### Not validated on this Linux machine

The following Windows-specific work was **not** performed here and must be checked on real Windows hardware before calling the build production-ready:

- Build the spec with PyInstaller on Windows and launch the resulting executable.
- Verify the embedded icon, version resource, and windowed (no-console) behavior.
- Test microphone permissions, device selection, local model loading, and transcription end to end.
- Verify the optional STT bundle includes all runtime binaries/data when `-WithStt` is used.
- Test app allow-list resolution, confirmation dialogs, and launching of Notepad, Calculator, Explorer, and Paint.
- Test screen capture on the primary display, including high-DPI and multi-monitor setups.
- Verify toast placement, timer/reminder behavior, and interaction with the Windows taskbar.
- Check both themes, fonts, focus behavior, and `Ctrl+Space` while the window is focused.
- Confirm the SQLite/config/screenshot paths under `%LOCALAPPDATA%` and first-run creation.
- Test a clean machine without Python installed, and check Windows Defender/SmartScreen behavior for an unsigned build.
- Sign the executable and verify signature and timestamp handling.
- Run the packaged app as a standard user and confirm no elevation or hidden remote traffic occurs.

The Linux test run verifies Python logic and headless Qt construction, not Windows packaging or OS integration.

## Project layout

```text
src/localvoice/
    app.py              application bootstrap and resource paths
    config.py           validated local configuration dataclasses
    storage.py          SQLite notes, to-dos, reminders, events (history)
    commands.py         deterministic parser and AssistantCore
    actions.py          allow-listed app launching after confirmation
    tasks.py            pure task-plan parser ("open X and say/search …")
    task_runner.py      threaded plan executor with per-step signals
    hotkeys.py          global Right Ctrl / Right Alt / F9 hook + router
    input_bridge.py     clipboard+paste text delivery into focused apps
    messaging.py        unread-count window-title scanner for the pill
    file_search.py      bounded read-only filename search
    llm.py              loopback-only local drafting client
    stt.py              local Faster-Whisper adapter and mic recorder
    paths.py            per-user data locations
    ui/                 floating window, overlay pill, history window,
                        dialogs, panels, theme, widgets
    assets/             original app icon
tests/                  pytest suite (150 tests incl. tasks/hotkeys/
                        messaging/runner/bridge/UI integration)
build/windows/          PyInstaller spec, build script, version resource
docs/MODEL_SETUP.md     speech and local AI configuration
```

## Extending the MVP

- Add deterministic intents in `commands.py` and keep the parser testable without Qt.
- Return a `Proposal` for any system-level action so the UI requires explicit confirmation.
- Keep adapters local-first. Do not add a remote default endpoint or automatic model download.
- Add tests for parsing, storage boundaries, and safety checks before wiring new UI.
- If adding a model downloader, make it a separate, explicit user action with source, checksum, and disk-space information; do not make it automatic.

## Known limitations

- No installer, auto-update, wake word, or background listening; voice capture always requires an explicit key press or mic button, and the global hook exists only while an interactive desktop is attached.
- Dictation works by pasting into the app you focused yourself; Nixi never enumerates or harvests other applications' message content beyond short window titles (visible in the taskbar) of watched apps.
- Timers are not persisted across restarts. Reminders only alert while the app is running.
- No database encryption. Data is protected by the operating system's user account permissions, not at rest by LocalVoice.
- No arbitrary app launching or shell commands; typed `open` commands still require confirmation, and voice task plans are limited to the allow-list.
- File search matches filenames, not file contents.
- Screen capture is primary-screen only.
- The packaged app is a one-folder build and is unsigned unless you sign it.

## License

LocalVoice's own source is MIT. See [LICENSE](LICENSE).

Third-party components keep their own licenses. The packaged app uses PySide6 (LGPLv3/GPLv3/commercial, depending on use). Optional speech and model components such as faster-whisper, CTranslate2, sounddevice, numpy, and any user-supplied models are separate works with their own terms. LocalVoice does not distribute models. If you redistribute a bundle, review the upstream licenses and include the notices they require. The repository was not built on Windows here, so a formal third-party notice bundle for a release has not been assembled or audited.
