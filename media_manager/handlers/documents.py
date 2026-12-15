"""Document handlers: PDF and Office (Word/Excel/PowerPoint).

Office files are zip packages; their properties live in docProps/core.xml and
docProps/app.xml. We edit only those two parts and copy everything else byte for
byte, so charts, images, macros etc. are never touched.
"""

import datetime
import os
import shutil
import tempfile
import xml.etree.ElementTree as ET
import zipfile

from pypdf import PdfReader, PdfWriter

from media_manager.handlers.base import BaseHandler, FieldSpec, remove_quietly


def _replace_atomically(path, write_func, suffix):
    """Write to a hidden temp file beside `path`, then rename it over the original."""
    fd, tmp_path = tempfile.mkstemp(prefix=".mm-", suffix=suffix, dir=str(path.parent))
    os.close(fd)
    try:
        write_func(tmp_path)
        shutil.move(tmp_path, str(path))
    finally:
        remove_quietly(tmp_path)


# ---------------- PDF ----------------

def _parse_pdf_date(value):
    if isinstance(value, datetime.datetime):
        dt = value
    else:
        text = str(value or "")
        if text.startswith("D:"):
            text = text[2:]
        try:
            dt = datetime.datetime.strptime(text[:14], "%Y%m%d%H%M%S")
        except ValueError:
            return None
    if dt.tzinfo is not None:
        dt = dt.astimezone().replace(tzinfo=None)
    return dt


def _format_pdf_date(dt: datetime.datetime) -> str:
    local = dt.astimezone()
    offset = local.strftime("%z")  # +0100
    return f"D:{local.strftime('%Y%m%d%H%M%S')}{offset[:3]}'{offset[3:]}'"


class PdfHandler(BaseHandler):
    FIELDS = [
        ("title", "Title", "/Title"), ("author", "Author", "/Author"),
        ("subject", "Subject", "/Subject"), ("keywords", "Keywords", "/Keywords"),
        ("creator", "Creator App", "/Creator"), ("producer", "Producer", "/Producer"),
    ]

    def _reader(self):
        reader = PdfReader(str(self.path))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception:
                pass
        return reader

    def _metadata(self):
        try:
            return dict(self._reader().metadata or {})
        except Exception:
            return {}

    def supports_embedded_date(self):
        return True

    def embedded_date_label(self):
        return "Document Created"

    def get_embedded_date(self):
        return _parse_pdf_date(self._metadata().get("/CreationDate"))

    def fields(self):
        meta = self._metadata()
        return [FieldSpec(key, label, str(meta.get(pdf_key, "") or ""))
                for key, label, pdf_key in self.FIELDS]

    def info(self):
        try:
            reader = self._reader()
            rows = [("Pages", str(len(reader.pages))),
                    ("PDF Version", reader.pdf_header.replace("%PDF-", ""))]
            box = reader.pages[0].mediabox
            w_in, h_in = float(box.width) / 72, float(box.height) / 72
            rows.append(("Page Size", f"{w_in:.2f} × {h_in:.2f} in "
                                      f"({w_in * 25.4:.0f} × {h_in * 25.4:.0f} mm)"))
            if reader.is_encrypted:
                rows.append(("Security", "Encrypted"))
            modified = _parse_pdf_date((reader.metadata or {}).get("/ModDate"))
            if modified:
                rows.append(("Last Modified (PDF)", modified.strftime("%b %d, %Y %H:%M")))
            return rows
        except Exception:
            return []

    def save(self, values, date, cover=None):
        reader = self._reader()
        if reader.is_encrypted:
            raise RuntimeError("This PDF is encrypted, so its details can't be edited here.")
        writer = PdfWriter(clone_from=reader)
        updates = {pdf_key: values[key] for key, _label, pdf_key in self.FIELDS if key in values}
        if date is not None:
            updates["/CreationDate"] = _format_pdf_date(date)
        writer.add_metadata(updates)

        def write(tmp_path):
            with open(tmp_path, "wb") as f:
                writer.write(f)
        _replace_atomically(self.path, write, ".pdf")


# ---------------- Office (OOXML) ----------------

NS = {
    "cp": "http://schemas.openxmlformats.org/package/2006/metadata/core-properties",
    "dc": "http://purl.org/dc/elements/1.1/",
    "dcterms": "http://purl.org/dc/terms/",
    "dcmitype": "http://purl.org/dc/dcmitype/",
    "xsi": "http://www.w3.org/2001/XMLSchema-instance",
    "vt": "http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes",
}
APP_NS = "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"
PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
for _prefix, _uri in {**NS, "ep": APP_NS}.items():
    ET.register_namespace(_prefix, _uri)

CORE_PART, APP_PART = "docProps/core.xml", "docProps/app.xml"
PARTS = {
    CORE_PART: ("http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties",
                "application/vnd.openxmlformats-package.core-properties+xml"),
    APP_PART: ("http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties",
               "application/vnd.openxmlformats-officedocument.extended-properties+xml"),
}

