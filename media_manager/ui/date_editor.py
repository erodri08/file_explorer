"""Date & time editor with a clearly labelled box for each part."""

import calendar
import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QGridLayout, QLabel, QWidget

from media_manager.ui.no_scroll import NoScrollComboBox, NoScrollSpinBox


class _PaddedSpinBox(NoScrollSpinBox):
    """Shows 07 rather than 7."""

    def textFromValue(self, value):
        return f"{value:02d}"


class DateTimeEditor(QWidget):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.year = NoScrollSpinBox()
        self.year.setRange(1800, 2200)
        self.month = NoScrollComboBox()
        self.month.addItems([f"{i:02d} – {calendar.month_name[i]}" for i in range(1, 13)])
        self.day = _PaddedSpinBox()
        self.day.setRange(1, 31)
        self.hour = _PaddedSpinBox()
        self.hour.setRange(0, 23)
        self.minute = _PaddedSpinBox()
        self.minute.setRange(0, 59)
        self.second = _PaddedSpinBox()
        self.second.setRange(0, 59)
        for box in (self.hour, self.minute, self.second, self.day):
            box.setWrapping(True)
        for box in (self.year, self.day, self.hour, self.minute, self.second):
            box.setAlignment(Qt.AlignmentFlag.AlignCenter)
            box.setKeyboardTracking(False)

        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(2)
        # Row 0/1: date ; Row 2/3: time
        date_parts = [("Year", self.year), ("Month", self.month), ("Day", self.day)]
        time_parts = [("Hour (0–23)", self.hour), ("Minute", self.minute), ("Second", self.second)]
        for col, (caption, widget) in enumerate(date_parts):
            grid.addWidget(self._caption(caption), 0, col)
            grid.addWidget(widget, 1, col)
        for col, (caption, widget) in enumerate(time_parts):
            grid.addWidget(self._caption(caption), 2, col)
            grid.addWidget(widget, 3, col)
        grid.setRowMinimumHeight(2, 22)
        grid.setColumnStretch(1, 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(2, 1)

        self.summary = QLabel()
        self.summary.setObjectName("Secondary")
        grid.addWidget(self.summary, 4, 0, 1, 3)

        for box in (self.year, self.day, self.hour, self.minute, self.second):
            box.valueChanged.connect(self._on_change)
        self.month.currentIndexChanged.connect(self._on_change)

    @staticmethod
    def _caption(text):
        label = QLabel(text)
        label.setObjectName("DateCaption")
        label.setAlignment(Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignLeft)
        return label

    def _fix_day_range(self):
        days = calendar.monthrange(self.year.value(), self.month.currentIndex() + 1)[1]
        self.day.setMaximum(days)

    def _on_change(self, *_):
        self._fix_day_range()
        self._update_summary()
        self.changed.emit()

    def _update_summary(self):
        self.summary.setText(self.value().strftime("%A, %-d %B %Y at %H:%M:%S"))

    def set_value(self, dt: datetime.datetime):
        widgets = (self.year, self.month, self.day, self.hour, self.minute, self.second)
        for w in widgets:
            w.blockSignals(True)
        self.year.setValue(dt.year)
        self.month.setCurrentIndex(dt.month - 1)
        self._fix_day_range()
        self.day.setValue(dt.day)
        self.hour.setValue(dt.hour)
        self.minute.setValue(dt.minute)
        self.second.setValue(dt.second)
        for w in widgets:
            w.blockSignals(False)
        self._update_summary()

    def value(self) -> datetime.datetime:
        return datetime.datetime(self.year.value(), self.month.currentIndex() + 1,
                                 self.day.value(), self.hour.value(), self.minute.value(),
                                 self.second.value())
