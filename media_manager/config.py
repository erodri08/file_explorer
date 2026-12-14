"""File-type groupings, external tool locations, and other constants."""

import os
import shutil
from typing import Optional

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".tiff", ".tif", ".heic", ".bmp", ".webp"}
EXIF_CAPABLE_EXTS = {".jpg", ".jpeg", ".tiff", ".tif"}
PNG_EXTS = {".png"}
VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".avi", ".mkv"}
AUDIO_EXTS = {".mp3", ".wav", ".flac", ".ogg", ".m4a"}
PDF_EXTS = {".pdf"}
DOCX_EXTS = {".docx"}
XLSX_EXTS = {".xlsx"}
PPTX_EXTS = {".pptx"}
OFFICE_EXTS = DOCX_EXTS | XLSX_EXTS | PPTX_EXTS

# Image formats we can convert between, and the file extension each one uses.
CONVERTIBLE_IMAGE_FORMATS = {
    "JPEG": ".jpg",
    "PNG": ".png",
    "TIFF": ".tiff",
    "BMP": ".bmp",
    "WEBP": ".webp",
}

LIST_THUMB_SIZE = (28, 28)
DETAIL_THUMB_SIZE = (220, 220)

# Apps launched from Finder get a minimal PATH (/usr/bin:/bin:/usr/sbin:/sbin),
# so Homebrew tools aren't found by a plain `which`. Look in the usual spots too.
_EXTRA_TOOL_DIRS = ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin")


def find_tool(name: str) -> Optional[str]:
    found = shutil.which(name)
    if found:
        return found
    for directory in _EXTRA_TOOL_DIRS:
        candidate = os.path.join(directory, name)
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


FFMPEG = find_tool("ffmpeg")
FFPROBE = find_tool("ffprobe")
PDFTOPPM = find_tool("pdftoppm")
SETFILE = find_tool("SetFile")

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
    HEIF_SUPPORTED = True
except ImportError:
    HEIF_SUPPORTED = False
