# -*- coding: utf-8 -*-
"""
Ohr HaKsav - About Dialog
Displays app information, 3D logo, dynamic version details, and user guide link.
Fully theme-aware (WCAG AA contrast in both Light and Dark modes) and localized (EN/HE).
"""

import html
import os
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QTextBrowser
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPixmap, QIcon

from core.resources import get_resource_path, get_app_version
from ui.i18n import t, get_current_language
from ui.theme import get_html_palette


class AboutDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.is_hebrew = (get_current_language() == "he")
        self.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft if self.is_hebrew else Qt.LayoutDirection.LeftToRight
        )
        self.setWindowTitle(t("about_title"))
        self.resize(600, 560)

        ico_path = get_resource_path(os.path.join("assets", "ohr_haksav.ico"))
        if not os.path.exists(ico_path):
            ico_path = get_resource_path(os.path.join("assets", "ohr_haksav.png"))
        if os.path.exists(ico_path):
            self.setWindowIcon(QIcon(ico_path))

        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(20, 20, 20, 20)

        # Top Header with 3D Logo
        hdr_layout = QHBoxLayout()
        hdr_layout.setSpacing(14)
        logo_path = get_resource_path(os.path.join("assets", "ohr_haksav.png"))

        if os.path.exists(logo_path):
            lbl_img = QLabel()
            pix = QPixmap(logo_path).scaled(
                104, 104,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation
            )
            lbl_img.setPixmap(pix)
            hdr_layout.addWidget(lbl_img)

        # Title Info (uses theme semantic roles — zero hardcoded dark-mode pastels!)
        title_box = QVBoxLayout()
        title_box.setSpacing(4)
        lbl_title = QLabel("Ohr HaKsav  •  אור הכתב")
        lbl_title.setProperty("role", "accent")
        lbl_title.setStyleSheet("font-size: 21px; font-weight: bold;")
        title_box.addWidget(lbl_title)

        ver_str = get_app_version()
        lbl_ver = QLabel(t("about_version", version=ver_str))
        lbl_ver.setProperty("role", "success")
        lbl_ver.setStyleSheet("font-size: 13px; font-weight: 600;")
        title_box.addWidget(lbl_ver)

        lbl_sub = QLabel(t("about_subtitle_lines"))
        lbl_sub.setProperty("role", "muted")
        lbl_sub.setStyleSheet("font-size: 12px;")
        lbl_sub.setWordWrap(True)
        title_box.addWidget(lbl_sub)

        hdr_layout.addLayout(title_box)
        hdr_layout.addStretch()
        layout.addLayout(hdr_layout)

        # Theme-adaptive HTML Content
        pal = get_html_palette(widget=self.parent() or self)
        dir_style = "direction: rtl; text-align: right;" if self.is_hebrew else "direction: ltr; text-align: left;"
        features_html = ""
        for line in t("about_features").splitlines():
            clean = line.lstrip("• ").strip()
            if clean:
                features_html += f"<li style='margin-bottom: 5px;'>{html.escape(clean)}</li>"

        browser = QTextBrowser()
        browser.setOpenExternalLinks(True)
        browser.setHtml(f"""
        <div style="font-family: 'Segoe UI', Arial, sans-serif; line-height: 1.6; color: {pal['text']}; {dir_style}">
            <p style="margin-top: 2px;">
                <b style="color: {pal['heading']}; font-size: 14px;">{html.escape(t('about_what_title'))}</b><br>
                {html.escape(t('about_desc'))}
            </p>
            <p style="margin-bottom: 4px;">
                <b style="color: {pal['heading']}; font-size: 14px;">{html.escape(t('about_capabilities_title'))}</b>
            </p>
            <ul style="margin-top: 4px; padding-left: 20px; padding-right: 20px;">
                {features_html}
            </ul>
            <p style="margin-bottom: 8px;">
                <b style="color: {pal['success']}; font-size: 14px;">{html.escape(t('about_privacy_title'))}</b><br>
                {html.escape(t('about_privacy_text'))}
            </p>
            <div style="margin-top: 8px; padding: 10px 12px; border-radius: 8px; border: 1px solid {pal['card_border']}; background: {pal['card_bg']};">
                <b style="color: {pal['heading']}; font-size: 13.5px;">{html.escape(t('about_terms_title'))}</b><br>
                <span>{html.escape(t('about_terms_text'))}</span>
            </div>
            <p style="margin-top: 10px; margin-bottom: 0;">
                <b style="color: {pal['heading']}; font-size: 13.5px;">{html.escape(t('about_support_title'))}</b><br>
                {html.escape(t('about_support_text')).replace('support@torahdesk.org', '<a href="mailto:support@torahdesk.org?subject=Ohr%20HaKsav%20Desktop%20Support">support@torahdesk.org</a>')}
            </p>
        </div>
        """)
        layout.addWidget(browser, 1)

        btn_row = QHBoxLayout()
        btn_guide = QPushButton(t("about_guide_btn"))
        btn_guide.clicked.connect(self._open_guide)
        btn_row.addWidget(btn_guide)

        btn_row.addStretch()

        btn_close = QPushButton(t("about_close_btn"))
        btn_close.setObjectName("btn_primary")
        btn_close.clicked.connect(self.accept)
        btn_row.addWidget(btn_close)

        layout.addLayout(btn_row)

    def _open_guide(self):
        self.accept()
        parent = self.parent()
        if parent and hasattr(parent, "open_help_dialog"):
            parent.open_help_dialog()
