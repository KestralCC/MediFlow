# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for MediFlow (one-folder build; the installer packages the folder).
# Build with:  pyinstaller --noconfirm --clean mediflow.spec
from pathlib import Path

root = Path(SPECPATH)
datas = [(str(root / "assets"), "assets")]

# FFmpeg is bundled only if it was fetched into ./ffmpeg (see tools/fetch_ffmpeg.ps1).
# The folder also carries FFmpeg's license text and source information.
ffmpeg_dir = root / "ffmpeg"
if ffmpeg_dir.is_dir() and any(ffmpeg_dir.iterdir()):
    datas.append((str(ffmpeg_dir), "ffmpeg"))
datas += [(str(root / "LICENSE"), "."), (str(root / "THIRD_PARTY_NOTICES.md"), ".")]

a = Analysis(
    ["main.py"],
    pathex=[str(root)],
    datas=datas,
    hiddenimports=[],
    excludes=["tkinter", "unittest", "pytest", "numpy", "pydoc_data",
              "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtQml",
              "PySide6.QtQuick", "PySide6.Qt3DCore", "PySide6.QtMultimedia", "PySide6.QtNetwork"],
    noarchive=False,
)
# Drop Qt components MediFlow never uses (QML/Quick/PDF/Network, software OpenGL) to keep the build small.
_UNUSED = ("qt6quick", "qt6qml", "qt6pdf", "qt6network", "qt6virtualkeyboard", "opengl32sw")
a.binaries = [b for b in a.binaries if not any(x in b[0].lower() for x in _UNUSED)]

pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MediFlow",
    console=False,              # GUI application: no console window
    icon=str(root / "assets" / "icons" / "mediflow.ico"),
    upx=False,                  # UPX-packed executables trigger antivirus false positives
)
coll = COLLECT(exe, a.binaries, a.datas, name="MediFlow", upx=False)
