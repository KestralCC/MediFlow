"""Extra formats: video to GIF, frame extraction, merging videos."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from src.core.converter import VideoOptions, encode_args
from src.core.edits import limit_args, seek_args, validate_trim
from src.core.errors import ConversionFailed
from src.core.ffprobe import MediaInfo

GIF_DITHER = {"best": "sierra2_4a", "small": "bayer:bayer_scale=5", "none": "none"}
FRAME_FORMATS = ("png", "jpg", "webp")


@dataclass
class GifOptions:
    width: int | None = 480       # maximum width in pixels (never enlarges); None = original
    fps: int = 15
    colors: int = 256
    dither: str = "best"          # best | small | none
    loop: bool = True
    trim_start: float | None = None
    trim_end: float | None = None

    @property
    def ext(self) -> str:
        return "gif"


@dataclass
class FramesOptions:
    mode: str = "interval"        # interval | single | all
    interval: float = 1.0         # seconds between frames (interval mode)
    at: float = 0.0               # time of the frame (single mode)
    fmt: str = "png"              # png | jpg | webp
    quality: int = 90             # jpg / webp
    max_frames: int = 500         # safety limit so a long video cannot fill the disk
    trim_start: float | None = None
    trim_end: float | None = None

    @property
    def ext(self) -> str:
        return self.fmt


def build_gif_args(src: Path, dst: Path, o: GifOptions) -> list[str]:
    if not 1 <= o.fps <= 50:
        raise ConversionFailed("The GIF frame rate must be between 1 and 50.")
    if not 2 <= o.colors <= 256:
        raise ConversionFailed("The GIF palette must have between 2 and 256 colors.")
    if o.width is not None and o.width < 16:
        raise ConversionFailed("The GIF width must be at least 16 pixels.")
    if o.dither not in GIF_DITHER:
        raise ConversionFailed("Unknown GIF dithering mode.")
    validate_trim(o.trim_start, o.trim_end)
    chain = [f"fps={o.fps}"]
    if o.width:
        chain.append(f"scale='min({int(o.width)},iw)':-1:flags=lanczos")
    graph = (",".join(chain) + f",split[s0][s1];[s0]palettegen=max_colors={int(o.colors)}[p];"
             f"[s1][p]paletteuse=dither={GIF_DITHER[o.dither]}")
    return [*seek_args(o.trim_start), "-i", str(src), *limit_args(o.trim_start, o.trim_end),
            "-map", "0:v:0", "-an", "-vf", graph, "-loop", "0" if o.loop else "-1", str(dst)]


def build_frames_args(src: Path, folder: Path, prefix: str, o: FramesOptions) -> list[str]:
    if o.fmt not in FRAME_FORMATS:
        raise ConversionFailed("Unknown frame format.")
    if o.mode not in ("interval", "single", "all"):
        raise ConversionFailed("Unknown extraction mode.")
    if o.mode == "interval" and o.interval <= 0:
        raise ConversionFailed("The interval between frames must be greater than zero.")
    if o.max_frames < 1:
        raise ConversionFailed("The maximum number of frames must be at least 1.")
    start = o.at if o.mode == "single" else o.trim_start
    args = [*seek_args(start), "-i", str(src)]
    if o.mode != "single":
        validate_trim(o.trim_start, o.trim_end)
        args += limit_args(o.trim_start, o.trim_end)
    args += ["-map", "0:v:0", "-an", "-sn"]
    if o.mode == "interval":
        args += ["-vf", f"fps={1.0 / o.interval:.6f}"]
    args += ["-frames:v", "1" if o.mode == "single" else str(int(o.max_frames))]
    if o.mode == "all":
        args += ["-fps_mode", "passthrough"]
    if o.fmt == "jpg":
        args += ["-q:v", str(round(31 - 29 * max(0, min(100, o.quality)) / 100)), "-pix_fmt", "yuvj420p"]
    elif o.fmt == "webp":
        args += ["-c:v", "libwebp", "-quality", str(int(o.quality))]  # not libwebp_anim: one file per frame
    args += ["-start_number", "1", str(folder / f"{prefix}_%05d.{o.fmt}")]
    return args


def _even(value: float) -> int:
    return max(2, int(round(value)) // 2 * 2)


def build_merge_args(sources: list[Path], infos: list[MediaInfo], dst: Path, o: VideoOptions,
                     encoders: frozenset[str], hw: str = "none") -> list[str]:
    """Concatenate videos (re-encoding): every clip is fitted to one size/frame rate with black bars,
    and clips without sound get silence, so mixed inputs always join correctly."""
    if len(sources) < 2 or len(sources) != len(infos):
        raise ConversionFailed("Add at least two videos to merge.")
    first = infos[0]
    if not (first.width and first.height):
        raise ConversionFailed("The size of the first video could not be determined.")
    height = _even(o.height or first.height)
    width = _even(height * first.width / first.height)
    fps = o.fps or min(round(first.fps or 30), 60)
    any_audio = any(i.has_audio for i in infos)
    parts, concat_in = [], ""
    for n, info in enumerate(infos):
        parts.append(f"[{n}:v:0]scale={width}:{height}:force_original_aspect_ratio=decrease,"
                     f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,fps={fps},"
                     f"format=yuv420p[v{n}]")
        if info.has_audio:
            parts.append(f"[{n}:a:0]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[a{n}]")
        elif any_audio:
            if not info.duration:
                raise ConversionFailed(f"The duration of {Path(info.filename).name} could not be determined.")
            parts.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={info.duration:.3f},"
                         f"aformat=sample_fmts=fltp:channel_layouts=stereo[a{n}]")
        concat_in += f"[v{n}]" + (f"[a{n}]" if any_audio else "")
    parts.append(f"{concat_in}concat=n={len(infos)}:v=1:a={1 if any_audio else 0}[v]" + ("[a]" if any_audio else ""))
    args = []
    for p in sources:
        args += ["-i", str(p)]
    args += ["-filter_complex", ";".join(parts), "-map", "[v]"]
    if any_audio:
        args += ["-map", "[a]"]
    return [*args, *encode_args(o, encoders, hw, audio=any_audio), str(dst)]
