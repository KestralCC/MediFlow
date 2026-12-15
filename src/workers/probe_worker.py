"""Runs FFprobe/Pillow metadata extraction on the global thread pool (never on the GUI thread)."""
from __future__ import annotations

import logging

from PySide6.QtCore import QObject, QRunnable, Signal

from src.core.errors import FFmpegError, describe_oserror
from src.core.ffprobe import probe_any

log = logging.getLogger("mediflow.probe")


class _Signals(QObject):
    result = Signal(str, object)  # path, MediaInfo or error text


class ProbeTask(QRunnable):
    def __init__(self, path: str, ffprobe: str | None) -> None:
        super().__init__()
        self.setAutoDelete(False)  # the page keeps it alive until the result arrives
        self.path, self.ffprobe = path, ffprobe
        self.signals = _Signals()

    def run(self) -> None:
        try:
            payload = probe_any(self.path, self.ffprobe)
        except FFmpegError as exc:
            payload = str(exc)
        except OSError as exc:
            payload = describe_oserror(exc)
        except Exception as exc:  # never fail silently
            log.exception("Metadata extraction failed for %s", self.path)
            payload = f"Unexpected error: {exc}"
        self.signals.result.emit(self.path, payload)
