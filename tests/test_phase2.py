import os
import shutil
import threading
import time
from pathlib import Path

import pytest
from PIL import Image
from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication

from src.core import converter as conv
from src.core import ffmpeg as ff
from src.core.errors import ConversionCancelled, ConversionFailed, InvalidMedia
from src.core.ffprobe import probe
from src.core.presets import PresetStore
from src.utils.file_utils import unique_path

ENC = frozenset({"libx264", "libx265", "libvpx-vp9", "libsvtav1", "mpeg4", "aac", "libmp3lame",
                 "libopus", "flac", "pcm_s16le", "libvorbis"})


def run(job, ffmpeg_path, progress=None, cancel=None):
    return conv.execute(job, ffmpeg_path=ffmpeg_path, ffprobe_path=ff.find_executable("ffprobe"),
                        on_progress=progress or (lambda p: None), cancel=cancel or threading.Event())


# ---------------------------------------------------------------- pure builders
def test_video_args_are_a_list_with_crf():
    args = conv.build_video_args(Path("in.mkv"), Path("out.mp4"), conv.VideoOptions(), ENC)
    assert isinstance(args, list)
    assert args[args.index("-c:v") + 1] == "libx264" and "-crf" in args
    assert "+faststart" in args and args[-1] == "out.mp4"


def test_video_bitrate_overrides_quality_and_vp9_b0():
    o = conv.VideoOptions(container="webm", vcodec="vp9", acodec="opus", video_bitrate_k=1500)
    args = conv.build_video_args(Path("a"), Path("b.webm"), o, ENC)
    assert "-crf" not in args and args[args.index("-b:v") + 1] == "1500k"
    o.video_bitrate_k = None
    args = conv.build_video_args(Path("a"), Path("b.webm"), o, ENC)
    assert "-crf" in args and args[args.index("-b:v") + 1] == "0"


def test_incompatible_and_missing_codecs_rejected():
    with pytest.raises(ConversionFailed):
        conv.build_video_args(Path("a"), Path("b"), conv.VideoOptions(container="webm", vcodec="h264", acodec="opus"), ENC)
    with pytest.raises(ConversionFailed):
        conv.build_video_args(Path("a"), Path("b"), conv.VideoOptions(vcodec="h265"), frozenset({"aac"}))


def test_audio_args_lossless_ignores_bitrate_and_opus_rate():
    a = conv.build_audio_args(Path("a"), Path("b.flac"), conv.AudioOptions("flac", "flac", bitrate_k=192), ENC)
    assert "-b:a" not in a
    a = conv.build_audio_args(Path("a"), Path("b.opus"), conv.AudioOptions("opus", "opus", sample_rate=44100), ENC)
    assert a[a.index("-ar") + 1] == "48000"


def test_unique_path_never_overwrites(tmp_path):
    f = tmp_path / "a.mp4"; f.write_text("x")
    assert unique_path(f).name == "a (1).mp4"


def test_encoder_detection(ffmpeg_path):
    assert "aac" in ff.available_encoders(ffmpeg_path)


# ------------------------------------------------------------------ real FFmpeg
def test_probe(sample_video):
    info = probe(sample_video)
    assert (info.width, info.height) == (320, 240)
    assert info.video_codec == "mpeg4" and info.audio_codec == "aac"
    assert 1.5 < info.duration < 2.5 and info.has_video and info.has_audio


def test_probe_invalid_file(tmp_path, ffmpeg_path):
    bad = tmp_path / "bad.mp4"; bad.write_text("not media")
    with pytest.raises(InvalidMedia):
        probe(bad)


@pytest.mark.parametrize("container,vcodec,acodec", [
    ("mkv", "mpeg4", "aac"), ("mp4", "h264", "aac"), ("webm", "vp9", "opus"),
    ("avi", "mpeg4", "mp3"), ("mov", "h264", "aac"), ("wmv", "wmv2", "wmav2"), ("mpeg", "mpeg2", "mp2")])
