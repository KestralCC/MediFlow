<h1 align="center">MediFlow</h1>

<p align="center">
  <img src="https://github.com/user-attachments/assets/ef1eabdd-09c0-46a5-aff2-28c9c9522e1a" alt="MediFlow Logo" width="160">
</p>

<h3 align="center">Convert and compress video, audio and images, right on your own PC.</h3>

<p align="center">
  A free desktop app that converts and compresses your media: add many files to a queue, pick a format or a preset, trim and crop if you need to, and get the result without uploading anything anywhere.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Platform-Windows-0078D6?logo=windows&logoColor=white" alt="Windows">
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/Powered%20by-FFmpeg-007808?logo=ffmpeg&logoColor=white" alt="FFmpeg">
  <img src="https://img.shields.io/badge/License-MIT-blue" alt="MIT License">
  <img src="https://img.shields.io/badge/Status-Active-brightgreen" alt="Status">
</p>

---

## Overview

**MediFlow** is a desktop app built with Python and Qt, designed to make converting and compressing media quick, simple and safe for your files.

You add your files, choose the output format or a preset, and MediFlow does the work in the background while you keep using the window. Then you open the output folder.

Everything runs on your computer. No uploads, no accounts, no watermarks, no daily limits.

## Features

- **Video, audio and images** – MP4, MKV, AVI, MOV, WEBM, WMV and MPEG; MP3, WAV, FLAC, AAC, OGG, M4A, OPUS and WMA; PNG, JPG, WEBP, BMP, TIFF and AVIF.
- **Conversion queue** – Add many files, choose a different output format for each one, and follow per-file and overall progress. Cancel at any time.
- **Compression** – Maximum, High, Balanced, Small and Custom presets, with the original size, a rough estimate and the real final size. Results that are not smaller are flagged.
- **Presets** – YouTube 1080p, YouTube 4K, High Quality, Balanced, Small File Size, Social Media and Audio High Quality, plus your own.
- **Edit** – Trim video and audio, crop by aspect ratio or custom area, rotate and flip, for videos and images.
- **Tools** – Video to GIF, frame extraction (PNG, JPG or WEBP) and merging several videos into one.
- **Images from your phone** – HEIC/HEIF (iPhone) input and AVIF, with options to keep, strip GPS only, or strip all metadata.
- **Batch renaming** – Patterns like `Holiday_{n:03}`, with a live preview and no overwriting.
- **Metadata and history** – A metadata panel, plus a history with search where you can reuse past settings.
- **Hardware encoding** – Optional NVENC, Quick Sync and AMF, with automatic fallback to software.
- **Safe by design** – Originals are never modified and existing files are never overwritten: a taken name becomes `name (1).ext`.
- **Multilingual interface** – English and Italian, with light and dark theme.

## Tools

Open the **Tools** section to find:

- **Video to GIF** – Size, frame rate, colors, dithering, loop and trim.
- **Extract frames** – Every N seconds, one frame at a time, or every frame.
- **Merge videos** – Clips are re-encoded; mixed sizes and frame rates are fitted, and clips without sound get silence.

## Components

| Component | Purpose |
|---|---|
| FFmpeg / FFprobe | Video and audio conversion, and reading media information |
| Pillow | Image conversion and editing |
| pillow-heif | Reading HEIC/HEIF photos |
| PySide6 (Qt) | The user interface |
| SQLite | History and settings |

Release builds already include FFmpeg. If you use MediFlow without a bundled FFmpeg, install it and add it to your `PATH`, or choose `ffmpeg.exe` and `ffprobe.exe` in **Settings → FFmpeg**.

### Privacy

- No account needed.
- No cloud service: every conversion runs locally.
- Nothing is uploaded, and no internet connection is needed to use the app.

### Your data

Your data lives in `%APPDATA%\MediFlow` and is kept when you uninstall:

| File | Contents |
|---|---|
| `mediflow.db` | History and settings |
| `presets.json` | Your custom presets |
| `mediflow.log` | Diagnostic log |

## Requirements

MediFlow is designed for:

- Windows 10
- Windows 11

A GPU with hardware encoding is optional: it can make video conversion faster, but everything also works on the CPU.

For running from source:

- Python 3.12
- [FFmpeg](https://ffmpeg.org/download.html)

## Installation

### Windows Installer

Download the latest MediFlow installer from the [GitHub Releases](../../releases) page.

1. Download the latest installer (`MediFlow-Setup-x.y.z.exe`), or the portable `.zip` if you prefer not to install.
2. Run the `.exe` installer and follow the instructions. No administrator rights are needed by default.
3. Launch MediFlow and add your first files.

### Running from Source

Download or clone the repository, then open a terminal in the `MediFlow` folder.

Create a virtual environment:

```bash
python -m venv .venv
```

Activate it:

```powershell
.venv\Scripts\activate
```

On macOS / Linux: `source .venv/bin/activate`

Install FFmpeg:

| System | Command |
|---|---|
| Windows | `winget install ffmpeg` |
| macOS | `brew install ffmpeg` |
| Linux (Debian/Ubuntu) | `sudo apt install ffmpeg` |

Install dependencies:

```bash
pip install -r requirements.txt
```

Run the application:

```bash
python main.py
```

To run the tests, install `requirements-dev.txt` and run `python -m pytest`. Tests that need FFmpeg are skipped automatically when it is not installed.

## Status

MediFlow is developed and used on **Windows**. The test suite also runs on Linux, but the app itself has only been verified on Windows. If you try it elsewhere, please open an issue and tell me what breaks.

## Contributing

MediFlow is an independent project developed as a personal software project.

Suggestions, bug reports, and improvements are welcome.

If you encounter an issue, open a GitHub Issue with your operating system, the version of MediFlow, and what you did before the error. A screenshot or the error message helps a lot. Diagnostics are saved in `mediflow.log`.

## License

MediFlow is released under the MIT license, see the [LICENSE](LICENSE) file. The version history is in the [CHANGELOG](CHANGELOG.md).

It relies on software by other authors, each with its own license:

- PySide6 (Qt, LGPL), Pillow and pillow-heif
- FFmpeg, which is included in release builds under its own license; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for details
- Some codecs are covered by patents in some countries: check the rules that apply to you

---

<p align="center">
  <strong>MediFlow</strong>
</p>
