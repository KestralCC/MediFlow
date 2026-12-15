from __future__ import annotations

from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

from src.ui.widgets import logo_pixmap
from src.utils.i18n import tr

PRINCIPLES = ["Completely free, no subscriptions or watermarks",
              "Local-first: files never leave your computer",
              "Unlimited conversions, no account required"]


class AboutPage(QWidget):
    def __init__(self, version: str) -> None:
        super().__init__()
        self.setObjectName("Page")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(36, 32, 36, 32)
        logo = QLabel()
        logo.setPixmap(logo_pixmap(96))
        logo.setFixedSize(96, 96)
        layout.addWidget(logo)
        title = QLabel("About MediFlow")
        title.setObjectName("Title")
        sub = QLabel(f"{tr('Version')} {version}")
        sub.setObjectName("Subtitle")
        layout.addWidget(title)
        layout.addWidget(sub)
        layout.addSpacing(16)
        card = QFrame()
        card.setObjectName("Card")
        inner = QVBoxLayout(card)
        inner.setContentsMargins(24, 20, 24, 20)
        inner.setSpacing(8)
        for text in PRINCIPLES:
            inner.addWidget(QLabel("•  " + tr(text)))
        layout.addWidget(card)
        layout.addSpacing(12)
        legal = QFrame()
        legal.setObjectName("Card")
        ll = QVBoxLayout(legal)
        ll.setContentsMargins(24, 20, 24, 20)
        ll.setSpacing(8)
        head = QLabel("Licenses")
        head.setObjectName("CardTitle")
        ll.addWidget(head)
        for text in ["MediFlow is released under the MIT License.",
                     "Conversions are performed by FFmpeg (separate program, LGPL/GPL) and Pillow.",
                     "The interface uses Qt for Python (PySide6, LGPL).",
                     "See THIRD_PARTY_NOTICES.md for details and source code locations."]:
            lab = QLabel(text)
            lab.setObjectName("Muted")
            lab.setWordWrap(True)
            ll.addWidget(lab)
        layout.addWidget(legal)
        layout.addStretch(1)
