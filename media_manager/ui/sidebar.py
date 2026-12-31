"""Folder tree navigation pane (like Windows File Explorer's left pane).

Top level: your Home folder and every drive. Folders load their subfolders only
when expanded, and the tree expands itself to whichever folder is open.
"""

import os
import stat
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QFileInfo, QSize, QStorageInfo, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication, QFileIconProvider, QMenu, QTreeWidget, QTreeWidgetItem

from media_manager.utils import file_signature

PATH_ROLE = Qt.ItemDataRole.UserRole
LOADED_ROLE = Qt.ItemDataRole.UserRole + 1
MTIME_ROLE = Qt.ItemDataRole.UserRole + 2  # the folder's timestamp when it was listed
PACKAGE_SUFFIXES = {".app", ".bundle", ".framework", ".photoslibrary", ".plugin", ".kext",
                    ".pages", ".numbers", ".key", ".rtfd", ".musiclibrary", ".imovielibrary"}


def list_subfolders(path: str, show_hidden: bool):
    """Names of the visible subfolders of `path`, sorted like Finder."""
    result = []
    try:
        with os.scandir(path) as entries:
            for entry in entries:
                try:
                    if not entry.is_dir():
                        continue
                    if not show_hidden:
                        if entry.name.startswith("."):
                            continue
                        if entry.stat(follow_symlinks=False).st_flags & stat.UF_HIDDEN:
                            continue
                    if Path(entry.name).suffix.lower() in PACKAGE_SUFFIXES:
                        continue
                    result.append(entry.name)
                except OSError:
                    continue
    except OSError:
        pass
    return sorted(result, key=str.lower)


def list_roots():
    """[(path, label)] for the Home folder and every mounted drive."""
    home = str(Path.home())
    roots = [(home, Path.home().name)]
    for vol in QStorageInfo.mountedVolumes():
        root = vol.rootPath()
        if not (vol.isValid() and vol.isReady()):
            continue
        if root == "/":
            roots.append((root, vol.displayName() or "Macintosh HD"))
        elif root.startswith("/Volumes/"):
            roots.append((root, vol.displayName() or Path(root).name))
    return roots


def _mtime(path: str) -> Optional[int]:
    signature = file_signature(Path(path))
    return signature[0] if signature else None


