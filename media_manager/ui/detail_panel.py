"""Right-hand panel: preview plus one editor for whatever the selected file
supports (name, dates, tags/EXIF/document properties, cover art, conversion)."""

import datetime
import io
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Dict, List

import customtkinter as ctk
from PIL import Image

from media_manager.config import CONVERTIBLE_IMAGE_FORMATS, DETAIL_THUMB_SIZE
from media_manager.handlers import FieldSpec, get_handler
from media_manager.imaging import convert_image
from media_manager.utils import file_kind, get_filesystem_dates, set_filesystem_dates

SECTION_FONT = dict(size=11, weight="bold")


class DetailPanel(ctk.CTkScrollableFrame):
    def __init__(self, master, app):
        super().__init__(master, corner_radius=12, label_text="")
        self.app = app
        self.current_path = None
        self.handler = None
        self._thumb_image = None
        self._pending_cover_path = None
        self.field_vars: Dict[str, tk.StringVar] = {}
        self._enable_tk9_scrolling()
        self._build_empty_state()

    # ---------------- Scrolling ----------------
    # CustomTkinter's scrolling was written for Tk 8.6. Tk 9 sends trackpad
    # swipes as <TouchpadScroll> (which CustomTkinter ignores) and reports mouse
    # wheel steps in multiples of 120 (which made CustomTkinter jump to the end).

    def _enable_tk9_scrolling(self):
        if tk.TkVersion < 8.7:
            return
        try:
            self.bind_all("<TouchpadScroll>", self._on_touchpad_scroll, add=True)
        except tk.TclError:
            pass

    def _scroll_by_pixels(self, pixels: float):
        canvas = self._parent_canvas
        top, bottom = canvas.yview()
        bbox = canvas.bbox("all")
        if (top, bottom) == (0.0, 1.0) or not bbox:
            return
        height = bbox[3] - bbox[1]
        if height > 0:
            canvas.yview_moveto(top + pixels / height)

    def _on_touchpad_scroll(self, event):
        if not self._check_if_valid_scroll(event.widget):
            return
        low = event.delta & 0xFFFF
        delta_y = low if low < 0x8000 else low - 0x10000
        if delta_y:
            self._scroll_by_pixels(-delta_y)

    def _mouse_wheel_all(self, event):
        if tk.TkVersion < 8.7:
            return super()._mouse_wheel_all(event)
        if self._check_if_valid_scroll(event.widget):
            # Same speed Tk 9 uses for its own widgets: delta / 4 pixels.
            self._scroll_by_pixels(-event.delta / 4)

    def show(self, path: Path):
        self.current_path = path
        self.handler = get_handler(path)
        self._pending_cover_path = None
        self.field_vars = {}
        self._render()

    # ---------------- Rendering ----------------

    def _clear(self):
        for widget in self.winfo_children():
            widget.destroy()

    def _build_empty_state(self):
        self._clear()
        ctk.CTkLabel(
            self, text="Select a file to view and edit its details.",
            text_color="gray60", font=ctk.CTkFont(size=14), justify="center",
        ).pack(expand=True, padx=20, pady=40)

    def _separator(self):
        ttk.Separator(self, orient="horizontal").pack(fill="x", padx=16, pady=(8, 4))

    def _thumb_widget(self, pil_image, fallback_text):
        if pil_image is not None:
            pil_image = pil_image.copy()
            pil_image.thumbnail(DETAIL_THUMB_SIZE)
            self._thumb_image = ctk.CTkImage(light_image=pil_image, dark_image=pil_image,
                                             size=pil_image.size)
            return ctk.CTkLabel(self, image=self._thumb_image, text="")
        return ctk.CTkLabel(self, text=fallback_text, width=DETAIL_THUMB_SIZE[0],
                            height=DETAIL_THUMB_SIZE[1], fg_color="gray20",
                            text_color="gray70", corner_radius=8)

    def _render(self):
        self._clear()
        path, handler = self.current_path, self.handler

        self.filename_var = tk.StringVar(value=path.name)
        ctk.CTkEntry(self, textvariable=self.filename_var,
                     font=ctk.CTkFont(size=15, weight="bold"),
                     justify="center").pack(pady=(16, 8), padx=16, fill="x")

        preview_img = handler.preview()
        if preview_img is None and handler.supports_cover_art():
            cover_bytes = handler.get_cover_bytes()
            if cover_bytes:
                try:
                    preview_img = Image.open(io.BytesIO(cover_bytes))
                except Exception:
                    preview_img = None
        self._cover_label = self._thumb_widget(preview_img, handler.preview_placeholder())
        self._cover_label.pack(pady=8)

        if handler.supports_cover_art():
            ctk.CTkButton(self, text="Change Cover Art…", command=self._pick_cover,
                          fg_color="gray30", hover_color="gray40").pack(pady=(0, 12))

        if file_kind(path) == "image":
            self._build_convert_section()

        self._build_date_section()

        fields = handler.fields()
        if fields:
            self._build_fields_section(fields)

        ctk.CTkButton(self, text="Save Changes", height=36,
                      font=ctk.CTkFont(size=14, weight="bold"),
                      command=self._save_all).pack(pady=(8, 20))

    def _build_convert_section(self):
        current_ext = self.current_path.suffix.lower()
        options = [fmt for fmt, ext in CONVERTIBLE_IMAGE_FORMATS.items() if ext != current_ext]
        if not options:
            return

        frame = ctk.CTkFrame(self, fg_color="transparent")
        frame.pack(fill="x", padx=16, pady=(4, 8))
        ctk.CTkLabel(frame, text="CONVERT FORMAT", text_color="gray50",
                     font=ctk.CTkFont(**SECTION_FONT)).pack(anchor="w", pady=(0, 4))

        row = ctk.CTkFrame(frame, fg_color="transparent")
        row.pack(fill="x")
        self.convert_var = tk.StringVar(value=options[0])
        ctk.CTkOptionMenu(row, values=options, variable=self.convert_var,
                          width=110).pack(side="left")
        ctk.CTkButton(row, text="Convert…", width=100,
                      command=self._convert_image).pack(side="left", padx=(8, 0))
        ctk.CTkLabel(frame, text="Creates a new file alongside this one — the original is untouched.",
                     text_color="gray50", font=ctk.CTkFont(size=10),
                     wraplength=280, justify="left").pack(anchor="w", pady=(4, 0))

        self._separator()

    def _build_date_section(self):
        handler = self.handler
        frame = ctk.CTkFrame(self, fg_color="transparent")
        frame.pack(pady=(4, 4), padx=16, fill="x")

        ctk.CTkLabel(frame, text="DATE", text_color="gray50",
                     font=ctk.CTkFont(**SECTION_FONT)).grid(
            row=0, column=0, sticky="w", columnspan=6, pady=(0, 4))

        embedded = handler.get_embedded_date() if handler.supports_embedded_date() else None
        modified, _ = get_filesystem_dates(self.current_path)
        current = embedded or modified
        self._original_date = current

        ctk.CTkLabel(frame, text="Current:", text_color="gray60",
                     font=ctk.CTkFont(size=12)).grid(row=1, column=0, sticky="w", columnspan=6)
        ctk.CTkLabel(frame, text=current.strftime("%b %d, %Y  %H:%M:%S"),
                     font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=2, column=0, sticky="w", columnspan=6, pady=(0, 10))

        self.year_var = tk.StringVar()
        self.month_var = tk.StringVar()
        self.day_var = tk.StringVar()
        self.hour_var = tk.StringVar()
        self.min_var = tk.StringVar()
        self.sec_var = tk.StringVar()
        self._set_date_vars(current)

        entries = [
            (self.year_var, 5, "YYYY"), (self.month_var, 3, "MM"), (self.day_var, 3, "DD"),
            (self.hour_var, 3, "HH"), (self.min_var, 3, "MM"), (self.sec_var, 3, "SS"),
        ]
        for i, (var, width, placeholder) in enumerate(entries):
            ctk.CTkEntry(frame, textvariable=var, width=width * 10,
                         placeholder_text=placeholder, justify="center").grid(
                row=3, column=i, padx=2, pady=(2, 10), sticky="w")

        ctk.CTkButton(frame, text="Set to now", fg_color="gray30", hover_color="gray40",
                      width=100, command=lambda: self._set_date_vars(datetime.datetime.now())).grid(
            row=4, column=0, columnspan=3, sticky="w", pady=(0, 8))

        self.set_created_var = tk.BooleanVar(value=True)
        ctk.CTkCheckBox(frame, text="Also set file 'created' date (macOS)",
                        variable=self.set_created_var, font=ctk.CTkFont(size=11)).grid(
            row=5, column=0, columnspan=6, sticky="w", pady=(0, 4))

        note = handler.embedded_date_note()
        if note:
            ctk.CTkLabel(frame, text=note, text_color="#e0a030", font=ctk.CTkFont(size=11),
                         wraplength=280, justify="left").grid(
                row=6, column=0, columnspan=6, sticky="w", pady=(2, 4))

        self._separator()

    def _build_fields_section(self, fields: List[FieldSpec]):
        frame = ctk.CTkFrame(self, fg_color="transparent")
        frame.pack(fill="x", padx=16, pady=(4, 4))

        ctk.CTkLabel(frame, text="DETAILS", text_color="gray50",
                     font=ctk.CTkFont(**SECTION_FONT)).pack(anchor="w", pady=(0, 6))

        for spec in fields:
            var = tk.StringVar(value=spec.value)
            self.field_vars[spec.key] = var
            ctk.CTkLabel(frame, text=spec.label, text_color="gray60",
                         font=ctk.CTkFont(size=11)).pack(anchor="w", pady=(6, 0))
            ctk.CTkEntry(frame, textvariable=var).pack(fill="x", pady=(2, 0))

    # ---------------- Actions ----------------

    def _set_date_vars(self, when: datetime.datetime):
        self.year_var.set(str(when.year))
        self.month_var.set(f"{when.month:02d}")
        self.day_var.set(f"{when.day:02d}")
        self.hour_var.set(f"{when.hour:02d}")
        self.min_var.set(f"{when.minute:02d}")
        self.sec_var.set(f"{when.second:02d}")

    def _read_date_vars(self) -> datetime.datetime:
        return datetime.datetime(
            int(self.year_var.get()), int(self.month_var.get()), int(self.day_var.get()),
            int(self.hour_var.get()), int(self.min_var.get()), int(self.sec_var.get()),
        )

    def _convert_image(self):
        target_format = self.convert_var.get()
        output_path = self.current_path.with_suffix(CONVERTIBLE_IMAGE_FORMATS[target_format])

        if output_path.exists() and not messagebox.askyesno(
            "File already exists",
            f'"{output_path.name}" already exists in this folder. Overwrite it?',
        ):
            return

        try:
            convert_image(self.current_path, target_format, output_path)
        except Exception as e:
            messagebox.showerror("Conversion failed", str(e))
            return

        self.app.set_status(f"Converted to {output_path.name}")
        self.app.refresh_file_list(keep_selection=output_path)

    def _pick_cover(self):
        file_path = filedialog.askopenfilename(
            title="Choose cover art image",
            filetypes=[("Images", "*.jpg *.jpeg *.png *.bmp *.tiff")],
        )
        if not file_path:
            return
        try:
            preview = Image.open(file_path).copy()
        except Exception as e:
            messagebox.showerror("Couldn't open image", str(e))
            return
        self._pending_cover_path = Path(file_path)
        preview.thumbnail(DETAIL_THUMB_SIZE)
        self._thumb_image = ctk.CTkImage(light_image=preview, dark_image=preview, size=preview.size)
        self._cover_label.configure(image=self._thumb_image, text="")

    def _save_all(self):
        path, handler = self.current_path, self.handler

        new_name = self.filename_var.get().strip()
        if not new_name:
            messagebox.showerror("Invalid name", "File name can't be empty.")
            return

        try:
            when = self._read_date_vars()
        except ValueError as e:
            messagebox.showerror("Invalid date", f"Please check the date/time values.\n{e}")
            return

        # Rename first, if the name changed, so everything else operates on the new path.
        if new_name != path.name:
            new_path = path.with_name(new_name)
            if new_path.exists():
                messagebox.showerror("Rename failed",
                                     f'A file named "{new_name}" already exists here.')
                return
            try:
                path.rename(new_path)
            except Exception as e:
                messagebox.showerror("Rename failed", str(e))
                return
            path = new_path
            handler = get_handler(new_path)
            self.current_path = new_path
            self.handler = handler

        date_changed = when != self._original_date
        write_embedded_date = date_changed and handler.supports_embedded_date()
        field_values = {key: var.get() for key, var in self.field_vars.items()}
        has_detail_work = bool(field_values) or self._pending_cover_path is not None

        try:
            if has_detail_work or write_embedded_date:
                handler.save(field_values, when if write_embedded_date else None,
                             self._pending_cover_path)
            if date_changed:
                set_filesystem_dates(path, when, set_created=self.set_created_var.get())
        except Exception as e:
            messagebox.showerror("Couldn't save changes", str(e))
            return

        self.app.set_status(f"Saved changes to {path.name}")
        self.app.refresh_file_list(keep_selection=path)
