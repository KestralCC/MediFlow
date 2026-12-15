"""Dark/light palettes and the application stylesheet."""
from __future__ import annotations

from string import Template

PALETTES = {
    "dark": {
        "bg": "#16171d", "sidebar": "#1b1c24", "card": "#222430", "card_hover": "#2a2d3b",
        "border": "#2f3242", "text": "#e8e9f0", "muted": "#9a9db0",
        "accent": "#6c7bff", "accent2": "#9b6cff", "accent_text": "#ffffff",
        "ok": "#4cc38a", "bad": "#ff6b6b",
    },
    "light": {
        "bg": "#f3f4f8", "sidebar": "#ffffff", "card": "#ffffff", "card_hover": "#eef0f8",
        "border": "#dcdfeb", "text": "#1c1e2a", "muted": "#66697c",
        "accent": "#4f5fe8", "accent2": "#7c4fe8", "accent_text": "#ffffff",
        "ok": "#1f9d68", "bad": "#d64545",
    },
}

_QSS = Template("""
* { font-family: "Segoe UI Variable", "Segoe UI", "Inter", sans-serif; font-size: 10pt; }
QMainWindow, QWidget#Root, QStackedWidget, QWidget#Page { background: $bg; color: $text; }
QLabel { color: $text; background: transparent; }
QLabel#Muted { color: $muted; }
QLabel#Title { font-size: 22pt; font-weight: 700; }
QLabel#Subtitle { color: $muted; font-size: 11pt; }
QLabel#CardTitle { font-size: 12pt; font-weight: 600; }
QLabel#Brand { font-size: 15pt; font-weight: 700; color: $accent; }
QLabel#Ok { color: $ok; font-weight: 600; }
QLabel#Bad { color: $bad; font-weight: 600; }

QFrame#Sidebar { background: $sidebar; border-right: 1px solid $border; }
QPushButton#NavButton {
    text-align: left; padding: 10px 14px; border: none; border-radius: 8px;
    color: $muted; background: transparent; font-weight: 500;
}
QPushButton#NavButton:hover { background: $card_hover; color: $text; }
QPushButton#NavButton:checked { background: $card; color: $text; border-left: 3px solid $accent; }

QFrame#Card { background: $card; border: 1px solid $border; border-radius: 14px; }
QFrame#DropZone { background: $card; border: 2px dashed $border; border-radius: 16px; }
QFrame#DropZone[dragging="true"] { border-color: $accent; background: $card_hover; }

QPushButton#Primary {
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 $accent, stop:1 $accent2);
    color: $accent_text; border: none; border-radius: 8px; padding: 9px 20px; font-weight: 600;
}
QPushButton#Primary:hover { background: $accent; }
QPushButton#Secondary {
    background: transparent; color: $text; border: 1px solid $border; border-radius: 8px; padding: 8px 16px;
}
QPushButton#Secondary:hover { background: $card_hover; }

QListWidget { background: transparent; border: none; outline: none; color: $text; }
QListWidget::item:selected { background: $card_hover; color: $text; }
QListWidget::item { padding: 8px 6px; border-bottom: 1px solid $border; }
QComboBox {
    background: $card; color: $text; border: 1px solid $border; border-radius: 8px; padding: 6px 10px; min-width: 140px;
}
QComboBox QAbstractItemView { background: $card; color: $text; selection-background-color: $accent; }
QPushButton:disabled { color: $muted; border-color: $border; }
QPushButton#Primary:disabled { background: $border; color: $muted; }
QTableWidget { background: transparent; border: none; color: $text; selection-background-color: $card_hover; selection-color: $text; outline: none; }
QTableWidget::item { padding: 4px 6px; border-bottom: 1px solid $border; }
QHeaderView { background: transparent; border: none; }
QTableCornerButton::section { background: transparent; border: none; }
QHeaderView::section { background: transparent; color: $muted; border: none; border-bottom: 1px solid $border; padding: 6px; font-weight: 600; }
QProgressBar { background: $border; border: none; border-radius: 7px; min-height: 14px; max-height: 14px; text-align: center; color: $text; font-size: 8pt; }
QProgressBar::chunk { border-radius: 7px; background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 $accent, stop:1 $accent2); }
QSlider::groove:horizontal { height: 6px; background: $border; border-radius: 3px; }
QSlider::sub-page:horizontal { background: $accent; border-radius: 3px; }
QSlider::handle:horizontal { background: $accent; width: 16px; height: 16px; margin: -5px 0; border-radius: 8px; }
QPushButton#TabButton { background: transparent; color: $muted; border: 1px solid $border; border-radius: 16px; padding: 7px 18px; font-weight: 600; }
QPushButton#TabButton:hover { background: $card_hover; color: $text; }
QPushButton#TabButton:checked { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 $accent, stop:1 $accent2); color: $accent_text; border-color: transparent; }
QPushButton#Mini { background: transparent; color: $text; border: 1px solid $border; border-radius: 8px; padding: 6px 8px; }
QPushButton#Mini:hover { background: $card_hover; }
QPushButton#Mini:disabled { color: $muted; }
QComboBox#Cell { min-width: 60px; padding: 2px 6px; border-radius: 6px; }
QSpinBox, QLineEdit { background: $card; color: $text; border: 1px solid $border; border-radius: 8px; padding: 5px 8px; }
QSpinBox:disabled, QLineEdit:disabled, QComboBox:disabled { color: $muted; }
QCheckBox { color: $text; spacing: 8px; }
QToolTip { background: $card; color: $text; border: 1px solid $border; padding: 4px; }
QScrollArea { background: transparent; border: none; }
QScrollBar:horizontal { background: transparent; height: 10px; }
QScrollBar::handle:horizontal { background: $border; border-radius: 5px; min-width: 30px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QScrollBar:vertical { background: transparent; width: 10px; }
QScrollBar::handle:vertical { background: $border; border-radius: 5px; min-height: 30px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
""")


def build_stylesheet(theme: str) -> str:
    return _QSS.substitute(PALETTES.get(theme, PALETTES["dark"]))
