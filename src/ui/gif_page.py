from __future__ import annotations

from dataclasses import fields
from pathlib import Path

from PySide6.QtWidgets import QCheckBox, QComboBox, QFormLayout

from src.core.tools import GifOptions
from src.ui.converter_page import ConverterPage
from src.ui.edit_controls import TrimControls, first_error, section_title
from src.ui.widgets import select_data
from src.utils.file_utils import VIDEO_EXT


class GifPage(ConverterPage):
    TITLE = "Video to GIF"
    SUBTITLE = ("Turn a video, or just a part of it, into an animated GIF. GIFs are large: "
                "a smaller size and a lower frame rate keep the file manageable.")
    KIND = "gif"
    ACCEPT_EXT = frozenset(VIDEO_EXT)

    def build_options(self, form: QFormLayout) -> None:
        self.width_box = QComboBox()
        for label, v in [("320 px", 320), ("480 px", 480), ("640 px", 640), ("800 px", 800), ("Original", None)]:
            self.width_box.addItem(label, v)
        self.width_box.setCurrentIndex(1)
        self.fps = QComboBox()
        for v in (5, 10, 15, 20, 25):
            self.fps.addItem(f"{v} fps", v)
        self.fps.setCurrentIndex(2)
        self.colors = QComboBox()
        for v in (256, 128, 64, 32):
            self.colors.addItem(f"{v} colors", v)
        self.quality = QComboBox()
        for label, v in [("Best quality", "best"), ("Smaller file", "small"), ("No dithering", "none")]:
            self.quality.addItem(label, v)
        self.quality.setToolTip("Dithering smooths color gradients; it makes the file larger.")
        self.loop = QCheckBox("Repeat forever")
        self.loop.setChecked(True)
        for label, w in [("Width", self.width_box), ("Frame rate", self.fps), ("Colors", self.colors),
                         ("Quality", self.quality), ("", self.loop)]:
            form.addRow(label, w)
        section_title(form, "Edit")
        self.trim = TrimControls()
        form.addRow("Trim", self.trim.widget)

    def target_text(self, path: Path) -> str:
        return "GIF"

    def preview_ext(self) -> str:
        return "gif"

    def validate(self) -> str | None:
        return first_error(self.trim)

    def make_options(self, target: str | None = None) -> GifOptions:
        try:
            trim = self.trim.fields()
        except ValueError:  # reported by validate()
            trim = {"trim_start": None, "trim_end": None}
        return GifOptions(width=self.width_box.currentData(), fps=self.fps.currentData(),
                          colors=self.colors.currentData(), dither=self.quality.currentData(),
                          loop=self.loop.isChecked(), **trim)

    def apply_options(self, data: dict, edits: bool = True) -> None:
        names = {f.name for f in fields(GifOptions)}
        o = GifOptions(**{k: v for k, v in data.items() if k in names})
        select_data(self.width_box, o.width); select_data(self.fps, o.fps)
        select_data(self.colors, o.colors); select_data(self.quality, o.dither)
        self.loop.setChecked(bool(o.loop))
        if edits:
            self.trim.apply(o)
