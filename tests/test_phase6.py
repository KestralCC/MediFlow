"""Trim / crop / rotate, GIF, frame extraction, merging, new image features, batch renaming."""
import shutil
import subprocess
import threading
from pathlib import Path

import pytest
from PIL import Image

from src.core import converter as conv
from src.core import edits, ffmpeg as ff
from src.core.errors import ConversionCancelled, ConversionFailed
from src.core.ffprobe import probe
from src.core.imageformats import avif_available, heif_available
from src.core.timecode import format_timecode, parse_timecode
from src.core.tools import FramesOptions, GifOptions
from src.utils.naming import check_pattern, render_name, sanitize_filename

ENC = frozenset({"libx264", "mpeg4", "aac", "libmp3lame", "flac", "pcm_s16le"})


def run(job, ffmpeg_path):
    return conv.execute(job, ffmpeg_path=ffmpeg_path, ffprobe_path=ff.find_executable("ffprobe"),
                        on_progress=lambda p: None, cancel=threading.Event())


def vid(tmp_path, sample_video, **kw):
    return conv.Job("video", sample_video, tmp_path, conv.VideoOptions("mkv", "mpeg4", "aac", **kw))


def corner_clip(path, ffmpeg_path):
    """320x240 black video with a white square in the top-left corner (for orientation tests)."""
    subprocess.run([ffmpeg_path, "-v", "error", "-y", "-f", "lavfi", "-i",
                    "color=black:size=320x240:rate=5:duration=1,drawbox=x=0:y=0:w=60:h=60:color=white:t=fill",
                    "-c:v", "mpeg4", "-q:v", "2", str(path)], check=True)
    return path


def first_frame(video, ffmpeg_path, tmp_path):
    out = tmp_path / f"{video.stem}_frame.png"
    subprocess.run([ffmpeg_path, "-v", "error", "-y", "-i", str(video), "-frames:v", "1", str(out)], check=True)
    return Image.open(out).convert("L")


def bright(img, x, y):
    return img.getpixel((x, y)) > 200


# --------------------------------------------------------------- pure helpers
def test_timecodes():
    assert parse_timecode("90") == 90 and parse_timecode("1:30") == 90 and parse_timecode("1:02:03,5") == 3723.5
    assert parse_timecode("  ") is None
    for bad in ("abc", "1:75", "-5", "1:2:3:4", "1e3"):
        with pytest.raises(ValueError):
            parse_timecode(bad)
    assert format_timecode(90) == "1:30" and format_timecode(3723.5) == "1:02:03.5"


def test_edit_filters_and_validation():
    o = conv.VideoOptions(rotate=90, flip_h=True, crop_mode="aspect", crop_aspect="1:1")
    f = edits.video_edit_filters(o)
    assert f[0].startswith("crop=") and f[1:] == ["transpose=1", "hflip"]
    assert edits.rotation_filters(conv.VideoOptions(rotate=180)) == ["hflip", "vflip"]
    with pytest.raises(ConversionFailed):
        edits.rotation_filters(conv.VideoOptions(rotate=45))
    with pytest.raises(ConversionFailed):
        edits.crop_filter(conv.VideoOptions(crop_mode="custom", crop_w=500, crop_h=100), (320, 240))
    with pytest.raises(ConversionFailed):
        edits.validate_trim(5, 5)
    with pytest.raises(ConversionFailed):
        edits.validate_trim(-1, None)
    assert edits.effective_duration(10, 2, None) == 8 and edits.effective_duration(10, 2, 50) == 8
    assert edits.effective_duration(None, 2, 5) == 3 and edits.effective_duration(None, 2, None) is None


def test_trim_args_use_input_seek_and_duration():
    a = conv.build_video_args(Path("a"), Path("b.mkv"), conv.VideoOptions("mkv", "mpeg4", "aac", trim_start=1.5, trim_end=4), ENC)
    assert a[:3] == ["-ss", "1.500", "-i"] and a[a.index("-t") + 1] == "2.500"


def test_without_edits_resets_only_edit_fields():
    o = conv.VideoOptions(quality=33, trim_start=2, rotate=90, crop_mode="custom", crop_w=10)
    clean = conv.without_edits(o)
    assert clean.quality == 33 and clean.trim_start is None and clean.rotate == 0 and clean.crop_mode == "none"


