"""GUI tests for trim/crop/rotate controls, the Tools section, HEIC/metadata and batch renaming."""
import shutil
import subprocess
import time
from pathlib import Path

import pytest
from PIL import Image
from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication

from src.core.ffprobe import probe
from src.core.imageformats import heif_available
from src.core.presets import PresetStore
from src.utils.settings import Settings


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def pump(cond, timeout=90):
    end = time.time() + timeout
    while not cond() and time.time() < end:
        QCoreApplication.processEvents(); time.sleep(0.02)
    QCoreApplication.processEvents()
    assert cond()


def window(tmp_path):
    from src.ui.main_window import MainWindow
    return MainWindow(Settings(tmp_path / "s.db"), PresetStore(tmp_path / "p.json"))


def copy(sample, tmp_path, name="clip.mp4"):
    dst = tmp_path / name; shutil.copy(sample, dst); return dst


def mkv_mpeg4(page):
    page.container.setCurrentIndex(page.container.findData("mkv"))
    page.vcodec.setCurrentIndex(page.vcodec.findData("mpeg4"))


# ------------------------------------------------------------ video edit controls
def test_video_page_trim_crop_rotate_end_to_end(app, tmp_path, sample_video, ffmpeg_path):
    w = window(tmp_path); page = w.pages["video"]
    src = copy(sample_video, tmp_path)
    page.add_files([str(src)]); mkv_mpeg4(page)
    page.trim.start.setText("0:00.5"); page.trim.end.setText("1.5")
    page.crop.mode.setCurrentIndex(page.crop.mode.findData("aspect"))
    page.crop.aspect.setCurrentIndex(page.crop.aspect.findData("1:1"))
    page.rot.rotate.setCurrentIndex(page.rot.rotate.findData(90))
    assert page.validate() is None
    page.start(); pump(lambda: page._worker is None)
    info = probe(tmp_path / "clip.mkv")
    assert (info.width, info.height) == (240, 240) and 0.8 <= info.duration <= 1.25
    entry = w.settings_page._db.search_history()[0]
    assert entry.options["trim_start"] == 0.5 and entry.options["rotate"] == 90 and entry.options["crop_aspect"] == "1:1"


def test_invalid_edit_values_are_reported_before_starting(app, tmp_path):
    from src.ui.video_page import VideoPage
    page = VideoPage(PresetStore(tmp_path / "p.json"))
    page.trim.start.setText("abc")
    assert "Invalid time" in page.validate()
    page.trim.start.setText("5"); page.trim.end.setText("3")
    assert "after the start" in page.validate()
    page.trim.start.setText(""); page.trim.end.setText("")
    page.crop.mode.setCurrentIndex(page.crop.mode.findData("custom"))
    assert "greater than zero" in page.validate()
    page.crop.spins["w"].setValue(100); page.crop.spins["h"].setValue(50)
    assert page.validate() is None


def test_presets_do_not_touch_or_store_edits(app, tmp_path):
    from src.ui.video_page import VideoPage
    store = PresetStore(tmp_path / "p.json")
    page = VideoPage(store)
    page.trim.start.setText("0:10"); page.rot.rotate.setCurrentIndex(page.rot.rotate.findData(180))
    bar = page.preset_bar
    bar.combo.setCurrentIndex(bar.combo.findText("YouTube 4K"))
    assert page.resolution.currentData() == 2160                       # preset applied...
    assert page.trim.start.text() == "0:10" and page.rot.rotate.currentData() == 180   # ...edits untouched
    saved = store.add("Mine", "video", page._preset_options())
    assert saved.options["trim_start"] is None and saved.options["rotate"] == 0


def test_history_reuse_restores_edits(app, tmp_path, sample_video):
    from src.database.database import HistoryEntry  # noqa: F401
    w = window(tmp_path); page = w.pages["video"]
    page.add_files([str(copy(sample_video, tmp_path))]); mkv_mpeg4(page)
    page.trim.start.setText("1"); page.crop.mode.setCurrentIndex(page.crop.mode.findData("aspect"))
    page.rot.flip_h.setChecked(True)
    page.start(); pump(lambda: page._worker is None)
    page.clear()
    page.trim.start.setText(""); page.crop.mode.setCurrentIndex(0); page.rot.flip_h.setChecked(False)
    w.history_page.refresh(); w.history_page.table.selectRow(0); w.history_page.reuse_btn.click()
    from src.core.timecode import parse_timecode
    assert parse_timecode(page.trim.start.text()) == 1.0
    assert page.crop.mode.currentData() == "aspect" and page.rot.flip_h.isChecked()


