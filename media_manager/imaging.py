"""Image conversion."""

from pathlib import Path

from PIL import Image, ImageOps

from media_manager import config


def convert_image(path: Path, target_format: str, output_path: Path):
    """Convert an image to another format, handling the common gotchas
    (alpha channels on formats that don't support them, EXIF orientation),
    and carrying the EXIF data (date taken, camera...) across where possible."""
    if target_format == "HEIC" or path.suffix.lower() in (".heic", ".heif"):
        if not config.HEIF_SUPPORTED:
            raise RuntimeError("HEIC support isn't installed (pip install pillow-heif).")
    img = Image.open(path)
    exif = img.getexif()
    img = ImageOps.exif_transpose(img)
    if exif:
        exif[0x0112] = 1  # orientation already applied
    save_kwargs = {}
    if target_format in ("JPEG", "BMP", "HEIC"):
        if img.mode in ("RGBA", "LA", "P", "PA"):
            rgba = img.convert("RGBA")
            background = Image.new("RGB", img.size, (255, 255, 255))
            background.paste(rgba, mask=rgba.split()[-1])
            img = background
        else:
            img = img.convert("RGB")
    if target_format in ("JPEG", "HEIC", "WEBP"):
        save_kwargs["quality"] = 95
    if target_format != "BMP" and exif:
        save_kwargs["exif"] = exif.tobytes()
    if img.info.get("icc_profile") and target_format != "BMP":
        save_kwargs["icc_profile"] = img.info["icc_profile"]
    img.save(output_path, format=target_format, **save_kwargs)
