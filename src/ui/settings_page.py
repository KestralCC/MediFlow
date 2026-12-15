"""Settings page. Every control is applied immediately and stored in SQLite."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from PySide6.QtCore import QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QComboBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout, QLabel,
                               QLineEdit, QMessageBox, QPushButton, QScrollArea, QVBoxLayout, QWidget)

from src.core import ffmpeg as ff
from src.utils.i18n import LANGUAGES, current_language, tr
from src.utils.paths import user_data_dir
from src.utils.settings import Settings

QUALITY_CHOICES = [("Maximum Quality", "max"), ("High Quality", "high"),
                   ("Balanced", "balanced"), ("Small File Size", "small")]
HW_LABELS = [("Off (software encoding)", "none"), ("NVIDIA (NVENC)", "nvenc"),
             ("Intel (Quick Sync)", "qsv"), ("AMD (AMF)", "amf")]
HISTORY_LIMITS = [("100 entries", 100), ("500 entries", 500), ("1000 entries", 1000),
                  ("5000 entries", 5000), ("Unlimited", 0)]


def _card(title: str) -> tuple[QFrame, QFormLayout]:
    frame = QFrame(); frame.setObjectName("Card")
    outer = QVBoxLayout(frame); outer.setContentsMargins(20, 16, 20, 16); outer.setSpacing(10)
    head = QLabel(title); head.setObjectName("CardTitle")
    outer.addWidget(head)
    form = QFormLayout(); form.setVerticalSpacing(10)
    form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
    outer.addLayout(form)
    return frame, form


def _combo(items, current) -> QComboBox:
    box = QComboBox()
    for label, data in items:
        box.addItem(label, data)
    box.setCurrentIndex(max(0, box.findData(current)))
    return box


class SettingsPage(QWidget):
    setting_changed = Signal(str)
    history_changed = Signal()

    def __init__(self, settings: Settings) -> None:
        super().__init__()
        self.setObjectName("Page")
        self._settings = settings
        self._db = settings.db

        outer = QVBoxLayout(self)
        outer.setContentsMargins(36, 32, 36, 32)
        title = QLabel("Settings"); title.setObjectName("Title")
        outer.addWidget(title)
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.NoFrame)
        inner = QWidget(); inner.setObjectName("Page")
        lay = QVBoxLayout(inner); lay.setContentsMargins(0, 8, 8, 8); lay.setSpacing(14)
        scroll.setWidget(inner)
        outer.addWidget(scroll, 1)

        # appearance
        card, form = _card("Appearance")
        self.theme = _combo([("Dark", "dark"), ("Light", "light")], settings.get("theme"))
        self.language = _combo([(n, c) for c, n in LANGUAGES.items()],
                               settings.get("language"))
        form.addRow("Theme", self.theme)
        form.addRow("Language", self.language)
        lay.addWidget(card)

        # output
        card, form = _card("Output")
        row = QWidget(); rl = QHBoxLayout(row); rl.setContentsMargins(0, 0, 0, 0)
        self.out_edit = QLineEdit(); self.out_edit.setReadOnly(True)
        self.out_choose = QPushButton("Choose…"); self.out_choose.setObjectName("Secondary")
        self.out_reset = QPushButton("Reset"); self.out_reset.setObjectName("Secondary")
        rl.addWidget(self.out_edit, 1); rl.addWidget(self.out_choose); rl.addWidget(self.out_reset)
        self.filename = _combo([("Add a number if the file exists", "number"),
                                ("Always add “_converted”", "suffix")], settings.get("filename_mode"))
        self.quality = _combo(QUALITY_CHOICES, settings.get("default_quality"))
        form.addRow("Default output folder", row)
        form.addRow("File names", self.filename)
        form.addRow("Default quality", self.quality)
        lay.addWidget(card)

        # ffmpeg
        card, form = _card("FFmpeg")
        self.ffmpeg_edit, ffmpeg_row = self._path_row("ffmpeg")
        self.ffprobe_edit, ffprobe_row = self._path_row("ffprobe")
        self.tool_status = QLabel(); self.tool_status.setWordWrap(True)
        self.hwaccel = _combo(HW_LABELS, settings.get("hwaccel"))
        self.hwaccel.setToolTip("Used only when your FFmpeg build and hardware support it; "
                                "MediFlow falls back to software encoding automatically.")
        form.addRow("FFmpeg path", ffmpeg_row)
        form.addRow("FFprobe path", ffprobe_row)
        form.addRow("", self.tool_status)
        form.addRow("Hardware acceleration", self.hwaccel)
        lay.addWidget(card)

        # history
        card, form = _card("History")
        self.limit = _combo(HISTORY_LIMITS, settings.get("history_limit"))
        self.count_label = QLabel(); self.count_label.setObjectName("Muted")
        btns = QWidget(); bl = QHBoxLayout(btns); bl.setContentsMargins(0, 0, 0, 0)
        self.clear_btn = QPushButton("Clear history"); self.clear_btn.setObjectName("Secondary")
        self.folder_btn = QPushButton("Open data folder"); self.folder_btn.setObjectName("Secondary")
        bl.addWidget(self.clear_btn); bl.addWidget(self.folder_btn); bl.addStretch(1)
        form.addRow("Keep at most", self.limit)
        form.addRow("", self.count_label)
        form.addRow("", btns)
        lay.addWidget(card)
        lay.addStretch(1)

        self.theme.currentIndexChanged.connect(lambda: self._save("theme", self.theme.currentData()))
        self.language.currentIndexChanged.connect(self._on_language)
        self.out_choose.clicked.connect(self._choose_output)
        self.out_reset.clicked.connect(lambda: self._save("output_dir", ""))
        self.filename.currentIndexChanged.connect(lambda: self._save("filename_mode", self.filename.currentData()))
        self.quality.currentIndexChanged.connect(lambda: self._save("default_quality", self.quality.currentData()))
        self.hwaccel.currentIndexChanged.connect(lambda: self._save("hwaccel", self.hwaccel.currentData()))
        self.limit.currentIndexChanged.connect(self._on_limit)
        self.clear_btn.clicked.connect(self._clear_history)
        self.folder_btn.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(user_data_dir()))))
        self.refresh()

    def _path_row(self, tool: str) -> tuple[QLineEdit, QWidget]:
        row = QWidget(); rl = QHBoxLayout(row); rl.setContentsMargins(0, 0, 0, 0)
        edit = QLineEdit(); edit.setReadOnly(True)
        browse = QPushButton("Browse…"); browse.setObjectName("Secondary")
        auto = QPushButton("Auto"); auto.setObjectName("Secondary")
        auto.setToolTip("Detect automatically")
        rl.addWidget(edit, 1); rl.addWidget(browse); rl.addWidget(auto)
        browse.clicked.connect(lambda: self._browse_tool(tool))
        auto.clicked.connect(lambda: self._save(f"{tool}_path", ""))
        return edit, row

    # ---- state -------------------------------------------------------------
    def refresh(self) -> None:
        s = self._settings
        self.out_edit.setText(s.get("output_dir") or tr("Same as source"))
        self.ffmpeg_edit.setText(s.get("ffmpeg_path") or tr("Auto-detect"))
        self.ffprobe_edit.setText(s.get("ffprobe_path") or tr("Auto-detect"))
        lines, ok = [], True
        for tool in ("ffmpeg", "ffprobe"):
            found = ff.find_executable(tool)
            ok = ok and bool(found)
            lines.append(f"{tool}: {found}" if found else f"{tool}: {tr('not found')}")
        self.tool_status.setObjectName("Ok" if ok else "Bad")
        self.tool_status.style().unpolish(self.tool_status); self.tool_status.style().polish(self.tool_status)
        self.tool_status.setText("\n".join(lines))
        try:
            self.count_label.setText(f"{self._db.count_history()} {tr('entries stored in')} {self._db.path.name}")
        except sqlite3.Error as exc:
            self.count_label.setText(str(exc))

    def _save(self, key: str, value) -> bool:
        try:
            self._settings.set(key, value)
        except sqlite3.Error as exc:
            QMessageBox.warning(self, tr("Settings"), f"{tr('The setting could not be saved:')} {exc}")
            return False
        self.setting_changed.emit(key)
        self.refresh()
        return True

    # ---- handlers ---------------------------------------------------------------
    def _on_language(self) -> None:
        code = self.language.currentData()
        if code != self._settings.get("language") and self._save("language", code):
            QMessageBox.information(self, tr("Language"),
                                    tr("Restart MediFlow to apply the new language."))

    def _choose_output(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, tr("Choose output folder"))
        if folder:
            self._save("output_dir", folder)

    def _browse_tool(self, tool: str) -> None:
        path, _ = QFileDialog.getOpenFileName(self, f"{tr('Select')} {tool}")
        if not path:
            return
        if not ff.verify_executable(path):
            QMessageBox.warning(self, tr("Settings"),
                                f"{Path(path).name}: {tr('this file does not look like a working')} {tool}.")
            return
        self._save(f"{tool}_path", path)

    def _on_limit(self) -> None:
        if self._save("history_limit", self.limit.currentData()):
            self._db.prune_history(int(self.limit.currentData()))
            self.refresh()
            self.history_changed.emit()

    def _clear_history(self) -> None:
        if QMessageBox.question(self, tr("Clear history"),
                                tr("Delete the whole conversion history? Converted files are not deleted.")
                                ) != QMessageBox.Yes:
            return
        try:
            self._db.clear_history()
        except sqlite3.Error as exc:
            QMessageBox.warning(self, tr("History"), str(exc))
            return
        self.refresh()
        self.history_changed.emit()