def test_audio_trim_via_gui(app, tmp_path, sample_video, ffmpeg_path):
    w = window(tmp_path); page = w.pages["audio"]
    page.add_files([str(copy(sample_video, tmp_path))])
    page.fmt.setCurrentIndex(page.fmt.findData("wav"))
    page.trim.start.setText("0.5"); page.trim.end.setText("1.5")
    page.start(); pump(lambda: page._worker is None)
    assert 0.8 <= probe(tmp_path / "clip.wav").duration <= 1.25


# --------------------------------------------------------------------- tools
def test_tools_section_navigation(app, tmp_path):
    from src.ui.sidebar import NAV_ITEMS
    w = window(tmp_path)
    assert NAV_ITEMS[5] == "Tools" and w.stack.widget(5) is w.tools
    for key in ("frames", "merge", "gif"):
        w.tools.show_tool(key)
        assert w.tools.current_tool() == key and w.tools.buttons[key].isChecked()


def test_gif_page(app, tmp_path, sample_video, ffmpeg_path):
    w = window(tmp_path); page = w.tool_pages["gif"]
    page.add_files([str(copy(sample_video, tmp_path))])
    assert page.table.item(0, 1).text() == "GIF"
    page.width_box.setCurrentIndex(page.width_box.findData(320)); page.fps.setCurrentIndex(page.fps.findData(10))
    page.trim.end.setText("1")
    page.start(); pump(lambda: page._worker is None)
    out = tmp_path / "clip.gif"
    assert out.is_file() and probe(out).duration <= 1.3
    assert page.table.item(0, 4).text() == "Done" and "→" in page.table.item(0, 2).text()


def test_frames_page_and_history(app, tmp_path, sample_video, ffmpeg_path):
    w = window(tmp_path); page = w.tool_pages["frames"]
    page.add_files([str(copy(sample_video, tmp_path))])
    assert page.table.item(0, 1).text() == "PNG frames"
    page.interval.setValue(0.5)
    page.fmt.setCurrentIndex(page.fmt.findData("jpg"))
    assert page.table.item(0, 1).text() == "JPG frames"
    page.start(); pump(lambda: page._worker is None)
    folder = tmp_path / "clip_frames"
    n = len(list(folder.glob("*.jpg")))
    assert folder.is_dir() and 4 <= n <= 5
    assert f"{n} files" in page.table.item(0, 2).text()
    entry = w.settings_page._db.search_history()[0]
    assert entry.kind == "frames" and entry.message == f"{n} frames" and entry.converted_name == "clip_frames"
    # modes show only the relevant controls
    page.mode.setCurrentIndex(page.mode.findData("single"))
    assert not page._form.isRowVisible(page.interval) and page._form.isRowVisible(page.at)
    assert page.validate() is None
    page.at.setText("x"); assert "Invalid time" in page.validate()
    # reuse routes to the Tools page with the right tool
    w.history_page.refresh(); w.history_page.table.selectRow(0); w.history_page.reuse_btn.click()
    assert w.stack.currentIndex() == 5 and w.tools.current_tool() == "frames"
    assert page.mode.currentData() == "interval" and page.interval.value() == 0.5


def test_merge_page(app, tmp_path, sample_video, ffmpeg_path):
    w = window(tmp_path); page = w.tool_pages["merge"]
    a = copy(sample_video, tmp_path, "a.mp4")
    b = tmp_path / "b.mp4"
    subprocess.run([ffmpeg_path, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=160x120:rate=25:duration=1",
                    "-c:v", "mpeg4", str(b)], check=True)
    page.add_files([str(b)]); assert not page.start_btn.isEnabled()      # needs two videos
    page.add_files([str(a), str(tmp_path / "nope.txt")])
    assert page.list.count() == 2 and page.start_btn.isEnabled()
    page.list.setCurrentRow(1); page.up_btn.click()   # move a.mp4 to the top
    assert [p.name for p in page.files()] == ["a.mp4", "b.mp4"]
    page.container.setCurrentIndex(page.container.findData("mkv"))
    page.vcodec.setCurrentIndex(page.vcodec.findData("mpeg4"))
    page.name_edit.setText("Both:clips")
    page.start(); assert page.cancel_btn.isEnabled() and not page.start_btn.isEnabled()
    pump(lambda: page._worker is None)
    out = tmp_path / "Both_clips.mkv"
    info = probe(out)
    assert (info.width, info.height) == (320, 240) and info.has_audio and 2.8 <= info.duration <= 3.3
    assert "Done" in page.summary.text() and "2 videos" in page.summary.text()
    entry = w.settings_page._db.search_history()[0]
    assert entry.kind == "merge" and entry.original_name == "a.mp4 (+1)" and entry.status == "done"
    assert page.open_btn.isEnabled()


