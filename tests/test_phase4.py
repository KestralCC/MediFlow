import json
import os
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import asdict
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication

from src.core import converter as conv
from src.core import ffmpeg as ff
from src.core.errors import InvalidMedia
from src.core.ffprobe import probe_any
from src.core.presets import PresetStore
from src.database.database import Database
from src.utils import i18n
from src.utils.settings import Settings

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def pump(cond, timeout=60):
    end = time.time() + timeout
    while not cond() and time.time() < end:
        QCoreApplication.processEvents(); time.sleep(0.02)
    QCoreApplication.processEvents()
    assert cond()


# ------------------------------------------------------------------ database
def test_history_crud_search_and_limits(tmp_path):
    db = Database(tmp_path / "t.db")
    for i in range(5):
        db.add_history(original_name=f"clip_{i}.mp4", converted_name=f"clip_{i}.mkv", source_format="mp4",
                       output_format="mkv", status="done" if i % 2 else "failed", options={"quality": i})
    assert db.count_history() == 5
    assert [e.original_name for e in db.search_history("clip_3")] == ["clip_3.mp4"]
    assert len(db.search_history("failed")) == 3 and len(db.search_history("mkv")) == 5
    assert db.search_history("100%") == [] and db.search_history("clip_") != []   # LIKE wildcards are escaped
    newest = db.search_history()[0]
    assert newest.original_name == "clip_4.mp4" and newest.options == {"quality": 4}
    db.prune_history(2)
    assert db.count_history() == 2
    db.delete_history(db.search_history()[0].id)
    assert db.count_history() == 1 and db.clear_history() == 1 and db.count_history() == 0


def test_database_recovers_from_corrupt_file(tmp_path):
    p = tmp_path / "t.db"; p.write_text("this is not sqlite")
    db = Database(p)
    db.add_history(original_name="a", status="done")
    assert db.count_history() == 1 and (tmp_path / "t.db.corrupt").exists()


def test_settings_persist_and_defaults(tmp_path):
    s = Settings(tmp_path / "t.db")
    assert s.get("theme") == "dark" and s.get("hwaccel") == "none" and s.get("history_limit") == 500
    s.set("language", "it"); s.set("history_limit", 0)
    again = Settings(tmp_path / "t.db")
    assert again.get("language") == "it" and again.get("history_limit") == 0


def test_legacy_json_settings_are_migrated(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))  # Linux / macOS
    monkeypatch.setenv("APPDATA", str(tmp_path))        # Windows
    d = tmp_path / "MediFlow"; d.mkdir()
    (d / "settings.json").write_text(json.dumps({"theme": "light"}))
    assert Settings().get("theme") == "light"
    assert (d / "settings.json.migrated").exists() and not (d / "settings.json").exists()


# ---------------------------------------------------------- metadata (ffprobe)
def test_probe_any_for_images_needs_no_ffprobe(tmp_path):
    from PIL import Image
    p = tmp_path / "a.png"; Image.new("RGB", (64, 32)).save(p)
    info = probe_any(p, ffprobe=None)
    assert (info.width, info.height, info.video_codec) == (64, 32, "png")
    bad = tmp_path / "bad.jpg"; bad.write_bytes(b"x")
    with pytest.raises(InvalidMedia):
        probe_any(bad)


def test_metadata_panel_updates_off_thread(app, tmp_path, sample_video):
    from src.ui.video_page import VideoPage
    page = VideoPage(PresetStore(tmp_path / "p.json"))
    assert not page.meta.message.isHidden()                       # hint shown with no selection
    page.add_files([str(sample_video)])
    page.table.selectRow(0)
    pump(lambda: page.meta.message.isHidden())
    v = {k: lab.text() for k, lab in page.meta._values.items()}
    assert v["resolution"] == "320x240" and v["vcodec"] == "mpeg4" and v["acodec"] == "aac"
    assert v["fps"] == "25 fps" and v["duration"] == "0:02" and v["filename"] == "sample.mp4"


