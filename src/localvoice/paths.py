"""Per-user, local-only application paths.

No data is written outside these locations. Set ``LOCALVOICE_DATA_DIR`` to
override the root (useful for tests and portable installs).
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

APP_DIR_NAME = "LocalVoice"


def default_data_dir() -> Path:
    override = os.environ.get("LOCALVOICE_DATA_DIR")
    if override:
        return Path(override).expanduser().resolve()

    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA")
        if base:
            return (Path(base) / APP_DIR_NAME).resolve()
        return (Path.home() / "AppData" / "Local" / APP_DIR_NAME).resolve()

    if os.sys.platform == "darwin":
        return (Path.home() / "Library" / "Application Support" / APP_DIR_NAME).resolve()

    xdg = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg).expanduser() if xdg else Path.home() / ".local" / "share"
    return (base / APP_DIR_NAME).resolve()


@dataclass(frozen=True)
class AppPaths:
    root: Path

    @classmethod
    def from_root(cls, root: str | Path) -> "AppPaths":
        return cls(Path(root).expanduser().resolve())

    @classmethod
    def default(cls) -> "AppPaths":
        return cls(default_data_dir())

    @property
    def db_path(self) -> Path:
        return self.root / "localvoice.sqlite3"

    @property
    def config_path(self) -> Path:
        return self.root / "config.json"

    @property
    def screenshots_dir(self) -> Path:
        return self.root / "screenshots"

    @property
    def exports_dir(self) -> Path:
        return self.root / "exports"

    @property
    def temp_dir(self) -> Path:
        return self.root / "tmp"

    def ensure(self) -> "AppPaths":
        for directory in (
            self.root,
            self.screenshots_dir,
            self.exports_dir,
            self.temp_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)
        return self

    def clear_generated_files(self) -> list[Path]:
        """Remove screenshots, exports, and temporary audio.

        Returns the paths that were removed. The database and configuration are
        handled separately by the privacy controls so the user can choose
        exactly what to erase.
        """
        removed: list[Path] = []
        for directory in (self.screenshots_dir, self.exports_dir, self.temp_dir):
            if not directory.exists():
                continue
            for entry in directory.iterdir():
                try:
                    if entry.is_dir() and not entry.is_symlink():
                        shutil.rmtree(entry)
                    else:
                        entry.unlink()
                    removed.append(entry)
                except OSError:
                    # A file may be open in another application. Keep clearing
                    # the remaining local artifacts; the caller reports the
                    # result rather than pretending everything succeeded.
                    continue
        return removed
