"""Common interface every file-type handler implements."""

import datetime
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union

# Pass as `cover` to save() to delete embedded cover art.
REMOVE_COVER = "remove-cover"
CoverAction = Union[None, Path, str]


@dataclass
class FieldSpec:
    """An editable metadata field shown in the inspector."""
    key: str
    label: str
    value: str = ""
    multiline: bool = False
    placeholder: str = ""


class BaseHandler:
    """Reads and writes metadata for one file.

    Subclasses override whichever of these they support:
      preview()                -> PIL.Image or None (still image for the inspector)
      supports_embedded_date() -> does this format store a date inside it?
      embedded_date_label()    -> what that date is called ("Date Taken", ...)
      get_embedded_date()      -> datetime or None
      embedded_date_note()     -> str explaining any limitation, or None
      fields()                 -> editable metadata
      info()                   -> read-only technical details [(label, value)]
      supports_cover_art()     -> bool
      get_cover_bytes()        -> bytes or None
      validate(values)         -> raises ValueError if the format can't store them
      save(values, date, cover) -> writes everything in one go
      rebuild_cover()          -> re-embeds the cover in the most compatible form
    """

    def __init__(self, path: Path):
        self.path = path

    def preview(self):
        return None

    def supports_embedded_date(self) -> bool:
        return False

    def embedded_date_label(self) -> str:
        return "Embedded Date"

    def get_embedded_date(self) -> Optional[datetime.datetime]:
        return None

    def embedded_date_note(self) -> Optional[str]:
        return None

    def fields(self) -> List[FieldSpec]:
        return []

    def info(self) -> List[Tuple[str, str]]:
        return []

    def supports_cover_art(self) -> bool:
        return False

    def get_cover_bytes(self) -> Optional[bytes]:
        return None

    def validate(self, values: Dict[str, str]):
        pass

    def save(self, values: Dict[str, str], date: Optional[datetime.datetime],
             cover: CoverAction = None):
        pass

    def rebuild_cover(self):
        raise ValueError("This file type has no cover art to reset.")


class FallbackHandler(BaseHandler):
    """Any file type without a specific editor: Finder tags and dates only."""

    def embedded_date_note(self):
        return ("This file type has no built-in metadata — you can still change "
                "its Finder tags and its Created/Modified dates.")


def remove_quietly(path: str):
    if os.path.exists(path):
        try:
            os.remove(path)
        except OSError:
            pass


def format_duration(seconds: float) -> str:
    seconds = int(round(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"