def test_metadata_panel_reports_unreadable_file(app, tmp_path, ffmpeg_path):
    from src.ui.video_page import VideoPage
    page = VideoPage(PresetStore(tmp_path / "p.json"))
    bad = tmp_path / "bad.mp4"; bad.write_text("garbage")
    page.add_files([str(bad)]); page.table.selectRow(0)
    pump(lambda: page.meta.message.text().startswith("The file is corrupted"))


# ------------------------------------------------------------------- hardware
def test_hw_encoder_selection_is_pure_and_optional():
    enc = frozenset({"libx264", "h264_nvenc", "h264_qsv", "aac"})
    o = conv.VideoOptions()
    sw = conv.build_video_args(Path("a"), Path("b.mp4"), o, enc)
    nv = conv.build_video_args(Path("a"), Path("b.mp4"), o, enc, hw="nvenc")
    qs = conv.build_video_args(Path("a"), Path("b.mp4"), o, enc, hw="qsv")
    amd = conv.build_video_args(Path("a"), Path("b.mp4"), o, enc, hw="amf")   # not in this build
    assert "libx264" in sw and "h264_nvenc" in nv and "-cq" in nv and "-global_quality" in qs
    assert amd == sw


def test_hardware_failure_falls_back_to_software(tmp_path, sample_video, ffmpeg_path):
    if "h264_nvenc" not in ff.available_encoders(ffmpeg_path) or "libx264" not in ff.available_encoders(ffmpeg_path):
        pytest.skip("needs an FFmpeg build with both h264_nvenc and libx264")
    job = conv.Job("video", sample_video, tmp_path, conv.VideoOptions("mp4", "h264", "aac"), hwaccel="nvenc")
    out = conv.execute(job, ffmpeg_path=ffmpeg_path, ffprobe_path=ff.find_executable("ffprobe"),
                       on_progress=lambda p: None, cancel=threading.Event())
    assert out.is_file() and out.stat().st_size > 0      # no GPU here: NVENC fails, software succeeds


# ------------------------------------------------- history recording / reuse / GUI
def test_conversions_are_recorded_and_reusable(app, tmp_path, sample_video, ffmpeg_path):
    from src.ui.main_window import MainWindow
    w = MainWindow(Settings(tmp_path / "s.db"), PresetStore(tmp_path / "p.json"))
    src = tmp_path / "clip.mp4"; shutil.copy(sample_video, src)
    bad = tmp_path / "bad.mp4"; bad.write_text("garbage")
    page = w.pages["video"]
    page.add_files([str(src), str(bad)])
    page.container.setCurrentIndex(page.container.findData("mkv"))
    page.vcodec.setCurrentIndex(page.vcodec.findData("mpeg4"))
    page.resolution.setCurrentIndex(page.resolution.findData(360))
    page.start(); pump(lambda: page._worker is None)

    entries = {e.original_name: e for e in w.settings_page._db.search_history()}
    ok, failed = entries["clip.mp4"], entries["bad.mp4"]
    assert (ok.status, ok.source_format, ok.output_format, ok.converted_name) == ("done", "mp4", "mkv", "clip.mkv")
    assert Path(ok.output_path).is_file() and ok.options["height"] == 360
    assert failed.status == "failed" and "corrupted" in failed.message
    assert w.home._recent_labels and "clip.mp4" in w.home._recent_labels[-1].text() + w.home._recent_labels[0].text()

    # history page: search, selection, reuse
    hp = w.history_page
    hp.search.setText("clip"); assert len(hp._entries) == 1
    hp.table.selectRow(0)
    assert hp.reuse_btn.isEnabled() and hp.open_btn.isEnabled()
    page.clear()
    page.resolution.setCurrentIndex(0)
    hp.reuse_btn.click()
    assert page.resolution.currentData() == 360 and page.container.currentData() == "mkv"
    assert w.stack.currentIndex() == 1 and len(page._files) == 1       # source re-added too


