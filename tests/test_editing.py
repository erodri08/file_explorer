import datetime
import os

import pytest

from media_manager import macos
from media_manager.editing import (
    CREATED, EMBEDDED, MODIFIED, Changes, apply_changes, delete_permanently, duplicate,
)
from media_manager.handlers.images import JpegHandler
from media_manager.handlers.video import VideoHandler
from media_manager.utils import get_filesystem_dates

from conftest import needs_ffmpeg

WHEN = datetime.datetime(2019, 3, 4, 5, 6, 7)


def test_finder_tags_round_trip(tmp_path):
    f = tmp_path / "a.txt"
    f.write_text("x")
    macos.set_tags(f, ["Red", "Work"])
    assert macos.get_tags(f) == ["Red", "Work"]
    assert dict(macos.get_tags_with_colors(f))["Red"] == 6
    macos.set_tags(f, [])
    assert macos.get_tags(f) == []


def test_set_created_date(tmp_path):
    f = tmp_path / "a.txt"
    f.write_text("x")
    macos.set_created_date(f, WHEN)
    assert get_filesystem_dates(f)[1] == WHEN


def test_rename_tags_and_all_dates(jpeg):
    new = apply_changes(jpeg, Changes(new_name="renamed.jpg", tags=["Blue"], date=WHEN,
                                      date_targets={EMBEDDED, CREATED, MODIFIED}))
    assert new.name == "renamed.jpg" and not jpeg.exists()
    assert macos.get_tags(new) == ["Blue"]
    assert JpegHandler(new).get_embedded_date() == WHEN
    assert get_filesystem_dates(new) == (WHEN, WHEN)


def test_rename_refuses_existing(jpeg):
    (jpeg.parent / "taken.jpg").write_text("x")
    with pytest.raises(FileExistsError):
        apply_changes(jpeg, Changes(new_name="taken.jpg"))


@needs_ffmpeg
def test_rewrite_keeps_created_date_and_tags(mp4):
    macos.set_created_date(mp4, WHEN)
    macos.set_tags(mp4, ["Green"])
    apply_changes(mp4, Changes(values={"title": "New"}))
    assert VideoHandler(mp4).fields()[0].value == "New"
    assert get_filesystem_dates(mp4)[1] == WHEN
    assert macos.get_tags(mp4) == ["Green"]


def test_only_modified_date(jpeg):
    # (A Modified date earlier than Created makes macOS move Created back too, so go later.)
    later = datetime.datetime.now().replace(microsecond=0) + datetime.timedelta(days=2)
    apply_changes(jpeg, Changes(date=later, date_targets={MODIFIED}))
    modified, created = get_filesystem_dates(jpeg)
    assert modified == later and created != later
    assert JpegHandler(jpeg).get_embedded_date() is None


def test_duplicate_and_delete(tmp_path):
    f = tmp_path / "a.txt"
    f.write_text("x")
    copy1, copy2 = duplicate(f), duplicate(f)
    assert copy1.name == "a copy.txt" and copy2.name == "a copy 2.txt"
    assert delete_permanently([copy1, copy2]) == []
    assert sorted(os.listdir(tmp_path)) == ["a.txt"]
