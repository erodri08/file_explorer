"""Finder-style path bar: Macintosh HD › Users › you › Pictures (each part clickable)."""

from pathlib import Path

from PySide6.QtCore import QFileInfo, QSize, Qt, Signal
from PySide6.QtWidgets import (
    QFileIconProvider, QHBoxLayout, QLabel, QSizePolicy, QToolButton, QWidget,
)


class PathBar(QWidget):
    folder_clicked = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("PathBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(8, 3, 8, 3)
        self._layout.setSpacing(0)
        self._icons = QFileIconProvider()
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

    def set_path(self, path: str):
        while self._layout.count():
            widget = self._layout.takeAt(0).widget()
            if widget:
                widget.deleteLater()
        p = Path(path)
        parts = [p] + list(p.parents)
        parts.reverse()
        for i, part in enumerate(parts):
            if i:
                sep = QLabel("›")
                sep.setObjectName("PathSeparator")
                self._layout.addWidget(sep)
            button = QToolButton()
            button.setText(part.name or "Macintosh HD")
            button.setIcon(self._icons.icon(QFileInfo(str(part))))
            button.setIconSize(QSize(14, 14))
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            button.clicked.connect(lambda _=False, s=str(part): self.folder_clicked.emit(s))
            self._layout.addWidget(button)
        self._layout.addStretch(1)
