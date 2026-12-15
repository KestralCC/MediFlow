"""Application settings, persisted in the SQLite database."""
from __future__ import annotations

import json
import logging
from pathlib import Path

from src.database.database import Database
from src.utils.paths import APP_NAME, user_data_dir  # noqa: F401  (re-exported)

log = logging.getLogger("mediflow.settings")

DEFAULTS: dict = {
    "theme": "dark",
    "language": "en",
    "output_dir": "",            # "" = same folder as each source file
    "default_quality": "balanced",  # max | high | balanced | small
    "ffmpeg_path": "",           # "" = auto-detect
    "ffprobe_path": "",
    "hwaccel": "none",           # none | nvenc | qsv | amf
    "filename_mode": "number",   # number: "name (1).ext" | suffix: "name_converted.ext"
    "history_limit": 500,        # 0 = unlimited
}


class Settings:
    def __init__(self, source: Database | Path | str | None = None) -> None:
        self.db = source if isinstance(source, Database) else Database(source)
        self._data: dict = dict(DEFAULTS)
        if source is None:
            self._migrate_legacy_json()
        stored = self.db.all_settings()
        self._data.update({k: v for k, v in stored.items() if k in DEFAULTS})

    def _migrate_legacy_json(self) -> None:
        """Import settings written by version 0.1 (JSON file), once."""
        legacy = user_data_dir() / "settings.json"
        if not legacy.is_file():
            return
        try:
            data = json.loads(legacy.read_text(encoding="utf-8"))
            for key, value in (data if isinstance(data, dict) else {}).items():
                if key in DEFAULTS and key not in self.db.all_settings():
                    self.db.set_setting(key, value)
            legacy.rename(legacy.with_suffix(".json.migrated"))
        except (OSError, json.JSONDecodeError):
            log.warning("Legacy settings file could not be migrated", exc_info=True)

    def get(self, key: str):
        return self._data.get(key, DEFAULTS.get(key))

    def set(self, key: str, value) -> None:
        """Persist a setting. Raises sqlite3.Error if it cannot be saved."""
        self.db.set_setting(key, value)
        self._data[key] = value
