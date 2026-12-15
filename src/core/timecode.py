"""Parsing and formatting of time values such as '90', '1:30' or '01:02:03.5'."""
from __future__ import annotations

import re

_PART = re.compile(r"^\d+(\.\d+)?$")


def parse_timecode(text: str) -> float | None:
    """'' -> None. Accepts seconds, mm:ss or hh:mm:ss (decimals allowed). Raises ValueError."""
    t = text.strip().replace(",", ".")
    if not t:
        return None
    parts = t.split(":")
    if len(parts) > 3 or not all(_PART.match(p) for p in parts):
        raise ValueError(f"Invalid time: {text!r}. Use seconds, mm:ss or hh:mm:ss.")
    nums = [float(p) for p in parts]
    if len(nums) > 1 and any(n >= 60 for n in nums[1:]):
        raise ValueError(f"Invalid time: {text!r}. Minutes and seconds must be below 60.")
    total = 0.0
    for n in nums:
        total = total * 60 + n
    return total


def format_timecode(seconds: float | None) -> str:
    if seconds is None:
        return ""
    whole = int(seconds)
    frac = seconds - whole
    h, rem = divmod(whole, 3600)
    m, s = divmod(rem, 60)
    tail = f"{frac:.1f}"[1:] if frac >= 0.05 else ""
    return f"{h}:{m:02d}:{s:02d}{tail}" if h else f"{m}:{s:02d}{tail}"
