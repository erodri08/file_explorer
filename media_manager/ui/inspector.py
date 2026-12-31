"""Right-hand inspector: preview/player, name, tags, information, dates,
metadata, cover art and conversion — plus Save / Revert / Move to Trash.

When several audio files are selected it edits their shared tags and cover art."""

import datetime
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from PySide6.QtCore import (
    QEventLoop, QFileInfo, QObject, QRunnable, QSize, Qt, QThreadPool, QTimer, Signal,
)
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QFileDialog, QFileIconProvider, QFormLayout, QFrame,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea,
    QSizePolicy, QSplitter, QStackedWidget, QToolButton, QVBoxLayout, QWidget,
)

from media_manager import config, editing, macos
from media_manager.batch import AudioBatch, apply_batch, can_batch_edit, is_audio, read_batch
from media_manager.editing import CREATED, EMBEDDED, MODIFIED, Changes
from media_manager.handlers import REMOVE_COVER, FieldSpec, get_handler
from media_manager.imaging import convert_image
from media_manager.ui.batch_field import BatchFieldEditor
from media_manager.ui.date_editor import DateTimeEditor
from media_manager.ui.icons import icon
from media_manager.ui.media_player import MiniPlayer, VideoSurface
from media_manager.ui.no_scroll import NoScrollComboBox
from media_manager.ui.thumbnails import make_thumbnail
from media_manager.utils import file_kind, file_signature, get_filesystem_dates, human_size, kind_name

PREVIEW_SIZE = 900
DATE_FMT = "%-d %b %Y at %H:%M:%S"


# ---------------- background loading / saving ----------------

@dataclass
class LoadedFile:
    path: Path
    kind: str = "other"
    kind_text: str = ""
    size: int = 0
    fields: List[FieldSpec] = field(default_factory=list)
    info: list = field(default_factory=list)
    tags: List[str] = field(default_factory=list)
    created: Optional[datetime.datetime] = None
    modified: Optional[datetime.datetime] = None
    embedded_supported: bool = False
    embedded_label: str = ""
    embedded_date: Optional[datetime.datetime] = None
    note: Optional[str] = None
    supports_cover: bool = False
    cover: Optional[QImage] = None
    preview: Optional[QImage] = None
    error: Optional[str] = None
    signature: Optional[tuple] = field(default=None, compare=False)


def load_file(path: Path) -> LoadedFile:
    result = LoadedFile(path=path, signature=file_signature(path))
    try:
        handler = get_handler(path)
        result.kind = file_kind(path)
        result.kind_text = kind_name(path, is_dir=False)
        result.size = path.stat().st_size
        result.modified, result.created = get_filesystem_dates(path)
        result.tags = macos.get_tags(path)
        result.fields = handler.fields()
        result.info = handler.info()
        result.embedded_supported = handler.supports_embedded_date()
        result.embedded_label = handler.embedded_date_label()
        result.embedded_date = handler.get_embedded_date() if result.embedded_supported else None
        result.note = handler.embedded_date_note()
        result.supports_cover = handler.supports_cover_art()
        if result.supports_cover:
            data = handler.get_cover_bytes()
            if data:
                image = QImage.fromData(data)
                result.cover = None if image.isNull() else image
            result.preview = result.cover
        else:
            result.preview = make_thumbnail(path, PREVIEW_SIZE)
    except Exception as e:
        result.error = f"Couldn't read this file's details: {e}"
        traceback.print_exc()
    return result


class _Signals(QObject):
    loaded = Signal(int, object)
    saved = Signal(object, object)  # new path or None, error or None
    batch_loaded = Signal(int, object, object)  # generation, AudioBatch or None, error or None
    batch_progress = Signal(int, int)
    batch_saved = Signal(object)    # BatchResult


class _LoadJob(QRunnable):
    def __init__(self, generation, path, signals):
        super().__init__()
        self.generation, self.path, self.signals = generation, path, signals

    def run(self):
        self.signals.loaded.emit(self.generation, load_file(self.path))


class _SaveJob(QRunnable):
    def __init__(self, path, changes, signals):
        super().__init__()
        self.path, self.changes, self.signals = path, changes, signals

    def run(self):
        try:
            self.signals.saved.emit(editing.apply_changes(self.path, self.changes), None)
        except Exception as e:
            self.signals.saved.emit(None, str(e))


class _LoadBatchJob(QRunnable):
    def __init__(self, generation, paths, signals, cancelled):
        super().__init__()
        self.generation, self.paths = generation, paths
        self.signals, self.cancelled = signals, cancelled

    def run(self):
        try:
            batch, error = read_batch(self.paths, self.cancelled), None
        except Exception as e:
            batch, error = None, f"Couldn't read these files' details: {e}"
        if batch or error:
            self.signals.batch_loaded.emit(self.generation, batch, error)


