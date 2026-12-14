"""Photo handlers: EXIF (JPEG/TIFF), PNG text chunks, and plain images."""

import datetime

import piexif
from PIL import Image, ImageOps
from PIL.PngImagePlugin import PngInfo

from media_manager.handlers.base import BaseHandler, FieldSpec


class ExifImageHandler(BaseHandler):
    """JPEG/TIFF: full EXIF read/write."""

    FIELDS = [
        ("make", "Camera Make", piexif.ImageIFD.Make),
        ("model", "Camera Model", piexif.ImageIFD.Model),
        ("artist", "Photographer", piexif.ImageIFD.Artist),
        ("copyright", "Copyright", piexif.ImageIFD.Copyright),
        ("description", "Description", piexif.ImageIFD.ImageDescription),
    ]

    def _load_exif(self):
        try:
            return piexif.load(str(self.path))
        except Exception:
            return {"0th": {}, "Exif": {}, "GPS": {}, "1st": {}}

    def preview(self):
        try:
            return ImageOps.exif_transpose(Image.open(self.path))
        except Exception:
            return None

    def preview_placeholder(self):
        return "Preview\nunavailable"

    def supports_embedded_date(self):
        return True

    def get_embedded_date(self):
        exif_dict = self._load_exif()
        raw = exif_dict.get("Exif", {}).get(piexif.ExifIFD.DateTimeOriginal)
        if not raw:
            raw = exif_dict.get("0th", {}).get(piexif.ImageIFD.DateTime)
        if not raw:
            return None
        text = raw.decode() if isinstance(raw, bytes) else raw
        try:
            return datetime.datetime.strptime(text, "%Y:%m:%d %H:%M:%S")
        except ValueError:
            return None

    def fields(self):
        zeroth = self._load_exif().get("0th", {})
        result = []
        for key, label, tag in self.FIELDS:
            raw = zeroth.get(tag, b"")
            text = raw.decode(errors="ignore") if isinstance(raw, bytes) else str(raw)
            result.append(FieldSpec(key, label, text.strip("\x00")))
        return result

    def save(self, values, date, cover_path=None):
        exif_dict = self._load_exif()
        exif_dict.setdefault("Exif", {})
        exif_dict.setdefault("0th", {})
        if date is not None:
            stamp = date.strftime("%Y:%m:%d %H:%M:%S").encode()
            exif_dict["Exif"][piexif.ExifIFD.DateTimeOriginal] = stamp
            exif_dict["Exif"][piexif.ExifIFD.DateTimeDigitized] = stamp
            exif_dict["0th"][piexif.ImageIFD.DateTime] = stamp
        for key, _label, tag in self.FIELDS:
            if key in values:
                exif_dict["0th"][tag] = values[key].encode()
        piexif.insert(piexif.dump(exif_dict), str(self.path))


class PngImageHandler(BaseHandler):
    """PNG: text chunk metadata (no EXIF date)."""

    TEXT_KEYS = {
        "title": "Title", "author": "Author",
        "description": "Description", "copyright": "Copyright",
    }

    def preview(self):
        try:
            return Image.open(self.path)
        except Exception:
            return None

    def embedded_date_note(self):
        return "PNG files don't store a date internally — only the file's date on disk will change."

    def fields(self):
        try:
            text = getattr(Image.open(self.path), "text", {}) or {}
        except Exception:
            text = {}
        return [FieldSpec(key, label, text.get(label, text.get(key, "")))
                for key, label in self.TEXT_KEYS.items()]

    def save(self, values, date, cover_path=None):
        img = Image.open(self.path)
        info = PngInfo()
        for key, label in self.TEXT_KEYS.items():
            val = values.get(key, "")
            if val:
                info.add_text(label, val)
        img.save(self.path, pnginfo=info)


class PlainImageHandler(BaseHandler):
    """Any other image format (BMP, HEIC, WEBP, ...): no metadata support."""

    def preview(self):
        try:
            return Image.open(self.path)
        except Exception:
            return None

    def embedded_date_note(self):
        return ("This image format doesn't support embedded metadata — "
                "only the file's date on disk will change.")
