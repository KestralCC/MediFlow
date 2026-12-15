"""Media metadata extraction through FFprobe."""
from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

from src.core.errors import ExecutableNotFound, InvalidMedia, friendly_error
from src.core.ffmpeg import CREATE_NO_WINDOW, require_executable
from src.utils.file_utils import media_kind


@dataclass
class MediaInfo:
    path: str
    filename: str
    format_name: str = ""
    duration: float | None = None
    size: int = 0
    bit_rate: int | None = None
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    video_codec: str | None = None
    audio_codec: str | None = None
    sample_rate: int | None = None
    channels: int | None = None

    @property
    def has_video(self) -> bool:
        return self.video_codec is not None

    @property
    def has_audio(self) -> bool:
        return self.audio_codec is not None

    @property
    def resolution(self) -> str | None:
        return f"{self.width}x{self.height}" if self.width and self.height else None


def _to_float(value) -> float | None:
    try:
        number = float(value)
        return number if number > 0 else None
    except (TypeError, ValueError):
        return None


def _to_int(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _fps(text: str | None) -> float | None:
    if not text:
        return None
    if "/" in text:
        num, _, den = text.partition("/")
        den_f = _to_float(den)
        num_f = _to_float(num)
        return num_f / den_f if num_f and den_f else None
    return _to_float(text)


def _rotation(stream: dict) -> int:
    values = [stream.get("tags", {}).get("rotate")]
    values += [d.get("rotation") for d in stream.get("side_data_list", []) if isinstance(d, dict)]
    for v in values:
        try:
            return abs(int(float(v))) % 360
        except (TypeError, ValueError):
            continue
    return 0


def probe(path: str | Path, ffprobe: str | None = None) -> MediaInfo:
    exe = ffprobe or require_executable("ffprobe")
    source = Path(path).resolve()
    try:
        proc = subprocess.run(
            [exe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
             str(source)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=60, creationflags=CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired as exc:
        raise InvalidMedia("Reading the file information timed out.") from exc
    except FileNotFoundError as exc:
        raise ExecutableNotFound(f"ffprobe could not be started: {exc}") from exc
    if proc.returncode != 0:
        raise InvalidMedia(friendly_error(proc.stderr))
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise InvalidMedia("The file information could not be read.") from exc

    fmt = data.get("format", {})
    info = MediaInfo(path=str(source), filename=source.name,
                     format_name=fmt.get("format_name", ""),
                     duration=_to_float(fmt.get("duration")),
                     size=_to_int(fmt.get("size")) or 0,
                     bit_rate=_to_int(fmt.get("bit_rate")))
    for stream in data.get("streams", []):
        kind = stream.get("codec_type")
        if kind == "video" and not stream.get("disposition", {}).get("attached_pic"):
            if info.video_codec is None:
                info.video_codec = stream.get("codec_name")
                info.width = _to_int(stream.get("width"))
                info.height = _to_int(stream.get("height"))
                if _rotation(stream) % 180 == 90:  # phone videos: report the size as displayed
                    info.width, info.height = info.height, info.width
                info.fps = _fps(stream.get("avg_frame_rate")) or _fps(stream.get("r_frame_rate"))
                if info.duration is None:
                    info.duration = _to_float(stream.get("duration"))
        elif kind == "audio" and info.audio_codec is None:
            info.audio_codec = stream.get("codec_name")
            info.sample_rate = _to_int(stream.get("sample_rate"))
            info.channels = _to_int(stream.get("channels"))
    return info


def _image_info(path: Path) -> MediaInfo:
    """Image metadata via Pillow (no FFprobe needed)."""
    from PIL import Image, UnidentifiedImageError
    try:
        with Image.open(path) as im:
            fmt, (width, height) = (im.format or path.suffix[1:]).lower(), im.size
        size = path.stat().st_size
    except (UnidentifiedImageError, OSError) as exc:
        raise InvalidMedia("The image is corrupted or in an unsupported format.") from exc
    return MediaInfo(path=str(path.resolve()), filename=path.name, format_name=fmt, size=size,
                     width=width, height=height, video_codec=fmt)


def probe_any(path: str | Path, ffprobe: str | None = None) -> MediaInfo:
    """Metadata for video, audio or image files."""
    p = Path(path)
    return _image_info(p) if media_kind(p) == "image" else probe(p, ffprobe)
