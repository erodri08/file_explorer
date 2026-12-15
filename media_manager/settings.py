"""User preferences, stored with QSettings (~/Library/Preferences/com.mediamanager.app.plist)."""

from pathlib import Path

from PySide6.QtCore import QObject, QSettings, Signal

HOME = str(Path.home())


INSPECTOR_SECTIONS = ["tags", "info", "dates", "details", "cover", "convert"]

DEFAULTS = {
    # General
    "general/start": "last",            # home | last | custom
    "general/start_folder": HOME,
    "general/last_folder": HOME,
    "general/confirm_trash": True,
    # Appearance
    "appearance/theme": "system",       # system | light | dark
    "appearance/accent": "system",
    "appearance/text_size": "medium",   # small | medium | large
    # View
    "view/mode": "icons",               # icons | list | columns
    "view/icon_size": 88,
    "view/show_hidden": False,
    "view/show_thumbnails": True,
    "view/show_sidebar": True,          # the folder tree
    "view/show_inspector": True,
    "view/show_path_bar": True,
    "view/show_status_bar": True,
    "view/sort_column": 0,
    "view/sort_descending": False,
    # Inspector
    "inspector/visible_sections": INSPECTOR_SECTIONS,
    "inspector/collapsed_sections": [],
    "inspector/autoplay": False,
    # Player
    "player/volume": 80,
    "player/muted": False,
}


class Settings(QObject):
    """Typed access to preferences. Emits `changed(key)` whenever one is set."""

    changed = Signal(str)

    def __init__(self, qsettings: QSettings = None):
        super().__init__()
        self._qs = qsettings or QSettings("MediaManager", "Media Manager")

    def get(self, key):
        default = DEFAULTS.get(key)
        if not self._qs.contains(key):
            return list(default) if isinstance(default, list) else default
        if isinstance(default, bool):
            return self._qs.value(key, default, type=bool)
        if isinstance(default, int):
            return self._qs.value(key, default, type=int)
        if isinstance(default, list):
            value = self._qs.value(key, default)
            if value is None:
                return []
            return [value] if isinstance(value, str) else list(value)
        return self._qs.value(key, default)

    def set(self, key, value):
        if self.get(key) == value:
            return
        self._qs.setValue(key, value)
        self.changed.emit(key)

    # Raw values (window geometry, header state...) that don't need defaults.
    def raw(self, key):
        return self._qs.value(key)

    def set_raw(self, key, value):
        self._qs.setValue(key, value)
