# -*- coding: utf-8 -*-
"""
TorahNotesOCR - Theme & Styling
Modern, high-contrast WCAG AA themes with cohesive Light and Dark modes,
complete widget styling, semantic role selectors, and HTML palette helpers.
"""

from __future__ import annotations

from typing import Dict, Optional


def is_dark_mode_widget(widget=None) -> bool:
    """Best-effort detection of whether the active window is in Dark Mode."""
    try:
        cur = widget
        while cur is not None:
            if hasattr(cur, "is_dark_theme"):
                return bool(cur.is_dark_theme)
            cur = cur.parent() if callable(getattr(cur, "parent", None)) else None
        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance()
        if app is not None:
            for w in app.topLevelWidgets():
                if hasattr(w, "is_dark_theme"):
                    return bool(w.is_dark_theme)
    except Exception:
        pass
    return False


def get_html_palette(dark: Optional[bool] = None, widget=None) -> Dict[str, str]:
    """
    Returns WCAG AA high-contrast colors for QTextBrowser rich HTML content
    matching either DARK_THEME or LIGHT_THEME.
    """
    if dark is None:
        dark = is_dark_mode_widget(widget)
    if dark:
        return {
            "bg": "#1e1e2e",
            "card_bg": "#262638",
            "card_border": "#45475a",
            "callout_bg": "#1e293b",
            "callout_border": "#60a5fa",
            "text": "#e6eaf8",
            "heading": "#93c5fd",
            "subheading": "#f1f5f9",
            "muted": "#b4bcd4",
            "accent": "#60a5fa",
            "success": "#6ee7b7",
            "warning": "#fcd34d",
            "danger": "#fca5a5",
            "code_bg": "#313244",
            "code_text": "#f8fafc",
            "table_hdr_bg": "#2b2b40",
            "table_alt_bg": "#232336",
            "table_border": "#45475a",
        }
    return {
        "bg": "#ffffff",
        "card_bg": "#f8fafc",
        "card_border": "#cbd5e1",
        "callout_bg": "#eff6ff",
        "callout_border": "#2563eb",
        "text": "#1e293b",
        "heading": "#1e3a8a",
        "subheading": "#0f172a",
        "muted": "#475569",
        "accent": "#1d4ed8",
        "success": "#047857",
        "warning": "#b45309",
        "danger": "#b91c1c",
        "code_bg": "#f1f5f9",
        "code_text": "#0f172a",
        "table_hdr_bg": "#f1f5f9",
        "table_alt_bg": "#f8fafc",
        "table_border": "#cbd5e1",
    }


