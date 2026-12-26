"""Replicate pytest-like lifecycle: module qapp + N windows + deferred-delete loop."""
from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("LOCALVOICE_DISABLE_HOTKEYS", "1")

mode = sys.argv[1] if len(sys.argv) > 1 else "all"
disable = {
    "all": [],
    "no-overlay": ["overlay"],
    "no-hottimer": ["hottimer"],
    "minimal": ["overlay", "hottimer"],
}[mode]
os.environ["LOCALVOICE_DISABLE_OVERLAY"] = "1" if "overlay" in disable else "0"
os.environ["LOCALVOICE_DISABLE_HOTTIMER"] = "1" if "hottimer" in disable else "0"

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from localvoice.config import AssistantConfig
from localvoice.paths import AppPaths
from localvoice.storage import Storage
from localvoice.ui.main_window import MainWindow

app = QApplication([])
paths = AppPaths.from_root(os.path.join(os.environ.get("TEMP", "C:/temp"), "nixi-probe2")).ensure()
for i in range(4):
    config = AssistantConfig()
    storage = Storage(paths.db_path)
    win = MainWindow(config, storage, paths)
    win._toggle_theme()
    win.command_input.setText("todo: probe")
    win._submit_command()
    win.close()
    loop = QEventLoop()
    QTimer.singleShot(0, loop.quit)
    loop.exec()  # exactly what the fixture does
    app.processEvents()
    storage.close()
    del win, storage, config
print("REACHED END;", mode)
sys.stdout.flush()
