"""macOS-specific file features: Finder tags, the 'created' date, Quick Look, Finder."""

import ctypes
import ctypes.util
import datetime
import os
import plistlib
import subprocess
import tempfile
from pathlib import Path
from typing import List, Optional

from media_manager import config

_libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
_libc.getxattr.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_void_p,
                           ctypes.c_size_t, ctypes.c_uint32, ctypes.c_int]
_libc.getxattr.restype = ctypes.c_ssize_t
_libc.setxattr.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_void_p,
                           ctypes.c_size_t, ctypes.c_uint32, ctypes.c_int]
_libc.setxattr.restype = ctypes.c_int
_libc.removexattr.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int]
_libc.removexattr.restype = ctypes.c_int
_libc.setattrlist.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_void_p,
                              ctypes.c_size_t, ctypes.c_ulong]
_libc.setattrlist.restype = ctypes.c_int

# ---------------- Finder tags ----------------

TAGS_ATTR = b"com.apple.metadata:_kMDItemUserTags"
XATTR_NOFOLLOW = 0x0001

# Finder's built-in tag colours (index stored after a newline in each tag).
TAG_COLORS = {"Gray": 1, "Green": 2, "Purple": 3, "Blue": 4, "Yellow": 5, "Red": 6, "Orange": 7}
TAG_COLOR_HEX = {1: "#8e8e93", 2: "#34c759", 3: "#af52de", 4: "#007aff",
                 5: "#ffcc00", 6: "#ff3b30", 7: "#ff9500"}


def _read_raw_tags(path: Path) -> List[str]:
    p = os.fsencode(str(path))
    size = _libc.getxattr(p, TAGS_ATTR, None, 0, 0, XATTR_NOFOLLOW)
    if size <= 0:
        return []
    buf = ctypes.create_string_buffer(size)
    if _libc.getxattr(p, TAGS_ATTR, buf, size, 0, XATTR_NOFOLLOW) <= 0:
        return []
    try:
        value = plistlib.loads(buf.raw)
    except Exception:
        return []
    return [str(t) for t in value] if isinstance(value, list) else []


def get_tags_with_colors(path: Path) -> List[tuple]:
    """Return [(name, color_index)] for the file's Finder tags."""
    result = []
    for raw in _read_raw_tags(path):
        name, _, color = raw.partition("\n")
        result.append((name, int(color) if color.isdigit() else 0))
    return result


def get_tags(path: Path) -> List[str]:
    return [name for name, _ in get_tags_with_colors(path)]


def set_tags(path: Path, names: List[str]):
    """Replace the file's Finder tags, keeping colours of tags it already had."""
    existing = dict(get_tags_with_colors(path))
    p = os.fsencode(str(path))
    clean = [n.strip() for n in names if n.strip()]
    if not clean:
        _libc.removexattr(p, TAGS_ATTR, XATTR_NOFOLLOW)
        return
    raw = []
    for name in clean:
        color = existing.get(name, TAG_COLORS.get(name, 0))
        raw.append(f"{name}\n{color}" if color else name)
    data = plistlib.dumps(raw, fmt=plistlib.FMT_BINARY)
    if _libc.setxattr(p, TAGS_ATTR, data, len(data), 0, XATTR_NOFOLLOW) != 0:
        err = ctypes.get_errno()
        raise OSError(err, f"Couldn't set tags: {os.strerror(err)}")


# ---------------- Created (birth) date ----------------

class _AttrList(ctypes.Structure):
    _fields_ = [("bitmapcount", ctypes.c_ushort), ("reserved", ctypes.c_uint16),
                ("commonattr", ctypes.c_uint32), ("volattr", ctypes.c_uint32),
                ("dirattr", ctypes.c_uint32), ("fileattr", ctypes.c_uint32),
                ("forkattr", ctypes.c_uint32)]


class _Timespec(ctypes.Structure):
    _fields_ = [("tv_sec", ctypes.c_long), ("tv_nsec", ctypes.c_long)]


_ATTR_BIT_MAP_COUNT = 5
_ATTR_CMN_CRTIME = 0x00000200


def set_created_date(path: Path, when: datetime.datetime):
    """Set the macOS 'Created' date. Uses setattrlist directly (no Xcode tools needed)."""
    attrs = _AttrList(bitmapcount=_ATTR_BIT_MAP_COUNT, commonattr=_ATTR_CMN_CRTIME)
    ts = when.timestamp()
    spec = _Timespec(int(ts), int((ts % 1) * 1e9))
    rc = _libc.setattrlist(os.fsencode(str(path)), ctypes.byref(attrs), ctypes.byref(spec),
                           ctypes.sizeof(spec), 0)
    if rc == 0:
        return
    if config.SETFILE:  # fall back to Apple's SetFile tool
        subprocess.run([config.SETFILE, "-d", when.strftime("%m/%d/%Y %H:%M:%S"), str(path)],
                       check=True, capture_output=True, timeout=15)
        return
    err = ctypes.get_errno()
    raise OSError(err, f"Couldn't set created date: {os.strerror(err)}")


# ---------------- Finder / Quick Look ----------------

def reveal_in_finder(path: Path):
    subprocess.Popen(["open", "-R", str(path)])


def quick_look(path: Path):
    subprocess.Popen(["qlmanage", "-p", str(path)],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def quicklook_thumbnail(path: Path, size: int = 256) -> Optional[bytes]:
    """Ask macOS to render a thumbnail (works for videos, PDFs, Office files, ...).
    Returns PNG bytes, or None."""
    with tempfile.TemporaryDirectory() as out_dir:
        try:
            subprocess.run(["qlmanage", "-t", "-s", str(size), "-o", out_dir, str(path)],
                           capture_output=True, timeout=15)
        except Exception:
            return None
        produced = Path(out_dir) / (path.name + ".png")
        if produced.exists():
            return produced.read_bytes()
    return None
