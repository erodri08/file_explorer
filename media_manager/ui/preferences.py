"""Preferences window (⌘,). Changes apply immediately, as on macOS."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QPushButton,
    QSlider, QTabWidget, QVBoxLayout, QWidget,
)

from media_manager.settings import INSPECTOR_SECTIONS
from media_manager.ui.theme import ACCENTS

SECTION_NAMES = {"tags": "Tags", "info": "Information", "dates": "Date & Time",
                 "details": "Details (metadata)", "cover": "Cover Art", "convert": "Convert Format"}


class PreferencesDialog(QDialog):
    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle("Settings")
        self.setMinimumWidth(460)
        tabs = QTabWidget()
        tabs.addTab(self._general(), "General")
        tabs.addTab(self._appearance(), "Appearance")
        tabs.addTab(self._inspector(), "Inspector")
        layout = QVBoxLayout(self)
        layout.addWidget(tabs)

    # helpers bound to a settings key
    def _check(self, text, key):
        box = QCheckBox(text)
        box.setChecked(self.settings.get(key))
        box.toggled.connect(lambda v: self.settings.set(key, v))
        return box

    def _combo(self, options, key):
        combo = QComboBox()
        for value, label in options:
            combo.addItem(label, value)
        combo.setCurrentIndex(max(0, combo.findData(self.settings.get(key))))
        combo.currentIndexChanged.connect(lambda i: self.settings.set(key, combo.itemData(i)))
        return combo

    def _general(self):
        page = QWidget()
        form = QFormLayout(page)
        start = self._combo([("home", "Home folder"), ("last", "Last folder I viewed"),
                             ("custom", "A folder I choose")], "general/start")
        form.addRow("Open new windows in:", start)

        row = QHBoxLayout()
        self.folder_label = QLabel(self.settings.get("general/start_folder"))
        self.folder_label.setObjectName("Secondary")
        choose = QPushButton("Choose…")
        choose.clicked.connect(self._choose_folder)
        row.addWidget(self.folder_label, 1)
        row.addWidget(choose)
        form.addRow("Start folder:", row)

        form.addRow("", self._check("Ask before moving items to the Trash", "general/confirm_trash"))
        form.addRow("", self._check("Show hidden files", "view/show_hidden"))
        form.addRow("", self._check("Show thumbnails for photos, videos and documents",
                                    "view/show_thumbnails"))
        form.addRow("", self._check("Start playing videos and audio when selected",
                                    "inspector/autoplay"))
        return page

    def _choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Start Folder",
                                                  self.settings.get("general/start_folder"))
        if folder:
            self.settings.set("general/start_folder", folder)
            self.settings.set("general/start", "custom")
            self.folder_label.setText(folder)

    def _appearance(self):
        page = QWidget()
        form = QFormLayout(page)
        form.addRow("Appearance:", self._combo(
            [("system", "Match System"), ("light", "Light"), ("dark", "Dark")], "appearance/theme"))

        accent = QComboBox()
        for name, hex_color in ACCENTS.items():
            if hex_color:
                pixmap = QPixmap(12, 12)
                pixmap.fill(QColor(hex_color))
                accent.addItem(QIcon(pixmap), name.capitalize(), name)
            else:
                accent.addItem("Match System", name)
        accent.setCurrentIndex(max(0, accent.findData(self.settings.get("appearance/accent"))))
        accent.currentIndexChanged.connect(
            lambda i: self.settings.set("appearance/accent", accent.itemData(i)))
        form.addRow("Accent colour:", accent)

        form.addRow("Text size:", self._combo(
            [("small", "Small"), ("medium", "Medium"), ("large", "Large")], "appearance/text_size"))
        form.addRow("Default view:", self._combo(
            [("icons", "Icons"), ("list", "List"), ("columns", "Columns")], "view/mode"))

        size = QSlider(Qt.Orientation.Horizontal)
        size.setRange(32, 256)
        size.setValue(self.settings.get("view/icon_size"))
        size.valueChanged.connect(lambda v: self.settings.set("view/icon_size", v))
        form.addRow("Icon size:", size)

        form.addRow("", self._check("Show folder tree", "view/show_sidebar"))
        form.addRow("", self._check("Show inspector", "view/show_inspector"))
        form.addRow("", self._check("Show path bar", "view/show_path_bar"))
        form.addRow("", self._check("Show status bar", "view/show_status_bar"))
        return page

    def _inspector(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(QLabel("Show these sections in the inspector:"))
        for key in INSPECTOR_SECTIONS:
            box = QCheckBox(SECTION_NAMES[key])
            box.setChecked(key in self.settings.get("inspector/visible_sections"))
            box.toggled.connect(lambda on, k=key: self._toggle_section(k, on))
            layout.addWidget(box)
        layout.addStretch(1)
        return page

    def _toggle_section(self, key, on):
        current = [k for k in self.settings.get("inspector/visible_sections") if k != key]
        if on:
            current.append(key)
        self.settings.set("inspector/visible_sections",
                          [k for k in INSPECTOR_SECTIONS if k in current])
