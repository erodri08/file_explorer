"""Background thumbnail generation with an in-memory cache.

Only items the views actually draw request a thumbnail, newest requests run
first (so scrolling stays snappy), and leaving a folder cancels its queue.
"""

import io
from collections import OrderedDict
from pathlib import Path
from typing import Optional

from PIL import Image, ImageOps
from PySide6.QtCore import QObject, QRunnable, QSize, Qt, QThread, QThreadPool, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QImageReader, QPainter, QPixmap

from media_manager import config, macos
from media_manager.handlers.audio import AudioHandler

QUICKLOOK_EXTS = (config.VIDEO_EXTS | config.PDF_EXTS | config.DOCX_EXTS | config.XLSX_EXTS
                  | config.PPTX_EXTS | {".pages", ".key", ".numbers", ".rtf", ".txt", ".md",
                                        ".csv", ".svg", ".epub"})
THUMB_EXTS = config.IMAGE_EXTS | config.AUDIO_EXTS | QUICKLOOK_EXTS


def wants_thumbnail(suffix: str) -> bool:
    return ("." + suffix.lower()) in THUMB_EXTS


def _pil_to_qimage(img: Image.Image) -> QImage:
    img = img.convert("RGBA")
    data = img.tobytes("raw", "RGBA")
    return QImage(data, img.width, img.height, img.width * 4, QImage.Format.Format_RGBA8888).copy()


def _with_border(image: QImage) -> QImage:
    """Finder outlines document thumbnails so white pages stay visible."""
    image = image.convertToFormat(QImage.Format.Format_ARGB32)
    painter = QPainter(image)
    painter.setPen(QColor(0, 0, 0, 60))
    painter.drawRect(0, 0, image.width() - 1, image.height() - 1)
    painter.end()
    return image


def make_thumbnail(path: Path, size: int) -> Optional[QImage]:
    """Render a thumbnail no bigger than size×size. Safe to call from worker threads."""
    ext = path.suffix.lower()
    try:
        if ext in config.IMAGE_EXTS:
            reader = QImageReader(str(path))
            reader.setAutoTransform(True)
            full = reader.size()
            if full.isValid() and (full.width() > size or full.height() > size):
                reader.setScaledSize(full.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio))
            image = reader.read()
            if not image.isNull():
                return image
            with Image.open(path) as im:  # Pillow fallback (e.g. unusual TIFFs)
                im.draft("RGB", (size, size))
                im = ImageOps.exif_transpose(im)
                im.thumbnail((size, size))
                return _pil_to_qimage(im)
        if ext in config.AUDIO_EXTS:
            data = AudioHandler(path).get_cover_bytes()
            if data:
                image = QImage.fromData(data)
                return image.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                                    Qt.TransformationMode.SmoothTransformation)
            return None
        if ext in QUICKLOOK_EXTS:
            data = macos.quicklook_thumbnail(path, size)
            if data:
                image = QImage.fromData(data)
                if image.isNull():
                    return None
                return image if ext in config.VIDEO_EXTS else _with_border(image)
    except Exception:
        pass
    return None


class _Signals(QObject):
    done = Signal(object, QImage)  # key, image (null if none)


class _Job(QRunnable):
    def __init__(self, key, size, signals):
        super().__init__()
        self.key, self.size, self.signals = key, size, signals

    def run(self):
        image = make_thumbnail(Path(self.key[0]), self.size)
        self.signals.done.emit(self.key, image if image is not None else QImage())


class ThumbnailProvider(QObject):
    ready = Signal(str)  # path whose thumbnail just became available

    def __init__(self, size: int = 256, max_cached: int = 2000):
        super().__init__()
        self.size = size
        self.max_cached = max_cached
        self._cache: "OrderedDict[tuple, QIcon]" = OrderedDict()
        self._failed = set()
        self._pending = set()
        self._priority = 0
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(max(2, QThread.idealThreadCount() // 2))
        self._signals = _Signals()
        self._signals.done.connect(self._on_done)

    def icon(self, path: str, mtime: int) -> Optional[QIcon]:
        key = (path, mtime)
        cached = self._cache.get(key)
        if cached is not None:
            self._cache.move_to_end(key)
            return cached
        if key not in self._failed and key not in self._pending:
            self._pending.add(key)
            self._priority = (self._priority + 1) % 1_000_000
            self._pool.start(_Job(key, self.size, self._signals), self._priority)  # newest first
        return None

    def cancel_pending(self):
        """Drop queued (not yet started) work, e.g. when leaving a folder."""
        self._pool.clear()
        self._pending.clear()

    def clear(self):
        self.cancel_pending()
        self._cache.clear()
        self._failed.clear()

    def _on_done(self, key, image: QImage):
        self._pending.discard(key)
        if image.isNull():
            self._failed.add(key)
            return
        self._cache[key] = QIcon(QPixmap.fromImage(image))
        while len(self._cache) > self.max_cached:
            self._cache.popitem(last=False)
        self.ready.emit(key[0])
