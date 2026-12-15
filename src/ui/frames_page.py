from __future__ import annotations

from dataclasses import fields
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QFormLayout, QLineEdit, QSpinBox

from src.core.timecode import format_timecode, parse_timecode
from src.core.tools import FramesOptions
from src.ui.converter_page import ConverterPage
from src.ui.edit_controls import TrimControls, first_error, section_title
from src.ui.widgets import select_data, slider_row
from src.utils.file_utils import VIDEO_EXT, human_size
from src.utils.i18n import tr


class FramesPage(ConverterPage):
    TITLE = "Extract frames"
    SUBTITLE = ("Save still images from a video: every N seconds, one frame at a chosen time, or every frame. "
                "Each video gets its own “_frames” folder.")
    KIND = "frames"
    ACCEPT_EXT = frozenset(VIDEO_EXT)

    def build_options(self, form: QFormLayout) -> None:
        self.mode = QComboBox()
        for label, v in [("One frame every N seconds", "interval"), ("A single frame at a time", "single"),
                         ("Every frame", "all")]:
            self.mode.addItem(label, v)
        self.interval = QDoubleSpinBox()
        self.interval.setRange(0.04, 3600); self.interval.setDecimals(2); self.interval.setValue(1.0)
        self.interval.setSuffix(" s"); self.interval.setButtonSymbols(QDoubleSpinBox.NoButtons)
        self.at = QLineEdit(); self.at.setPlaceholderText("0:00")
        self.at.setToolTip("Time of the frame: seconds, mm:ss or hh:mm:ss")
        self.fmt = QComboBox()
        for label, v in [("PNG (lossless)", "png"), ("JPG", "jpg"), ("WEBP", "webp")]:
            self.fmt.addItem(label, v)
        quality_box, self.quality = slider_row(1, 100, 90, str)
        self.max_frames = QSpinBox()
        self.max_frames.setRange(1, 100000); self.max_frames.setValue(500)
        self.max_frames.setButtonSymbols(QSpinBox.NoButtons)
        self.max_frames.setToolTip("Safety limit: extraction stops after this many images.")
        self.trim = TrimControls()
        rows = {}
        for key, label, w in [("mode", "Extract", self.mode), ("interval", "Every", self.interval),
                              ("at", "At time", self.at), ("fmt", "Format", self.fmt),
                              ("quality", "Quality", quality_box), ("max", "Maximum", self.max_frames)]:
            form.addRow(label, w)
            rows[key] = w
        section_title(form, "Range")
        form.addRow("Trim", self.trim.widget)
        self._rows, self._form = rows, form
        self.mode.currentIndexChanged.connect(self._update_state)
        self.fmt.currentIndexChanged.connect(self._on_format)
        self._update_state()

    def _update_state(self) -> None:
        mode, fmt = self.mode.currentData(), self.fmt.currentData()
        for key, visible in (("interval", mode == "interval"), ("at", mode == "single"),
                             ("max", mode != "single"), ("quality", fmt != "png")):
            self._form.setRowVisible(self._rows[key], visible)
        self._form.setRowVisible(self.trim.widget, mode != "single")

    def _on_format(self) -> None:
        self._update_state()
        self.refresh_targets()

    def target_text(self, path: Path) -> str:
        return f"{self.fmt.currentData().upper()} frames"

    def preview_ext(self) -> str:
        return ""

    def validate(self) -> str | None:
        if self.mode.currentData() == "single":
            try:
                parse_timecode(self.at.text())
            except ValueError as exc:
                return tr(str(exc))
            return None
        return first_error(self.trim)

    def make_options(self, target: str | None = None) -> FramesOptions:
        try:
            trim = self.trim.fields() if self.mode.currentData() != "single" else {}
            at = parse_timecode(self.at.text()) or 0.0
        except ValueError:  # reported by validate()
            trim, at = {}, 0.0
        return FramesOptions(mode=self.mode.currentData(), interval=self.interval.value(), at=at,
                             fmt=self.fmt.currentData(), quality=self.quality.value(),
                             max_frames=self.max_frames.value(), **trim)

    def apply_options(self, data: dict, edits: bool = True) -> None:
        names = {f.name for f in fields(FramesOptions)}
        o = FramesOptions(**{k: v for k, v in data.items() if k in names})
        select_data(self.mode, o.mode); select_data(self.fmt, o.fmt)
        self.interval.setValue(float(o.interval)); self.at.setText(format_timecode(o.at) if o.at else "")
        self.quality.setValue(int(o.quality)); self.max_frames.setValue(int(o.max_frames))
        if edits:
            self.trim.apply(o)
        self._update_state()
        self.refresh_targets()

    def size_text_done(self, row: int, out: Path) -> str:
        orig = self.table.item(row, 2).data(Qt.UserRole)
        try:
            files = [p for p in out.iterdir() if p.is_file()]
            return f"{orig} → {len(files)} {tr('files')}, {human_size(sum(p.stat().st_size for p in files))}"
        except OSError:
            return orig
