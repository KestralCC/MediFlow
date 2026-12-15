"""Conversion history: search, open location, reuse settings, delete, clear."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from src.database.database import Database, HistoryEntry
from src.utils.i18n import tr

COLUMNS = ["Date", "Original", "Converted", "Conversion", "Status"]


class HistoryPage(QWidget):
    reuse_requested = Signal(object)  # HistoryEntry
    history_changed = Signal()

    def __init__(self, db: Database) -> None:
        super().__init__()
        self.setObjectName("Page")
        self._db = db
        self._entries: list[HistoryEntry] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(36, 32, 36, 32)
        root.setSpacing(14)
        title = QLabel("History")
        title.setObjectName("Title")
        sub = QLabel("Your previous conversions. Stored only on this computer.")
        sub.setObjectName("Subtitle")
        root.addWidget(title)
        root.addWidget(sub)

        card = QFrame(); card.setObjectName("Card")
        lay = QVBoxLayout(card); lay.setContentsMargins(18, 16, 18, 16); lay.setSpacing(10)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search by file name, format or status…")
        self.search.setClearButtonEnabled(True)
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.Stretch)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.empty = QLabel("No conversions yet.")
        self.empty.setObjectName("Muted"); self.empty.setAlignment(Qt.AlignCenter)
        self.detail = QLabel(); self.detail.setObjectName("Muted"); self.detail.setWordWrap(True)

        bar = QHBoxLayout()
        self.open_btn = QPushButton("Open output location")
        self.reuse_btn = QPushButton("Reuse settings")
        self.delete_btn = QPushButton("Delete entry")
        self.clear_btn = QPushButton("Clear history")
        for b in (self.open_btn, self.reuse_btn, self.delete_btn, self.clear_btn):
            b.setObjectName("Secondary")
            bar.addWidget(b)
        bar.addStretch(1)

        lay.addWidget(self.search)
        lay.addWidget(self.empty, 1)
        lay.addWidget(self.table, 1)
        lay.addWidget(self.detail)
        lay.addLayout(bar)
        root.addWidget(card, 1)

        self.search.textChanged.connect(lambda _t: self.refresh())
        self.table.itemSelectionChanged.connect(self._on_selection)
        self.open_btn.clicked.connect(self._open_location)
        self.reuse_btn.clicked.connect(self._reuse)
        self.delete_btn.clicked.connect(self._delete)
        self.clear_btn.clicked.connect(self._clear)
        self.refresh()

    def showEvent(self, event) -> None:
        self.refresh()
        super().showEvent(event)

    def refresh(self) -> None:
        try:
            self._entries = self._db.search_history(self.search.text())
        except sqlite3.Error as exc:
            self._entries = []
            self.detail.setText(f"{tr('The history could not be read:')} {exc}")
        self.table.setRowCount(0)
        for e in self._entries:
            row = self.table.rowCount()
            self.table.insertRow(row)
            when = e.created_at.replace("T", " ")[:16]
            conversion = f"{e.source_format.upper()} → {e.output_format.upper()}"
            for col, text in enumerate([when, e.original_name, e.converted_name or "—", conversion,
                                        tr(e.status.capitalize())]):
                item = QTableWidgetItem(text)
                item.setToolTip(e.message or e.output_path or e.source_path)
                self.table.setItem(row, col, item)
        has = bool(self._entries)
        self.table.setVisible(has)
        self.empty.setVisible(not has)
        self.empty.setText(tr("No conversions match your search.") if self.search.text().strip()
                           else tr("No conversions yet."))
        self.clear_btn.setEnabled(has or bool(self.search.text().strip()))
        self._on_selection()

    def _selected(self) -> HistoryEntry | None:
        row = self.table.currentRow()
        rows = {i.row() for i in self.table.selectedIndexes()}
        if row in rows and 0 <= row < len(self._entries):
            return self._entries[row]
        return None

    def _on_selection(self) -> None:
        e = self._selected()
        for b in (self.open_btn, self.reuse_btn, self.delete_btn):
            b.setEnabled(e is not None)
        if e is None:
            self.detail.setText("")
        else:
            self.detail.setText(e.message if e.status == "failed" and e.message
                                else (e.output_path or e.source_path))

    def _open_location(self) -> None:
        e = self._selected()
        if not e:
            return
        target = Path(e.output_path) if e.output_path else Path(e.source_path)
        folder = target if target.is_dir() else target.parent  # frame extractions are folders
        if folder.is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
        else:
            QMessageBox.information(self, tr("Open output location"),
                                    tr("The output location no longer exists."))

    def _reuse(self) -> None:
        e = self._selected()
        if e:
            self.reuse_requested.emit(e)

    def _delete(self) -> None:
        e = self._selected()
        if not e:
            return
        try:
            self._db.delete_history(e.id)
        except sqlite3.Error as exc:
            QMessageBox.warning(self, tr("History"), str(exc))
            return
        self.refresh()
        self.history_changed.emit()

    def _clear(self) -> None:
        if QMessageBox.question(self, tr("Clear history"),
                                tr("Delete the whole conversion history? Converted files are not deleted.")
                                ) != QMessageBox.Yes:
            return
        try:
            self._db.clear_history()
        except sqlite3.Error as exc:
            QMessageBox.warning(self, tr("History"), str(exc))
            return
        self.refresh()
        self.history_changed.emit()
