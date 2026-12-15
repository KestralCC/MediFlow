"""Home dashboard: welcome header, drag-and-drop, file picker, routing and status."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QFileDialog, QFrame, QHBoxLayout, QLabel, QListWidget,
                               QPushButton, QVBoxLayout, QWidget)

from src.core.ffmpeg import find_executable
from src.utils.i18n import tr
from src.utils.file_utils import AUDIO_EXT, IMAGE_EXT, VIDEO_EXT, human_size, media_kind

KIND_LABELS = {"video": "Video Converter", "audio": "Audio Converter", "image": "Image Converter",
               "compress": "Compression"}


def _card(title: str) -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("Card")
    lay = QVBoxLayout(frame)
    lay.setContentsMargins(20, 18, 20, 18)
    lay.setSpacing(8)
    head = QLabel(title)
    head.setObjectName("CardTitle")
    lay.addWidget(head)
    return frame, lay


class DropZone(QFrame):
    files_dropped = Signal(list)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("DropZone")
        self.setAcceptDrops(True)
        self.setMinimumHeight(150)
        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignCenter)
        title = QLabel("Drag and drop files here")
        title.setObjectName("CardTitle")
        title.setAlignment(Qt.AlignCenter)
        hint = QLabel("Video, audio and image files · or use the button below")
        hint.setObjectName("Muted")
        hint.setAlignment(Qt.AlignCenter)
        self.browse = QPushButton("Browse Files")
        self.browse.setObjectName("Primary")
        self.browse.setCursor(Qt.PointingHandCursor)
        lay.addWidget(title)
        lay.addWidget(hint)
        lay.addSpacing(8)
        lay.addWidget(self.browse, alignment=Qt.AlignCenter)

    def _set_dragging(self, value: bool) -> None:
        self.setProperty("dragging", value)
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self._set_dragging(True)

    def dragLeaveEvent(self, event) -> None:
        self._set_dragging(False)

    def dropEvent(self, event) -> None:
        self._set_dragging(False)
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.files_dropped.emit(paths)


class HomePage(QWidget):
    send_to_page = Signal(str, list)  # media kind, file paths

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("Page")
        self._paths: list[str] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(36, 32, 36, 32)
        root.setSpacing(16)
        title = QLabel("Welcome to MediFlow")
        title.setObjectName("Title")
        sub = QLabel("Convert video, audio and images on your own computer. "
                     "No uploads, no accounts, no limits.")
        sub.setObjectName("Subtitle")
        sub.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(sub)

        self.drop = DropZone()
        self.drop.files_dropped.connect(self.add_files)
        self.drop.browse.clicked.connect(self._browse)
        root.addWidget(self.drop)

        row = QHBoxLayout()
        row.setSpacing(16)
        files_card, files_lay = _card("Selected files")
        self.file_list = QListWidget()
        self.empty_label = QLabel("No files selected yet.")
        self.empty_label.setObjectName("Muted")
        self.skip_note = QLabel()
        self.skip_note.setObjectName("Muted")
        self.skip_note.setWordWrap(True)
        self.quick_label = QLabel("Convert these files with:")
        self.quick_label.setObjectName("Muted")
        self.quick_row = QHBoxLayout()
        self.quick_buttons: dict[str, QPushButton] = {}
        for kind, label in KIND_LABELS.items():
            btn = QPushButton(label)
            btn.setObjectName("Primary")
            btn.clicked.connect(lambda _=False, k=kind: self._send(k))
            self.quick_buttons[kind] = btn
            self.quick_row.addWidget(btn)
        self.quick_row.addStretch(1)
        self.clear_btn = QPushButton("Clear list")
        self.clear_btn.setObjectName("Secondary")
        self.clear_btn.clicked.connect(self.clear)
        files_lay.addWidget(self.empty_label)
        files_lay.addWidget(self.file_list, 1)
        files_lay.addWidget(self.skip_note)
        files_lay.addWidget(self.quick_label)
        files_lay.addLayout(self.quick_row)
        files_lay.addWidget(self.clear_btn, alignment=Qt.AlignLeft)
        row.addWidget(files_card, 3)

        status_card, status_lay = _card("Application status")
        self.status_labels: dict[str, QLabel] = {}
        for tool in ("ffmpeg", "ffprobe"):
            line = QLabel()
            status_lay.addWidget(line)
            self.status_labels[tool] = line
        status_lay.addStretch(1)
        row.addWidget(status_card, 2)
        root.addLayout(row, 1)

        recent_card, recent_lay = _card("Recent conversions")
        self._recent_lay = recent_lay
        self._recent_labels: list[QLabel] = []
        self._db = None
        self.recent_empty = QLabel("Nothing converted yet.")
        self.recent_empty.setObjectName("Muted")
        recent_lay.addWidget(self.recent_empty)
        root.addWidget(recent_card)

        self.refresh_status()
        self._update_visibility()

    def showEvent(self, event) -> None:
        self.refresh_status()
        super().showEvent(event)

    def refresh_status(self) -> None:
        for tool, label in self.status_labels.items():
            found = find_executable(tool)
            label.setObjectName("Ok" if found else "Bad")
            label.setText(f"{tool}: {tr('found')}" if found else f"{tool}: {tr('not found')}")
            label.setToolTip(found or "Install FFmpeg and add it to PATH, or place it in MediFlow's 'ffmpeg' folder.")
            label.style().unpolish(label)
            label.style().polish(label)

    def set_database(self, db) -> None:
        self._db = db
        self.refresh_recent()

    def refresh_recent(self) -> None:
        for label in self._recent_labels:
            self._recent_lay.removeWidget(label)
            label.deleteLater()
        self._recent_labels.clear()
        entries = []
        if self._db is not None:
            try:
                entries = self._db.search_history(limit=4)
            except Exception:  # the history page reports database problems in detail
                entries = []
        self.recent_empty.setVisible(not entries)
        for e in entries:
            target = e.converted_name or e.output_format.upper()
            label = QLabel(f"{'✓' if e.status == 'done' else '✗' if e.status == 'failed' else '–'}  "
                           f"{e.original_name} → {target}")
            label.setObjectName("Ok" if e.status == "done" else "Bad" if e.status == "failed" else "Muted")
            self._recent_lay.addWidget(label)
            self._recent_labels.append(label)

    def _browse(self) -> None:
        exts = sorted(VIDEO_EXT | AUDIO_EXT | IMAGE_EXT)
        pattern = "Media files (" + " ".join(f"*{e}" for e in exts) + ")"
        paths, _ = QFileDialog.getOpenFileNames(self, tr("Select media files"), "", pattern)
        if paths:
            self.add_files(paths)

    def add_files(self, paths: list[str]) -> None:
        skipped = 0
        for raw in paths:
            p = Path(raw)
            if not p.is_file() or media_kind(p) is None:
                skipped += 1
            elif raw not in self._paths:
                self._paths.append(raw)
        self.skip_note.setText(f"{skipped} {tr('item(s) skipped: unsupported type or not a file.')}" if skipped else "")
        self._rebuild_list()

    def _send(self, kind: str) -> None:
        match = (lambda p: True) if kind == "compress" else (lambda p: media_kind(p) == kind)
        chosen = [p for p in self._paths if match(p)]
        if chosen:
            self._paths = [p for p in self._paths if not match(p)]
            self._rebuild_list()
            self.send_to_page.emit(kind, chosen)

    def clear(self) -> None:
        self._paths.clear()
        self.skip_note.setText("")
        self._rebuild_list()

    def _rebuild_list(self) -> None:
        self.file_list.clear()
        for raw in self._paths:
            p = Path(raw)
            try:
                size = human_size(p.stat().st_size)
            except OSError:
                size = tr("unknown size")
            self.file_list.addItem(f"{p.name}   ·   {media_kind(p)}   ·   {size}")
        self._update_visibility()

    def _update_visibility(self) -> None:
        has = bool(self._paths)
        self.empty_label.setVisible(not has)
        self.file_list.setVisible(has)
        self.clear_btn.setVisible(has)
        self.quick_label.setVisible(has)
        for kind, btn in self.quick_buttons.items():
            count = len(self._paths) if kind == "compress" else sum(1 for p in self._paths if media_kind(p) == kind)
            btn.setVisible(count > 0)
            btn.setText(f"{tr(KIND_LABELS[kind])} ({count})")
        self.skip_note.setVisible(bool(self.skip_note.text()))
