"""Conversion logic: option models, FFmpeg argument builders, Pillow image conversion.

Everything here is UI-independent and works with argument *lists*.
"""
from __future__ import annotations

import logging
import os
import shutil
import threading
from dataclasses import dataclass, field, fields, replace
from pathlib import Path
from typing import Callable

from src.core import ffmpeg as ff
from src.core.errors import ConversionCancelled, ConversionFailed, describe_oserror
from src.core.edits import (check_trim_against, effective_duration, limit_args, seek_args,
                            validate_trim, video_edit_filters)
from src.core.ffprobe import probe
from src.core.imaging import PIL_FORMAT, convert_image  # noqa: F401  (re-exported)
from src.utils.file_utils import unique_path

log = logging.getLogger("mediflow.converter")

STATUS_DONE, STATUS_FAILED, STATUS_CANCELLED = "done", "failed", "cancelled"
MIN_FREE_BYTES = 50 * 1024 * 1024


# ---------------------------------------------------------------- codec tables
@dataclass(frozen=True)
class VideoCodec:
    key: str
    label: str
    # (encoder name, fixed extra args, needs "-b:v 0" for constant-quality mode)
    encoders: tuple[tuple[str, tuple[str, ...], bool], ...]
    mode: str       # "crf" or "qscale"
    best: int       # value at quality 100
    worst: int      # value at quality 0


@dataclass(frozen=True)
class AudioCodec:
    key: str
    label: str
    encoder: str
    lossless: bool = False


VIDEO_CODECS = {c.key: c for c in (
    VideoCodec("h264", "H.264 (AVC)", (("libx264", ("-pix_fmt", "yuv420p", "-preset", "medium"), False),), "crf", 14, 34),
    VideoCodec("h265", "H.265 (HEVC)", (("libx265", ("-pix_fmt", "yuv420p", "-preset", "medium"), False),), "crf", 16, 36),
    VideoCodec("vp9", "VP9", (("libvpx-vp9", ("-pix_fmt", "yuv420p", "-row-mt", "1", "-cpu-used", "4"), True),), "crf", 15, 40),
    VideoCodec("av1", "AV1", (("libsvtav1", ("-pix_fmt", "yuv420p", "-preset", "8"), False),
                              ("libaom-av1", ("-pix_fmt", "yuv420p", "-cpu-used", "6", "-row-mt", "1"), True)), "crf", 20, 45),
    VideoCodec("mpeg4", "MPEG-4 Part 2", (("mpeg4", ("-pix_fmt", "yuv420p"), False),), "qscale", 2, 16),
    VideoCodec("wmv2", "Windows Media Video 2", (("wmv2", ("-pix_fmt", "yuv420p"), False),), "qscale", 2, 16),
    VideoCodec("mpeg2", "MPEG-2", (("mpeg2video", ("-pix_fmt", "yuv420p"), False),), "qscale", 2, 14),
)}

AUDIO_CODECS = {c.key: c for c in (
    AudioCodec("aac", "AAC", "aac"),
    AudioCodec("mp3", "MP3", "libmp3lame"),
    AudioCodec("opus", "Opus", "libopus"),
    AudioCodec("vorbis", "Vorbis", "libvorbis"),
    AudioCodec("ac3", "AC-3", "ac3"),
    AudioCodec("mp2", "MP2", "mp2"),
    AudioCodec("flac", "FLAC (lossless)", "flac", True),
    AudioCodec("pcm", "PCM 16-bit (lossless)", "pcm_s16le", True),
    AudioCodec("wmav2", "WMA", "wmav2"),
)}

# container -> (allowed video codecs, allowed audio codecs); first entry is the default
VIDEO_CONTAINERS = {
    "mp4": (("h264", "h265", "av1", "vp9", "mpeg4"), ("aac", "mp3", "ac3")),
    "mkv": (("h264", "h265", "vp9", "av1", "mpeg4"), ("aac", "mp3", "opus", "vorbis", "ac3", "flac")),
    "avi": (("mpeg4", "h264"), ("mp3", "ac3", "pcm")),
    "mov": (("h264", "h265", "mpeg4"), ("aac", "pcm")),
    "webm": (("vp9", "av1"), ("opus", "vorbis")),
    "wmv": (("wmv2",), ("wmav2",)),
    "mpeg": (("mpeg2",), ("mp2", "mp3", "ac3")),
}
AUDIO_FORMATS = {
    "mp3": ("mp3",), "wav": ("pcm",), "flac": ("flac",), "aac": ("aac",),
    "ogg": ("vorbis", "opus"), "m4a": ("aac",), "opus": ("opus",), "wma": ("wmav2",),
}
OPUS_RATES = {8000, 12000, 16000, 24000, 48000}
HW_CHOICES = ("none", "nvenc", "qsv", "amf")
HW_ENCODERS = {  # codec key -> {hardware family: encoder name}
    "h264": {"nvenc": "h264_nvenc", "qsv": "h264_qsv", "amf": "h264_amf"},
    "h265": {"nvenc": "hevc_nvenc", "qsv": "hevc_qsv", "amf": "hevc_amf"},
    "av1": {"nvenc": "av1_nvenc", "qsv": "av1_qsv", "amf": "av1_amf"},
}


