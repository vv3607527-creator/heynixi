"""PyInstaller entry point for the windowed LocalVoice executable."""

from __future__ import annotations

from localvoice.app import run

if __name__ == "__main__":
    raise SystemExit(run())