DARK_THEME = """
QWidget {
    background-color: #181825;
    color: #e6eaf8;
    font-family: 'Segoe UI', 'David', 'Arial', sans-serif;
    font-size: 13px;
}

/* Semantic Labels & Cards */
QLabel {
    background: transparent;
}

QLabel[role="heading"] {
    color: #f1f5f9;
    font-size: 16px;
    font-weight: bold;
}

QLabel[role="accent"] {
    color: #93c5fd;
    font-weight: bold;
}

QLabel[role="muted"] {
    color: #b4bcd4;
}

QLabel[role="success"] {
    color: #6ee7b7;
    font-weight: 600;
}

QLabel[role="warning"] {
    color: #fcd34d;
    font-weight: 600;
}

QLabel[role="danger"] {
    color: #fca5a5;
    font-weight: 600;
}

QFrame[role="info_card"] {
    background-color: #1e1e2e;
    border: 1px solid #3b3d54;
    border-radius: 8px;
}

QFrame[role="info_card"] QLabel {
    background: transparent;
    border: none;
}

QFrame[role="banner_card"] {
    background-color: #202236;
    border: 1px solid #3b4261;
    border-radius: 8px;
}

QFrame[role="separator"] {
    color: #3b3d54;
    background-color: #3b3d54;
}

/* ToolTip Card */
QToolTip {
    background-color: #1e1e2e;
    color: #f1f5f9;
    border: 1px solid #585b70;
    border-radius: 6px;
    padding: 8px 12px;
    font-size: 12px;
}

/* Menu Bar */
QMenuBar {
    background-color: #1e1e2e;
    color: #e6eaf8;
    border-bottom: 1px solid #313244;
    padding: 2px 4px;
    font-size: 12px;
}

QMenuBar::item {
    padding: 4px 10px;
    background: transparent;
    border-radius: 4px;
}

QMenuBar::item:selected {
    background-color: #313244;
    color: #ffffff;
}

QMenu {
    background-color: #1e1e2e;
    color: #e6eaf8;
    border: 1px solid #45475a;
    padding: 4px;
}

QMenu::item {
    padding: 6px 22px;
    border-radius: 4px;
}

QMenu::item:selected {
    background-color: #2563eb;
    color: #ffffff;
}

QMenu::separator {
    height: 1px;
    background-color: #313244;
    margin: 4px 8px;
}

/* ToolBar & Buttons */
QToolBar {
    background-color: #1e1e2e;
    border-bottom: 1px solid #313244;
    spacing: 8px;
    padding: 6px;
}

QToolButton {
    background-color: #2b2d42;
    color: #e6eaf8;
    border: 1px solid #45475a;
    border-radius: 6px;
    padding: 6px 12px;
    font-weight: 600;
}

QToolButton:hover {
    background-color: #3b3e58;
    border-color: #93c5fd;
    color: #ffffff;
}

QToolButton:pressed, QToolButton:checked {
    background-color: #1d4ed8;
    border-color: #60a5fa;
    color: #ffffff;
}

QToolButton:disabled {
    background-color: #232436;
    color: #6c728a;
    border-color: #313244;
}

QToolButton:focus, QPushButton:focus {
    border: 2px solid #93c5fd;
}

QPushButton {
    background-color: #2b2d42;
    color: #e6eaf8;
    border: 1px solid #45475a;
    border-radius: 6px;
    padding: 5px 12px;
    font-weight: 600;
}

QPushButton:hover {
    background-color: #3b3e58;
    border-color: #93c5fd;
    color: #ffffff;
}

QPushButton:pressed {
    background-color: #4b4f6e;
}

QPushButton:checked {
    background-color: #1d4ed8;
    border-color: #60a5fa;
    color: #ffffff;
}

QPushButton:disabled {
    background-color: #232436;
    color: #6c728a;
    border-color: #313244;
}

QPushButton[role="pill"] {
    background-color: #262942;
    color: #bfdbfe;
    border: 1px solid #3b82f6;
    border-radius: 12px;
    padding: 3px 10px;
    font-size: 11.5px;
    font-weight: 600;
}

QPushButton[role="pill"]:hover {
    background-color: #1e3a8a;
    color: #ffffff;
}

QPushButton[role="pill_success"] {
    background-color: #064e3b;
    color: #a7f3d0;
    border: 1px solid #10b981;
    border-radius: 12px;
    padding: 3px 10px;
    font-size: 11.5px;
    font-weight: 600;
}

QPushButton[role="pill_success"]:hover {
    background-color: #047857;
    color: #ffffff;
}

QPushButton[role="pill_warning"] {
    background-color: #78350f;
    color: #fef3c7;
    border: 1px solid #f59e0b;
    border-radius: 12px;
    padding: 3px 10px;
    font-size: 11.5px;
    font-weight: 600;
}

QPushButton[role="pill_warning"]:hover {
    background-color: #92400e;
    color: #ffffff;
}

QPushButton[role="danger"], QPushButton#btn_danger {
    background-color: #dc2626;
    color: #ffffff;
    border: 1px solid #ef4444;
}

QPushButton[role="danger"]:hover, QPushButton#btn_danger:hover {
    background-color: #b91c1c;
    border-color: #f87171;
}

QToolButton#btn_primary, QPushButton#btn_primary {
    background-color: #2563eb;
    color: #ffffff;
    border: 1px solid #3b82f6;
}

QToolButton#btn_primary:hover, QPushButton#btn_primary:hover {
    background-color: #1d4ed8;
    border-color: #60a5fa;
}

QToolButton#btn_success, QPushButton#btn_success {
    background-color: #059669;
    color: #ffffff;
    border: 1px solid #10b981;
}

QToolButton#btn_success:hover, QPushButton#btn_success:hover {
    background-color: #047857;
    border-color: #34d399;
}

QPushButton#btn_warning {
    background-color: #d97706;
    color: #ffffff;
    border: 1px solid #f59e0b;
    font-weight: 600;
}

QPushButton#btn_warning:hover {
    background-color: #b45309;
    border-color: #fbbf24;
}

/* ComboBox */
QComboBox {
    background-color: #262638;
    color: #f1f5f9;
    border: 1px solid #45475a;
    border-radius: 6px;
    padding: 5px 10px;
    min-height: 22px;
}

QComboBox:hover {
    border-color: #93c5fd;
}

QComboBox:focus {
    border-color: #60a5fa;
}

QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: center right;
    width: 22px;
    border: none;
}

QComboBox QAbstractItemView {
    background-color: #1e1e2e;
    color: #f1f5f9;
    border: 1px solid #585b70;
    selection-background-color: #2563eb;
    selection-color: #ffffff;
    outline: none;
    padding: 3px;
}

/* TabWidget & TabBar */
QTabWidget::pane {
    border: 1px solid #3b3d54;
    border-radius: 6px;
    background-color: #1e1e2e;
    top: -1px;
}

QTabBar::tab {
    background-color: #262638;
    color: #cbd5e1;
    border: 1px solid #3b3d54;
    border-bottom: none;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    padding: 7px 14px;
    margin-right: 3px;
    font-weight: 600;
}

QTabBar::tab:selected {
    background-color: #1e1e2e;
    color: #93c5fd;
    border-bottom: 2px solid #3b82f6;
}

QTabBar::tab:focus {
    border: 2px solid #93c5fd;
    color: #ffffff;
}

QTabBar::tab:hover:!selected {
    background-color: #313248;
    color: #ffffff;
}

/* GroupBox */
QGroupBox {
    background-color: #1e1e2e;
    color: #e6eaf8;
    border: 1px solid #3b3d54;
    border-radius: 8px;
    margin-top: 12px;
    padding: 14px 10px 10px 10px;
    font-weight: 600;
}

QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 10px;
    padding: 0 6px;
    color: #93c5fd;
    background-color: #181825;
}

/* CheckBox & RadioButton */
QCheckBox, QRadioButton {
    color: #e6eaf8;
    spacing: 8px;
    background: transparent;
}

QCheckBox:focus, QRadioButton:focus {
    border: 1px dashed #93c5fd;
    border-radius: 4px;
}

QCheckBox::indicator:focus, QRadioButton::indicator:focus {
    border-color: #93c5fd;
}

QCheckBox:disabled, QRadioButton:disabled {
    color: #6c728a;
}

QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1.5px solid #6c728a;
    background-color: #1e1e2e;
}

QCheckBox::indicator:hover {
    border-color: #93c5fd;
}

QCheckBox::indicator:checked {
    background-color: #2563eb;
    border-color: #60a5fa;
}

QRadioButton::indicator {
    width: 16px;
    height: 16px;
    border-radius: 9px;
    border: 1.5px solid #6c728a;
    background-color: #1e1e2e;
}

QRadioButton::indicator:hover {
    border-color: #93c5fd;
}

QRadioButton::indicator:checked {
    background-color: #2563eb;
    border: 4px solid #93c5fd;
}

/* Splitter */
QSplitter::handle {
    background-color: #313244;
    width: 3px;
    height: 3px;
}

QSplitter::handle:hover {
    background-color: #93c5fd;
}

/* List & Thumbnails */
QListWidget {
    background-color: #1e1e2e;
    border: 1px solid #313244;
    border-radius: 8px;
    padding: 4px;
    outline: none;
}

QListWidget:focus {
    border: 2px solid #93c5fd;
}

QListWidget::item {
    background-color: #262638;
    border: 1px solid #36364a;
    border-radius: 6px;
    padding: 8px;
    margin: 4px 2px;
    color: #e6eaf8;
}

QListWidget::item:hover {
    background-color: #313248;
    border-color: #93c5fd;
}

QListWidget::item:selected {
    background-color: #363854;
    border: 2px solid #93c5fd;
    color: #ffffff;
}

/* Text Editor & TextBrowser */
QTextEdit, QPlainTextEdit, QTextBrowser {
    background-color: #1e1e2e;
    color: #f5f5f7;
    border: 1px solid #3b3d54;
    border-radius: 8px;
    padding: 10px;
    selection-background-color: #3b82f6;
    selection-color: #ffffff;
}

QTextEdit, QPlainTextEdit {
    font-family: 'David', 'Arial', sans-serif;
    font-size: 16px;
    line-height: 1.5;
}

QTextEdit:focus, QPlainTextEdit:focus {
    border: 1px solid #93c5fd;
}

/* Graphics View / Canvas */
QGraphicsView {
    background-color: #11111b;
    border: 1px solid #313244;
    border-radius: 8px;
}

/* Progress Bar */
QProgressBar {
    border: 1px solid #45475a;
    border-radius: 6px;
    text-align: center;
    background-color: #1e1e2e;
    color: #ffffff;
    font-weight: bold;
    height: 18px;
}

QProgressBar::chunk {
    background-color: #2563eb;
    border-radius: 5px;
}

/* Status Bar */
QStatusBar {
    background-color: #1e1e2e;
    border-top: 1px solid #313244;
    color: #b4bcd4;
    font-size: 12px;
    padding: 2px 8px;
}

/* ScrollBars (Vertical & Horizontal) */
QScrollBar:vertical {
    border: none;
    background: #181825;
    width: 10px;
    margin: 0px;
}

QScrollBar::handle:vertical {
    background: #45475a;
    min-height: 24px;
    border-radius: 5px;
}

QScrollBar::handle:vertical:hover {
    background: #6c728a;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

QScrollBar:horizontal {
    border: none;
    background: #181825;
    height: 10px;
    margin: 0px;
}

QScrollBar::handle:horizontal {
    background: #45475a;
    min-width: 24px;
    border-radius: 5px;
}

QScrollBar::handle:horizontal:hover {
    background: #6c728a;
}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0px;
}

/* Dialogs & Tables */
QDialog {
    background-color: #181825;
    color: #e6eaf8;
}

QTableWidget {
    background-color: #1e1e2e;
    alternate-background-color: #24253a;
    border: 1px solid #3b3d54;
    gridline-color: #313244;
    color: #e6eaf8;
    border-radius: 6px;
    selection-background-color: #2563eb;
    selection-color: #ffffff;
}

QTableWidget::item {
    padding: 6px;
}

QTableWidget::item:selected {
    background-color: #1d4ed8;
    color: #ffffff;
}

QHeaderView::section {
    background-color: #262638;
    color: #e6eaf8;
    padding: 6px;
    border: 1px solid #3b3d54;
    font-weight: bold;
}

QLineEdit {
    background-color: #1e1e2e;
    border: 1px solid #45475a;
    border-radius: 6px;
    padding: 6px 10px;
    color: #f8fafc;
}

QLineEdit:focus {
    border-color: #93c5fd;
}
"""

