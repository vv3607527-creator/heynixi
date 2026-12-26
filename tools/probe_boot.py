"""Boot the real app once (offscreen) and report honest status, exit code."""
from __future__ import annotations

import faulthandler
import os
import sys

faulthandler.enable()
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from localvoice.config import AssistantConfig  # noqa: E402
from localvoice.paths import AppPaths  # noqa: E402
from localvoice.stt import stt_status  # noqa: E402
from localvoice.storage import Storage  # noqa: E402
from localvoice.ui.main_window import MainWindow  # noqa: E402

app = QApplication([])
paths = AppPaths.default().ensure()
print("CONFIG PATH:", paths.config_path, flush=True)
config = AssistantConfig.load(paths.config_path)
print("STT backend:", config.stt.backend, flush=True)
print("STT status:", stt_status(config.stt).detail, flush=True)
print("APPS:", [(a.id, a.label, a.executable) for a in config.apps], flush=True)
print("HOTKEYS:", config.hotkeys.to_dict() if hasattr(config.hotkeys, "to_dict") else config.hotkeys, flush=True)

storage = Storage(paths.db_path)
win = MainWindow(config, storage, paths)
win.show()

# Let a couple of event-loop ticks run (timers, scanner singleShot).
loop = QEventLoop()
QTimer.singleShot(200, loop.quit)
loop.exec()
app.processEvents()

print("WINDOW TITLE:", win.windowTitle(), flush=True)
print("HISTORY CREATED:", win.history is not None, flush=True)
print("OVERLAY EXISTS:", win.overlay is not None, flush=True)
print("REACHED END", flush=True)
sys.stdout.flush()

win.close()
win.deleteLater()
loop = QEventLoop()
QTimer.singleShot(0, loop.quit)
loop.exec()
app.processEvents()
if not win._storage_closed:
    storage.close()
