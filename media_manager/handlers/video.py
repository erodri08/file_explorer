"""Video handler (MP4/MOV/MKV/AVI), backed by ffmpeg/ffprobe."""

import datetime
import json
import os
import shutil
import subprocess
import tempfile

from PIL import Image

from media_manager import config
from media_manager.handlers.base import BaseHandler, FieldSpec, remove_quietly


class VideoHandler(BaseHandler):
    TAG_KEYS = {
        "title": "Title", "artist": "Artist", "album": "Album",
        "genre": "Genre", "comment": "Comment",
    }

    def preview(self):
        if not config.FFMPEG:
            return None
        fd, tmp_path = tempfile.mkstemp(suffix=".jpg")
        os.close(fd)
        try:
            cmd = [config.FFMPEG, "-y", "-i", str(self.path), "-ss", "00:00:00.5",
                   "-frames:v", "1", "-vf", "scale=240:-1", tmp_path]
            result = subprocess.run(cmd, capture_output=True, timeout=30)
            if result.returncode == 0 and os.path.getsize(tmp_path) > 0:
                img = Image.open(tmp_path)
                img.load()
                return img
        except Exception:
            pass
        finally:
            remove_quietly(tmp_path)
        return None

    def preview_placeholder(self):
        if not config.FFMPEG:
            return "Video preview\nneeds ffmpeg\n(brew install ffmpeg)"
        return "Preview\nunavailable"

    def _read_format_tags(self) -> dict:
        if not config.FFPROBE:
            return {}
        try:
            result = subprocess.run(
                [config.FFPROBE, "-v", "quiet", "-print_format", "json",
                 "-show_format", str(self.path)],
                capture_output=True, text=True, timeout=15,
            )
            data = json.loads(result.stdout or "{}")
            return {k.lower(): v for k, v in data.get("format", {}).get("tags", {}).items()}
        except Exception:
            return {}

    def supports_embedded_date(self):
        return config.FFMPEG is not None

    def embedded_date_note(self):
        if not config.FFMPEG:
            return ("ffmpeg isn't installed — only the file's date on disk will change.\n"
                    "Install with: brew install ffmpeg")
        return None

    def get_embedded_date(self):
        raw = self._read_format_tags().get("creation_time")
        if raw:
            raw = raw.replace("Z", "")
            for fmt in ("%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S"):
                try:
                    return datetime.datetime.strptime(raw, fmt)
                except ValueError:
                    continue
        return None

    def fields(self):
        tags = self._read_format_tags()
        return [FieldSpec(key, label, tags.get(key, "")) for key, label in self.TAG_KEYS.items()]

    def save(self, values, date, cover_path=None):
        if not config.FFMPEG:
            raise RuntimeError(
                "ffmpeg is required to edit video metadata.\nInstall it with: brew install ffmpeg"
            )
        fd, tmp_path = tempfile.mkstemp(suffix=self.path.suffix)
        os.close(fd)
        try:
            cmd = [config.FFMPEG, "-y", "-i", str(self.path), "-c", "copy", "-map_metadata", "0"]
            if date is not None:
                cmd += ["-metadata", f"creation_time={date.strftime('%Y-%m-%dT%H:%M:%S')}"]
            for key in self.TAG_KEYS:
                if key in values:
                    cmd += ["-metadata", f"{key}={values[key]}"]
            cmd.append(tmp_path)
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
            if result.returncode != 0:
                raise RuntimeError(result.stderr[-800:] if result.stderr else "ffmpeg failed")
            shutil.move(tmp_path, str(self.path))
        finally:
            remove_quietly(tmp_path)