class _SaveBatchJob(QRunnable):
    def __init__(self, paths, changes, signals):
        super().__init__()
        self.paths, self.changes, self.signals = paths, changes, signals

    def run(self):
        result = apply_batch(self.paths, self.changes, self.signals.batch_progress.emit)
        self.signals.batch_saved.emit(result)


# ---------------- small widgets ----------------

class Section(QWidget):
    """A collapsible section with a header like Finder's Get Info window."""

    def __init__(self, key, title, settings, parent=None):
        super().__init__(parent)
        self.key, self.settings = key, settings
        self.header = QToolButton()
        self.header.setObjectName("SectionHeader")
        self.header.setText(title)
        self.header.setCheckable(True)
        self.header.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.header.setArrowType(Qt.ArrowType.DownArrow)
        self.header.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.header.toggled.connect(self._on_toggle)
        line = QFrame()
        line.setObjectName("SectionLine")
        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(0, 4, 0, 4)
        self.body_layout.setSpacing(6)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(2)
        layout.addWidget(line)
        layout.addWidget(self.header)
        layout.addWidget(self.body)
        self.header.setChecked(key in settings.get("inspector/collapsed_sections"))

    def _on_toggle(self, collapsed):
        self.body.setVisible(not collapsed)
        self.header.setArrowType(Qt.ArrowType.RightArrow if collapsed else Qt.ArrowType.DownArrow)
        current = set(self.settings.get("inspector/collapsed_sections"))
        current = current | {self.key} if collapsed else current - {self.key}
        self.settings.set("inspector/collapsed_sections", sorted(current))


def _form():
    form = QFormLayout()
    form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    form.setHorizontalSpacing(10)
    form.setVerticalSpacing(6)
    return form


def _label(text, name="FieldLabel"):
    label = QLabel(text)
    label.setObjectName(name)
    return label


def _value_label(text):
    label = QLabel(text)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    label.setWordWrap(True)
    return label


# ---------------- the inspector ----------------

