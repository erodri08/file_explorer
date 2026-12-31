"""Number boxes and menus that scrolling can't change.

They sit in the scrolling inspector, where Qt's own versions would swallow the
scroll and change value as the pointer passes over them.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QSpinBox


class NoScrollSpinBox(QSpinBox):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)  # scrolling doesn't focus it either

    def wheelEvent(self, event):
        event.ignore()  # passed on, so the panel scrolls


class NoScrollComboBox(QComboBox):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, event):
        event.ignore()