def test_video_conversions(tmp_path, sample_video, ffmpeg_path, container, vcodec, acodec):
    job = conv.Job("video", sample_video, tmp_path, conv.VideoOptions(container, vcodec, acodec, height=120, quality=30))
    progress = []
    out = run(job, ffmpeg_path, progress.append)
    info = probe(out)
    assert out.suffix == f".{container}" and info.height == 120 and info.has_audio
    assert progress[-1] == 100 and progress == sorted(progress)
    assert not list(tmp_path.glob("*.partial*"))


@pytest.mark.parametrize("fmt,codec", [("mp3", "mp3"), ("wav", "pcm"), ("flac", "flac"), ("aac", "aac"),
                                       ("ogg", "vorbis"), ("ogg", "opus"), ("m4a", "aac"),
                                       ("opus", "opus"), ("wma", "wmav2")])
def test_audio_conversions_from_video(tmp_path, sample_video, ffmpeg_path, fmt, codec):
    o = conv.AudioOptions(fmt, codec, bitrate_k=128, sample_rate=44100, channels=1)
    out = run(conv.Job("audio", sample_video, tmp_path, o), ffmpeg_path)
    info = probe(out)
    assert out.suffix == f".{fmt}" and info.has_audio and not info.has_video and info.channels == 1


def test_original_protected_and_no_overwrite(tmp_path, sample_video, ffmpeg_path):
    src = tmp_path / "clip.mp4"; shutil.copy(sample_video, src)
    before = src.read_bytes()
    o = conv.VideoOptions("mp4", "mpeg4", "aac")
    first = run(conv.Job("video", src, None, o), ffmpeg_path)
    second = run(conv.Job("video", src, None, o), ffmpeg_path)
    assert first.name == "clip (1).mp4" and second.name == "clip (2).mp4"
    assert src.read_bytes() == before


def test_cancellation_removes_partial(tmp_path, ffmpeg_path):
    import subprocess
    big = tmp_path / "big.mp4"
    subprocess.run([ffmpeg_path, "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=1920x1080:rate=30:duration=30",
                    "-c:v", "mpeg4", "-q:v", "3", str(big)], check=True)
    cancel = threading.Event()
    threading.Timer(0.5, cancel.set).start()
    t0 = time.time()
    with pytest.raises(ConversionCancelled):
        run(conv.Job("video", big, tmp_path / "out", conv.VideoOptions("mkv", "h264", "aac", quality=95)), ffmpeg_path, cancel=cancel)
    assert time.time() - t0 < 10
    assert not list((tmp_path / "out").glob("*"))


def test_invalid_input_and_stream_errors(tmp_path, sample_video, ffmpeg_path):
    bad = tmp_path / "bad.mp4"; bad.write_text("garbage")
    with pytest.raises(InvalidMedia) as e:
        run(conv.Job("video", bad, tmp_path, conv.VideoOptions()), ffmpeg_path)
    assert "corrupted" in str(e.value)
    with pytest.raises(ConversionFailed):
        run(conv.Job("video", tmp_path / "missing.mp4", tmp_path, conv.VideoOptions()), ffmpeg_path)


def test_invalid_output_dir(tmp_path, sample_video, ffmpeg_path):
    blocker = tmp_path / "file.txt"; blocker.write_text("x")
    with pytest.raises(ConversionFailed):
        run(conv.Job("video", sample_video, blocker / "sub", conv.VideoOptions("mkv", "mpeg4", "aac")), ffmpeg_path)


# ------------------------------------------------------------------- images
def _img(path, mode="RGBA", size=(100, 50)):
    import random
    im = Image.new(mode, size)
    im.putdata([tuple(random.randrange(256) for _ in mode) if len(mode) > 1 else random.randrange(256)
                for _ in range(size[0] * size[1])])
    im.save(path); return path


