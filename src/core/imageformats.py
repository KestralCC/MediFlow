"""Optional image format support (HEIC/HEIF reading, AVIF)."""
from __future__ import annotations

import logging
from functools import lru_cache

log = logging.getLogger("mediflow.imageformats")
HEIF_EXT = frozenset({".heic", ".heif"})


@lru_cache(maxsize=1)
def heif_available() -> bool:
    """HEIC/HEIF *reading* through pillow-heif (registers itself with Pillow)."""
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
        return True
    except Exception:
        log.info("pillow-heif is not available; HEIC/HEIF files cannot be read")
        return False


@lru_cache(maxsize=1)
def avif_available() -> bool:
    try:
        from PIL import features
        if features.check("avif"):
            return True
    except Exception:
        pass
    try:
        import pillow_avif  # noqa: F401  (older Pillow versions)
        return True
    except Exception:
        return False


def register_all() -> None:
    heif_available()
    avif_available()
