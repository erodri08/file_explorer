import datetime
import zipfile

import pytest
from PIL import Image

from media_manager.handlers import REMOVE_COVER, get_handler
from media_manager.handlers.audio import AudioHandler
from media_manager.handlers.base import FallbackHandler
from media_manager.handlers.documents import OfficeHandler, PdfHandler
from media_manager.handlers.images import JpegHandler, PlainImageHandler, PngHandler, TiffHandler
from media_manager.handlers.video import VideoHandler
from media_manager.imaging import convert_image
from media_manager.utils import file_kind, human_size, kind_name

from conftest import needs_ffmpeg

WHEN = datetime.datetime(2020, 5, 17, 8, 30, 0)


def values_of(handler):
    return {f.key: f.value for f in handler.fields()}


@pytest.mark.parametrize("name,kind", [
    ("a.JPG", "image"), ("b.mov", "video"), ("c.flac", "audio"), ("c.aiff", "audio"),
    ("d.pdf", "pdf"), ("e.docx", "docx"), ("f.xlsx", "xlsx"), ("g.pptx", "pptx"),
    ("h.txt", "other"),
])
def test_file_kind(tmp_path, name, kind):
    assert file_kind(tmp_path / name) == kind


def test_kind_and_size_text(tmp_path):
    assert kind_name(tmp_path / "x.jpg", is_dir=False) == "JPEG image"
    assert kind_name(tmp_path / "x.zzz", is_dir=False) == "ZZZ file"
    assert kind_name(tmp_path, is_dir=True) == "Folder"
    assert human_size(512) == "512 bytes"
    assert human_size(2_500_000) == "2.5 MB"


def test_handler_selection(tmp_path):
    assert isinstance(get_handler(tmp_path / "x.jpg"), JpegHandler)
    assert isinstance(get_handler(tmp_path / "x.tiff"), TiffHandler)
    assert isinstance(get_handler(tmp_path / "x.png"), PngHandler)
    assert isinstance(get_handler(tmp_path / "x.heic"), PlainImageHandler)
    assert isinstance(get_handler(tmp_path / "x.docx"), OfficeHandler)
    assert isinstance(get_handler(tmp_path / "x.txt"), FallbackHandler)


# ---------------- images ----------------

def test_jpeg_round_trip(jpeg):
    JpegHandler(jpeg).save({
        "title": "Beach day", "artist": "Ada", "keywords": "sea; sun", "rating": "4",
        "comment": "Ünïcode ✓", "lens_model": "50mm", "gps_lat": "40.7128",
        "gps_lon": "-74.0060", "gps_alt": "-3.5",
    }, WHEN)
    h = JpegHandler(jpeg)
    v = values_of(h)
    assert (v["title"], v["artist"], v["keywords"], v["rating"]) == ("Beach day", "Ada", "sea; sun", "4")
    assert v["comment"] == "Ünïcode ✓"
    assert v["lens_model"] == "50mm"
    assert float(v["gps_lat"]) == pytest.approx(40.7128, abs=1e-4)
    assert float(v["gps_lon"]) == pytest.approx(-74.006, abs=1e-4)
    assert float(v["gps_alt"]) == pytest.approx(-3.5)
    assert h.get_embedded_date() == WHEN
    assert ("Dimensions", "40 × 30") in h.info()


def test_jpeg_clearing_a_field(jpeg):
    JpegHandler(jpeg).save({"artist": "Ada"}, None)
    JpegHandler(jpeg).save({"artist": ""}, None)
    assert values_of(JpegHandler(jpeg))["artist"] == ""


def test_jpeg_bad_rating(jpeg):
    with pytest.raises(ValueError):
        JpegHandler(jpeg).save({"rating": "lots"}, None)


@pytest.mark.parametrize("fmt,ext,cls", [("TIFF", ".tiff", TiffHandler), ("PNG", ".png", PngHandler)])
def test_tiff_png_dates(tmp_path, fmt, ext, cls):
    path = tmp_path / f"pic{ext}"
    Image.new("RGB", (10, 10), "blue").save(path, format=fmt)
    cls(path).save({"artist": "Ada"}, WHEN)
    assert cls(path).get_embedded_date() == WHEN
    assert values_of(cls(path))["artist"] == "Ada"