class Inspector(QWidget):
    saved = Signal(str, str)              # old path, new path
    trash_requested = Signal()
    converted = Signal(str)               # new file path
    status = Signal(str)

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.setObjectName("Inspector")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.settings = settings
        self.loaded: Optional[LoadedFile] = None
        self.batch: Optional[AudioBatch] = None  # set when several audio files are shown
        self.paths: List[Path] = []
        self.generation = 0
        self._signatures: Optional[Dict[Path, tuple]] = None  # the files as they were when read
        self._refreshing = False  # quietly re-reading the files already shown
        self._summary_only = False  # folders or mixed items: nothing to edit
        self._stale = False       # changed by another app; not re-read yet
        self._busy = False
        self._queued: Optional[List[Path]] = None
        self._dirty = False
        self._dates_dirty = False
        self._pending_cover = None
        self.field_widgets: Dict[str, QWidget] = {}
        self.batch_editors: Dict[str, BatchFieldEditor] = {}
        self._batch_ok = True
        self._pool = QThreadPool(self)
        self._signals = _Signals()
        self._signals.loaded.connect(self._on_loaded)
        self._signals.saved.connect(self._on_saved)
        self._signals.batch_loaded.connect(self._on_batch_loaded)
        self._signals.batch_progress.connect(self._on_batch_progress)
        self._signals.batch_saved.connect(self._on_batch_saved)
        self._icons = QFileIconProvider()
        self._build()
        settings.changed.connect(self._on_setting)
        self.show_paths([])

    # ---------------- layout ----------------

    def _build(self):
        self.image_view = VideoSurface()
        self.image_view.setToolTip("Click for Quick Look")
        self.image_view.clicked.connect(self._quick_look)
        self.player = MiniPlayer(self.settings)
        self.preview_stack = QStackedWidget()
        self.preview_stack.setObjectName("PreviewArea")
        self.preview_stack.addWidget(self.image_view)
        self.preview_stack.addWidget(self.player)
        preview_box = QWidget()
        pv = QVBoxLayout(preview_box)
        pv.setContentsMargins(14, 14, 14, 6)
        pv.addWidget(self.preview_stack)

        body = QWidget()
        body.setObjectName("InspectorBody")
        self.body_layout = QVBoxLayout(body)
        self.body_layout.setContentsMargins(16, 4, 16, 16)
        self.body_layout.setSpacing(4)

        self.name_edit = QLineEdit()
        self.name_edit.setObjectName("InspectorTitle")
        self.name_edit.setPlaceholderText("Name")
        self.name_edit.textEdited.connect(self._mark_dirty)
        self.name_edit.setToolTip("Edit to rename the file")
        self.subtitle = _label("", "InspectorSubtitle")
        self.body_layout.addWidget(self.name_edit)
        self.body_layout.addWidget(self.subtitle)
        self.error_label = _label("", "Note")
        self.error_label.setWordWrap(True)
        self.body_layout.addWidget(self.error_label)

        self.sections: Dict[str, Section] = {}
        for key, title in [("tags", "Tags"), ("info", "Information"), ("dates", "Date && Time"),
                           ("details", "Details"), ("cover", "Cover Art"),
                           ("convert", "Convert Format")]:
            section = Section(key, title, self.settings)
            self.sections[key] = section
            self.body_layout.addWidget(section)
        self.body_layout.addStretch(1)

        self._build_tags()
        self.info_form = _form()
        self.sections["info"].body_layout.addLayout(self.info_form)
        self._build_dates()
        self.details_form = _form()
        self.sections["details"].body_layout.addLayout(self.details_form)
        self._build_cover()
        self._build_convert()

        self.placeholder = _label("No Selection", "Secondary")
        self.placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)

        scroll = QScrollArea()
        scroll.setObjectName("InspectorScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(body)
        self.scroll = scroll

        self.splitter = QSplitter(Qt.Orientation.Vertical)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(1)
        self.splitter.addWidget(preview_box)
        self.splitter.addWidget(scroll)
        self.splitter.setStretchFactor(1, 1)
        state = self.settings.raw("inspector/splitter")
        if state is not None:
            self.splitter.restoreState(state)
        else:
            self.splitter.setSizes([260, 500])
        self.splitter.splitterMoved.connect(
            lambda *_: self.settings.set_raw("inspector/splitter", self.splitter.saveState()))

        footer = QWidget()
        footer.setObjectName("FooterBar")
        footer.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        row = QHBoxLayout(footer)
        row.setContentsMargins(10, 8, 10, 8)
        self.trash_button = QPushButton(icon("trash"), "Move to Trash")
        self.trash_button.setToolTip("Move the selected items to the Trash (⌘⌫)")
        self.trash_button.clicked.connect(self.trash_requested)
        self.dirty_label = _label("", "DirtyLabel")
        self.revert_button = QPushButton("Revert")
        self.revert_button.clicked.connect(self.revert)
        self.save_button = QPushButton("Save")
        self.save_button.setDefault(True)
        self.save_button.setToolTip("Save changes (⌘S)")
        self.save_button.clicked.connect(lambda: self.save())
        row.addWidget(self.trash_button)
        row.addStretch(1)
        row.addWidget(self.dirty_label)
        row.addWidget(self.revert_button)
        row.addWidget(self.save_button)
        self.footer = footer

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.splitter, 1)
        layout.addWidget(self.placeholder, 1)
        layout.addWidget(footer)

    def _build_tags(self):
        self.tags_edit = QLineEdit()
        self.tags_edit.setPlaceholderText("e.g. Red, Work, Holiday")
        self.tags_edit.setToolTip("Finder tags, separated by commas. Red, Orange, Yellow, Green, "
                                  "Blue, Purple and Gray show as coloured tags in Finder.")
        self.tags_edit.textEdited.connect(self._mark_dirty)
        self.tags_dots = _label("", "Secondary")
        self.tags_dots.hide()
        self.tags_edit.textChanged.connect(self._update_tag_dots)
        self.sections["tags"].body_layout.addWidget(self.tags_edit)
        self.sections["tags"].body_layout.addWidget(self.tags_dots)

    def _update_tag_dots(self, text):
        parts = []
        for name in [t.strip() for t in text.split(",") if t.strip()]:
            color = macos.TAG_COLOR_HEX.get(macos.TAG_COLORS.get(name, 0), "#8e8e93")
            parts.append(f'<span style="color:{color}">●</span> {name}')
        self.tags_dots.setText("&nbsp;&nbsp;".join(parts))
        self.tags_dots.setVisible(bool(parts))

    def _build_dates(self):
        body = self.sections["dates"].body_layout
        self.current_dates_form = _form()
        body.addLayout(self.current_dates_form)

        self.date_editor = DateTimeEditor()
        self.date_editor.changed.connect(self._mark_dates_dirty)
        body.addSpacing(4)
        body.addWidget(self.date_editor)

        fill_row = QHBoxLayout()
        fill_row.addWidget(_label("Fill from:"))
        self.fill_combo = NoScrollComboBox()
        self.fill_combo.activated.connect(self._fill_from)
        fill_row.addWidget(self.fill_combo, 1)
        now = QPushButton("Now")
        now.clicked.connect(lambda: (self.date_editor.set_value(
            datetime.datetime.now().replace(microsecond=0)), self._mark_dates_dirty()))
        fill_row.addWidget(now)
        body.addLayout(fill_row)

        body.addWidget(_label("When saving, set this date as the file's:"))
        self.target_embedded = QCheckBox()
        self.target_created = QCheckBox("Created date (Finder)")
        self.target_modified = QCheckBox("Modified date (Finder)")
        for box in (self.target_embedded, self.target_created, self.target_modified):
            box.setChecked(True)
            box.toggled.connect(lambda *_: self._dates_dirty and self._mark_dirty())
            body.addWidget(box)
        self.date_note = _label("", "Note")
        self.date_note.setWordWrap(True)
        body.addWidget(self.date_note)

    def _build_cover(self):
        row = QHBoxLayout()
        self.cover_label = QLabel()
        self.cover_label.setFixedSize(96, 96)
        self.cover_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cover_label.setFrameShape(QFrame.Shape.StyledPanel)
        buttons = QVBoxLayout()
        change = QPushButton("Choose Image…")
        change.clicked.connect(self._pick_cover)
        self.remove_cover_button = QPushButton("Remove")
        self.remove_cover_button.clicked.connect(self._remove_cover)
        buttons.addWidget(change)
        buttons.addWidget(self.remove_cover_button)
        buttons.addStretch(1)
        row.addWidget(self.cover_label)
        row.addLayout(buttons)
        row.addStretch(1)
        self.sections["cover"].body_layout.addLayout(row)
        self.reset_cover_button = QPushButton("Reset Cover for Spotify…")
        self.reset_cover_button.setToolTip(
            "Re-embeds the cover so Spotify and other players can read it")
        self.reset_cover_button.clicked.connect(self._reset_cover)
        self.sections["cover"].body_layout.addWidget(self.reset_cover_button)

    def _build_convert(self):
        row = QHBoxLayout()
        self.convert_combo = NoScrollComboBox()
        button = QPushButton("Convert…")
        button.clicked.connect(self._convert)
        row.addWidget(self.convert_combo, 1)
        row.addWidget(button)
        body = self.sections["convert"].body_layout
        body.addLayout(row)
        note = _label("Creates a new file next to this one; the original is kept.", "Secondary")
        note.setWordWrap(True)
        body.addWidget(note)

    # ---------------- showing files ----------------

    def show_paths(self, paths: List[Path]):
        if self._busy:
            self._queued = paths
            return
        self.paths = list(paths)
        self.generation += 1
        self.loaded = None
        self.batch = None
        self._signatures = None
        self._refreshing = self._stale = False
        self._set_dirty(False)
        self._dates_dirty = False
        self._pending_cover = None
        if self.player.current_path and self.player.current_path not in paths:
            self.player.unload()

        has_one_file = len(paths) == 1 and paths[0].is_file()
        is_batch = can_batch_edit(paths)
        can_edit = has_one_file or is_batch
        self._summary_only = not can_edit
        self.placeholder.setVisible(not paths)
        self.splitter.setVisible(bool(paths))
        self.footer.setVisible(bool(paths))
        self.save_button.setVisible(can_edit)
        self.revert_button.setVisible(can_edit)
        self.dirty_label.setVisible(can_edit)
        self.name_edit.setEnabled(has_one_file)
        self.error_label.hide()
        for section in self.sections.values():
            section.setVisible(False)
        if not paths:
            return

        if not has_one_file:
            self._show_summary(paths)
            if is_batch:
                self._show_batch_title()
                self.subtitle.setText("Loading…")
                self._start_loading()
            elif sum(is_audio(p) for p in paths) > 1:
                self._show_note("To edit songs together, select only audio files.")
            return
        path = paths[0]
        self.name_edit.setText(path.name)
        self.subtitle.setText("Loading…")
        self.preview_stack.setCurrentWidget(self.image_view)
        self.image_view.set_poster(self._system_icon(path))
        self._start_loading()

    def _start_loading(self):
        generation = self.generation
        if len(self.paths) == 1 and self.batch is None:
            self._pool.start(_LoadJob(generation, self.paths[0], self._signals))
        else:
            self._pool.start(_LoadBatchJob(generation, self.paths, self._signals,
                                           lambda: generation != self.generation))

    def _show_batch_title(self):
        count = len(self.paths)
        self.name_edit.setText(f"{count} audio file{'s' if count != 1 else ''}")

    def _system_icon(self, path: Path) -> QImage:
        return self._icons.icon(QFileInfo(str(path))).pixmap(QSize(128, 128)).toImage()

    def _show_summary(self, paths):
        """A folder, or several items, selected: show a short summary only."""
        self.preview_stack.setCurrentWidget(self.image_view)
        self.image_view.set_poster(self._system_icon(paths[0]))
        if len(paths) == 1:
            self.name_edit.setText(paths[0].name)
            self.subtitle.setText(kind_name(paths[0]))
        else:
            self.name_edit.setText(f"{len(paths)} items")
            total = sum(p.stat().st_size for p in paths if p.is_file())
            self.subtitle.setText(f"{human_size(total)} in files")
        self.trash_button.setText("Move to Trash")

    def _show_note(self, text):
        self.error_label.setText(text)
        self.error_label.show()

    def _visible(self, key):
        return key in self.settings.get("inspector/visible_sections")

    def _on_loaded(self, generation, loaded: LoadedFile):
        if generation != self.generation:
            return  # the user has already moved on to another file
        self._signatures = {loaded.path: loaded.signature}
        if self._refreshing:
            self._refreshing = False
            if self._dirty:
                self._mark_stale()
                return
            if loaded == self.loaded:
                return
            if (self.player.current_path == loaded.path and not self.player.is_playing()
                    and (loaded.size, loaded.modified) != (self.loaded.size, self.loaded.modified)):
                self.player.unload()  # reopen the new version
        restore_view = self._remember_view()
        self.loaded = loaded
        self.error_label.hide()
        self.subtitle.setText(f"{loaded.kind_text} — {human_size(loaded.size)}")
        if loaded.error:
            self._show_note(loaded.error)

        # Preview / player
        if loaded.kind in ("video", "audio"):
            self.preview_stack.setCurrentWidget(self.player)
            poster = loaded.preview or self._system_icon(loaded.path)
            if self.player.current_path != loaded.path:
                self.player.load(loaded.path, poster, has_video=loaded.kind == "video")
            elif loaded.kind == "audio":
                self.player.surface.set_poster(poster)
        else:
            self.image_view.set_poster(loaded.preview or self._system_icon(loaded.path))

        self.tags_edit.setText(", ".join(loaded.tags))
        self._fill_info(loaded)
        self._fill_dates(loaded)
        self._fill_details(loaded)
        if loaded.supports_cover:
            self._show_cover(loaded.cover)
        if loaded.kind == "image":
            current = loaded.path.suffix.lower()
            self.convert_combo.clear()
            self.convert_combo.addItems([f for f, ext in config.CONVERTIBLE_IMAGE_FORMATS.items()
                                         if ext != current and not (current == ".jpeg" and f == "JPEG")])

        self.sections["tags"].setVisible(self._visible("tags"))
        self.sections["info"].setVisible(self._visible("info"))
        self.sections["dates"].setVisible(self._visible("dates"))
        self.sections["details"].setVisible(self._visible("details") and bool(loaded.fields))
        self.sections["cover"].setVisible(self._visible("cover") and loaded.supports_cover)
        self.reset_cover_button.setVisible(loaded.kind == "audio")
        self.sections["convert"].setVisible(self._visible("convert") and loaded.kind == "image")
        self._set_dirty(False)
        restore_view()

    def _on_batch_loaded(self, generation, batch, error):
        if generation != self.generation:
            return
        if error:
            self.subtitle.setText("")
            self._show_note(error)
            return
        self._signatures = batch.signatures
        if self._refreshing:
            self._refreshing = False
            if self._dirty:
                self._mark_stale()
                return
            if batch == self.batch:
                return
        restore_view = self._remember_view()
        self.batch = batch
        self.error_label.hide()
        self.subtitle.setText(f"{human_size(batch.size)} — changes apply to every selected file")
        _clear_form(self.details_form)
        self.field_widgets, self.batch_editors = {}, {}
        for shared in batch.fields:
            editor = BatchFieldEditor(shared)
            editor.changed.connect(self._mark_dirty)
            self.batch_editors[shared.key] = editor
            self.details_form.addRow(_label(shared.label), editor)
        cover = QImage.fromData(batch.cover) if batch.cover else None
        self._show_cover(cover, mixed=batch.covers_mixed)
        has_cover = cover is not None and not cover.isNull()
        self.image_view.set_poster(cover if has_cover else self._system_icon(self.paths[0]))
        self.sections["details"].setVisible(self._visible("details"))
        self.sections["cover"].setVisible(self._visible("cover"))
        self.reset_cover_button.show()
        self._set_dirty(False)
        restore_view()

    # ---------------- changes made by other apps ----------------

    def files_checked(self, generation, signatures):
        """Re-read the shown files if they no longer match what was read."""
        if generation != self.generation or self._busy or self._refreshing or not signatures:
            return
        if None in signatures.values():
            return  # deleted or renamed: the file list drops them from the selection
        if self._signatures is None:
            if self._summary_only:
                self._signatures = signatures
            return  # otherwise still loading
        if signatures != self._signatures:
            self._signatures = signatures
            self._stale = True
        if not self._stale:
            return
        if self._dirty:
            self._mark_stale()
        elif self._summary_only:
            self._stale = False
            self._show_summary(self.paths)
        else:
            self._stale = False
            self._refreshing = True
            self.generation += 1
            self._start_loading()

    def drop_missing(self, remaining: List[Path]):
        """Some selected songs were deleted by another app; keep the edits for the rest."""
        self.paths = list(remaining)
        self.generation += 1
        self._refreshing = False
        if self._signatures:
            self._signatures = {p: s for p, s in self._signatures.items() if p in remaining}
        self._show_batch_title()

    def _can_edit(self) -> bool:
        return self.loaded is not None or self.batch is not None

    def _mark_stale(self):
        self._stale = True
        self._show_note("Changed by another app. Save writes only the fields you edited; "
                        "Revert loads the new version.")

    def _remember_view(self):
        """Returns a function that puts back the scroll position and the focused field."""
        def editors():
            return {**self.field_widgets, **{k: e.edit for k, e in self.batch_editors.items()}}
        if not self._can_edit():
            return lambda: None
        scroll = self.scroll.verticalScrollBar().value()
        current = self.window().focusWidget()  # (also right while another app is in front)
        focused = next((key for key, w in editors().items() if w is current), None)

        def restore():
            if focused in editors():
                editors()[focused].setFocus()
            self.scroll.verticalScrollBar().setValue(scroll)
        return lambda: QTimer.singleShot(0, restore)  # once the new fields are laid out

    def _fill_info(self, loaded):
        _clear_form(self.info_form)
        rows = [("Kind", loaded.kind_text), ("Size", f"{human_size(loaded.size)} "
                                                    f"({loaded.size:,} bytes)"),
                ("Where", str(loaded.path.parent))] + list(loaded.info)
        for label, value in rows:
            self.info_form.addRow(_label(label), _value_label(value))

    def _fill_dates(self, loaded):
        _clear_form(self.current_dates_form)
        rows = []
        if loaded.embedded_supported:
            rows.append((loaded.embedded_label, loaded.embedded_date))
        rows += [("Created", loaded.created), ("Modified", loaded.modified)]
        self.fill_combo.clear()
        for label, value in rows:
            text = value.strftime(DATE_FMT) if value else "—"
            self.current_dates_form.addRow(_label(label), _value_label(text))
            if value:
                self.fill_combo.addItem(label, value)
        start = loaded.embedded_date or loaded.created or datetime.datetime.now()
        self.date_editor.set_value(start)
        self.target_embedded.setText(f"{loaded.embedded_label} (inside the file)"
                                     if loaded.embedded_supported else "Embedded date (not supported)")
        self.target_embedded.setEnabled(loaded.embedded_supported)
        self.target_embedded.setChecked(loaded.embedded_supported)
        self.date_note.setText(loaded.note or "")
        self.date_note.setVisible(bool(loaded.note))
        self._dates_dirty = False

    def _fill_details(self, loaded):
        _clear_form(self.details_form)
        self.field_widgets, self.batch_editors = {}, {}
        for spec in loaded.fields:
            if spec.multiline:
                widget = QPlainTextEdit(spec.value)
                widget.setFixedHeight(64)
                widget.setTabChangesFocus(True)
                widget.textChanged.connect(self._mark_dirty)
            else:
                widget = QLineEdit(spec.value)
                widget.setPlaceholderText(spec.placeholder)
                widget.textEdited.connect(self._mark_dirty)
            self.field_widgets[spec.key] = widget
            self.details_form.addRow(_label(spec.label), widget)

    def _show_cover(self, image: Optional[QImage], mixed=False):
        if mixed:
            self.cover_label.clear()
            self.cover_label.setText("Multiple\ncovers")
        elif image is None or image.isNull():
            self.cover_label.clear()
            self.cover_label.setText("No cover")
        else:
            self.cover_label.setPixmap(QPixmap.fromImage(image).scaled(
                96, 96, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        self.remove_cover_button.setEnabled(
            mixed or (image is not None and not image.isNull()))
        self.reset_cover_button.setEnabled(self.remove_cover_button.isEnabled())

    # ---------------- editing state ----------------

    def _mark_dirty(self, *_):
        if self.loaded is not None:
            self._set_dirty(True)
        elif self.batch is not None:
            self._set_dirty(not self._collect_batch_changes().is_empty())

    def _mark_dates_dirty(self):
        if self.loaded is not None:
            self._dates_dirty = True
            self._set_dirty(True)

    def _set_dirty(self, dirty):
        self._dirty = dirty
        self.save_button.setEnabled(dirty and not self._busy)
        self.revert_button.setEnabled(dirty and not self._busy)
        self.dirty_label.setText("Edited" if dirty else "")

    def has_unsaved_changes(self) -> bool:
        return self._dirty and (self.loaded is not None or self.batch is not None)

    def _fill_from(self, index):
        value = self.fill_combo.itemData(index)
        if value:
            self.date_editor.set_value(value)
            self._mark_dates_dirty()

    def revert(self):
        if self.loaded or self.batch:
            self.show_paths(self.paths)

    def _pick_cover(self):
        file, _ = QFileDialog.getOpenFileName(self, "Choose Cover Art", str(Path.home()),
                                              "Images (*.jpg *.jpeg *.png *.heic *.tif *.tiff *.webp *.bmp)")
        if not file:
            return
        image = make_thumbnail(Path(file), 400)
        if image is None:
            QMessageBox.warning(self, "Couldn't open image", "That image couldn't be read.")
            return
        self._pending_cover = Path(file)
        self._show_cover(image)
        self.image_view.set_poster(image)
        self.player.surface.set_poster(image)
        self._mark_dirty()

    def _reset_cover(self):
        if self._busy or not self._can_edit():
            return
        if self.batch is not None:
            what = f"these {len(self.paths)} songs"
            artist = next((f for f in self.batch.fields if f.key == "artist"), None)
            no_artist = artist is not None and "" in artist.values
            warning = "Some of these songs have no Artist."
        else:
            what = f"“{self.loaded.path.name}”"
            artist = self.field_widgets.get("artist")
            no_artist = artist is not None and not artist.text().strip()
            warning = "This song has no Artist."
        text = ("The cover is saved again inside the file as a plain square JPEG of at most "
                "1000 × 1000 pixels, marked as the front cover, and old or duplicate cover data is "
                "removed. The sound and other details stay the same.\n\n"
                "Larger covers are shrunk, which can't be undone.")
        if self.has_unsaved_changes():
            text += " Your unsaved edits are saved too."
        if no_artist:
            text += f"\n\n{warning} That can also stop Spotify showing the cover, so fill it in."
        text += ("\n\nAfterwards, in Spotify's settings turn local files off, quit Spotify, "
                 "reopen it and turn them back on.")
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setText(f"Reset the cover art of {what}?")
        box.setInformativeText(text)
        box.setStandardButtons(QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Ok)
        box.button(QMessageBox.StandardButton.Ok).setText("Reset Cover")
        box.setDefaultButton(QMessageBox.StandardButton.Ok)
        if box.exec() == QMessageBox.StandardButton.Ok:
            self.save(rebuild_cover=True)

    def _remove_cover(self):
        self._pending_cover = REMOVE_COVER
        self._show_cover(None)
        for view in (self.image_view, self.player.surface):
            view.set_poster(self._system_icon(self.paths[0]))
        self._mark_dirty()

    def _collect_changes(self) -> Changes:
        loaded = self.loaded
        changes = Changes()
        name = self.name_edit.text().strip()
        if name and name != loaded.path.name:
            changes.new_name = name
        for spec in loaded.fields:
            widget = self.field_widgets.get(spec.key)
            if widget is None:
                continue
            text = widget.toPlainText() if isinstance(widget, QPlainTextEdit) else widget.text()
            if text != spec.value:
                changes.values[spec.key] = text
        changes.cover = self._pending_cover
        tags = [t.strip() for t in self.tags_edit.text().split(",") if t.strip()]
        if tags != loaded.tags:
            changes.tags = tags
        if self._dates_dirty:
            changes.date = self.date_editor.value()
            targets = set()
            if self.target_embedded.isChecked() and loaded.embedded_supported:
                targets.add(EMBEDDED)
            if self.target_created.isChecked():
                targets.add(CREATED)
            if self.target_modified.isChecked():
                targets.add(MODIFIED)
            changes.date_targets = targets
        return changes

    def _collect_batch_changes(self) -> Changes:
        values = {key: editor.new_value() for key, editor in self.batch_editors.items()}
        return Changes(values={k: v for k, v in values.items() if v is not None},
                       cover=self._pending_cover)

    # ---------------- saving ----------------

    def save(self, wait=False, rebuild_cover=False) -> bool:
        """Save edits. With wait=True, blocks until done (used when switching files)."""
        if self._busy or not (self.has_unsaved_changes() or rebuild_cover):
            return True
        if self.batch is not None:
            return self._save_batch(wait, rebuild_cover)
        changes = self._collect_changes()
        changes.rebuild_cover = rebuild_cover
        if changes.is_empty():
            self._set_dirty(False)
            return True
        path = self.loaded.path
        if self.player.current_path == path:
            self.player.unload()  # release the file while it's rewritten
        if wait:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                new_path = editing.apply_changes(path, changes)
            except Exception as e:
                QApplication.restoreOverrideCursor()
                QMessageBox.warning(self, "Couldn't save changes", str(e))
                return False
            QApplication.restoreOverrideCursor()
            self._after_save(path, new_path)
            return True
        self._busy = True
        self._saving_path = path
        self.setEnabled(False)
        self.dirty_label.setText("Saving…")
        self.status.emit(f"Saving “{path.name}”…")
        self._pool.start(_SaveJob(path, changes, self._signals))
        return True

    def _on_saved(self, new_path, error):
        self._busy = False
        self.setEnabled(True)
        old_path = self._saving_path
        if error:
            self._set_dirty(self._dirty)  # keep any edits so they can be corrected
            QMessageBox.warning(self, "Couldn't save changes", error)
            self._show_queued()
            return
        self._after_save(old_path, new_path)
        if self._queued is not None:
            self._queued = [new_path if p == old_path else p for p in self._queued]
            self._show_queued()

    def _show_queued(self):
        """Show whatever was selected while a save was running."""
        if self._queued is not None:
            queued, self._queued = self._queued, None
            self.show_paths(queued)

    def _save_batch(self, wait, rebuild_cover=False) -> bool:
        changes = self._collect_batch_changes()
        changes.rebuild_cover = rebuild_cover
        self._busy = True
        self.setEnabled(False)
        self._on_batch_progress(0, len(self.paths))
        self._pool.start(_SaveBatchJob(self.paths, changes, self._signals))
        if wait:
            self.finish_saving()
            return self._batch_ok
        return True

    def finish_saving(self):
        """Wait for a running save. The window keeps painting but ignores input."""
        if not self._busy:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        loop = QEventLoop()
        self._signals.saved.connect(loop.quit)
        self._signals.batch_saved.connect(loop.quit)
        loop.exec(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
        QApplication.restoreOverrideCursor()

    def _on_batch_progress(self, done, total):
        self.dirty_label.setText("Saving…")
        self.status.emit(f"Saving {done} of {total} files…")

    def _on_batch_saved(self, result):
        self._busy = False
        self._batch_ok = not result.errors
        self.setEnabled(True)
        count = len(result.saved)
        if count:
            self.status.emit(f"Saved changes to {count} file{'s' if count != 1 else ''}")
            self.show_paths(self.paths)
        else:
            self.status.emit("Nothing was saved")
            self._set_dirty(self._dirty)  # keep any edits so they can be corrected
        if result.errors:
            # Shown once the event loop is free, so finish_saving() isn't held up by it.
            QTimer.singleShot(0, lambda: self._report_batch_errors(result))
        self._show_queued()

    def _report_batch_errors(self, result):
        lines = [f"{path.name}: {error}" for path, error in result.errors]
        if len(lines) > 10:
            lines = lines[:10] + [f"…and {len(lines) - 10} more"]
        count = len(result.saved)
        saved = (f"The other {count} {'was' if count == 1 else 'were'} saved." if count
                 else "No files were changed.")
        QMessageBox.warning(self, "Couldn't save some files", saved + "\n\n" + "\n".join(lines))

    def _after_save(self, old_path, new_path):
        self.status.emit(f"Saved changes to “{new_path.name}”")
        self._set_dirty(False)
        self.saved.emit(str(old_path), str(new_path))
        self.show_paths([new_path])

    def maybe_save(self) -> bool:
        """Ask about unsaved edits before showing something else. False = cancel."""
        if self._busy or not self.has_unsaved_changes():
            return True  # (while saving, show_paths() waits its turn)
        if not any(p.exists() for p in self.paths):
            self._set_dirty(False)
            self.status.emit("Unsaved edits were dropped: the file was moved or deleted by another app")
            return True
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        what = f"“{self.loaded.path.name}”" if self.loaded else f"{len(self.paths)} audio files"
        box.setText(f"Save changes to {what}?")
        box.setInformativeText("Your edits will be lost if you don't save them.")
        box.setStandardButtons(QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
                               | QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(QMessageBox.StandardButton.Save)
        choice = box.exec()
        if choice == QMessageBox.StandardButton.Cancel:
            return False
        if choice == QMessageBox.StandardButton.Save:
            return self.save(wait=True)
        self._set_dirty(False)
        return True

    # ---------------- other actions ----------------

    def release(self, paths: List[Path]):
        """Stop playing any of these files (before they're moved or deleted)."""
        if self.player.current_path in paths:
            self.player.unload()

    def _quick_look(self):
        if self.loaded:
            macos.quick_look(self.loaded.path)

    def _convert(self):
        if not self.loaded:
            return
        fmt = self.convert_combo.currentText()
        if not fmt:
            return
        src = self.loaded.path
        target = src.with_suffix(config.CONVERTIBLE_IMAGE_FORMATS[fmt])
        if target.exists():
            answer = QMessageBox.question(
                self, "Replace file?", f"“{target.name}” already exists. Replace it?")
            if answer != QMessageBox.StandardButton.Yes:
                return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            convert_image(src, fmt, target)
        except Exception as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Conversion failed", str(e))
            return
        QApplication.restoreOverrideCursor()
        self.status.emit(f"Created “{target.name}”")
        self.converted.emit(str(target))

    def _on_setting(self, key):
        if key == "inspector/visible_sections" and not self._dirty \
                and (self.loaded or self.batch):
            self.show_paths(self.paths)


def _clear_form(form: QFormLayout):
    while form.rowCount():
        form.removeRow(0)