def test_batch_naming(tmp_path):
    f = tmp_path / "IMG_0042.heic"; f.write_text("x")
    assert render_name("Trip_{n:03}", f, 7) == "Trip_007"
    assert render_name("{name}-{n}", f, 12) == "IMG_0042-12"
    assert render_name("{ext}_{date}", f, 1).startswith("heic_20")
    assert render_name("", f, 1) == "IMG_0042" and render_name("{bad}", f, 1) == "IMG_0042"
    assert render_name("a/b:c", f, 1) == "a_b_c"
    assert check_pattern("{n:03}_{name}") is None and check_pattern("{name:3}") and check_pattern("{oops}")
    assert sanitize_filename("CON") == "_CON" and sanitize_filename("name. ") == "name"


# ----------------------------------------------------------- video edits (FFmpeg)
@pytest.mark.parametrize("start,end,lo,hi", [(0.5, 1.5, 0.8, 1.25), (1.0, None, 0.8, 1.25), (None, 0.8, 0.6, 1.0)])
def test_video_trim(tmp_path, sample_video, ffmpeg_path, start, end, lo, hi):
    out = run(vid(tmp_path, sample_video, trim_start=start, trim_end=end), ffmpeg_path)
    assert lo <= probe(out).duration <= hi


@pytest.mark.parametrize("kw,size", [
    (dict(crop_mode="aspect", crop_aspect="1:1"), (240, 240)),
    (dict(crop_mode="aspect", crop_aspect="9:16"), (134, 240)),
    (dict(crop_mode="custom", crop_x=20, crop_y=10, crop_w=100, crop_h=60), (100, 60)),
    (dict(rotate=90), (240, 320)), (dict(rotate=270), (240, 320)), (dict(rotate=180), (320, 240)),
    (dict(crop_mode="aspect", crop_aspect="1:1", rotate=90, height=120), (120, 120))])
def test_video_crop_rotate_sizes(tmp_path, sample_video, ffmpeg_path, kw, size):
    info = probe(run(vid(tmp_path, sample_video, **kw), ffmpeg_path))
    assert (info.width, info.height) == size


@pytest.mark.parametrize("kw,white_at", [
    ({}, (5, 5)), (dict(rotate=90), (234, 5)), (dict(rotate=270), (5, 314)),
    (dict(rotate=180), (314, 234)), (dict(flip_h=True), (314, 5)), (dict(flip_v=True), (5, 234))])
