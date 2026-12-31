"""Main window: toolbar, folder tree, file views (Icons /
List / Columns), path bar, status bar — plus the inspector on the right."""

from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import QDir, QFileInfo, QItemSelectionModel, QSize, QStorageInfo, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QActionGroup, QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QAbstractSpinBox, QApplication, QCheckBox, QColumnView, QInputDialog,
    QLabel, QLineEdit, QListView, QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QSizePolicy,
    QSlider, QSplitter, QStackedWidget, QTreeView, QVBoxLayout, QWidget,
)

from media_manager import APP_NAME, editing, macos
from media_manager.ui import theme
from media_manager.ui.file_model import KIND, MODIFIED, NAME, SIZE, FileModel
from media_manager.ui.icons import icon
from media_manager.ui.inspector import Inspector
from media_manager.ui.live import LiveUpdater
from media_manager.ui.path_bar import PathBar
from media_manager.ui.preferences import PreferencesDialog
from media_manager.ui.sidebar import FolderTree
from media_manager.ui.thumbnails import ThumbnailProvider

VIEW_MODES = ["icons", "list", "columns"]
SORT_COLUMNS = [(NAME, "Name"), (KIND, "Kind"), (MODIFIED, "Date Modified"), (SIZE, "Size")]


def _typing_in_text_field() -> bool:
    return isinstance(QApplication.focusWidget(), (QLineEdit, QPlainTextEdit, QAbstractSpinBox))


