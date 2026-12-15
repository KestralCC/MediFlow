"""Panel showing FFprobe metadata of the selected file."""
from __future__ import annotations

from PySide6.QtWidgets import QFrame, QGridLayout, QLabel, QSizePolicy, QVBoxLayout

from src.core.ffprobe import MediaInfo
from src.utils.file_utils import human_size
from src.utils.i18n import tr

FIELDS = [("Filename", "filename"), ("Format", "format"), ("Duration", "duration"),
          ("Resolution", "resolution"), ("Frame rate", "fps"), ("Video codec", "vcodec"),
          ("Audio codec", "acodec"), ("Bitrate", "bitrate"), ("File size", "size")]
DASH = "—"


def format_duration(seconds: float | None) -> str:
    if not seconds:
        return DASH
    total = int(round(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _format_name(info: MediaInfo) -> str:
    """FFprobe reports container families ("mov,mp4,m4a,..."); prefer the file's own extension."""
    if not info.format_name:
        return DASH
    names = info.format_name.lower().split(",")
    ext = info.filename.rsplit(".", 1)[-1].lower() if "." in info.filename else ""
    if ext in names or (ext in ("mkv", "mka", "webm") and "matroska" in names):
        return ext.upper()
    return names[0].upper()


def describe(info: MediaInfo) -> dict[str, str]:
    return {
        "filename": info.filename,
        "format": _format_name(info),
        "duration": format_duration(info.duration),
        "resolution": info.resolution or DASH,
        "fps": f"{info.fps:.2f}".rstrip("0").rstrip(".") + " fps" if info.fps else DASH,
        "vcodec": info.video_codec or DASH,
        "acodec": info.audio_codec or DASH,
        "bitrate": f"{round(info.bit_rate / 1000)} kb/s" if info.bit_rate else DASH,
        "size": human_size(info.size) if info.size else DASH,
    }


class MetadataPanel(QFrame):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("Card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(6)
        head = QLabel("File information")
        head.setObjectName("CardTitle")
        self.message = QLabel()
        self.message.setObjectName("Muted")
        self.message.setWordWrap(True)
        lay.addWidget(head)
        lay.addWidget(self.message)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(4)
        self._values: dict[str, QLabel] = {}
        self._grid_widgets: list[QLabel] = []
        for i, (caption, key) in enumerate(FIELDS):
            r, c = divmod(i, 3)
            cap = QLabel(caption)
            cap.setObjectName("Muted")
            val = QLabel(DASH)
            val.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)  # long names are cut
            grid.addWidget(cap, r * 2, c)
            grid.addWidget(val, r * 2 + 1, c)
            self._values[key] = val
            self._grid_widgets += [cap, val]
        for c in range(3):
            grid.setColumnStretch(c, 1)
        lay.addLayout(grid)
        self.show_message("Select a file to see its details.")

    def show_message(self, text: str, error: bool = False) -> None:
        self.message.setObjectName("Bad" if error else "Muted")
        self.message.style().unpolish(self.message)
        self.message.style().polish(self.message)
        self.message.setText(tr(text))
        self.message.show()
        for w in self._grid_widgets:
            w.hide()

    def show_result(self, payload: MediaInfo | str) -> None:
        if isinstance(payload, str):
            self.show_message(payload, error=True)
            return
        self.message.hide()
        for w in self._grid_widgets:
            w.show()
        for key, text in describe(payload).items():
            self._values[key].setText(text)
            self._values[key].setToolTip(text)
