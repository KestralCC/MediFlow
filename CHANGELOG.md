# Changelog

## 1.1.1
- New application icon (two conversion arrows around a play button) with a simplified mark for small
  sizes; ICO contains 16–256 px images rendered one by one. The logo also appears in the sidebar and in
  *About*. Regenerate with `python tools/make_icon.py`.

## 1.1.0
### New
- **Trim, crop and rotate**: trim video and audio by start/end time; crop videos and images (aspect ratio
  centered, or a custom area); rotate 90/180/270 degrees and flip horizontally/vertically. A crop is
  checked against the size the picture is *displayed* at (phone videos with rotation metadata included).
- **Tools** section: video to GIF (size, frame rate, colors, dithering, loop, trim), frame extraction
  (every N seconds, one frame at a time, or every frame, as PNG/JPG/WEBP) and merging several videos
  (re-encoded; mixed sizes and frame rates are fitted, clips without sound get silence).
- **Images**: HEIC/HEIF input (iPhone photos), AVIF input and output, metadata options (keep EXIF,
  remove GPS location only, remove everything), crop/rotate/flip.
- **Batch renaming** for every converter: patterns such as `Holiday_{n:03}` with `{name}`, `{n}`, `{date}`,
  `{ext}`, live preview, never overwrites.
- The settings column of every converter now scrolls, so long option lists fit small windows.
### Fixed
- EXIF orientation of phone photos is now applied before the EXIF is copied (no double rotation).
- Phone videos with rotation metadata report their displayed size in the metadata panel.

## 1.0.0
### Release
- PyInstaller one-folder build (`mediflow.spec`), `build_windows.ps1`, optional Inno Setup installer
  (`installer/mediflow.iss`), GitHub Actions workflow for tests, build and release.
- `--selftest` start-up option used to smoke-test the packaged executable.
- Application icon, MIT license, third-party notices, documentation.
### Application features (phase 4)
- Conversion history in SQLite: search, open output location, reuse settings, delete, clear, size limit.
- Settings (also in SQLite): theme, language (English/Italian), default output folder, default quality,
  FFmpeg/FFprobe paths, hardware acceleration (NVENC / Quick Sync / AMF with automatic software
  fallback), file-name handling, history management.
- Metadata panel (FFprobe / Pillow), read on a background thread.
- Unhandled exceptions are logged and shown to the user; corrupt database files are set aside, not lost.
### Advanced features (phase 3)
- Per-file output format in the queue, built-in and custom presets, compression with quality presets,
  rough size estimates and the real final size; outputs that are not smaller are flagged.
### Core conversion (phase 2)
- FFmpeg/FFprobe integration, video / audio / image conversion, background worker, progress and
  cancellation, friendly error messages, originals never overwritten.
### Foundation (phase 1)
- PySide6 shell, sidebar navigation, dark and light themes, home dashboard.
