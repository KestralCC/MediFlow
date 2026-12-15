"""Honest 'not built yet' page for sections scheduled in later phases (no dead controls)."""
from __future__ import annotations

from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget


class PlaceholderPage(QWidget):
    def __init__(self, title: str, description: str, phase: str) -> None:
        super().__init__()
        self.setObjectName("Page")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(36, 32, 36, 32)
        head = QLabel(title)
        head.setObjectName("Title")
        sub = QLabel(description)
        sub.setObjectName("Subtitle")
        sub.setWordWrap(True)
        layout.addWidget(head)
        layout.addWidget(sub)
        layout.addSpacing(20)

        card = QFrame()
        card.setObjectName("Card")
        inner = QVBoxLayout(card)
        inner.setContentsMargins(24, 22, 24, 22)
        label = QLabel(f"This section is planned for {phase}.")
        label.setObjectName("CardTitle")
        note = QLabel("It is intentionally empty for now: controls will be added together "
                      "with the conversion engine that powers them.")
        note.setObjectName("Muted")
        note.setWordWrap(True)
        inner.addWidget(label)
        inner.addWidget(note)
        layout.addWidget(card)
        layout.addStretch(1)
