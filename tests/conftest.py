import os
import subprocess

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from src.core.ffmpeg import find_executable


@pytest.fixture(scope="session")
def ffmpeg_path():
    path = find_executable("ffmpeg")
    if not path or not find_executable("ffprobe"):
        pytest.skip("ffmpeg/ffprobe not installed")
    return path


@pytest.fixture(scope="session")
def sample_video(tmp_path_factory, ffmpeg_path):
    out = tmp_path_factory.mktemp("media") / "sample.mp4"
    subprocess.run([ffmpeg_path, "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=25:duration=2",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-c:v", "mpeg4", "-c:a", "aac",
                    "-shortest", str(out)], check=True)
    return out
