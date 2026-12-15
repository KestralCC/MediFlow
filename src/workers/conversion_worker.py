"""Background worker: processes a list of jobs sequentially without touching the GUI thread."""
from __future__ import annotations

import logging
import threading

from PySide6.QtCore import QThread, Signal

from src.core.converter import (STATUS_CANCELLED, STATUS_DONE, STATUS_FAILED, Job, execute)
from src.core.errors import ConversionCancelled, FFmpegError, describe_oserror

log = logging.getLogger("mediflow.worker")


class ConversionWorker(QThread):
    job_started = Signal(int)
    job_progress = Signal(int, int)           # job index, percent (-1 = unknown)
    job_finished = Signal(int, str, str, str)  # index, status, message, output path

    def __init__(self, jobs: list[Job], ffmpeg_path: str | None, ffprobe_path: str | None,
                 parent=None) -> None:
        super().__init__(parent)
        self.jobs = jobs
        self._ffmpeg = ffmpeg_path
        self._ffprobe = ffprobe_path
        self._cancel = threading.Event()

    def request_cancel(self) -> None:
        """Cancel the running job (its FFmpeg process is terminated) and skip the rest."""
        self._cancel.set()

    def run(self) -> None:
        for i, job in enumerate(self.jobs):
            if self._cancel.is_set():
                self.job_finished.emit(i, STATUS_CANCELLED, "Cancelled", "")
                continue
            self.job_started.emit(i)
            try:
                out = execute(job, ffmpeg_path=self._ffmpeg, ffprobe_path=self._ffprobe,
                              on_progress=lambda p, i=i: self.job_progress.emit(i, p),
                              cancel=self._cancel)
            except ConversionCancelled:
                self.job_finished.emit(i, STATUS_CANCELLED, "Cancelled", "")
            except FFmpegError as exc:
                job.error_details = getattr(exc, "details", "")
                log.error("Job failed for %s: %s\n%s", job.source, exc, job.error_details)
                self.job_finished.emit(i, STATUS_FAILED, str(exc), "")
            except OSError as exc:
                log.exception("OS error for %s", job.source)
                self.job_finished.emit(i, STATUS_FAILED, describe_oserror(exc), "")
            except Exception as exc:  # never let a worker die silently
                log.exception("Unexpected error for %s", job.source)
                self.job_finished.emit(i, STATUS_FAILED, f"Unexpected error: {exc}", "")
            else:
                self.job_finished.emit(i, STATUS_DONE, job.result_note, str(out))
