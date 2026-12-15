"""File-type groupings, external tool locations, and other constants."""

import os
import shutil
from typing import Optional

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".tiff", ".tif", ".heic", ".heif",
              ".bmp", ".webp", ".gif"}
VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".avi", ".mkv"}
AUDIO_EXTS = {".mp3", ".wav", ".aiff", ".aif", ".flac", ".ogg", ".opus", ".m4a"}
PDF_EXTS = {".pdf"}
DOCX_EXTS = {".docx"}
XLSX_EXTS = {".xlsx"}
PPTX_EXTS = {".pptx"}

# Image formats we can convert between, and the file extension each one uses.
CONVERTIBLE_IMAGE_FORMATS = {
    "JPEG": ".jpg",
    "PNG": ".png",
    "TIFF": ".tiff",
    "HEIC": ".heic",
    "WEBP": ".webp",
    "BMP": ".bmp",
}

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
SETFILE = find_tool("SetFile")

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
    HEIF_SUPPORTED = True
except ImportError:
    HEIF_SUPPORTED = False
