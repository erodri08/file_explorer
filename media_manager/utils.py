"""Small helpers shared across the app: file classification, sizes, and file dates."""

import datetime
import os
import subprocess
from pathlib import Path

from media_manager import config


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


def human_size(num_bytes: float) -> str:
    for unit in ["B", "KB", "MB", "GB"]:
        if num_bytes < 1024:
            return f"{num_bytes:.0f} {unit}" if unit == "B" else f"{num_bytes:.1f} {unit}"
        num_bytes /= 1024
    return f"{num_bytes:.1f} TB"


def get_filesystem_dates(path: Path):
    """Return (modified, created) datetimes for a file on disk."""
    stat = path.stat()
    modified = datetime.datetime.fromtimestamp(stat.st_mtime)
    created_ts = getattr(stat, "st_birthtime", stat.st_ctime)
    created = datetime.datetime.fromtimestamp(created_ts)
    return modified, created


def set_filesystem_dates(path: Path, when: datetime.datetime, set_created: bool = True):
    """Set the modified/accessed time, and the macOS 'created' date if SetFile is available."""
    ts = when.timestamp()
    os.utime(path, (ts, ts))
    if set_created and config.SETFILE:
        stamp = when.strftime("%m/%d/%Y %H:%M:%S")
        try:
            subprocess.run([config.SETFILE, "-d", stamp, str(path)], check=True,
                           capture_output=True, timeout=15)
        except Exception:
            pass
