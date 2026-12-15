"""Reusable editing controls: trim (start/end), crop, rotate/flip."""
from __future__ import annotations

from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QSpinBox, QVBoxLayout, QWidget)

from src.core.edits import ASPECTS
from src.core.timecode import format_timecode, parse_timecode
from src.ui.widgets import select_data
from src.utils.i18n import tr

TRIM_TIP = ("Keep only the part between these times (seconds, mm:ss or hh:mm:ss). "
            "Leave empty to start at the beginning / run to the end. Applies to every file in the list.")


def section_title(form: QFormLayout, text: str) -> None:
    label = QLabel(text)
    label.setObjectName("CardTitle")
    form.addRow(label)


class TrimControls:
    def __init__(self) -> None:
        self.start, self.end = QLineEdit(), QLineEdit()
        self.start.setPlaceholderText("0:00")
        self.end.setPlaceholderText("End of file")
        for edit in (self.start, self.end):
            edit.setToolTip(TRIM_TIP)
        self.widget = QWidget()
        lay = QHBoxLayout(self.widget)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.start)
        lay.addWidget(QLabel("→"))
        lay.addWidget(self.end)

    def values(self) -> tuple[float | None, float | None]:
        """Parsed (start, end). Raises ValueError with a readable message."""
        start, end = parse_timecode(self.start.text()), parse_timecode(self.end.text())
        if end is not None and end <= (start or 0):
            raise ValueError("The end time must be after the start time.")
        return start, end

    def error(self) -> str | None:
        try:
            self.values()
        except ValueError as exc:
            return str(exc)
        return None

    def set_values(self, start: float | None, end: float | None) -> None:
        self.start.setText(format_timecode(start))
        self.end.setText(format_timecode(end))

    def fields(self) -> dict:
        start, end = self.values()
        return {"trim_start": start, "trim_end": end}

    def apply(self, o) -> None:
        self.set_values(getattr(o, "trim_start", None), getattr(o, "trim_end", None))


class CropControls:
    def __init__(self) -> None:
        self.mode = QComboBox()
        for label, key in [("No crop", "none"), ("Aspect ratio (centered)", "aspect"), ("Custom area", "custom")]:
            self.mode.addItem(label, key)
        self.aspect = QComboBox()
        for key in ASPECTS:
            self.aspect.addItem(key, key)
        self.aspect.setCurrentIndex(self.aspect.findData("16:9"))
        self.spins = {n: QSpinBox() for n in ("x", "y", "w", "h")}
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        for i, (name, spin) in enumerate(self.spins.items()):
            spin.setRange(0, 30000)
            spin.setButtonSymbols(QSpinBox.NoButtons)
            spin.setPrefix({"x": "X ", "y": "Y ", "w": "W ", "h": "H "}[name])
            spin.setSuffix(" px")
            grid.addWidget(spin, i // 2, i % 2)
        self.area = QWidget()
        self.area.setLayout(grid)
        self.area.setToolTip("Position (X, Y) and size (W, H) of the area to keep, in pixels of the picture "
                             "as displayed. Crop is applied before rotation.")
        self.widget = QWidget()
        lay = QVBoxLayout(self.widget)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        for w in (self.mode, self.aspect, self.area):
            lay.addWidget(w)
        self.mode.currentIndexChanged.connect(self._update)
        self._update()

    def _update(self) -> None:
        mode = self.mode.currentData()
        self.aspect.setVisible(mode == "aspect")
        self.area.setVisible(mode == "custom")

    def error(self) -> str | None:
        if self.mode.currentData() == "custom" and (self.spins["w"].value() == 0 or self.spins["h"].value() == 0):
            return "The crop area needs a width and a height greater than zero."
        return None

    def fields(self) -> dict:
        return {"crop_mode": self.mode.currentData(), "crop_aspect": self.aspect.currentData(),
                "crop_x": self.spins["x"].value(), "crop_y": self.spins["y"].value(),
                "crop_w": self.spins["w"].value(), "crop_h": self.spins["h"].value()}

    def apply(self, o) -> None:
        select_data(self.mode, getattr(o, "crop_mode", "none"))
        select_data(self.aspect, getattr(o, "crop_aspect", "16:9"))
        for name in self.spins:
            self.spins[name].setValue(int(getattr(o, f"crop_{name}", 0)))


class RotateControls:
    def __init__(self) -> None:
        self.rotate = QComboBox()
        for label, deg in [("No rotation", 0), ("90° clockwise", 90), ("180°", 180), ("90° counterclockwise", 270)]:
            self.rotate.addItem(label, deg)
        self.flip_h = QCheckBox("Flip horizontally")
        self.flip_v = QCheckBox("Flip vertically")
        self.widget = QWidget()
        lay = QVBoxLayout(self.widget)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        for w in (self.rotate, self.flip_h, self.flip_v):
            lay.addWidget(w)

    def fields(self) -> dict:
        return {"rotate": self.rotate.currentData(), "flip_h": self.flip_h.isChecked(),
                "flip_v": self.flip_v.isChecked()}

    def apply(self, o) -> None:
        select_data(self.rotate, int(getattr(o, "rotate", 0)) % 360)
        self.flip_h.setChecked(bool(getattr(o, "flip_h", False)))
        self.flip_v.setChecked(bool(getattr(o, "flip_v", False)))


def first_error(*controls) -> str | None:
    for c in controls:
        message = c.error()
        if message:
            return tr(message)
    return None
