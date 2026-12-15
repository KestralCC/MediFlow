"""Shared editing logic: trimming, cropping, rotating/flipping (FFmpeg filters and Pillow)."""
from __future__ import annotations

from src.core.errors import ConversionFailed
from src.core.timecode import format_timecode

ASPECTS = {"1:1": (1, 1), "16:9": (16, 9), "9:16": (9, 16), "4:3": (4, 3), "3:4": (3, 4), "21:9": (21, 9)}
ROTATIONS = (0, 90, 180, 270)  # degrees clockwise


def _sec(value: float) -> str:
    return f"{value:.3f}"


def validate_trim(start: float | None, end: float | None) -> None:
    if start is not None and start < 0:
        raise ConversionFailed("The start time cannot be negative.")
    if end is not None and end <= (start or 0):
        raise ConversionFailed("The end time must be after the start time.")


def check_trim_against(total: float | None, start: float | None) -> None:
    if start and total and start >= total:
        raise ConversionFailed(f"The start time is after the end of the file ({format_timecode(total)}).")


def effective_duration(total: float | None, start: float | None, end: float | None) -> float | None:
    """Length of the part that will be processed (for progress), or None if unknown."""
    if total is None:
        return (end - (start or 0)) if end else None
    stop = min(end, total) if end else total
    length = stop - (start or 0)
    return length if length > 0 else None


def seek_args(start: float | None) -> list[str]:
    return ["-ss", _sec(start)] if start else []


def limit_args(start: float | None, end: float | None) -> list[str]:
    return ["-t", _sec(end - (start or 0))] if end is not None else []


def rotation_filters(o) -> list[str]:
    r = int(getattr(o, "rotate", 0)) % 360
    if r not in ROTATIONS:
        raise ConversionFailed("The rotation must be 0, 90, 180 or 270 degrees.")
    filters = {0: [], 90: ["transpose=1"], 180: ["hflip", "vflip"], 270: ["transpose=2"]}[r]
    if getattr(o, "flip_h", False):
        filters.append("hflip")
    if getattr(o, "flip_v", False):
        filters.append("vflip")
    return filters


def crop_filter(o, source_size: tuple[int, int] | None) -> str | None:
    mode = getattr(o, "crop_mode", "none")
    if mode == "aspect":
        if o.crop_aspect not in ASPECTS:
            raise ConversionFailed("Unknown crop aspect ratio.")
        a, b = ASPECTS[o.crop_aspect]
        return f"crop=w='trunc(min(iw,ih*{a}/{b})/2)*2':h='trunc(min(ih,iw*{b}/{a})/2)*2'"
    if mode == "custom":
        x, y, w, h = int(o.crop_x), int(o.crop_y), int(o.crop_w), int(o.crop_h)
        if w <= 0 or h <= 0 or x < 0 or y < 0:
            raise ConversionFailed("The crop area needs a width and a height greater than zero.")
        if source_size and (x + w > source_size[0] or y + h > source_size[1]):
            raise ConversionFailed(f"The crop area ({w}×{h} at {x},{y}) is outside the video frame "
                                   f"({source_size[0]}×{source_size[1]}).")
        w, h, x, y = w - w % 2, h - h % 2, x - x % 2, y - y % 2  # even values for yuv420p
        if w < 2 or h < 2:
            raise ConversionFailed("The crop area is too small.")
        return f"crop={w}:{h}:{x}:{y}"
    return None


def video_edit_filters(o, source_size: tuple[int, int] | None = None) -> list[str]:
    """Crop (in the displayed orientation), then rotate/flip."""
    crop = crop_filter(o, source_size)
    return ([crop] if crop else []) + rotation_filters(o)