def test_clear_history_from_settings(app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    from src.ui.main_window import MainWindow
    w = MainWindow(Settings(tmp_path / "s.db"), PresetStore(tmp_path / "p.json"))
    db = w.settings_page._db
    db.add_history(original_name="a.mp4", status="done")
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
    w.settings_page.clear_btn.click()
    assert db.count_history() == 0


def test_settings_apply_immediately(app, tmp_path, ffmpeg_path):
    from src.ui.main_window import MainWindow
    s = Settings(tmp_path / "s.db")
    w = MainWindow(s, PresetStore(tmp_path / "p.json"))
    sp = w.settings_page
    try:
        sp.theme.setCurrentIndex(sp.theme.findData("light"))
        assert s.get("theme") == "light" and "#f3f4f8" in app.styleSheet()
        sp.quality.setCurrentIndex(sp.quality.findData("max"))
        assert w.pages["video"].quality.value() == 92 and w.pages["compress"].preset.currentData() == "max"
        assert w.pages["image"].quality.value() == 92
        sp._save("output_dir", str(tmp_path))
        assert all(p._output_dir == tmp_path for p in w.pages.values())
        sp._save("ffmpeg_path", "/nonexistent/ffmpeg")                 # invalid path -> clearly "missing"
        assert ff.find_executable("ffmpeg") is None
        assert not w.pages["video"].banner.isHidden() and "not found" in sp.tool_status.text()
        sp._save("ffmpeg_path", ffmpeg_path)                           # valid explicit path works
        assert ff.find_executable("ffmpeg") == ffmpeg_path and w.pages["video"].banner.isHidden()
    finally:
        ff.set_custom_paths("", "")


def test_filename_suffix_mode(app, tmp_path, sample_video, ffmpeg_path):
    from src.ui.video_page import VideoPage
    s = Settings(tmp_path / "s.db"); s.set("filename_mode", "suffix")
    page = VideoPage(PresetStore(tmp_path / "p.json")); page.settings = s
    src = tmp_path / "x.mp4"; shutil.copy(sample_video, src)
    page.add_files([str(src)])
    page.container.setCurrentIndex(page.container.findData("mkv"))
    page.vcodec.setCurrentIndex(page.vcodec.findData("mpeg4"))
    page.start(); pump(lambda: page._worker is None)
    assert (tmp_path / "x_converted.mkv").is_file()


def test_verify_executable(ffmpeg_path, tmp_path):
    assert "ffmpeg" in ff.verify_executable(ffmpeg_path)
    fake = tmp_path / "fake"; fake.write_text("#!/bin/sh\necho hello\n"); fake.chmod(0o755)
    assert ff.verify_executable(str(fake)) is None and ff.verify_executable("/nope") is None


# ------------------------------------------------------------------------ i18n
def test_italian_ui(app, tmp_path):
    from src.ui.main_window import MainWindow
    from src.utils.translations_it import IT
    assert all(isinstance(k, str) and v.strip() for k, v in IT.items())
    i18n.set_language("it")
    try:
        assert i18n.tr("Cancel") == "Annulla" and i18n.tr("never translated") == "never translated"
        w = MainWindow(Settings(tmp_path / "s.db"), PresetStore(tmp_path / "p.json"))
        labels = [b.text() for b in w.sidebar._buttons]
        assert labels[1] == "Convertitore video" and labels[5] == "Strumenti" and labels[6] == "Cronologia" and labels[7] == "Impostazioni"
        assert w.pages["video"].start_btn.text() == "Avvia conversione"
        assert w.pages["video"].table.horizontalHeaderItem(4).text() == "Stato"
        assert w.history_page.search.placeholderText().startswith("Cerca")
    finally:
        i18n.set_language("en")
    assert i18n.tr("Cancel") == "Cancel"


# ------------------------------------------------------------------ whole app
def test_app_selftest_runs_headless(tmp_path):
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "XDG_DATA_HOME": str(tmp_path)}
    out = subprocess.run([sys.executable, "main.py", "--selftest"], cwd=ROOT, env=env,
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0 and "selftest OK" in out.stdout, out.stdout + out.stderr


def test_metadata_format_prefers_file_extension():
    from src.core.ffprobe import MediaInfo
    from src.ui.metadata_panel import describe
    mp4 = MediaInfo(path="a", filename="a.mp4", format_name="mov,mp4,m4a,3gp,3g2,mj2")
    mkv = MediaInfo(path="a", filename="a.mkv", format_name="matroska,webm")
    assert describe(mp4)["format"] == "MP4" and describe(mkv)["format"] == "MKV"
