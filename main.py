"""MediFlow entry point."""
import logging
import sys
import threading

from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from src.core import ffmpeg as ff
from src.ui.main_window import VERSION, MainWindow
from src.utils.i18n import set_language, tr
from src.utils.paths import resource_path, user_data_dir
from src.utils.settings import Settings

log = logging.getLogger("mediflow")


def _setup_logging() -> str:
    path = ""
    try:
        path = str(user_data_dir() / "mediflow.log")
        logging.basicConfig(filename=path, level=logging.INFO,
                            format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    except OSError:
        pass  # logging is a diagnostic aid, never a reason to refuse to start
    return path


def _install_exception_hooks(log_path: str) -> None:
    """Unexpected errors are logged and shown to the user, never swallowed."""
    def hook(exc_type, exc, tb):
        log.critical("Unhandled exception", exc_info=(exc_type, exc, tb))
        if QApplication.instance():
            QMessageBox.critical(None, "MediFlow", f"{tr('An unexpected error occurred.')}\n\n{exc}\n\n"
                                 f"{tr('Details were saved in the log file:')}\n{log_path}")
    sys.excepthook = hook
    threading.excepthook = lambda a: log.critical("Unhandled thread exception", exc_info=(a.exc_type, a.exc_value, a.exc_traceback))


def _selftest_conversion() -> list[str]:
    """Real end-to-end check (Pillow codecs, worker code path, file writing) for the packaged build."""
    import tempfile
    import threading
    from pathlib import Path

    from PIL import Image

    from src.core import converter as conv
    problems = []
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "t.png"
        Image.new("RGB", (16, 16), (200, 30, 90)).save(src)
        for fmt in ("jpg", "webp", "tiff", "bmp"):
            try:
                job = conv.Job("image", src, Path(tmp) / "out", conv.ImageOptions(fmt=fmt))
                out = conv.execute(job, ffmpeg_path=None, ffprobe_path=None,
                                   on_progress=lambda p: None, cancel=threading.Event())
                if out.stat().st_size == 0:
                    problems.append(f"empty {fmt}")
            except Exception as exc:  # report, do not crash the self-test
                problems.append(f"{fmt}: {exc}")
        problems += _selftest_formats(Path(tmp))
    exe = ff.find_executable("ffmpeg")
    if exe:
        if not ff.verify_executable(exe):
            problems.append("ffmpeg does not run")
        else:
            problems += _selftest_ffmpeg(exe)
    return problems


def _selftest_formats(tmp) -> list[str]:
    """HEIC reading and AVIF writing (the packaged build must include their native libraries)."""
    import threading

    from PIL import Image

    from src.core import converter as conv
    from src.core.imageformats import avif_available, heif_available
    problems = []
    frozen = getattr(sys, "frozen", False)
    if heif_available():
        heic = tmp / "t.heic"
        Image.new("RGB", (16, 16), (10, 120, 200)).save(heic)
        job = conv.Job("image", heic, tmp / "out", conv.ImageOptions(fmt="jpg", metadata="strip_all"))
        try:
            conv.execute(job, ffmpeg_path=None, ffprobe_path=None, on_progress=lambda p: None, cancel=threading.Event())
        except Exception as exc:
            problems.append(f"heic: {exc}")
    elif frozen:
        problems.append("heic support missing")
    if avif_available():
        job = conv.Job("image", tmp / "t.png", tmp / "out", conv.ImageOptions(fmt="avif"))
        try:
            conv.execute(job, ffmpeg_path=None, ffprobe_path=None, on_progress=lambda p: None, cancel=threading.Event())
        except Exception as exc:
            problems.append(f"avif: {exc}")
    elif frozen:
        problems.append("avif support missing")
    return problems


def _selftest_ffmpeg(exe: str) -> list[str]:
    """Make a 1-second clip, then trim/crop/rotate it and turn it into a GIF."""
    import tempfile
    import threading
    from pathlib import Path

    from src.core import converter as conv
    from src.core.tools import GifOptions
    problems = []
    with tempfile.TemporaryDirectory() as tmp:
        clip = Path(tmp) / "c.mp4"
        try:
            ff.run_ffmpeg(exe, ["-f", "lavfi", "-i", "testsrc2=size=160x120:rate=10:duration=1", "-c:v", "mpeg4", str(clip)])
            probe_exe = ff.find_executable("ffprobe")
            for job in (conv.Job("video", clip, Path(tmp) / "o", conv.VideoOptions("mkv", "mpeg4", "aac", trim_end=0.5, rotate=90,
                                                                              crop_mode="aspect", crop_aspect="1:1")),
                        conv.Job("gif", clip, Path(tmp) / "o", GifOptions(width=64, fps=5))):
                out = conv.execute(job, ffmpeg_path=exe, ffprobe_path=probe_exe, on_progress=lambda p: None,
                                   cancel=threading.Event())
                if not out.is_file() or out.stat().st_size == 0:
                    problems.append(f"{job.kind} output missing")
        except Exception as exc:
            problems.append(f"ffmpeg jobs: {exc}")
    return problems


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    log_path = _setup_logging()
    settings = Settings()
    set_language(settings.get("language"))

    app = QApplication([sys.argv[0]])
    app.setApplicationName("MediFlow")
    app.setApplicationVersion(VERSION)
    icon = QIcon(str(resource_path("assets/icons/mediflow.png")))
    app.setWindowIcon(icon)
    qt_translator = QTranslator()
    if qt_translator.load(QLocale(settings.get("language")), "qtbase", "_",
                          QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
        app.installTranslator(qt_translator)  # standard Qt dialogs (file chooser, buttons)
    _install_exception_hooks(log_path)

    window = MainWindow(settings)
    window.setWindowIcon(icon)
    if "--selftest" in args:  # smoke test used by CI on the packaged executable
        app.processEvents()
        problems = _selftest_conversion()
        if icon.isNull():
            problems.append("icon missing")
        if settings.db.count_history() < 0:
            problems.append("database")
        message = (f"MediFlow {VERSION} selftest {'FAILED: ' + ', '.join(problems) if problems else 'OK'}"
                   f" | ffmpeg={ff.find_executable('ffmpeg')} | ffprobe={ff.find_executable('ffprobe')}")
        log.info(message)
        print(message)
        return 1 if problems else 0
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
