"""FFmpeg process management: discovery, encoder detection and safe execution."""
from __future__ import annotations

import collections
import re
import shutil
import subprocess
import sys
import threading
from functools import lru_cache
from pathlib import Path
from typing import Callable

from src.core.errors import (ConversionCancelled, ConversionFailed, ExecutableNotFound,
                             friendly_error)

CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
_EXE_SUFFIX = ".exe" if sys.platform == "win32" else ""


def _bundled_dirs() -> list[Path]:
    dirs: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)  # PyInstaller one-file / one-dir bundle
    if meipass:
        dirs.append(Path(meipass) / "ffmpeg")
    if getattr(sys, "frozen", False):
        dirs.append(Path(sys.executable).parent / "ffmpeg")
    dirs.append(Path(__file__).resolve().parents[2] / "ffmpeg")  # development: ./ffmpeg
    return dirs


_CUSTOM: dict[str, str] = {}


def set_custom_paths(ffmpeg: str | None, ffprobe: str | None) -> None:
    """Paths chosen in Settings. An empty value means automatic detection."""
    _CUSTOM["ffmpeg"] = ffmpeg or ""
    _CUSTOM["ffprobe"] = ffprobe or ""


def verify_executable(path: str) -> str | None:
    """Run `path -version`. Returns the first output line, or None if it does not work."""
    try:
        out = subprocess.run([path, "-version"], capture_output=True, text=True, timeout=15,
                             encoding="utf-8", errors="replace", creationflags=CREATE_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return None
    first = out.stdout.splitlines()[0] if out.stdout else ""
    return first if out.returncode == 0 and ("ffmpeg" in first or "ffprobe" in first) else None


def find_executable(name: str, custom: str | None = None) -> str | None:
    """Locate ffmpeg/ffprobe: configured path, then bundled copy, then PATH."""
    if custom is None:
        custom = _CUSTOM.get(name) or None
    if custom:
        p = Path(custom)
        if p.is_dir():
            p = p / (name + _EXE_SUFFIX)
        return str(p) if p.is_file() else None
    for directory in _bundled_dirs():
        candidate = directory / (name + _EXE_SUFFIX)
        if candidate.is_file():
            return str(candidate)
    return shutil.which(name)


def require_executable(name: str, custom: str | None = None) -> str:
    found = find_executable(name, custom)
    if not found:
        raise ExecutableNotFound(
            f"{name} was not found. Install FFmpeg or place it in the MediFlow 'ffmpeg' folder.")
    return found


@lru_cache(maxsize=8)
def available_encoders(ffmpeg: str) -> frozenset[str]:
    """Names of all encoders supported by this FFmpeg build."""
    try:
        out = subprocess.run([ffmpeg, "-hide_banner", "-encoders"], capture_output=True,
                             text=True, encoding="utf-8", errors="replace", timeout=20,
                             creationflags=CREATE_NO_WINDOW).stdout
    except (OSError, subprocess.SubprocessError):
        return frozenset()
    names = set()
    for line in out.splitlines():
        m = re.match(r"^ ([VAS][.\w]{5}) (\S+)", line)
        if m and m.group(2) != "=":
            names.add(m.group(2))
    return frozenset(names)


def _terminate(proc: subprocess.Popen) -> None:
    try:
        proc.terminate()
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        proc.kill()
    except OSError:
        pass


def run_ffmpeg(ffmpeg: str, args: list[str], *, duration: float | None = None,
               on_progress: Callable[[int], None] | None = None,
               cancel: threading.Event | None = None) -> None:
    """Run FFmpeg with an argument list (never a shell string).

    Progress comes from FFmpeg's `-progress pipe:1` output. Raises ConversionCancelled
    if `cancel` is set, ConversionFailed (with stderr details) on a non-zero exit.
    """
    cancel = cancel or threading.Event()
    cmd = [ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error",
           "-progress", "pipe:1", "-nostats", "-y", *args]
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, encoding="utf-8", errors="replace",
                                creationflags=CREATE_NO_WINDOW)
    except FileNotFoundError as exc:
        raise ExecutableNotFound(f"FFmpeg could not be started: {exc}") from exc
    except OSError as exc:
        raise ConversionFailed(f"FFmpeg could not be started: {exc.strerror or exc}") from exc

    stderr_tail: collections.deque[str] = collections.deque(maxlen=80)

    def drain_stderr() -> None:
        for line in proc.stderr:  # type: ignore[union-attr]
            stderr_tail.append(line.rstrip())

    done = threading.Event()

    def watch_cancel() -> None:
        while not done.is_set():
            if cancel.wait(0.1):
                _terminate(proc)
                return

    threads = [threading.Thread(target=drain_stderr, daemon=True),
              threading.Thread(target=watch_cancel, daemon=True)]
    for t in threads:
        t.start()

    last_pct = -1
    try:
        for line in proc.stdout:  # type: ignore[union-attr]
            key, _, value = line.strip().partition("=")
            if key in ("out_time_us", "out_time_ms") and duration and on_progress:
                try:
                    seconds = int(value) / 1_000_000
                except ValueError:
                    continue
                pct = max(0, min(99, int(seconds / duration * 100)))
                if pct != last_pct:
                    last_pct = pct
                    on_progress(pct)
        proc.wait()
    finally:
        done.set()
        for t in threads:
            t.join(timeout=2)

    if cancel.is_set():
        raise ConversionCancelled("Cancelled")
    if proc.returncode != 0:
        details = "\n".join(stderr_tail)
        raise ConversionFailed(friendly_error(details), details)
