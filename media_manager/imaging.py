"""Image conversion and list thumbnails."""

import io
from pathlib import Path

from PIL import Image, ImageOps

from media_manager import config
from media_manager.handlers import get_handler


def convert_image(path: Path, target_format: str, output_path: Path):
    """Convert an image to another format, handling the common gotchas
    (alpha channels on formats that don't support them, EXIF orientation)."""
    if path.suffix.lower() == ".heic" and not config.HEIF_SUPPORTED:
        raise RuntimeError(
            "HEIC support isn't installed. Add it with:\n"
            "    pip install pillow-heif"
        )
    img = Image.open(path)
    img = ImageOps.exif_transpose(img)
    save_kwargs = {}
    if target_format == "JPEG":
        if img.mode in ("RGBA", "LA", "P"):
            rgba = img.convert("RGBA")
            background = Image.new("RGB", img.size, (255, 255, 255))
            background.paste(rgba, mask=rgba.split()[-1])
            img = background
        else:
            img = img.convert("RGB")
        save_kwargs["quality"] = 95
    elif target_format == "BMP":
        img = img.convert("RGB")
    img.save(output_path, format=target_format, **save_kwargs)


def get_list_thumbnail(path: Path):
    """Small preview image for the file list, reusing each handler's own
    preview()/cover-art logic so the list and the detail panel always agree."""
    try:
        handler = get_handler(path)
        img = handler.preview()
        if img is None and handler.supports_cover_art():
            cover = handler.get_cover_bytes()
            if cover:
                img = Image.open(io.BytesIO(cover))
        return img
    except Exception:
        return None
