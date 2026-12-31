import io

import pytest
from mutagen.apev2 import APEv2
from mutagen.flac import FLAC
from mutagen.id3 import APIC, COMM, ID3, TALB, TDRC, TPE1, TSOP
from PIL import Image

from media_manager import macos
from media_manager.editing import Changes, apply_changes
from media_manager.handlers import get_handler

from conftest import needs_ffmpeg

pytestmark = needs_ffmpeg
REBUILD = Changes(rebuild_cover=True)


def picture(fmt="PNG", size=(60, 60), mode="RGB", **options):
    buf = io.BytesIO()
    Image.new(mode, size, "red").save(buf, fmt, **options)
    return buf.getvalue()


def add_cover(path, data, mime="image/png", kind=0, **save):
    tags = ID3(path)
    tags.delall("APIC")
    tags.add(APIC(encoding=1, mime=mime, type=kind, desc="Ünusual", data=data))
    tags.save(path, **save)


def audio_bytes(path):
    return path.read_bytes()[ID3(path).size:]


@pytest.mark.parametrize("data", [
    picture(), picture(size=(2000, 2000)), picture(size=(160, 90)), picture(size=(100, 99)),
    picture(mode="RGBA"), picture(mode="L"), picture("JPEG", progressive=True),
    picture("JPEG", mode="CMYK")])
def test_awkward_covers_become_plain_square_jpegs(mp3, data):
    apply_changes(mp3, Changes(values={"title": "Té", "year": "2001", "artist": "Someone"}))
    add_cover(mp3, data)
    before = audio_bytes(mp3)
    macos.set_tags(mp3, ["Blue"])
    apply_changes(mp3, REBUILD)

    tags = ID3(mp3)
    assert tags.version == (2, 3, 0)
    (cover,) = tags.getall("APIC")
    assert (cover.type, cover.mime, cover.desc, int(cover.encoding)) == (3, "image/jpeg", "", 0)
    image = Image.open(io.BytesIO(cover.data))
    assert image.format == "JPEG" and image.mode == "RGB" and not image.info.get("progressive")
    assert image.width == image.height <= 1000
    values = {f.key: f.value for f in get_handler(mp3).fields()}
    assert (values["title"], values["year"], values["artist"]) == ("Té", "2001", "Someone")
    assert audio_bytes(mp3) == before and macos.get_tags(mp3) == ["Blue"]


def test_clean_cover_is_not_recompressed(mp3):
    data = picture("JPEG")
    add_cover(mp3, data, "image/jpeg")
    apply_changes(mp3, REBUILD)
    apply_changes(mp3, REBUILD)
    assert get_handler(mp3).get_cover_bytes() == data


def test_front_cover_wins_over_other_pictures(mp3):
    front = picture("JPEG", (50, 50))
    add_cover(mp3, picture(), kind=4)
    tags = ID3(mp3)
    tags.add(APIC(encoding=0, mime="image/jpeg", type=3, desc="", data=front))
    tags.save(mp3)
    apply_changes(mp3, REBUILD)
    assert [a.data for a in ID3(mp3).getall("APIC")] == [front]


def test_stacked_tags_are_merged(mp3, tmp_path):
    audio = audio_bytes(mp3)
    blocks = []
    for frames in ([TPE1(3, ["First"])], [TPE1(3, ["Second"]), TALB(3, ["Only here"])]):
        block = tmp_path / "block"
        block.write_bytes(b"")
        tags = ID3()
        for frame in frames:
            tags.add(frame)
        tags.add(APIC(0, "image/png", 0, "", picture()))
        tags.save(block)
        blocks.append(block.read_bytes())
    mp3.write_bytes(b"".join(blocks) + audio)
    apply_changes(mp3, REBUILD)
    tags = ID3(mp3)
    assert (str(tags["TPE1"]), str(tags["TALB"])) == ("First", "Only here")
    assert audio_bytes(mp3) == audio


def test_ape_cover_removed_but_other_ape_data_kept(mp3):
    add_cover(mp3, picture())
    ape = APEv2()
    ape["Cover Art (Front)"] = "x"
    ape["REPLAYGAIN_TRACK_GAIN"] = "-3 dB"
    ape.save(str(mp3))
    apply_changes(mp3, REBUILD)
    assert [k.upper() for k in APEv2(str(mp3)).keys()] == ["REPLAYGAIN_TRACK_GAIN"]


def test_sort_names_survive_and_year_is_v23(mp3):
    tags = ID3(mp3)
    tags.add(TSOP(3, ["Ocean, Frank"]))
    tags.save(mp3)
    apply_changes(mp3, Changes(values={"year": "2016"}))
    raw = ID3(mp3, translate=False)
    assert str(raw["TSOP"]) == "Ocean, Frank"
    assert "TDRC" not in raw and str(raw["TYER"]) == "2016"


def test_flac_and_m4a(flac, m4a, tmp_path):
    art = tmp_path / "wide.png"
    Image.new("RGB", (160, 90), "green").save(art)
    for path in (flac, m4a):
        apply_changes(path, Changes(values={"artist": "A"}, cover=art, rebuild_cover=True))
        image = Image.open(io.BytesIO(get_handler(path).get_cover_bytes()))
        assert image.format == "JPEG" and image.size == (160, 160)
    assert (FLAC(flac).pictures[0].width, FLAC(flac).pictures[0].type) == (160, 3)


def test_missing_or_damaged_cover_leaves_file_alone(mp3):
    before = mp3.read_bytes()
    with pytest.raises(ValueError, match="no cover art"):
        apply_changes(mp3, REBUILD)
    assert mp3.read_bytes() == before
    add_cover(mp3, b"not an image")
    before = mp3.read_bytes()
    with pytest.raises(ValueError, match="damaged"):
        apply_changes(mp3, REBUILD)
    assert mp3.read_bytes() == before


def test_unusual_date_is_kept(mp3):
    add_cover(mp3, picture())
    tags = ID3(mp3)
    tags.add(TDRC(3, ["20230315"]))
    tags.save(mp3)
    apply_changes(mp3, REBUILD)
    assert {f.key: f.value for f in get_handler(mp3).fields()}["year"] == "2023"


def test_itunes_data_is_not_treated_as_a_comment(mp3):
    tags = ID3(mp3)
    tags.add(COMM(0, "eng", "iTunSMPB", ["00000000 00000210"]))
    tags.add(COMM(0, "eng", "", ["Mine"]))
    tags.save(mp3)
    assert {f.key: f.value for f in get_handler(mp3).fields()}["comment"] == "Mine"
    apply_changes(mp3, Changes(values={"comment": "Edited"}))
    assert sorted(str(c) for c in ID3(mp3).getall("COMM")) == ["00000000 00000210", "Edited"]