class FolderTree(QTreeWidget):
    folder_clicked = Signal(str)
    new_folder_requested = Signal(str)

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setObjectName("Sidebar")
        self.setHeaderHidden(True)
        self.setIndentation(14)
        self.setIconSize(QSize(16, 16))
        self.setUniformRowHeights(True)
        self.setAnimated(False)
        self.setFrameShape(QTreeWidget.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_menu)
        self.itemExpanded.connect(self._load_children)
        self.itemClicked.connect(self._on_clicked)
        self.currentItemChanged.connect(self._on_current_changed)
        self._icons = QFileIconProvider()
        self._syncing = False
        # Arrow-key browsing opens the folder after a short pause, like Explorer.
        self._key_timer = QTimer(self, singleShot=True, interval=250)
        self._key_timer.timeout.connect(self._emit_current)
        self.rebuild()

    # ---------------- building ----------------

    def _make_item(self, path: str, label: Optional[str] = None) -> QTreeWidgetItem:
        item = QTreeWidgetItem([label or Path(path).name or path])
        item.setIcon(0, self._icons.icon(QFileInfo(path)))
        item.setData(0, PATH_ROLE, path)
        item.setData(0, LOADED_ROLE, False)
        item.setToolTip(0, path)
        item.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)
        return item

    def rebuild(self):
        current = self.current_path()
        self.clear()
        for path, label in list_roots():
            self.addTopLevelItem(self._make_item(path, label))
        if current:
            self.highlight(current)

    def _load_children(self, item: QTreeWidgetItem):
        if item.data(0, LOADED_ROLE):
            return
        item.setData(0, LOADED_ROLE, True)
        path = item.data(0, PATH_ROLE)
        item.setData(0, MTIME_ROLE, _mtime(path))
        QApplication.setOverrideCursor(Qt.CursorShape.BusyCursor)
        try:
            names = list_subfolders(path, self.settings.get("view/show_hidden"))
            item.addChildren([self._make_item(os.path.join(path, n), n) for n in names])
        finally:
            QApplication.restoreOverrideCursor()
        if not names:
            item.setChildIndicatorPolicy(
                QTreeWidgetItem.ChildIndicatorPolicy.DontShowIndicatorWhenChildless)

    def refresh(self, path: str):
        """Re-list one folder's children (after creating, renaming or deleting folders)."""
        if self._find_loaded(path):
            mtime = _mtime(path)
            self.sync_children(path, list_subfolders(path, self.settings.get("view/show_hidden")),
                               mtime)

    def loaded_folders(self):
        """{path: timestamp when listed} for folders whose children are listed and in view."""
        found = {}

        def walk(item):
            if item.data(0, LOADED_ROLE):
                found[item.data(0, PATH_ROLE)] = item.data(0, MTIME_ROLE)
                if item.isExpanded():
                    for i in range(item.childCount()):
                        walk(item.child(i))
        for i in range(self.topLevelItemCount()):
            walk(self.topLevelItem(i))
        return found

    def sync_children(self, path: str, names, mtime):
        """Add and remove subfolders to match `names`, leaving the others untouched."""
        for item in self._find_loaded(path):
            item.setData(0, MTIME_ROLE, mtime)
            self._sync(item, [(os.path.join(path, name), name) for name in names])
            policy = QTreeWidgetItem.ChildIndicatorPolicy
            item.setChildIndicatorPolicy(policy.ShowIndicator if names
                                         else policy.DontShowIndicatorWhenChildless)

    def sync_roots(self, roots):
        """Show newly connected drives and drop ejected ones."""
        self._sync(self.invisibleRootItem(), roots)

    def _sync(self, parent, wanted):
        existing = [parent.child(i).data(0, PATH_ROLE) for i in range(parent.childCount())]
        if existing == [path for path, _ in wanted]:
            return
        keep = {path for path, _ in wanted}
        self._syncing = True  # removing the current item mustn't navigate anywhere
        try:
            for i in reversed(range(parent.childCount())):
                if parent.child(i).data(0, PATH_ROLE) not in keep:
                    parent.takeChild(i)
            for i, (path, label) in enumerate(wanted):
                child = parent.child(i)
                if child is None or child.data(0, PATH_ROLE) != path:
                    parent.insertChild(i, self._make_item(path, label))
        finally:
            self._syncing = False

    def refresh_all(self):
        current = self.current_path()
        self.rebuild()
        if current:
            self.highlight(current)

    def _find_loaded(self, path: str):
        found = []

        def walk(item):
            if item.data(0, PATH_ROLE) == path and item.data(0, LOADED_ROLE):
                found.append(item)
            if item.data(0, LOADED_ROLE):
                for i in range(item.childCount()):
                    walk(item.child(i))
        for i in range(self.topLevelItemCount()):
            walk(self.topLevelItem(i))
        return found

    # ---------------- following the open folder ----------------

    def current_path(self) -> Optional[str]:
        item = self.currentItem()
        return item.data(0, PATH_ROLE) if item else None

    def highlight(self, path: str):
        """Expand the tree down to `path` and select it."""
        if self.current_path() == path:
            return
        target = Path(path)
        best = None
        for i in range(self.topLevelItemCount()):  # deepest root that contains the path
            root = self.topLevelItem(i)
            root_path = Path(root.data(0, PATH_ROLE))
            if target == root_path or root_path in target.parents:
                if best is None or len(str(root_path)) > len(best.data(0, PATH_ROLE)):
                    best = root
        if best is None:
            return
        item = best
        for part in target.relative_to(Path(best.data(0, PATH_ROLE))).parts:
            self._load_children(item)
            item.setExpanded(True)
            match = next((item.child(i) for i in range(item.childCount())
                          if item.child(i).text(0) == part), None)
            if match is None:
                break  # e.g. a hidden folder while hidden folders are off
            item = match
        self._syncing = True
        self.setCurrentItem(item)
        self._syncing = False
        self.scrollToItem(item)

    # ---------------- user actions ----------------

    def _on_clicked(self, item, _column):
        self._key_timer.stop()
        self.folder_clicked.emit(item.data(0, PATH_ROLE))

    def _on_current_changed(self, current, _previous):
        if current is not None and not self._syncing:
            self._key_timer.start()

    def _emit_current(self):
        path = self.current_path()
        if path:
            self.folder_clicked.emit(path)

    def _show_menu(self, pos):
        item = self.itemAt(pos)
        if not item:
            return
        path = item.data(0, PATH_ROLE)
        from media_manager import macos
        menu = QMenu(self)
        menu.addAction("Open", lambda: self.folder_clicked.emit(path))
        menu.addAction("Show in Finder", lambda: macos.reveal_in_finder(Path(path)))
        menu.addAction("Copy Path", lambda: QApplication.clipboard().setText(path))
        menu.addSeparator()
        menu.addAction("New Folder Inside", lambda: self.new_folder_requested.emit(path))
        menu.addAction("Collapse All", self.collapseAll)
        menu.addAction("Refresh", lambda: self.refresh(path))
        menu.exec(self.viewport().mapToGlobal(pos))
