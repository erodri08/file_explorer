"""Toolbar/control icons. On macOS Qt draws Apple's SF Symbols for these names."""

from PySide6.QtGui import QIcon

_FALLBACKS = {
    "chevron.left": "go-previous",
    "chevron.right": "go-next",
    "trash": "edit-delete",
    "magnifyingglass": "edit-find",
    "play.fill": "media-playback-start",
    "pause.fill": "media-playback-pause",
    "speaker.wave.2.fill": "audio-volume-high",
    "speaker.slash.fill": "audio-volume-muted",
    "folder": "folder",
    "plus": "list-add",
    "xmark.circle": "edit-clear",
}


def icon(name: str) -> QIcon:
    result = QIcon.fromTheme(name)
    if result.isNull() and name in _FALLBACKS:
        result = QIcon.fromTheme(_FALLBACKS[name])
    return result
