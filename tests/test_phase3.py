import shutil
import time
from pathlib import Path

import pytest
from PIL import Image
from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication

from src.core import compressor
from src.core import converter as conv
from src.core import ffmpeg as ff
from src.core.errors import ConversionFailed
from src.core.presets import BUILTIN_PRESETS, PresetStore, options_from_dict
from src.core.ffprobe import probe

ENC = frozenset({"libx264", "libvpx-vp9", "mpeg4", "aac", "libmp3lame", "libopus", "flac",
                 "pcm_s16le", "libvorbis", "wmv2", "wmav2", "mpeg2video", "mp2", "ac3"})


# ------------------------------------------------------------------ presets
def test_builtin_presets_match_spec():
    names = [p.name for p in BUILTIN_PRESETS]
    assert names == ["YouTube 1080p", "YouTube 4K", "High Quality", "Balanced",
                     "Small File Size", "Social Media", "Audio High Quality"]
    assert options_from_dict("video", BUILTIN_PRESETS[1].options).height == 2160


def test_custom_presets_roundtrip_and_rules(tmp_path):
    path = tmp_path / "p.json"
    s = PresetStore(path)
    s.add("My clip", "video", conv.VideoOptions(quality=42, height=480))
    s.add("my CLIP", "video", conv.VideoOptions(quality=50))  # replaces, case-insensitive
    again = PresetStore(path)
    assert [p.name for p in again.custom("video")] == ["my CLIP"]
    assert options_from_dict("video", again.custom("video")[0].options).quality == 50
    with pytest.raises(ValueError):
        s.add("balanced", "video", conv.VideoOptions())
    with pytest.raises(ValueError):
        s.add("  ", "video", conv.VideoOptions())
    assert s.delete("my CLIP", "video") and not PresetStore(path).custom("video")


def test_corrupt_preset_file_ignored(tmp_path):
    p = tmp_path / "p.json"; p.write_text("[{bad")
    assert PresetStore(p).custom("video") == []


# -------------------------------------------------------- adapters / compressor
def test_adapt_options_swaps_incompatible_codecs():
    o = conv.adapt_video_options(conv.VideoOptions("mp4", "h264", "aac"), "webm", ENC)
    assert (o.container, o.vcodec, o.acodec) == ("webm", "vp9", "opus")
    o = conv.adapt_video_options(conv.VideoOptions("mp4", "h264", "aac"), "mkv", ENC)
    assert (o.vcodec, o.acodec) == ("h264", "aac")
    a = conv.adapt_audio_options(conv.AudioOptions("ogg", "opus"), "mp3", ENC)
    assert a.codec == "mp3"


def test_compression_plans():
    v = compressor.plan(Path("a.mkv"), "small", 0, ENC)
    assert v.kind == "video" and v.options.container == "mkv" and v.options.height == 720
    assert compressor.plan(Path("a.mov"), "max", 0, ENC).options.height is None
    assert compressor.plan(Path("a.wav"), "max", 0, ENC).ext == "flac"
    assert compressor.plan(Path("a.wav"), "balanced", 0, ENC).ext == "m4a"
    assert compressor.plan(Path("a.mp3"), "small", 0, ENC).options.bitrate_k == 96
    assert compressor.plan(Path("a.bmp"), "high", 0, ENC).ext == "png"
    assert compressor.plan(Path("a.JPG"), "high", 0, ENC).options.fmt == "jpg"
    with pytest.raises(ConversionFailed):
        compressor.plan(Path("a.mp4"), "small", 0, frozenset())


def test_estimates_are_only_given_when_meaningful():
    p = compressor.plan(Path("a.mp4"), "small", 0, ENC)
    assert compressor.estimate_size(1000, Path("a.mp4"), p) < 1000
    assert compressor.estimate_size(1000, Path("a.mp3"), compressor.plan(Path("a.mp3"), "small", 0, ENC)) is None
    assert compressor.estimate_size(1000, Path("a.png"), compressor.plan(Path("a.png"), "small", 0, ENC)) is None


def test_suffix_in_output_name(tmp_path, sample_video, ffmpeg_path):
    import threading
    job = conv.Job("video", sample_video, tmp_path, conv.VideoOptions("mkv", "mpeg4", "aac"), suffix="_compressed")
    out = conv.execute(job, ffmpeg_path=ffmpeg_path, ffprobe_path=ff.find_executable("ffprobe"),
                       on_progress=lambda p: None, cancel=threading.Event())
    assert out.name == "sample_compressed.mkv"


