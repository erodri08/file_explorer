"""Photo handlers.

JPEG  : EXIF written losslessly (piexif inserts it without re-encoding).
TIFF  : EXIF written by re-saving with Pillow (lossless).
PNG   : text chunks + EXIF chunk, re-saved with Pillow (lossless).
Others: (HEIC, WEBP, BMP) previews only — re-saving them would lose quality.
"""

import datetime
from fractions import Fraction

import piexif
import piexif.helper
from PIL import Image, ImageOps
from PIL.PngImagePlugin import PngInfo

from media_manager.handlers.base import BaseHandler, FieldSpec

I = piexif.ImageIFD
E = piexif.ExifIFD
G = piexif.GPSIFD

# (key, label, ifd, tag, encoding) — "ascii", "xp" (Windows UTF-16), "int", "user_comment"
EXIF_FIELDS = [
    ("title", "Title", "0th", I.XPTitle, "xp"),
    ("description", "Description", "0th", I.ImageDescription, "ascii"),
    ("subject", "Subject", "0th", I.XPSubject, "xp"),
    ("keywords", "Keywords", "0th", I.XPKeywords, "xp"),
    ("comment", "Comment", "Exif", E.UserComment, "user_comment"),
    ("rating", "Rating (0–5)", "0th", I.Rating, "int"),
    ("artist", "Photographer", "0th", I.Artist, "ascii"),
    ("copyright", "Copyright", "0th", I.Copyright, "ascii"),
    ("owner", "Camera Owner", "Exif", E.CameraOwnerName, "ascii"),
    ("make", "Camera Make", "0th", I.Make, "ascii"),
    ("model", "Camera Model", "0th", I.Model, "ascii"),
    ("serial", "Camera Serial #", "Exif", E.BodySerialNumber, "ascii"),
    ("lens_make", "Lens Make", "Exif", E.LensMake, "ascii"),
    ("lens_model", "Lens Model", "Exif", E.LensModel, "ascii"),
    ("software", "Software", "0th", I.Software, "ascii"),
]
GPS_FIELDS = [
    ("gps_lat", "Latitude", "e.g. 40.7128 (negative = South)"),
    ("gps_lon", "Longitude", "e.g. -74.0060 (negative = West)"),
    ("gps_alt", "Altitude (m)", "e.g. 12.5"),
]


# ---------------- EXIF value helpers ----------------

def _decode(raw, encoding) -> str:
    if raw is None or raw == b"":
        return ""
    try:
        if encoding == "xp":
            return bytes(raw).decode("utf-16-le").rstrip("\x00")
        if encoding == "user_comment":
            return piexif.helper.UserComment.load(raw)
        if encoding == "int":
            return str(raw)
        text = raw.decode("utf-8", errors="ignore") if isinstance(raw, bytes) else str(raw)
        return text.strip("\x00").strip()
    except Exception:
        return ""


def _encode(text, encoding):
    if encoding == "xp":
        return tuple((text + "\x00").encode("utf-16-le"))
    if encoding == "user_comment":
        return piexif.helper.UserComment.dump(text, encoding="unicode")
    if encoding == "int":
        return max(0, min(5, int(text)))
    return text.encode("utf-8")


def _rational_to_float(r) -> float:
    return r[0] / r[1] if r[1] else 0.0


def _float_to_rational(value: float, max_den=10000):
    f = Fraction(value).limit_denominator(max_den)
    return (f.numerator, f.denominator)


def _dms_to_decimal(dms, ref) -> float:
    d, m, s = (_rational_to_float(x) for x in dms)
    value = d + m / 60 + s / 3600
    ref = ref.decode() if isinstance(ref, bytes) else ref
    return -value if ref in ("S", "W") else value


def _decimal_to_dms(value: float):
    value = abs(value)
    d = int(value)
    m = int((value - d) * 60)
    s = (value - d - m / 60) * 3600
    return ((d, 1), (m, 1), _float_to_rational(s, 1000))


def _empty_exif():
    return {"0th": {}, "Exif": {}, "GPS": {}, "1st": {}, "thumbnail": None}


def _sanitize(exif_dict):
    """Work around values some cameras write that piexif can't dump back."""
    exif = exif_dict.get("Exif", {})
    if isinstance(exif.get(E.SceneType), int):
        exif[E.SceneType] = bytes([exif[E.SceneType]])
    for ifd in ("0th", "Exif", "GPS", "1st"):
        section = exif_dict.get(ifd) or {}
        for tag in list(section):
            if tag not in piexif.TAGS.get("Image" if ifd in ("0th", "1st") else ifd, {}):
                del section[tag]  # unknown/private tags often fail to re-encode
    return exif_dict