def resolve_video_encoder(codec: VideoCodec, encoders: frozenset[str]):
    for entry in codec.encoders:
        if entry[0] in encoders:
            return entry
    return None


def available_video_codecs(container: str, encoders: frozenset[str]) -> list[VideoCodec]:
    return [VIDEO_CODECS[k] for k in VIDEO_CONTAINERS[container][0]
            if resolve_video_encoder(VIDEO_CODECS[k], encoders)]


def available_audio_codecs(container_or_format: str, encoders: frozenset[str],
                           audio_only: bool = False) -> list[AudioCodec]:
    keys = AUDIO_FORMATS[container_or_format] if audio_only else VIDEO_CONTAINERS[container_or_format][1]
    return [AUDIO_CODECS[k] for k in keys if AUDIO_CODECS[k].encoder in encoders]


# --------------------------------------------------------------------- options
EDIT_FIELDS = ("trim_start", "trim_end", "rotate", "flip_h", "flip_v", "crop_mode", "crop_aspect",
               "crop_x", "crop_y", "crop_w", "crop_h", "metadata")


@dataclass
class VideoOptions:
    container: str = "mp4"
    vcodec: str = "h264"
    acodec: str = "aac"
    height: int | None = None
    fps: float | None = None
    video_bitrate_k: int | None = None
    audio_bitrate_k: int | None = None
    quality: int = 65  # 0-100, 100 = best
    # editing, applied in this order: trim, crop, rotate/flip, resize
    trim_start: float | None = None
    trim_end: float | None = None
    rotate: int = 0  # degrees clockwise: 0, 90, 180, 270
    flip_h: bool = False
    flip_v: bool = False
    crop_mode: str = "none"  # none | aspect | custom
    crop_aspect: str = "16:9"
    crop_x: int = 0
    crop_y: int = 0
    crop_w: int = 0
    crop_h: int = 0

    @property
    def ext(self) -> str:
        return self.container


@dataclass
class AudioOptions:
    fmt: str = "mp3"
    codec: str = "mp3"
    bitrate_k: int | None = None
    sample_rate: int | None = None
    channels: int | None = None
    trim_start: float | None = None
    trim_end: float | None = None

    @property
    def ext(self) -> str:
        return self.fmt


@dataclass
class ImageOptions:
    fmt: str = "png"
    quality: int = 85
    optimize: bool = False
    lossless: bool = False  # WebP only
    resize: str = "none"    # none | percent | fit
    percent: int = 100
    max_w: int = 1920
    max_h: int = 1080
    rotate: int = 0
    flip_h: bool = False
    flip_v: bool = False
    crop_mode: str = "none"
    crop_aspect: str = "16:9"
    crop_x: int = 0
    crop_y: int = 0
    crop_w: int = 0
    crop_h: int = 0
    metadata: str = "keep"  # keep | strip_gps | strip_all

    @property
    def ext(self) -> str:
        return self.fmt


def without_edits(options):
    """Copy of `options` with trim/crop/rotate/metadata back to defaults (used for saved presets)."""
    defaults = {f.name: f.default for f in fields(options) if f.name in EDIT_FIELDS}
    return replace(options, **defaults)


@dataclass
class Job:
    kind: str  # video | audio | image | gif | frames | merge
    source: Path
    output_dir: Path | None
    options: object
    output_path: Path | None = None
    error_details: str = ""
    suffix: str = ""        # appended to the output stem, e.g. '_compressed'
    hwaccel: str = "none"   # none | nvenc | qsv | amf (falls back to software on failure)
    stem: str | None = None  # replaces the source name (batch renaming)
    sources: list = field(default_factory=list)  # merge: all input files, in order
    result_note: str = ""   # e.g. "42 frames", shown to the user after success