# ----------------------------------------------------------------------- GUI
@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def wait_idle(page, timeout=90):
    end = time.time() + timeout
    while page._worker is not None and time.time() < end:
        QCoreApplication.processEvents(); time.sleep(0.02)
    QCoreApplication.processEvents()
    assert page._worker is None


def noisy_png(path, size=(300, 200)):
    import random
    im = Image.new("RGB", size)
    im.putdata([(random.randrange(256),) * 3 for _ in range(size[0] * size[1])])
    im.save(path)
    return path


def test_queue_per_file_formats(app, tmp_path, sample_video, ffmpeg_path):
    from src.ui.video_page import VideoPage
    page = VideoPage(PresetStore(tmp_path / "p.json"))
    for n in ("a", "b"):
        shutil.copy(sample_video, tmp_path / f"{n}.mp4")
    page.add_files([str(tmp_path / "a.mp4"), str(tmp_path / "b.mp4")])
    page.vcodec.setCurrentIndex(page.vcodec.findData("mpeg4"))
    page.container.setCurrentIndex(page.container.findData("mkv"))
    row1 = page.table.cellWidget(1, 1)
    row1.setCurrentIndex(row1.findData("avi"))          # override only the second file
    assert page.table.cellWidget(0, 1).currentData() == "mkv"
    page.start(); wait_idle(page)
    assert (tmp_path / "a.mkv").is_file() and (tmp_path / "b.avi").is_file()
    assert probe(tmp_path / "b.avi").video_codec == "mpeg4"
    assert page.overall.value() == 100


def test_preset_applies_and_saves(app, tmp_path, ffmpeg_path):
    from src.ui.video_page import VideoPage
    store = PresetStore(tmp_path / "p.json")
    page = VideoPage(store)
    bar = page.preset_bar
    bar.combo.setCurrentIndex(bar.combo.findText("YouTube 4K"))
    assert page.resolution.currentData() == 2160 and page.quality.value() == 85
    bar.combo.setCurrentIndex(bar.combo.findText("Small File Size"))
    assert page.resolution.currentData() == 720 and page.abitrate.currentData() == 96
    store.add("Mine", "video", page.make_options())
    bar.reload(select="Mine")
    assert bar.delete_btn.isEnabled()
    from src.ui.audio_page import AudioPage
    ap = AudioPage(store)
    ap.preset_bar.combo.setCurrentIndex(ap.preset_bar.combo.findText("Audio High Quality"))
    assert ap.fmt.currentData() == "flac" and not ap.bitrate.isEnabled()


def test_compression_page_end_to_end(app, tmp_path, sample_video, ffmpeg_path):
    from src.ui.compression_page import CompressionPage
    page = CompressionPage()
    img = noisy_png(tmp_path / "pic.png")
    vid = tmp_path / "clip.mp4"; shutil.copy(sample_video, vid)
    assert page.add_files([str(img), str(vid)]) == 2
    assert "est." in page.table.item(1, 2).text()          # video gets an estimate
    assert "est." not in page.table.item(0, 2).text()      # png does not
    page.preset.setCurrentIndex(page.preset.findData("small"))
    page.start(); wait_idle(page)
    assert (tmp_path / "pic_compressed.png").is_file() and (tmp_path / "clip_compressed.mp4").is_file()
    assert img.is_file() and vid.is_file()                  # originals untouched
    for row in (0, 1):
        assert page.table.item(row, 4).text() in ("Done", "Larger")
        assert "→" in page.table.item(row, 2).text() and "%" in page.table.item(row, 2).text()


def test_compression_flags_larger_output(app, tmp_path):
    from src.ui.compression_page import CompressionPage
    page = CompressionPage()
    src = tmp_path / "tiny.png"; Image.new("RGB", (4, 4)).save(src)
    big = tmp_path / "out.png"; big.write_bytes(b"x" * (src.stat().st_size + 500))
    small = tmp_path / "out2.png"; small.write_bytes(b"x")
    page.add_files([str(src)])
    assert page.done_status(0, big) == "Larger" and page.done_status(0, small) == "Done"
    assert "+" in page.size_text_done(0, big)


def test_home_sends_to_compression(app, tmp_path, sample_video):
    from src.ui.main_window import MainWindow
    from src.utils.settings import Settings
    w = MainWindow(Settings(tmp_path / "s.json"), PresetStore(tmp_path / "p.json"))
    w.home.add_files([str(sample_video), str(noisy_png(tmp_path / "x.png"))])
    w.home._send("compress")
    assert w.stack.currentIndex() == 4 and len(w.pages["compress"]._files) == 2 and not w.home._paths
