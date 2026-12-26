# LocalVoice privacy and data handling

Last updated December 26, 2026

LocalVoice is a local-first desktop application. It has no user accounts, telemetry, analytics, crash-upload service, update checker, or default remote API. This document describes what the current implementation stores, what it sends, and what it cannot protect.

## Short version

- Notes, to-dos, reminders, settings, screenshots, and exports live in a per-user data folder on this device.
- Drafting, selected-region explanations and the optional Polished dictation mode use a configured local endpoint. Browser and app commands can open external sites or searches. Those apps handle their own network traffic.
- The only accepted AI endpoints are loopback addresses (`localhost`, `127.0.0.1`, `::1`).
- Audio stays in memory for local transcription. LocalVoice does not keep a recording history.
- Screen capture requires confirmation each time. Capture saves a local PNG. Explain this holds the capture in memory to select a region, then sends only the region to the local vision model when you press Explain.
- File search reads filenames and metadata only, inside folders you approve.
- Clear removes local records and generated files, but it is not cryptographic erasure and does not remove models stored elsewhere.

## Data location

The default root is:

```text
%LOCALAPPDATA%\LocalVoice
```

The environment variable `LOCALVOICE_DATA_DIR` overrides this before launch. No LocalVoice user data is written to the registry, Program Files, or a roaming profile by LocalVoice.

