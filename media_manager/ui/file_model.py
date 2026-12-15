"""File system model: Qt lists folders on a background thread and only asks
for icons/thumbnails of rows that are on screen, so big folders open fast."""

from PySide6.QtCore import QDir, Qt
from PySide6.QtWidgets import QFileSystemModel

from media_manager.ui.thumbnails import ThumbnailProvider, wants_thumbnail
from media_manager.utils import _KIND_NAMES, human_size

NAME, SIZE, KIND, MODIFIED = 0, 1, 2, 3


class FileModel(QFileSystemModel):
    def __init__(self, thumbnails: ThumbnailProvider, parent=None):
        super().__init__(parent)
        self.thumbnails = thumbnails
        self.show_thumbnails = True
        self.setReadOnly(False)           # allows renaming in place
        self.setNameFilterDisables(False)  # search hides non-matching items
        self.set_show_hidden(False)
        thumbnails.ready.connect(self._on_thumbnail_ready)

    def set_show_hidden(self, show: bool):
        flags = QDir.Filter.AllEntries | QDir.Filter.NoDotAndDotDot
        if show:
            flags |= QDir.Filter.Hidden
        self.setFilter(flags)

    def set_search(self, text: str):
        text = text.strip()
        self.setNameFilters([f"*{text}*"] if text else [])

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        column = index.column()
        if role == Qt.ItemDataRole.DecorationRole and column == NAME and self.show_thumbnails:
            info = self.fileInfo(index)
            if info.isFile() and wants_thumbnail(info.suffix()):
                icon = self.thumbnails.icon(info.absoluteFilePath(),
                                            info.lastModified().toSecsSinceEpoch())
                if icon is not None:
                    return icon
        elif role == Qt.ItemDataRole.DisplayRole and column == KIND:
            info = self.fileInfo(index)
            if info.isDir():
                return "Application" if info.isBundle() and info.suffix() == "app" else "Folder"
            suffix = info.suffix().lower()
            return _KIND_NAMES.get("." + suffix, f"{suffix.upper()} file" if suffix else "Document")
        elif role == Qt.ItemDataRole.DisplayRole and column == SIZE:
            info = self.fileInfo(index)
            return "--" if info.isDir() else human_size(info.size())
        elif role == Qt.ItemDataRole.TextAlignmentRole and column == SIZE:
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return super().data(index, role)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return {NAME: "Name", SIZE: "Size", KIND: "Kind", MODIFIED: "Date Modified"}.get(
                section, super().headerData(section, orientation, role))
        return super().headerData(section, orientation, role)

    def _on_thumbnail_ready(self, path: str):
        index = self.index(path)
        if index.isValid():
            self.dataChanged.emit(index, index, [Qt.ItemDataRole.DecorationRole])
