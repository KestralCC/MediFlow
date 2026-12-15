"""Shared base for the Video / Audio / Image converter pages.

Provides the file queue table, output-folder selection, start/cancel, progress and
error reporting. Subclasses only supply their option widgets and `make_options()`.
"""
from __future__ import annotations

import logging
import sqlite3
from dataclasses import asdict
from pathlib import Path

from PySide6.QtCore import Qt, QThreadPool, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QMessageBox, QProgressBar,
                               QPushButton, QScrollArea, QSpinBox, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from src.core import converter as conv
from src.core.errors import ConversionFailed
from src.core.ffmpeg import find_executable
from src.ui.metadata_panel import MetadataPanel
from src.utils.file_utils import human_size
from src.utils.i18n import tr
from src.utils.naming import TOKEN_HELP, check_pattern, render_name
from src.workers.conversion_worker import ConversionWorker
from src.workers.probe_worker import ProbeTask

log = logging.getLogger("mediflow.ui")

COL_FILE, COL_FORMAT, COL_SIZE, COL_PROGRESS, COL_STATUS = range(5)
SAME_FOLDER_TEXT = "Same as source"


class ConverterPage(QWidget):
    TITLE = ""
    SUBTITLE = ""
    KIND = "video"
    ACCEPT_EXT: frozenset[str] = frozenset()
    NEEDS_FFMPEG = True
    START_TEXT = "Start conversion"
    job_recorded = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("Page")
        self.setAcceptDrops(True)
        self._files: list[Path] = []
        self._state: list[str] = []          # pending | done | failed | cancelled
        self._output_dir: Path | None = None
        self._last_output_dir: Path | None = None
        self._worker: ConversionWorker | None = None
        self._row_map: list[int] = []
        self._progress: list[int] = []
        self._errors: list[str] = []
        self._cancelling = False
        self.settings = None   # set by the main window
        self.history = None
        self._jobs: list[conv.Job] = []
        self._history_failed = False
        self._meta_cache: dict[str, object] = {}
        self._probe_tasks: dict[str, ProbeTask] = {}
        self._probe_request = ""
        self._build_ui()
        self.refresh_environment()
        self._update_buttons()
        self._show_metadata()
        self._update_name_preview()

    # ---- hooks for subclasses ------------------------------------------
    def build_options(self, form: QFormLayout) -> None: ...
    def make_options(self, target: str | None = None): raise NotImplementedError
    def target_label(self) -> str: return ""
    def target_choices(self) -> list[tuple[str, str]]: return []
    def default_target(self) -> str | None: return None
    def target_text(self, path: Path) -> str: return ""
    def needs_ffmpeg(self, rows: list[int]) -> bool: return self.NEEDS_FFMPEG

    def job_for_row(self, row: int) -> conv.Job:
        return conv.Job(self.KIND, self._files[row], self._output_dir,
                        self.make_options(self._row_target(row)))

    def size_text_pending(self, row: int) -> str:
        return self.table.item(row, COL_SIZE).data(Qt.UserRole)

    def size_text_done(self, row: int, out: Path) -> str:
        orig = self.table.item(row, COL_SIZE).data(Qt.UserRole)
        try:
            return f"{orig} → {human_size(out.stat().st_size)}"
        except OSError:
            return orig

    def done_status(self, row: int, out: Path) -> str: return "Done"
    def preview_ext(self) -> str: return self.default_target() or ""
    def set_default_quality(self, key: str) -> None: ...
    def validate(self) -> str | None: return None
    def on_environment_changed(self) -> None: ...

    # ---- UI --------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(36, 32, 36, 32)
        root.setSpacing(14)
        title = QLabel(self.TITLE)
        title.setObjectName("Title")
        sub = QLabel(self.SUBTITLE)
        sub.setObjectName("Subtitle")
        sub.setWordWrap(True)
        self.banner = QLabel()
        self.banner.setObjectName("Bad")
        self.banner.setWordWrap(True)
        self.banner.hide()
        root.addWidget(title)
        root.addWidget(sub)
        root.addWidget(self.banner)

        body = QHBoxLayout()
        body.setSpacing(16)
        root.addLayout(body, 1)

        # left: queue
        left = QFrame(); left.setObjectName("Card")
        ll = QVBoxLayout(left); ll.setContentsMargins(18, 16, 18, 16); ll.setSpacing(10)
        bar = QHBoxLayout()
        self.add_btn = QPushButton("Add files…"); self.add_btn.setObjectName("Secondary")
        self.remove_btn = QPushButton("Remove selected"); self.remove_btn.setObjectName("Secondary")
        self.clear_btn = QPushButton("Clear"); self.clear_btn.setObjectName("Secondary")
        for b in (self.add_btn, self.remove_btn, self.clear_btn):
            bar.addWidget(b)
        bar.addStretch(1)
        ll.addLayout(bar)

        self.empty = QLabel("Drop files here or click “Add files…”.")
        self.empty.setObjectName("Muted"); self.empty.setAlignment(Qt.AlignCenter)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["File", "To", "Size", "Progress", "Status"])
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAcceptDrops(False)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(COL_FILE, QHeaderView.Stretch)
        hdr.setSectionResizeMode(COL_FORMAT, QHeaderView.Fixed)
        self.table.setColumnWidth(COL_FORMAT, 96)
        hdr.setSectionResizeMode(COL_SIZE, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(COL_PROGRESS, QHeaderView.Fixed)
        hdr.setSectionResizeMode(COL_STATUS, QHeaderView.Fixed)
        self.table.setColumnWidth(COL_PROGRESS, 110)
        self.table.setColumnWidth(COL_STATUS, 110)
        ll.addWidget(self.empty, 1)
        ll.addWidget(self.table, 1)
        self.meta = MetadataPanel()
        ll.addWidget(self.meta)

        self.overall = QProgressBar(); self.overall.setRange(0, 100)
        self.summary = QLabel(); self.summary.setObjectName("Muted"); self.summary.setWordWrap(True)
        ll.addWidget(self.overall)
        ll.addWidget(self.summary)
        body.addWidget(left, 1)

        # right: options
        right = QFrame(); right.setObjectName("Card"); right.setFixedWidth(350)
        rl = QVBoxLayout(right); rl.setContentsMargins(18, 16, 18, 16); rl.setSpacing(10)
        head = QLabel("Settings"); head.setObjectName("CardTitle")
        rl.addWidget(head)
        self.settings_box = QWidget()
        self.form = QFormLayout(self.settings_box)
        self.form.setContentsMargins(0, 0, 0, 0)
        self.form.setVerticalSpacing(10)
        self.form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.build_options(self.form)
        self.settings_scroll = QScrollArea()  # many options: scroll instead of overflowing the window
        self.settings_scroll.setWidgetResizable(True)
        self.settings_scroll.setFrameShape(QFrame.NoFrame)
        self.settings_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.settings_scroll.setWidget(self.settings_box)
        self.settings_scroll.viewport().setAutoFillBackground(False)
        self.settings_box.setAutoFillBackground(False)
        rl.addWidget(self.settings_scroll, 1)

        self.output_box = QWidget()
        ol = QVBoxLayout(self.output_box); ol.setContentsMargins(0, 0, 0, 0); ol.setSpacing(6)
        ol.addWidget(QLabel("Output folder"))
        row = QHBoxLayout()
        self.out_edit = QLineEdit(SAME_FOLDER_TEXT); self.out_edit.setReadOnly(True)
        self.out_choose = QPushButton("Choose…"); self.out_choose.setObjectName("Secondary")
        self.out_reset = QPushButton("Reset"); self.out_reset.setObjectName("Secondary")
        row.addWidget(self.out_edit, 1); row.addWidget(self.out_choose); row.addWidget(self.out_reset)
        ol.addLayout(row)
        ol.addWidget(QLabel("File name"))
        name_row = QHBoxLayout()
        self.name_pattern = QLineEdit()
        self.name_pattern.setPlaceholderText("{name}")
        self.name_pattern.setToolTip("Rename the output files, e.g. Holiday_{n:03}. " + TOKEN_HELP + ".")
        self.name_start = QSpinBox()
        self.name_start.setRange(0, 999999); self.name_start.setValue(1)
        self.name_start.setPrefix("n = "); self.name_start.setButtonSymbols(QSpinBox.NoButtons)
        self.name_start.setToolTip("Number given to the first file in the list")
        name_row.addWidget(self.name_pattern, 1); name_row.addWidget(self.name_start)
        ol.addLayout(name_row)
        self.name_preview = QLabel(); self.name_preview.setObjectName("Muted"); self.name_preview.setWordWrap(True)
        ol.addWidget(self.name_preview)
        section = QLabel("Output"); section.setObjectName("CardTitle")
        self.form.addRow(section)
        self.form.addRow(self.output_box)  # scrolls together with the options

        self.start_btn = QPushButton(self.START_TEXT); self.start_btn.setObjectName("Primary")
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
        self.clear_btn.clicked.connect(self.clear)
        self.out_choose.clicked.connect(self._choose_output)
        self.out_reset.clicked.connect(self._reset_output)
        self.start_btn.clicked.connect(self.start)
        self.cancel_btn.clicked.connect(self.cancel)
        self.open_btn.clicked.connect(self.open_output)
        self.table.itemSelectionChanged.connect(self._update_buttons)
        self.table.itemSelectionChanged.connect(self._show_metadata)
        self.name_pattern.textChanged.connect(lambda _t: self._update_name_preview())
        self.name_start.valueChanged.connect(lambda _v: self._update_name_preview())

    # ---- batch renaming -------------------------------------------------------------
    def _update_name_preview(self) -> None:
        pattern = self.name_pattern.text().strip()
        error = check_pattern(pattern) if pattern else None
        self.name_preview.setObjectName("Bad" if error else "Muted")
        self.name_preview.style().unpolish(self.name_preview); self.name_preview.style().polish(self.name_preview)
        if not pattern:
            text = ""
        elif error:
            text = tr(error)
        elif self._files:
            ext = self.preview_ext()
            text = "→ " + render_name(pattern, self._files[0], self.name_start.value()) + (f".{ext}" if ext else "")
        else:
            text = ""
        self.name_preview.setText(text)
        self.name_preview.setVisible(bool(text))

    # ---- metadata ---------------------------------------------------------------
    def _show_metadata(self) -> None:
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        if not rows or rows[0] >= len(self._files):
            self._probe_request = ""
            self.meta.show_message("Select a file to see its details.")
            return
        key = str(self._files[rows[0]])
        self._probe_request = key
        cached = self._meta_cache.get(key)
        if cached is not None:
            self.meta.show_result(cached)
            return
        self.meta.show_message("Reading file information…")
        if key not in self._probe_tasks:  # one probe per file at a time
            task = ProbeTask(key, find_executable("ffprobe"))
            task.signals.result.connect(self._on_probe)
            self._probe_tasks[key] = task
            QThreadPool.globalInstance().start(task)

    def _on_probe(self, path: str, payload) -> None:
        self._probe_tasks.pop(path, None)
        if not isinstance(payload, str):  # do not cache errors (e.g. ffprobe may be installed later)
            self._meta_cache[path] = payload
        if path == self._probe_request:
            self.meta.show_result(payload if not isinstance(payload, str) else tr(payload))

    # ---- environment -------------------------------------------------------
    def refresh_environment(self) -> None:
        missing = self.NEEDS_FFMPEG and not find_executable("ffmpeg")
        self.banner.setVisible(bool(missing))
        if missing:
            self.banner.setText(tr("FFmpeg was not found, so this converter cannot run. Install FFmpeg "
                                   "and add it to PATH, set its path in Settings, or place it in MediFlow's 'ffmpeg' folder."))
        self.on_environment_changed()

    def showEvent(self, event) -> None:
        self.refresh_environment()
        super().showEvent(event)

    # ---- drag & drop ---------------------------------------------------------
    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        self.add_files([u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()])

    # ---- file list ---------------------------------------------------------------
    def _browse(self) -> None:
        pattern = tr("Supported files") + " (" + " ".join(f"*{e}" for e in sorted(self.ACCEPT_EXT)) + ")"
        paths, _ = QFileDialog.getOpenFileNames(self, tr("Select files"), "", pattern)
        if paths:
            self.add_files(paths)

    def add_files(self, paths: list[str]) -> int:
        added = skipped = 0
        known = set(self._files)
        self.table.setUpdatesEnabled(False)  # one repaint for the whole batch
        try:
            for raw in paths:
                p = Path(raw)
                if not p.is_file() or p.suffix.lower() not in self.ACCEPT_EXT:
                    skipped += 1
                elif p not in known:
                    self._add_row(p)
                    known.add(p)
                    added += 1
        finally:
            self.table.setUpdatesEnabled(True)
        if skipped:
            self.summary.setObjectName("Muted")
            self.summary.setText(f"{skipped} {tr('item(s) skipped: not a supported file for this converter.')}")
        self._update_buttons()
        self._update_name_preview()
        return added

    def _add_row(self, path: Path) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        try:
            size = human_size(path.stat().st_size)
        except OSError:
            size = "?"
        name = QTableWidgetItem(path.name); name.setToolTip(str(path))
        size_item = QTableWidgetItem(size); size_item.setData(Qt.UserRole, size)
        bar = QProgressBar(); bar.setRange(0, 100); bar.setValue(0)
        self.table.setItem(row, COL_FILE, name)
        choices = self.target_choices()
        if choices:
            combo = QComboBox()
            combo.setObjectName("Cell")
            for label, key in choices:
                combo.addItem(label, key)
            combo.setCurrentIndex(max(0, combo.findData(self.default_target())))
            self.table.setCellWidget(row, COL_FORMAT, combo)
        else:
            self.table.setItem(row, COL_FORMAT, QTableWidgetItem(self.target_text(path)))
        self.table.setItem(row, COL_SIZE, size_item)
        self.table.setCellWidget(row, COL_PROGRESS, bar)
        status_item = QTableWidgetItem(tr("Pending")); status_item.setData(Qt.UserRole, "Pending")
        self.table.setItem(row, COL_STATUS, status_item)
        self._files.append(path)
        self._state.append("pending")
        size_item.setText(self.size_text_pending(row))

    def _row_target(self, row: int) -> str | None:
        combo = self.table.cellWidget(row, COL_FORMAT)
        return combo.currentData() if isinstance(combo, QComboBox) else None

    def refresh_targets(self) -> None:
        """Apply the page-wide target to every row (rows can then be changed individually)."""
        key = self.default_target()
        for row, path in enumerate(self._files):
            combo = self.table.cellWidget(row, COL_FORMAT)
            if isinstance(combo, QComboBox):
                if key is not None:
                    combo.setCurrentIndex(max(0, combo.findData(key)))
            else:
                self.table.item(row, COL_FORMAT).setText(self.target_text(path))
        self.refresh_sizes()

    def refresh_sizes(self) -> None:
        for row, state in enumerate(self._state):
            if state != "done":
                self.table.item(row, COL_SIZE).setText(self.size_text_pending(row))

    def remove_selected(self) -> None:
        if self._worker:
            return
        for row in sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True):
            self.table.removeRow(row)
            del self._files[row], self._state[row]
        self._update_buttons()
        self._show_metadata()
        self._update_name_preview()

    def clear(self) -> None:
        if self._worker:
            return
        self.table.setRowCount(0)
        self._files.clear(); self._state.clear()
        self.overall.setValue(0); self.summary.setText("")
        self._update_buttons()
        self._show_metadata()
        self._update_name_preview()

    # ---- output folder ---------------------------------------------------------------
    def _choose_output(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, tr("Choose output folder"))
        if folder:
            self._output_dir = Path(folder)
            self.out_edit.setText(folder)
            self._update_buttons()

    def _reset_output(self) -> None:
        self.set_default_output_dir("")

    def set_default_output_dir(self, path: str) -> None:
        self._output_dir = Path(path) if path else None
        self.out_edit.setText(path or tr(SAME_FOLDER_TEXT))
        self._update_buttons()

    def _folder_to_open(self) -> Path | None:
        return self._last_output_dir or self._output_dir

    def open_output(self) -> None:
        folder = self._folder_to_open()
        if folder and folder.is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
        else:
            QMessageBox.information(self, tr("Output folder"), tr("The output folder does not exist."))

    # ---- run ------------------------------------------------------------------------------
    def start(self) -> None:
        if self._worker is not None:
            return
        pending = [i for i, s in enumerate(self._state) if s != "done"]
        if not pending:
            return
        pattern = self.name_pattern.text().strip()
        problem = (tr(check_pattern(pattern)) if check_pattern(pattern) else None) or self.validate()
        if problem:
            QMessageBox.warning(self, tr("Cannot start"), tr(problem))
            return
        ffmpeg, ffprobe = find_executable("ffmpeg"), find_executable("ffprobe")
        if self.needs_ffmpeg(pending) and not ffmpeg:
            QMessageBox.critical(self, tr("FFmpeg not found"),
                                 tr("FFmpeg is required for this conversion but was not found.") + "\n\n"
                                 + tr("Install FFmpeg and add it to PATH, set its path in Settings, or place "
                                      "ffmpeg and ffprobe in MediFlow's 'ffmpeg' folder."))
            return
        try:
            jobs = [self.job_for_row(i) for i in pending]
        except ConversionFailed as exc:
            QMessageBox.warning(self, tr("Cannot start"), tr(str(exc)))
            return
        hw = self.settings.get("hwaccel") if self.settings else "none"
        suffix = "_converted" if self.settings and self.settings.get("filename_mode") == "suffix" else ""
        for job, row in zip(jobs, pending):
            job.hwaccel = hw
            job.suffix = job.suffix or suffix
            if pattern:
                job.stem = render_name(pattern, self._files[row], self.name_start.value() + row)
        self._jobs, self._history_failed = jobs, False
        self._row_map, self._progress, self._errors = pending, [0] * len(pending), []
        for row in pending:
            self._state[row] = "pending"
            self._set_row(row, "Waiting", 0)
            self.table.item(row, COL_SIZE).setText(self.size_text_pending(row))
        self.overall.setValue(0)
        self.summary.setObjectName("Muted"); self.summary.setText("")
        worker = ConversionWorker(jobs, ffmpeg, ffprobe, self)
        worker.job_started.connect(self._on_started)
        worker.job_progress.connect(self._on_progress)
        worker.job_finished.connect(self._on_job_finished)
        worker.finished.connect(self._on_worker_done)
        self._worker = worker
        self._update_buttons()
        worker.start()

    def cancel(self) -> None:
        if self._worker:
            self._cancelling = True
            self._worker.request_cancel()
            self._update_buttons()

    def is_busy(self) -> bool:
        return self._worker is not None

    def shutdown(self) -> None:
        QThreadPool.globalInstance().waitForDone(3000)
        if self._worker:
            self._worker.request_cancel()
            self._worker.wait(8000)

    def _set_row(self, row: int, status: str, percent: int | None = None, tooltip: str = "") -> None:
        item = self.table.item(row, COL_STATUS)
        item.setText(tr(status)); item.setData(Qt.UserRole, status); item.setToolTip(tooltip)
        if percent is not None:
            bar: QProgressBar = self.table.cellWidget(row, COL_PROGRESS)
            bar.setRange(0, 100); bar.setValue(percent)

    def _on_started(self, i: int) -> None:
        self._set_row(self._row_map[i], "Converting…")

    def _on_progress(self, i: int, pct: int) -> None:
        row = self._row_map[i]
        bar: QProgressBar = self.table.cellWidget(row, COL_PROGRESS)
        if pct < 0:
            bar.setRange(0, 0)  # busy indicator: duration unknown
            return
        bar.setRange(0, 100); bar.setValue(pct)
        self._progress[i] = pct
        self.overall.setValue(sum(self._progress) // len(self._progress))

    def _on_job_finished(self, i: int, status: str, message: str, output: str) -> None:
        row = self._row_map[i]
        self._state[row] = status
        name = self._files[row].name
        if status == conv.STATUS_DONE:
            self._progress[i] = 100
            self._set_row(row, "Done", 100, output)
            self._last_output_dir = Path(output).parent
            out_path = Path(output)
            self.table.item(row, COL_SIZE).setText(self.size_text_done(row, out_path))
            self._set_row(row, self.done_status(row, out_path), 100, output + (f"\n{message}" if message else ""))
        elif status == conv.STATUS_CANCELLED:
            self._set_row(row, "Cancelled", 0)
        else:
            self._progress[i] = 100
            message = tr(message)
            self._set_row(row, "Failed", 0, message)
            self._errors.append(f"{name}: {message}")
        self._record(self._jobs[i], status, message, output)
        self.overall.setValue(sum(self._progress) // len(self._progress))

    def _record(self, job: conv.Job, status: str, message: str, output: str) -> None:
        if self.history is None:
            return
        try:
            self.history.add_history(
                original_name=job.source.name, converted_name=Path(output).name if output else "",
                source_format=job.source.suffix.lstrip(".").lower(), output_format=job.options.ext,
                status=status, output_path=output, source_path=str(job.source), kind=job.kind,
                options=asdict(job.options), message=message)
            limit = int(self.settings.get("history_limit")) if self.settings else 0
            if limit:
                self.history.prune_history(limit)
            self.job_recorded.emit()
        except sqlite3.Error:
            log.exception("History entry could not be saved")
            self._history_failed = True

    def _on_worker_done(self) -> None:
        worker, self._worker, self._cancelling = self._worker, None, False
        if worker:
            worker.deleteLater()
        states = [self._state[r] for r in self._row_map]
        done, failed, cancelled = (states.count(s) for s in ("done", "failed", "cancelled"))
        text = f"{tr('Finished')}: {done} {tr('done')}"
        if failed: text += f", {failed} {tr('failed')}"
        if cancelled: text += f", {cancelled} {tr('cancelled')}"
        larger = sum(1 for r in self._row_map if self.table.item(r, COL_STATUS).data(Qt.UserRole) == "Larger")
        if larger:
            text += f" ({larger} {tr('not smaller than the original; originals are untouched')})"
        if self._history_failed:
            text += f" ({tr('the history could not be saved')})"
        if self._errors:
            text += "\n" + "\n".join(self._errors)
        self.summary.setObjectName("Bad" if failed else ("Ok" if done and not cancelled else "Muted"))
        self.summary.style().unpolish(self.summary); self.summary.style().polish(self.summary)
        self.summary.setText(text + ".")
        self._update_buttons()

    def _update_buttons(self) -> None:
        busy = self._worker is not None
        has_pending = any(s != "done" for s in self._state)
        for w in (self.add_btn, self.settings_box, self.output_box):
            w.setEnabled(not busy)
        for r in range(self.table.rowCount()):
            cell = self.table.cellWidget(r, COL_FORMAT)
            if cell is not None:
                cell.setEnabled(not busy)
        self.remove_btn.setEnabled(not busy and bool(self.table.selectedIndexes()))
        self.clear_btn.setEnabled(not busy and bool(self._files))
        self.start_btn.setEnabled(not busy and has_pending)
        self.cancel_btn.setEnabled(busy and not self._cancelling)
        self.cancel_btn.setText(tr("Cancelling…") if self._cancelling else tr("Cancel"))
        self.open_btn.setEnabled(self._folder_to_open() is not None)
        self.empty.setVisible(not self._files)
        self.table.setVisible(bool(self._files))
