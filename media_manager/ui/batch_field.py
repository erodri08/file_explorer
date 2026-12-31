"""One tag editor in the inspector when several audio files are selected."""

from typing import Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QPlainTextEdit, QToolButton, QWidget

from media_manager.batch import SharedField
from media_manager.ui.icons import icon

MAX_VALUES_IN_TOOLTIP = 12


class BatchFieldEditor(QWidget):
    """Shows the files' common value, or "Multiple values" if they differ.

    Leaving a differing field empty keeps each file's own value, so emptying it
    in every file is a separate, explicit button.
    """
    changed = Signal()

    def __init__(self, shared: SharedField, parent=None):
        super().__init__(parent)
        self.shared = shared
        if shared.multiline:
            self.edit = QPlainTextEdit(shared.value)
            self.edit.setFixedHeight(64)
            self.edit.setTabChangesFocus(True)
        else:
            self.edit = QLineEdit(shared.value)
        self.edit.textChanged.connect(self._on_text)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        row.addWidget(self.edit, 1)
        self.setFocusProxy(self.edit)

        self.clear_button = QToolButton()
        self.clear_button.setIcon(icon("xmark.circle"))
        self.clear_button.setCheckable(True)
        self.clear_button.setToolTip(f"Clear {shared.label} in all selected files")
        self.clear_button.setAccessibleName(f"Clear {shared.label} in all selected files")
        self.clear_button.toggled.connect(self._on_clear)
        self.clear_button.setVisible(shared.mixed)
        row.addWidget(self.clear_button)

        if shared.mixed:
            shown = [v if v else "(empty)" for v in shared.values[:MAX_VALUES_IN_TOOLTIP]]
            if len(shared.values) > len(shown):
                shown.append(f"…and {len(shared.values) - len(shown)} more")
            self.edit.setToolTip("The selected files have different values:\n" + "\n".join(shown))
        self._update_placeholder()

    def text(self) -> str:
        return (self.edit.toPlainText() if isinstance(self.edit, QPlainTextEdit)
                else self.edit.text())

    def new_value(self) -> Optional[str]:
        """The value to write to every file, or None to leave the files alone."""
        text = self.text()
        if self.shared.mixed:
            return "" if self.clear_button.isChecked() else (text or None)
        return text if text != self.shared.value else None

    def _on_text(self, *_):
        if self.text() and self.clear_button.isChecked():
            self.clear_button.setChecked(False)
        self.changed.emit()

    def _on_clear(self, clearing):
        if clearing:
            self.edit.clear()
        self._update_placeholder()
        self.changed.emit()

    def _update_placeholder(self):
        if self.shared.mixed:
            self.edit.setPlaceholderText("Will be cleared" if self.clear_button.isChecked()
                                         else "Multiple values")
