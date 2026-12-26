# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller one-folder build for LocalVoice on Windows.

Run this spec through ``build/windows/build.ps1``. The script intentionally
produces a one-folder application: it starts faster and is easier to inspect
than a self-extracting one-file executable.

The optional speech stack is bundled only when it is installed in the build
environment. Without it, the application still starts and reports that
transcription is unavailable. Models are never bundled or downloaded.
"""

from __future__ import annotations

import importlib.util
import os

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules, copy_metadata

os.environ["HF_HUB_OFFLINE"] = "1"

ROOT = Path(SPECPATH).resolve().parents[1]
SRC = ROOT / "src"
ASSETS = SRC / "localvoice" / "assets"
LAUNCHER = ROOT / "build" / "windows" / "launcher.py"
VERSION_FILE = ROOT / "build" / "windows" / "version_info.txt"

datas = [
    (str(ASSETS / "check.svg"), "localvoice/assets"),
    (str(ASSETS / "chevron.svg"), "localvoice/assets"),
    (str(ASSETS / "localvoice.png"), "localvoice/assets"),
    (str(ASSETS / "localvoice.ico"), "localvoice/assets"),
]
binaries = []
hiddenimports = ["winrt.windows.foundation", "winrt.windows.media.control"]

# Optional local speech stack. Keeping this conditional means the default
# Windows build remains small and does not imply that STT is configured.
if importlib.util.find_spec("faster_whisper") is not None:
    # The default hooks handle NumPy, PortAudio and ONNX runtime. Importing
    # every optional conversion tool and test module slows builds and can
    # trigger network access in unrelated packages.
    datas += collect_data_files("faster_whisper")
    binaries += collect_dynamic_libs("ctranslate2")
    hiddenimports += collect_submodules("av")
    hiddenimports += ["huggingface_hub.file_download", "huggingface_hub._snapshot_download"]
    for package in ("faster_whisper", "huggingface_hub", "tokenizers", "ctranslate2", "av"):
        datas += copy_metadata(package)
    av_libs = Path(importlib.util.find_spec("av").origin).parent.parent / "av.libs"
    if av_libs.is_dir():
        binaries += [(str(lib), "av.libs") for lib in av_libs.glob("*.dll")]

analysis = Analysis(
    [str(LAUNCHER)],
    pathex=[str(SRC)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "pytest"],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(analysis.pure)

exe = EXE(
    pyz,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="LocalVoice",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ASSETS / "localvoice.ico"),
    version=str(VERSION_FILE) if VERSION_FILE.is_file() else None,
)

collection = COLLECT(
    exe,
    analysis.binaries,
    analysis.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="LocalVoice",
)
