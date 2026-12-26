# LocalVoice privacy and data handling

Last updated: 2026-10-23

LocalVoice is a local-first desktop application. It has no user accounts, telemetry, analytics, crash-upload service, update checker, or default remote API. This document describes what the current implementation stores, what it sends, and what it cannot protect.

## Short version

- Notes, to-dos, reminders, settings, screenshots, exports, and short-lived transcription files live in a per-user data folder on this device.
- LocalVoice makes no network request unless you explicitly press **Draft** with a configured loopback endpoint.
- The only accepted AI endpoints are loopback addresses (`localhost`, `127.0.0.1`, `::1`).
- Audio is held in memory for local transcription and a temporary WAV is deleted afterward. LocalVoice does not keep a recording history.
- Screen capture happens only after a per-capture confirmation and saves a PNG locally.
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
| `tmp\` | Short-lived WAV used during local transcription | Deleted after transcription; clear also removes leftovers |

LocalVoice does not create an application log file. Python warnings may be printed to the process console in a source run. The packaged Windows build is windowed and has no normal console.

## What is stored

- **Notes:** title, body, created and updated timestamps.
- **To-dos:** text, completion state, created and completion timestamps.
- **Reminders:** text, due time (stored in UTC), status (`pending`, `notified`, `done`), created and notified timestamps.
- **Settings:** theme, always-on-top preference, local model folder, transcription options, local endpoint, model name, timeout, system prompt, approved search folders, and allow-listed apps.
- **Screenshots:** only images you explicitly confirm capturing.
- **Exports:** a JSON snapshot of notes, to-dos, reminders, and settings created at your request.

There is no conversation-history table. Assistant messages are held in memory and disappear when the app exits. There is no audio archive and no screenshot capture in the background.

There is no encryption at rest. The SQLite database and JSON configuration are ordinary files protected by the operating system account and filesystem permissions. Anyone or any local process with access to that Windows account may be able to read them.

## Microphone and transcription

Transcription is disabled by default and only runs when you hold the microphone button or use the focused-window `Ctrl+Space` shortcut.

- A recording is held in memory.
- A temporary mono WAV is written under `tmp\` for the local Faster-Whisper model and is deleted in a `finally` block after processing.
- LocalVoice does not save audio recordings or send them to a server.
- The transcript is placed in the command field. It is not executed until you review it and press **Run**.
- A single recording is capped at three minutes.
- The model must already exist in a local folder. LocalVoice passes `local_files_only=True` and does not download models.

The optional `faster-whisper`, `sounddevice`, `numpy`, and CTranslate2 components are separate dependencies. Their own behavior and telemetry (if any) are outside LocalVoice's control. Use dependencies and model files from sources you trust.

## Local AI drafting

Local AI drafting is disabled by default.

When enabled and explicitly invoked:

- The request goes only to an endpoint whose host is `localhost`, a loopback IPv4 address, or `::1`.
- The URL cannot contain a username or password.
- Redirects are disabled and proxy handlers are removed.
- The request contains your system prompt and prompt, plus the selected model name.
- Nothing is sent at startup or merely by opening the app.
- The response is capped at 4 MiB and is displayed locally.

The local server receiving the prompt is separate software. It may log prompts, expose an unauthenticated port to other local processes, use a model that was trained elsewhere, or make its own network requests. LocalVoice cannot enforce the behavior of that server. Do not enable a local endpoint you do not trust, and do not put secrets in prompts unless you trust the server and its logs.

LocalVoice does not implement API-key headers. A local server that requires authentication is not supported by this MVP.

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

- Every launch requires a confirmation dialog.
- The executable is resolved from an absolute path or from the system `PATH`; relative current-directory execution is not used.
- The process is started with an argument list and `shell=False`.
- LocalVoice cannot launch arbitrary commands from a user prompt.
- The launched application has its own permissions, network access, and privacy behavior.

The default allow-list is Windows-specific: Notepad, Calculator, File Explorer, and Paint. You can edit the allow-list manually, but any executable you add is trusted by you and runs with your account's permissions.

## Network behavior

The only outbound HTTP request LocalVoice constructs is the explicit local drafting request described above. It contacts no remote service by default.

LocalVoice itself does not:

- contact a cloud model, analytics service, crash collector, or update server;
- check for newer versions;
- download models or dependencies;
- send audio, screenshots, notes, tasks, reminders, settings, or prompts to a remote service;
- use a default remote endpoint or fallback.

Two user-controlled boundaries are worth noting:

- File search roots are ordinary filesystem paths. If you approve a network share (for example a UNC path), Windows may perform network I/O while LocalVoice enumerates filenames there. LocalVoice itself does not upload file contents or search results.
- Applications you explicitly launch from the allow-list run independently and may use the network according to their own behavior.

Package installation with `pip` is a separate, user-initiated action and may use the network to fetch dependencies from the configured package index. It is not performed by LocalVoice at runtime.

## Export, clear, and uninstall

**Export** writes a JSON file to a location you choose (defaulting to `exports\`). It contains stored notes, to-dos, reminders, and settings. It does not include audio or screenshots. Treat the export as sensitive: it may contain private text, local paths, endpoint addresses, and your custom system prompt.

**Clear local data** in the Privacy & data dialog:

- deletes all notes, to-dos, and reminders;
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
