"""File system model: Qt lists folders on a background thread and only asks
for icons/thumbnails of rows that are on screen, so big folders open fast."""

from PySide6.QtCore import QDir, QFileInfo, Qt
from PySide6.QtWidgets import QFileIconProvider, QFileSystemModel

from media_manager.ui.thumbnails import ThumbnailProvider, wants_thumbnail
from media_manager.utils import _KIND_NAMES, human_size

NAME, SIZE, KIND, MODIFIED = 0, 1, 2, 3


def kind_text(info) -> str:
    if info.isDir():
        return "Application" if info.isBundle() and info.suffix() == "app" else "Folder"
    suffix = info.suffix().lower()
    return _KIND_NAMES.get("." + suffix, f"{suffix.upper()} file" if suffix else "Document")


class CachedIcons(QFileIconProvider):
    """Qt asks for the icon and type of every file in a folder each time one of
    them changes. Files share one icon per type; folders and apps keep their own."""
    MAX_CACHED = 20_000

    def __init__(self):
        super().__init__()
        self._icons = {}

    def icon(self, info):
        if not isinstance(info, QFileInfo):
            return super().icon(info)
        if info.isDir():
            key = info.filePath()
        else:
            suffix = info.suffix().lower()
            key = (suffix, info.isSymLink(), not suffix and info.isExecutable())
        found = self._icons.get(key)
        if found is None:
            if len(self._icons) >= self.MAX_CACHED:
                self._icons.clear()
            found = self._icons[key] = super().icon(info)
        return found

    def type(self, info):
        return kind_text(info)


class FileModel(QFileSystemModel):
    def __init__(self, thumbnails: ThumbnailProvider, parent=None):
        super().__init__(parent)
        self.thumbnails = thumbnails
        self._icon_provider = CachedIcons()  # (the model doesn't keep it alive)
        self.setIconProvider(self._icon_provider)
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
                                            info.lastModified().toMSecsSinceEpoch())
                if icon is not None:
                    return icon
        elif role == Qt.ItemDataRole.DisplayRole and column == KIND:
            return kind_text(self.fileInfo(index))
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
