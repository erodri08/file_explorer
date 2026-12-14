"""Main window: toolbar, sortable file list with thumbnails, and the details panel."""

import datetime
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk

import customtkinter as ctk
from PIL import ImageTk

from media_manager import APP_NAME
from media_manager.config import LIST_THUMB_SIZE
from media_manager.imaging import get_list_thumbnail
from media_manager.ui.detail_panel import DetailPanel
from media_manager.utils import file_kind, human_size

ICONS = {
    "folder": "📁", "image": "🖼", "video": "🎬", "audio": "🎵",
    "pdf": "📕", "docx": "📄", "xlsx": "📊", "pptx": "📽", "other": "📄",
}
THUMBNAIL_KINDS = {"image", "video", "audio", "pdf"}
COLUMN_LABELS = {"name": "Name", "kind": "Kind", "modified": "Date Modified", "size": "Size"}


class MainWindow(ctk.CTk):
    def __init__(self, start_dir: Path = None):
        super().__init__()
        self.title(APP_NAME)
        self.geometry("1080x720")
        self.minsize(860, 560)

        self.current_dir = start_dir or Path.home()
        self.sort_column = "name"     # one of: name, kind, modified, size
        self.sort_reverse = False
        self._explicit_sort = False   # becomes True once the user clicks a column header
        self._thumb_generation = 0
        self._tree_images = {}        # iid -> ImageTk.PhotoImage (must keep a reference alive)

        self._build_layout()
        self.refresh_file_list()

    # ---------------- Layout ----------------

    def _build_layout(self):
        self.grid_columnconfigure(0, weight=3)
        self.grid_columnconfigure(1, weight=2)
        self.grid_rowconfigure(1, weight=1)

        self._build_toolbar()
        self._build_file_list()

        self.detail_panel = DetailPanel(self, self)
        self.detail_panel.grid(row=1, column=1, sticky="nsew", padx=(6, 12), pady=(0, 6))

        self.status_var = tk.StringVar(value="Ready")
        ctk.CTkLabel(self, textvariable=self.status_var, anchor="w",
                     text_color="gray60", font=ctk.CTkFont(size=11)).grid(
            row=2, column=0, columnspan=2, sticky="ew", padx=16, pady=(0, 8))

    def _build_toolbar(self):
        top = ctk.CTkFrame(self, corner_radius=0, fg_color="transparent")
        top.grid(row=0, column=0, columnspan=2, sticky="ew", padx=12, pady=(12, 6))
        top.grid_columnconfigure(2, weight=1)

        ctk.CTkButton(top, text="⌂ Home", width=80,
                      command=lambda: self.navigate_to(Path.home())).grid(row=0, column=0, padx=(0, 6))
        ctk.CTkButton(top, text="↑ Up", width=60,
                      command=lambda: self.navigate_to(self.current_dir.parent)).grid(
            row=0, column=1, padx=(0, 6))

        self.path_var = tk.StringVar()
        path_entry = ctk.CTkEntry(top, textvariable=self.path_var)
        path_entry.grid(row=0, column=2, sticky="ew", padx=(0, 6))
        path_entry.bind("<Return>", self._go_to_typed_path)

        ctk.CTkButton(top, text="Choose Folder…", width=130,
                      command=self._choose_folder).grid(row=0, column=3)

    def _build_file_list(self):
        list_frame = ctk.CTkFrame(self, corner_radius=12)
        list_frame.grid(row=1, column=0, sticky="nsew", padx=(12, 6), pady=(0, 6))
        list_frame.grid_rowconfigure(0, weight=1)
        list_frame.grid_columnconfigure(0, weight=1)

        style = ttk.Style()
        style.theme_use("default")
        is_dark = ctk.get_appearance_mode() == "Dark"
        bg = "#2b2b2b" if is_dark else "#ffffff"
        fg = "#e5e5e5" if is_dark else "#1a1a1a"
        style.configure("Treeview", background=bg, fieldbackground=bg, foreground=fg,
                        rowheight=34, borderwidth=0, font=("Helvetica", 12))
        style.configure("Treeview.Heading", font=("Helvetica", 12, "bold"))
        style.map("Treeview", background=[("selected", "#3a7ebf")])

        self.tree = ttk.Treeview(list_frame, columns=("kind", "modified", "size"),
                                 show="tree headings", style="Treeview")
        self.tree.column("#0", width=300)
        self.tree.column("kind", width=90, anchor="center")
        self.tree.column("modified", width=150, anchor="center")
        self.tree.column("size", width=90, anchor="e")
        self._update_heading_labels()

        vsb = ttk.Scrollbar(list_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew", padx=(4, 0), pady=4)
        vsb.grid(row=0, column=1, sticky="ns", pady=4)

        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.bind("<Double-1>", self._on_double_click)

    # ---------------- Navigation ----------------

    def navigate_to(self, folder: Path):
        self.current_dir = folder
        self.refresh_file_list()

    def _choose_folder(self):
        folder = filedialog.askdirectory(initialdir=str(self.current_dir))
        if folder:
            self.navigate_to(Path(folder))

    def _go_to_typed_path(self, _event=None):
        candidate = Path(self.path_var.get()).expanduser()
        if candidate.is_dir():
            self.navigate_to(candidate)
        else:
            self.set_status(f"Not a folder: {candidate}")

    # ---------------- Sorting ----------------

    def _update_heading_labels(self):
        for col, label in COLUMN_LABELS.items():
            heading_col = "#0" if col == "name" else col
            suffix = ""
            if self.sort_column == col:
                suffix = "  ▼" if self.sort_reverse else "  ▲"
            self.tree.heading(heading_col, text=label + suffix,
                              command=lambda c=col: self._sort_by(c))

    def _sort_by(self, column):
        if self.sort_column == column:
            self.sort_reverse = not self.sort_reverse
        else:
            self.sort_column = column
            self.sort_reverse = False
        self._explicit_sort = True
        self._update_heading_labels()
        self.refresh_file_list()

    def _sort_key(self, info):
        if self.sort_column == "kind":
            return info["kind"]
        if self.sort_column == "modified":
            return info["modified"]
        if self.sort_column == "size":
            return -1 if info["is_dir"] else info["size"]
        return info["path"].name.lower()

    def _sorted_entries(self, entries_info):
        if self.sort_column == "name" and not self._explicit_sort:
            # Default view: folders first, alphabetical, until the user clicks a header.
            return sorted(entries_info, key=lambda i: (not i["is_dir"], i["path"].name.lower()),
                          reverse=self.sort_reverse)
        return sorted(entries_info, key=self._sort_key, reverse=self.sort_reverse)

    # ---------------- File list ----------------

    def _scan_directory(self):
        try:
            raw_entries = list(self.current_dir.iterdir())
        except PermissionError:
            self.set_status(f"Permission denied: {self.current_dir}")
            return []
        except FileNotFoundError:
            self.set_status(f"Folder not found: {self.current_dir}")
            return []

        entries_info = []
        for entry in raw_entries:
            if entry.name.startswith("."):
                continue
            try:
                is_dir = entry.is_dir()
                stat = entry.stat()
            except (PermissionError, FileNotFoundError):
                continue
            entries_info.append({
                "path": entry,
                "kind": file_kind(entry),
                "modified": datetime.datetime.fromtimestamp(stat.st_mtime),
                "size": 0 if is_dir else stat.st_size,
                "is_dir": is_dir,
            })
        return entries_info

    def refresh_file_list(self, keep_selection: Path = None):
        self._thumb_generation += 1
        generation = self._thumb_generation

        self.path_var.set(str(self.current_dir))
        self.tree.delete(*self.tree.get_children())
        self._tree_images.clear()

        select_iid = None
        thumb_targets = []
        for info in self._sorted_entries(self._scan_directory()):
            entry, kind = info["path"], info["kind"]
            iid = self.tree.insert(
                "", "end",
                text=f"{ICONS.get(kind, '📄')}  {entry.name}",
                values=(kind.capitalize(),
                        info["modified"].strftime("%Y-%m-%d %H:%M"),
                        "—" if info["is_dir"] else human_size(info["size"])),
                tags=(str(entry),),
            )
            if kind in THUMBNAIL_KINDS:
                thumb_targets.append((iid, entry))
            if keep_selection is not None and entry == keep_selection:
                select_iid = iid

        if select_iid:
            self.tree.selection_set(select_iid)
            self.tree.see(select_iid)
            self._on_select()

        if thumb_targets:
            threading.Thread(target=self._load_thumbnails, args=(generation, thumb_targets),
                             daemon=True).start()

    def _load_thumbnails(self, generation, targets):
        """Runs on a background thread so browsing stays responsive; hands each
        finished thumbnail back to the main thread via `after()`."""
        for iid, entry in targets:
            if generation != self._thumb_generation:
                return
            img = get_list_thumbnail(entry)
            if img is None:
                continue
            try:
                img = img.convert("RGB")
                img.thumbnail(LIST_THUMB_SIZE)
            except Exception:
                continue
            try:
                self.after(0, self._apply_thumbnail, generation, iid, img, entry.name)
            except RuntimeError:
                return

    def _apply_thumbnail(self, generation, iid, pil_image, name):
        if generation != self._thumb_generation or not self.tree.exists(iid):
            return
        photo = ImageTk.PhotoImage(pil_image)
        self._tree_images[iid] = photo
        self.tree.item(iid, image=photo, text=f"  {name}")

    def _selected_path(self):
        selection = self.tree.selection()
        if not selection:
            return None
        tags = self.tree.item(selection[0], "tags")
        return Path(tags[0]) if tags else None

    def _on_select(self, _event=None):
        path = self._selected_path()
        if path is not None and path.is_file():
            self.detail_panel.show(path)

    def _on_double_click(self, _event=None):
        path = self._selected_path()
        if path is not None and path.is_dir():
            self.navigate_to(path)

    # ---------------- Status ----------------

    def set_status(self, text: str):
        self.status_var.set(text)
