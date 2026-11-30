# -*- coding: utf-8 -*-
"""
Ohr HaKsav - Interactive Learning Review Dialog (v1.6)
Displays extracted OCR-mistake -> proofread-correction pairs with checkboxes,
surrounding sentence context, existing-rule update indicators, an active profile
selector, and an instant "Apply to Other Scanned Pages" option.
"""

from __future__ import annotations

import html
from typing import Any, Dict, List, Optional, Tuple
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QHeaderView, QCheckBox,
    QWidget, QComboBox, QFrame
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont

from ui.i18n import t, get_current_language


class LearnPreviewDialog(QDialog):
    SKIP_RESULT_CODE = 2

    def __init__(
        self,
        candidates: List[Any],
        profile_name: str,
        parent=None,
        profiles: Optional[List[Dict[str, Any]]] = None,
        active_profile_id: Optional[str] = None,
        allow_skip: bool = False,
        other_scanned_pages_count: int = 0,
    ):
        """
        candidates: list of either (page_num, raw_text, corrected_text) tuples OR dicts with keys:
            'page_num', 'raw_text', 'corrected_text', optional 'context', optional 'existing_replacement'.
        """
        super().__init__(parent)
        self.is_hebrew = (get_current_language() == "he")
        self.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft if self.is_hebrew else Qt.LayoutDirection.LeftToRight
        )

        self.candidates: List[Dict[str, Any]] = self._normalize_candidates(candidates)
        self.profile_name = profile_name or ""
        self.profiles = list(profiles or [])
        self.active_profile_id = active_profile_id
        self.allow_skip = allow_skip
        self.other_scanned_pages_count = max(0, int(other_scanned_pages_count))
        self.checkboxes: List[QCheckBox] = []
        self._skipped = False

        self.setWindowTitle(t("learn_preview_title"))
        self.resize(740, 490)
        self.setMinimumSize(600, 380)
        self._init_ui()

    @staticmethod
    def _normalize_candidates(candidates: List[Any]) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for item in candidates or []:
            if isinstance(item, dict):
                out.append({
                    "page_num": int(item.get("page_num", 1)),
                    "raw_text": str(item.get("raw_text", "")).strip(),
                    "corrected_text": str(item.get("corrected_text", "")).strip(),
                    "context": str(item.get("context", "")).strip(),
                    "existing_replacement": str(item.get("existing_replacement", "")).strip(),
                })
            elif isinstance(item, (tuple, list)) and len(item) >= 3:
                out.append({
                    "page_num": int(item[0]),
                    "raw_text": str(item[1]).strip(),
                    "corrected_text": str(item[2]).strip(),
                    "context": str(item[3]).strip() if len(item) >= 4 else "",
                    "existing_replacement": str(item[4]).strip() if len(item) >= 5 else "",
                })
        return out

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        # Header Card with Profile Switcher Dropdown
        hdr_card = QFrame()
        hdr_card.setProperty("role", "info_card")
        hdr_lay = QVBoxLayout(hdr_card)
        hdr_lay.setContentsMargins(12, 10, 12, 10)
        hdr_lay.setSpacing(6)

        prof_row = QHBoxLayout()
        prof_row.setSpacing(8)
        lbl_icon = QLabel("🎓")
        lbl_icon.setStyleSheet("font-size: 16px;")
        prof_row.addWidget(lbl_icon)

        lbl_prof = QLabel(f"<b>{html.escape(t('learn_preview_profile_lbl'))}</b>")
        lbl_prof.setProperty("role", "accent")
        prof_row.addWidget(lbl_prof)

        self.cmb_profile = QComboBox()
        self.cmb_profile.setMinimumWidth(220)
        if self.profiles:
            selected_idx = 0
            for i, p in enumerate(self.profiles):
                pid = p.get("id", "")
                pname = p.get("name", pid)
                rc = p.get("rule_count", 0)
                self.cmb_profile.addItem(f"{pname} ({rc})", pid)
                if self.active_profile_id and pid == self.active_profile_id:
                    selected_idx = i
                elif not self.active_profile_id and p.get("is_active"):
                    selected_idx = i
            self.cmb_profile.setCurrentIndex(selected_idx)
        else:
            self.cmb_profile.addItem(self.profile_name, self.active_profile_id)
            self.cmb_profile.setEnabled(False)
        prof_row.addWidget(self.cmb_profile)
        prof_row.addStretch()
        hdr_lay.addLayout(prof_row)

        lbl_sub = QLabel(t("learn_preview_subtitle"))
        lbl_sub.setWordWrap(True)
        lbl_sub.setProperty("role", "muted")
        lbl_sub.setStyleSheet("font-size: 12px;")
        hdr_lay.addWidget(lbl_sub)

        layout.addWidget(hdr_card)

        # Quick select/deselect row
        top_btns = QHBoxLayout()
        btn_all = QPushButton(t("learn_preview_select_all"))
        btn_all.clicked.connect(lambda: self._set_all(True))
        btn_none = QPushButton(t("learn_preview_deselect_all"))
        btn_none.clicked.connect(lambda: self._set_all(False))
        top_btns.addWidget(btn_all)
        top_btns.addWidget(btn_none)
        top_btns.addStretch()
        layout.addLayout(top_btns)

        # Candidates Table: Learn? | OCR Read (Wrong) | Your Fix (Right) | Context / Status
        self.table = QTableWidget(len(self.candidates), 4)
        self.table.setHorizontalHeaderLabels([
            t("learn_preview_col_learn"),
            t("learn_preview_col_raw"),
            t("learn_preview_col_corr"),
            t("learn_preview_col_context"),
        ])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(1, 165)
        self.table.setColumnWidth(2, 165)

        word_font = QFont("David", 13)
        word_font.setStyleHint(QFont.StyleHint.Serif)

        for row, cand in enumerate(self.candidates):
            self.table.setRowHeight(row, 34)

            chk_wrap = QWidget()
            chk_lay = QHBoxLayout(chk_wrap)
            chk_lay.setContentsMargins(0, 0, 0, 0)
            chk_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
            chk = QCheckBox()
            chk.setChecked(True)
            chk.stateChanged.connect(self._update_save_button_label)
            chk_lay.addWidget(chk)
            self.checkboxes.append(chk)
            self.table.setCellWidget(row, 0, chk_wrap)

            it_raw = QTableWidgetItem(cand["raw_text"])
            it_raw.setFont(word_font)
            it_raw.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            it_raw.setFlags(it_raw.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(row, 1, it_raw)

            it_corr = QTableWidgetItem(cand["corrected_text"])
            it_corr.setFont(word_font)
            it_corr.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row, 2, it_corr)

            pg_tag = t("learn_preview_page_tag", page=cand["page_num"])
            existing = cand.get("existing_replacement", "")
            ctx_snippet = cand.get("context", "")
            if existing:
                status_text = f"[{pg_tag}] ⚠ {t('learn_preview_updates_existing', old=existing)}"
            elif ctx_snippet:
                short_ctx = ctx_snippet if len(ctx_snippet) <= 58 else ctx_snippet[:55] + "…"
                status_text = f"[{pg_tag}] {short_ctx}"
            else:
                status_text = f"[{pg_tag}]"

            it_ctx = QTableWidgetItem(status_text)
            it_ctx.setFlags(it_ctx.flags() & ~Qt.ItemFlag.ItemIsEditable)
            if ctx_snippet:
                it_ctx.setToolTip(ctx_snippet)
            self.table.setItem(row, 3, it_ctx)

        layout.addWidget(self.table, 1)

        # Instant apply to other scanned pages checkbox (checked by default)
        chk_label = t("learn_preview_apply_others")
        if self.other_scanned_pages_count > 0:
            chk_label = f"{chk_label} ({self.other_scanned_pages_count})"
        self.chk_apply_others = QCheckBox(chk_label)
        self.chk_apply_others.setChecked(True)
        layout.addWidget(self.chk_apply_others)

        # Action buttons
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        if self.allow_skip:
            self.btn_skip = QPushButton(t("learn_preview_btn_skip"))
            self.btn_skip.clicked.connect(self._on_skip_clicked)
            btn_row.addWidget(self.btn_skip)

        btn_row.addStretch()

        self.btn_cancel = QPushButton(t("learn_preview_btn_cancel"))
        self.btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(self.btn_cancel)

        self.btn_save = QPushButton()
        self.btn_save.setObjectName("btn_success")
        self.btn_save.setDefault(True)
        self.btn_save.clicked.connect(self.accept)
        btn_row.addWidget(self.btn_save)

        layout.addLayout(btn_row)
        self._update_save_button_label()

    def _on_skip_clicked(self):
        self._skipped = True
        self.done(self.SKIP_RESULT_CODE)

    def _set_all(self, checked: bool):
        for chk in self.checkboxes:
            chk.blockSignals(True)
            chk.setChecked(checked)
            chk.blockSignals(False)
        self._update_save_button_label()

    def _update_save_button_label(self):
        cnt = sum(1 for c in self.checkboxes if c.isChecked())
        self.btn_save.setText(t("learn_preview_btn_save", count=cnt))
        self.btn_save.setEnabled(cnt > 0)

    def should_apply_to_other_pages(self) -> bool:
        return bool(self.chk_apply_others.isChecked())

    def get_selected_profile_id(self) -> Optional[str]:
        return self.cmb_profile.currentData()

    def was_skipped(self) -> bool:
        return self._skipped

    def get_approved_pairs(self) -> List[Tuple[int, str, str]]:
        """Returns list of (page_num, raw_text, corrected_text) for checked rows (respecting inline edits)."""
        approved: List[Tuple[int, str, str]] = []
        for row, cand in enumerate(self.candidates):
            if row < len(self.checkboxes) and self.checkboxes[row].isChecked():
                raw = cand["raw_text"]
                corr_item = self.table.item(row, 2)
                corr_val = corr_item.text().strip() if corr_item else cand["corrected_text"]
                if raw and corr_val and raw != corr_val:
                    approved.append((cand["page_num"], raw, corr_val))
        return approved