| Path | Contents | Lifecycle |
|---|---|---|
| `config.json` | Theme, pin preference, model/endpoint settings, approved search folders, app allow-list | Persists until changed, reset, or manually deleted |
| `localvoice.sqlite3` | Notes, to-dos, reminders, timestamps, reminder status | Persists until deleted or cleared |
| `localvoice.sqlite3-wal`, `localvoice.sqlite3-shm` | SQLite write-ahead log and shared-memory files | Managed by SQLite; removed when safe/closed |
| `screenshots\` | PNG captures explicitly requested by the user | Persists until cleared or manually deleted |
| `exports\` | JSON exports written there by default | Persists until cleared or manually deleted |
| `tmp\` | Temporary work files from older versions | Clear data removes leftover files |

LocalVoice does not create an application log file. Python warnings may be printed to the process console in a source run. The packaged Windows build is windowed and has no normal console.

## What is stored

- **Notes:** title, body, created and updated timestamps.
- **To-dos:** text, completion state, created and completion timestamps.
- **Reminders:** text, due time (stored in UTC), status (`pending`, `notified`, `done`), created and notified timestamps.
- **Settings:** theme, always-on-top preference, local model folder, transcription options, local endpoint, model name, timeout, system prompt, approved search folders, and allow-listed apps.
- **Screenshots:** only images you explicitly confirm capturing.
- **Exports:** a JSON snapshot of notes, to-dos, reminders, and settings created at your request.

The events table can include command text, dictations, task outcomes and messaging window titles. Clear history from the clock view or use Clear in Privacy. The optional messaging scanner reads watched app titles and Windows notification previews. The shelf keeps file references and text in memory until cleared or the application exits. Paste on the shelf reads the clipboard on request. Optional clipboard history listens to clipboard changes while the app runs. It can retain up to four copied text or file entries in memory, including sensitive text. Clicking a shelf item or inserting text replaces the clipboard. Track details come from the current Windows media session while the music view, lyrics or optional song alerts are active. Timed lyrics are read from a file you choose.

Hologram uses native Windows thumbnails of other visible windows, including their titles, while open. Anyone looking at your display may see these previews. No window capture is written to disk. System indicators read local device and keyboard state. The optional Claude Code review hook displays local permission input and returns a decision only when you select one. It does not register itself, log the inputs or execute the requested tool.

There is no encryption at rest. The SQLite database and JSON configuration are ordinary files protected by the operating system account and filesystem permissions. Anyone or any local process with access to that Windows account may be able to read them.

## Microphone and transcription

Transcription is disabled by default. Voice capture starts from the notch, workspace or a voice hotkey. Optional hands-free modes require confirmation for each session. While active, speech is transcribed locally, including speech without the wake phrase. Wake mode accepts the configured name with or without “Hey”. A seven-second follow-up window accepts speech without the name. Unmatched transcripts are discarded. Continuous mode can act on any nearby speaker. Stop the session with Stop or Right Ctrl.

- A recording is held in memory.
- The app passes mono samples directly to the local Faster-Whisper model in memory. It does not create a recording file.
- LocalVoice does not save audio recordings or send them to a server.
- Command mode can execute supported tasks immediately unless auto-run is turned off. Dictation pastes text into the focused app. Optional auto-send also presses Enter. Polished dictation passes transcripts to the selected loopback model. Raw and Clean skip this step.
- A single recording is capped at three minutes.
- Inference requires local files and passes `local_files_only=True`. The separate Setup page can download models at your request.

The optional `faster-whisper`, `sounddevice`, `numpy`, and CTranslate2 components are separate dependencies. Their own behavior and telemetry (if any) are outside LocalVoice's control. Use dependencies and model files from sources you trust.

## Local AI drafting

Local AI drafting is disabled on a new profile.

Setup scans local Faster-Whisper snapshots and Ollama manifests without a network request. **Test models** loads the selected speech model and sends a fixed short prompt and generated blue square to the selected local AI models. It does not access your screen, microphone, clipboard or stored conversations.

With **Installed models** selected, LocalVoice launches an existing llama.cpp executable with offline mode, a loopback-only listener, a new port and a random API key for each request. It stops that process after the request. The key is temporary and does not go into settings or exports. Keep the runtime and model files from sources you trust. Other programs with access to your operating system account may be able to inspect process arguments.

When enabled and explicitly invoked:

- The request goes only to an endpoint whose host is `localhost`, a loopback IPv4 address, or `::1`.
- The URL cannot contain a username or password.
- Redirects are disabled and proxy handlers are removed.
- Requests can include the system prompt, model name, draft request, dictation for polishing, question and selected image area, or an agent job description and the names of enabled apps.
- Nothing is sent at startup or merely by opening the app.
- The response is capped at 4 MiB and is displayed locally.

If you connect a separately running server, it receives your prompts. It may log prompts, expose an unauthenticated port to other local processes, use a model that was trained elsewhere, or make its own network requests. LocalVoice cannot enforce the behavior of that server. Do not enable a local endpoint you do not trust, and do not put secrets in prompts unless you trust the server and its logs.

User-configured external server addresses support loopback only and have no field for an API key.

## Screen capture and teleprompter

**Screen capture** is never automatic. Every screenshot command or button shows a confirmation dialog first. After confirmation, LocalVoice captures the primary screen once and saves a PNG in `screenshots\`. It does not upload, analyze, OCR, or index the image. Multi-monitor capture beyond the primary screen is not implemented in this MVP.

**Teleprompter** displays text from a note you selected or wrote. It does not read the screen, the clipboard, or other applications. Start/pause and scrolling are manual.

## File search

File search is disabled until you add approved folders in Settings.

- Only filenames and basic file metadata (size, modification time) are read.
- File contents are not opened or searched.
- Search is read-only.
- Search does not follow symlinks and skips hidden entries and common dependency folders.
- Results, traversal depth, and scanned entries are bounded.
- Searches never leave the configured roots.

## App launching

App launching is limited to a fixed allow-list in `config.json`.

- Workspace launches require confirmation. Voice tasks may run immediately if auto-run is enabled. Agent app launches run as part of a reviewed plan.
- The executable is resolved from an absolute path or from the system `PATH`; relative current-directory execution is not used.
- The process is started with an argument list and `shell=False`.
- LocalVoice cannot launch arbitrary commands from a user prompt.
- The launched application has its own permissions, network access, and privacy behavior.

The default allow-list is Windows-specific: Notepad, Calculator, File Explorer, and Paint. You can edit the allow-list manually, but any executable you add is trusted by you and runs with your account's permissions.

## Network behavior

LocalVoice sends AI requests to loopback only. Browser actions can open a site or send a search through the browser. It contacts no remote service by default.

LocalVoice itself does not:

- contact a cloud model, analytics service, crash collector, or update server;
- check for newer versions;
- install dependencies or download models at startup;
- send audio, screenshots, notes, tasks, reminders, settings, or prompts to a remote service;
- use a default remote endpoint or fallback.

Setup can download speech models from Hugging Face and its storage providers. It stores them under `models` in the data folder. The Download AI button asks your local Ollama instance to obtain a model from its registry. Clear local data leaves these models on disk. Weather sends the configured city and the resulting coordinates to Open-Meteo when that widget is opened. Named sites and searches send data through your browser. Attaching a file may upload it through the recipient app as soon as you approve the paste.

Other network boundaries depend on your choices.

- File search roots are ordinary filesystem paths. If you approve a network share (for example a UNC path), Windows may perform network I/O while LocalVoice enumerates filenames there. LocalVoice itself does not upload file contents or search results.
- Applications you explicitly launch from the allow-list run independently and may use the network according to their own behavior.

Package installation with `pip` is a separate, user-initiated action and may use the network to fetch dependencies from the configured package index. It is not performed by LocalVoice at runtime.

## Export, clear, and uninstall

**Export** writes a JSON file to a location you choose (defaulting to `exports\`). It contains stored notes, to-dos, reminders, and settings. It does not include audio or screenshots. Treat the export as sensitive: it may contain private text, local paths, endpoint addresses, and your custom system prompt.

**Clear local data** in the Privacy & data dialog:

- deletes local event history, notes, to-dos and reminders,
- deletes screenshots, exports, and temporary files;
- optionally resets settings to safe defaults (disabled transcription and AI, no approved search folders);
- does not delete models or other files stored outside the data folder;
- does not uninstall the application.

SQLite's `VACUUM` is used after clearing records, but filesystem and storage-device behavior can leave remnants. This is not a secure-erasure guarantee. Operating-system backups, cloud-synced profile folders, and filesystem snapshots are outside LocalVoice's control.

**Uninstall:** there is no installer in this MVP. Remove the application folder and, if desired, delete `%LOCALAPPDATA%\LocalVoice` manually. The app does not create a scheduled task, service, login item, or uninstall registry entry.

## Threat-model limits

LocalVoice is designed to reduce accidental network exposure and unconfirmed system actions. It is not a security boundary against a compromised Windows account, malware already running as you, a malicious local model/server, a modified build, or a person with filesystem access. It does not encrypt data, sandbox local model servers, verify model provenance, enforce code signing, or prevent other applications from reading the data folder.

Windows Defender, SmartScreen, code signing, and operating-system update behavior are platform concerns. The included build is unsigned by default, so Windows may warn before running it.

## Contact and changes

This is an MVP document for the code in this repository. If behavior changes, update both this file and the privacy notes in the UI. Do not describe the application as anonymous, encrypted, or remotely audited unless those properties are actually implemented and verified.
