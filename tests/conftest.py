import subprocess
import zipfile

import pytest
from PIL import Image

from media_manager import config

needs_ffmpeg = pytest.mark.skipif(not config.FFMPEG, reason="ffmpeg not installed")


def make_media(path, *args):
    subprocess.run([config.FFMPEG, "-y", "-v", "error", *args, str(path)], check=True)
    return path


@pytest.fixture
def jpeg(tmp_path):
    path = tmp_path / "photo.jpg"
    Image.new("RGB", (40, 30), "red").save(path)
    return path


@pytest.fixture
def mp3(tmp_path):
    return make_media(tmp_path / "song.mp3", "-f", "lavfi", "-i", "sine=duration=1")


@pytest.fixture
def m4a(tmp_path):
    return make_media(tmp_path / "song.m4a", "-f", "lavfi", "-i", "sine=duration=1", "-c:a", "aac")


@pytest.fixture
def flac(tmp_path):
    return make_media(tmp_path / "song.flac", "-f", "lavfi", "-i", "sine=duration=1")


@pytest.fixture
def mp4(tmp_path):
    return make_media(tmp_path / "clip.mp4", "-f", "lavfi", "-i", "testsrc=duration=1:size=160x120",
                      "-f", "lavfi", "-i", "sine=duration=1", "-shortest",
                      "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac")


def _ooxml(path, main_part, content_type):
    """A minimal but valid Office package with no docProps at all."""
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.'
                   'openxmlformats.org/package/2006/content-types"><Default Extension="rels" '
                   'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   f'<Override PartName="/{main_part}" ContentType="{content_type}"/></Types>')
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.'
                   'openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" '
                   'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
                   f'officeDocument" Target="{main_part}"/></Relationships>')
        z.writestr(main_part, "<placeholder/>")
        z.writestr("word/media/chart-data.bin", b"\x00\x01keep-me")
    return path


@pytest.fixture
def docx(tmp_path):
    return _ooxml(tmp_path / "report.docx", "word/document.xml",
                  "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml")


@pytest.fixture
def pdf(tmp_path):
    from pypdf import PdfWriter
    path = tmp_path / "doc.pdf"
    writer = PdfWriter()
    writer.add_blank_page(612, 792)
    writer.add_blank_page(612, 792)
    with open(path, "wb") as f:
        writer.write(f)
    return path
