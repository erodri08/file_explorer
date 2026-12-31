"""Audio handler: MP3 / WAV / AIFF / FLAC / OGG / Opus / M4A tags and cover art."""

import base64
import functools
import io
import os

import mutagen
from mutagen.aiff import AIFF
from mutagen.flac import FLAC, Picture
from mutagen.id3 import (
    APIC, COMM, ID3, TALB, TBPM, TCOM, TCON, TCOP, TDRC, TENC, TIT1, TIT2, TIT3, TPE1,
    TPE2, TPOS, TPUB, TRCK, TSRC, USLT, ID3NoHeaderError,
)
from mutagen.mp4 import MP4, MP4Cover, MP4FreeForm
from mutagen.oggopus import OggOpus
from mutagen.oggvorbis import OggVorbis
from mutagen.wave import WAVE
from PIL import Image, ImageOps

from media_manager.handlers.base import (
    REMOVE_COVER, BaseHandler, FieldSpec, format_duration,
)

COMMON_FIELDS = [
    ("title", "Title"), ("subtitle", "Subtitle"), ("artist", "Artist"),
    ("albumartist", "Album Artist"), ("album", "Album"), ("year", "Year"),
    ("genre", "Genre"), ("track", "Track #"), ("disc", "Disc #"), ("composer", "Composer"),
    ("grouping", "Grouping"), ("bpm", "BPM"), ("publisher", "Publisher / Label"),
    ("copyright", "Copyright"), ("isrc", "ISRC"), ("encodedby", "Encoded By"),
    ("comment", "Comment"), ("lyrics", "Lyrics"),
]
MULTILINE = {"comment", "lyrics"}

ID3_FRAMES = {
    "title": TIT2, "subtitle": TIT3, "artist": TPE1, "albumartist": TPE2, "album": TALB,
    "year": TDRC, "genre": TCON, "track": TRCK, "disc": TPOS, "composer": TCOM,
    "grouping": TIT1, "bpm": TBPM, "publisher": TPUB, "copyright": TCOP, "isrc": TSRC,
    "encodedby": TENC,
}

VORBIS_KEYS = {
    "title": "title", "subtitle": "subtitle", "artist": "artist", "albumartist": "albumartist",
    "album": "album", "year": "date", "genre": "genre", "track": "tracknumber",
    "disc": "discnumber", "composer": "composer", "grouping": "grouping", "bpm": "bpm",
    "publisher": "organization", "copyright": "copyright", "isrc": "isrc",
    "encodedby": "encodedby", "comment": "comment", "lyrics": "lyrics",
}

MP4_ATOMS = {
    "title": "\xa9nam", "artist": "\xa9ART", "albumartist": "aART", "album": "\xa9alb",
    "year": "\xa9day", "genre": "\xa9gen", "composer": "\xa9wrt", "grouping": "\xa9grp",
    "copyright": "cprt", "encodedby": "\xa9too", "comment": "\xa9cmt", "lyrics": "\xa9lyr",
}
MP4_FREEFORM = {
    "subtitle": "----:com.apple.iTunes:SUBTITLE",
    "publisher": "----:com.apple.iTunes:LABEL",
    "isrc": "----:com.apple.iTunes:ISRC",
}

ID3_EXTS = {".mp3", ".wav", ".aiff", ".aif"}
VORBIS_EXTS = {".flac", ".ogg", ".opus"}


def _pair_to_text(pair) -> str:
    num, total = pair
    return f"{num}/{total}" if total else (str(num) if num else "")


def _text_to_pair(text):
    num, _, total = text.partition("/")
    return (_mp4_int(num), _mp4_int(total) if total.strip() else 0)


def _mp4_int(text) -> int:
    number = int(text)
    if not 0 <= number <= 65535:
        raise ValueError("out of range")
    return number


def _parse_mp4_numbers(values) -> dict:
    """M4A stores these as numbers: {atom: value, or None to delete it}."""
    try:
        result = {atom: [_text_to_pair(values[key])] if values[key].strip() else None
                  for key, atom in (("track", "trkn"), ("disc", "disk")) if key in values}
        if "bpm" in values:
            result["tmpo"] = [_mp4_int(values["bpm"])] if values["bpm"].strip() else None
    except ValueError:
        raise ValueError("Track #, Disc # and BPM must be numbers (e.g. 3 or 3/12).")
    return result


