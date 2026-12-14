"""Audio handler: MP3 / WAV / FLAC / OGG / M4A tags and cover art."""

import base64
import io

from mutagen.flac import FLAC, Picture
from mutagen.id3 import (
    APIC, COMM, ID3, TALB, TCOM, TCON, TDRC, TIT2, TPE1, TPE2, TRCK, ID3NoHeaderError,
)
from mutagen.mp4 import MP4, MP4Cover
from mutagen.oggvorbis import OggVorbis
from mutagen.wave import WAVE
from PIL import Image, ImageOps

from media_manager.handlers.base import BaseHandler, FieldSpec

COMMON_FIELDS = [
    ("title", "Title"), ("artist", "Artist"), ("album", "Album"),
    ("albumartist", "Album Artist"), ("year", "Year"), ("genre", "Genre"),
    ("track", "Track #"), ("composer", "Composer"), ("comment", "Comment"),
]

ID3_FRAMES = {
    "title": ("TIT2", TIT2), "artist": ("TPE1", TPE1), "album": ("TALB", TALB),
    "albumartist": ("TPE2", TPE2), "year": ("TDRC", TDRC), "genre": ("TCON", TCON),
    "track": ("TRCK", TRCK), "composer": ("TCOM", TCOM),
}

VORBIS_KEYS = {
    "title": "title", "artist": "artist", "album": "album",
    "albumartist": "albumartist", "year": "date", "genre": "genre",
    "track": "tracknumber", "composer": "composer", "comment": "comment",
}

MP4_ATOMS = {
    "title": "\xa9nam", "artist": "\xa9ART", "album": "\xa9alb",
    "albumartist": "aART", "year": "\xa9day", "genre": "\xa9gen",
    "composer": "\xa9wrt", "comment": "\xa9cmt",
}


class AudioHandler(BaseHandler):
    """Normalizes tag editing across audio formats behind one interface."""

    def __init__(self, path):
        super().__init__(path)
        self.ext = path.suffix.lower()

    def supports_cover_art(self):
        return True

    # ---- reading ----

    def fields(self):
        reader = {
            ".mp3": self._read_id3, ".wav": self._read_id3,
            ".flac": self._read_vorbis, ".ogg": self._read_vorbis,
            ".m4a": self._read_mp4,
        }.get(self.ext)
        values = reader() if reader else {}
        return [FieldSpec(key, label, values.get(key, "")) for key, label in COMMON_FIELDS]

    def _load_id3(self):
        return ID3(str(self.path)) if self.ext == ".mp3" else WAVE(str(self.path)).tags

    def _read_id3(self):
        try:
            tags = self._load_id3()
        except Exception:
            tags = None
        if tags is None:
            return {}

        def text(frame_id):
            frame = tags.get(frame_id)
            return str(frame.text[0]) if frame and frame.text else ""

        values = {key: text(frame_id) for key, (frame_id, _cls) in ID3_FRAMES.items()}
        values["comment"] = ""
        for key in tags.keys():
            if key.startswith("COMM"):
                values["comment"] = str(tags[key].text[0]) if tags[key].text else ""
                break
        return values

    def _read_vorbis(self):
        try:
            audio = FLAC(str(self.path)) if self.ext == ".flac" else OggVorbis(str(self.path))
        except Exception:
            return {}
        return {key: (audio.get(vkey) or [""])[0] for key, vkey in VORBIS_KEYS.items()}

    def _read_mp4(self):
        try:
            audio = MP4(str(self.path))
        except Exception:
            return {}
        values = {key: str(audio[atom][0]) if audio.get(atom) else ""
                  for key, atom in MP4_ATOMS.items()}
        values["track"] = str(audio["trkn"][0][0]) if audio.get("trkn") else ""
        return values

    def get_cover_bytes(self):
        try:
            if self.ext in (".mp3", ".wav"):
                tags = self._load_id3()
                if tags:
                    for key in tags.keys():
                        if key.startswith("APIC"):
                            return tags[key].data
            elif self.ext == ".flac":
                audio = FLAC(str(self.path))
                if audio.pictures:
                    return audio.pictures[0].data
            elif self.ext == ".ogg":
                blocks = OggVorbis(str(self.path)).get("metadata_block_picture")
                if blocks:
                    return Picture(base64.b64decode(blocks[0])).data
            elif self.ext == ".m4a":
                covers = MP4(str(self.path)).get("covr")
                if covers:
                    return bytes(covers[0])
        except Exception:
            pass
        return None

    # ---- writing ----

    def save(self, values, date, cover_path):
        cover_bytes = None
        if cover_path is not None:
            img = ImageOps.exif_transpose(Image.open(cover_path)).convert("RGB")
            img.thumbnail((1000, 1000))
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=90)
            cover_bytes = buf.getvalue()

        if self.ext in (".mp3", ".wav"):
            self._save_id3(values, cover_bytes)
        elif self.ext in (".flac", ".ogg"):
            self._save_vorbis(values, cover_bytes)
        elif self.ext == ".m4a":
            self._save_mp4(values, cover_bytes)

    def _save_id3(self, values, cover_bytes):
        wav = None
        if self.ext == ".mp3":
            try:
                tags = ID3(str(self.path))
            except ID3NoHeaderError:
                tags = ID3()
        else:
            wav = WAVE(str(self.path))
            if wav.tags is None:
                wav.add_tags()
            tags = wav.tags

        for key, (frame_id, frame_cls) in ID3_FRAMES.items():
            val = values.get(key, "")
            if val:
                tags.setall(frame_id, [frame_cls(encoding=3, text=val)])
            else:
                tags.delall(frame_id)

        tags.delall("COMM")
        comment = values.get("comment", "")
        if comment:
            tags.add(COMM(encoding=3, lang="eng", desc="", text=comment))

        if cover_bytes is not None:
            for key in list(tags.keys()):
                if key.startswith("APIC"):
                    del tags[key]
            tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=cover_bytes))

        if wav is None:
            tags.save(str(self.path), v2_version=3)
        else:
            wav.save()

    def _save_vorbis(self, values, cover_bytes):
        audio = FLAC(str(self.path)) if self.ext == ".flac" else OggVorbis(str(self.path))
        for key, vorbis_key in VORBIS_KEYS.items():
            val = values.get(key, "")
            if val:
                audio[vorbis_key] = [val]
            elif vorbis_key in audio:
                del audio[vorbis_key]

        if cover_bytes is not None:
            pic = Picture()
            pic.data = cover_bytes
            pic.type = 3
            pic.mime = "image/jpeg"
            if self.ext == ".flac":
                audio.clear_pictures()
                audio.add_picture(pic)
            else:
                audio["metadata_block_picture"] = [base64.b64encode(pic.write()).decode("ascii")]

        audio.save()

    def _save_mp4(self, values, cover_bytes):
        audio = MP4(str(self.path))
        for key, atom in MP4_ATOMS.items():
            val = values.get(key, "")
            if val:
                audio[atom] = [val]
            elif atom in audio:
                del audio[atom]

        track = values.get("track", "")
        if track:
            try:
                audio["trkn"] = [(int(track), 0)]
            except ValueError:
                pass
        elif "trkn" in audio:
            del audio["trkn"]

        if cover_bytes is not None:
            audio["covr"] = [MP4Cover(cover_bytes, imageformat=MP4Cover.FORMAT_JPEG)]

        audio.save()
