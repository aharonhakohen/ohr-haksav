# -*- coding: utf-8 -*-
"""
Ohr HaKsav - Interactive User Guide & Training Tutorial Dialog (v1.6)
Provides accurate, theme-aware, bilingual (EN/HE) documentation on studio features,
offline OCR workflow, keyboard shortcuts, and the Self-Learning Handwriting Studio.
"""

import html
import os
import webbrowser
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QTabWidget, QTextBrowser, QFrame
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QIcon, QPixmap

from core.resources import get_resource_path, get_app_version
from ui.i18n import t, get_current_language
from ui.theme import get_html_palette

DOCS_ONLINE_URL = "https://github.com/aharonhakohen/ohr-haksav#readme"


class HelpTutorialDialog(QDialog):
    def __init__(self, parent=None, initial_tab: int = 0):
        super().__init__(parent)
        self.setWindowTitle(t("help_dialog_title"))
        self.resize(860, 680)
        self.setMinimumSize(700, 520)

        ico_path = get_resource_path(os.path.join("assets", "ohr_haksav.ico"))
        if not os.path.exists(ico_path):
            ico_path = get_resource_path(os.path.join("assets", "ohr_haksav.png"))
        if os.path.exists(ico_path):
            self.setWindowIcon(QIcon(ico_path))

        self.is_hebrew = (get_current_language() == "he")
        self.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft if self.is_hebrew else Qt.LayoutDirection.LeftToRight
        )

        self._init_ui(initial_tab)

    def _init_ui(self, initial_tab: int):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(18, 16, 18, 16)
        main_layout.setSpacing(12)

        # Theme-friendly Header Card
        hdr_frame = QFrame()
        hdr_frame.setProperty("role", "info_card")
        hdr_box = QHBoxLayout(hdr_frame)
        hdr_box.setContentsMargins(16, 12, 16, 12)
        hdr_box.setSpacing(14)

        logo_path = get_resource_path(os.path.join("assets", "ohr_haksav.png"))
        if os.path.exists(logo_path):
            lbl_logo = QLabel()
            pix = QPixmap(logo_path).scaled(
                44, 44,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation
            )
            lbl_logo.setPixmap(pix)
            hdr_box.addWidget(lbl_logo)

        title_vbox = QVBoxLayout()
        title_vbox.setSpacing(2)

        lbl_hdr_title = QLabel(
            "אור הכתב — מדריך למשתמש, הדרכה ואימון המערכת" if self.is_hebrew
            else "Ohr HaKsav — User Guide & Interactive Tutorial"
        )
        lbl_hdr_title.setProperty("role", "heading")
        title_vbox.addWidget(lbl_hdr_title)

        lbl_hdr_sub = QLabel(
            "מדריך מקיף לסריקת מחברות ו-PDF, פענוח עברי ודו-לשוני, אימון בנק הזיכרון וניהול פרופילים" if self.is_hebrew
            else "Comprehensive guide to digitizing handwritten Torah notes & PDFs, bilingual OCR, and the Self-Learning Memory Studio."
        )
        lbl_hdr_sub.setProperty("role", "muted")
        lbl_hdr_sub.setStyleSheet("font-size: 12px;")
        title_vbox.addWidget(lbl_hdr_sub)

        hdr_box.addLayout(title_vbox)
        hdr_box.addStretch()

        ver_str = get_app_version()
        badge_offline = QLabel(
            f"v{ver_str} • אופליין מלא 100%" if self.is_hebrew else f"v{ver_str} • 100% Offline"
        )
        badge_offline.setProperty("role", "success")
        badge_offline.setStyleSheet("font-size: 12px; font-weight: bold;")
        hdr_box.addWidget(badge_offline)

        main_layout.addWidget(hdr_frame)

        # Tab Widget — styled cleanly by global Light/Dark QSS
        self.tabs = QTabWidget()

        self.browser_quickstart = QTextBrowser()
        self.browser_training = QTextBrowser()
        self.browser_tools = QTextBrowser()
        self.browser_shortcuts = QTextBrowser()
        self.browser_offline = QTextBrowser()

        for b in [
            self.browser_quickstart,
            self.browser_training,
            self.browser_tools,
            self.browser_shortcuts,
            self.browser_offline,
        ]:
            b.setOpenExternalLinks(True)
            b.setFrameShape(QFrame.Shape.NoFrame)

        self._populate_tabs_content()

        self.tabs.addTab(self.browser_quickstart, t("help_tab_quickstart"))
        self.tabs.addTab(self.browser_training, t("help_tab_training"))
        self.tabs.addTab(self.browser_tools, t("help_tab_tools"))
        self.tabs.addTab(self.browser_shortcuts, t("help_tab_shortcuts"))
        self.tabs.addTab(self.browser_offline, t("help_tab_offline"))

        if 0 <= initial_tab < self.tabs.count():
            self.tabs.setCurrentIndex(initial_tab)

        main_layout.addWidget(self.tabs, 1)

        # Bottom Action Bar
        bottom_bar = QHBoxLayout()
        bottom_bar.setSpacing(10)

        self.btn_open_memory = QPushButton(t("help_btn_open_memory"))
        self.btn_open_memory.setObjectName("btn_success")
        self.btn_open_memory.clicked.connect(self._handle_open_memory)
        bottom_bar.addWidget(self.btn_open_memory)

        btn_online = QPushButton("🌐 " + ("תיעוד מקוון" if self.is_hebrew else "Online Docs"))
        btn_online.clicked.connect(lambda: webbrowser.open(DOCS_ONLINE_URL))
        bottom_bar.addWidget(btn_online)

        bottom_bar.addStretch()

        btn_close = QPushButton(t("help_btn_close"))
        btn_close.setObjectName("btn_primary")
        btn_close.clicked.connect(self.accept)
        bottom_bar.addWidget(btn_close)

        main_layout.addLayout(bottom_bar)

    def _handle_open_memory(self):
        self.accept()
        parent = self.parent()
        if parent and hasattr(parent, "open_dictionary_manager"):
            parent.open_dictionary_manager()

    def _populate_tabs_content(self):
        pal = get_html_palette(widget=self.parent() or self)
        ver = html.escape(get_app_version())
        if self.is_hebrew:
            self._populate_hebrew_content(pal, ver)
        else:
            self._populate_english_content(pal, ver)

    def _kbd_style(self, p: dict) -> str:
        return (
            f"background-color: {p['code_bg']}; color: {p['code_text']}; "
            f"border: 1px solid {p['card_border']}; border-radius: 3px; "
            f"padding: 1px 5px; font-family: Consolas, monospace; font-size: 12px;"
        )

    def _populate_english_content(self, p: dict, ver: str):
        kbd = self._kbd_style(p)
        code = f"background-color: {p['code_bg']}; color: {p['code_text']}; padding: 1px 4px; border-radius: 3px;"

        # 1. Quick Start
        self.browser_quickstart.setHtml(f"""
        <div style="font-family: 'Segoe UI', Arial, sans-serif; line-height: 1.65; color: {p['text']};">
            <h2 style="color: {p['heading']}; margin-top: 0;">🚀 3-Step Quick Start Workflow</h2>
            <p><b>Ohr HaKsav (אור הכתב)</b> turns handwritten Torah notebooks, looseleaf shiur notes, and multi-page PDFs into editable, formatted digital documents — <b>100% offline</b>.</p>

            <table style="width: 100%; border-collapse: separate; border-spacing: 0 10px;">
                <tr>
                    <td style="width: 44px; vertical-align: top;">
                        <div style="background-color: #2563eb; color: #ffffff; width: 34px; height: 34px; border-radius: 17px; text-align: center; line-height: 34px; font-weight: bold; font-size: 15px;">1</div>
                    </td>
                    <td style="background-color: {p['card_bg']}; border: 1px solid {p['card_border']}; border-radius: 8px; padding: 12px;">
                        <b style="font-size: 14px; color: {p['subheading']};">Attach Photos or Multi-Page PDFs (Ctrl+O)</b><br>
                        Click <b>📁 Add Pages</b> or drag &amp; drop photos/PDFs directly onto the window. Supported formats: <b>PDF, JPG, PNG, WEBP, TIFF, BMP</b>. Open two-page spreads can be split in Hebrew order (Right → Left) with <b>📖 Split 2-Pg</b>.
                    </td>
                </tr>
                <tr>
                    <td style="width: 44px; vertical-align: top;">
                        <div style="background-color: #059669; color: #ffffff; width: 34px; height: 34px; border-radius: 17px; text-align: center; line-height: 34px; font-weight: bold; font-size: 15px;">2</div>
                    </td>
                    <td style="background-color: {p['card_bg']}; border: 1px solid {p['card_border']}; border-radius: 8px; padding: 12px;">
                        <b style="font-size: 14px; color: {p['subheading']};">Choose Language &amp; Run Offline OCR (F5 / Shift+F5)</b><br>
                        Pick <b>🌐 Hebrew</b>, <b>🌐 Hebrew + English</b> (reads mixed lines together), or <b>🌐 English</b> on the toolbar. Click <b>⚡ Scan</b> for the active page or <i>Scan All Unscanned Pages</i> for batch mode — you can cancel anytime with <b>⏹ Cancel Scan</b>.
                    </td>
                </tr>
                <tr>
                    <td style="width: 44px; vertical-align: top;">
                        <div style="background-color: #d97706; color: #ffffff; width: 34px; height: 34px; border-radius: 17px; text-align: center; line-height: 34px; font-weight: bold; font-size: 15px;">3</div>
                    </td>
                    <td style="background-color: {p['card_bg']}; border: 1px solid {p['card_border']}; border-radius: 8px; padding: 12px;">
                        <b style="font-size: 14px; color: {p['subheading']};">Proofread, Teach &amp; Export (Ctrl+L / Ctrl+E)</b><br>
                        Press <span style="{kbd}">F8</span> to jump between uncertain lines, fix misread words (or right-click any word to teach it instantly), review rules in <b>🎓 Save &amp; Learn</b>, and export to <b>Microsoft Word (.docx)</b> (including Two-Column Sefer layout) or <b>Plain Text (.txt)</b>.
                    </td>
                </tr>
            </table>

            <div style="background-color: {p['callout_bg']}; border-left: 4px solid {p['callout_border']}; padding: 10px 14px; border-radius: 4px; margin-top: 12px;">
                <b>💡 Pro Tip:</b> Hold <span style="{kbd}">Ctrl</span> + Mouse Wheel to zoom the image (plain wheel scrolls vertically). Use <span style="{kbd}">Ctrl+R</span> to draw a lasso box around a margin note (<i>hagahah</i>) and scan just that region!
            </div>
        </div>
        """)

        # 2. Training the System
        self.browser_training.setHtml(f"""
        <div style="font-family: 'Segoe UI', Arial, sans-serif; line-height: 1.65; color: {p['text']};">
            <h2 style="color: {p['success']}; margin-top: 0;">🧠 Self-Learning Handwriting Memory Studio</h2>
            <p>Every scribe writes unique cursive strokes and personal abbreviations. Ohr HaKsav's <b>Memory Studio</b> learns cleanly from your proofreading — always keeping you 100% in control of what gets saved.</p>

            <h3 style="color: {p['subheading']}; margin-bottom: 6px;">4 Easy Ways to Teach Your Handwriting Profile:</h3>
            <ol style="padding-left: 20px;">
                <li style="margin-bottom: 8px;"><b>Review &amp; Save Proofreading Fixes (<span style="{kbd}">Ctrl+L</span>):</b> Edit any misread words in the editor, then click <b>🎓 Save &amp; Learn</b>. The review dialog shows only your <i>new</i> edits with surrounding sentence context, lets you confirm the target profile, uncheck one-time rewrites, and check <b>⚡ Also apply these fixes to other scanned pages now</b> to update the rest of your notebook in milliseconds!</li>
                <li style="margin-bottom: 8px;"><b>Right-Click Instant Teach:</b> Highlight any misread word in the editor, right-click, and choose <b>🎓 Teach OCR Correction for Selection...</b> to save the rule and fix all occurrences in 1 step.</li>
                <li style="margin-bottom: 8px;"><b>Learn Inside Find &amp; Replace (<span style="{kbd}">Ctrl+H</span>):</b> Check <b>🎓 Also learn as OCR rule</b> while replacing a recurring typo across a page or entire notebook.</li>
                <li style="margin-bottom: 8px;"><b>Quick Add &amp; Inline Edit in Memory Studio (<span style="{kbd}">Ctrl+M</span>):</b> Add rules directly from the Quick Add bar, double-click any cell to edit inline, filter between <i>My Learned Rules</i> and <i>Built-in Defaults</i>, or select multiple rows to delete.</li>
            </ol>

            <h3 style="color: {p['subheading']}; margin-top: 16px; margin-bottom: 6px;">Inspect, Undo &amp; Roll Back Anytime:</h3>
            <ul>
                <li><b>Clickable Auto-Fixes Pill:</b> Whenever rules auto-correct text on a page, click the green <b>✨ N auto-fixes ▾</b> pill above the editor to see exact <span style="{code}">OCR Read → Auto-Corrected</span> pairs and click <b>↩ Undo &amp; Disable</b> on any unwanted rule in 1 click!</li>
                <li><b>🕘 History &amp; Undo Tab:</b> Open <b>Memory Studio (<span style="{kbd}">Ctrl+M</span>) → History &amp; Undo</b> to inspect recent learning sessions and revert the entire last batch with <b>↩ Undo Last Learning Session</b>.</li>
                <li><b>Zero Silent Surprises:</b> Exporting or closing never saves unreviewed rules behind your back — you always get a clean review or <i>Skip Learning</i> choice.</li>
            </ul>

            <h3 style="color: {p['subheading']}; margin-top: 16px; margin-bottom: 6px;">Multi-Scribe Profiles &amp; Rule Stacking:</h3>
            <p>Create separate profiles (e.g., <i>"Rebbe's Shiur"</i>, <i>"Chavrusa"</i>, <i>"Personal Notes"</i>) from the toolbar profile dropdown. In <b>Memory Studio → Profiles &amp; Scribes</b>, check <b>Stack in OCR</b> to combine multiple profiles simultaneously (shown as <span style="{code}">(+1)</span> on the profile button).</p>
        </div>
        """)

        # 3. Studio Tools
        self.browser_tools.setHtml(f"""
        <div style="font-family: 'Segoe UI', Arial, sans-serif; line-height: 1.65; color: {p['text']};">
            <h2 style="color: {p['heading']}; margin-top: 0;">🛠️ Studio Tools &amp; Interface Guide</h2>

            <h3 style="color: {p['subheading']}; margin-bottom: 6px;">1. Notebook Pages Sidebar</h3>
            <ul>
                <li><b>Multi-Format Support:</b> Load images or multi-page PDFs (automatically rendered into crisp high-DPI pages).</li>
                <li><b>Drag-and-Drop Reordering:</b> Reorder pages with drag-and-drop or the ▲/▼ buttons; remove a page safely with confirmation.</li>
                <li><b>Notebook Projects (.ksav):</b> Save and reopen full multi-page projects (<span style="{kbd}">Ctrl+Alt+S</span> / <span style="{kbd}">Ctrl+Shift+O</span>) including page order, edits, and linked handwriting profile.</li>
            </ul>

            <h3 style="color: {p['subheading']}; margin-top: 14px; margin-bottom: 6px;">2. High-Resolution Document Viewer</h3>
            <ul>
                <li><b>Automatic Looseleaf &amp; Desk Cleaning:</b> Flattens tilted pages on dark desks and cleans binder holes, red margin lines, and pale blue ruled lines automatically.</li>
                <li><b>Region Lasso (<span style="{kbd}">Ctrl+R</span>):</b> Toggle <b>✂ Region</b> and drag a rectangle around a margin note (<i>hagahah</i>) or paragraph to OCR just that area and insert it at your cursor (press <span style="{kbd}">Esc</span> to cancel).</li>
                <li><b>Two-Page Spread Splitter (📖 Split 2-Pg):</b> Splits an open notebook photo into Right Page → Left Page (Hebrew reading order).</li>
                <li><b>Ink Enhancer (<span style="{kbd}">Ctrl+I</span>), Fit &amp; Fit Width:</b> Boost faint pencil contrast, view live zoom %, fit whole page (<span style="{kbd}">Ctrl+0</span>) or fit page width.</li>
                <li><b>Synchronized Line Highlights:</b> Click any blue line box on the photo to jump to that line in the editor (and vice versa).</li>
            </ul>

            <h3 style="color: {p['subheading']}; margin-top: 14px; margin-bottom: 6px;">3. Proofreader &amp; Bilingual Text Editor</h3>
            <ul>
                <li><b>Auto RTL / LTR Direction:</b> Native Hebrew RTL editing automatically switches to LTR when <b>🌐 English</b> OCR mode is selected.</li>
                <li><b>Low-Confidence Line Jump (<span style="{kbd}">F8</span>):</b> Amber highlights mark lower-confidence OCR lines so you can proofread the trickiest lines first.</li>
                <li><b>Inline Find &amp; Replace (<span style="{kbd}">Ctrl+F</span> / <span style="{kbd}">Ctrl+H</span>):</b> Search &amp; replace on the current page (with full <span style="{kbd}">Ctrl+Z</span> undo) or across every page in the notebook, plus 1-click rule learning.</li>
                <li><b>Quick Torah Abbreviations Bar:</b> Instant insertion of common Roshei Teivot (<span style="{code}">בס"ד</span>, <span style="{code}">רש"י</span>, <span style="{code}">תוס'</span>, and categorized menus).</li>
                <li><b>Word Export Layouts (<span style="{kbd}">Ctrl+E</span>):</b> Export Standard Single-Column, Continuous Flow, or Two-Column Sefer / Kuntres (<span style="{code}">טורים</span>) documents.</li>
            </ul>
        </div>
        """)

        # 4. Shortcuts
        rows = [
            ("Add Pages / PDFs", "Ctrl+O", "Attach photos or multi-page PDF documents"),
            ("Open / Save Project (.ksav)", "Ctrl+Shift+O / Ctrl+Alt+S", "Open or save a full notebook project"),
            ("Scan Active Page", "F5", "Run offline neural OCR on the selected page"),
            ("Scan All Unscanned Pages", "Shift+F5", "Batch scan all remaining pages in background"),
            ("Re-scan All Pages", "Ctrl+Shift+F5", "Re-scan every page from scratch with current settings"),
            ("Scan Drawn Region (Lasso)", "Ctrl+R (Esc cancels)", "Draw a box around a margin note or paragraph to OCR"),
            ("Save & Learn Corrections", "Ctrl+L", "Review & save proofreading fixes to your profile"),
            ("Memory Studio", "Ctrl+M", "Manage rules, profiles, history/undo & backups"),
            ("Find / Find & Replace", "Ctrl+F / Ctrl+H", "Open inline search & replace (page or whole notebook)"),
            ("Next Uncertain Line", "F8", "Jump to next amber-highlighted low-confidence line"),
            ("Export to Word (.docx)", "Ctrl+E", "Export formatted RTL or Two-Column Sefer document"),
            ("Export to Plain Text (.txt)", "Ctrl+S", "Save UTF-8 plain text file"),
            ("Toggle Ink Enhancer", "Ctrl+I", "Boost faint pencil or light ink contrast"),
            ("Rotate CW / CCW", "Ctrl+] / Ctrl+[", "Rotate current page 90° clockwise or counter-clockwise"),
            ("Zoom In / Out / Fit", "Ctrl++ / Ctrl+- / Ctrl+0", "Zoom image (or Ctrl+Mouse Wheel to zoom)"),
            ("Remove Selected Page", "Delete (in page list)", "Remove selected page (scoped to sidebar list)"),
            ("Toggle Dark / Light Theme", "Ctrl+T", "Switch between high-contrast Light and Dark themes"),
            ("Toggle Live Stats Bar", "Ctrl+Shift+S", "Show/hide word, character, and unlearned edit counters"),
            ("Check for Updates", "Ctrl+U", "Open update checker & offline share settings"),
            ("User Guide & Tutorial", "F1", "Open this interactive user guide"),
        ]
        tr_html = ""
        for idx, (act, sc, desc) in enumerate(rows):
            bg = p["table_alt_bg"] if idx % 2 else p["bg"]
            tr_html += (
                f"<tr style='background-color: {bg};'>"
                f"<td style='padding: 7px 10px; border: 1px solid {p['table_border']};'><b>{html.escape(act)}</b></td>"
                f"<td style='padding: 7px 10px; border: 1px solid {p['table_border']};'><span style='{kbd}'>{html.escape(sc)}</span></td>"
                f"<td style='padding: 7px 10px; border: 1px solid {p['table_border']};'>{html.escape(desc)}</td>"
                f"</tr>"
            )

        self.browser_shortcuts.setHtml(f"""
        <div style="font-family: 'Segoe UI', Arial, sans-serif; line-height: 1.55; color: {p['text']};">
            <h2 style="color: {p['heading']}; margin-top: 0;">⌨️ Complete Keyboard Shortcuts Reference</h2>
            <table style="width: 100%; border-collapse: collapse; margin-top: 8px; font-size: 13px;">
                <thead>
                    <tr style="background-color: {p['table_hdr_bg']}; text-align: left;">
                        <th style="padding: 8px 10px; border: 1px solid {p['table_border']}; width: 32%;">Action</th>
                        <th style="padding: 8px 10px; border: 1px solid {p['table_border']}; width: 26%;">Shortcut</th>
                        <th style="padding: 8px 10px; border: 1px solid {p['table_border']};">Description</th>
                    </tr>
                </thead>
                <tbody>{tr_html}</tbody>
            </table>
        </div>
        """)

        # 5. Offline & Privacy
        self.browser_offline.setHtml(f"""
        <div style="font-family: 'Segoe UI', Arial, sans-serif; line-height: 1.65; color: {p['text']};">
            <h2 style="color: {p['success']}; margin-top: 0;">🌐 100% Offline Privacy &amp; Domain Administration</h2>

            <h3 style="color: {p['subheading']}; margin-bottom: 6px;">Zero Cloud Dependencies &amp; Total Data Security</h3>
            <p>Ohr HaKsav is built for private Torah manuscripts, chiddushim, and air-gapped Yeshiva computer labs:</p>
            <ul>
                <li><b>Local Execution:</b> Both the Hebrew PyTorch neural model and the offline English OCR engine run 100% locally on your computer's CPU.</li>
                <li><b>Strict Air-Gap / Zero-Network Mode:</b> Enable <i>Strict Air-Gap Policy</i> in <b>Help → Check for Updates → Settings</b> (or set <span style="{code}">OHR_HAKSAV_OFFLINE_ONLY=1</span>) to disable all outbound internet checks completely (TAG / filter safe).</li>
                <li><b>Privacy Wipe:</b> On shared lab computers, use <b>File → Privacy Wipe</b> to clear active pages, session drafts, and cached PDF/split images while preserving saved profiles.</li>
                <li><b>Isolated User Data:</b> Profiles and settings live in <span style="{code}">%APPDATA%\\OhrHaKsav</span>, so upgrades never touch your personal memory banks.</li>
            </ul>

            <h3 style="color: {p['subheading']}; margin-top: 16px; margin-bottom: 6px;">Windows Server Domain &amp; Institutional Updates</h3>
            <ul>
                <li><b>UNC Network Share Updates:</b> Configure a shared folder (e.g. <span style="{code}">\\\\fileserver\\Installs\\OhrHaKsav</span>) containing <span style="{code}">version.json</span> and <span style="{code}">OhrHaKsav_Setup_v{ver}.exe</span> (or a lightweight delta patch zip). Workstations verify SHA-256 integrity and install locally with zero internet traffic.</li>
                <li><b>Windows 11 Domain Start Menu Repair:</b> Use <b>Help → Add / Repair Windows Start Menu Shortcut</b> on domain PCs with Folder Redirection.</li>
            </ul>
        </div>
        """)

    def _populate_hebrew_content(self, p: dict, ver: str):
        kbd = self._kbd_style(p)
        code = f"background-color: {p['code_bg']}; color: {p['code_text']}; padding: 1px 4px; border-radius: 3px;"

        # 1. צעדים ראשונים
        self.browser_quickstart.setHtml(f"""
        <div style="font-family: 'Segoe UI', Arial, sans-serif; line-height: 1.7; color: {p['text']}; direction: rtl; text-align: right;">
            <h2 style="color: {p['heading']}; margin-top: 0;">🚀 3 צעדים מהירים לפענוח ועריכת מחברות</h2>
            <p><b>אור הכתב</b> הופך מחברות שיעורים, דפי חידושי תורה וקבצי PDF מרובי עמודים למסמכים דיגיטליים ערוכים — <b>100% אופליין</b> ללא תלות באינטרנט.</p>

            <table style="width: 100%; border-collapse: separate; border-spacing: 0 10px;">
                <tr>
                    <td style="width: 44px; vertical-align: top;">
                        <div style="background-color: #2563eb; color: #ffffff; width: 34px; height: 34px; border-radius: 17px; text-align: center; line-height: 34px; font-weight: bold; font-size: 15px;">1</div>
                    </td>
                    <td style="background-color: {p['card_bg']}; border: 1px solid {p['card_border']}; border-radius: 8px; padding: 12px;">
                        <b style="font-size: 14px; color: {p['subheading']};">הוספת תמונות או קבצי PDF (Ctrl+O)</b><br>
                        לחצו על <b>📁 הוסף עמודים</b> או גררו תמונות וקבצי <b>PDF, JPG, PNG, WEBP, TIFF</b> ישירות לחלון. צילום של מחברת פתוחה ניתן לפצל בלחיצה לסדר עברי (ימין ← שמאל) בעזרת <b>📖 פצל 2 עמ'</b>.
                    </td>
                </tr>
                <tr>
                    <td style="width: 44px; vertical-align: top;">
                        <div style="background-color: #059669; color: #ffffff; width: 34px; height: 34px; border-radius: 17px; text-align: center; line-height: 34px; font-weight: bold; font-size: 15px;">2</div>
                    </td>
                    <td style="background-color: {p['card_bg']}; border: 1px solid {p['card_border']}; border-radius: 8px; padding: 12px;">
                        <b style="font-size: 14px; color: {p['subheading']};">בחירת שפה וסריקת OCR אופליין (F5 / Shift+F5)</b><br>
                        בחרו בסרגל העליון בין <b>🌐 עברית</b>, <b>🌐 עברית + אנגלית</b> (מזהה שתי שפות יחד אפילו באותה שורה), או <b>🌐 אנגלית</b>. לחצו <b>⚡ סריקה</b> לעמוד הנוכחי או <i>סרוק הכל</i> — וניתן לעצור בכל רגע באמצעות <b>⏹ בטל סריקה</b>.
                    </td>
                </tr>
                <tr>
                    <td style="width: 44px; vertical-align: top;">
                        <div style="background-color: #d97706; color: #ffffff; width: 34px; height: 34px; border-radius: 17px; text-align: center; line-height: 34px; font-weight: bold; font-size: 15px;">3</div>
                    </td>
                    <td style="background-color: {p['card_bg']}; border: 1px solid {p['card_border']}; border-radius: 8px; padding: 12px;">
                        <b style="font-size: 14px; color: {p['subheading']};">הגהה, לימוד וייצוא ל-Word (Ctrl+L / Ctrl+E)</b><br>
                        לחצו <span style="{kbd}">F8</span> כדי לדלג לשורות מסופקות, תקנו טעויות (או לחצו קליק ימני על מילה כדי ללמד אותה ישירות), אשרו כללים ב-<b>🎓 שמור ולמד</b>, וייצאו למסמך <b>Word (.docx)</b> (כולל עימוד ספר בשני טורים) או <b>טקסט (.txt)</b>.
                    </td>
                </tr>
            </table>

            <div style="background-color: {p['callout_bg']}; border-right: 4px solid {p['callout_border']}; padding: 10px 14px; border-radius: 4px; margin-top: 12px;">
                <b>💡 טיפ שימושי:</b> החזיקו <span style="{kbd}">Ctrl</span> + גלגלת עכבר לזום מדויק (גלגלת רגילה גוללת מעלה ומטה). לחצו <span style="{kbd}">Ctrl+R</span> כדי לסמן מסגרת סביב הגהה בצד ולסרוק רק את האזור הזה!
            </div>
        </div>
        """)

        # 2. אימון המערכת וזיכרון
        self.browser_training.setHtml(f"""
        <div style="font-family: 'Segoe UI', Arial, sans-serif; line-height: 1.7; color: {p['text']}; direction: rtl; text-align: right;">
            <h2 style="color: {p['success']}; margin-top: 0;">🧠 מנוע הזיכרון והלמידה העצמית לכתב יד</h2>
            <p>לכל כותב יש סגנון ייחודי וקיצורים אישיים. מרכז הזיכרון של 'אור הכתב' לומד מההגהות שלכם בשליטה מלאה ושקיפות מוחלטת.</p>

            <h3 style="color: {p['subheading']}; margin-bottom: 6px;">4 דרכים פשוטות לאמן את הפרופיל שלך:</h3>
            <ol style="padding-right: 20px;">
                <li style="margin-bottom: 8px;"><b>סקירה ושמירה מהירה (<span style="{kbd}">Ctrl+L</span>):</b> תקנו טעויות בעורך ולחצו <b>🎓 שמור ולמד</b>. חלון הסקירה מציג רק את התיקונים <i>החדשים</i> שלכם יחד עם הקשר המשפט, מאפשר להחליף פרופיל יעד, להסיר סימון משינויים חד-פעמיים, ולהחיל מיד את הכללים החדשים על שאר העמודים שכבר נסרקו!</li>
                <li style="margin-bottom: 8px;"><b>לימוד ישיר בקליק ימני:</b> סמנו מילה שגויה בעורך, לחצו קליק ימני ובחרו <b>🎓 למד תיקון OCR עבור הטקסט המסומן...</b> לשמירה ותיקון מיידי.</li>
                <li style="margin-bottom: 8px;"><b>לימוד מתוך חיפוש והחלפה (<span style="{kbd}">Ctrl+H</span>):</b> סמנו את <b>🎓 למד גם ככלל OCR</b> בעת החלפת טעות חוזרת בעמוד או בכל המחברת.</li>
                <li style="margin-bottom: 8px;"><b>הוספה מהירה ועריכה ישירה במרכז הזיכרון (<span style="{kbd}">Ctrl+M</span>):</b> הוסיפו כללים משורת ההוספה המהירה, לחצו פעמיים על כל תא לעריכה ישירה, סננו בין <i>הכללים שלמדתי</i> ל<i>ברירות מחדל</i>, או מחקו מספר שורות יחד.</li>
            </ol>

            <h3 style="color: {p['subheading']}; margin-top: 16px; margin-bottom: 6px;">שקיפות מלאה וביטול בלחיצה אחת:</h3>
            <ul>
                <li><b>תגית תיקונים אוטומטיים לחיצה:</b> כאשר הוחלו כללים בעמוד, לחצו על התגית הירוקה <b>✨ N תיקונים אוטומטיים ▾</b> מעל העורך כדי לראות כל זוג <span style="{code}">זיהוי OCR ← תיקון</span> וללחוץ <b>↩ בטל וכבה</b> על כל כלל לא רצוי!</li>
                <li><b>לשונית 🕘 היסטוריה וביטול:</b> פתחו את <b>מרכז הזיכרון (<span style="{kbd}">Ctrl+M</span>) ← היסטוריה וביטול</b> כדי לצפות בסשנים האחרונים ולבטל את קבוצת הלמידה האחרונה בלחיצה אחת.</li>
                <li><b>ללא שמירות שקטות מאחורי הגב:</b> ייצוא או סגירת התוכנה לעולם לא ישמרו כללים ללא אישורכם — תמיד תקבלו אפשרות לסקור או לדלג.</li>
            </ul>
        </div>
        """)

        # 3. כלי הסטודיו
        self.browser_tools.setHtml(f"""
        <div style="font-family: 'Segoe UI', Arial, sans-serif; line-height: 1.7; color: {p['text']}; direction: rtl; text-align: right;">
            <h2 style="color: {p['heading']}; margin-top: 0;">🛠️ כלי הסטודיו ומבנה הממשק</h2>

            <h3 style="color: {p['subheading']}; margin-bottom: 6px;">1. סרגל עמודי המחברת</h3>
            <ul>
                <li><b>תמיכה ב-PDF ובתמונות:</b> צירוף תמונות או קבצי PDF מרובי עמודים (נפרסים אוטומטית לעמודים חדים).</li>
                <li><b>סידור מחדש ושמירת פרויקט (.ksav):</b> גרירה לסידור עמודים, שמירה ופתיחה של מחברות שלמות כולל עריכות ופרופיל כותב (<span style="{kbd}">Ctrl+Alt+S</span> / <span style="{kbd}">Ctrl+Shift+O</span>).</li>
            </ul>

            <h3 style="color: {p['subheading']}; margin-top: 14px; margin-bottom: 6px;">2. צג התמונה ברזולוציה גבוהה</h3>
            <ul>
                <li><b>ניקוי דף אוטומטי:</b> יישור פרספקטיבה, חיתוך שולחן כהה וניקוי חורי תיוק, קו שוליים אדום ושורות תכלת.</li>
                <li><b>סריקת אזור (<span style="{kbd}">Ctrl+R</span>):</b> לחצו על <b>✂ אזור</b> וסמנו מלבן סביב הגהה בצד או פסקה (לחיצה על <span style="{kbd}">Esc</span> מבטלת).</li>
                <li><b>פיצול מחברת פתוחה (📖 פצל 2 עמ'):</b> מפצל צילום כפול לעמוד ימני ואחריו עמוד שמאלי.</li>
                <li><b>משפר דיו (<span style="{kbd}">Ctrl+I</span>), התאמה לרוחב וזום חי:</b> הדגשת עפרון חלש, תצוגת אחוזי זום, התאמה לחלון ולרוחב.</li>
            </ul>

            <h3 style="color: {p['subheading']}; margin-top: 14px; margin-bottom: 6px;">3. עורך הטקסט וההגהה</h3>
            <ul>
                <li><b>כיוון RTL / LTR אוטומטי:</b> כתיבה טבעית בעברית מימין לשמאל, ומעבר אוטומטי ל-LTR במצב <b>🌐 אנגלית</b>.</li>
                <li><b>דילוג לשורות מסופקות (<span style="{kbd}">F8</span>):</b> הדגשה צהובה עדינה לשורות שבהן המנוע פחות בטוח.</li>
                <li><b>חיפוש והחלפה (<span style="{kbd}">Ctrl+F</span> / <span style="{kbd}">Ctrl+H</span>):</b> בעמוד הנוכחי (עם ביטול <span style="{kbd}">Ctrl+Z</span> מלא) או בכל המחברת, כולל לימוד כלל בלחיצה.</li>
                <li><b>ייצוא מעוצב ל-Word (<span style="{kbd}">Ctrl+E</span>):</b> טור אחד, זרימה רציפה, או עימוד ספר בשני טורים.</li>
            </ul>
        </div>
        """)

        # 4. קיצורי מקשים
        rows = [
            ("הוספת דפים / PDF", "Ctrl+O", "צירוף תמונות או קבצי PDF מרובי עמודים"),
            ("פתיחה / שמירת פרויקט (.ksav)", "Ctrl+Shift+O / Ctrl+Alt+S", "פתיחה או שמירה של מחברת שלמה"),
            ("סריקת העמוד הנוכחי", "F5", "הפעלת OCR אופליין על העמוד הפעיל"),
            ("סריקת כל העמודים", "Shift+F5", "סריקה ברצף של כל העמודים שטרם נסרקו"),
            ("סריקה מחדש של הכל", "Ctrl+Shift+F5", "סריקה מחדש של כל המחברת עם ההגדרות הנוכחיות"),
            ("סריקת אזור מסומן (הגהה)", "Ctrl+R (Esc לביטול)", "ציור מסגרת סביב הערת שוליים או פסקה"),
            ("שמירה ולימוד תיקונים", "Ctrl+L", "סקירה ושמירת תיקוני הגהה לזיכרון"),
            ("מרכז הזיכרון והפרופילים", "Ctrl+M", "ניהול כללים, פרופילים, היסטוריה/ביטול וגיבויים"),
            ("חיפוש / חיפוש והחלפה", "Ctrl+F / Ctrl+H", "חיפוש והחלפה בעמוד או בכל המחברת"),
            ("שורה מסופקת הבאה", "F8", "קפיצה לשורת ה-OCR המסופקת הבאה"),
            ("ייצוא ל-Word (.docx)", "Ctrl+E", "ייצוא מסמך מעוצב כולל אפשרות שני טורים"),
            ("ייצוא לטקסט (.txt)", "Ctrl+S", "שמירת קובץ טקסט UTF-8"),
            ("משפר ניגודיות ודיו", "Ctrl+I", "הדגשת עפרון או דיו חלש"),
            ("סיבוב ימינה / שמאלה", "Ctrl+] / Ctrl+[", "סיבוב 90° עם או נגד כיוון השעון"),
            ("זום והתאמה לחלון", "Ctrl++ / Ctrl+- / Ctrl+0", "הגדלה, הקטנה והתאמה (או Ctrl+גלגלת עכבר)"),
            ("הסרת עמוד נבחר", "Delete (ברשימת העמודים)", "הסרת עמוד נבחר עם אישור בטיחות"),
            ("ערכת נושא כהה / בהירה", "Ctrl+T", "מעבר בין מצב בהיר לכהה"),
            ("סרגל סטטיסטיקות חי", "Ctrl+Shift+S", "הצגה/הסתרה של מונה מילים ותיקונים"),
            ("בדיקת עדכונים", "Ctrl+U", "פתיחת חלון העדכונים והגדרות רשת מקומית"),
            ("מדריך למשתמש", "F1", "פתיחת מדריך אינטראקטיבי זה"),
        ]
        tr_html = ""
        for idx, (act, sc, desc) in enumerate(rows):
            bg = p["table_alt_bg"] if idx % 2 else p["bg"]
            tr_html += (
                f"<tr style='background-color: {bg};'>"
                f"<td style='padding: 7px 10px; border: 1px solid {p['table_border']};'><b>{html.escape(act)}</b></td>"
                f"<td style='padding: 7px 10px; border: 1px solid {p['table_border']}; direction: ltr; text-align: center;'><span style='{kbd}'>{html.escape(sc)}</span></td>"
                f"<td style='padding: 7px 10px; border: 1px solid {p['table_border']};'>{html.escape(desc)}</td>"
                f"</tr>"
            )

        self.browser_shortcuts.setHtml(f"""
        <div style="font-family: 'Segoe UI', Arial, sans-serif; line-height: 1.6; color: {p['text']}; direction: rtl; text-align: right;">
            <h2 style="color: {p['heading']}; margin-top: 0;">⌨️ טבלת קיצורי מקשים מלאה</h2>
            <table style="width: 100%; border-collapse: collapse; margin-top: 8px; font-size: 13px;">
                <thead>
                    <tr style="background-color: {p['table_hdr_bg']}; text-align: right;">
                        <th style="padding: 8px 10px; border: 1px solid {p['table_border']}; width: 32%;">פעולה</th>
                        <th style="padding: 8px 10px; border: 1px solid {p['table_border']}; width: 26%;">קיצור מקשים</th>
                        <th style="padding: 8px 10px; border: 1px solid {p['table_border']};">תיאור</th>
                    </tr>
                </thead>
                <tbody>{tr_html}</tbody>
            </table>
        </div>
        """)

        # 5. אופליין ואבטחה
        self.browser_offline.setHtml(f"""
        <div style="font-family: 'Segoe UI', Arial, sans-serif; line-height: 1.7; color: {p['text']}; direction: rtl; text-align: right;">
            <h2 style="color: {p['success']}; margin-top: 0;">🌐 פרטיות אופליין מלאה וניהול רשת מוסדי</h2>

            <h3 style="color: {p['subheading']}; margin-bottom: 6px;">אפס תלות בענן ואבטחת מידע מלאה</h3>
            <ul>
                <li><b>הרצה מקומית בלבד:</b> הן מודל ה-PyTorch לעברית והן מנוע ה-OCR לאנגלית רצים 100% על המעבד המקומי.</li>
                <li><b>מצב Air-Gap מחמיר:</b> ניתן להפעיל ב-<b>עזרה ← בדוק עדכונים ← הגדרות</b> (או דרך <span style="{code}">OHR_HAKSAV_OFFLINE_ONLY=1</span>) כדי לחסום לחלוטין כל גישה יוצאת לאינטרנט.</li>
                <li><b>מחיקת פרטיות (Privacy Wipe):</b> במחשבים משותפים, בחרו <b>קובץ ← מחיקת פרטיות</b> לניקוי דפים פתוחים וקבצי מטמון זמניים תוך שמירה מלאה על הפרופילים.</li>
                <li><b>בידוד נתוני משתמש:</b> כל הפרופילים והכללים נשמרים ב-<span style="{code}">%APPDATA%\\OhrHaKsav</span> ואינם נמחקים בשדרוג.</li>
            </ul>

            <h3 style="color: {p['subheading']}; margin-top: 16px; margin-bottom: 6px;">הפצה ברשת ארגונית (Windows Server)</h3>
            <ul>
                <li><b>עדכונים משיתוף רשת מקומי (UNC):</b> הגדירו תיקיית שרת (כגון <span style="{code}">\\\\fileserver\\Installs\\OhrHaKsav</span>) המכילה <span style="{code}">version.json</span> ואת <span style="{code}">OhrHaKsav_Setup_v{ver}.exe</span> (או קובץ Patch מהיר) — כל התחנות יאמתו SHA-256 ויתעדכנו מקומית ללא אינטרנט.</li>
                <li><b>תיקון קיצור דרך בתפריט ההתחלה:</b> במחשבי דומיין עם Folder Redirection ניתן להשתמש ב-<b>עזרה ← הוסף / תקן קיצור דרך בתפריט ההתחלה</b>.</li>
            </ul>
        </div>
        """)
