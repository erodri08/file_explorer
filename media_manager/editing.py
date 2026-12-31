"""Applying the inspector's edits to a file: rename, metadata, tags, dates, trash."""

import datetime
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set

from media_manager import macos
from media_manager.handlers import get_handler
from media_manager.handlers.base import CoverAction
from media_manager.utils import get_filesystem_dates

# Date targets
EMBEDDED, CREATED, MODIFIED = "embedded", "created", "modified"


@dataclass
class Changes:
    new_name: Optional[str] = None
    values: Dict[str, str] = field(default_factory=dict)   # only fields the user changed
    cover: CoverAction = None
    rebuild_cover: bool = False   # re-embed the cover so other players can read it
    tags: Optional[List[str]] = None
    date: Optional[datetime.datetime] = None
    date_targets: Set[str] = field(default_factory=set)

    def is_empty(self) -> bool:
        return (not self.new_name and not self.values and self.cover is None
                and not self.rebuild_cover
                and self.tags is None and (self.date is None or not self.date_targets))


def apply_changes(path: Path, changes: Changes) -> Path:
    """Apply everything in one go and return the file's (possibly new) path.

    Rewriting metadata can replace the file on disk, which would reset its
    Created date and drop its Finder tags, so both are restored afterwards.
    """
    if changes.new_name and changes.new_name != path.name:
        if "/" in changes.new_name or changes.new_name.startswith("."):
            raise ValueError("Names can't contain “/” or start with a dot.")
        new_path = path.with_name(changes.new_name)
        if new_path.exists() and new_path.name.lower() != path.name.lower():
            raise FileExistsError(f"A file named “{changes.new_name}” already exists here.")
        path.rename(new_path)
        path = new_path

    _modified_before, created_before = get_filesystem_dates(path)
    tags_before = macos.get_tags(path)

    handler = get_handler(path)
    embedded_date = changes.date if EMBEDDED in changes.date_targets else None
    if embedded_date is not None and not handler.supports_embedded_date():
        embedded_date = None
    if changes.values or changes.cover is not None or embedded_date is not None:
        handler.save(changes.values, embedded_date, changes.cover)
    if changes.rebuild_cover:
        handler.rebuild_cover()

    tags = changes.tags if changes.tags is not None else tags_before
    if tags != macos.get_tags(path):
        macos.set_tags(path, tags)

    when = changes.date
    if when is not None and CREATED in changes.date_targets:
        macos.set_created_date(path, when)
    elif get_filesystem_dates(path)[1] != created_before:
        macos.set_created_date(path, created_before)
    if when is not None and MODIFIED in changes.date_targets:
        ts = when.timestamp()
        os.utime(path, (ts, ts))
    return path


def move_to_trash(paths: List[Path]) -> List[str]:
    """Move files to the Trash. Returns error messages for any that failed."""
    from PySide6.QtCore import QFile  # Qt's trash uses NSFileManager (supports Put Back)
    errors = []
    for p in paths:
        if not QFile.moveToTrash(str(p)):
            errors.append(f"Couldn't move “{p.name}” to the Trash.")
    return errors


def delete_permanently(paths: List[Path]) -> List[str]:
    errors = []
    for p in paths:
        try:
            if p.is_dir() and not p.is_symlink():
                shutil.rmtree(p)
            else:
                p.unlink()
        except OSError as e:
            errors.append(f"Couldn't delete “{p.name}”: {e.strerror or e}")
    return errors


def unique_path(folder: Path, name: str) -> Path:
    """'name', or 'name 2', 'name 3'... — whichever doesn't exist yet (Finder style)."""
    candidate = folder / name
    stem, suffix = Path(name).stem, Path(name).suffix
    n = 2
    while candidate.exists():
        candidate = folder / f"{stem} {n}{suffix}"
        n += 1
    return candidate


def duplicate(path: Path) -> Path:
    target = unique_path(path.parent, f"{path.stem} copy{path.suffix}")
    if path.is_dir():
        shutil.copytree(path, target, symlinks=True)
    else:
        shutil.copy2(path, target)
    return target