@pytest.mark.parametrize("fmt", ["png", "jpg", "webp", "bmp", "tiff"])
def test_image_formats(tmp_path, fmt):
    src = _img(tmp_path / "a.png")
    out = run(conv.Job("image", src, tmp_path / "o", conv.ImageOptions(fmt=fmt, optimize=True)), None)
    with Image.open(out) as im:
        assert im.size == (100, 50)
        assert im.format == conv.PIL_FORMAT[fmt]


def test_image_resize_and_quality(tmp_path):
    src = _img(tmp_path / "a.png", "RGB", (200, 100))
    fit = run(conv.Job("image", src, tmp_path / "o", conv.ImageOptions("jpg", resize="fit", max_w=40, max_h=40)), None)
    assert Image.open(fit).size == (40, 20)  # aspect ratio kept
    pct = run(conv.Job("image", src, tmp_path / "o", conv.ImageOptions("png", resize="percent", percent=50)), None)
    assert Image.open(pct).size == (100, 50)
    lo = run(conv.Job("image", src, tmp_path / "o", conv.ImageOptions("jpg", quality=10)), None)
    hi = run(conv.Job("image", src, tmp_path / "o", conv.ImageOptions("jpg", quality=95)), None)
    assert lo.stat().st_size < hi.stat().st_size


def test_corrupt_image(tmp_path):
    bad = tmp_path / "bad.png"; bad.write_bytes(b"nope")
    with pytest.raises(ConversionFailed):
        run(conv.Job("image", bad, tmp_path, conv.ImageOptions("jpg")), None)


# ----------------------------------------------------------------------- GUI
@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def wait_idle(page, timeout=60):
    end = time.time() + timeout
    while page._worker is not None and time.time() < end:
        QCoreApplication.processEvents(); time.sleep(0.02)
    QCoreApplication.processEvents()
    assert page._worker is None


def test_gui_video_end_to_end(app, tmp_path, sample_video):
    from src.ui.video_page import VideoPage
    page = VideoPage(PresetStore(tmp_path / "p.json"))
    src = tmp_path / "a.mp4"; shutil.copy(sample_video, src)
    txt = tmp_path / "x.txt"; txt.write_text("x")
    assert page.add_files([str(src), str(txt)]) == 1
    page.container.setCurrentIndex(page.container.findData("mkv"))
    page.vcodec.setCurrentIndex(page.vcodec.findData("mpeg4"))
    assert page.table.cellWidget(0, 1).currentData() == "mkv"
    page.start()
    assert page.cancel_btn.isEnabled() and not page.start_btn.isEnabled()
    wait_idle(page)
    assert page.table.item(0, 4).text() == "Done" and "→" in page.table.item(0, 2).text()
    assert (tmp_path / "a.mkv").is_file() and page.open_btn.isEnabled()


def test_gui_failure_is_reported(app, tmp_path, ffmpeg_path):
    from src.ui.video_page import VideoPage
    page = VideoPage(PresetStore(tmp_path / "p.json"))
    bad = tmp_path / "bad.mp4"; bad.write_text("garbage")
    page.add_files([str(bad)]); page.start(); wait_idle(page)
    assert page.table.item(0, 4).text() == "Failed" and "corrupted" in page.summary.text()


def test_gui_image_batch(app, tmp_path):
    from src.ui.image_page import ImagePage
    page = ImagePage()
    files = [str(_img(tmp_path / f"{i}.png")) for i in range(3)]
    page.add_files(files)
    page.fmt.setCurrentIndex(page.fmt.findData("webp")); page.start(); wait_idle(page)
    assert len(list(tmp_path.glob("*.webp"))) == 3 and page.overall.value() == 100


def test_home_routes_files(app, tmp_path, sample_video):
    from src.ui.main_window import MainWindow
    from src.utils.settings import Settings
    w = MainWindow(Settings(tmp_path / "s.json"))
    img = _img(tmp_path / "p.png")
    w.home.add_files([str(sample_video), str(img)])
    w.home._send("image")
    assert w.stack.currentIndex() == 3 and len(w.pages["image"]._files) == 1
    assert len(w.home._paths) == 1
