"""Preset selector with save/delete for custom presets."""
from __future__ import annotations

from typing import Callable

from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QInputDialog, QMessageBox, QPushButton,
                               QWidget)

from src.core.presets import Preset, PresetStore
from src.utils.i18n import tr


class PresetBar(QWidget):
    def __init__(self, kind: str, store: PresetStore, get_options: Callable[[], object],
                 apply_options: Callable[[dict], None]) -> None:
        super().__init__()
        self._kind, self._store = kind, store
        self._get, self._apply = get_options, apply_options
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.combo = QComboBox()
        self.combo.setObjectName("Cell")  # compact: leaves room for the buttons
        self.save_btn = QPushButton("Save…")
        self.save_btn.setObjectName("Mini")
        self.save_btn.setToolTip("Save the current settings as a custom preset")
        self.delete_btn = QPushButton("Delete")
        self.delete_btn.setObjectName("Mini")
        lay.addWidget(self.combo, 1)
        lay.addWidget(self.save_btn)
        lay.addWidget(self.delete_btn)
        self.combo.currentIndexChanged.connect(self._on_choose)
        self.save_btn.clicked.connect(self._on_save)
        self.delete_btn.clicked.connect(self._on_delete)
        self.reload()

    def reload(self, select: str | None = None) -> None:
        self.combo.blockSignals(True)
        self.combo.clear()
        self.combo.addItem(tr("Custom"), None)
        for p in self._store.builtin(self._kind):
            self.combo.addItem(tr(p.name), p)
        for p in self._store.custom(self._kind):
            self.combo.addItem(f"{p.name} ({tr('mine')})", p)
        for i in range(self.combo.count()):
            if select and getattr(self.combo.itemData(i), "name", None) == select:
                self.combo.setCurrentIndex(i)
        self.combo.blockSignals(False)
        self._update_delete()

    def _current(self) -> Preset | None:
        return self.combo.currentData()

    def _update_delete(self) -> None:
        p = self._current()
        self.delete_btn.setEnabled(p is not None and not p.builtin)

    def _on_choose(self) -> None:
        p = self._current()
        self._update_delete()
        if p is not None:
            try:
                self._apply(p.options)
            except (TypeError, ValueError) as exc:
                QMessageBox.warning(self, "Preset", f"This preset could not be applied: {exc}")

    def _on_save(self) -> None:
        name, ok = QInputDialog.getText(self, "Save preset", "Preset name:")
        if not ok:
            return
        try:
            preset = self._store.add(name, self._kind, self._get())
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, "Save preset", str(exc))
            return
        self.reload(select=preset.name)

    def _on_delete(self) -> None:
        p = self._current()
        if p is None or p.builtin:
            return
        if QMessageBox.question(self, "Delete preset", f"Delete the preset “{p.name}”?") == QMessageBox.Yes:
            try:
                self._store.delete(p.name, self._kind)
            except OSError as exc:
                QMessageBox.warning(self, "Delete preset", str(exc))
            self.reload()
