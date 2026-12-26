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
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH).resolve().parents[1]
SRC = ROOT / "src"
ASSETS = SRC / "localvoice" / "assets"
LAUNCHER = ROOT / "build" / "windows" / "launcher.py"
VERSION_FILE = ROOT / "build" / "windows" / "version_info.txt"

datas = [
    (str(ASSETS / "localvoice.png"), "localvoice/assets"),
    (str(ASSETS / "localvoice.ico"), "localvoice/assets"),
]
binaries = []
hiddenimports = []

# Optional local speech stack. Keeping this conditional means the default
# Windows build remains small and does not imply that STT is configured.
if importlib.util.find_spec("faster_whisper") is not None:
    for package in (
        "faster_whisper",
        "ctranslate2",
        "tokenizers",
        "huggingface_hub",
        "av",
        "onnxruntime",
        "sounddevice",
        "numpy",
    ):
        if importlib.util.find_spec(package) is None:
            continue
        try:
            package_datas, package_binaries, package_hiddenimports = collect_all(package)
        except Exception as exc:  # Keep a partial optional bundle buildable.
            print(f"warning: could not collect optional package {package}: {exc}")
            continue
        datas += package_datas
        binaries += package_binaries
        hiddenimports += package_hiddenimports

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
