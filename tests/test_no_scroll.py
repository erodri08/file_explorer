import datetime

import pytest
from PySide6.QtCore import QPoint, QPointF, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QStyle, QStyleOptionSpinBox

from media_manager.settings import Settings
from media_manager.ui.inspector import Inspector

WHEN = datetime.datetime(2020, 6, 15, 10, 20, 30)


@pytest.fixture
def inspector(tmp_path):
    app = QApplication.instance() or QApplication([])
    path = tmp_path / "a.txt"
    path.write_text("x")
    panel = Inspector(Settings(QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)))
    panel._app = app
    panel.resize(340, 500)
    panel.show()
    panel.show_paths([path])
    for _ in range(250):
        if panel.loaded is not None:
            break
        QTest.qWait(20)
    assert panel.loaded is not None
    panel.date_editor.set_value(WHEN)
    panel.sections["convert"].show()
    panel.convert_combo.addItems(["JPEG", "PNG", "TIFF"])
    QTest.qWait(50)
    return panel


def scroll_over(panel, widget):
    """Scroll with the pointer over `widget`, the way a real mouse or trackpad does."""
    center = widget.mapTo(panel, widget.rect().center())
    QTest.wheelEvent(panel.windowHandle(), QPointF(center), QPoint(0, -120))


def test_scrolling_moves_the_panel_not_the_values(inspector):
    editor, bar = inspector.date_editor, inspector.scroll.verticalScrollBar()
    boxes = [editor.year, editor.day, editor.hour, editor.minute, editor.second]
    targets = boxes + [b.findChild(QLineEdit) for b in boxes] + [
        editor.month, inspector.fill_combo, inspector.convert_combo]
    editor.day.setFocus()  # also while one of them is being edited
    for target in targets:
        bar.setValue(0)
        inspector.scroll.ensureWidgetVisible(target)
        start = bar.value()
        before = target.currentIndex() if hasattr(target, "currentIndex") else None
        scroll_over(inspector, target)
        assert bar.value() > start, target
        if before is not None:
            assert target.currentIndex() == before
    assert editor.value() == WHEN
    assert not inspector.has_unsaved_changes()


def test_arrows_and_typing_still_work(inspector):
    hour = inspector.date_editor.hour
    option = QStyleOptionSpinBox()
    hour.initStyleOption(option)
    up = hour.style().subControlRect(QStyle.ComplexControl.CC_SpinBox, option,
                                     QStyle.SubControl.SC_SpinBoxUp, hour)
    QTest.mouseClick(hour, Qt.MouseButton.LeftButton, pos=up.center())
    assert hour.value() == 11
    hour.selectAll()
    QTest.keyClicks(hour, "7")
    QTest.keyClick(hour, Qt.Key.Key_Return)
    assert hour.value() == 7
    assert inspector.has_unsaved_changes()
