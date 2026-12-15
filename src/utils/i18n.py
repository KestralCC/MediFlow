"""Minimal localization: English source strings, translated through lookup tables.

Static widget texts are translated once after the UI is built (`translate_tree`);
texts created at runtime go through `tr()`. Unknown strings fall back to English.
"""
from __future__ import annotations

from PySide6.QtWidgets import (QAbstractButton, QComboBox, QLabel, QLineEdit, QSpinBox, QTableWidget,
                               QWidget)

from src.utils.translations_it import IT

LANGUAGES = {"en": "English", "it": "Italiano"}
_TABLES = {"it": IT}
_language = "en"


def set_language(code: str) -> None:
    global _language
    _language = code if code in LANGUAGES else "en"


def current_language() -> str:
    return _language


def tr(text: str) -> str:
    table = _TABLES.get(_language)
    return table.get(text, text) if table else text


def translate_tree(root: QWidget) -> None:
    """Translate the static texts of every widget below (and including) `root`."""
    if _language == "en":
        return
    for w in [root, *root.findChildren(QWidget)]:
        if w.toolTip():
            w.setToolTip(tr(w.toolTip()))
        if isinstance(w, (QLabel, QAbstractButton)):
            w.setText(tr(w.text()))
        elif isinstance(w, QLineEdit):
            w.setText(tr(w.text()))
            w.setPlaceholderText(tr(w.placeholderText()))
        elif isinstance(w, QComboBox):
            for i in range(w.count()):
                w.setItemText(i, tr(w.itemText(i)))
        elif isinstance(w, QSpinBox):
            w.setSpecialValueText(tr(w.specialValueText()))
        elif isinstance(w, QTableWidget):
            for c in range(w.columnCount()):
                item = w.horizontalHeaderItem(c)
                if item:
                    item.setText(tr(item.text()))