def test_png_text_chunks_kept(tmp_path):
    path = tmp_path / "pic.png"
    Image.new("RGBA", (10, 10)).save(path)
    PngHandler(path).save({"png_title": "Hello", "png_author": "Me"}, None)
    PngHandler(path).save({"png_author": ""}, None)
    v = values_of(PngHandler(path))
    assert v["png_title"] == "Hello" and v["png_author"] == ""
    assert Image.open(path).mode == "RGBA"


def test_convert_keeps_exif_and_original(tmp_path):
    src = tmp_path / "a.png"
    Image.new("RGBA", (8, 8), (0, 0, 255, 128)).save(src)
    PngHandler(src).save({}, WHEN)
    out = tmp_path / "a.jpg"
    convert_image(src, "JPEG", out)
    assert Image.open(out).format == "JPEG"
    assert JpegHandler(out).get_embedded_date() == WHEN
    assert src.exists()


# ---------------- audio ----------------

@needs_ffmpeg
@pytest.mark.parametrize("fixture", ["mp3", "m4a", "flac"])
def test_audio_round_trip(request, fixture, jpeg):
    path = request.getfixturevalue(fixture)
    AudioHandler(path).save({
        "title": "Song", "artist": "Band", "track": "3/12", "disc": "1/2", "bpm": "120",
        "publisher": "Label", "isrc": "USABC1234567", "lyrics": "la la\nla", "comment": "hi",
    }, None, jpeg)
    h = AudioHandler(path)
    v = values_of(h)
    assert (v["title"], v["artist"], v["track"], v["disc"], v["bpm"]) == ("Song", "Band", "3/12", "1/2", "120")
    assert (v["publisher"], v["isrc"], v["lyrics"], v["comment"]) == ("Label", "USABC1234567", "la la\nla", "hi")
    assert h.get_cover_bytes()
    assert dict(h.info())["Duration"] == "0:01"

    AudioHandler(path).save({}, None, REMOVE_COVER)
    assert AudioHandler(path).get_cover_bytes() is None


# ---------------- video ----------------

@needs_ffmpeg
def test_video_round_trip(mp4):
    VideoHandler(mp4).save({"title": "Trip", "description": "Long\ntext", "genre": "Home"}, WHEN)
    h = VideoHandler(mp4)
    v = values_of(h)
    assert (v["title"], v["genre"], v["description"]) == ("Trip", "Home", "Long\ntext")
    assert h.get_embedded_date() == WHEN
    info = dict(h.info())
    assert info["Dimensions"] == "160 × 120"
    assert info["Video Codec"] == "H264"
    assert "Audio" in info  # audio track survived the rewrite


# ---------------- documents ----------------

def test_pdf_round_trip(pdf):
    PdfHandler(pdf).save({"title": "Report", "author": "Ada", "producer": "Me"}, WHEN)
    h = PdfHandler(pdf)
    v = values_of(h)
    assert (v["title"], v["author"], v["producer"]) == ("Report", "Ada", "Me")
    assert h.get_embedded_date() == WHEN
    assert dict(h.info())["Pages"] == "2"


def test_office_creates_properties_and_keeps_other_parts(docx):
    OfficeHandler(docx).save({"title": "Plan", "author": "Ada", "company": "Acme",
                              "comments": "line1\nline2"}, WHEN)
    h = OfficeHandler(docx)
    v = values_of(h)
    assert (v["title"], v["author"], v["company"], v["comments"]) == ("Plan", "Ada", "Acme", "line1\nline2")
    assert h.get_embedded_date() == WHEN
    with zipfile.ZipFile(docx) as z:
        assert z.read("word/media/chart-data.bin") == b"\x00\x01keep-me"
        assert b"docProps/core.xml" in z.read("[Content_Types].xml")
        assert b"docProps/core.xml" in z.read("_rels/.rels")

    OfficeHandler(docx).save({"title": ""}, None)
    assert values_of(OfficeHandler(docx))["title"] == ""
    assert values_of(OfficeHandler(docx))["author"] == "Ada"
