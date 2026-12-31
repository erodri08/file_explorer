import os

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from media_manager import macos
from media_manager.settings import Settings
from media_manager.ui.sidebar import FolderTree
from media_manager.utils import file_signature


def test_signature_notices_edits_and_tags(tmp_path):
    path = tmp_path / "a.txt"
    path.write_text("x")
    first = file_signature(path)
    assert file_signature(path) == first
    path.write_text("xy")
    second = file_signature(path)
    macos.set_tags(path, ["Red"])
    assert len({first, second, file_signature(path)}) == 3
    path.unlink()
    assert file_signature(path) is None


@pytest.fixture
def tree(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    for name in ("one/inner", "two"):
        (tmp_path / "root" / name).mkdir(parents=True)
    root = str(tmp_path / "root")
    monkeypatch.setattr("media_manager.ui.sidebar.list_roots", lambda: [(root, "root")])
    settings = Settings(QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat))
    widget = FolderTree(settings)
    widget._app = app
    return widget


def test_tree_sync_keeps_open_folders_and_selection(tree, tmp_path):
    root = tmp_path / "root"
    inner = str(root / "one" / "inner")
    tree.highlight(inner)
    (root / "two").rmdir()
    (root / "new").mkdir()
    tree.refresh(str(root))
    item = tree.topLevelItem(0)
    assert [item.child(i).text(0) for i in range(item.childCount())] == ["new", "one"]
    assert item.child(1).isExpanded() and tree.current_path() == inner
    assert tree.loaded_folders()[str(root)] == os.stat(root).st_mtime_ns


def test_removing_the_current_folder_does_not_navigate(tree, tmp_path):
    clicked = []
    tree.folder_clicked.connect(clicked.append)
    tree.highlight(str(tmp_path / "root" / "two"))
    (tmp_path / "root" / "two").rmdir()
    tree.refresh(str(tmp_path / "root"))
    assert not tree._key_timer.isActive() and clicked == []
