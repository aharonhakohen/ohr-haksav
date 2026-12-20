# -*- coding: utf-8 -*-
"""
Ohr HaKsav - Unified Word Export Options Dialog (v1.6)
Allows choosing title, subtitle, author, Hebrew font, and Sefer / Kuntres layout
(Standard Pages, Continuous Flow, or Traditional Two-Column Sefer Layout).
Fully localized (EN/HE) with automatic RTL layout direction.
"""

from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel,
    QLineEdit, QComboBox, QCheckBox, QPushButton, QGroupBox
)
from PyQt6.QtCore import Qt

from ui.i18n import t, get_current_language


class WordExportDialog(QDialog):
    def __init__(self, parent=None, english_mode: bool = False):
        super().__init__(parent)
        self.english_mode = bool(english_mode)
        self.is_hebrew = (get_current_language() == "he")
        self.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft if self.is_hebrew else Qt.LayoutDirection.LeftToRight
        )
        self.setWindowTitle(t("export_dialog_title"))
        self.resize(480, 360)
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        hdr = QLabel(t("export_header"))
        hdr.setProperty("role", "heading")
        hdr.setStyleSheet("font-size: 15px; font-weight: bold;")
        layout.addWidget(hdr)

        grp_meta = QGroupBox(t("export_grp_meta"))
        form = QFormLayout(grp_meta)
        form.setSpacing(8)

        default_doc_title = "Handwritten Notes" if self.english_mode else t("export_default_title")
        meta_dir = Qt.LayoutDirection.LeftToRight if self.english_mode else Qt.LayoutDirection.RightToLeft

        self.inp_title = QLineEdit(default_doc_title)
        self.inp_title.setLayoutDirection(meta_dir)
        form.addRow(t("export_lbl_title"), self.inp_title)

        self.inp_subtitle = QLineEdit("")
        self.inp_subtitle.setLayoutDirection(meta_dir)
        self.inp_subtitle.setPlaceholderText("" if self.english_mode else t("export_subtitle_placeholder"))
        form.addRow(t("export_lbl_subtitle"), self.inp_subtitle)

        self.inp_author = QLineEdit("")
        self.inp_author.setLayoutDirection(meta_dir)
        self.inp_author.setPlaceholderText("" if self.english_mode else t("export_author_placeholder"))
        form.addRow(t("export_lbl_author"), self.inp_author)
        layout.addWidget(grp_meta)

        grp_fmt = QGroupBox(t("export_grp_fmt"))
        fmt_form = QFormLayout(grp_fmt)
        fmt_form.setSpacing(8)

        self.cmb_layout = QComboBox()
        self.cmb_layout.addItem(t("export_layout_standard"), "standard")
        self.cmb_layout.addItem(t("export_layout_continuous"), "continuous")
        self.cmb_layout.addItem(t("export_layout_two_column"), "two_column")
        fmt_form.addRow(t("export_lbl_layout"), self.cmb_layout)

        self.cmb_font = QComboBox()
        self.cmb_font.addItems(["David", "FrankRuehl", "Miriam", "Narkisim", "Times New Roman"])
        if self.english_mode:
            idx = self.cmb_font.findText("David")
            if idx >= 0:
                self.cmb_font.setCurrentIndex(idx)
        fmt_form.addRow(t("export_lbl_font"), self.cmb_font)

        self.cmb_en_font = QComboBox()
        self.cmb_en_font.addItem(t("export_en_font_match"), "")
        for ef in ("Calibri", "Times New Roman", "Arial", "Georgia"):
            self.cmb_en_font.addItem(ef, ef)
        if self.english_mode:
            idx_e = self.cmb_en_font.findData("Calibri")
            if idx_e >= 0:
                self.cmb_en_font.setCurrentIndex(idx_e)
        fmt_form.addRow(t("export_lbl_en_font"), self.cmb_en_font)

        self.cmb_direction = QComboBox()
        self.cmb_direction.addItem(t("export_dir_auto"), "auto")
        self.cmb_direction.addItem(t("export_dir_ltr"), "ltr")
        self.cmb_direction.addItem(t("export_dir_rtl"), "rtl")
        fmt_form.addRow(t("export_lbl_direction"), self.cmb_direction)

        self.chk_smart_structure = QCheckBox(t("export_chk_smart_structure"))
        self.chk_smart_structure.setChecked(True)
        fmt_form.addRow("", self.chk_smart_structure)

        self.chk_headers = QCheckBox(t("export_chk_headers"))
        self.chk_headers.setChecked(True)
        fmt_form.addRow("", self.chk_headers)
        layout.addWidget(grp_fmt)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_cancel = QPushButton(t("export_btn_cancel"))
        btn_cancel.clicked.connect(self.reject)
        btn_ok = QPushButton(t("export_btn_save"))
        btn_ok.setObjectName("btn_primary")
        btn_ok.setDefault(True)
        btn_ok.clicked.connect(self.accept)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_ok)
        layout.addLayout(btn_row)

    def get_options(self) -> dict:
        default_doc_title = "Handwritten Notes" if self.english_mode else t("export_default_title")
        return {
            "title": self.inp_title.text().strip() or default_doc_title,
            "subtitle": self.inp_subtitle.text().strip(),
            "author": self.inp_author.text().strip(),
            "layout_mode": self.cmb_layout.currentData(),
            "font_name": self.cmb_font.currentText(),
            "english_font_name": self.cmb_en_font.currentData() or None,
            "base_direction": self.cmb_direction.currentData() or "auto",
            "smart_structure": self.chk_smart_structure.isChecked(),
            "include_page_headers": self.chk_headers.isChecked(),
        }
