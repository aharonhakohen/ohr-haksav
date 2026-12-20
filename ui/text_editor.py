# -*- coding: utf-8 -*-
"""
TorahNotesOCR - Hebrew RTL / Bilingual Text Editor (v1.6)
Full Right-to-Left (RTL) & English LTR editing with:
- Torah abbreviations toolbar (retranslated dynamically)
- Low-confidence OCR line highlighting & F8 quick-jump
- Inline Find & Replace (current page with Ctrl+Z undo + entire notebook + 1-click Learn Rule)
- Right-click '🎓 Teach OCR Correction for Selection...'
- Debounced line/word statistics & post-OCR edit diff counter
"""

from __future__ import annotations

import difflib
import re
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTextEdit,
    QLabel, QPushButton, QMenu, QToolButton, QFrame,
    QLineEdit, QCheckBox
)
from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QFont, QTextCursor, QTextDocument, QAction,
    QColor, QTextFormat, QKeySequence, QShortcut
)

from ui.i18n import t

COMMON_ABBREVIATIONS = [
    ("בס\"ד", "בס\"ד"),
    ("רש\"י", "רש\"י"),
    ("תוס'", "תוס'"),
    ("רמב\"ם", "רמב\"ם"),
    ("ראב\"ד", "ראב\"ד"),
    ("רי\"ף", "רי\"ף"),
    ("רא\"ש", "רא\"ש"),
    ("גמ'", "גמ'"),
    ("משנה", "משנה"),
    ("ברייתא", "ברייתא"),
    ("נפק\"מ", "נפקא מינה"),
    ("קמ\"ל", "קא משמע לן"),
    ("סד\"א", "סלקא דעתך אמינא"),
    ("ח\"נ", "חצי נזק"),
    ("נ\"ש", "נזק שלם"),
    ("ברה\"ר", "רשות הרבים"),
    ("ברה\"י", "רשות היחיד"),
    ("עיי\"ש", "עיין שם"),
    ("עכ\"ד", "עד כאן דבריו"),
    ("וכו'", "וכולי"),
    ("וגו'", "וגומר"),
]


