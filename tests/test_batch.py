import shutil

import pytest
from PIL import Image

from media_manager import macos
from media_manager.batch import PER_SONG_FIELDS, apply_batch, can_batch_edit, read_batch
from media_manager.editing import Changes, apply_changes
from media_manager.handlers import REMOVE_COVER, get_handler

from conftest import needs_ffmpeg

pytestmark = needs_ffmpeg


def tags(path):
    return {f.key: f.value for f in get_handler(path).fields()}


def shared(paths):
    return {f.key: f for f in read_batch(paths).fields}


@pytest.fixture
def songs(mp3, m4a, flac):
    paths = [mp3, m4a, flac]
    for n, path in enumerate(paths, 1):
        apply_changes(path, Changes(values={
            "title": f"Song {n}", "track": str(n), "artist": f"Artist {n}",
            "album": "Same Album", "lyrics": f"Words {n}"}))
    return paths


@pytest.fixture
def art(tmp_path):
    path = tmp_path / "art.png"
    Image.new("RGB", (50, 50), "blue").save(path)
    return path


def test_only_audio_selections_qualify(songs, jpeg, tmp_path):
    assert can_batch_edit(songs)
    assert not can_batch_edit(songs[:1])
    assert not can_batch_edit(songs + [jpeg])
    assert not can_batch_edit(songs + [tmp_path])


def test_shared_and_mixed_values(songs):
    fields = shared(songs)
    assert fields["album"].value == "Same Album" and not fields["album"].mixed
    assert fields["artist"].mixed and fields["artist"].value == ""
    assert fields["artist"].values == ["Artist 1", "Artist 2", "Artist 3"]
    assert not PER_SONG_FIELDS & fields.keys()


def test_changes_only_the_given_fields(songs, art):
    macos.set_tags(songs[0], ["Red"])
    seen = []
    new = {"album": "New Album", "albumartist": "Various", "year": "2001", "genre": "Jazz"}
    result = apply_batch(songs, Changes(values=new, cover=art), lambda *a: seen.append(a))
    assert result.saved == songs and result.errors == []
    assert seen == [(1, 3), (2, 3), (3, 3)]
    for n, path in enumerate(songs, 1):
        now = tags(path)
        assert {k: now[k] for k in new} == new
        assert (now["title"], now["track"], now["artist"], now["lyrics"]) == (
            f"Song {n}", str(n), f"Artist {n}", f"Words {n}")
    batch = read_batch(songs)
    assert batch.cover and not batch.covers_mixed
    assert macos.get_tags(songs[0]) == ["Red"]


def test_clear_field_and_remove_cover(songs, art):
    apply_changes(songs[1], Changes(cover=art))
    assert read_batch(songs).covers_mixed
    apply_batch(songs, Changes(values={"artist": ""}, cover=REMOVE_COVER))
    batch = read_batch(songs)
    assert batch.cover is None and not batch.covers_mixed
    assert all(tags(p)["artist"] == "" for p in songs)


def test_bad_number_writes_nothing(songs):
    result = apply_batch(songs, Changes(values={"album": "X", "bpm": "fast"}))
    assert [p for p, _ in result.errors] == [songs[1]] and result.saved == []
    assert all(tags(p)["album"] == "Same Album" for p in songs)


def test_one_broken_file_does_not_stop_the_rest(songs, tmp_path):
    broken = tmp_path / "broken.flac"
    broken.write_text("not audio")
    result = apply_batch([broken] + songs, Changes(values={"album": "X"}))
    assert [p for p, _ in result.errors] == [broken] and result.saved == songs
    assert all(tags(p)["album"] == "X" for p in songs)


def test_reading_can_be_cancelled(songs):
    assert read_batch(songs, cancelled=lambda: True) is None


@pytest.mark.parametrize("ext", ["wav", "aiff", "ogg", "opus"])
def test_other_formats(mp3, art, tmp_path, ext):
    from conftest import make_media
    codec = {"ogg": ["-c:a", "libvorbis"], "opus": ["-c:a", "libopus"]}.get(ext, [])
    try:
        one = make_media(tmp_path / f"a.{ext}", "-f", "lavfi", "-i", "sine=duration=1", *codec)
    except Exception:
        pytest.skip(f"ffmpeg can't make .{ext}")
    paths = [one, tmp_path / f"b.{ext}"]
    shutil.copy(one, paths[1])
    assert not apply_batch(paths, Changes(values={"album": "A", "artist": "B"}, cover=art)).errors
    assert shared(paths)["album"].value == "A" and read_batch(paths).cover