def test_rotation_direction_is_correct(tmp_path, ffmpeg_path, kw, white_at):
    src = corner_clip(tmp_path / "corner.mp4", ffmpeg_path)
    out = run(conv.Job("video", src, tmp_path / "o", conv.VideoOptions("mkv", "mpeg4", "aac", **kw)), ffmpeg_path)
    img = first_frame(out, ffmpeg_path, tmp_path)
    assert bright(img, *white_at), f"white square not at {white_at}"
    assert not bright(img, img.width // 2, img.height // 2)


def test_trim_and_crop_errors_are_friendly(tmp_path, sample_video, ffmpeg_path):
    for kw, text in [(dict(trim_start=50), "after the end"), (dict(trim_start=1, trim_end=1), "must be after"),
                     (dict(crop_mode="custom", crop_w=900, crop_h=100), "outside the video frame"),
                     (dict(crop_mode="custom", crop_w=0, crop_h=0), "greater than zero")]:
        with pytest.raises(ConversionFailed) as e:
            run(vid(tmp_path, sample_video, **kw), ffmpeg_path)
        assert text in str(e.value)
    assert not list(tmp_path.glob("*.partial*"))


def test_phone_video_rotation_is_reported_as_displayed(tmp_path, sample_video, ffmpeg_path):
    rot = tmp_path / "rot.mp4"
    r = subprocess.run([ffmpeg_path, "-v", "error", "-y", "-display_rotation", "90", "-i", str(sample_video),
                        "-c", "copy", str(rot)], capture_output=True)
    if r.returncode:
        pytest.skip("this FFmpeg cannot write a display rotation")
    info = probe(rot)
    assert (info.width, info.height) == (240, 320)
    # a custom crop is validated against the *displayed* size
    ok = run(vid(tmp_path / "o", rot, crop_mode="custom", crop_w=200, crop_h=300), ffmpeg_path)
    assert (probe(ok).width, probe(ok).height) == (200, 300)
    with pytest.raises(ConversionFailed) as e:
        run(vid(tmp_path / "o2", rot, crop_mode="custom", crop_w=300, crop_h=100), ffmpeg_path)
    assert "outside the video frame (240×320)" in str(e.value)


def test_audio_trim(tmp_path, sample_video, ffmpeg_path):
    o = conv.AudioOptions("wav", "pcm", trim_start=0.5, trim_end=1.5)
    out = run(conv.Job("audio", sample_video, tmp_path, o), ffmpeg_path)
    assert 0.8 <= probe(out).duration <= 1.25


# ------------------------------------------------------------------------- GIF
def test_gif(tmp_path, sample_video, ffmpeg_path):
    out = run(conv.Job("gif", sample_video, tmp_path, GifOptions(width=160, fps=10)), ffmpeg_path)
    info = probe(out)
    assert out.suffix == ".gif" and info.video_codec == "gif" and (info.width, info.height) == (160, 120)
    assert 1.5 <= info.duration <= 2.5 and not info.has_audio
    with Image.open(out) as im:
        assert im.n_frames >= 15
    short = run(conv.Job("gif", sample_video, tmp_path, GifOptions(width=None, fps=10, trim_start=0.5, trim_end=1.0, colors=64, dither="small", loop=False)), ffmpeg_path)
    assert probe(short).duration <= 0.8 and probe(short).width == 320


def test_gif_validation(tmp_path, sample_video, ffmpeg_path):
    for kw in (dict(fps=0), dict(colors=1), dict(width=4), dict(dither="x")):
        with pytest.raises(ConversionFailed):
            run(conv.Job("gif", sample_video, tmp_path, GifOptions(**kw)), ffmpeg_path)


# --------------------------------------------------------------------- frames
def frames_job(tmp_path, src, **kw):
    return conv.Job("frames", src, tmp_path, FramesOptions(**kw))


def test_frames_interval_single_all_and_limit(tmp_path, sample_video, ffmpeg_path):
    d = run(frames_job(tmp_path, sample_video, interval=0.5), ffmpeg_path)
    assert d.is_dir() and d.name == "sample_frames" and 4 <= len(list(d.glob("*.png"))) <= 5
    assert sorted(p.name for p in d.iterdir())[0] == "sample_00001.png"
    one = run(frames_job(tmp_path, sample_video, mode="single", at=1.0, fmt="jpg"), ffmpeg_path)
    assert one.name == "sample_frames (1)" and len(list(one.glob("*.jpg"))) == 1
    with Image.open(next(one.glob("*.jpg"))) as im:
        assert im.size == (320, 240)
    every = run(frames_job(tmp_path, sample_video, mode="all", fmt="webp"), ffmpeg_path)
    assert 48 <= len(list(every.glob("*.webp"))) <= 52
    capped = run(frames_job(tmp_path, sample_video, mode="all", max_frames=3), ffmpeg_path)
    assert len(list(capped.glob("*.png"))) == 3
    ranged = run(frames_job(tmp_path, sample_video, interval=0.25, trim_start=1.0, trim_end=1.5), ffmpeg_path)
    assert 2 <= len(list(ranged.glob("*.png"))) <= 3


def test_frames_failures_leave_nothing_behind(tmp_path, sample_video, ffmpeg_path):
    with pytest.raises(ConversionFailed):
        run(frames_job(tmp_path, sample_video, mode="single", at=99), ffmpeg_path)
    with pytest.raises(ConversionFailed):
        run(frames_job(tmp_path, sample_video, interval=0), ffmpeg_path)
    assert not [p for p in tmp_path.iterdir() if p.name.endswith("_frames")]


def test_job_note_reports_frame_count(tmp_path, sample_video, ffmpeg_path):
    job = frames_job(tmp_path, sample_video, interval=1.0)
    run(job, ffmpeg_path)
    assert job.result_note.endswith("frames") and int(job.result_note.split()[0]) >= 2


# ------------------------------------------------------------------------ merge
def make_clip(path, ffmpeg_path, size, seconds, audio=True, freq=440):
    cmd = [ffmpeg_path, "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=size={size}:rate=25:duration={seconds}"]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency={freq}:duration={seconds}", "-c:a", "aac"]
    subprocess.run([*cmd, "-c:v", "mpeg4", "-shortest", str(path)], check=True)
    return path


def merge_job(tmp_path, sources, **kw):
    o = conv.VideoOptions("mp4", "mpeg4", "aac", **kw)
    return conv.Job("merge", sources[0], tmp_path / "out", o, sources=list(sources))


def test_merge_mixed_sizes_and_missing_audio(tmp_path, sample_video, ffmpeg_path):
    b = make_clip(tmp_path / "b.mp4", ffmpeg_path, "640x360", 1, audio=False)
    c = make_clip(tmp_path / "c.mp4", ffmpeg_path, "160x120", 1, freq=880)
    job = merge_job(tmp_path, [sample_video, b, c])
    out = run(job, ffmpeg_path)
    info = probe(out)
    assert out.name == "sample_merged.mp4" and (info.width, info.height) == (320, 240)
    assert info.has_audio and 3.6 <= info.duration <= 4.4 and job.result_note == "3 videos"


def test_merge_all_silent_and_options(tmp_path, ffmpeg_path):
    a = make_clip(tmp_path / "a.mp4", ffmpeg_path, "320x240", 1, audio=False)
    b = make_clip(tmp_path / "b.mp4", ffmpeg_path, "320x240", 1, audio=False)
    out = run(merge_job(tmp_path, [a, b], height=120, fps=10), ffmpeg_path)
    info = probe(out)
    assert not info.has_audio and info.height == 120 and abs(info.fps - 10) < 0.5


def test_merge_errors(tmp_path, sample_video, ffmpeg_path):
    with pytest.raises(ConversionFailed):
        run(merge_job(tmp_path, [sample_video]), ffmpeg_path)
    audio_only = tmp_path / "a.wav"
    subprocess.run([ffmpeg_path, "-v", "error", "-y", "-f", "lavfi", "-i", "sine=duration=1", str(audio_only)], check=True)
    with pytest.raises(ConversionFailed) as e:
        run(merge_job(tmp_path, [sample_video, audio_only]), ffmpeg_path)
    assert "no video stream" in str(e.value)


def test_merge_cancel_cleans_up(tmp_path, ffmpeg_path):
    a = make_clip(tmp_path / "a.mp4", ffmpeg_path, "1280x720", 8, audio=False)
    b = make_clip(tmp_path / "b.mp4", ffmpeg_path, "1280x720", 8, audio=False)
    cancel = threading.Event(); threading.Timer(0.4, cancel.set).start()
    with pytest.raises(ConversionCancelled):
        conv.execute(merge_job(tmp_path, [a, b]), ffmpeg_path=ffmpeg_path, ffprobe_path=ff.find_executable("ffprobe"),
                     on_progress=lambda p: None, cancel=cancel)
    assert not list((tmp_path / "out").glob("*"))


# ----------------------------------------------------------------------- images
def corner_image(path, size=(100, 60)):
    im = Image.new("RGB", size, (0, 0, 0)); im.paste((255, 255, 255), (0, 0, 10, 10)); im.save(path); return path


def img_job(tmp_path, src, **kw):
    return conv.Job("image", src, tmp_path / "o", conv.ImageOptions(**kw))


@pytest.mark.parametrize("kw,size,white", [
    ({}, (100, 60), (2, 2)), (dict(rotate=90), (60, 100), (57, 2)), (dict(rotate=270), (60, 100), (2, 97)),
    (dict(rotate=180), (100, 60), (97, 57)), (dict(flip_h=True), (100, 60), (97, 2)), (dict(flip_v=True), (100, 60), (2, 57))])
def test_image_rotate_flip(tmp_path, kw, size, white):
    out = run(img_job(tmp_path, corner_image(tmp_path / "a.png"), fmt="png", **kw), None)
    with Image.open(out) as im:
        assert im.size == size and im.convert("L").getpixel(white) > 200


def test_image_crop(tmp_path):
    src = corner_image(tmp_path / "a.png", (200, 100))
    for kw, size in [(dict(crop_mode="aspect", crop_aspect="1:1"), (100, 100)),
                     (dict(crop_mode="aspect", crop_aspect="9:16"), (56, 100)),
                     (dict(crop_mode="custom", crop_x=10, crop_y=20, crop_w=50, crop_h=40), (50, 40))]:
        with Image.open(run(img_job(tmp_path, src, fmt="png", **kw), None)) as im:
            assert im.size == size
    with pytest.raises(ConversionFailed) as e:
        run(img_job(tmp_path, src, fmt="png", crop_mode="custom", crop_w=500, crop_h=10), None)
    assert "outside the image" in str(e.value)


def exif_image(path, fmt="JPEG"):
    ex = Image.Exif(); ex[0x010F] = "TestMaker"; ex[0x0112] = 1
    gps = ex.get_ifd(0x8825); gps[1] = "N"; gps[2] = (45.0, 28.0, 0.0); gps[3] = "E"; gps[4] = (9.0, 11.0, 0.0)
    Image.new("RGB", (80, 40), (9, 9, 9)).save(path, format=fmt, exif=ex)
    return path


@pytest.mark.parametrize("fmt", ["jpg", "webp", "png", "avif"])
def test_metadata_keep_gps_all(tmp_path, fmt):
    if fmt == "avif" and not avif_available():
        pytest.skip("no AVIF")
    src = exif_image(tmp_path / "a.jpg")
    def tags(mode):
        out = run(img_job(tmp_path, src, fmt=fmt, metadata=mode), None)
        with Image.open(out) as im:
            ex = im.getexif()
            return dict(ex), dict(ex.get_ifd(0x8825))
    keep, keep_gps = tags("keep")
    assert keep.get(0x010F) == "TestMaker" and keep_gps.get(1) == "N"
    only_gps, gps_gone = tags("strip_gps")
    assert only_gps.get(0x010F) == "TestMaker" and not gps_gone and 0x8825 not in only_gps
    none, none_gps = tags("strip_all")
    assert 0x010F not in none and not none_gps and 0x8825 not in none


def test_strip_all_also_removes_jpeg_comment_and_orientation_is_applied(tmp_path):
    src = tmp_path / "c.jpg"
    ex = Image.Exif(); ex[0x0112] = 6                      # "rotate 90° when displaying"
    Image.new("RGB", (100, 40)).save(src, exif=ex, comment=b"secret note")
    with Image.open(run(img_job(tmp_path, src, fmt="jpg", metadata="strip_all"), None)) as im:
        assert im.size == (40, 100) and "comment" not in im.info and not dict(im.getexif())
    with Image.open(run(img_job(tmp_path, src, fmt="jpg", metadata="keep"), None)) as im:
        assert im.size == (40, 100) and im.getexif().get(0x0112) in (None, 1)   # no double rotation later


@pytest.mark.skipif(not heif_available(), reason="pillow-heif not installed")
def test_heic_is_read_and_converted(tmp_path):
    src = tmp_path / "IMG_1.heic"
    Image.new("RGB", (64, 48), (10, 120, 200)).save(src)
    for fmt in ("jpg", "png", "webp"):
        with Image.open(run(img_job(tmp_path, src, fmt=fmt), None)) as im:
            assert im.size == (64, 48)
    from src.core.ffprobe import probe_any
    assert probe_any(src).width == 64


@pytest.mark.skipif(not avif_available(), reason="no AVIF support")
def test_avif_write_and_read_back(tmp_path):
    src = corner_image(tmp_path / "a.png", (64, 48))
    avif = run(img_job(tmp_path, src, fmt="avif", quality=70), None)
    with Image.open(avif) as im:
        assert im.size == (64, 48)
    back = run(img_job(tmp_path, avif, fmt="png"), None)
    assert Image.open(back).size == (64, 48)


def test_heic_without_plugin_gives_clear_message(tmp_path, monkeypatch):
    import src.core.imaging as imaging
    monkeypatch.setattr(imaging, "heif_available", lambda: False)
    fake = tmp_path / "x.heic"; fake.write_bytes(b"not really")
    with pytest.raises(ConversionFailed) as e:
        run(img_job(tmp_path, fake, fmt="jpg"), None)
    assert "pillow-heif" in str(e.value)


def test_stem_override_for_batch_renaming(tmp_path, sample_video, ffmpeg_path):
    job = vid(tmp_path, sample_video)
    job.stem = "Holiday_001"
    assert run(job, ffmpeg_path).name == "Holiday_001.mkv"
    job2 = vid(tmp_path, sample_video); job2.stem = "Holiday_001"
    assert run(job2, ffmpeg_path).name == "Holiday_001 (1).mkv"      # never overwrites
