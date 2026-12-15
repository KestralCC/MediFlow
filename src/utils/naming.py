"""Batch renaming: safe file-name patterns such as 'Holiday_{n:03}'."""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

TOKEN = re.compile(r"\{(name|date|ext|n)(?::(\d{1,2}))?\}")
TOKEN_HELP = "{name} original name, {n} or {n:03} counter, {date} file date, {ext} original extension"
_ILLEGAL = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def check_pattern(pattern: str) -> str | None:
    """Error text if the pattern is not valid, else None. An empty pattern means 'keep the name'."""
    for m in TOKEN.finditer(pattern):
        if m.group(2) and m.group(1) != "n":
            return "Only the {n} counter accepts a width, e.g. {n:03}."
    if "{" in TOKEN.sub("", pattern) or "}" in TOKEN.sub("", pattern):
        return "Use only these tokens: " + TOKEN_HELP + "."
    return None


def sanitize_filename(text: str) -> str:
    text = _ILLEGAL.sub("_", text).strip().rstrip(". ")
    if text.split(".")[0].upper() in _RESERVED:
        text = "_" + text
    return text[:150]


def render_name(pattern: str, source: Path, number: int) -> str:
    """Stem for `source` according to `pattern` (the original stem if the pattern is empty/invalid)."""
    if not pattern.strip() or check_pattern(pattern):
        return source.stem
    try:
        date = datetime.fromtimestamp(source.stat().st_mtime).strftime("%Y-%m-%d")
    except OSError:
        date = datetime.now().strftime("%Y-%m-%d")

    def replace(m: re.Match) -> str:
        key, width = m.group(1), m.group(2)
        if key == "name":
            return source.stem
        if key == "date":
            return date
        if key == "ext":
            return source.suffix.lstrip(".").lower()
        return f"{number:0{int(width)}d}" if width else str(number)

    return sanitize_filename(TOKEN.sub(replace, pattern)) or sanitize_filename(source.stem) or "file"
