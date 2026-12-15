"""Left navigation sidebar, always visible."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QButtonGroup, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from src.ui.widgets import logo_pixmap

NAV_ITEMS = ["Home", "Video Converter", "Audio Converter", "Image Converter",
             "Compression", "Tools", "History", "Settings", "About"]


class Sidebar(QFrame):
    page_selected = Signal(int)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("Sidebar")
        self.setFixedWidth(230)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 20, 14, 16)
        layout.setSpacing(4)

        brand = QLabel("MediFlow")
        brand.setObjectName("Brand")
        tagline = QLabel("Local media converter")
        tagline.setObjectName("Muted")
        logo = QLabel()
        logo.setPixmap(logo_pixmap(40))
        logo.setFixedSize(40, 40)
        texts = QVBoxLayout()
        texts.setSpacing(0)
        texts.addWidget(brand)
        texts.addWidget(tagline)
        header = QHBoxLayout()
        header.setSpacing(10)
        header.addWidget(logo)
        header.addLayout(texts, 1)
        layout.addLayout(header)
        layout.addSpacing(18)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._buttons: list[QPushButton] = []
        for index, name in enumerate(NAV_ITEMS):
            if name == "Settings":
                layout.addStretch(1)  # keep Settings/About at the bottom
            btn = QPushButton(name)
            btn.setObjectName("NavButton")
            btn.setCheckable(True)
            btn.clicked.connect(lambda _=False, i=index: self.page_selected.emit(i))
            self._group.addButton(btn, index)
            self._buttons.append(btn)
            layout.addWidget(btn)

        self.select(0)

    def select(self, index: int) -> None:
        self._buttons[index].setChecked(True)
