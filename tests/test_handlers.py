import datetime
from pathlib import Path

import pytest
from PIL import Image

from media_manager.handlers import get_handler
from media_manager.handlers.base import FallbackHandler
from media_manager.handlers.documents import DocxHandler, XlsxHandler
from media_manager.handlers.images import ExifImageHandler, PngImageHandler
from media_manager.imaging import convert_image
from media_manager.utils import file_kind, human_size


@pytest.mark.parametrize("name,kind", [
    ("a.JPG", "image"), ("b.mov", "video"), ("c.flac", "audio"), ("d.pdf", "pdf"),
    ("e.docx", "docx"), ("f.xlsx", "xlsx"), ("g.pptx", "pptx"), ("h.txt", "other"),
])
def test_file_kind(tmp_path, name, kind):
    assert file_kind(tmp_path / name) == kind


def test_file_kind_folder(tmp_path):
    assert file_kind(tmp_path) == "folder"


def test_human_size():
    assert human_size(512) == "512 B"
    assert human_size(2048) == "2.0 KB"
    assert human_size(5 * 1024 ** 3) == "5.0 GB"


def test_get_handler_picks_type(tmp_path):
    assert isinstance(get_handler(tmp_path / "x.jpg"), ExifImageHandler)
    assert isinstance(get_handler(tmp_path / "x.png"), PngImageHandler)
    assert isinstance(get_handler(tmp_path / "x.txt"), FallbackHandler)


def test_jpeg_exif_round_trip(tmp_path):
    path = tmp_path / "photo.jpg"
    Image.new("RGB", (10, 10), "red").save(path)
    when = datetime.datetime(2020, 5, 17, 8, 30, 0)
    handler = get_handler(path)
    handler.save({"artist": "Ada", "description": "Test"}, when, None)

    fields = {f.key: f.value for f in get_handler(path).fields()}
    assert fields["artist"] == "Ada"
    assert fields["description"] == "Test"
    assert get_handler(path).get_embedded_date() == when


def test_png_text_round_trip(tmp_path):
    path = tmp_path / "pic.png"
    Image.new("RGB", (10, 10)).save(path)
    get_handler(path).save({"title": "Hello", "author": "Me"}, None, None)
    fields = {f.key: f.value for f in get_handler(path).fields()}
    assert fields["title"] == "Hello"
    assert fields["author"] == "Me"


def test_docx_round_trip(tmp_path):
    from docx import Document
    path = tmp_path / "doc.docx"
    Document().save(path)
    DocxHandler(path).save({"title": "Report", "author": "Ada"}, None, None)
    fields = {f.key: f.value for f in DocxHandler(path).fields()}
    assert fields["title"] == "Report"
    assert fields["author"] == "Ada"


def test_xlsx_round_trip(tmp_path):
    from openpyxl import Workbook
    path = tmp_path / "book.xlsx"
    Workbook().save(path)
    XlsxHandler(path).save({"author": "Ada", "comments": "Notes"}, None, None)
    fields = {f.key: f.value for f in XlsxHandler(path).fields()}
    assert fields["author"] == "Ada"
    assert fields["comments"] == "Notes"


def test_convert_png_with_alpha_to_jpeg(tmp_path):
    src = tmp_path / "a.png"
    Image.new("RGBA", (8, 8), (0, 0, 255, 128)).save(src)
    out = tmp_path / "a.jpg"
    convert_image(src, "JPEG", out)
    assert Image.open(out).format == "JPEG"
    assert src.exists()
