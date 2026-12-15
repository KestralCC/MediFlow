from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QFormLayout, QSpinBox

from src.core import converter as conv
from src.core import ffmpeg as ff
from src.core import presets as presets_mod
from src.core.presets import PresetStore
from src.ui.converter_page import ConverterPage
from src.ui.edit_controls import CropControls, RotateControls, TrimControls, first_error, section_title
from src.ui.preset_bar import PresetBar
from src.ui.widgets import select_data, slider_row
from src.utils.file_utils import VIDEO_EXT
from src.utils.i18n import tr


def quality_text(q: int) -> str:
    name = ("Smallest" if q < 30 else "Small file" if q < 50 else "Balanced" if q < 70
            else "High" if q < 85 else "Very high")
    return f"{q} · {tr(name)}"


class VideoPage(ConverterPage):
    TITLE = "Video Converter"
    SUBTITLE = "Convert between MP4, MKV, AVI, MOV, WEBM, WMV and MPEG. Codecs depend on your FFmpeg build."
    KIND = "video"
    ACCEPT_EXT = frozenset(VIDEO_EXT)

    def __init__(self, store: PresetStore | None = None) -> None:
        self._store = store or PresetStore()
        self._encoders: frozenset[str] = frozenset()
        super().__init__()

    def build_options(self, form: QFormLayout) -> None:
        self.preset_bar = PresetBar("video", self._store, self._preset_options,
                                    lambda d: self.apply_options(d, edits=False))
        self.container = QComboBox()
        for c in conv.VIDEO_CONTAINERS:
            self.container.addItem(c.upper(), c)
        self.vcodec, self.acodec = QComboBox(), QComboBox()
        self.resolution = QComboBox()
        for label, h in [("Original", None), ("2160p (4K)", 2160), ("1440p", 1440), ("1080p", 1080),
                         ("720p", 720), ("480p", 480), ("360p", 360)]:
            self.resolution.addItem(label, h)
        self.fps = QComboBox()
        for label, v in [("Original", None), ("60 fps", 60), ("30 fps", 30), ("25 fps", 25), ("24 fps", 24)]:
            self.fps.addItem(label, v)
        quality_box, self.quality = slider_row(0, 100, 65, quality_text)
        self.vbitrate = QSpinBox()
        self.vbitrate.setButtonSymbols(QSpinBox.NoButtons)
        self.vbitrate.setRange(0, 200000); self.vbitrate.setSingleStep(250)
        self.vbitrate.setSpecialValueText("Auto (use quality)"); self.vbitrate.setSuffix(" kbps")
        self.abitrate = QComboBox()
        for label, v in [("Auto", None), ("96 kbps", 96), ("128 kbps", 128), ("160 kbps", 160),
                         ("192 kbps", 192), ("256 kbps", 256), ("320 kbps", 320)]:
            self.abitrate.addItem(label, v)
        for label, w in [("Preset", self.preset_bar), ("Format", self.container), ("Video codec", self.vcodec),
                         ("Audio codec", self.acodec), ("Resolution", self.resolution),
                         ("Frame rate", self.fps), ("Quality", quality_box),
                         ("Video bitrate", self.vbitrate), ("Audio bitrate", self.abitrate)]:
            form.addRow(label, w)
        section_title(form, "Edit")
        self.trim, self.crop, self.rot = TrimControls(), CropControls(), RotateControls()
        form.addRow("Trim", self.trim.widget)
        form.addRow("Crop", self.crop.widget)
        form.addRow("Rotate", self.rot.widget)
        self.container.currentIndexChanged.connect(self._on_container)
        self.vbitrate.valueChanged.connect(lambda v: self.quality.setEnabled(v == 0))

    def _on_container(self) -> None:
        self._populate_codecs()
        self.refresh_targets()

    def on_environment_changed(self) -> None:
        self._populate_codecs()

    def _populate_codecs(self) -> None:
        path = ff.find_executable("ffmpeg")
        encoders = ff.available_encoders(path) if path else frozenset()
        self._encoders = encoders
        cont = self.container.currentData()
        for combo, items in ((self.vcodec, conv.available_video_codecs(cont, encoders)),
                             (self.acodec, conv.available_audio_codecs(cont, encoders))):
            previous = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            for codec in items:
                combo.addItem(codec.label, codec.key)
            if not items:
                combo.addItem("Not available", None)
            idx = combo.findData(previous)
            combo.setCurrentIndex(max(0, idx))
            combo.blockSignals(False)

    def set_default_quality(self, key: str) -> None:
        self.quality.setValue({"max": 92, "high": 78, "balanced": 65, "small": 40}.get(key, 65))

    def target_choices(self) -> list[tuple[str, str]]:
        return [(c.upper(), c) for c in conv.VIDEO_CONTAINERS]

    def default_target(self) -> str:
        return self.container.currentData()

    def apply_options(self, data: dict, edits: bool = True) -> None:
        o = presets_mod.options_from_dict("video", data)
        select_data(self.container, o.container)
        self._populate_codecs()
        select_data(self.vcodec, o.vcodec); select_data(self.acodec, o.acodec)
        select_data(self.resolution, o.height); select_data(self.fps, o.fps)
        select_data(self.abitrate, o.audio_bitrate_k)
        self.vbitrate.setValue(o.video_bitrate_k or 0)
        self.quality.setValue(int(o.quality))
        if edits:  # presets never touch trim/crop/rotation
            self.trim.apply(o); self.crop.apply(o); self.rot.apply(o)
        self.refresh_targets()

    def validate(self) -> str | None:
        if self.vcodec.currentData() is None or self.acodec.currentData() is None:
            return ("Your FFmpeg build has no compatible encoder for this output format. "
                    "Choose another format.")
        return first_error(self.trim, self.crop)

    def _edit_fields(self) -> dict:
        try:
            trim = self.trim.fields()
        except ValueError:  # reported by validate(); never reaches a job
            trim = {"trim_start": None, "trim_end": None}
        return {**trim, **self.crop.fields(), **self.rot.fields()}

    def _preset_options(self) -> conv.VideoOptions:
        return conv.without_edits(self.make_options())

    def make_options(self, target: str | None = None) -> conv.VideoOptions:
        o = conv.VideoOptions(
            container=self.container.currentData(), vcodec=self.vcodec.currentData(),
            acodec=self.acodec.currentData(), height=self.resolution.currentData(),
            fps=self.fps.currentData(), video_bitrate_k=self.vbitrate.value() or None,
            audio_bitrate_k=self.abitrate.currentData(), quality=self.quality.value(),
            **self._edit_fields())
        if target and target != o.container:
            o = conv.adapt_video_options(o, target, self._encoders)
        return o
