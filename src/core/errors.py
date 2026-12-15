"""Exceptions and translation of low-level errors into user-friendly messages."""
from __future__ import annotations

import errno
import re


class FFmpegError(Exception):
    """Base class for all conversion-related errors."""


class ExecutableNotFound(FFmpegError):
    pass


class InvalidMedia(FFmpegError):
    pass


class ConversionFailed(FFmpegError):
    def __init__(self, message: str, details: str = "") -> None:
        super().__init__(message)
        self.details = details


class ConversionCancelled(FFmpegError):
    pass


_PATTERNS = [
    (r"No space left on device",
     "There is not enough free disk space on the output drive."),
    (r"Permission denied|Access is denied",
     "Permission denied: MediFlow cannot read the input or write to the output folder."),
    (r"Invalid data found when processing input|moov atom not found|"
     r"Could not find codec parameters|End of file",
     "The file is corrupted or is not a valid media file."),
    (r"Unknown encoder|Encoder .* not found|Unknown decoder|Decoder .* not found",
     "This FFmpeg build does not include the selected codec."),
    (r"codec not currently supported in container|Could not write header|"
     r"incompatible with output|Tag .* incompatible",
     "The selected codec is not compatible with the chosen output format."),
    (r"Stream map .* matches no streams|does not contain any stream",
     "The file does not contain the audio or video stream required for this conversion."),
    (r"No such file or directory|Error opening input",
     "The file could not be opened. It may have been moved or deleted."),
]


def friendly_error(stderr: str) -> str:
    for pattern, message in _PATTERNS:
        if re.search(pattern, stderr, re.IGNORECASE):
            return message
    lines = [ln.strip() for ln in stderr.splitlines() if ln.strip()]
    return f"FFmpeg reported an error: {lines[-1]}" if lines else "FFmpeg failed without a message."


def describe_oserror(exc: OSError) -> str:
    code = getattr(exc, "errno", None)
    if code == errno.ENOSPC:
        return "There is not enough free disk space on the output drive."
    if code in (errno.EACCES, errno.EPERM):
        return "Permission denied: check the access rights of the input file and output folder."
    if code == errno.ENOENT:
        return "The file or folder does not exist any more."
    return f"File system error: {exc.strerror or exc}"