class _ExifMixin(BaseHandler):
    """Shared EXIF field/date/info logic; subclasses load and store the EXIF dict."""

    def _load_exif(self) -> dict:
        raise NotImplementedError

    def _store_exif(self, exif_bytes: bytes, values):
        raise NotImplementedError

    def preview(self):
        try:
            return ImageOps.exif_transpose(Image.open(self.path))
        except Exception:
            return None

    def supports_embedded_date(self):
        return True

    def embedded_date_label(self):
        return "Date Taken"

    def get_embedded_date(self):
        exif = self._load_exif()
        raw = exif.get("Exif", {}).get(E.DateTimeOriginal) or exif.get("0th", {}).get(I.DateTime)
        if not raw:
            return None
        text = raw.decode(errors="ignore") if isinstance(raw, bytes) else raw
        try:
            return datetime.datetime.strptime(text.strip("\x00").strip(), "%Y:%m:%d %H:%M:%S")
        except ValueError:
            return None

    def fields(self):
        exif = self._load_exif()
        result = [FieldSpec(key, label, _decode(exif.get(ifd, {}).get(tag), enc),
                            multiline=key in ("description", "comment"))
                  for key, label, ifd, tag, enc in EXIF_FIELDS]
        gps = exif.get("GPS", {})
        lat = lon = alt = ""
        try:
            if G.GPSLatitude in gps:
                lat = f"{_dms_to_decimal(gps[G.GPSLatitude], gps.get(G.GPSLatitudeRef, b'N')):.6f}"
            if G.GPSLongitude in gps:
                lon = f"{_dms_to_decimal(gps[G.GPSLongitude], gps.get(G.GPSLongitudeRef, b'E')):.6f}"
            if G.GPSAltitude in gps:
                a = _rational_to_float(gps[G.GPSAltitude])
                alt = f"{-a if gps.get(G.GPSAltitudeRef) == 1 else a:g}"
        except Exception:
            pass
        for (key, label, hint), value in zip(GPS_FIELDS, (lat, lon, alt)):
            result.append(FieldSpec(key, label, value, placeholder=hint))
        return result

    def info(self):
        rows = []
        try:
            with Image.open(self.path) as img:
                rows.append(("Dimensions", f"{img.width} × {img.height}"))
                rows.append(("Color Mode", img.mode))
        except Exception:
            pass
        exif = self._load_exif().get("Exif", {})
        if E.ExposureTime in exif:
            n, d = exif[E.ExposureTime]
            rows.append(("Exposure", f"{n}/{d} s" if n and d and n < d else f"{n / d:g} s"))
        if E.FNumber in exif:
            rows.append(("Aperture", f"ƒ/{_rational_to_float(exif[E.FNumber]):g}"))
        if E.ISOSpeedRatings in exif:
            iso = exif[E.ISOSpeedRatings]
            rows.append(("ISO", str(iso[0] if isinstance(iso, tuple) else iso)))
        if E.FocalLength in exif:
            rows.append(("Focal Length", f"{_rational_to_float(exif[E.FocalLength]):g} mm"))
        return rows

    def save(self, values, date, cover=None):
        exif = _sanitize(self._load_exif())
        for ifd in ("0th", "Exif", "GPS"):
            exif.setdefault(ifd, {})
        if date is not None:
            stamp = date.strftime("%Y:%m:%d %H:%M:%S").encode()
            exif["Exif"][E.DateTimeOriginal] = stamp
            exif["Exif"][E.DateTimeDigitized] = stamp
            exif["0th"][I.DateTime] = stamp

        for key, label, ifd, tag, enc in EXIF_FIELDS:
            if key not in values:
                continue
            text = values[key].strip()
            if not text:
                exif[ifd].pop(tag, None)
                continue
            try:
                exif[ifd][tag] = _encode(text, enc)
            except ValueError:
                raise ValueError(f"{label} must be a whole number between 0 and 5.")

        self._apply_gps(exif["GPS"], values)
        self._store_exif(piexif.dump(exif), values)

    @staticmethod
    def _apply_gps(gps, values):
        if not any(k in values for k, _, _ in GPS_FIELDS):
            return
        try:
            lat = values.get("gps_lat", "").strip()
            lon = values.get("gps_lon", "").strip()
            alt = values.get("gps_alt", "").strip()
            for tag in (G.GPSLatitude, G.GPSLatitudeRef, G.GPSLongitude, G.GPSLongitudeRef):
                gps.pop(tag, None)
            if lat:
                v = float(lat)
                gps[G.GPSLatitude] = _decimal_to_dms(v)
                gps[G.GPSLatitudeRef] = b"S" if v < 0 else b"N"
            if lon:
                v = float(lon)
                gps[G.GPSLongitude] = _decimal_to_dms(v)
                gps[G.GPSLongitudeRef] = b"W" if v < 0 else b"E"
            gps.pop(G.GPSAltitude, None)
            gps.pop(G.GPSAltitudeRef, None)
            if alt:
                v = float(alt)
                gps[G.GPSAltitude] = _float_to_rational(abs(v), 100)
                gps[G.GPSAltitudeRef] = 1 if v < 0 else 0
            if gps and G.GPSVersionID not in gps:
                gps[G.GPSVersionID] = (2, 2, 0, 0)
        except ValueError:
            raise ValueError("GPS values must be numbers, e.g. 40.7128 and -74.0060.")