def test_merge_failure_is_reported(app, tmp_path, sample_video):
    from src.ui.merge_page import MergePage
    page = MergePage()
    page.add_files([str(copy(sample_video, tmp_path, "a.mp4")), str(copy(sample_video, tmp_path, "b.mp4"))])
    bad = tmp_path / "bad.mp4"; bad.write_text("garbage")
    page.add_files([str(bad)])
    page.container.setCurrentIndex(page.container.findData("mkv"))
    page.vcodec.setCurrentIndex(page.vcodec.findData("mpeg4"))
    page.start(); pump(lambda: page._worker is None)
    assert page.summary.text().startswith("Failed") and "corrupted" in page.summary.text()
    assert not list(tmp_path.glob("*_merged*"))


# ------------------------------------------------------------ images / renaming
def test_image_page_rename_metadata_and_heic(app, tmp_path):
    w = window(tmp_path); page = w.pages["image"]
    ex = Image.Exif(); ex[0x010F] = "Cam"; ex.get_ifd(0x8825)[1] = "N"; ex.get_ifd(0x8825)[2] = (45.0, 28.0, 0.0)
    files = []
    for i in range(3):
        p = tmp_path / f"IMG_{i}.jpg"; Image.new("RGB", (60, 40), (i * 50, 0, 0)).save(p, exif=ex); files.append(str(p))
    page.add_files(files)
    page.fmt.setCurrentIndex(page.fmt.findData("webp"))
    page.metadata.setCurrentIndex(page.metadata.findData("strip_gps"))
    page.rot.rotate.setCurrentIndex(page.rot.rotate.findData(90))
    page.name_pattern.setText("Trip_{n:03}"); page.name_start.setValue(5)
    assert page.name_preview.text() == "→ Trip_005.webp"
    page.start(); pump(lambda: page._worker is None)
    names = sorted(p.name for p in tmp_path.glob("Trip_*.webp"))
    assert names == ["Trip_005.webp", "Trip_006.webp", "Trip_007.webp"]
    with Image.open(tmp_path / "Trip_005.webp") as im:
        assert im.size == (40, 60) and im.getexif().get(0x010F) == "Cam" and not im.getexif().get_ifd(0x8825)


def test_invalid_rename_pattern_is_flagged(app, tmp_path):
    from src.ui.image_page import ImagePage
    page = ImagePage()
    p = tmp_path / "a.png"; Image.new("RGB", (4, 4)).save(p); page.add_files([str(p)])
    page.name_pattern.setText("{oops}")
    assert page.name_preview.objectName() == "Bad" and "tokens" in page.name_preview.text()
    page.name_pattern.setText("ok_{n}")
    assert page.name_preview.objectName() == "Muted"


@pytest.mark.skipif(not heif_available(), reason="pillow-heif not installed")
def test_heic_batch_through_the_gui(app, tmp_path):
    from src.ui.image_page import ImagePage
    page = ImagePage(); src = tmp_path / "IMG_9.heic"
    Image.new("RGB", (64, 48), (0, 90, 200)).save(src)
    assert page.add_files([str(src)]) == 1
    page.fmt.setCurrentIndex(page.fmt.findData("jpg"))
    page.start(); pump(lambda: page._worker is None)
    with Image.open(tmp_path / "IMG_9.jpg") as im:
        assert im.size == (64, 48)


def test_all_work_pages_follow_settings(app, tmp_path):
    w = window(tmp_path)
    w.settings_page._save("output_dir", str(tmp_path))
    assert all(p._output_dir == tmp_path for p in w._work.values())
    w.settings_page._save("default_quality", "small")
    assert w.pages["video"].quality.value() == 40 and w.tool_pages["merge"].quality.value() == 40
