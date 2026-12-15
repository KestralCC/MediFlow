from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QFormLayout, QLabel

from src.core import compressor
from src.core import converter as conv
from src.core import ffmpeg as ff
from src.core.errors import ConversionFailed
from src.ui.converter_page import COL_SIZE, ConverterPage
from src.ui.video_page import quality_text
from src.ui.widgets import select_data, slider_row
from src.utils.file_utils import AUDIO_EXT, IMAGE_EXT, VIDEO_EXT, human_size, media_kind


class CompressionPage(ConverterPage):
    TITLE = "Compression"
    SUBTITLE = ("Reduce the size of videos, audio files and images. Files keep their format when "
                "possible and are saved with a “_compressed” suffix; originals are never modified.")
    KIND = "mixed"
    START_TEXT = "Start compression"
    ACCEPT_EXT = frozenset(VIDEO_EXT | AUDIO_EXT | IMAGE_EXT)

    def build_options(self, form: QFormLayout) -> None:
        self.preset = QComboBox()
        for key, (label, *_rest) in compressor.PRESETS.items():
            self.preset.addItem(label, key)
        self.preset.addItem("Custom", compressor.CUSTOM)
        self.preset.setCurrentIndex(self.preset.findData("balanced"))
        quality_box, self.quality = slider_row(0, 100, 60, quality_text)
        self.quality.setEnabled(False)
        note = QLabel("Compression is lossy. Already well-compressed files may come out larger; "
                      "MediFlow flags those files instead of promising a smaller result. "
                      "Estimates are rough; the final size is shown when each file is done.")
        note.setObjectName("Muted")
        note.setWordWrap(True)
        form.addRow("Preset", self.preset)
        form.addRow("Quality", quality_box)
        form.addRow(note)
        self.preset.currentIndexChanged.connect(self._on_change)
        self.quality.valueChanged.connect(lambda _v: self.refresh_targets())

    def set_default_quality(self, key: str) -> None:
        select_data(self.preset, key)

    def _on_change(self) -> None:
        self.quality.setEnabled(self.preset.currentData() == compressor.CUSTOM)
        self.refresh_targets()

    def _encoders(self) -> frozenset[str]:
        path = ff.find_executable("ffmpeg")
        return ff.available_encoders(path) if path else frozenset()

    def _plan(self, row: int) -> compressor.Plan:
        return compressor.plan(self._files[row], self.preset.currentData(), self.quality.value(),
                               self._encoders())

    def target_text(self, path: Path) -> str:
        try:
            return compressor.plan(path, self.preset.currentData(), self.quality.value(),
                                   self._encoders()).ext.upper()
        except ConversionFailed:
            return "?"

    def size_text_pending(self, row: int) -> str:
        orig = self.table.item(row, COL_SIZE).data(Qt.UserRole)
        try:
            est = compressor.estimate_size(self._files[row].stat().st_size, self._files[row], self._plan(row))
        except (ConversionFailed, OSError):
            est = None
        return f"{orig} → ≈{human_size(est)} (est.)" if est else orig

    def validate(self) -> str | None:
        for row, state in enumerate(self._state):
            if state != "done":
                try:
                    self._plan(row)
                except ConversionFailed as exc:
                    return f"{self._files[row].name}: {exc}"
        return None

    def needs_ffmpeg(self, rows: list[int]) -> bool:
        return any(media_kind(self._files[r]) != "image" for r in rows)

    def job_for_row(self, row: int) -> conv.Job:
        p = self._plan(row)
        return conv.Job(p.kind, self._files[row], self._output_dir, p.options, suffix="_compressed")

    def _sizes(self, row: int, out: Path) -> tuple[int, int]:
        return self._files[row].stat().st_size, out.stat().st_size

    def size_text_done(self, row: int, out: Path) -> str:
        try:
            orig, new = self._sizes(row, out)
        except OSError:
            return self.table.item(row, COL_SIZE).data(Qt.UserRole)
        pct = round((new - orig) / orig * 100) if orig else 0
        return f"{human_size(orig)} → {human_size(new)} ({pct:+d}%)"

    def done_status(self, row: int, out: Path) -> str:
        try:
            orig, new = self._sizes(row, out)
        except OSError:
            return "Done"
        return "Larger" if new >= orig else "Done"
