"""Small helpers shared across the app: file classification, sizes, and file dates."""

import datetime
from pathlib import Path

from media_manager import config

_KIND_NAMES = {
    ".jpg": "JPEG image", ".jpeg": "JPEG image", ".png": "PNG image", ".heic": "HEIC image",
    ".heif": "HEIF image", ".tif": "TIFF image", ".tiff": "TIFF image", ".gif": "GIF image",
    ".bmp": "BMP image", ".webp": "WebP image", ".svg": "SVG image",
    ".mp4": "MPEG-4 movie", ".mov": "QuickTime movie", ".m4v": "MPEG-4 movie",
    ".mkv": "Matroska video", ".avi": "AVI movie",
    ".mp3": "MP3 audio", ".wav": "WAV audio", ".aiff": "AIFF audio", ".aif": "AIFF audio",
    ".flac": "FLAC audio", ".ogg": "Ogg audio", ".opus": "Opus audio", ".m4a": "Apple MPEG-4 audio",
    ".pdf": "PDF document", ".docx": "Microsoft Word document",
    ".xlsx": "Microsoft Excel workbook", ".pptx": "Microsoft PowerPoint presentation",
    ".doc": "Microsoft Word 97 document", ".xls": "Microsoft Excel 97 workbook",
    ".txt": "Plain text", ".md": "Markdown text", ".rtf": "Rich Text document",
    ".csv": "CSV document", ".json": "JSON", ".html": "HTML document", ".py": "Python script",
    ".zip": "ZIP archive", ".dmg": "Disk image", ".app": "Application", ".pages": "Pages document",
    ".numbers": "Numbers spreadsheet", ".key": "Keynote presentation",
}


def file_kind(path: Path) -> str:
    """Classify a path as folder/image/video/audio/pdf/docx/xlsx/pptx/other."""
    if path.is_dir():
        return "folder"
    ext = path.suffix.lower()
    if ext in config.IMAGE_EXTS:
        return "image"
    if ext in config.VIDEO_EXTS:
        return "video"
    if ext in config.AUDIO_EXTS:
        return "audio"
    if ext in config.PDF_EXTS:
        return "pdf"
    if ext in config.DOCX_EXTS:
        return "docx"
    if ext in config.XLSX_EXTS:
        return "xlsx"
    if ext in config.PPTX_EXTS:
        return "pptx"
    return "other"


def kind_name(path: Path, is_dir: bool = None) -> str:
    """Finder-style 'Kind' text, e.g. 'JPEG image'."""
    if is_dir if is_dir is not None else path.is_dir():
        return "Application" if path.suffix.lower() == ".app" else "Folder"
    ext = path.suffix.lower()
    if ext in _KIND_NAMES:
        return _KIND_NAMES[ext]
    return f"{ext[1:].upper()} file" if ext else "Document"


def human_size(num_bytes: float) -> str:
    """Finder uses decimal units (1 KB = 1000 bytes)."""
    if num_bytes < 1000:
        return f"{num_bytes:.0f} bytes"
    for unit in ["KB", "MB", "GB", "TB"]:
        num_bytes /= 1000
        if num_bytes < 1000:
            return f"{num_bytes:.1f} {unit}"
    return f"{num_bytes:.1f} PB"


def file_signature(path: Path):
    """Differs whenever a file's contents, tags or dates change. None if it's missing."""
    try:
        st = path.stat()
    except OSError:
        return None
    return st.st_mtime_ns, st.st_size, st.st_ino, st.st_ctime_ns


def get_filesystem_dates(path: Path):
    """Return (modified, created) datetimes for a file on disk."""
    stat = path.stat()
    modified = datetime.datetime.fromtimestamp(int(stat.st_mtime))
    created_ts = getattr(stat, "st_birthtime", stat.st_ctime)
    created = datetime.datetime.fromtimestamp(int(created_ts))
    return modified, created
