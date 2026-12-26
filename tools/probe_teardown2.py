"""Phased teardown probe: finds WHERE the post-main crash happens.

Usage: python tools/probe_teardown2.py [--iters N] [--stop-at PHASE]

Phases (in order):
  LOOP      = main window loop answered (no stops)
  GC        = after gc.collect()
  QUIT      = after app.quit()
  DELAPP    = after deleting the QApplication
  OUT       = os._exit(0) skipping interpreter finalization entirely

With --stop-at OUT we skip normal finalization; if that exits 0 the crash is
in finalization, and we can then find which phase introduces it.
"""
from __future__ import annotations

import argparse
import faulthandler
import gc
import os
import sys

faulthandler.enable()

parser = argparse.ArgumentParser()
parser.add_argument("--iters", type=int, default=4)
parser.add_argument(
    "--stop-at",
    default="nada",
    choices=["nada", "loop", "gc", "quit", "delapp", "out"],
)
parser.add_argument("--overlay", default="keep", choices=["keep", "off"])
parser.add_argument("--messaging", default="keep", choices=["keep", "off"])
parser.add_argument("--hottimer", default="keep", choices=["keep", "off"])
args = parser.parse_args()

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("LOCALVOICE_DISABLE_HOTKEYS", "1")
if args.overlay == "off":
    os.environ["LOCALVOICE_DISABLE_OVERLAY"] = "1"
if args.messaging == "off":
    os.environ["LOCALVOICE_DISABLE_MESSAGING"] = "1"
if args.hottimer == "off":
    os.environ["LOCALVOICE_DISABLE_HOTTIMER"] = "1"

print("PHASE import", flush=True)
from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from localvoice.config import AssistantConfig  # noqa: E402
from localvoice.paths import AppPaths  # noqa: E402
from localvoice.storage import Storage  # noqa: E402
from localvoice.ui.main_window import MainWindow  # noqa: E402

app = QApplication([])
paths = AppPaths.from_root(
    os.path.join(os.environ.get("TEMP", "C:/temp"), "nixi-probe3")
).ensure()
for i in range(args.iters):
    print(f"PHASE iter {i} start", flush=True)
    config = AssistantConfig()
    storage = Storage(paths.db_path)
    win = MainWindow(config, storage, paths)
    win._toggle_theme()
    win.command_input.setText("todo: probe")
    win._submit_command()
    win.close()
    win.deleteLater()
    loop = QEventLoop()
    QTimer.singleShot(0, loop.quit)
    loop.exec()
    app.processEvents()
    storage.close()
    del win, storage, config
    print(f"PHASE iter {i} done", flush=True)
print("PHASE loop-done", flush=True)

gc.collect()
import localvoice.ui.main_window as _mwm  # noqa: E402
survivors = [
    obj for obj in gc.get_objects()
    if isinstance(obj, _mwm.MainWindow)
]
print(f"AUDIT surviving MainWindow count = {len(survivors)}", flush=True)
import shiboken6  # noqa: E402
valid = [w for w in survivors if shiboken6.isValid(w)]
print(f"AUDIT surviving with VALID C++ = {len(valid)}", flush=True)
if survivors:
    print("AUDIT ids:", [id(w) for w in survivors[:6]], flush=True)

if args.stop_at == "loop":
    print("PHASE os._exit(0) after loop", flush=True)
    sys.stdout.flush()
    os._exit(0)

gc.collect()
print("PHASE gc-done", flush=True)
if args.stop_at == "gc":
    print("PHASE os._exit(0) after gc", flush=True)
    sys.stdout.flush()
    os._exit(0)

app.quit()
app.processEvents()
print("PHASE quit-done", flush=True)
if args.stop_at == "quit":
    print("PHASE os._exit(0) after quit", flush=True)
    sys.stdout.flush()
    os._exit(0)

if args.stop_at == "delapp":
    del app
    gc.collect()
    print("PHASE delapp-done", flush=True)
    sys.stdout.flush()
    os._exit(0)

print("PHASE reaching interpreter exit normally", flush=True)
sys.stdout.flush()
