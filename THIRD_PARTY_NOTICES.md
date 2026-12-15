# Third-party notices

MediFlow itself is released under the MIT License (see `LICENSE`). It uses and may redistribute the
following components. This file is informational and is not legal advice; check the licenses
yourself before redistributing a build.

## FFmpeg and FFprobe (bundled executables)
- Project: https://ffmpeg.org — source code: https://ffmpeg.org/download.html
- MediFlow starts `ffmpeg` / `ffprobe` as **separate programs** through the command line. It does not
  link against FFmpeg libraries.
- License depends on the build you bundle:
  - **LGPL v2.1+ build** — no GPL components. It does **not** contain the libx264 / libx265 software
    encoders, so H.264/H.265 are only available through hardware encoders.
  - **GPL v3 build** (default of `tools/fetch_ffmpeg.ps1`) — includes libx264 and libx265 (GPL).
- When you redistribute FFmpeg you must: ship the FFmpeg license text (the build script copies
  `LICENSE.txt` next to the executables), state that FFmpeg is used, and make the corresponding source
  available (the script writes `FFMPEG-SOURCE.txt` with the download URL and build information;
  builds come from https://github.com/BtbN/FFmpeg-Builds, which publishes build scripts and patches).
- Some codecs are covered by patents in some countries; this is outside the scope of this file.
- Users can replace the bundled FFmpeg: put another `ffmpeg.exe`/`ffprobe.exe` in the `ffmpeg` folder or
  choose them in **Settings → FFmpeg**.

## Qt for Python (PySide6) / Qt
- LGPL v3 (and commercial). https://doc.qt.io/qtforpython/ — Qt source: https://code.qt.io
- Used as dynamically loaded libraries (PyInstaller one-folder build), so users can replace them.

## pillow-heif (HEIC/HEIF reading)
- BSD-3-Clause. https://github.com/bigcat88/pillow_heif — the wheels bundle libheif (LGPL v3) and codec
  libraries (e.g. libde265 LGPL, and an x265 encoder that is GPL). MediFlow only uses it to **read**
  HEIC/HEIF photos; it does not offer HEIC output. If you need a build without GPL components, remove
  `pillow-heif` from `requirements.txt`: HEIC files are then reported as unsupported, everything else works.

## Pillow
- HPND license. https://python-pillow.org

## Python
- PSF License. https://docs.python.org/3/license.html

## PyInstaller (build tool)
- GPL v2+ with a special exception that allows the produced executables to be distributed under any
  license. https://pyinstaller.org

## Inno Setup (optional installer builder)
- Inno Setup license. https://jrsoftware.org/isinfo.php
