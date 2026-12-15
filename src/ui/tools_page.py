"""'Tools' section: video to GIF, frame extraction and merging, behind a simple selector."""
from __future__ import annotations

from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QPushButton, QStackedWidget, QVBoxLayout, QWidget


class ToolsPage(QWidget):
    TOOLS = [("gif", "Video to GIF"), ("frames", "Extract frames"), ("merge", "Merge videos")]

    def __init__(self, pages: dict[str, QWidget]) -> None:
        super().__init__()
        self.setObjectName("Page")
        self._index = {key: i for i, (key, _l) in enumerate(self.TOOLS)}
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 24, 0, 0)
        root.setSpacing(0)
        bar = QHBoxLayout()
        bar.setContentsMargins(36, 0, 36, 0)
        bar.setSpacing(8)
        self.stack = QStackedWidget()
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: dict[str, QPushButton] = {}
        for key, label in self.TOOLS:
            btn = QPushButton(label)
            btn.setObjectName("TabButton")
            btn.setCheckable(True)
            btn.clicked.connect(lambda _=False, k=key: self.show_tool(k))
            self.group.addButton(btn)
            self.buttons[key] = btn
            bar.addWidget(btn)
            self.stack.addWidget(pages[key])
        bar.addStretch(1)
        root.addLayout(bar)
        root.addWidget(self.stack, 1)
        self.show_tool("gif")

    def show_tool(self, key: str) -> None:
        self.buttons[key].setChecked(True)
        self.stack.setCurrentIndex(self._index[key])

    def current_tool(self) -> str:
        return self.TOOLS[self.stack.currentIndex()][0]
