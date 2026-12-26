"""Write the user's real LocalVoice config (v2): STT on, real app allow-list."""
from __future__ import annotations

import json
import sys
from pathlib import Path

CONFIG = Path.home() / "AppData" / "Local" / "LocalVoice" / "config.json"
MODEL = (
    "C:/Users/venkatesh/.cache/huggingface/hub/"
    "models--Systran--faster-whisper-small/snapshots/"
    "536b0662742c02347bc0e980a01041f333bce120"
)

raw = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
raw["version"] = 2

raw["stt"] = {
    "backend": "faster_whisper",
    "model_path": MODEL,
    "language": "en",
    "device": "cpu",
    "compute_type": "int8",
    "beam_size": 5,
}

raw["apps"] = [
    {"id": "notepad", "label": "Notepad", "executable": "notepad.exe",
     "args": [], "platforms": ["win32"], "enabled": True, "search_url": ""},
    {"id": "calculator", "label": "Calculator", "executable": "calc.exe",
     "args": [], "platforms": ["win32"], "enabled": True, "search_url": ""},
    {"id": "files", "label": "File Explorer", "executable": "explorer.exe",
     "args": [], "platforms": ["win32"], "enabled": True, "search_url": ""},
    {"id": "paint", "label": "Paint", "executable": "mspaint.exe",
     "args": [], "platforms": ["win32"], "enabled": True, "search_url": ""},
    {"id": "chrome", "label": "Chrome",
     "executable": "C:/Program Files/Google/Chrome/Application/chrome.exe",
     "args": [], "platforms": ["win32"], "enabled": True,
     "search_url": "https://www.google.com/search?q=%s"},
    {"id": "edge", "label": "Microsoft Edge",
     "executable": "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
     "args": [], "platforms": ["win32"], "enabled": True,
     "search_url": "https://www.bing.com/search?q=%s"},
    {"id": "vscode", "label": "Visual Studio Code",
     "executable": "C:/Users/venkatesh/AppData/Local/Programs/Microsoft VS Code/Code.exe",
     "args": [], "platforms": ["win32"], "enabled": True, "search_url": ""},
    {"id": "whatsapp", "label": "WhatsApp", "executable": "explorer.exe",
     "args": ["shell:AppsFolder\\5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"],
     "platforms": ["win32"], "enabled": True, "search_url": ""},
    {"id": "slack", "label": "Slack", "executable": "explorer.exe",
     "args": ["shell:AppsFolder\\91750D7E.Slack_8she8kybcnzg4!Slack"],
     "platforms": ["win32"], "enabled": True, "search_url": ""},
    {"id": "teams", "label": "Microsoft Teams", "executable": "explorer.exe",
     "args": ["shell:AppsFolder\\MSTeams_8wekyb3d8bbwe!MSTeams"],
     "platforms": ["win32"], "enabled": True, "search_url": ""},
    {"id": "claude", "label": "Claude", "executable": "explorer.exe",
     "args": ["shell:AppsFolder\\Claude_pzs8sxrjxfjjc!Claude"],
     "platforms": ["win32"], "enabled": True, "search_url": ""},
    {"id": "opencode", "label": "OpenCode", "executable": "explorer.exe",
     "args": ["shell:AppsFolder\\ai.opencode.desktop"],
     "platforms": ["win32"], "enabled": True, "search_url": ""},
    {"id": "obsidian", "label": "Obsidian", "executable": "explorer.exe",
     "args": ["shell:AppsFolder\\md.obsidian"],
     "platforms": ["win32"], "enabled": True, "search_url": ""},
]

raw["hotkeys"] = {
    "enabled": True,
    "right_ctrl_command": True,
    "right_alt_dictation": True,
    "f9_history": True,
}
raw["voice"] = {
    "auto_run_tasks": True,
    "execute_open_apps": True,
    "auto_send_messages": False,
    "type_delay_ms": 900,
    "app_start_wait_ms": 2600,
}
raw["overlay"] = {"enabled": True, "corner": "top-right"}
raw["messaging"] = {
    "enabled": True,
    "apps": ["WhatsApp", "Slack", "Microsoft Teams", "Telegram", "Discord",
             "Outlook"],
    "poll_seconds": 15,
}

CONFIG.write_text(json.dumps(raw, indent=2), encoding="utf-8")
reloaded = json.loads(CONFIG.read_text(encoding="utf-8"))
print("BACKEND:", reloaded["stt"]["backend"])
print("MODEL:", reloaded["stt"]["model_path"])
print("APPS:", [a["id"] for a in reloaded["apps"]])
print("HAS SECTIONS:", sorted(
    k for k in ("hotkeys", "voice", "overlay", "messaging") if k in reloaded
))
print("WRITE OK:", CONFIG)
