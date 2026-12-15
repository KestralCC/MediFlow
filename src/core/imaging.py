"""Image conversion with Pillow: formats, crop/rotate/resize, metadata handling."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING

from src.core.edits import ASPECTS
from src.core.errors import ConversionFailed, describe_oserror
from src.core.imageformats import HEIF_EXT, avif_available, heif_available, register_all

if TYPE_CHECKING:
    from src.core.converter import ImageOptions

log = logging.getLogger("mediflow.imaging")
PIL_FORMAT = {"png": "PNG", "jpg": "JPEG", "webp": "WEBP", "bmp": "BMP", "tiff": "TIFF", "avif": "AVIF"}
EXIF_FORMATS = {"jpg", "png", "webp", "tiff", "avif"}
ORIENTATION, GPS_IFD = 0x0112, 0x8825


def _crop(img, o):
    mode = o.crop_mode
    if mode == "none":
        return img
    w, h = img.size
    if mode == "aspect":
        if o.crop_aspect not in ASPECTS:
            raise ConversionFailed("Unknown crop aspect ratio.")
        a, b = ASPECTS[o.crop_aspect]
        nw, nh = (round(h * a / b), h) if w * b >= h * a else (w, round(w * b / a))
        left, top = (w - nw) // 2, (h - nh) // 2
        return img.crop((left, top, left + nw, top + nh))
    x, y, cw, ch = int(o.crop_x), int(o.crop_y), int(o.crop_w), int(o.crop_h)
    if cw <= 0 or ch <= 0 or x < 0 or y < 0:
        raise ConversionFailed("The crop area needs a width and a height greater than zero.")
    if x + cw > w or y + ch > h:
        raise ConversionFailed(f"The crop area ({cw}×{ch} at {x},{y}) is outside the image ({w}×{h}).")
    return img.crop((x, y, x + cw, y + ch))


def _rotate_flip(img, o):
    from PIL import Image
    r = int(o.rotate) % 360
    if r not in (0, 90, 180, 270):
        raise ConversionFailed("The rotation must be 0, 90, 180 or 270 degrees.")
    T = Image.Transpose
    # Pillow's ROTATE_270 turns the picture 90 degrees clockwise
    img = {0: img, 90: img.transpose(T.ROTATE_270) if r == 90 else img,
           180: img.transpose(T.ROTATE_180) if r == 180 else img,
           270: img.transpose(T.ROTATE_90) if r == 270 else img}[r]
    if o.flip_h:
        img = img.transpose(T.FLIP_LEFT_RIGHT)
    if o.flip_v:
        img = img.transpose(T.FLIP_TOP_BOTTOM)
    return img


def _resize(img, o):
    from PIL import Image
    w, h = img.size
    if o.resize == "percent":
        scale = max(1, o.percent) / 100
    elif o.resize == "fit":
        scale = min(o.max_w / w, o.max_h / h)  # aspect ratio preserved
    else:
        return img
    size = (max(1, round(w * scale)), max(1, round(h * scale)))
    return img if size == img.size else img.resize(size, Image.Resampling.LANCZOS)


def _prepare_mode(img, fmt: str):
    from PIL import Image
    has_alpha = img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info)
    if fmt == "jpg":
        if has_alpha:
            rgba = img.convert("RGBA")
            background = Image.new("RGB", rgba.size, (255, 255, 255))
            background.paste(rgba, mask=rgba.split()[-1])
            return background
        return img if img.mode in ("RGB", "L", "CMYK") else img.convert("RGB")
    if fmt in ("webp", "avif"):
        return img if img.mode in ("RGB", "RGBA") else img.convert("RGBA" if has_alpha else "RGB")
    if fmt == "png":
        return img.convert("RGB") if img.mode == "CMYK" else img
    if fmt == "bmp":
        return img if img.mode in ("RGB", "L", "P", "1", "RGBA") else img.convert("RGBA" if has_alpha else "RGB")
    return img.convert("RGBA") if img.mode in ("LA", "PA") else img  # tiff


def _exif_bytes(im, metadata: str) -> bytes | None:
    """EXIF to write: all (orientation reset, because pixels are rotated), without GPS, or none."""
    if metadata == "strip_all":
        return None
    try:
        exif = im.getexif()
        if not len(exif):
            return None
        if ORIENTATION in exif:
            exif[ORIENTATION] = 1
        if metadata == "strip_gps" and GPS_IFD in exif:
            del exif[GPS_IFD]
        return exif.tobytes()
    except Exception:  # damaged EXIF must not break the conversion
        log.warning("EXIF data could not be preserved", exc_info=True)
        return None


def convert_image(src: Path, dst: Path, o: "ImageOptions") -> None:
    from PIL import Image, ImageOps, UnidentifiedImageError
    register_all()
    ext = src.suffix.lower()
    if ext in HEIF_EXT and not heif_available():
        raise ConversionFailed("HEIC/HEIF files need the 'pillow-heif' package, which is not installed.")
    if (ext == ".avif" or o.fmt == "avif") and not avif_available():
        raise ConversionFailed("AVIF is not supported by this Pillow installation.")
    try:
        with Image.open(src) as im:
            im.load()
            original_mode = im.mode
            icc = im.info.get("icc_profile")  # the color profile is kept: it affects how colors look
            upright = ImageOps.exif_transpose(im)  # pixels are rotated per EXIF orientation first...
            exif = _exif_bytes(upright, o.metadata)  # ...so the written EXIF says "normal orientation"
            img = _prepare_mode(_resize(_rotate_flip(_crop(upright, o), o), o), o.fmt)
            kwargs: dict = {}
            if icc and img.mode == original_mode:
                kwargs["icc_profile"] = icc
            if o.fmt == "jpg":
                kwargs.update(quality=o.quality, optimize=o.optimize)
                if o.metadata == "strip_all":
                    kwargs["comment"] = b""  # Pillow would otherwise copy the JPEG comment
            elif o.fmt == "webp":
                kwargs.update(quality=o.quality, lossless=o.lossless, method=6 if o.optimize else 4)
            elif o.fmt == "avif":
                kwargs.update(quality=o.quality, speed=4 if o.optimize else 6)
            elif o.fmt == "png":
                kwargs.update(optimize=o.optimize, compress_level=9 if o.optimize else 6)
            elif o.fmt == "tiff" and o.optimize:
                kwargs["compression"] = "tiff_lzw"
            try:
                img.save(dst, format=PIL_FORMAT[o.fmt],
                         **({**kwargs, "exif": exif} if exif and o.fmt in EXIF_FORMATS else kwargs))
            except (TypeError, ValueError, KeyError) as exc:
                if not exif:
                    raise
                log.warning("EXIF could not be written to %s (%s); saving without it", o.fmt, exc)
                img.save(dst, format=PIL_FORMAT[o.fmt], **kwargs)
    except (UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise ConversionFailed("The image is corrupted or in an unsupported format.") from exc
    except OSError as exc:
        text = str(exc).lower()
        if "truncated" in text or "cannot identify" in text or "broken" in text:
            raise ConversionFailed("The image is corrupted or incomplete.") from exc
        raise ConversionFailed(describe_oserror(exc)) from exc