# (key, label, part, qualified tag)
OFFICE_FIELDS = [
    ("title", "Title", CORE_PART, f"{{{NS['dc']}}}title"),
    ("subject", "Subject", CORE_PART, f"{{{NS['dc']}}}subject"),
    ("author", "Author", CORE_PART, f"{{{NS['dc']}}}creator"),
    ("manager", "Manager", APP_PART, f"{{{APP_NS}}}Manager"),
    ("company", "Company", APP_PART, f"{{{APP_NS}}}Company"),
    ("keywords", "Keywords", CORE_PART, f"{{{NS['cp']}}}keywords"),
    ("category", "Category", CORE_PART, f"{{{NS['cp']}}}category"),
    ("status", "Status", CORE_PART, f"{{{NS['cp']}}}contentStatus"),
    ("comments", "Comments", CORE_PART, f"{{{NS['dc']}}}description"),
    ("last_modified_by", "Last Modified By", CORE_PART, f"{{{NS['cp']}}}lastModifiedBy"),
    ("language", "Language", CORE_PART, f"{{{NS['dc']}}}language"),
    ("identifier", "Identifier", CORE_PART, f"{{{NS['dc']}}}identifier"),
    ("version", "Version", CORE_PART, f"{{{NS['cp']}}}version"),
]
CREATED_TAG = f"{{{NS['dcterms']}}}created"
MODIFIED_TAG = f"{{{NS['dcterms']}}}modified"
APP_INFO = [("Application", "Application"), ("Pages", "Pages"), ("Words", "Words"),
            ("Slides", "Slides"), ("Notes", "Notes"), ("TotalTime", "Editing Time (min)"),
            ("Template", "Template")]


def _parse_w3c(text):
    if not text:
        return None
    try:
        dt = datetime.datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone().replace(tzinfo=None)
    return dt.replace(microsecond=0)


class OfficeHandler(BaseHandler):
    """Word (.docx), Excel (.xlsx) and PowerPoint (.pptx) document properties."""

    def _read_parts(self):
        trees = {}
        try:
            with zipfile.ZipFile(self.path) as zf:
                names = set(zf.namelist())
                for part in PARTS:
                    if part in names:
                        trees[part] = ET.fromstring(zf.read(part))
        except (zipfile.BadZipFile, ET.ParseError, OSError):
            pass
        return trees

    def supports_embedded_date(self):
        return True

    def embedded_date_label(self):
        return "Document Created"

    def embedded_date_note(self):
        return "Close the document in Word/Excel/PowerPoint before saving changes."

    def get_embedded_date(self):
        core = self._read_parts().get(CORE_PART)
        node = core.find(CREATED_TAG) if core is not None else None
        return _parse_w3c(node.text) if node is not None else None

    def fields(self):
        trees = self._read_parts()
        result = []
        for key, label, part, tag in OFFICE_FIELDS:
            root = trees.get(part)
            node = root.find(tag) if root is not None else None
            result.append(FieldSpec(key, label, (node.text or "") if node is not None else "",
                                    multiline=key == "comments"))
        return result

    def info(self):
        trees = self._read_parts()
        rows = []
        app = trees.get(APP_PART)
        if app is not None:
            for tag, label in APP_INFO:
                node = app.find(f"{{{APP_NS}}}{tag}")
                if node is not None and node.text and node.text != "0":
                    rows.append((label, node.text))
        core = trees.get(CORE_PART)
        if core is not None:
            revision = core.find(f"{{{NS['cp']}}}revision")
            if revision is not None and revision.text:
                rows.append(("Revision", revision.text))
            modified = core.find(MODIFIED_TAG)
            if modified is not None and _parse_w3c(modified.text):
                rows.append(("Last Saved (in document)",
                             _parse_w3c(modified.text).strftime("%b %d, %Y %H:%M")))
        return rows

    def save(self, values, date, cover=None):
        trees = self._read_parts()
        if CORE_PART not in trees:
            trees[CORE_PART] = ET.Element(f"{{{NS['cp']}}}coreProperties")
        if APP_PART not in trees and any(values.get(k) for k in ("manager", "company")):
            trees[APP_PART] = ET.Element(f"{{{APP_NS}}}Properties")

        changed = set()
        for key, _label, part, tag in OFFICE_FIELDS:
            root = trees.get(part)
            if root is None or key not in values:
                continue
            changed.add(part)
            node = root.find(tag)
            if values[key]:
                if node is None:
                    node = ET.SubElement(root, tag)
                node.text = values[key]
            elif node is not None:
                root.remove(node)

        if date is not None:
            changed.add(CORE_PART)
            core = trees[CORE_PART]
            node = core.find(CREATED_TAG)
            if node is None:
                node = ET.SubElement(core, CREATED_TAG)
                node.set(f"{{{NS['xsi']}}}type", "dcterms:W3CDTF")
            node.text = date.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        if changed:
            self._write_package({part: trees[part] for part in changed})

    def _write_package(self, trees):
        serialized = {part: ET.tostring(root, encoding="UTF-8", xml_declaration=True)
                      for part, root in trees.items()}

        def write(tmp_path):
            with zipfile.ZipFile(self.path) as src, \
                    zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED) as dst:
                existing = set(src.namelist())
                missing = [p for p in serialized if p not in existing]
                for item in src.infolist():
                    data = src.read(item.filename)
                    if item.filename in serialized:
                        data = serialized[item.filename]
                    elif missing and item.filename == "[Content_Types].xml":
                        data = self._add_content_types(data, missing)
                    elif missing and item.filename == "_rels/.rels":
                        data = self._add_relationships(data, missing)
                    dst.writestr(item, data)
                for part in missing:
                    dst.writestr(part, serialized[part])
        _replace_atomically(self.path, write, self.path.suffix)

    # These two files are inserted into as text, so the rest of them stays byte-identical.

    @staticmethod
    def _add_content_types(data, parts):
        entries = "".join(f'<Override PartName="/{p}" ContentType="{PARTS[p][1]}"/>'
                          for p in parts)
        return data.replace(b"</Types>", entries.encode() + b"</Types>")

    @staticmethod
    def _add_relationships(data, parts):
        entries = "".join(f'<Relationship Id="rIdMediaManager{i}" Type="{PARTS[p][0]}" '
                          f'Target="{p}"/>' for i, p in enumerate(parts))
        return data.replace(b"</Relationships>", entries.encode() + b"</Relationships>")
