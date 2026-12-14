"""Metadata handlers, one per file type, all sharing the BaseHandler interface."""

from pathlib import Path

from media_manager import config
from media_manager.handlers.audio import AudioHandler
from media_manager.handlers.base import BaseHandler, FallbackHandler, FieldSpec
from media_manager.handlers.documents import DocxHandler, PdfHandler, PptxHandler, XlsxHandler
from media_manager.handlers.images import ExifImageHandler, PlainImageHandler, PngImageHandler
from media_manager.handlers.video import VideoHandler
from media_manager.utils import file_kind

_HANDLER_BY_KIND = {
    "audio": AudioHandler,
    "video": VideoHandler,
    "pdf": PdfHandler,
    "docx": DocxHandler,
    "xlsx": XlsxHandler,
    "pptx": PptxHandler,
}


def get_handler(path: Path) -> BaseHandler:
    """Pick the right handler for a file based on its type."""
    kind = file_kind(path)
    if kind == "image":
        ext = path.suffix.lower()
        if ext in config.EXIF_CAPABLE_EXTS:
            return ExifImageHandler(path)
        if ext in config.PNG_EXTS:
            return PngImageHandler(path)
        return PlainImageHandler(path)
    return _HANDLER_BY_KIND.get(kind, FallbackHandler)(path)


__all__ = ["BaseHandler", "FieldSpec", "get_handler"]
