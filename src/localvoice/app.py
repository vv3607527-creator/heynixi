"""Application entry point."""

from __future__ import annotations

import ctypes
import logging
import sys
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from localvoice import APP_NAME, __version__
from localvoice.config import AssistantConfig
from localvoice.paths import AppPaths
from localvoice.storage import Storage
from localvoice.startup import enable as enable_startup
from localvoice.ui.main_window import MainWindow
from localvoice.ui.theme import apply_theme


def resource_path(*parts: str) -> Path:
    if hasattr(sys, "_MEIPASS"):
        base = Path(getattr(sys, "_MEIPASS")) / "localvoice" / "assets"
    else:
        base = Path(__file__).resolve().parent / "assets"
    return base.joinpath(*parts)


def _set_windows_app_id() -> None:
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(  # type: ignore[attr-defined]
            "LocalVoice.Assistant.0"
        )
    except Exception:
        pass


def run(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )
    _set_windows_app_id()

    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName("LocalVoice")
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")
    if "--review-claude" in app.arguments():
        from localvoice.ui.permission import main
        return main()

    icon_path = resource_path("localvoice.png")
    if icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))

    paths = AppPaths.default().ensure()
    # Packaged Windows builds reopen automatically after the user signs in.
    # Development runs do not alter the machine's startup configuration.
    enable_startup()
    config = AssistantConfig.load(paths.config_path)
    if not paths.config_path.exists():
        try:
            config.save(paths.config_path)
        except OSError:
            pass

    apply_theme(app, config.theme)

    try:
        storage = Storage(paths.db_path)
    except Exception as exc:
        QMessageBox.critical(
            None,
            "LocalVoice could not start",
            f"The local SQLite database could not be opened:\n{paths.db_path}\n\n{exc}",
        )
        return 1

    window = MainWindow(config, storage, paths)
    window.closed.connect(app.quit)
    if QSystemTrayIcon.isSystemTrayAvailable():
        tray = QSystemTrayIcon(app.windowIcon(), window)
        menu = QMenu(window)
        menu.addAction("Workspace", lambda: window.open_workspace())
        menu.addAction("Type a command", lambda: window.toggle_history())
        menu.addAction("Agent", lambda: window.desktop.open_agent())
        menu.addAction("Hologram", lambda: window.desktop.action("Hologram"))
        menu.addAction("Setup", lambda: window._open_settings("Setup"))
        menu.addAction("Settings", lambda: window._open_settings())
        menu.addSeparator()
        menu.addAction("Quit", window.close)
        tray.setContextMenu(menu)
        tray.setToolTip(config.overlay.name)
        tray.activated.connect(
            lambda reason: (
                window.open_workspace() if reason == QSystemTrayIcon.ActivationReason.Trigger else None
            )
        )
        tray.show()
        app.aboutToQuit.connect(tray.hide)
    window.start_desktop()
    app.aboutToQuit.connect(storage.close)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(run())
