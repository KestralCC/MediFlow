from __future__ import annotations

from dataclasses import fields

from PySide6.QtWidgets import QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QSpinBox, QWidget

from src.core import converter as conv
from src.core.imageformats import avif_available
from src.ui.converter_page import ConverterPage
from src.ui.edit_controls import CropControls, RotateControls, first_error, section_title
from src.ui.widgets import select_data, slider_row
from src.utils.file_utils import IMAGE_EXT

METADATA_CHOICES = [("Keep EXIF data", "keep"), ("Remove location (GPS) only", "strip_gps"),
                    ("Remove all metadata", "strip_all")]


class ImagePage(ConverterPage):
    TITLE = "Image Converter"
    SUBTITLE = ("Convert PNG, JPG, WEBP, AVIF, BMP, TIFF and iPhone HEIC photos, one at a time or in batches. "
                "Crop, rotate, resize, remove location data and rename in one go.")
    KIND = "image"
    ACCEPT_EXT = frozenset(IMAGE_EXT)
    NEEDS_FFMPEG = False

    def build_options(self, form: QFormLayout) -> None:
        self.fmt = QComboBox()
        formats = [("PNG", "png"), ("JPG", "jpg"), ("WEBP", "webp"), ("BMP", "bmp"), ("TIFF", "tiff")]
        if avif_available():
            formats.insert(3, ("AVIF", "avif"))
        for label, v in formats:
            self.fmt.addItem(label, v)
        quality_box, self.quality = slider_row(1, 100, 85, lambda q: str(q))
        self.optimize = QCheckBox("Optimize size (slower)")
        self.lossless = QCheckBox("Lossless WebP")
        self.resize = QComboBox()
        for label, v in [("Original size", "none"), ("Scale by percent", "percent"),
                         ("Fit within width × height", "fit")]:
            self.resize.addItem(label, v)
        self.percent = QSpinBox(); self.percent.setButtonSymbols(QSpinBox.NoButtons)
        self.percent.setRange(1, 400); self.percent.setValue(50); self.percent.setSuffix(" %")
        self.max_w, self.max_h = QSpinBox(), QSpinBox()
        for s, v in ((self.max_w, 1920), (self.max_h, 1080)):
            s.setButtonSymbols(QSpinBox.NoButtons); s.setRange(1, 30000); s.setValue(v); s.setSuffix(" px")
        dims = QWidget(); dl = QHBoxLayout(dims); dl.setContentsMargins(0, 0, 0, 0)
        dl.addWidget(self.max_w); dl.addWidget(self.max_h)
        self.metadata = QComboBox()
        for label, v in METADATA_CHOICES:
            self.metadata.addItem(label, v)
        self.metadata.setToolTip("EXIF holds camera data and, for phone photos, the GPS location. "
                                 "The color profile is always kept.")
        for label, w in [("Format", self.fmt), ("Quality", quality_box), ("Compression", self.optimize),
                         ("", self.lossless), ("Resolution", self.resize), ("Scale", self.percent),
                         ("Max size", dims), ("Metadata", self.metadata)]:
            form.addRow(label, w)
        section_title(form, "Edit")
        self.crop, self.rot = CropControls(), RotateControls()
        form.addRow("Crop", self.crop.widget)
        form.addRow("Rotate", self.rot.widget)
        self.fmt.currentIndexChanged.connect(self._on_format)
        self.lossless.toggled.connect(self._update_state)
        self.resize.currentIndexChanged.connect(self._update_state)
        self._update_state()

    def _on_format(self) -> None:
        self._update_state()
        self.refresh_targets()

    def _update_state(self) -> None:
        fmt, mode = self.fmt.currentData(), self.resize.currentData()
        self.quality.setEnabled(fmt in ("jpg", "avif") or (fmt == "webp" and not self.lossless.isChecked()))
        self.lossless.setEnabled(fmt == "webp")
        self.optimize.setEnabled(fmt in ("png", "jpg", "webp", "avif", "tiff"))
        self.percent.setEnabled(mode == "percent")
        self.max_w.setEnabled(mode == "fit"); self.max_h.setEnabled(mode == "fit")

    def set_default_quality(self, key: str) -> None:
        self.quality.setValue({"max": 92, "high": 78, "balanced": 65, "small": 40}.get(key, 65))

    def validate(self) -> str | None:
        return first_error(self.crop)

    def apply_options(self, data: dict, edits: bool = True) -> None:
        names = {f.name for f in fields(conv.ImageOptions)}
        o = conv.ImageOptions(**{k: v for k, v in data.items() if k in names})
        select_data(self.fmt, o.fmt)
        self.quality.setValue(int(o.quality))
        self.optimize.setChecked(bool(o.optimize)); self.lossless.setChecked(bool(o.lossless))
        select_data(self.resize, o.resize)
        self.percent.setValue(int(o.percent)); self.max_w.setValue(int(o.max_w)); self.max_h.setValue(int(o.max_h))
        select_data(self.metadata, o.metadata)
        if edits:
            self.crop.apply(o); self.rot.apply(o)
        self._update_state()
        self.refresh_targets()

    def target_choices(self) -> list[tuple[str, str]]:
        return [(self.fmt.itemText(i), self.fmt.itemData(i)) for i in range(self.fmt.count())]

    def default_target(self) -> str:
        return self.fmt.currentData()

    def make_options(self, target: str | None = None) -> conv.ImageOptions:
        return conv.ImageOptions(
            fmt=target or self.fmt.currentData(), quality=self.quality.value(),
            optimize=self.optimize.isChecked(), lossless=self.lossless.isChecked(),
            resize=self.resize.currentData(), percent=self.percent.value(),
            max_w=self.max_w.value(), max_h=self.max_h.value(), metadata=self.metadata.currentData(),
            **self.crop.fields(), **self.rot.fields())
