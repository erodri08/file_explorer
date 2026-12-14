"""Document handlers: PDF, Word, Excel, PowerPoint."""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from docx import Document
from openpyxl import load_workbook
from PIL import Image
from pptx import Presentation
from pypdf import PdfReader, PdfWriter

from media_manager import config
from media_manager.handlers.base import BaseHandler, FieldSpec, remove_quietly

OFFICE_FIELDS = [
    ("title", "Title"), ("author", "Author"), ("subject", "Subject"),
    ("keywords", "Keywords"), ("comments", "Comments"), ("category", "Category"),
]


class PdfHandler(BaseHandler):
    FIELDS = [
        ("title", "Title"), ("author", "Author"), ("subject", "Subject"),
        ("keywords", "Keywords"), ("creator", "Creator"),
    ]

    def preview(self):
        if not config.PDFTOPPM:
            return None
        fd, tmp_prefix = tempfile.mkstemp()
        os.close(fd)
        try:
            cmd = [config.PDFTOPPM, "-jpeg", "-f", "1", "-l", "1", "-scale-to", "300",
                   str(self.path), tmp_prefix]
            result = subprocess.run(cmd, capture_output=True, timeout=20)
            candidate = f"{tmp_prefix}-1.jpg"
            if not os.path.exists(candidate):
                candidate = f"{tmp_prefix}.jpg"
            if result.returncode == 0 and os.path.exists(candidate):
                img = Image.open(candidate)
                img.load()
                return img
        except Exception:
            pass
        finally:
            for p in Path(tempfile.gettempdir()).glob(os.path.basename(tmp_prefix) + "*"):
                remove_quietly(str(p))
        return None

    def preview_placeholder(self):
        if not config.PDFTOPPM:
            return "PDF\n(install poppler for\na page preview:\nbrew install poppler)"
        return "PDF preview\nunavailable"

    def fields(self):
        try:
            meta = PdfReader(str(self.path)).metadata or {}
        except Exception:
            meta = {}
        result = []
        for key, label in self.FIELDS:
            attr = f"/{key.capitalize()}"
            val = getattr(meta, key, None) if hasattr(meta, key) else meta.get(attr, "")
            result.append(FieldSpec(key, label, val or ""))
        return result

    def save(self, values, date, cover_path=None):
        reader = PdfReader(str(self.path))
        writer = PdfWriter()
        for page in reader.pages:
            writer.add_page(page)
        metadata = dict(reader.metadata or {})
        metadata.update({f"/{key.capitalize()}": values.get(key, "") for key, _ in self.FIELDS})
        writer.add_metadata(metadata)
        fd, tmp_path = tempfile.mkstemp(suffix=".pdf")
        os.close(fd)
        try:
            with open(tmp_path, "wb") as f:
                writer.write(f)
            shutil.move(tmp_path, str(self.path))
        finally:
            remove_quietly(tmp_path)


class DocxHandler(BaseHandler):
    def preview_placeholder(self):
        return "Word\ndocument"

    def fields(self):
        try:
            cp = Document(str(self.path)).core_properties
            return [FieldSpec(k, l, getattr(cp, k, "") or "") for k, l in OFFICE_FIELDS]
        except Exception:
            return [FieldSpec(k, l, "") for k, l in OFFICE_FIELDS]

    def save(self, values, date, cover_path=None):
        doc = Document(str(self.path))
        for key, _ in OFFICE_FIELDS:
            setattr(doc.core_properties, key, values.get(key, ""))
        doc.save(str(self.path))


class XlsxHandler(BaseHandler):
    # openpyxl names some properties differently from Word/PowerPoint.
    ATTRS = {"author": "creator", "comments": "description"}

    def preview_placeholder(self):
        return "Excel\nworkbook"

    def fields(self):
        try:
            props = load_workbook(str(self.path)).properties
            return [FieldSpec(k, l, getattr(props, self.ATTRS.get(k, k), "") or "")
                    for k, l in OFFICE_FIELDS]
        except Exception:
            return [FieldSpec(k, l, "") for k, l in OFFICE_FIELDS]

    def save(self, values, date, cover_path=None):
        wb = load_workbook(str(self.path))
        for key, _ in OFFICE_FIELDS:
            setattr(wb.properties, self.ATTRS.get(key, key), values.get(key, ""))
        wb.save(str(self.path))


class PptxHandler(BaseHandler):
    def preview_placeholder(self):
        return "PowerPoint\npresentation"

    def fields(self):
        try:
            cp = Presentation(str(self.path)).core_properties
            return [FieldSpec(k, l, getattr(cp, k, "") or "") for k, l in OFFICE_FIELDS]
        except Exception:
            return [FieldSpec(k, l, "") for k, l in OFFICE_FIELDS]

    def save(self, values, date, cover_path=None):
        prs = Presentation(str(self.path))
        for key, _ in OFFICE_FIELDS:
            setattr(prs.core_properties, key, values.get(key, ""))
        prs.save(str(self.path))
