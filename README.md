# LocalVoice

LocalVoice is an independent Windows voice assistant built in PySide6. The notch follows the public [Nixi demos](https://heynixi.app/) and [Windows release notes](https://heynixi.app/updates). Existing LocalVoice settings, app lists, local models and data paths still work.

![Expanded desktop notch](docs/previews/notch.png)

[Compact](docs/previews/compact.png) · [Timer](docs/previews/timer.png) · [List](docs/previews/shopping.png) · [Widgets](docs/previews/widgets.png) · [Settings](docs/previews/settings.png) · [Light workspace](docs/previews/workspace.png) · [Dark workspace](docs/previews/workspace-dark.png)

[Menu](docs/previews/menu.png) · [Glass](docs/previews/glass.png) · [Agent](docs/previews/agent.png) · [Hologram](docs/previews/hologram.png) · [Setup](docs/previews/setup.png) · [Look](docs/previews/look.png) · [Music](docs/previews/music.png) · [Controls](docs/previews/controls.png)

## Start here

Launch `LocalVoice.exe` from its folder or follow the source instructions below. Hover over the eyes at the top of the screen to open the notch. Drag the header to move it. Click the grid button for Menu. Choose **Dock** to return to the top, **Workspace** for the larger window, or **Quit** to exit. The down arrow in the workspace tucks it away. Closing the workspace exits the app.

- **Settings → Setup → On this PC** lists local speech and AI models. Choose a model for each job, press **Test models**, then **Use selected models** and **Save settings**. Tests use a generated blue square and a short prompt. No microphone, screen capture or downloads are needed.
- The pointer starts Command, the microphone starts Dictate, and the pen opens Write. Hold Right Ctrl or Right Alt for voice input. A quick tap starts capture until the next tap. F9 opens a typing box. Click its clock for history.
- Settings → Appearance has the assistant name, eye color, four shortcuts, position and window theme. Settings → Widgets sets the order and relative width of world clocks, water and to-do widgets.
- Menu → Timers runs countdowns, a stopwatch, a 25-minute focus session followed by a five-minute break, or a one-hour keep-awake session. Press the arrow to switch active timers. The water reminder repeats hourly when enabled for this session.
- The shelf holds up to four local file references or text items in memory. Drop a file or text, click Add file, or use Paste on an empty shelf. Click an item to copy it. Clear releases the references without deleting your files.
- Music uses the active Windows media session. Track details and seeking depend on the player. Controls offers volume buttons and shortcuts to Windows settings. Apps shows up to eight enabled launch entries.
- In Notes, open the teleprompter to scroll a script or move through it with the slider and line buttons.
- Explain this prompts for permission to select part of the primary screen. Draw a closed loop around an object or drag a rectangle, then review the question. Press Explain to send the selection to your configured local vision model. Escape cancels selection. Choose a writing model and a vision model in Setup or connect a compatible local server.
- **Menu → Look** changes the notch shape, opacity, surface and song bar. Glass asks Windows to blur the background. A translucent surface works on desktops without blur. Appearance includes custom eye colors. The black notch with white eyes is the default.
- **Menu → Hologram** surrounds a 3D viewer with previews of up to eight visible Windows applications. Click a preview to switch to that window. Drag the model to rotate it, scroll to zoom and right-drag or use arrow keys to orbit windows. Press Esc to exit. Open a local OBJ or STL under 12 MB with up to 25,000 faces. Large meshes use a sampled preview. Materials and textures are ignored.
- **Menu → Music → Lyrics** opens your own timed UTF-8 LRC file for the active Windows player. The down button switches between a full card and a strip. Drag the panel to move it. Word timing uses enhanced LRC tags, with a gradual line fill when tags are absent. A track change closes the lyrics. Timing and seeking depend on media session data from your player. No lyric or music service is queried.
- **Send a file** asks before pasting a selected attachment into the focused Windows app. Confirm the destination. You send it from there. If focus changes, the file is available on the shelf. With a picture on the shelf, say “make it smaller” or “convert it to PNG” to save a copy. Look offers optional clipboard history. This may include sensitive text.
- **Sites** lets you define names for HTTPS bookmarks. **Widgets** accepts a weather city. Select Weather in a widget slot. When opened, the widget queries [Open-Meteo](https://open-meteo.com/), with a 15-minute cache. Controls includes brightness for compatible built-in displays and Windows settings shortcuts. System indicators are optional.
- **Voice & hotkeys** includes live push-to-talk previews, quieter media while talking, and optional replies using a Windows voice or your own short `done.wav` and `error.wav` files in the data folder. Long previews show recent speech. The final transcript uses the full utterance. **Transcription → Find inputs** lists microphone choices.
- Choose a multilingual speech model and language under Transcription. Quick commands cover common timers, lists, volume, notes, apps and menu actions in Hindi, Tamil, Bengali, Urdu, Persian, Indonesian, Russian, Telugu, French, German, Spanish, Italian and Portuguese. Examples include “पाँच मिनट का टाइमर लगाओ”, “открой калькулятор”, “tampilkan menu” and “నా జాబితా చూపించు”. Recognition depends on your model. English has the widest command coverage.
- “Play … on Spotify” opens a confirmed Spotify search. Select the result in Spotify. “Click the search box” looks for an accessible Windows search field, then falls back to Ctrl+F. “Scroll all the way down” uses Ctrl+End. Closing an enabled app requires confirmation and asks Windows to close one matching window normally.
- The optional [Claude Code permission hook](#optional-claude-code-hook) is separate from voice commands.

### Run a job

Choose **Menu → Agent**, or use F9 and type `agent: note: Friday review then add coffee to my list then timer 10 minutes`. In the agent, write one command per line and press **Preview steps**. To turn a description into steps, configure a local model under Setup or Local AI and choose **Plan with AI**. Review the proposed actions before **Run plan**. Stop cancels pending steps and keeps completed work. Closing a request can discard the result while your local model finishes generating it.

The agent accepts up to eight steps drawn from notes, to-dos, reminders, timers, enabled applications, web searches, approved-folder file searches and drafting. Drafts stay in the app. Open the workspace to read them. Web searches open Google in your browser. It cannot execute arbitrary scripts, control arbitrary sites, or send messages on its own.

### Optional Claude Code hook

The Windows folder includes `Review-Claude.ps1`. To use this optional integration, configure a Claude Code **PermissionRequest** command hook with a timeout above 100 seconds. Point it at PowerShell with `-NoProfile -File "C:\\path\\to\\LocalVoice\\Review-Claude.ps1"`, substituting the installed path. Keep the script beside the executable. It reads a single local request from standard input. The review panel shows the tool name, working directory and input. **Allow once** or **Deny** returns your choice to Claude Code. Escape, dismissal, timeout, oversized input or malformed input leaves the normal permission flow in place. No hook is registered by the app.

## Requirements

- Windows 10 or 11 x64 is the intended target for the packaged app.
- Python 3.10+ for source installs. The Windows build was tested with Python 3.14.
- A microphone only if local transcription is configured.
- A separately obtained local Faster-Whisper model if transcription is desired.
- For AI, an existing Windows llama.cpp engine and local Ollama GGUF files, or an OpenAI-compatible server on this PC.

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

Installing packages uses the network. In the Windows app, model downloads occur only when you choose Download in Setup.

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

- Transcription is **disabled**. Choose an existing model or download one from Setup.
- AI drafting is **disabled** on a new profile.
- File search has **no approved folders**.
- The app allow-list contains Notepad, Calculator, File Explorer, and Paint on Windows.
- The theme is light, and the assistant is always on top.

Allowed apps lets you add Windows executables, enable entries and drag to reorder. For advanced launch arguments, edit `config.json`. The app validates configuration values and falls back conservatively if the file is corrupt.

## Voice input

The microphone starts off. For a hands-free session use **Menu → Voice → Wake word** or **Keep listening**. Double-tapping Right Ctrl also offers continuous commands. Both modes require confirmation each session. Wake mode accepts your chosen name with or without “Hey”. For seven seconds after a command, it accepts follow-ups without the name. Other voices can trigger commands. Press Stop or Right Ctrl to end the session.

1. The Windows speech build already includes the speech packages. For a source install, run `pip install -e ".[stt]"`.
2. Use **Settings → Setup** to select an existing local Whisper model. Choose **Use selected models** and save settings. A complete Faster-Whisper / CTranslate2 folder includes `model.bin` and `tokenizer.json`.
3. For a manually installed model, open **Settings → Transcription**, select **Faster-Whisper, local model folder**, choose the folder, and save.
4. Check the `STT ready` status in the assistant. If something is missing, the UI explains what.
5. Hold Right Ctrl to give a command or Right Alt to dictate, then release to transcribe. `Ctrl+Space` toggles recording when the workspace has focus.

The model is opened with `local_files_only=True`. Transcription runs in memory. The app does not save audio files. A single recording is capped at three minutes.

Voice transcripts become **task plans that actually run** (see [Voice shortcuts & tasks](#voice-shortcuts--tasks)): "open WhatsApp and say hi" opens WhatsApp and types the text; "open Chrome and search for weather" opens Chrome with the search. If you prefer to review every transcript before it runs, turn **Auto-run voice tasks** off in Settings → Voice & hotkeys; drafts land in the command field for review.

Detailed model setup and troubleshooting are in [docs/MODEL_SETUP.md](docs/MODEL_SETUP.md).

## Voice shortcuts & tasks

These global shortcuts work while **any** application has focus (a low-level
keyboard hook is installed only in an interactive Windows desktop session;
plain `Control` keys never trigger it):

| Key | What it does |
|---|---|
| **Right Ctrl** | Hold to give a **voice command** or tap to start and tap again to finish. Double-tap for the hands-free prompt. The notch shows task progress. |
| **Right Alt** | Hold for **dictation** or tap to toggle. The transcript is pasted into the focused app. Auto-send can also press Enter. |
| **Right Alt + F9** | Same dictation trigger — F9 is suppressed while Right Alt is held, so the combo never double-fires and never opens history. |
| **F9** | Toggle the command box. Open the clock to review or clear history. |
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

### The notch

The floating pill mirrors what Nixi is doing without stealing focus:

- **Listening** shows a waveform and **transcribing** shows animated dots.
- **Working** shows the current step, animated progress and a Stop button.
- **Stopped** — the failing step and reason, with a Retry button.
- **Message cards** — when WhatsApp, Slack, or Teams (or any custom watched app) has `(N)` unread messages in its window title, a card appears in the pill with **Reply…** (focus the app and start dictation), **Show** (bring it forward), and **Dismiss**. The card shows the underlying message so replying stays contextual: the chat/channel name, the sender, and the text come from the newest toast notification belonged to that app (read from `%LOCALAPPDATA%\Microsoft\Windows\Notifications\wpndatabase.db`, which Windows itself maintains). The database is **copied to a temporary directory and read there** — it is never opened in place — and when no toast matches, the card falls back to the window-title snippet. Read-only, local-only, nothing leaves the machine.

The notch's position is configurable in Settings, and hotkeys/dictation/overlay/messaging can each be disabled there.

## Local AI drafting

**Settings → Setup** can reuse the Faster-Whisper cache and existing Ollama models. For example, select Whisper Small for transcription, Qwen 2.5 3B for writing and reviewed plans, and Gemma 3 4B for screen questions. On Windows, LocalVoice can start Jan’s installed llama.cpp engine on demand. Keep the engine and the model files in place. The app reads the existing files without copying them. You can switch AI off under **Settings → Local AI**.

Alternatively, configure your own local server in **Settings → Local AI**.

- The server must run on `localhost`, `127.0.0.1` or `::1`.
- The endpoint must be an `http://` or `https://` OpenAI-compatible chat-completions URL.
- LocalVoice does not follow redirects, disables proxy handlers, and rejects credentials in the URL.
- Nothing is contacted at startup. Write sends your prompt after you press **Draft**. Explain this sends the selected region after confirmation. Polished dictation uses the same local model to correct transcripts. Raw and Clean work without it.
- There is no streaming, no tool calling, and no remote fallback. The response size is capped.
- The local server is separate software. Its authentication, logging, and model behavior are outside LocalVoice's control.

A typical local endpoint is `http://127.0.0.1:11434/v1/chat/completions` for an Ollama OpenAI-compatible API, or the equivalent URL for llama.cpp's server. Use the model name your server actually serves. See [docs/MODEL_SETUP.md](docs/MODEL_SETUP.md).

## Commands

Type a command and press **Run** (or Enter), or dictate a transcript and review it first. A command that is not recognized is rejected; arbitrary shell commands are never executed.

| Command | Behavior |
|---|---|
| `help` | Show the supported command list |
| `show menu` / `show widgets` / `show my list` | Open a notch view |
| `start a stopwatch` / `start a focus timer` | Count up or begin focused work |
| `set volume to 30` / `volume up` | Adjust Windows volume |
| `add milk to my list` | Add a to-do |
| `search the web for sunrise` | Confirm before opening your browser |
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
- Local AI uses a temporary offline engine or a configured loopback endpoint. Web actions use your browser and send queries to the selected site after confirmation.
- File search is read-only, filename-only, bounded, and confined to approved folders. Hidden entries, symlinks, and common dependency folders are skipped.
- Exported JSON contains notes, to-dos, reminders, and settings (including configured paths and endpoint/model names). It contains no audio or screenshots and no secret/auth fields.
- Clear removes database rows, screenshots, exports, and temporary files. It does not delete models stored outside the data folder, and it does not provide cryptographic erasure guarantees.

See [PRIVACY.md](PRIVACY.md) for the full data inventory and threat-model notes.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

The suite covers storage CRUD and export/clear, command parsing and safety, file search bounds, allow-listed actions, loopback LLM validation, configuration validation, the STT adapter's honest disabled/error states, and headless UI construction.

UI tests run against temporary data with simulated input. The test suite disables global hooks and does not record live speech.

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

The build script also places `README.md`, `PRIVACY.md`, `Review-Claude.ps1`, `LICENSE`, previews and `docs\MODEL_SETUP.md` beside the executable so the distributed folder carries its user documentation and license notice.

Useful switches: `-SkipTests`, `-Clean`, and `-PythonExe <path-to-python>`. The GitHub Actions workflow at [.github/workflows/windows-build.yml](.github/workflows/windows-build.yml) runs the same build on `windows-latest` and uploads the unsigned ZIP.

The optional STT data is collected only when `faster_whisper` is installed in the build environment. Models are never included. If a local model is installed outside the application folder, it remains a user-managed dependency.

To sign a build, sign the executable (and any files your release policy requires) with your own code-signing certificate, then recreate the ZIP so the signed binary is what ships. For example:

```powershell
signtool sign /fd SHA256 /td SHA256 /tr <timestamp-server-url> /a .\build\windows\dist\LocalVoice\LocalVoice.exe
Compress-Archive -Path .\build\windows\dist\LocalVoice -DestinationPath .\build\windows\dist\LocalVoice-windows-x64.zip -Force
```

### Release checklist

Before distributing a Windows build, run these additional checks.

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

The automated suite checks application logic and Qt construction. Use the checklist above to test the Windows integrations on the target machine.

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
- Keep model downloads explicit. Verify large speech model files against the publisher’s checksums before activation.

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

Third-party components keep their own licenses. The packaged app uses PySide6 (LGPLv3/GPLv3/commercial, depending on use). Optional speech and model components such as faster-whisper, CTranslate2, sounddevice, numpy, and any user-supplied models are separate works with their own terms. LocalVoice does not distribute models. If you redistribute a bundle, review the upstream licenses and include the notices they require. A formal third-party notice bundle for a release has not been assembled or audited.
