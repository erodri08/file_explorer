"""Metadata handlers, one per file type, all sharing the BaseHandler interface."""

from pathlib import Path

from media_manager.handlers.audio import AudioHandler
from media_manager.handlers.base import (
    REMOVE_COVER, BaseHandler, FallbackHandler, FieldSpec,
)
from media_manager.handlers.documents import OfficeHandler, PdfHandler
from media_manager.handlers.images import (
    JpegHandler, PlainImageHandler, PngHandler, TiffHandler,
)
from media_manager.handlers.video import VideoHandler
from media_manager.utils import file_kind

_IMAGE_HANDLERS = {
    ".jpg": JpegHandler, ".jpeg": JpegHandler,
    ".tif": TiffHandler, ".tiff": TiffHandler,
    ".png": PngHandler,
}
_HANDLER_BY_KIND = {
    "audio": AudioHandler,
    "video": VideoHandler,
    "pdf": PdfHandler,
    "docx": OfficeHandler,
    "xlsx": OfficeHandler,
    "pptx": OfficeHandler,
}


def get_handler(path: Path) -> BaseHandler:
    """Pick the right handler for a file based on its type."""
    kind = file_kind(path)
    if kind == "image":
        return _IMAGE_HANDLERS.get(path.suffix.lower(), PlainImageHandler)(path)
    return _HANDLER_BY_KIND.get(kind, FallbackHandler)(path)


__all__ = ["BaseHandler", "FieldSpec", "REMOVE_COVER", "get_handler"]
