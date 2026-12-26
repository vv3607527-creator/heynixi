"""Manual probe: construct MainWindow in isolation, exit, and report crash."""
from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("LOCALVOICE_DISABLE_HOTKEYS", "1")

from PySide6.QtWidgets import QApplication

from localvoice.config import AssistantConfig
from localvoice.paths import AppPaths
from localvoice.storage import Storage
from localvoice.ui.main_window import MainWindow

mode = sys.argv[1] if len(sys.argv) > 1 else "all"
app = QApplication([])
paths = AppPaths.from_root(os.path.join(os.environ.get("TEMP", "."), "nixi-probe")).ensure()
config = AssistantConfig()
if mode == "no-overlay":
    config.overlay.enabled = False
elif mode == "no-messaging":
    config.messaging.enabled = False
elif mode == "minimal":
    config.overlay.enabled = False
    config.messaging.enabled = False
storage = Storage(paths.db_path)
win = MainWindow(config, storage, paths)
win.show()
if mode != "construct-only":
    win._toggle_theme()
    win.command_input.setText("todo: probe")
    win._submit_command()
wins = [win]
if mode.startswith("multi"):
    for _ in range(3):
        extra = Storage(paths.db_path)
        other = MainWindow(config, extra, paths)
        other.show()
        other._toggle_theme()
        other.command_input.setText("todo: probe")
        other._submit_command()
        wins.append(other)
print("REACHED END; ", mode)
sys.stdout.flush()