class JpegHandler(_ExifMixin):
    def _load_exif(self):
        try:
            return piexif.load(str(self.path))
        except Exception:
            return _empty_exif()

    def _store_exif(self, exif_bytes, values):
        piexif.insert(exif_bytes, str(self.path))


class TiffHandler(_ExifMixin):
    def _load_exif(self):
        try:
            return piexif.load(str(self.path))
        except Exception:
            return _empty_exif()

    def _store_exif(self, exif_bytes, values):
        with Image.open(self.path) as img:
            img.load()
            kwargs = {"exif": exif_bytes}
            for key in ("compression", "dpi", "icc_profile"):
                if img.info.get(key):
                    kwargs[key] = img.info[key]
            img.save(self.path, format="TIFF", **kwargs)


class PngHandler(_ExifMixin):
    """PNG: standard text chunks plus an EXIF chunk for the date and camera fields."""

    TEXT_FIELDS = [
        ("png_title", "Title"), ("png_author", "Author"), ("png_description", "Description"),
        ("png_copyright", "Copyright"), ("png_comment", "Comment"), ("png_source", "Source"),
        ("png_software", "Software"), ("png_disclaimer", "Disclaimer"), ("png_warning", "Warning"),
    ]

    def _load_exif(self):
        try:
            with Image.open(self.path) as img:
                raw = img.info.get("exif")
            return piexif.load(raw) if raw else _empty_exif()
        except Exception:
            return _empty_exif()

    def _text_chunks(self):
        try:
            with Image.open(self.path) as img:
                return dict(getattr(img, "text", {}) or {})
        except Exception:
            return {}

    def fields(self):
        text = self._text_chunks()
        chunk_fields = [FieldSpec(key, label, text.get(label, ""),
                                  multiline=label in ("Description", "Comment"))
                        for key, label in self.TEXT_FIELDS]
        # EXIF title/description duplicate the PNG text chunks; keep only the camera/GPS ones.
        exif_fields = [f for f in super().fields()
                       if f.key not in ("title", "description", "comment", "subject")]
        return chunk_fields + exif_fields

    def _store_exif(self, exif_bytes, values):
        text = self._text_chunks()
        for key, label in self.TEXT_FIELDS:
            if key in values:
                if values[key].strip():
                    text[label] = values[key]
                else:
                    text.pop(label, None)
        info = PngInfo()
        for label, val in text.items():
            info.add_itxt(label, val) if any(ord(c) > 255 for c in val) else info.add_text(label, val)
        with Image.open(self.path) as img:
            img.load()
            kwargs = {"pnginfo": info, "exif": exif_bytes}
            for key in ("dpi", "icc_profile", "transparency"):
                if img.info.get(key) is not None:
                    kwargs[key] = img.info[key]
            img.save(self.path, format="PNG", **kwargs)


class PlainImageHandler(BaseHandler):
    """HEIC, WEBP, BMP...: preview and file dates only."""

    def preview(self):
        try:
            return ImageOps.exif_transpose(Image.open(self.path))
        except Exception:
            return None

    def info(self):
        try:
            with Image.open(self.path) as img:
                return [("Dimensions", f"{img.width} × {img.height}"), ("Color Mode", img.mode)]
        except Exception:
            return []

    def embedded_date_note(self):
        return ("Editing this format's built-in metadata would mean re-compressing the "
                "photo, so only its Finder tags and file dates can be changed. "
                "Convert it to JPEG to edit everything.")
