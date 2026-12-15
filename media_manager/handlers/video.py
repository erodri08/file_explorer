"""Video handler (MP4/MOV/M4V/MKV/AVI), backed by ffprobe/ffmpeg."""

import datetime
import json
import os
import shutil
import subprocess
import tempfile

from media_manager import config
from media_manager.handlers.base import BaseHandler, FieldSpec, format_duration, remove_quietly

# Container tags ffmpeg can write. AVI supports only a subset; extra ones are ignored.
TAG_FIELDS = [
    ("title", "Title"), ("artist", "Artist"), ("album_artist", "Album Artist"),
    ("album", "Album"), ("composer", "Composer"), ("genre", "Genre"),
    ("date", "Year"), ("track", "Track #"), ("disc", "Disc #"),
    ("show", "TV Show"), ("season_number", "Season #"), ("episode_id", "Episode ID"),
    ("network", "Network"), ("grouping", "Grouping"), ("keywords", "Keywords"),
    ("copyright", "Copyright"), ("description", "Description"),
    ("synopsis", "Synopsis"), ("comment", "Comment"), ("lyrics", "Lyrics"),
    ("location", "GPS Location (ISO 6709)"),
]
MULTILINE = {"description", "synopsis", "comment", "lyrics"}
LOCATION_KEYS = ("location", "com.apple.quicktime.location.iso6709")


class VideoHandler(BaseHandler):
    def __init__(self, path):
        super().__init__(path)
        self._probe_cache = None

    def _probe(self) -> dict:
        if self._probe_cache is not None:
            return self._probe_cache
        self._probe_cache = {}
        if config.FFPROBE:
            try:
                result = subprocess.run(
                    [config.FFPROBE, "-v", "quiet", "-print_format", "json",
                     "-show_format", "-show_streams", str(self.path)],
                    capture_output=True, text=True, timeout=20,
                )
                self._probe_cache = json.loads(result.stdout or "{}")
            except Exception:
                pass
        return self._probe_cache

    def _tags(self) -> dict:
        tags = self._probe().get("format", {}).get("tags", {})
        return {k.lower(): v for k, v in tags.items()}

    def supports_embedded_date(self):
        return config.FFMPEG is not None

    def embedded_date_label(self):
        return "Date Recorded"

    def embedded_date_note(self):
        if not config.FFMPEG:
            return ("ffmpeg isn't installed, so only Finder tags and file dates can be changed. "
                    "Install it with: brew install ffmpeg")
        return None

    def get_embedded_date(self):
        raw = self._tags().get("creation_time") or self._tags().get(
            "com.apple.quicktime.creationdate")
        if not raw:
            return None
        try:
            parsed = datetime.datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return None
        if parsed.tzinfo is not None:  # stored as UTC; show local time
            parsed = parsed.astimezone().replace(tzinfo=None)
        return parsed.replace(microsecond=0)

    def fields(self):
        tags = self._tags()
        result = []
        for key, label in TAG_FIELDS:
            if key == "location":
                value = next((tags[k] for k in LOCATION_KEYS if k in tags), "")
                result.append(FieldSpec(key, label, value, placeholder="e.g. +40.7128-074.0060/"))
            else:
                result.append(FieldSpec(key, label, tags.get(key, ""), multiline=key in MULTILINE))
        return result

    def info(self):
        probe = self._probe()
        fmt = probe.get("format", {})
        rows = []
        if fmt.get("duration"):
            rows.append(("Duration", format_duration(float(fmt["duration"]))))
        for stream in probe.get("streams", []):
            if stream.get("codec_type") == "video" and "Dimensions" not in dict(rows):
                rows.append(("Dimensions", f"{stream.get('width')} × {stream.get('height')}"))
                rows.append(("Video Codec", (stream.get("codec_name") or "").upper()))
                rate = stream.get("avg_frame_rate", "0/0")
                try:
                    n, d = (int(x) for x in rate.split("/"))
                    if d:
                        rows.append(("Frame Rate", f"{n / d:.3g} fps"))
                except ValueError:
                    pass
            elif stream.get("codec_type") == "audio" and "Audio" not in dict(rows):
                ch = stream.get("channels")
                rows.append(("Audio", f"{(stream.get('codec_name') or '').upper()}"
                                      f"{f', {ch} ch' if ch else ''}"))
        if fmt.get("bit_rate"):
            rows.append(("Bit Rate", f"{int(fmt['bit_rate']) // 1000:,} kbps"))
        encoder = self._tags().get("encoder")
        if encoder:
            rows.append(("Encoder", encoder))
        return rows

    def save(self, values, date, cover=None):
        if not config.FFMPEG:
            raise RuntimeError(
                "ffmpeg is required to edit video metadata.\nInstall it with: brew install ffmpeg"
            )
        # Hidden temp file next to the original, so the final move is an instant rename.
        fd, tmp_path = tempfile.mkstemp(prefix=".mm-", suffix=self.path.suffix,
                                        dir=str(self.path.parent))
        os.close(fd)
        try:
            # -map 0 keeps every stream (extra audio tracks, subtitles, chapters).
            cmd = [config.FFMPEG, "-y", "-v", "error", "-i", str(self.path),
                   "-map", "0", "-c", "copy", "-map_metadata", "0", "-map_chapters", "0"]
            if date is not None:
                utc = date.astimezone(datetime.timezone.utc)
                cmd += ["-metadata", f"creation_time={utc.strftime('%Y-%m-%dT%H:%M:%S.000000Z')}"]
            for key, _label in TAG_FIELDS:
                if key in values:
                    cmd += ["-metadata", f"{key}={values[key]}"]
            cmd.append(tmp_path)
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
            if result.returncode != 0:
                raise RuntimeError(result.stderr[-800:] if result.stderr else "ffmpeg failed")
            shutil.move(tmp_path, str(self.path))
        finally:
            remove_quietly(tmp_path)
        self._probe_cache = None
