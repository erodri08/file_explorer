"""Application entry point."""

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_LOGGING_RULES", "qt.multimedia.ffmpeg*=false")

from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication

from media_manager import APP_NAME, __version__
from media_manager.settings import Settings
from media_manager.ui import theme


class Application(QApplication):
    """Also handles folders/files dropped on the Dock icon or opened with the app."""

    def __init__(self, argv):
        super().__init__(argv)
        self.window = None
        self._pending_open = None

    def event(self, event):
        if event.type() == QEvent.Type.FileOpen:
            path = Path(event.file())
            if self.window:
                self.window.open_folder_or_file(path)
            else:
                self._pending_open = path
            return True
        return super().event(event)


def main():
    app = Application(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName("MediaManager")

    settings = Settings()
    theme.apply_theme(app, settings)

    from media_manager.ui.main_window import MainWindow
    window = MainWindow(settings)
    app.window = window
    if app._pending_open:
        window.open_folder_or_file(app._pending_open)
    elif len(sys.argv) > 1 and Path(sys.argv[1]).exists():
        window.open_folder_or_file(Path(sys.argv[1]).resolve())
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
