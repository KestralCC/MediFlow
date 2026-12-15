"""Merge several videos into one file (re-encoded so that mixed sizes and frame rates join correctly)."""
from __future__ import annotations

import logging
import sqlite3
from dataclasses import asdict
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
                               QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QProgressBar,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

from src.core import converter as conv
from src.core import ffmpeg as ff
from src.ui.video_page import quality_text
from src.ui.widgets import select_data, slider_row
from src.utils.file_utils import VIDEO_EXT, human_size
from src.utils.i18n import tr
from src.utils.naming import sanitize_filename
from src.workers.conversion_worker import ConversionWorker

log = logging.getLogger("mediflow.merge")


class MergePage(QWidget):
    job_recorded = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("Page")
        self.setAcceptDrops(True)
        self.settings = None
        self.history = None
        self._output_dir: Path | None = None
        self._last_output: Path | None = None
        self._worker: ConversionWorker | None = None
        self._job: conv.Job | None = None
        self._cancelling = False
        self._encoders: frozenset[str] = frozenset()
        self._build_ui()
        self.refresh_environment()
        self._update_buttons()

    # ---- UI ------------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(36, 32, 36, 32)
        root.setSpacing(14)
        title = QLabel("Merge videos"); title.setObjectName("Title")
        sub = QLabel("Join videos one after another, in the order shown. Clips of different sizes or frame "
                     "rates are fitted to the first video (with black bars); clips without sound get silence.")
        sub.setObjectName("Subtitle"); sub.setWordWrap(True)
        self.banner = QLabel(); self.banner.setObjectName("Bad"); self.banner.setWordWrap(True); self.banner.hide()
        root.addWidget(title); root.addWidget(sub); root.addWidget(self.banner)
        body = QHBoxLayout(); body.setSpacing(16)
        root.addLayout(body, 1)

        left = QFrame(); left.setObjectName("Card")
        ll = QVBoxLayout(left); ll.setContentsMargins(18, 16, 18, 16); ll.setSpacing(10)
        bar = QHBoxLayout()
        self.add_btn = QPushButton("Add files…")
        self.remove_btn = QPushButton("Remove selected")
        self.up_btn = QPushButton("Move up")
        self.down_btn = QPushButton("Move down")
        self.clear_btn = QPushButton("Clear")
        for b in (self.add_btn, self.remove_btn, self.up_btn, self.down_btn, self.clear_btn):
            b.setObjectName("Secondary"); bar.addWidget(b)
        bar.addStretch(1)
        ll.addLayout(bar)
        self.empty = QLabel("Drop at least two videos here or click “Add files…”.")
        self.empty.setObjectName("Muted"); self.empty.setAlignment(Qt.AlignCenter)
        self.list = QListWidget()
        self.list.setDragDropMode(QAbstractItemView.InternalMove)
        self.list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.list.setAcceptDrops(False)
        self.info = QLabel(); self.info.setObjectName("Muted")
        self.progress = QProgressBar(); self.progress.setRange(0, 100)
        self.summary = QLabel(); self.summary.setObjectName("Muted"); self.summary.setWordWrap(True)
        ll.addWidget(self.empty, 1); ll.addWidget(self.list, 1)
        ll.addWidget(self.info); ll.addWidget(self.progress); ll.addWidget(self.summary)
        body.addWidget(left, 1)

        right = QFrame(); right.setObjectName("Card"); right.setFixedWidth(350)
        rl = QVBoxLayout(right); rl.setContentsMargins(18, 16, 18, 16); rl.setSpacing(10)
        head = QLabel("Settings"); head.setObjectName("CardTitle"); rl.addWidget(head)
        self.settings_box = QWidget()
        form = QFormLayout(self.settings_box); form.setContentsMargins(0, 0, 0, 0); form.setVerticalSpacing(10)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.container = QComboBox()
        for c in conv.VIDEO_CONTAINERS:
            self.container.addItem(c.upper(), c)
        self.vcodec, self.acodec = QComboBox(), QComboBox()
        self.resolution = QComboBox()
        for label, h in [("Same as first video", None), ("2160p (4K)", 2160), ("1440p", 1440), ("1080p", 1080),
                         ("720p", 720), ("480p", 480), ("360p", 360)]:
            self.resolution.addItem(label, h)
        self.fps = QComboBox()
        for label, v in [("Same as first video", None), ("60 fps", 60), ("30 fps", 30), ("25 fps", 25), ("24 fps", 24)]:
            self.fps.addItem(label, v)
        quality_box, self.quality = slider_row(0, 100, 65, quality_text)
        self.abitrate = QComboBox()
        for label, v in [("Auto", None), ("96 kbps", 96), ("128 kbps", 128), ("160 kbps", 160),
                         ("192 kbps", 192), ("256 kbps", 256), ("320 kbps", 320)]:
            self.abitrate.addItem(label, v)
        self.name_edit = QLineEdit(); self.name_edit.setPlaceholderText("{first video name}_merged")
        for label, w in [("Format", self.container), ("Video codec", self.vcodec), ("Audio codec", self.acodec),
                         ("Size", self.resolution), ("Frame rate", self.fps), ("Quality", quality_box),
                         ("Audio bitrate", self.abitrate), ("File name", self.name_edit)]:
            form.addRow(label, w)
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff); scroll.setWidget(self.settings_box)
        scroll.viewport().setAutoFillBackground(False); self.settings_box.setAutoFillBackground(False)
        rl.addWidget(scroll, 1)

        self.output_box = QWidget()
        ol = QVBoxLayout(self.output_box); ol.setContentsMargins(0, 0, 0, 0); ol.setSpacing(6)
        ol.addWidget(QLabel("Output folder"))
        row = QHBoxLayout()
        self.out_edit = QLineEdit(tr("Same as source")); self.out_edit.setReadOnly(True)
        self.out_choose = QPushButton("Choose…"); self.out_choose.setObjectName("Secondary")
        self.out_reset = QPushButton("Reset"); self.out_reset.setObjectName("Secondary")
        row.addWidget(self.out_edit, 1); row.addWidget(self.out_choose); row.addWidget(self.out_reset)
        ol.addLayout(row)
        section = QLabel("Output"); section.setObjectName("CardTitle")
        form.addRow(section)
        form.addRow(self.output_box)
        self.start_btn = QPushButton("Merge videos"); self.start_btn.setObjectName("Primary")
        self.cancel_btn = QPushButton("Cancel"); self.cancel_btn.setObjectName("Secondary")
        self.open_btn = QPushButton("Open output folder"); self.open_btn.setObjectName("Secondary")
        self.open_btn.setText("Open folder"); self.open_btn.setToolTip("Open output folder")
        rl.addWidget(self.start_btn)
        second = QHBoxLayout()
        second.addWidget(self.cancel_btn); second.addWidget(self.open_btn)
        rl.addLayout(second)
        body.addWidget(right)

        self.add_btn.clicked.connect(self._browse)
        self.remove_btn.clicked.connect(self.remove_selected)
        self.up_btn.clicked.connect(lambda: self._move(-1))
        self.down_btn.clicked.connect(lambda: self._move(1))
        self.clear_btn.clicked.connect(self.clear)
        self.out_choose.clicked.connect(self._choose_output)
        self.out_reset.clicked.connect(lambda: self.set_default_output_dir(""))
        self.start_btn.clicked.connect(self.start)
        self.cancel_btn.clicked.connect(self.cancel)
        self.open_btn.clicked.connect(self.open_output)
        self.container.currentIndexChanged.connect(self._populate_codecs)
        self.list.itemSelectionChanged.connect(self._update_buttons)
        self.list.model().rowsMoved.connect(lambda *_: self._update_buttons())

    # ---- environment -------------------------------------------------------------
    def refresh_environment(self) -> None:
        missing = [t for t in ("ffmpeg", "ffprobe") if not ff.find_executable(t)]
        self.banner.setVisible(bool(missing))
        if missing:
            self.banner.setText(f"{' / '.join(missing)} {tr('not found')}. " + tr(
                "Install FFmpeg and add it to PATH, set its path in Settings, or place ffmpeg and ffprobe "
                "in MediFlow's 'ffmpeg' folder."))
        self._populate_codecs()

    def showEvent(self, event) -> None:
        self.refresh_environment()
        super().showEvent(event)

    def _populate_codecs(self) -> None:
        path = ff.find_executable("ffmpeg")
        self._encoders = ff.available_encoders(path) if path else frozenset()
        cont = self.container.currentData()
        for combo, items in ((self.vcodec, conv.available_video_codecs(cont, self._encoders)),
                             (self.acodec, conv.available_audio_codecs(cont, self._encoders))):
            previous = combo.currentData()
            combo.blockSignals(True); combo.clear()
            for codec in items:
                combo.addItem(codec.label, codec.key)
            if not items:
                combo.addItem(tr("Not available"), None)
            combo.setCurrentIndex(max(0, combo.findData(previous)))
            combo.blockSignals(False)

    # ---- settings hooks used by the main window ------------------------------------
    def set_default_output_dir(self, path: str) -> None:
        self._output_dir = Path(path) if path else None
        self.out_edit.setText(path or tr("Same as source"))
        self._update_buttons()

    def set_default_quality(self, key: str) -> None:
        self.quality.setValue({"max": 92, "high": 78, "balanced": 65, "small": 40}.get(key, 65))

    def is_busy(self) -> bool:
        return self._worker is not None

    def shutdown(self) -> None:
        if self._worker:
            self._worker.request_cancel()
            self._worker.wait(8000)

    # ---- files ----------------------------------------------------------------------
    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        self.add_files([u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()])

    def _browse(self) -> None:
        pattern = tr("Videos") + " (" + " ".join(f"*{e}" for e in sorted(VIDEO_EXT)) + ")"
        paths, _ = QFileDialog.getOpenFileNames(self, tr("Select files"), "", pattern)
        if paths:
            self.add_files(paths)

    def files(self) -> list[Path]:
        return [Path(self.list.item(i).data(Qt.UserRole)) for i in range(self.list.count())]

    def add_files(self, paths: list[str]) -> int:
        added = skipped = 0
        for raw in paths:
            p = Path(raw)
            if not p.is_file() or p.suffix.lower() not in VIDEO_EXT:
                skipped += 1
                continue
            try:
                size = human_size(p.stat().st_size)
            except OSError:
                size = "?"
            item = QListWidgetItem(f"{p.name}   ·   {size}")
            item.setData(Qt.UserRole, str(p)); item.setToolTip(str(p))
            self.list.addItem(item)  # the same clip may be added twice on purpose (e.g. intro + outro)
            added += 1
        if skipped:
            self.summary.setText(f"{skipped} {tr('item(s) skipped: not a supported file for this converter.')}")
        self._update_buttons()
        return added

    def remove_selected(self) -> None:
        for item in self.list.selectedItems():
            self.list.takeItem(self.list.row(item))
        self._update_buttons()

    def clear(self) -> None:
        if not self._worker:
            self.list.clear(); self.progress.setValue(0); self.summary.setText("")
            self._update_buttons()

    def _move(self, delta: int) -> None:
        row = self.list.currentRow()
        new = row + delta
        if row < 0 or not 0 <= new < self.list.count():
            return
        item = self.list.takeItem(row)
        self.list.insertItem(new, item)
        self.list.setCurrentRow(new)

    def _choose_output(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, tr("Choose output folder"))
        if folder:
            self.set_default_output_dir(folder)

    def open_output(self) -> None:
        folder = (self._last_output.parent if self._last_output else self._output_dir)
        if folder and folder.is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
        else:
            QMessageBox.information(self, tr("Output folder"), tr("The output folder does not exist."))

    # ---- run -----------------------------------------------------------------------------
    def make_job(self) -> conv.Job:
        files = self.files()
        o = conv.VideoOptions(self.container.currentData(), self.vcodec.currentData(), self.acodec.currentData(),
                              height=self.resolution.currentData(), fps=self.fps.currentData(),
                              audio_bitrate_k=self.abitrate.currentData(), quality=self.quality.value())
        job = conv.Job("merge", files[0], self._output_dir, o, sources=files)
        name = sanitize_filename(self.name_edit.text().strip())
        job.stem = name or None
        return job

    def start(self) -> None:
        if self._worker is not None:
            return
        if self.list.count() < 2:
            QMessageBox.information(self, tr("Cannot start"), tr("Add at least two videos to merge."))
            return
        if self.vcodec.currentData() is None or self.acodec.currentData() is None:
            QMessageBox.warning(self, tr("Cannot start"), tr(
                "Your FFmpeg build has no compatible encoder for this output format. Choose another format."))
            return
        ffmpeg, ffprobe = ff.find_executable("ffmpeg"), ff.find_executable("ffprobe")
        if not ffmpeg or not ffprobe:
            QMessageBox.critical(self, tr("FFmpeg not found"), tr("FFmpeg is required for this conversion but was not found.")
                                 + "\n\n" + tr("Install FFmpeg and add it to PATH, set its path in Settings, or place "
                                               "ffmpeg and ffprobe in MediFlow's 'ffmpeg' folder."))
            return
        job = self.make_job()
        job.hwaccel = self.settings.get("hwaccel") if self.settings else "none"
        self._job = job
        self.progress.setRange(0, 100); self.progress.setValue(0)
        self.summary.setObjectName("Muted"); self.summary.setText(tr("Merging…"))
        worker = ConversionWorker([job], ffmpeg, ffprobe, self)
        worker.job_progress.connect(self._on_progress)
        worker.job_finished.connect(self._on_finished)
        worker.finished.connect(self._on_worker_done)
        self._worker = worker
        self._update_buttons()
        worker.start()

    def cancel(self) -> None:
        if self._worker:
            self._cancelling = True
            self._worker.request_cancel()
            self._update_buttons()

    def _on_progress(self, _i: int, pct: int) -> None:
        if pct < 0:
            self.progress.setRange(0, 0)
        else:
            self.progress.setRange(0, 100); self.progress.setValue(pct)

    def _on_finished(self, _i: int, status: str, message: str, output: str) -> None:
        job = self._job
        self.progress.setRange(0, 100)
        if status == conv.STATUS_DONE:
            self.progress.setValue(100)
            self._last_output = Path(output)
            try:
                size = human_size(self._last_output.stat().st_size)
            except OSError:
                size = ""
            text, name = f"{tr('Done')}: {self._last_output.name} ({size}, {message})", "Ok"
        elif status == conv.STATUS_CANCELLED:
            self.progress.setValue(0)
            text, name = tr("Cancelled"), "Muted"
        else:
            self.progress.setValue(0)
            message = tr(message)
            text, name = f"{tr('Failed')}: {message}", "Bad"
        self.summary.setObjectName(name)
        self.summary.style().unpolish(self.summary); self.summary.style().polish(self.summary)
        self.summary.setText(text)
        if job is not None and self.history is not None:
            self._record(job, status, message, output)

    def _record(self, job: conv.Job, status: str, message: str, output: str) -> None:
        try:
            first = job.sources[0]
            self.history.add_history(
                original_name=f"{first.name} (+{len(job.sources) - 1})", converted_name=Path(output).name if output else "",
                source_format=first.suffix.lstrip(".").lower(), output_format=job.options.ext, status=status,
                output_path=output, source_path=str(first), kind="merge", options=asdict(job.options), message=message)
            limit = int(self.settings.get("history_limit")) if self.settings else 0
            if limit:
                self.history.prune_history(limit)
            self.job_recorded.emit()
        except sqlite3.Error:
            log.exception("History entry could not be saved")

    def _on_worker_done(self) -> None:
        worker, self._worker, self._cancelling = self._worker, None, False
        if worker:
            worker.deleteLater()
        self._update_buttons()

    def _update_buttons(self) -> None:
        busy = self._worker is not None
        n = self.list.count()
        for w in (self.add_btn, self.settings_box, self.output_box):
            w.setEnabled(not busy)
        sel = bool(self.list.selectedItems())
        self.remove_btn.setEnabled(not busy and sel)
        self.up_btn.setEnabled(not busy and sel and self.list.currentRow() > 0)
        self.down_btn.setEnabled(not busy and sel and 0 <= self.list.currentRow() < n - 1)
        self.clear_btn.setEnabled(not busy and n > 0)
        self.start_btn.setEnabled(not busy and n >= 2)
        self.cancel_btn.setEnabled(busy and not self._cancelling)
        self.cancel_btn.setText(tr("Cancelling…") if self._cancelling else tr("Cancel"))
        self.open_btn.setEnabled(self._last_output is not None or self._output_dir is not None)
        self.empty.setVisible(n == 0); self.list.setVisible(n > 0)
        self.info.setText(f"{n} {tr('videos')}" if n else "")
