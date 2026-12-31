"""Keeps the window in step with changes made by other apps.

The file list updates itself (Qt gets change notices from macOS). Everything
else is covered here by a cheap check every couple of seconds: a worker thread
compares timestamps of just the selected files and the folders visible in the
tree. Files are only re-read when their timestamps have changed.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal
from PySide6.QtWidgets import QApplication

from media_manager.ui.sidebar import list_roots, list_subfolders
from media_manager.utils import file_signature

INTERVAL_MS = 2000
MAX_FILES = 2000  # bigger selections aren't checked


@dataclass
class Snapshot:
    generation: int                       # which inspector contents this is about
    files: Dict[Path, Optional[tuple]] = field(default_factory=dict)  # None = missing
    folder: Optional[Path] = None
    folder_exists: bool = True
    roots: List[Tuple[str, str]] = field(default_factory=list)
    tree: Dict[str, Tuple[int, List[str]]] = field(default_factory=dict)  # changed folders


class _Signals(QObject):
    done = Signal(object)


class _Check(QRunnable):
    def __init__(self, generation, files, folder, tree_folders, show_hidden, signals):
        super().__init__()
        self.generation, self.files, self.folder = generation, files, folder
        self.tree_folders, self.show_hidden, self.signals = tree_folders, show_hidden, signals

    def run(self):
        result = Snapshot(self.generation, folder=self.folder)
        try:
            result.files = {p: file_signature(p) for p in self.files}
            result.folder_exists = self.folder.is_dir()
            result.roots = list_roots()
            for path, known_mtime in self.tree_folders.items():
                signature = file_signature(Path(path))
                if signature and signature[0] != known_mtime:
                    result.tree[path] = (signature[0], list_subfolders(path, self.show_hidden))
        finally:
            self.signals.done.emit(result)


class LiveUpdater(QObject):
    folder_missing = Signal()  # the open folder was deleted, renamed or ejected

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self._running = False
        self._misses = 0
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._signals = _Signals()
        self._signals.done.connect(self._on_done)
        self._timer = QTimer(self, interval=INTERVAL_MS)
        self._timer.timeout.connect(self.check)
        self._timer.start()

    def check(self):
        w = self.window
        if (self._running or w.current_dir is None or w.isMinimized() or not w.isVisible()
                or QApplication.activeModalWidget()):
            return
        self._running = True
        files = w.inspector.paths if len(w.inspector.paths) <= MAX_FILES else []
        self._pool.start(_Check(w.inspector.generation, list(files), w.current_dir,
                                w.sidebar.loaded_folders(), w.settings.get("view/show_hidden"),
                                self._signals))

    def _on_done(self, snapshot: Snapshot):
        self._running = False
        if QApplication.activeModalWidget():
            return  # nothing is lost: the next check finds the same differences
        w = self.window
        if snapshot.roots:
            w.sidebar.sync_roots(snapshot.roots)
        for path, (mtime, names) in snapshot.tree.items():
            w.sidebar.sync_children(path, names, mtime)
        w.inspector.files_checked(snapshot.generation, snapshot.files)

        if snapshot.folder_exists or snapshot.folder != w.current_dir:
            self._misses = 0
            return
        self._misses += 1
        if self._misses >= 2:  # not just a momentary gap while it's being replaced
            self._misses = 0
            self.folder_missing.emit()
