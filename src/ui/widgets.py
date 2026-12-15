"""Small reusable widgets."""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSlider, QWidget


def slider_row(minimum: int, maximum: int, value: int,
               text_fn: Callable[[int], str]) -> tuple[QWidget, QSlider]:
    """A slider with a live text label on its right."""
    box = QWidget()
    lay = QHBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    slider = QSlider(Qt.Horizontal)
    slider.setRange(minimum, maximum)
    slider.setValue(value)
    label = QLabel()
    label.setObjectName("Muted")
    label.setMinimumWidth(100)
    slider.valueChanged.connect(lambda v: label.setText(text_fn(v)))
    label.setText(text_fn(value))
    lay.addWidget(slider, 1)
    lay.addWidget(label)
    return box, slider


def select_data(combo, value) -> bool:
    """Select the combo item whose data equals `value` (works for None too)."""
    for i in range(combo.count()):
        if combo.itemData(i) == value:
            combo.setCurrentIndex(i)
            return True
    return False


def logo_pixmap(size: int) -> QPixmap:
    """The application icon, smoothly scaled and crisp on high-DPI screens."""
    from src.utils.paths import resource_path
    pm = QPixmap(str(resource_path("assets/icons/mediflow.png"))).scaled(
        size * 2, size * 2, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    pm.setDevicePixelRatio(2)
    return pm
