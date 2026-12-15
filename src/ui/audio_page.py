from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QFormLayout

from src.core import converter as conv
from src.core import ffmpeg as ff
from src.core import presets as presets_mod
from src.core.presets import PresetStore
from src.ui.converter_page import ConverterPage
from src.ui.edit_controls import TrimControls, first_error, section_title
from src.ui.preset_bar import PresetBar
from src.ui.widgets import select_data
from src.utils.file_utils import AUDIO_EXT, VIDEO_EXT


class AudioPage(ConverterPage):
    TITLE = "Audio Converter"
    SUBTITLE = ("Convert between MP3, WAV, FLAC, AAC, OGG, M4A, OPUS and WMA. "
                "You can also extract the audio track from a video file.")
    KIND = "audio"
    ACCEPT_EXT = frozenset(AUDIO_EXT | VIDEO_EXT)

    def __init__(self, store: PresetStore | None = None) -> None:
        self._store = store or PresetStore()
        self._encoders: frozenset[str] = frozenset()
        super().__init__()

    def build_options(self, form: QFormLayout) -> None:
        self.preset_bar = PresetBar("audio", self._store, self._preset_options,
                                    lambda d: self.apply_options(d, edits=False))
        self.fmt = QComboBox()
        for f in conv.AUDIO_FORMATS:
            self.fmt.addItem(f.upper(), f)
        self.codec = QComboBox()
        self.bitrate = QComboBox()
        for label, v in [("Auto (encoder default)", None), ("64 kbps · Low", 64), ("96 kbps", 96),
                         ("128 kbps · Standard", 128), ("192 kbps · High", 192),
                         ("256 kbps", 256), ("320 kbps · Maximum", 320)]:
            self.bitrate.addItem(label, v)
        self.sample_rate = QComboBox()
        self.sample_rate.addItem("Original", None)
        for r in (8000, 16000, 22050, 32000, 44100, 48000):
            self.sample_rate.addItem(f"{r} Hz", r)
        self.channels = QComboBox()
        for label, v in [("Original", None), ("Mono", 1), ("Stereo", 2)]:
            self.channels.addItem(label, v)
        for label, w in [("Preset", self.preset_bar), ("Format", self.fmt), ("Audio codec", self.codec),
                         ("Quality / bitrate", self.bitrate), ("Sample rate", self.sample_rate),
                         ("Channels", self.channels)]:
            form.addRow(label, w)
        section_title(form, "Edit")
        self.trim = TrimControls()
        form.addRow("Trim", self.trim.widget)
        self.fmt.currentIndexChanged.connect(self._on_format)
        self.codec.currentIndexChanged.connect(self._update_bitrate_state)

    def _on_format(self) -> None:
        self._populate_codecs()
        self.refresh_targets()

    def on_environment_changed(self) -> None:
        self._populate_codecs()

    def _populate_codecs(self) -> None:
        path = ff.find_executable("ffmpeg")
        encoders = ff.available_encoders(path) if path else frozenset()
        self._encoders = encoders
        items = conv.available_audio_codecs(self.fmt.currentData(), encoders, audio_only=True)
        previous = self.codec.currentData()
        self.codec.blockSignals(True)
        self.codec.clear()
        for c in items:
            self.codec.addItem(c.label, c.key)
        if not items:
            self.codec.addItem("Not available", None)
        self.codec.setCurrentIndex(max(0, self.codec.findData(previous)))
        self.codec.blockSignals(False)
        self._update_bitrate_state()

    def _update_bitrate_state(self) -> None:
        key = self.codec.currentData()
        lossless = key is not None and conv.AUDIO_CODECS[key].lossless
        self.bitrate.setEnabled(not lossless)
        self.bitrate.setToolTip("Lossless formats have no bitrate setting." if lossless else "")

    def set_default_quality(self, key: str) -> None:
        select_data(self.bitrate, {"max": 256, "high": 192, "balanced": 128, "small": 96}.get(key, 128))

    def target_choices(self) -> list[tuple[str, str]]:
        return [(f.upper(), f) for f in conv.AUDIO_FORMATS]

    def default_target(self) -> str:
        return self.fmt.currentData()

    def apply_options(self, data: dict, edits: bool = True) -> None:
        o = presets_mod.options_from_dict("audio", data)
        select_data(self.fmt, o.fmt)
        self._populate_codecs()
        select_data(self.codec, o.codec); select_data(self.bitrate, o.bitrate_k)
        select_data(self.sample_rate, o.sample_rate); select_data(self.channels, o.channels)
        if edits:
            self.trim.apply(o)
        self.refresh_targets()

    def validate(self) -> str | None:
        if self.codec.currentData() is None:
            return "Your FFmpeg build has no encoder for this audio format. Choose another format."
        return first_error(self.trim)

    def _preset_options(self) -> conv.AudioOptions:
        return conv.without_edits(self.make_options())

    def _edit_fields(self) -> dict:
        try:
            return self.trim.fields()
        except ValueError:  # reported by validate()
            return {"trim_start": None, "trim_end": None}

    def make_options(self, target: str | None = None) -> conv.AudioOptions:
        o = conv.AudioOptions(fmt=self.fmt.currentData(), codec=self.codec.currentData(),
                                 bitrate_k=self.bitrate.currentData(),
                                 sample_rate=self.sample_rate.currentData(),
                                 channels=self.channels.currentData(), **self._edit_fields())
        if target and target != o.fmt:
            o = conv.adapt_audio_options(o, target, self._encoders)
        return o
