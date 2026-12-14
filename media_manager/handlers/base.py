"""Common interface every file-type handler implements."""

import datetime
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional


@dataclass
class FieldSpec:
    """An editable metadata field shown in the details panel."""
    key: str
    label: str
    value: str = ""


class BaseHandler:
    """Reads and writes metadata for one file.

    Subclasses override whichever of these they support:
      preview()                -> PIL.Image or None
      preview_placeholder()    -> str shown when there's no preview image
      supports_embedded_date() -> does this format store a date inside it?
      get_embedded_date()      -> datetime or None
      embedded_date_note()     -> str explaining any limitation, or None
      fields()                 -> other editable metadata
      supports_cover_art()     -> bool
      get_cover_bytes()        -> bytes or None
      save(values, date, cover_path) -> writes everything in one go
    """

    def __init__(self, path: Path):
        self.path = path

    def preview(self):
        return None

    def preview_placeholder(self) -> str:
        return "No preview\navailable"

    def supports_embedded_date(self) -> bool:
        return False

    def get_embedded_date(self) -> Optional[datetime.datetime]:
        return None

    def embedded_date_note(self) -> Optional[str]:
        return None

    def fields(self) -> List[FieldSpec]:
        return []

    def supports_cover_art(self) -> bool:
        return False

    def get_cover_bytes(self) -> Optional[bytes]:
        return None

    def save(self, values: Dict[str, str], date: Optional[datetime.datetime],
             cover_path: Optional[Path]):
        pass


class FallbackHandler(BaseHandler):
    """Any file type without a specific editor: file dates only."""

    def preview_placeholder(self):
        return "No metadata\neditor for this\nfile type"

    def embedded_date_note(self):
        return ("There's no specific metadata editor for this file type — "
                "only its date on disk can be changed here.")


def remove_quietly(path: str):
    if os.path.exists(path):
        try:
            os.remove(path)
        except OSError:
            pass
