"""Editing the tags of several audio files at once (no UI code here)."""

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from media_manager import config
from media_manager.editing import Changes, apply_changes
from media_manager.handlers import get_handler
from media_manager.utils import file_signature

# These belong to one song, so writing the same value to a whole selection makes no sense.
PER_SONG_FIELDS = {"title", "subtitle", "track", "isrc", "lyrics"}


@dataclass
class SharedField:
    """One tag across every selected file."""
    key: str
    label: str
    multiline: bool = False
    values: List[str] = field(default_factory=list)  # distinct values, in file order

    @property
    def mixed(self) -> bool:
        return len(self.values) > 1

    @property
    def value(self) -> str:
        """The common value, or "" when the files differ."""
        return self.values[0] if len(self.values) == 1 else ""


@dataclass
class AudioBatch:
    paths: List[Path]
    fields: List[SharedField] = field(default_factory=list)
    size: int = 0
    cover: Optional[bytes] = None  # only when every file has this same cover
    covers_mixed: bool = False     # different covers, or some files without one
    signatures: Dict[Path, tuple] = field(default_factory=dict, compare=False)


@dataclass
class BatchResult:
    saved: List[Path] = field(default_factory=list)
    errors: List[Tuple[Path, str]] = field(default_factory=list)


def can_batch_edit(paths: List[Path]) -> bool:
    return len(paths) > 1 and all(is_audio(p) for p in paths)


def is_audio(path: Path) -> bool:
    return path.suffix.lower() in config.AUDIO_EXTS and path.is_file()


def read_batch(paths: List[Path],
               cancelled: Callable[[], bool] = lambda: False) -> Optional[AudioBatch]:
    """Combine the files' tags. Returns None if cancelled part-way."""
    batch = AudioBatch(paths=list(paths))
    fields = {}
    cover_ids = set()
    for path in paths:
        if cancelled():
            return None
        batch.signatures[path] = file_signature(path)  # before reading, so no change is missed
        handler = get_handler(path)
        batch.size += path.stat().st_size
        for spec in handler.fields():
            if spec.key in PER_SONG_FIELDS:
                continue
            shared = fields.setdefault(spec.key, SharedField(spec.key, spec.label, spec.multiline))
            if spec.value not in shared.values:
                shared.values.append(spec.value)
        cover = handler.get_cover_bytes()
        cover_ids.add(hashlib.sha1(cover).digest() if cover else None)
        batch.cover = cover
    batch.fields = list(fields.values())
    batch.covers_mixed = len(cover_ids) > 1
    if batch.covers_mixed:
        batch.cover = None
    return batch


def apply_batch(paths: List[Path], changes: Changes,
                progress: Callable[[int, int], None] = lambda done, total: None) -> BatchResult:
    """Write the same changes to every file. One bad file doesn't stop the rest.

    Values a format can't store are rejected before anything is written.
    """
    result = BatchResult()
    for path in paths:
        try:
            get_handler(path).validate(changes.values)
        except ValueError as e:
            result.errors.append((path, str(e)))
    if result.errors:
        return result

    for done, path in enumerate(paths, 1):
        try:
            result.saved.append(apply_changes(path, changes))
        except Exception as e:
            result.errors.append((path, str(e) or type(e).__name__))
        progress(done, len(paths))
    return result
