"""Compression planning: maps a quality preset to concrete conversion options per file."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from src.core import converter as conv
from src.core.errors import ConversionFailed
from src.core.imageformats import avif_available
from src.utils.file_utils import media_kind

# key: (label, quality 0-100, audio kbps, max video height)
PRESETS = {
    "max": ("Maximum Quality", 92, 256, None),
    "high": ("High Quality", 78, 192, None),
    "balanced": ("Balanced", 60, 128, None),
    "small": ("Small File Size", 35, 96, 720),
}
CUSTOM = "custom"

_AUDIO_SAME = {"mp3": ("mp3", "mp3"), "aac": ("aac", "aac"), "m4a": ("m4a", "aac"),
               "ogg": ("ogg", "vorbis"), "opus": ("opus", "opus"), "wma": ("wma", "wmav2")}
_IMAGE_SAME = {"png": "png", "jpg": "jpg", "jpeg": "jpg", "webp": "webp", "bmp": "png",
               "tif": "tiff", "tiff": "tiff", "avif": "avif", "heic": "avif", "heif": "avif"}


@dataclass
class Plan:
    kind: str
    options: object
    quality: int

    @property
    def ext(self) -> str:
        return self.options.ext  # type: ignore[attr-defined]


def preset_values(key: str, custom_quality: int = 60) -> tuple[int, int, int | None]:
    if key == CUSTOM:
        q = max(0, min(100, custom_quality))
        kbps = max(64, min(256, round((64 + 1.9 * q) / 16) * 16))
        return q, kbps, 720 if q < 40 else None
    _, q, kbps, height = PRESETS[key]
    return q, kbps, height


def plan(path: Path, preset: str, custom_quality: int, encoders: frozenset[str]) -> Plan:
    quality, kbps, height = preset_values(preset, custom_quality)
    ext = Path(path).suffix.lower().lstrip(".")
    kind = media_kind(path)
    if kind == "video":
        container = "mpeg" if ext == "mpg" else ext
        if container not in conv.VIDEO_CONTAINERS:
            container = "mp4"
        vs = conv.available_video_codecs(container, encoders)
        if not vs and container != "mp4":
            container = "mp4"
            vs = conv.available_video_codecs(container, encoders)
        as_ = conv.available_audio_codecs(container, encoders)
        if not vs or not as_:
            raise ConversionFailed("Your FFmpeg build has no suitable encoder to compress this video.")
        vkey = "h264" if any(c.key == "h264" for c in vs) else vs[0].key
        return Plan("video", conv.VideoOptions(container, vkey, as_[0].key, height=height,
                                                audio_bitrate_k=kbps, quality=quality), quality)
    if kind == "audio":
        if ext in _AUDIO_SAME:
            fmt, codec = _AUDIO_SAME[ext]
        elif preset == "max":
            fmt, codec = "flac", "flac"  # lossless, still smaller than WAV
        else:
            fmt, codec = "m4a", "aac"
        if not conv.available_audio_codecs(fmt, encoders, audio_only=True):
            raise ConversionFailed("Your FFmpeg build has no suitable encoder to compress this audio file.")
        return Plan("audio", conv.AudioOptions(fmt, codec, bitrate_k=kbps), quality)
    if kind == "image":
        fmt = _IMAGE_SAME[ext]
        if fmt == "avif" and not avif_available():
            fmt = "jpg"
        return Plan("image", conv.ImageOptions(fmt=fmt, quality=quality, optimize=True), quality)
    raise ConversionFailed("Unsupported file type.")


def estimate_size(size: int, source: Path, p: Plan) -> int | None:
    """Rough estimate in bytes, or None when no honest estimate is possible.

    Estimates are indicative only; the real size is shown once the file is done."""
    ext = Path(source).suffix.lower().lstrip(".")
    q = p.quality / 100
    if p.kind == "video":
        return int(size * (0.05 + 0.85 * q * q))
    if p.kind == "image" and ext in ("jpg", "jpeg", "webp") and p.options.fmt in ("jpg", "webp"):  # type: ignore[attr-defined]
        return int(size * (0.15 + 0.8 * q * q))
    if p.kind == "audio" and ext == "wav":
        o = p.options  # type: ignore[assignment]
        return int(size * 0.55) if o.codec == "flac" else int(size * (o.bitrate_k or 128) / 1411)
    return None