class HebrewTextEditor(QWidget):
    text_changed = pyqtSignal()
    line_focused = pyqtSignal(int)
    replace_all_pages_requested = pyqtSignal(str, str)  # (find_str, replace_str)
    replace_rule_requested = pyqtSignal(str, str)       # (find_str, replace_str) when 'Also learn' checked
    teach_word_requested = pyqtSignal(str)              # selected text from context menu

    def __init__(self, parent=None):
        super().__init__(parent)
        self.original_raw_text = ""
        self.line_confidences = []
        self._low_conf_lines = []
        self._low_conf_cursor_idx = -1
        self._is_ltr = False

        # Debounce stats/diff computation so rapid typing stays butter-smooth
        self._stats_timer = QTimer(self)
        self._stats_timer.setSingleShot(True)
        self._stats_timer.setInterval(250)
        self._stats_timer.timeout.connect(self._update_stats_now)

        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        # Quick Abbreviation & Tools Bar
        self.abbrev_bar = QHBoxLayout()
        self.abbrev_bar.setSpacing(4)

        self.lbl_quick = QLabel(t("editor_quick_abbr"))
        self.lbl_quick.setProperty("role", "accent")
        self.lbl_quick.setStyleSheet("font-size: 11.5px; font-weight: bold;")
        self.abbrev_bar.addWidget(self.lbl_quick)

        self._hebrew_abbr_widgets = [self.lbl_quick]
        for abbr, full in [('בס"ד', 'בס"ד'), ('רש"י', 'רש"י'), ('תוס\'', 'תוספות')]:
            btn = QPushButton(abbr)
            btn.setToolTip(full)
            btn.setFixedHeight(25)
            btn.setStyleSheet("padding: 2px 8px; font-size: 11.5px; font-weight: bold;")
            btn.clicked.connect(lambda checked, text=abbr: self.insert_text(text))
            self.abbrev_bar.addWidget(btn)
            self._hebrew_abbr_widgets.append(btn)

        # Categorized Torah Abbreviations Menu
        self.btn_more_abbr = QToolButton()
        self.btn_more_abbr.setText(t("abbr_menu_title"))
        self.btn_more_abbr.setFixedHeight(25)
        self.btn_more_abbr.setStyleSheet("padding: 2px 8px; font-size: 11.5px; font-weight: bold;")
        self.btn_more_abbr.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)

        self.ab_menu = QMenu(self.btn_more_abbr)

        self.menu_seforim = self.ab_menu.addMenu(t("abbr_group_seforim"))
        seforim_abbrs = [
            ('רש"י', 'רש"י'),
            ('תוס\'', 'תוספות'),
            ('רמב"ם', 'רמב"ם'),
            ('ראב"ד', 'ראב"ד'),
            ('רי"ף', 'רי"ף'),
            ('רא"ש', 'רא"ש'),
            ('משנה', 'משנה'),
            ('ברייתא', 'ברייתא'),
            ('גמ\'', 'גמרא'),
            ('שו"ע', 'שולחן ערוך'),
            ('טו"ר', 'טור'),
        ]
        for a, full in seforim_abbrs:
            act = QAction(f"{a}  ({full})", self)
            act.triggered.connect(lambda checked, text=a: self.insert_text(text))
            self.menu_seforim.addAction(act)

        self.menu_terms = self.ab_menu.addMenu(t("abbr_group_talmud"))
        term_abbrs = [
            ('בס"ד', 'בס"ד'),
            ('נפק"מ', 'נפקא מינה'),
            ('קמ"ל', 'קא משמע לן'),
            ('סד"א', 'סלקא דעתך אמינא'),
            ('ח"נ', 'חצי נזק'),
            ('נ"ש', 'נזק שלם'),
            ('ברה"ר', 'רשות הרבים'),
            ('ברה"י', 'רשות היחיד'),
            ('עיי"ש', 'עיין שם'),
            ('עכ"ד', 'עד כאן דבריו'),
            ('וכו\'', 'וכולי'),
            ('וגו\'', 'וגומר'),
        ]
        for a, full in term_abbrs:
            act = QAction(f"{a}  ({full})", self)
            act.triggered.connect(lambda checked, text=a: self.insert_text(text))
            self.menu_terms.addAction(act)

        self.btn_more_abbr.setMenu(self.ab_menu)
        self.abbrev_bar.addWidget(self.btn_more_abbr)
        self._hebrew_abbr_widgets.append(self.btn_more_abbr)

        self.abbrev_bar.addStretch()

        # Low-Confidence Quick Jump Pill (Theme-aware via role="pill_warning")
        self.btn_next_uncertain = QPushButton("")
        self.btn_next_uncertain.setProperty("role", "pill_warning")
        self.btn_next_uncertain.setFixedHeight(25)
        self.btn_next_uncertain.setVisible(False)
        self.btn_next_uncertain.setToolTip(t("editor_uncertain_tooltip"))
        self.btn_next_uncertain.clicked.connect(self.jump_to_next_low_confidence_line)
        self.abbrev_bar.addWidget(self.btn_next_uncertain)

        # Quick 1-click Editor Direction Pill (Auto/LTR/RTL toggle)
        self.btn_dir_toggle = QPushButton("RTL ⇄ LTR")
        self.btn_dir_toggle.setFixedHeight(25)
        self.btn_dir_toggle.setStyleSheet("padding: 2px 7px; font-size: 11px;")
        self.btn_dir_toggle.setToolTip("Toggle editor text direction (RTL / LTR)")
        self.btn_dir_toggle.clicked.connect(lambda: self.set_text_direction(not self._is_ltr, hide_hebrew_abbr=False))
        self.abbrev_bar.addWidget(self.btn_dir_toggle)

        # Find & Replace Toggle Button
        self.btn_find_toggle = QPushButton("🔍")
        self.btn_find_toggle.setFixedHeight(25)
        self.btn_find_toggle.setToolTip(t("find_toggle_tooltip"))
        self.btn_find_toggle.setStyleSheet("padding: 2px 7px; font-size: 11.5px;")
        self.btn_find_toggle.clicked.connect(self.toggle_find_bar)
        self.abbrev_bar.addWidget(self.btn_find_toggle)

        layout.addLayout(self.abbrev_bar)

        # Inline Collapsible Find & Replace Bar (Theme-aware via role="info_card")
        self.find_bar = QFrame()
        self.find_bar.setProperty("role", "info_card")
        fb_layout = QVBoxLayout(self.find_bar)
        fb_layout.setContentsMargins(8, 6, 8, 6)
        fb_layout.setSpacing(5)

        row_find = QHBoxLayout()
        row_find.setSpacing(4)
        self.inp_find = QLineEdit()
        self.inp_find.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.inp_find.setPlaceholderText(t("find_placeholder"))
        self.inp_find.returnPressed.connect(self.find_next)
        row_find.addWidget(self.inp_find, stretch=2)

        self.btn_find_prev = QPushButton("◀")
        self.btn_find_prev.setToolTip(t("find_prev_tooltip"))
        self.btn_find_prev.setFixedWidth(30)
        self.btn_find_prev.clicked.connect(self.find_prev)
        row_find.addWidget(self.btn_find_prev)

        self.btn_find_next = QPushButton("▶")
        self.btn_find_next.setToolTip(t("find_next_tooltip"))
        self.btn_find_next.setFixedWidth(30)
        self.btn_find_next.clicked.connect(self.find_next)
        row_find.addWidget(self.btn_find_next)

        self.btn_find_close = QPushButton("✕")
        self.btn_find_close.setFixedWidth(28)
        self.btn_find_close.setToolTip(t("find_close_tooltip"))
        self.btn_find_close.clicked.connect(self._close_find_bar)
        row_find.addWidget(self.btn_find_close)
        fb_layout.addLayout(row_find)

        row_repl = QHBoxLayout()
        row_repl.setSpacing(4)
        self.inp_replace = QLineEdit()
        self.inp_replace.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.inp_replace.setPlaceholderText(t("replace_placeholder"))
        row_repl.addWidget(self.inp_replace, stretch=2)

        self.btn_replace_one = QPushButton(t("btn_replace_one"))
        self.btn_replace_one.setStyleSheet("padding: 3px 8px; font-size: 11.5px;")
        self.btn_replace_one.clicked.connect(self.replace_current)
        row_repl.addWidget(self.btn_replace_one)

        self.btn_replace_page = QPushButton(t("btn_replace_page"))
        self.btn_replace_page.setStyleSheet("padding: 3px 8px; font-size: 11.5px;")
        self.btn_replace_page.clicked.connect(self.replace_all_current_page)
        row_repl.addWidget(self.btn_replace_page)

        self.btn_replace_notebook = QPushButton(t("btn_replace_notebook"))
        self.btn_replace_notebook.setToolTip(t("btn_replace_notebook_tooltip"))
        self.btn_replace_notebook.setStyleSheet("padding: 3px 8px; font-size: 11.5px; font-weight: bold;")
        self.btn_replace_notebook.clicked.connect(self._emit_replace_all_pages)
        row_repl.addWidget(self.btn_replace_notebook)
        fb_layout.addLayout(row_repl)

        row_opts = QHBoxLayout()
        row_opts.setSpacing(8)
        self.chk_learn_replace = QCheckBox(t("chk_replace_learn"))
        self.chk_learn_replace.setChecked(False)
        row_opts.addWidget(self.chk_learn_replace)

        row_opts.addStretch()

        self.lbl_find_status = QLabel("")
        self.lbl_find_status.setProperty("role", "muted")
        self.lbl_find_status.setStyleSheet("font-size: 11.5px;")
        self.lbl_find_status.setVisible(False)
        row_opts.addWidget(self.lbl_find_status)
        fb_layout.addLayout(row_opts)

        self.find_bar.setVisible(False)
        layout.addWidget(self.find_bar)

        esc_sc = QShortcut(QKeySequence("Escape"), self.find_bar)
        esc_sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        esc_sc.activated.connect(self._close_find_bar)

        # Text Edit Area (Hebrew RTL default, supports LTR switching for English mode)
        self.text_edit = QTextEdit()
        self.text_edit.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        font = QFont("David", 15)
        font.setStyleHint(QFont.StyleHint.Serif)
        self.text_edit.setFont(font)

        opt = self.text_edit.document().defaultTextOption()
        opt.setTextDirection(Qt.LayoutDirection.RightToLeft)
        opt.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignAbsolute)
        self.text_edit.document().setDefaultTextOption(opt)

        self.text_edit.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.text_edit.customContextMenuRequested.connect(self._show_context_menu)
        self.text_edit.textChanged.connect(self._on_text_changed)
        self.text_edit.cursorPositionChanged.connect(self._on_cursor_changed)
        layout.addWidget(self.text_edit, 1)

        # Workflow Guidance Hint Banner (Theme-aware via role="info_card")
        self.workflow_card = QFrame()
        self.workflow_card.setProperty("role", "info_card")
        wf_box = QHBoxLayout(self.workflow_card)
        wf_box.setContentsMargins(8, 5, 8, 5)
        self.lbl_workflow = QLabel(t("editor_workflow_hint"))
        self.lbl_workflow.setProperty("role", "muted")
        self.lbl_workflow.setStyleSheet("font-size: 11.5px;")
        self.lbl_workflow.setWordWrap(True)
        wf_box.addWidget(self.lbl_workflow)
        layout.addWidget(self.workflow_card)

        # Advanced Stats Bar (Hidden by default, toggleable via View menu)
        self.stats_widget = QWidget()
        self.stats_bar = QHBoxLayout(self.stats_widget)
        self.stats_bar.setContentsMargins(4, 2, 4, 2)

        self.lbl_stats = QLabel("")
        self.lbl_stats.setProperty("role", "muted")
        self.lbl_stats.setStyleSheet("font-size: 11.5px;")

        self.lbl_corrections = QLabel("")
        self.lbl_corrections.setProperty("role", "muted")
        self.lbl_corrections.setStyleSheet("font-size: 11.5px;")

        self.stats_bar.addWidget(self.lbl_stats)
        self.stats_bar.addStretch()
        self.stats_bar.addWidget(self.lbl_corrections)

        self.stats_widget.setVisible(False)
        layout.addWidget(self.stats_widget)

        self._update_stats_now()

    def _show_context_menu(self, pos):
        menu = self.text_edit.createStandardContextMenu(pos)
        cursor = self.text_edit.textCursor()
        selected = cursor.selectedText().replace("\u2029", " ").strip()
        if not selected:
            # Offer word under cursor if nothing is highlighted
            word_cur = self.text_edit.cursorForPosition(pos)
            word_cur.select(QTextCursor.SelectionType.WordUnderCursor)
            selected = word_cur.selectedText().strip()

        if selected and len(selected) <= 80:
            act_teach = QAction(t("editor_teach_action"), menu)
            act_teach.triggered.connect(lambda checked=False, txt=selected: self.teach_word_requested.emit(txt))
            first_act = menu.actions()[0] if menu.actions() else None
            if first_act is not None:
                menu.insertAction(first_act, act_teach)
                menu.insertSeparator(first_act)
            else:
                menu.addAction(act_teach)
        menu.exec(self.text_edit.mapToGlobal(pos))

    def set_text_direction(self, ltr: bool, hide_hebrew_abbr: Optional[bool] = None):
        """Switches editor & Find/Replace text direction between LTR (English) and RTL (Hebrew/Mixed).
        Pass `hide_hebrew_abbr=False` on English-primary bilingual pages to keep Torah chips visible."""
        self._is_ltr = bool(ltr)
        hide_abbr = self._is_ltr if hide_hebrew_abbr is None else bool(hide_hebrew_abbr)
        direction = Qt.LayoutDirection.LeftToRight if self._is_ltr else Qt.LayoutDirection.RightToLeft
        align = (
            (Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignAbsolute)
            if self._is_ltr
            else (Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignAbsolute)
        )

        self.text_edit.setLayoutDirection(direction)
        self.inp_find.setLayoutDirection(direction)
        self.inp_replace.setLayoutDirection(direction)

        opt = self.text_edit.document().defaultTextOption()
        opt.setTextDirection(direction)
        opt.setAlignment(align)
        self.text_edit.document().setDefaultTextOption(opt)

        # Hide Hebrew-only Torah abbreviation buttons only in English-only mode (not mixed LTR notes)
        for w in getattr(self, "_hebrew_abbr_widgets", ()):
            w.setVisible(not hide_abbr)

    def retranslate_ui(self):
        self.lbl_quick.setText(t("editor_quick_abbr"))
        self.btn_more_abbr.setText(t("abbr_menu_title"))
        if hasattr(self, "menu_seforim"):
            self.menu_seforim.setTitle(t("abbr_group_seforim"))
        if hasattr(self, "menu_terms"):
            self.menu_terms.setTitle(t("abbr_group_talmud"))
        if hasattr(self, "lbl_workflow"):
            self.lbl_workflow.setText(t("editor_workflow_hint"))

        self.btn_next_uncertain.setToolTip(t("editor_uncertain_tooltip"))
        self.btn_find_toggle.setToolTip(t("find_toggle_tooltip"))
        self.inp_find.setPlaceholderText(t("find_placeholder"))
        self.inp_replace.setPlaceholderText(t("replace_placeholder"))
        self.btn_find_prev.setToolTip(t("find_prev_tooltip"))
        self.btn_find_next.setToolTip(t("find_next_tooltip"))
        self.btn_find_close.setToolTip(t("find_close_tooltip"))
        self.btn_replace_one.setText(t("btn_replace_one"))
        self.btn_replace_page.setText(t("btn_replace_page"))
        self.btn_replace_notebook.setText(t("btn_replace_notebook"))
        self.btn_replace_notebook.setToolTip(t("btn_replace_notebook_tooltip"))
        self.chk_learn_replace.setText(t("chk_replace_learn"))

        self._update_uncertain_badge()
        self._update_stats_now()

    # --- Find & Replace ---
    def open_find_bar(self, focus_replace: bool = False):
        self.find_bar.setVisible(True)
        selected = self.text_edit.textCursor().selectedText()
        if selected and "\u2029" not in selected:
            self.inp_find.setText(selected)
        if focus_replace:
            self.inp_replace.setFocus()
            self.inp_replace.selectAll()
        else:
            self.inp_find.setFocus()
            self.inp_find.selectAll()

    def toggle_find_bar(self):
        if self.find_bar.isVisible():
            self._close_find_bar()
        else:
            self.open_find_bar(focus_replace=False)

    def _close_find_bar(self):
        self.find_bar.setVisible(False)
        self.text_edit.setFocus()

    def _maybe_emit_learn_rule(self, query: str, repl: str):
        q = query.strip()
        r = repl.strip()
        if self.chk_learn_replace.isChecked() and q and r and q != r:
            self.replace_rule_requested.emit(q, r)

    def find_next(self) -> bool:
        query = self.inp_find.text()
        if not query:
            return False
        found = self.text_edit.find(query)
        if not found:
            cursor = self.text_edit.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.Start)
            self.text_edit.setTextCursor(cursor)
            found = self.text_edit.find(query)
        self.lbl_find_status.setVisible(True)
        self.lbl_find_status.setText(
            t("find_match_found") if found else t("find_no_matches", query=query)
        )
        return found

    def find_prev(self) -> bool:
        query = self.inp_find.text()
        if not query:
            return False
        found = self.text_edit.find(query, QTextDocument.FindFlag.FindBackward)
        if not found:
            cursor = self.text_edit.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.End)
            self.text_edit.setTextCursor(cursor)
            found = self.text_edit.find(query, QTextDocument.FindFlag.FindBackward)
        self.lbl_find_status.setVisible(True)
        self.lbl_find_status.setText(
            t("find_match_found") if found else t("find_no_matches", query=query)
        )
        return found

    def replace_current(self):
        query = self.inp_find.text()
        repl = self.inp_replace.text()
        if not query:
            return
        cursor = self.text_edit.textCursor()
        replaced = False
        if cursor.hasSelection() and cursor.selectedText() == query:
            cursor.insertText(repl)
            replaced = True
            self.find_next()
        else:
            if self.find_next():
                cursor = self.text_edit.textCursor()
                cursor.insertText(repl)
                replaced = True
                self.find_next()
        if replaced:
            self._maybe_emit_learn_rule(query, repl)

    def replace_all_current_page(self) -> int:
        """Replaces all occurrences on the current page inside a single undoable QTextCursor edit block."""
        query = self.inp_find.text()
        repl = self.inp_replace.text()
        if not query:
            return 0

        doc = self.text_edit.document()
        count = 0
        edit_cursor = self.text_edit.textCursor()
        edit_cursor.beginEditBlock()
        try:
            search_cursor = QTextCursor(doc)
            search_cursor.movePosition(QTextCursor.MoveOperation.Start)
            while True:
                found = doc.find(query, search_cursor)
                if found.isNull():
                    break
                found.insertText(repl)
                count += 1
                search_cursor = found
        finally:
            edit_cursor.endEditBlock()

        self.lbl_find_status.setVisible(True)
        self.lbl_find_status.setText(t("find_replaced_page", count=count))
        if count > 0:
            self._maybe_emit_learn_rule(query, repl)
        return count

    def _emit_replace_all_pages(self):
        query = self.inp_find.text()
        repl = self.inp_replace.text()
        if query:
            self.replace_all_pages_requested.emit(query, repl)
            self._maybe_emit_learn_rule(query, repl)

    # --- Low-Confidence Highlighting ---
    def set_line_confidences(self, confidences: list, threshold: float = None, langs: list = None):
        self.line_confidences = list(confidences or [])
        valid = [c for c in self.line_confidences if isinstance(c, (int, float))]
        if not valid:
            self._low_conf_lines = []
        else:
            if threshold is not None:
                self._low_conf_lines = [
                    idx for idx, c in enumerate(self.line_confidences)
                    if isinstance(c, (int, float)) and c < threshold
                ]
            elif langs and len(langs) == len(self.line_confidences):
                # Use per-line calibrated cutoffs matching Web Studio / DocumentViewer (0.55 EN, 0.75 HE/Mixed)
                self._low_conf_lines = [
                    idx
                    for idx, (c, lg) in enumerate(zip(self.line_confidences, langs))
                    if isinstance(c, (int, float)) and c < (0.55 if lg == "en" else 0.75)
                ]
            else:
                cutoff = 0.55 if self._is_ltr else 0.75
                self._low_conf_lines = [
                    idx for idx, c in enumerate(self.line_confidences)
                    if isinstance(c, (int, float)) and c < cutoff
                ]
        self._low_conf_cursor_idx = -1
        self._apply_confidence_highlights()
        self._update_uncertain_badge()

    def _apply_confidence_highlights(self):
        selections = []
        doc = self.text_edit.document()
        bg_color = QColor(245, 158, 11, 55)
        for line_idx in self._low_conf_lines:
            if 0 <= line_idx < doc.blockCount():
                block = doc.findBlockByNumber(line_idx)
                sel = QTextEdit.ExtraSelection()
                sel.format.setBackground(bg_color)
                sel.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
                cur = QTextCursor(block)
                cur.clearSelection()
                sel.cursor = cur
                selections.append(sel)
        self.text_edit.setExtraSelections(selections)

    def _update_uncertain_badge(self):
        cnt = len(self._low_conf_lines)
        if cnt > 0:
            self.btn_next_uncertain.setText(t("editor_uncertain_btn", count=cnt))
            self.btn_next_uncertain.setVisible(True)
        else:
            self.btn_next_uncertain.setVisible(False)

    def jump_to_next_low_confidence_line(self) -> int:
        if not self._low_conf_lines:
            return -1
        self._low_conf_cursor_idx = (self._low_conf_cursor_idx + 1) % len(self._low_conf_lines)
        target_line = self._low_conf_lines[self._low_conf_cursor_idx]
        self.go_to_line(target_line)
        self.text_edit.setFocus()
        return target_line

    # --- Standard Editor Operations ---
    def insert_text(self, text: str):
        cursor = self.text_edit.textCursor()
        cursor.insertText(text + " ")
        self.text_edit.setFocus()

    def set_text(self, text: str, raw_text: str = None, confidences: list = None, langs: list = None):
        """
        Loads page text into editor.
        `raw_text` represents the post-OCR / last-learned baseline used to count unlearned edits.
        """
        self.text_edit.blockSignals(True)
        self.text_edit.setPlainText(text)
        self.original_raw_text = raw_text if raw_text is not None else text
        self.text_edit.blockSignals(False)
        if confidences is not None:
            self.set_line_confidences(confidences, langs=langs)
        else:
            self.set_line_confidences([])
        self._update_stats_now()

    def update_text_preserving_undo(self, text: str, raw_text: str = None, confidences: list = None, langs: list = None):
        """Updates editor text via a single QTextCursor edit block so Ctrl+Z undo history stays intact."""
        self.text_edit.blockSignals(True)
        cursor = self.text_edit.textCursor()
        cursor.beginEditBlock()
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.insertText(text)
        cursor.endEditBlock()
        if raw_text is not None:
            self.original_raw_text = raw_text
        self.text_edit.blockSignals(False)
        if confidences is not None:
            self.set_line_confidences(confidences, langs=langs)
        self._update_stats_now()

    def get_text(self) -> str:
        return self.text_edit.toPlainText()

    def _on_text_changed(self):
        self._stats_timer.start()
        self.text_changed.emit()

    def _on_cursor_changed(self):
        cursor = self.text_edit.textCursor()
        line_num = cursor.blockNumber()
        self.line_focused.emit(line_num)

    def set_stats_visible(self, visible: bool):
        if hasattr(self, "stats_widget"):
            self.stats_widget.setVisible(visible)

    def is_stats_visible(self) -> bool:
        if hasattr(self, "stats_widget"):
            return not self.stats_widget.isHidden()
        return False

    def _update_stats(self):
        """Schedules debounced stats/diff refresh."""
        self._stats_timer.start()

    def _update_stats_now(self):
        text = self.text_edit.toPlainText()
        words = len(re.findall(r"\S+", text))
        chars = len(text)
        lines = len(text.splitlines()) if text else 0
        self.lbl_stats.setText(t("editor_stats", words=words, chars=chars, lines=lines))

        if self.original_raw_text and self.original_raw_text.strip() != text.strip():
            raw_words = re.findall(r"\S+", self.original_raw_text)
            cur_words = re.findall(r"\S+", text)
            sm = difflib.SequenceMatcher(None, raw_words, cur_words)
            diff_count = sum(1 for tag, _, _, _, _ in sm.get_opcodes() if tag in ("replace", "delete", "insert"))
            self.lbl_corrections.setText(t("editor_diff_ready", count=diff_count))
            self._set_label_role(self.lbl_corrections, "success")
        else:
            self.lbl_corrections.setText(t("editor_diff_none"))
            self._set_label_role(self.lbl_corrections, "muted")

    @staticmethod
    def _set_label_role(lbl: QLabel, role: str):
        if lbl.property("role") != role:
            lbl.setProperty("role", role)
            lbl.style().unpolish(lbl)
            lbl.style().polish(lbl)

    def go_to_line(self, line_num: int):
        doc = self.text_edit.document()
        if 0 <= line_num < doc.blockCount():
            block = doc.findBlockByNumber(line_num)
            cursor = self.text_edit.textCursor()
            cursor.setPosition(block.position())
            self.text_edit.setTextCursor(cursor)
            self.text_edit.ensureCursorVisible()
