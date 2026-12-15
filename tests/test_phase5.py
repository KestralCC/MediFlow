"""Release hygiene: packaging files agree with each other, and bulk operations stay fast."""
import re
import time
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from src.version import __version__

ROOT = Path(__file__).resolve().parents[1]


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def test_version_is_consistent_everywhere():
    assert re.search(rf"^## {re.escape(__version__)}\b", read("CHANGELOG.md"), re.M)
    assert f'#define MyAppVersion "{__version__}"' in read("installer/mediflow.iss")


def test_packaging_files_exist_and_reference_each_other():
    for name in ("LICENSE", "THIRD_PARTY_NOTICES.md", "README.md", "mediflow.spec", "build_windows.ps1",
                 "tools/fetch_ffmpeg.ps1", "installer/mediflow.iss", ".github/workflows/build.yml",
                 "assets/icons/mediflow.ico", "assets/icons/mediflow.png", "requirements.txt"):
        assert (ROOT / name).is_file(), name
    spec = read("mediflow.spec")
    assert "console=False" in spec and "mediflow.ico" in spec and "upx=False" in spec
    assert "THIRD_PARTY_NOTICES.md" in spec and '"ffmpeg"' in spec
    assert "dist\\MediFlow" in read("installer/mediflow.iss")
    assert "mediflow.spec" in read("build_windows.ps1") and "--selftest" in read("build_windows.ps1")
    assert "build_windows.ps1" in read(".github/workflows/build.yml")


def test_runtime_requirements_are_minimal():
    reqs = {re.split(r"[<>=]", line)[0].strip().lower() for line in read("requirements.txt").splitlines()
            if line.strip() and not line.startswith("#")}
    assert reqs == {"pyside6", "pillow", "pillow-heif"}


def test_icon_is_a_valid_multisize_ico():
    from PIL import Image
    with Image.open(ROOT / "assets/icons/mediflow.ico") as ico:
        assert {256, 32, 16} <= {s[0] for s in ico.info.get("sizes", [])}


def test_bulk_add_stays_fast(tmp_path):
    from PIL import Image
    from src.core.presets import PresetStore
    from src.ui.image_page import ImagePage
    app = QApplication.instance() or QApplication([])
    files = []
    for i in range(300):
        p = tmp_path / f"{i}.png"; Image.new("RGB", (4, 4)).save(p); files.append(str(p))
    page = ImagePage()
    t = time.perf_counter()
    assert page.add_files(files) == 300
    page.refresh_targets()
    assert time.perf_counter() - t < 5