@functools.lru_cache(maxsize=1)
def _cover_jpeg(path: str, _mtime: int) -> bytes:
    """The image as an embeddable JPEG (cached: a batch edit reuses one image)."""
    img = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    img.thumbnail((1400, 1400))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


class AudioHandler(BaseHandler):
    """Normalizes tag editing across audio formats behind one interface."""

    def __init__(self, path):
        super().__init__(path)
        self.ext = path.suffix.lower()

    def supports_cover_art(self):
        return True

    def embedded_date_note(self):
        return "Audio files store only a year — edit it in the Year field below."

    def _open_vorbis(self):
        return {".flac": FLAC, ".ogg": OggVorbis, ".opus": OggOpus}[self.ext](str(self.path))

    def _open_id3_container(self):
        """Return (container_or_None, tags) for ID3-tagged formats."""
        if self.ext == ".mp3":
            try:
                return None, ID3(str(self.path))
            except ID3NoHeaderError:
                return None, ID3()
        container = WAVE(str(self.path)) if self.ext == ".wav" else AIFF(str(self.path))
        if container.tags is None:
            container.add_tags()
        return container, container.tags

    # ---------------- reading ----------------

    def fields(self):
        try:
            if self.ext in ID3_EXTS:
                values = self._read_id3()
            elif self.ext in VORBIS_EXTS:
                values = self._read_vorbis()
            elif self.ext == ".m4a":
                values = self._read_mp4()
            else:
                values = {}
        except Exception:
            values = {}
        return [FieldSpec(key, label, values.get(key, ""), multiline=key in MULTILINE)
                for key, label in COMMON_FIELDS]

    def _read_id3(self):
        _container, tags = self._open_id3_container()
        values = {}
        for key, cls in ID3_FRAMES.items():
            frame = tags.get(cls.__name__)
            values[key] = str(frame.text[0]) if frame and frame.text else ""
        for prefix, key in (("COMM", "comment"), ("USLT", "lyrics")):
            for frame_key in tags.keys():
                if frame_key.startswith(prefix):
                    text = tags[frame_key].text  # COMM: list of strings; USLT: one string
                    if isinstance(text, list):
                        text = text[0] if text else ""
                    values[key] = str(text or "")
                    break
        return values

    def _read_vorbis(self):
        audio = self._open_vorbis()
        return {key: (audio.get(vkey) or [""])[0] for key, vkey in VORBIS_KEYS.items()}

    def _read_mp4(self):
        audio = MP4(str(self.path))
        tags = audio.tags or {}
        values = {key: str(tags[atom][0]) if tags.get(atom) else ""
                  for key, atom in MP4_ATOMS.items()}
        for key, atom in MP4_FREEFORM.items():
            values[key] = bytes(tags[atom][0]).decode("utf-8", "ignore") if tags.get(atom) else ""
        values["track"] = _pair_to_text(tags["trkn"][0]) if tags.get("trkn") else ""
        values["disc"] = _pair_to_text(tags["disk"][0]) if tags.get("disk") else ""
        values["bpm"] = str(tags["tmpo"][0]) if tags.get("tmpo") else ""
        return values

    def info(self):
        try:
            info = mutagen.File(str(self.path)).info
        except Exception:
            return []
        rows = [("Duration", format_duration(info.length))]
        if getattr(info, "bitrate", 0):
            rows.append(("Bit Rate", f"{info.bitrate // 1000} kbps"))
        if getattr(info, "sample_rate", 0):
            rows.append(("Sample Rate", f"{info.sample_rate / 1000:g} kHz"))
        if getattr(info, "channels", 0):
            rows.append(("Channels", {1: "Mono", 2: "Stereo"}.get(info.channels,
                                                                  str(info.channels))))
        if getattr(info, "bits_per_sample", 0):
            rows.append(("Bit Depth", f"{info.bits_per_sample}-bit"))
        return rows

    def get_cover_bytes(self):
        try:
            if self.ext in ID3_EXTS:
                _container, tags = self._open_id3_container()
                for key in tags.keys():
                    if key.startswith("APIC"):
                        return tags[key].data
            elif self.ext == ".flac":
                audio = FLAC(str(self.path))
                if audio.pictures:
                    return audio.pictures[0].data
            elif self.ext in VORBIS_EXTS:
                blocks = self._open_vorbis().get("metadata_block_picture")
                if blocks:
                    return Picture(base64.b64decode(blocks[0])).data
            elif self.ext == ".m4a":
                covers = (MP4(str(self.path)).tags or {}).get("covr")
                if covers:
                    return bytes(covers[0])
        except Exception:
            pass
        return None

    # ---------------- writing ----------------

    def validate(self, values):
        if self.ext == ".m4a":
            _parse_mp4_numbers(values)

    def save(self, values, date, cover=None):
        cover_bytes = None
        if cover is not None and cover != REMOVE_COVER:
            cover_bytes = _cover_jpeg(str(cover), os.stat(cover).st_mtime_ns)
        remove_cover = cover == REMOVE_COVER

        if self.ext in ID3_EXTS:
            self._save_id3(values, cover_bytes, remove_cover)
        elif self.ext in VORBIS_EXTS:
            self._save_vorbis(values, cover_bytes, remove_cover)
        elif self.ext == ".m4a":
            self._save_mp4(values, cover_bytes, remove_cover)

    def _save_id3(self, values, cover_bytes, remove_cover):
        container, tags = self._open_id3_container()
        for key, cls in ID3_FRAMES.items():
            if key not in values:
                continue
            if values[key]:
                tags.setall(cls.__name__, [cls(encoding=3, text=values[key])])
            else:
                tags.delall(cls.__name__)
        if "comment" in values:
            tags.delall("COMM")
            if values["comment"]:
                tags.add(COMM(encoding=3, lang="eng", desc="", text=values["comment"]))
        if "lyrics" in values:
            tags.delall("USLT")
            if values["lyrics"]:
                tags.add(USLT(encoding=3, lang="eng", desc="", text=values["lyrics"]))
        if cover_bytes is not None or remove_cover:
            tags.delall("APIC")
        if cover_bytes is not None:
            tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=cover_bytes))

        if container is None:
            tags.save(str(self.path), v2_version=3)
        else:
            container.save()

    def _save_vorbis(self, values, cover_bytes, remove_cover):
        audio = self._open_vorbis()
        for key, vorbis_key in VORBIS_KEYS.items():
            if key not in values:
                continue
            if values[key]:
                audio[vorbis_key] = [values[key]]
            elif vorbis_key in audio:
                del audio[vorbis_key]

        if remove_cover or cover_bytes is not None:
            if self.ext == ".flac":
                audio.clear_pictures()
            elif "metadata_block_picture" in audio:
                del audio["metadata_block_picture"]
        if cover_bytes is not None:
            pic = Picture()
            pic.data, pic.type, pic.mime = cover_bytes, 3, "image/jpeg"
            if self.ext == ".flac":
                audio.add_picture(pic)
            else:
                audio["metadata_block_picture"] = [base64.b64encode(pic.write()).decode("ascii")]
        audio.save()

    def _save_mp4(self, values, cover_bytes, remove_cover):
        audio = MP4(str(self.path))
        if audio.tags is None:
            audio.add_tags()
        tags = audio.tags

        def put(atom, value):
            if value:
                tags[atom] = value
            elif atom in tags:
                del tags[atom]

        for key, atom in MP4_ATOMS.items():
            if key in values:
                put(atom, [values[key]] if values[key] else None)
        for key, atom in MP4_FREEFORM.items():
            if key in values:
                put(atom, [MP4FreeForm(values[key].encode())] if values[key] else None)
        for atom, value in _parse_mp4_numbers(values).items():
            put(atom, value)

        if remove_cover:
            put("covr", None)
        if cover_bytes is not None:
            tags["covr"] = [MP4Cover(cover_bytes, imageformat=MP4Cover.FORMAT_JPEG)]
        audio.save()
