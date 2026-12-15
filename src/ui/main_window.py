"""Main window: sidebar + stacked pages, wired to settings, history and presets."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QApplication, QHBoxLayout, QMainWindow, QMessageBox, QStackedWidget, QWidget

from src.core import ffmpeg as ff
from src.core.presets import PresetStore
from src.ui.about_page import AboutPage
from src.ui.audio_page import AudioPage
from src.ui.compression_page import CompressionPage
from src.ui.frames_page import FramesPage
from src.ui.gif_page import GifPage
from src.ui.history_page import HistoryPage
from src.ui.home_page import HomePage
from src.ui.image_page import ImagePage
from src.ui.merge_page import MergePage
from src.ui.settings_page import SettingsPage
from src.ui.sidebar import Sidebar
from src.ui.theme import build_stylesheet
from src.ui.tools_page import ToolsPage
from src.ui.video_page import VideoPage
from src.utils.i18n import tr, translate_tree
from src.utils.settings import Settings

from src.version import __version__ as VERSION
KIND_INDEX = {"video": 1, "audio": 2, "image": 3, "compress": 4, "tools": 5}
HISTORY_INDEX = 6


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings, store: PresetStore | None = None) -> None:
        super().__init__()
        self.setWindowTitle("MediFlow")
        self.resize(1320, 840)
        self.setMinimumSize(1120, 720)
        self._settings = settings

        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.sidebar = Sidebar()
        self.stack = QStackedWidget()
        layout.addWidget(self.sidebar)
        layout.addWidget(self.stack, 1)

        store = store or PresetStore()
        db = settings.db
        # Tool paths must be known before the pages look for FFmpeg.
        ff.set_custom_paths(settings.get("ffmpeg_path"), settings.get("ffprobe_path"))

        self.home = HomePage()
        self.pages = {"video": VideoPage(store), "audio": AudioPage(store), "image": ImagePage(),
                      "compress": CompressionPage()}
        self.tool_pages = {"gif": GifPage(), "frames": FramesPage(), "merge": MergePage()}
        self.tools = ToolsPage(self.tool_pages)
        self._work = {**self.pages, **self.tool_pages}  # everything that converts files
        self.history_page = HistoryPage(db)
        self.settings_page = SettingsPage(settings)
        # Order must match sidebar.NAV_ITEMS
        for w in (self.home, *self.pages.values(), self.tools, self.history_page, self.settings_page,
                  AboutPage(VERSION)):
            self.stack.addWidget(w)
        for page in self._work.values():
            page.settings, page.history = settings, db
            page.job_recorded.connect(self._on_history_changed)

        self.home.set_database(db)
        self.home.send_to_page.connect(self._route)
        self.history_page.reuse_requested.connect(self._reuse)
        self.history_page.history_changed.connect(self._on_history_changed)
        self.settings_page.history_changed.connect(self._on_history_changed)
        self.settings_page.setting_changed.connect(self._on_setting)
        self.sidebar.page_selected.connect(self.stack.setCurrentIndex)

        for key in ("output_dir", "default_quality"):
            self._on_setting(key)
        self.apply_theme(settings.get("theme"))
        translate_tree(self)

    # ---- settings ------------------------------------------------------------
    def _on_setting(self, key: str) -> None:
        s = self._settings
        if key == "theme":
            self.apply_theme(s.get("theme"))
        elif key == "output_dir":
            for page in self._work.values():
                page.set_default_output_dir(s.get("output_dir"))
        elif key == "default_quality":
            for page in self._work.values():
                page.set_default_quality(s.get("default_quality"))
        elif key in ("ffmpeg_path", "ffprobe_path"):
            ff.set_custom_paths(s.get("ffmpeg_path"), s.get("ffprobe_path"))
            self.home.refresh_status()
            for page in self._work.values():
                page.refresh_environment()
        elif key == "history_limit":
            self._on_history_changed()

    def _on_history_changed(self) -> None:
        self.home.refresh_recent()
        self.history_page.refresh()
        self.settings_page.refresh()

    # ---- navigation ----------------------------------------------------------------
    def _go(self, index: int) -> None:
        self.sidebar.select(index)
        self.stack.setCurrentIndex(index)

    def _route(self, kind: str, paths: list) -> None:
        self.pages[kind].add_files(paths)
        self._go(KIND_INDEX[kind])

    def _reuse(self, entry) -> None:
        page = self._work.get(entry.kind)
        if page is None or not hasattr(page, "apply_options") or not entry.options:
            QMessageBox.information(self, tr("History"), tr("The settings of this entry cannot be reused."))
            return
        page.apply_options(entry.options)
        source = Path(entry.source_path)
        if source.is_file():
            page.add_files([str(source)])
        if entry.kind in self.tool_pages:
            self.tools.show_tool(entry.kind)
            self._go(KIND_INDEX["tools"])
        else:
            self._go(KIND_INDEX[entry.kind])

    def apply_theme(self, theme: str) -> None:
        QApplication.instance().setStyleSheet(build_stylesheet(theme))

    def closeEvent(self, event) -> None:
        for page in self._work.values():
            page.shutdown()  # terminate running FFmpeg processes before exiting
        super().closeEvent(event)
