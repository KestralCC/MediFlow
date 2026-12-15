"""Filesystem locations (user data, bundled resources)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "MediFlow"


def user_data_dir() -> Path:
    """Return (and create) the per-user data directory."""
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    else:  # development convenience on other platforms
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    path = base / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def resource_path(relative: str) -> Path:
    """Path of a bundled resource, in development and inside a PyInstaller build."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    return base / relative
