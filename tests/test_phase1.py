import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from src.ui.main_window import MainWindow
from src.ui.sidebar import NAV_ITEMS
from src.utils.file_utils import human_size, media_kind
from src.utils.settings import Settings


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_media_kind():
    assert media_kind("a.MP4") == "video"
    assert media_kind("a.flac") == "audio"
    assert media_kind("a.webp") == "image"
    assert media_kind("a.txt") is None


def test_human_size():
    assert human_size(512) == "512 B"
    assert human_size(2048) == "2.0 KB"


def test_settings_roundtrip(tmp_path):
    p = tmp_path / "s.json"
    s = Settings(p); s.set("theme", "light")
    assert Settings(p).get("theme") == "light"


def test_settings_corrupt_file(tmp_path):
    p = tmp_path / "s.json"; p.write_text("{nope")
    assert Settings(p).get("theme") == "dark"


def test_navigation_and_theme(app, tmp_path):
    w = MainWindow(Settings(tmp_path / "s.json"))
    assert w.stack.count() == len(NAV_ITEMS)
    w.sidebar.page_selected.emit(6)
    assert w.stack.currentIndex() == 6
    w.apply_theme("light")
    assert "#f3f4f8" in app.styleSheet()


def test_home_add_files(app, tmp_path):
    w = MainWindow(Settings(tmp_path / "s.json"))
    home = w.stack.widget(0)
    good = tmp_path / "clip.mp4"; good.write_bytes(b"x" * 10)
    bad = tmp_path / "notes.txt"; bad.write_text("hi")
    home.add_files([str(good), str(bad), str(good)])
    assert home.file_list.count() == 1
    home.clear()
    assert home.file_list.count() == 0