LIGHT_THEME = """
QWidget {
    background-color: #f8fafc;
    color: #0f172a;
    font-family: 'Segoe UI', 'David', 'Arial', sans-serif;
    font-size: 13px;
}

/* Semantic Labels & Cards */
QLabel {
    background: transparent;
}

QLabel[role="heading"] {
    color: #0f172a;
    font-size: 16px;
    font-weight: bold;
}

QLabel[role="accent"] {
    color: #1d4ed8;
    font-weight: bold;
}

QLabel[role="muted"] {
    color: #475569;
}

QLabel[role="success"] {
    color: #047857;
    font-weight: 600;
}

QLabel[role="warning"] {
    color: #b45309;
    font-weight: 600;
}

QLabel[role="danger"] {
    color: #b91c1c;
    font-weight: 600;
}

QFrame[role="info_card"] {
    background-color: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 8px;
}

QFrame[role="info_card"] QLabel {
    background: transparent;
    border: none;
}

QFrame[role="banner_card"] {
    background-color: #eff6ff;
    border: 1px solid #bfdbfe;
    border-radius: 8px;
}

QFrame[role="separator"] {
    color: #cbd5e1;
    background-color: #cbd5e1;
}

/* ToolTip Card */
QToolTip {
    background-color: #ffffff;
    color: #0f172a;
    border: 1px solid #94a3b8;
    border-radius: 6px;
    padding: 8px 12px;
    font-size: 12px;
}

/* Menu Bar */
QMenuBar {
    background-color: #ffffff;
    color: #0f172a;
    border-bottom: 1px solid #e2e8f0;
    padding: 2px 4px;
    font-size: 12px;
}

QMenuBar::item {
    padding: 4px 10px;
    background: transparent;
    border-radius: 4px;
}

QMenuBar::item:selected {
    background-color: #e2e8f0;
    color: #0f172a;
}

QMenu {
    background-color: #ffffff;
    color: #0f172a;
    border: 1px solid #cbd5e1;
    padding: 4px;
}

QMenu::item {
    padding: 6px 22px;
    border-radius: 4px;
}

QMenu::item:selected {
    background-color: #2563eb;
    color: #ffffff;
}

QMenu::separator {
    height: 1px;
    background-color: #e2e8f0;
    margin: 4px 8px;
}

/* ToolBar & Buttons */
QToolBar {
    background-color: #ffffff;
    border-bottom: 1px solid #e2e8f0;
    spacing: 8px;
    padding: 6px;
}

QToolButton {
    background-color: #f1f5f9;
    color: #0f172a;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 6px 12px;
    font-weight: 600;
}

QToolButton:hover {
    background-color: #e2e8f0;
    border-color: #2563eb;
    color: #0f172a;
}

QToolButton:pressed, QToolButton:checked {
    background-color: #dbeafe;
    border-color: #2563eb;
    color: #1e3a8a;
}

QToolButton:disabled {
    background-color: #f1f5f9;
    color: #94a3b8;
    border-color: #e2e8f0;
}

QToolButton:focus, QPushButton:focus {
    border: 2px solid #2563eb;
}

QPushButton {
    background-color: #f1f5f9;
    color: #0f172a;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 5px 12px;
    font-weight: 600;
}

QPushButton:hover {
    background-color: #e2e8f0;
    border-color: #2563eb;
}

QPushButton:pressed {
    background-color: #cbd5e1;
}

QPushButton:checked {
    background-color: #dbeafe;
    border-color: #2563eb;
    color: #1e3a8a;
}

QPushButton:disabled {
    background-color: #f1f5f9;
    color: #94a3b8;
    border-color: #e2e8f0;
}

QPushButton[role="pill"] {
    background-color: #eff6ff;
    color: #1d4ed8;
    border: 1px solid #93c5fd;
    border-radius: 12px;
    padding: 3px 10px;
    font-size: 11.5px;
    font-weight: 600;
}

QPushButton[role="pill"]:hover {
    background-color: #dbeafe;
    border-color: #2563eb;
}

QPushButton[role="pill_success"] {
    background-color: #ecfdf5;
    color: #047857;
    border: 1px solid #6ee7b7;
    border-radius: 12px;
    padding: 3px 10px;
    font-size: 11.5px;
    font-weight: 600;
}

QPushButton[role="pill_success"]:hover {
    background-color: #d1fae5;
    border-color: #059669;
}

QPushButton[role="pill_warning"] {
    background-color: #fef3c7;
    color: #92400e;
    border: 1px solid #f59e0b;
    border-radius: 12px;
    padding: 3px 10px;
    font-size: 11.5px;
    font-weight: 600;
}

QPushButton[role="pill_warning"]:hover {
    background-color: #fde68a;
}

QPushButton[role="danger"], QPushButton#btn_danger {
    background-color: #dc2626;
    color: #ffffff;
    border: 1px solid #b91c1c;
}

QPushButton[role="danger"]:hover, QPushButton#btn_danger:hover {
    background-color: #b91c1c;
}

QToolButton#btn_primary, QPushButton#btn_primary {
    background-color: #2563eb;
    color: #ffffff;
    border: 1px solid #1d4ed8;
}

QToolButton#btn_primary:hover, QPushButton#btn_primary:hover {
    background-color: #1d4ed8;
}

QToolButton#btn_success, QPushButton#btn_success {
    background-color: #059669;
    color: #ffffff;
    border: 1px solid #047857;
}

QToolButton#btn_success:hover, QPushButton#btn_success:hover {
    background-color: #047857;
}

QPushButton#btn_warning {
    background-color: #d97706;
    color: #ffffff;
    border: 1px solid #b45309;
    font-weight: 600;
}

QPushButton#btn_warning:hover {
    background-color: #b45309;
    border-color: #92400e;
}

/* ComboBox */
QComboBox {
    background-color: #ffffff;
    color: #0f172a;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 5px 10px;
    min-height: 22px;
}

QComboBox:hover {
    border-color: #2563eb;
}

QComboBox:focus {
    border-color: #2563eb;
}

QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: center right;
    width: 22px;
    border: none;
}

QComboBox QAbstractItemView {
    background-color: #ffffff;
    color: #0f172a;
    border: 1px solid #94a3b8;
    selection-background-color: #2563eb;
    selection-color: #ffffff;
    outline: none;
    padding: 3px;
}

/* TabWidget & TabBar */
QTabWidget::pane {
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    background-color: #ffffff;
    top: -1px;
}

QTabBar::tab {
    background-color: #f1f5f9;
    color: #334155;
    border: 1px solid #cbd5e1;
    border-bottom: none;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    padding: 7px 14px;
    margin-right: 3px;
    font-weight: 600;
}

QTabBar::tab:selected {
    background-color: #ffffff;
    color: #1d4ed8;
    border-bottom: 2px solid #2563eb;
}

QTabBar::tab:focus {
    border: 2px solid #2563eb;
    color: #0f172a;
}

QTabBar::tab:hover:!selected {
    background-color: #e2e8f0;
    color: #0f172a;
}

/* GroupBox */
QGroupBox {
    background-color: #ffffff;
    color: #0f172a;
    border: 1px solid #cbd5e1;
    border-radius: 8px;
    margin-top: 12px;
    padding: 14px 10px 10px 10px;
    font-weight: 600;
}

QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 10px;
    padding: 0 6px;
    color: #1e3a8a;
    background-color: #f8fafc;
}

/* CheckBox & RadioButton */
QCheckBox, QRadioButton {
    color: #0f172a;
    spacing: 8px;
    background: transparent;
}

QCheckBox:focus, QRadioButton:focus {
    border: 1px dashed #2563eb;
    border-radius: 4px;
}

QCheckBox::indicator:focus, QRadioButton::indicator:focus {
    border-color: #2563eb;
}

QCheckBox:disabled, QRadioButton:disabled {
    color: #94a3b8;
}

QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1.5px solid #64748b;
    background-color: #ffffff;
}

QCheckBox::indicator:hover {
    border-color: #2563eb;
}

QCheckBox::indicator:checked {
    background-color: #2563eb;
    border-color: #1d4ed8;
}

QRadioButton::indicator {
    width: 16px;
    height: 16px;
    border-radius: 9px;
    border: 1.5px solid #64748b;
    background-color: #ffffff;
}

QRadioButton::indicator:hover {
    border-color: #2563eb;
}

QRadioButton::indicator:checked {
    background-color: #2563eb;
    border: 4px solid #bfdbfe;
}

/* Splitter */
QSplitter::handle {
    background-color: #e2e8f0;
    width: 3px;
    height: 3px;
}

QSplitter::handle:hover {
    background-color: #2563eb;
}

/* List & Thumbnails */
QListWidget {
    background-color: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 8px;
    padding: 4px;
    outline: none;
}

QListWidget:focus {
    border: 2px solid #2563eb;
}

QListWidget::item {
    background-color: #f8fafc;
    border: 1px solid #e2e8f0;
    border-radius: 6px;
    padding: 8px;
    margin: 4px 2px;
    color: #0f172a;
}

QListWidget::item:hover {
    background-color: #f1f5f9;
    border-color: #3b82f6;
}

QListWidget::item:selected {
    background-color: #eff6ff;
    border: 2px solid #2563eb;
    color: #1e3a8a;
}

/* Text Editor & TextBrowser */
QTextEdit, QPlainTextEdit, QTextBrowser {
    background-color: #ffffff;
    color: #0f172a;
    border: 1px solid #cbd5e1;
    border-radius: 8px;
    padding: 10px;
    selection-background-color: #bfdbfe;
    selection-color: #1e3a8a;
}

QTextEdit, QPlainTextEdit {
    font-family: 'David', 'Arial', sans-serif;
    font-size: 16px;
    line-height: 1.5;
}

QTextEdit:focus, QPlainTextEdit:focus {
    border: 1px solid #2563eb;
}

/* Graphics View / Canvas */
QGraphicsView {
    background-color: #f1f5f9;
    border: 1px solid #cbd5e1;
    border-radius: 8px;
}

/* Progress Bar */
QProgressBar {
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    text-align: center;
    background-color: #f1f5f9;
    color: #0f172a;
    font-weight: bold;
    height: 18px;
}

QProgressBar::chunk {
    background-color: #2563eb;
    border-radius: 5px;
}

/* Status Bar */
QStatusBar {
    background-color: #ffffff;
    border-top: 1px solid #e2e8f0;
    color: #475569;
    font-size: 12px;
    padding: 2px 8px;
}

/* ScrollBars (Vertical & Horizontal) */
QScrollBar:vertical {
    border: none;
    background: #f8fafc;
    width: 10px;
    margin: 0px;
}

QScrollBar::handle:vertical {
    background: #cbd5e1;
    min-height: 24px;
    border-radius: 5px;
}

QScrollBar::handle:vertical:hover {
    background: #94a3b8;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

QScrollBar:horizontal {
    border: none;
    background: #f8fafc;
    height: 10px;
    margin: 0px;
}

QScrollBar::handle:horizontal {
    background: #cbd5e1;
    min-width: 24px;
    border-radius: 5px;
}

QScrollBar::handle:horizontal:hover {
    background: #94a3b8;
}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0px;
}

/* Dialogs & Tables */
QDialog {
    background-color: #f8fafc;
    color: #0f172a;
}

QTableWidget {
    background-color: #ffffff;
    alternate-background-color: #f8fafc;
    border: 1px solid #cbd5e1;
    gridline-color: #e2e8f0;
    color: #0f172a;
    border-radius: 6px;
    selection-background-color: #dbeafe;
    selection-color: #1e3a8a;
}

QTableWidget::item {
    padding: 6px;
}

QTableWidget::item:selected {
    background-color: #dbeafe;
    color: #1e3a8a;
}

QHeaderView::section {
    background-color: #f1f5f9;
    color: #1e293b;
    padding: 6px;
    border: 1px solid #cbd5e1;
    font-weight: bold;
}

QLineEdit {
    background-color: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 6px 10px;
    color: #0f172a;
}

QLineEdit:focus {
    border-color: #2563eb;
}
"""