class MainWindow(QMainWindow):
    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        self.setWindowTitle(APP_NAME)
        self.setUnifiedTitleAndToolBarOnMac(True)
        self.resize(1280, 800)
        self.setMinimumSize(900, 560)

        self.current_dir: Optional[Path] = None
        self._history: List[Path] = []
        self._history_index = -1
        self._restoring_selection = False
        self._shown_paths: List[Path] = []

        self.thumbnails = ThumbnailProvider()
        self.model = FileModel(self.thumbnails, self)
        self.model.set_show_hidden(settings.get("view/show_hidden"))
        self.model.show_thumbnails = settings.get("view/show_thumbnails")
        self.model.directoryLoaded.connect(lambda *_: self._update_status())
        self.model.rowsInserted.connect(lambda *_: self._status_timer.start())
        self.model.rowsRemoved.connect(lambda *_: self._status_timer.start())
        self.model.fileRenamed.connect(self._on_file_renamed)
        self._status_timer = QTimer(self, singleShot=True, interval=150)
        self._status_timer.timeout.connect(self._update_status)

        self._build_views()
        self._build_panels()
        self._build_actions()
        self._build_toolbar()
        self._build_menus()
        self._build_status_bar()
        self._restore_state()
        self._apply_panel_visibility()

        settings.changed.connect(self._on_setting_changed)
        QApplication.styleHints().colorSchemeChanged.connect(
            lambda *_: QApplication.instance().setStyleSheet(theme.build_stylesheet()))

        self.navigate(self._start_folder())
        self.live = LiveUpdater(self)
        self.live.folder_missing.connect(self._leave_missing_folder)

    # ======================= construction =======================

    def _build_views(self):
        self.icon_view = QListView()
        self.icon_view.setViewMode(QListView.ViewMode.IconMode)
        self.icon_view.setResizeMode(QListView.ResizeMode.Adjust)
        self.icon_view.setMovement(QListView.Movement.Static)
        self.icon_view.setWordWrap(True)
        self.icon_view.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.icon_view.setLayoutMode(QListView.LayoutMode.Batched)
        self.icon_view.setBatchSize(300)
        self.icon_view.setSpacing(6)

        self.list_view = QTreeView()
        self.list_view.setUniformRowHeights(True)
        self.list_view.setAlternatingRowColors(True)
        self.list_view.setAllColumnsShowFocus(True)
        self.list_view.setExpandsOnDoubleClick(False)
        self.list_view.setIconSize(QSize(18, 18))
        self.list_view.setAnimated(False)
        header = self.list_view.header()
        header.setSectionsMovable(True)
        header.setStretchLastSection(False)
        header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        header.customContextMenuRequested.connect(self._header_menu)

        self.column_view = QColumnView()
        self.column_view.setResizeGripsVisible(True)

        self.views = [self.icon_view, self.list_view, self.column_view]
        for view in self.views:
            view.setModel(self.model)
            view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
            view.setEditTriggers(QAbstractItemView.EditTrigger.EditKeyPressed)  # Return renames
            view.setDragEnabled(True)
            view.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
            view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            view.customContextMenuRequested.connect(lambda pos, v=view: self._context_menu(v, pos))
            view.doubleClicked.connect(self._open_index)
            view.setFrameShape(QListView.Shape.NoFrame)

        # One selection shared by all three views, so switching view keeps it.
        self.selection = self.icon_view.selectionModel()
        self.list_view.setSelectionModel(self.selection)
        self.column_view.setSelectionModel(self.selection)
        self.selection.selectionChanged.connect(lambda *_: self._selection_timer.start())
        self._selection_timer = QTimer(self, singleShot=True, interval=0)
        self._selection_timer.timeout.connect(self._on_selection_changed)

        self.view_stack = QStackedWidget()
        for view in self.views:
            self.view_stack.addWidget(view)
        QShortcut(QKeySequence(Qt.Key.Key_Space), self.view_stack, self.quick_look,
                  context=Qt.ShortcutContext.WidgetWithChildrenShortcut)

    def _build_panels(self):
        self.sidebar = FolderTree(self.settings)
        self.sidebar.folder_clicked.connect(lambda p: self.navigate(Path(p)))
        self.sidebar.new_folder_requested.connect(lambda p: self.new_folder(Path(p)))
        sidebar_panel = QWidget()
        sidebar_panel.setObjectName("SidebarPanel")
        sidebar_panel.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        sl = QVBoxLayout(sidebar_panel)
        sl.setContentsMargins(0, 4, 0, 0)
        sl.addWidget(self.sidebar)
        self.sidebar_panel = sidebar_panel

        self.path_bar = PathBar()
        self.path_bar.folder_clicked.connect(lambda p: self.navigate(Path(p)))
        center = QWidget()
        cl = QVBoxLayout(center)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        cl.addWidget(self.view_stack, 1)
        cl.addWidget(self.path_bar)

        self.inspector = Inspector(self.settings)
        self.inspector.saved.connect(self._on_saved)
        self.inspector.trash_requested.connect(lambda: self.move_to_trash())
        self.inspector.converted.connect(lambda p: self._select_when_ready(Path(p)))
        self.inspector.status.connect(lambda msg: self.statusBar().showMessage(msg, 5000))

        self.splitter = QSplitter()
        self.splitter.setHandleWidth(1)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.addWidget(self.sidebar_panel)
        self.splitter.addWidget(center)
        self.splitter.addWidget(self.inspector)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([230, 680, 360])
        self.sidebar_panel.setMinimumWidth(160)
        self.inspector.setMinimumWidth(300)
        self.setCentralWidget(self.splitter)

    def _action(self, text, slot, shortcut=None, icon_name=None, checkable=False, tip=None):
        action = QAction(text, self)
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
        if icon_name:
            action.setIcon(icon(icon_name))
        action.setCheckable(checkable)
        action.setToolTip(tip or text)
        action.triggered.connect(slot)
        return action

    def _build_actions(self):
        a = self._action
        self.back_action = a("Back", self.go_back, "Ctrl+[", "chevron.left")
        self.forward_action = a("Forward", self.go_forward, "Ctrl+]", "chevron.right")
        self.up_action = a("Enclosing Folder", self.go_up, "Ctrl+Up", "arrow.up",
                           tip="Up to the enclosing folder (⌘↑)")
        self.trash_action = a("Move to Trash", lambda: self._shortcut_guard(self.move_to_trash),
                              "Ctrl+Backspace", "trash", tip="Move to Trash (⌘⌫)")
        self.delete_action = a("Delete Immediately…",
                               lambda: self._shortcut_guard(lambda: self.move_to_trash(True)),
                               "Ctrl+Alt+Backspace")
        self.open_action = a("Open", lambda: self._shortcut_guard(self.open_selected), "Ctrl+O")
        self.open_down_action = a("Open", lambda: self._shortcut_guard(self.open_selected), "Ctrl+Down")
        self.quicklook_action = a("Quick Look", self.quick_look, "Ctrl+Y")
        self.reveal_action = a("Show in Finder", self.reveal_selected, "Ctrl+Shift+R")
        self.rename_action = a("Rename", self.rename_selected)
        self.duplicate_action = a("Duplicate", lambda: self._shortcut_guard(self.duplicate_selected),
                                  "Ctrl+D")
        self.new_folder_action = a("New Folder", self.new_folder, "Ctrl+Shift+N")
        self.copy_path_action = a("Copy Path", self.copy_path, "Ctrl+Alt+C")
        self.save_action = a("Save Changes", lambda: self.inspector.save(), "Ctrl+S")
        self.revert_action = a("Revert Changes", self.inspector.revert)
        self.goto_action = a("Go to Folder…", self.go_to_folder, "Ctrl+Shift+G")
        self.prefs_action = a("Settings…", self.show_preferences, "Ctrl+,")
        self.prefs_action.setMenuRole(QAction.MenuRole.PreferencesRole)
        self.about_action = a(f"About {APP_NAME}", self._about)
        self.about_action.setMenuRole(QAction.MenuRole.AboutRole)

        self.view_group = QActionGroup(self)
        self.view_actions = {}
        for i, (mode, text, sf) in enumerate([("icons", "as Icons", "square.grid.2x2"),
                                              ("list", "as List", "list.bullet"),
                                              ("columns", "as Columns", "rectangle.split.3x1")]):
            act = a(text, lambda _=False, m=mode: self.settings.set("view/mode", m),
                    f"Ctrl+{i + 1}", sf, checkable=True, tip=f"View {text}")
            self.view_group.addAction(act)
            self.view_actions[mode] = act

        def toggle(key):
            return lambda checked: self.settings.set(key, checked)
        self.toggle_sidebar = a("Show Folder Tree", toggle("view/show_sidebar"), "Ctrl+Meta+S",
                                "sidebar.left", checkable=True, tip="Show/Hide Folder Tree")
        self.toggle_inspector = a("Show Inspector", toggle("view/show_inspector"), "Ctrl+Shift+P",
                                  "sidebar.right", checkable=True, tip="Show/Hide Inspector")
        self.toggle_path_bar = a("Show Path Bar", toggle("view/show_path_bar"), "Ctrl+Alt+P",
                                 checkable=True)
        self.toggle_status_bar = a("Show Status Bar", toggle("view/show_status_bar"), "Ctrl+/",
                                   checkable=True)
        self.toggle_hidden = a("Show Hidden Files", toggle("view/show_hidden"), "Ctrl+Shift+.",
                               checkable=True)
        self.toggle_thumbs = a("Show Thumbnails", toggle("view/show_thumbnails"), checkable=True)
        self.bigger_action = a("Bigger Icons", lambda: self._bump_icon_size(16), "Ctrl+=")
        self.smaller_action = a("Smaller Icons", lambda: self._bump_icon_size(-16), "Ctrl+-")

    def _build_toolbar(self):
        bar = self.addToolBar("Toolbar")
        bar.setObjectName("MainToolbar")
        bar.setMovable(False)
        bar.setFloatable(False)
        bar.setIconSize(QSize(18, 18))
        bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        bar.toggleViewAction().setVisible(False)
        bar.addAction(self.toggle_sidebar)
        bar.addSeparator()
        bar.addAction(self.back_action)
        bar.addAction(self.forward_action)
        bar.addAction(self.up_action)
        bar.addSeparator()
        for act in self.view_actions.values():
            bar.addAction(act)
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        bar.addWidget(spacer)
        bar.addAction(self.trash_action)
        bar.addAction(self.toggle_inspector)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter this folder")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icon("magnifyingglass"), QLineEdit.ActionPosition.LeadingPosition)
        self.search.setFixedWidth(220)
        self.search.textChanged.connect(self.model.set_search)
        bar.addWidget(self.search)
        QShortcut(QKeySequence("Ctrl+F"), self, lambda: (self.search.setFocus(),
                                                          self.search.selectAll()))

    def _build_menus(self):
        mb = self.menuBar()
        file_menu = mb.addMenu("File")
        for act in (self.new_folder_action, None, self.open_action, self.quicklook_action,
                    self.reveal_action, None, self.rename_action, self.duplicate_action,
                    self.copy_path_action, None, self.save_action,
                    self.revert_action, None, self.trash_action, self.delete_action,
                    self.prefs_action, self.about_action):
            file_menu.addSeparator() if act is None else file_menu.addAction(act)
        self.addAction(self.open_down_action)

        view_menu = mb.addMenu("View")
        for act in self.view_actions.values():
            view_menu.addAction(act)
        view_menu.addSeparator()
        sort_menu = view_menu.addMenu("Sort By")
        self.sort_group = QActionGroup(self)
        self.sort_actions = {}
        for col, text in SORT_COLUMNS:
            act = sort_menu.addAction(text, lambda c=col: self.sort_by(c))
            act.setCheckable(True)
            self.sort_group.addAction(act)
            self.sort_actions[col] = act
        sort_menu.addSeparator()
        self.descending_action = sort_menu.addAction(
            "Descending", lambda: self.sort_by(self.settings.get("view/sort_column"), toggle=True))
        self.descending_action.setCheckable(True)
        view_menu.addSeparator()
        for act in (self.bigger_action, self.smaller_action, None, self.toggle_sidebar,
                    self.toggle_inspector, self.toggle_path_bar, self.toggle_status_bar, None,
                    self.toggle_hidden, self.toggle_thumbs):
            view_menu.addSeparator() if act is None else view_menu.addAction(act)

        go_menu = mb.addMenu("Go")
        for act in (self.back_action, self.forward_action, self.up_action):
            go_menu.addAction(act)
        go_menu.addSeparator()
        home = Path.home()
        for text, path, key in [("Home", home, "Ctrl+Shift+H"), ("Desktop", home / "Desktop", "Ctrl+Shift+D"),
                                ("Documents", home / "Documents", "Ctrl+Shift+O"),
                                ("Downloads", home / "Downloads", "Ctrl+Alt+L"),
                                ("Pictures", home / "Pictures", None), ("Movies", home / "Movies", None),
                                ("Music", home / "Music", None),
                                ("Applications", Path("/Applications"), "Ctrl+Shift+A")]:
            if path.is_dir():
                act = go_menu.addAction(text, lambda p=path: self.navigate(p))
                if key:
                    act.setShortcut(QKeySequence(key))
        go_menu.addSeparator()
        go_menu.addAction(self.goto_action)

    def _build_status_bar(self):
        bar = self.statusBar()
        bar.setSizeGripEnabled(False)
        self.count_label = QLabel()
        self.count_label.setObjectName("Secondary")
        bar.addWidget(self.count_label, 1)
        self.size_slider = QSlider(Qt.Orientation.Horizontal)
        self.size_slider.setRange(32, 256)
        self.size_slider.setFixedWidth(120)
        self.size_slider.setToolTip("Icon size")
        self.size_slider.setValue(self.settings.get("view/icon_size"))
        self.size_slider.valueChanged.connect(lambda v: self.settings.set("view/icon_size", v))
        bar.addPermanentWidget(self.size_slider)

    # ======================= state =======================

    def _start_folder(self) -> Path:
        mode = self.settings.get("general/start")
        key = {"custom": "general/start_folder", "last": "general/last_folder"}.get(mode)
        folder = Path(self.settings.get(key)) if key else Path.home()
        return folder if folder.is_dir() else Path.home()

    def _restore_state(self):
        geometry = self.settings.raw("window/geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)
        sizes = self.settings.raw("window/splitter")
        if sizes is not None:
            self.splitter.restoreState(sizes)
        header = self.settings.raw("window/list_header")
        if header is not None:
            self.list_view.header().restoreState(header)
        else:
            self.list_view.setColumnWidth(NAME, 300)
            self.list_view.setColumnWidth(SIZE, 90)
            self.list_view.setColumnWidth(KIND, 150)
            self.list_view.setColumnWidth(MODIFIED, 170)
        col = self.settings.get("view/sort_column")
        order = (Qt.SortOrder.DescendingOrder if self.settings.get("view/sort_descending")
                 else Qt.SortOrder.AscendingOrder)
        self.list_view.header().setSortIndicator(col, order)
        self.list_view.setSortingEnabled(True)
        self.list_view.header().sortIndicatorChanged.connect(self._on_sort_indicator)
        self._sync_sort_actions()
        self._apply_icon_size(self.settings.get("view/icon_size"))
        self._apply_view_mode(self.settings.get("view/mode"))

    def closeEvent(self, event):
        self.inspector.finish_saving()
        if not self.inspector.maybe_save():
            event.ignore()
            return
        self.inspector.player.unload()
        self.settings.set_raw("window/geometry", self.saveGeometry())
        self.settings.set_raw("window/splitter", self.splitter.saveState())
        self.settings.set_raw("window/list_header", self.list_view.header().saveState())
        super().closeEvent(event)

    def _apply_panel_visibility(self):
        s = self.settings
        self.sidebar_panel.setVisible(s.get("view/show_sidebar"))
        self.inspector.setVisible(s.get("view/show_inspector"))
        self.path_bar.setVisible(s.get("view/show_path_bar"))
        self.statusBar().setVisible(s.get("view/show_status_bar"))
        self.toggle_sidebar.setChecked(s.get("view/show_sidebar"))
        self.toggle_inspector.setChecked(s.get("view/show_inspector"))
        self.toggle_path_bar.setChecked(s.get("view/show_path_bar"))
        self.toggle_status_bar.setChecked(s.get("view/show_status_bar"))
        self.toggle_hidden.setChecked(s.get("view/show_hidden"))
        self.toggle_thumbs.setChecked(s.get("view/show_thumbnails"))

    def _on_setting_changed(self, key):
        if key.startswith("view/show_"):
            if key == "view/show_hidden":
                self.model.set_show_hidden(self.settings.get(key))
                self.sidebar.refresh_all()
            elif key == "view/show_thumbnails":
                self.model.show_thumbnails = self.settings.get(key)
                self.thumbnails.clear()
                for view in self.views:
                    view.viewport().update()
            self._apply_panel_visibility()
        elif key == "view/icon_size":
            self._apply_icon_size(self.settings.get(key))
        elif key == "view/mode":
            self._apply_view_mode(self.settings.get(key))
        elif key.startswith("appearance/"):
            theme.apply_theme(QApplication.instance(), self.settings)
            self.sidebar.rebuild()
            self._apply_icon_size(self.settings.get("view/icon_size"))

    def _apply_view_mode(self, mode):
        if mode not in VIEW_MODES:
            mode = "icons"
        view = self.views[VIEW_MODES.index(mode)]
        self.view_stack.setCurrentWidget(view)
        self.view_actions[mode].setChecked(True)
        self.size_slider.setVisible(mode == "icons")
        if self.current_dir is not None:
            view.setRootIndex(self.model.index(str(self.current_dir)))
        current = self.selection.currentIndex()
        if current.isValid() and mode != "columns":
            view.scrollTo(current)
        view.setFocus()

    def _apply_icon_size(self, size):
        size = max(32, min(256, size))
        self.icon_view.setIconSize(QSize(size, size))
        line = self.icon_view.fontMetrics().height()
        self.icon_view.setGridSize(QSize(max(size + 28, 100), size + line * 2 + 18))
        if self.size_slider.value() != size:
            self.size_slider.setValue(size)

    def _bump_icon_size(self, delta):
        self.settings.set("view/icon_size", max(32, min(256, self.settings.get("view/icon_size") + delta)))

    # ======================= navigation =======================

    def navigate(self, folder: Path, record=True):
        folder = Path(folder).expanduser()
        if not folder.is_dir():
            QMessageBox.warning(self, "Folder not found", f"“{folder}” isn't a folder.")
            return
        if folder == self.current_dir:
            return
        if not self.inspector.maybe_save():
            return
        self.thumbnails.cancel_pending()
        self.current_dir = folder
        if record:
            del self._history[self._history_index + 1:]
            self._history.append(folder)
            self._history_index = len(self._history) - 1
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.model.set_search("")

        root = self.model.setRootPath(str(folder))
        for view in self.views:
            view.setRootIndex(root)
        self.selection.clearSelection()
        self.inspector.show_paths([])
        self._shown_paths = []

        self.back_action.setEnabled(self._history_index > 0)
        self.forward_action.setEnabled(self._history_index < len(self._history) - 1)
        self.up_action.setEnabled(folder.parent != folder)
        self.path_bar.set_path(str(folder))
        self.sidebar.highlight(str(folder))
        self.setWindowTitle(folder.name or "Macintosh HD")
        self.setWindowFilePath(str(folder))
        self.settings.set("general/last_folder", str(folder))
        self._update_status()
        self.view_stack.currentWidget().setFocus()

    def _leave_missing_folder(self):
        gone = self.current_dir
        parent = next(p for p in gone.parents if p.is_dir())
        self.navigate(parent)
        self.statusBar().showMessage(f"“{gone.name}” was moved, renamed or deleted", 5000)

    def go_back(self):
        if self._history_index > 0:
            self._history_index -= 1
            self.navigate(self._history[self._history_index], record=False)

    def go_forward(self):
        if self._history_index < len(self._history) - 1:
            self._history_index += 1
            self.navigate(self._history[self._history_index], record=False)

    def go_up(self):
        if self.current_dir and self.current_dir.parent != self.current_dir:
            previous = self.current_dir
            self.navigate(self.current_dir.parent)
            self._select_when_ready(previous)

    def go_to_folder(self):
        text, ok = QInputDialog.getText(self, "Go to Folder", "Folder path:",
                                        text=str(self.current_dir))
        if ok and text.strip():
            self.navigate(Path(text.strip()))

    # ======================= selection =======================

    def selected_paths(self) -> List[Path]:
        seen, result = set(), []
        for index in self.selection.selectedIndexes():
            if index.column() != NAME:
                continue
            path = self.model.filePath(index)
            if path not in seen:
                seen.add(path)
                result.append(Path(path))
        return result

    def _on_selection_changed(self):
        if self._restoring_selection:
            return
        paths = self.selected_paths()
        if paths == self._shown_paths:
            return
        if (paths and self.inspector.batch and self.inspector.has_unsaved_changes()
                and paths == [p for p in self._shown_paths if p.exists()]):
            self._shown_paths = paths  # another app deleted some of the selected songs
            self.inspector.drop_missing(paths)
            self._update_status()
            return
        if not self.inspector.maybe_save():
            self._restoring_selection = True
            self.selection.clearSelection()
            for p in self._shown_paths:
                self.selection.select(self.model.index(str(p)),
                                      QItemSelectionModel.SelectionFlag.Select
                                      | QItemSelectionModel.SelectionFlag.Rows)
            self._restoring_selection = False
            return
        self._shown_paths = paths
        self.inspector.show_paths(paths)
        self._update_status()

    def _select_when_ready(self, path: Path, edit=False, attempts=20):
        """Select a file once the (asynchronous) model has picked it up."""
        index = self.model.index(str(path))
        if not index.isValid() or index.parent() != self.model.index(str(self.current_dir)):
            if attempts > 0:
                QTimer.singleShot(100, lambda: self._select_when_ready(path, edit, attempts - 1))
            return
        self.selection.setCurrentIndex(index, QItemSelectionModel.SelectionFlag.ClearAndSelect
                                       | QItemSelectionModel.SelectionFlag.Rows)
        view = self.view_stack.currentWidget()
        if view is not self.column_view:
            view.scrollTo(index)
        if edit:
            view.edit(index)

    def _update_status(self):
        if self.current_dir is None:
            return
        total = self.model.rowCount(self.model.index(str(self.current_dir)))
        selected = len(self.selected_paths())
        free = QStorageInfo(str(self.current_dir)).bytesAvailable()
        from media_manager.utils import human_size
        items = f"{total} item{'s' if total != 1 else ''}"
        text = f"{selected} of {items} selected" if selected else items
        self.count_label.setText(f"{text}, {human_size(free)} available")

    # ======================= sorting =======================

    def sort_by(self, column, toggle=False):
        descending = self.settings.get("view/sort_descending")
        if toggle:
            descending = not descending
        order = Qt.SortOrder.DescendingOrder if descending else Qt.SortOrder.AscendingOrder
        self.list_view.header().setSortIndicator(column, order)  # sorts the shared model

    def _on_sort_indicator(self, column, order):
        self.settings.set("view/sort_column", column)
        self.settings.set("view/sort_descending", order == Qt.SortOrder.DescendingOrder)
        self._sync_sort_actions()

    def _sync_sort_actions(self):
        col = self.settings.get("view/sort_column")
        if col in self.sort_actions:
            self.sort_actions[col].setChecked(True)
        self.descending_action.setChecked(self.settings.get("view/sort_descending"))

    def _header_menu(self, pos):
        """Right-click the list header to show/hide columns."""
        menu = QMenu(self)
        header = self.list_view.header()
        for col, text in [(SIZE, "Size"), (KIND, "Kind"), (MODIFIED, "Date Modified")]:
            act = menu.addAction(text)
            act.setCheckable(True)
            act.setChecked(not header.isSectionHidden(col))
            act.toggled.connect(lambda on, c=col: header.setSectionHidden(c, not on))
        menu.exec(header.mapToGlobal(pos))

    # ======================= file actions =======================

    def _shortcut_guard(self, func):
        """Don't let ⌘⌫ / ⌘D etc. act on files while the user is typing in a field."""
        if _typing_in_text_field():
            return
        func()

    def _open_index(self, index):
        self._open_path(Path(self.model.filePath(index)))

    def _open_path(self, path: Path):
        info = QFileInfo(str(path))
        if info.isDir() and not info.isBundle():
            self.navigate(path)
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def open_selected(self):
        for path in self.selected_paths():
            self._open_path(path)

    def quick_look(self):
        paths = self.selected_paths()
        if paths:
            macos.quick_look(paths[0])

    def reveal_selected(self):
        paths = self.selected_paths() or [self.current_dir]
        macos.reveal_in_finder(paths[0])

    def rename_selected(self):
        index = self.selection.currentIndex()
        view = self.view_stack.currentWidget()
        if index.isValid() and view is not self.column_view:
            view.edit(index)
        elif self.inspector.isVisible():
            self.inspector.name_edit.setFocus()
            self.inspector.name_edit.selectAll()

    def duplicate_selected(self):
        made = []
        for path in self.selected_paths():
            try:
                made.append(editing.duplicate(path))
            except OSError as e:
                QMessageBox.warning(self, "Couldn't duplicate", f"{path.name}: {e}")
        if made:
            if any(p.is_dir() for p in made):
                self.sidebar.refresh(str(self.current_dir))
            self.statusBar().showMessage(f"Duplicated {len(made)} item(s)", 4000)
            self._select_when_ready(made[-1])

    def new_folder(self, parent: Optional[Path] = None):
        if parent is not None and parent != self.current_dir:
            self.navigate(parent)
        if not self.current_dir:
            return
        path = editing.unique_path(self.current_dir, "untitled folder")
        try:
            path.mkdir()
        except OSError as e:
            QMessageBox.warning(self, "Couldn't create folder", str(e))
            return
        self.sidebar.refresh(str(self.current_dir))
        self._select_when_ready(path, edit=True)

    def copy_path(self):
        paths = self.selected_paths() or [self.current_dir]
        QApplication.clipboard().setText("\n".join(str(p) for p in paths))
        self.statusBar().showMessage("Copied path", 3000)

    def move_to_trash(self, permanently=False):
        paths = self.selected_paths()
        if not paths:
            return
        what = f"“{paths[0].name}”" if len(paths) == 1 else f"these {len(paths)} items"
        if permanently:
            answer = QMessageBox.warning(
                self, "Delete Immediately?",
                f"Are you sure you want to delete {what} immediately?\n\nYou can't undo this action.",
                QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
                QMessageBox.StandardButton.Cancel)
            if answer != QMessageBox.StandardButton.Yes:
                return
        elif self.settings.get("general/confirm_trash"):
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Question)
            box.setText(f"Move {what} to the Trash?")
            box.setInformativeText("You can put items back from the Trash in Finder.")
            dont_ask = QCheckBox("Don't ask again")
            box.setCheckBox(dont_ask)
            box.setStandardButtons(QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Ok)
            box.button(QMessageBox.StandardButton.Ok).setText("Move to Trash")
            box.setDefaultButton(QMessageBox.StandardButton.Ok)
            if box.exec() != QMessageBox.StandardButton.Ok:
                return
            if dont_ask.isChecked():
                self.settings.set("general/confirm_trash", False)

        self.inspector.finish_saving()
        self.inspector.release(paths)
        self.inspector.show_paths([])  # discards edits to items being deleted
        self._shown_paths = []
        had_folders = any(p.is_dir() for p in paths)
        errors = (editing.delete_permanently(paths) if permanently
                  else editing.move_to_trash(paths))
        if had_folders:
            self.sidebar.refresh(str(self.current_dir))
        done = len(paths) - len(errors)
        if done:
            verb = "Deleted" if permanently else "Moved to the Trash:"
            self.statusBar().showMessage(f"{verb} {done} item{'s' if done != 1 else ''}", 5000)
        if errors:
            QMessageBox.warning(self, "Some items couldn't be removed", "\n".join(errors))

    def _context_menu(self, view, pos):
        index = view.indexAt(pos)
        if index.isValid() and not self.selection.isSelected(index):
            self.selection.setCurrentIndex(index, QItemSelectionModel.SelectionFlag.ClearAndSelect
                                           | QItemSelectionModel.SelectionFlag.Rows)
        menu = QMenu(self)
        if index.isValid():
            menu.addAction(self.open_action)
            menu.addAction(self.quicklook_action)
            menu.addAction(self.reveal_action)
            menu.addSeparator()
            menu.addAction(self.rename_action)
            menu.addAction(self.duplicate_action)
            menu.addAction(self.copy_path_action)
            menu.addSeparator()
            menu.addAction(self.trash_action)
        else:
            menu.addAction(self.new_folder_action)
            menu.addAction("Show in Finder", lambda: macos.reveal_in_finder(self.current_dir))
        menu.exec(view.viewport().mapToGlobal(pos))

    # ======================= callbacks =======================

    def _on_saved(self, old, new):
        if old != new:
            self._shown_paths = [Path(new)]
            self._select_when_ready(Path(new))

    def _on_file_renamed(self, folder, old_name, new_name):
        old, new = Path(folder) / old_name, Path(folder) / new_name
        if new.is_dir():
            self.sidebar.refresh(folder)
        if self._shown_paths == [old]:
            self._shown_paths = [new]
            self.inspector.show_paths([new])

    def show_preferences(self):
        if not hasattr(self, "_prefs"):
            self._prefs = PreferencesDialog(self.settings, self)
        self._prefs.show()
        self._prefs.raise_()

    def _about(self):
        from media_manager import __version__
        QMessageBox.about(self, f"About {APP_NAME}",
                          f"<b>{APP_NAME}</b> {__version__}<br>"
                          "Browse files and edit their metadata.")

    def open_folder_or_file(self, path: Path):
        """Used when a folder/file is dropped on the Dock icon."""
        if path.is_dir():
            self.navigate(path)
        else:
            self.navigate(path.parent)
            self._select_when_ready(path)
