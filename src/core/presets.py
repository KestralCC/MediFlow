"""Built-in and user-defined conversion presets."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from src.core.converter import AudioOptions, VideoOptions
from src.utils.paths import user_data_dir


@dataclass(frozen=True)
class Preset:
    name: str
    kind: str  # "video" | "audio"
    options: dict
    builtin: bool = False


def _v(**kw) -> dict:
    return asdict(VideoOptions(**kw))


BUILTIN_PRESETS = [
    Preset("YouTube 1080p", "video", _v(height=1080, quality=80, audio_bitrate_k=192), True),
    Preset("YouTube 4K", "video", _v(height=2160, quality=85, audio_bitrate_k=192), True),
    Preset("High Quality", "video", _v(quality=92, audio_bitrate_k=256), True),
    Preset("Balanced", "video", _v(quality=65, audio_bitrate_k=160), True),
    Preset("Small File Size", "video", _v(height=720, quality=35, audio_bitrate_k=96), True),
    Preset("Social Media", "video", _v(height=1080, fps=30, quality=70, audio_bitrate_k=128), True),
    Preset("Audio High Quality", "audio", asdict(AudioOptions(fmt="flac", codec="flac")), True),
]


def options_from_dict(kind: str, data: dict):
    cls = VideoOptions if kind == "video" else AudioOptions
    names = {f.name for f in fields(cls)}
    return cls(**{k: v for k, v in data.items() if k in names})


class PresetStore:
    def __init__(self, path: Path | None = None) -> None:
        self._path = path or (user_data_dir() / "presets.json")
        self._custom: list[Preset] = []
        self._load()

    def _load(self) -> None:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        for entry in raw if isinstance(raw, list) else []:
            if (isinstance(entry, dict) and isinstance(entry.get("name"), str)
                    and entry.get("kind") in ("video", "audio") and isinstance(entry.get("options"), dict)):
                self._custom.append(Preset(entry["name"], entry["kind"], entry["options"]))

    def _save(self) -> None:
        data = [{"name": p.name, "kind": p.kind, "options": p.options} for p in self._custom]
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        tmp.replace(self._path)

    def builtin(self, kind: str) -> list[Preset]:
        return [p for p in BUILTIN_PRESETS if p.kind == kind]

    def custom(self, kind: str) -> list[Preset]:
        return [p for p in self._custom if p.kind == kind]

    def add(self, name: str, kind: str, options) -> Preset:
        name = name.strip()
        if not name:
            raise ValueError("Please enter a name for the preset.")
        if any(p.name.lower() == name.lower() for p in self.builtin(kind)):
            raise ValueError("This name is used by a built-in preset. Choose another name.")
        preset = Preset(name, kind, asdict(options))
        self._custom = [p for p in self._custom
                        if not (p.kind == kind and p.name.lower() == name.lower())] + [preset]
        self._save()
        return preset

    def delete(self, name: str, kind: str) -> bool:
        before = len(self._custom)
        self._custom = [p for p in self._custom if not (p.kind == kind and p.name == name)]
        if len(self._custom) != before:
            self._save()
            return True
        return False