def adapt_video_options(o: VideoOptions, container: str, encoders: frozenset[str]) -> VideoOptions:
    """Same settings for another container, swapping codecs only where incompatible."""
    if container == o.container:
        return o
    vs, as_ = available_video_codecs(container, encoders), available_audio_codecs(container, encoders)
    vkey = o.vcodec if any(c.key == o.vcodec for c in vs) else (vs[0].key if vs else o.vcodec)
    akey = o.acodec if any(c.key == o.acodec for c in as_) else (as_[0].key if as_ else o.acodec)
    return replace(o, container=container, vcodec=vkey, acodec=akey)


def adapt_audio_options(o: AudioOptions, fmt: str, encoders: frozenset[str]) -> AudioOptions:
    if fmt == o.fmt:
        return o
    cs = available_audio_codecs(fmt, encoders, audio_only=True)
    key = o.codec if any(c.key == o.codec for c in cs) else (cs[0].key if cs else o.codec)
    return replace(o, fmt=fmt, codec=key)


# ------------------------------------------------------------- argument builders
def quality_to_value(codec: VideoCodec, quality: int) -> int:
    q = max(0, min(100, int(quality)))
    return round(codec.worst - (codec.worst - codec.best) * q / 100)


def _number(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else str(value)


def encode_args(o: VideoOptions, encoders: frozenset[str], hw: str = "none", audio: bool = True) -> list[str]:
    """Codec/quality/muxer arguments shared by video conversion and merging."""
    spec = VIDEO_CONTAINERS.get(o.container)
    if spec is None:
        raise ConversionFailed(f"Unsupported output format: {o.container}")
    if o.vcodec not in spec[0] or o.acodec not in spec[1]:
        raise ConversionFailed(f"The selected codecs are not compatible with {o.container.upper()}.")
    vc, ac = VIDEO_CODECS[o.vcodec], AUDIO_CODECS[o.acodec]
    venc = resolve_video_encoder(vc, encoders)
    if venc is None:
        raise ConversionFailed(f"This FFmpeg build does not include a {vc.label} encoder.")
    if ac.encoder not in encoders:
        raise ConversionFailed(f"This FFmpeg build does not include a {ac.label} encoder.")

    name, extra, needs_b0 = venc
    hw_mode = None
    hw_name = HW_ENCODERS.get(vc.key, {}).get(hw) if hw != "none" else None
    if hw_name and hw_name in encoders:
        name, extra, needs_b0, hw_mode = hw_name, ("-pix_fmt", "yuv420p"), False, hw
    args = ["-c:v", name, *extra]
    if vc.key == "h265" and o.container in ("mp4", "mov"):
        args += ["-tag:v", "hvc1"]
    if o.video_bitrate_k:
        args += ["-b:v", f"{int(o.video_bitrate_k)}k"]
    else:
        value = quality_to_value(vc, o.quality)
        if hw_mode == "nvenc":
            args += ["-rc", "vbr", "-cq", str(value), "-b:v", "0"]
        elif hw_mode == "qsv":
            args += ["-global_quality", str(value)]
        elif hw_mode == "amf":
            args += ["-rc", "cqp", "-qp_i", str(value), "-qp_p", str(value)]
        elif vc.mode == "crf":
            args += ["-crf", str(value)]
            if needs_b0:
                args += ["-b:v", "0"]
        else:
            args += ["-q:v", str(value)]
    if audio:
        args += ["-c:a", ac.encoder]
        if not ac.lossless and o.audio_bitrate_k:
            args += ["-b:a", f"{int(o.audio_bitrate_k)}k"]
    if o.container in ("mp4", "mov"):
        args += ["-movflags", "+faststart"]
    return args


def build_video_args(src: Path, dst: Path, o: VideoOptions, encoders: frozenset[str],
                     hw: str = "none", source_size: tuple[int, int] | None = None) -> list[str]:
    validate_trim(o.trim_start, o.trim_end)
    encoding = encode_args(o, encoders, hw)  # validates codecs first
    args = [*seek_args(o.trim_start), "-i", str(src), *limit_args(o.trim_start, o.trim_end),
            "-map", "0:v:0", "-map", "0:a?", "-map_metadata", "0"]
    filters = video_edit_filters(o, source_size)
    if o.height:
        filters.append(f"scale=-2:'min({int(o.height)},ih)'")  # never upscale, keep aspect
    if filters:
        args += ["-vf", ",".join(filters)]
    if o.fps:
        args += ["-r", _number(o.fps)]
    return [*args, *encoding, str(dst)]


def build_audio_args(src: Path, dst: Path, o: AudioOptions, encoders: frozenset[str]) -> list[str]:
    keys = AUDIO_FORMATS.get(o.fmt)
    if keys is None:
        raise ConversionFailed(f"Unsupported output format: {o.fmt}")
    if o.codec not in keys:
        raise ConversionFailed(f"The selected codec is not compatible with {o.fmt.upper()}.")
    ac = AUDIO_CODECS[o.codec]
    if ac.encoder not in encoders:
        raise ConversionFailed(f"This FFmpeg build does not include a {ac.label} encoder.")
    validate_trim(o.trim_start, o.trim_end)
    args = [*seek_args(o.trim_start), "-i", str(src), *limit_args(o.trim_start, o.trim_end),
            "-vn", "-map", "0:a:0", "-map_metadata", "0", "-c:a", ac.encoder]
    if not ac.lossless and o.bitrate_k:
        args += ["-b:a", f"{int(o.bitrate_k)}k"]
    rate = o.sample_rate
    if rate and ac.key == "opus" and rate not in OPUS_RATES:
        rate = 48000  # Opus only supports a fixed set of sample rates
    if rate:
        args += ["-ar", str(int(rate))]
    if o.channels:
        args += ["-ac", str(int(o.channels))]
    args.append(str(dst))
    return args


# ------------------------------------------------------------------ execution
def _prepare_output_dir(out_dir: Path) -> None:
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ConversionFailed(f"The output folder is not valid: {describe_oserror(exc)}") from exc
    if not out_dir.is_dir():
        raise ConversionFailed("The output location is not a folder.")
    if not os.access(out_dir, os.W_OK):
        raise ConversionFailed("MediFlow has no permission to write in the output folder.")
    if shutil.disk_usage(out_dir).free < MIN_FREE_BYTES:
        raise ConversionFailed("There is not enough free disk space in the output folder.")


def _check_readable(path: Path) -> None:
    if not path.is_file():
        raise ConversionFailed(f"Source file not found: {path.name}")
    if not os.access(path, os.R_OK):
        raise ConversionFailed(f"No permission to read {path.name}.")


def _stem(job: Job, source: Path) -> str:
    return job.stem or (f"{source.stem}_merged" if job.kind == "merge" else source.stem)


def _source_size(info) -> tuple[int, int] | None:
    return (info.width, info.height) if info and info.width and info.height else None


def _run_ffmpeg_attempts(attempts: list[list[str]], ffmpeg_path: str, partial: Path, **run_kwargs) -> None:
    """Try each argument list in turn (hardware first, then software)."""
    for n, args in enumerate(attempts):
        try:
            ff.run_ffmpeg(ffmpeg_path, args, **run_kwargs)
            return
        except ConversionFailed as exc:
            if n == len(attempts) - 1:
                raise
            log.warning("Hardware encoding failed (%s); retrying with software encoding",
                        exc.details.splitlines()[-1] if exc.details else exc)
            partial.unlink(missing_ok=True)
            run_kwargs["on_progress"](0)


def _run_media_job(job: Job, source: Path, partial: Path, ffmpeg_path: str | None,
                   ffprobe_path: str | None, on_progress, cancel) -> None:
    from src.core import tools
    if not ffmpeg_path:
        raise ff.ExecutableNotFound("FFmpeg was not found. Install it or set its path.")
    o = job.options
    encoders = ff.available_encoders(ffmpeg_path)
    src = source.resolve()

    if job.kind == "merge":
        if not ffprobe_path:
            raise ff.ExecutableNotFound("FFprobe is required to merge videos.")
        sources = [Path(p) for p in job.sources]
        if len(sources) < 2:
            raise ConversionFailed("Add at least two videos to merge.")
        infos = []
        for p in sources:
            _check_readable(p)
            info = probe(p, ffprobe_path)
            if not info.has_video:
                raise ConversionFailed(f"{p.name} has no video stream.")
            infos.append(info)
        duration = sum(i.duration or 0 for i in infos) or None
        software = tools.build_merge_args([p.resolve() for p in sources], infos, partial, o, encoders)
        hardware = (tools.build_merge_args([p.resolve() for p in sources], infos, partial, o, encoders,
                                           hw=job.hwaccel) if job.hwaccel != "none" else software)
        job.result_note = f"{len(sources)} videos"
    else:
        info = probe(source, ffprobe_path) if ffprobe_path else None
        if info:
            if job.kind in ("video", "gif") and not info.has_video:
                raise ConversionFailed("This file has no video stream. Use the Audio Converter instead.")
            if job.kind == "audio" and not info.has_audio:
                raise ConversionFailed("This file has no audio stream.")
        total = info.duration if info else None
        start, end = getattr(o, "trim_start", None), getattr(o, "trim_end", None)
        validate_trim(start, end)
        check_trim_against(total, start)
        duration = effective_duration(total, start, end)
        if job.kind == "video":
            size = _source_size(info)
            software = build_video_args(src, partial, o, encoders, source_size=size)  # type: ignore[arg-type]
            hardware = (build_video_args(src, partial, o, encoders, hw=job.hwaccel, source_size=size)  # type: ignore[arg-type]
                        if job.hwaccel != "none" else software)
        elif job.kind == "gif":
            software = hardware = tools.build_gif_args(src, partial, o)  # type: ignore[arg-type]
        else:
            software = hardware = build_audio_args(src, partial, o, encoders)  # type: ignore[arg-type]

    if not duration:
        on_progress(-1)  # unknown duration: UI shows a busy indicator
    attempts = [software] if hardware == software else [hardware, software]
    _run_ffmpeg_attempts(attempts, ffmpeg_path, partial, duration=duration, on_progress=on_progress,
                         cancel=cancel)


def _execute_frames(job: Job, source: Path, out_dir: Path, ffmpeg_path: str | None,
                    ffprobe_path: str | None, on_progress, cancel) -> Path:
    from src.core import tools
    if not ffmpeg_path:
        raise ff.ExecutableNotFound("FFmpeg was not found. Install it or set its path.")
    o = job.options
    info = probe(source, ffprobe_path) if ffprobe_path else None
    if info and not info.has_video:
        raise ConversionFailed("This file has no video stream.")
    total = info.duration if info else None
    if o.mode == "single":
        if total and o.at >= total:
            raise ConversionFailed(f"The chosen time is after the end of the video ({total:.1f} s).")
        start, end = o.at, None
    else:
        start, end = o.trim_start, o.trim_end
        validate_trim(start, end)
        check_trim_against(total, start)
    folder = unique_path(out_dir / f"{_stem(job, source)}{job.suffix}_frames")
    prefix = _stem(job, source).replace("%", "_")
    ok = False
    try:
        folder.mkdir(parents=True)
        args = tools.build_frames_args(source.resolve(), folder, prefix, o)
        duration = None if o.mode == "single" else effective_duration(total, start, end)
        if not duration:
            on_progress(-1)
        ff.run_ffmpeg(ffmpeg_path, args, duration=duration, on_progress=on_progress, cancel=cancel)
        count = sum(1 for _ in folder.glob(f"*.{o.fmt}"))
        if count == 0:
            raise ConversionFailed("No frames were extracted. Check the time range.")
        job.result_note = f"{count} frames"
        job.output_path = folder
        ok = True
        on_progress(100)
        return folder
    finally:
        if not ok:
            shutil.rmtree(folder, ignore_errors=True)  # the folder was created by this job


def execute(job: Job, *, ffmpeg_path: str | None, ffprobe_path: str | None,
            on_progress: Callable[[int], None], cancel: threading.Event) -> Path:
    """Run one job. The original is never modified; output is written to a temporary
    '.partial' file and renamed only on success, to a name that does not exist yet."""
    source = Path(job.source)
    _check_readable(source)
    out_dir = Path(job.output_dir) if job.output_dir else source.parent
    _prepare_output_dir(out_dir)
    if cancel.is_set():
        raise ConversionCancelled("Cancelled")
    if job.kind == "frames":
        return _execute_frames(job, source, out_dir, ffmpeg_path, ffprobe_path, on_progress, cancel)

    final = unique_path(out_dir / f"{_stem(job, source)}{job.suffix}.{job.options.ext}")
    partial = final.with_name(f"{final.stem}.partial{final.suffix}")
    succeeded = False
    try:
        partial.unlink(missing_ok=True)
        if job.kind == "image":
            convert_image(source, partial, job.options)  # type: ignore[arg-type]
        else:
            _run_media_job(job, source, partial, ffmpeg_path, ffprobe_path, on_progress, cancel)
        if not partial.is_file() or partial.stat().st_size == 0:
            raise ConversionFailed("The conversion finished but produced no output file.")
        if final.exists():  # someone created it meanwhile
            final = unique_path(final)
        try:
            os.rename(partial, final)
        except OSError as exc:
            raise ConversionFailed(describe_oserror(exc)) from exc
        succeeded = True
        on_progress(100)
        job.output_path = final
        return final
    finally:
        if not succeeded:
            try:
                partial.unlink(missing_ok=True)
            except OSError:
                pass
