# -*- coding: utf-8 -*-
"""
TorahNotesOCR - Memory Studio, Profiles, History/Undo & Backup Manager (v1.6)
Supports inline Quick Add, rule filtering (All / My Learned / Built-in Defaults),
true inline editing, multi-row deletion, single-dialog profile creation/editing,
History & 1-click Undo, and full Light/Dark theme contrast + EN/HE localization.
"""

from __future__ import annotations

import inspect
import json
import os
import re
import subprocess
from typing import Any, Dict, List, Optional, Tuple

from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QTableWidget,
    QTableWidgetItem, QPushButton, QLineEdit, QLabel,
    QHeaderView, QMessageBox, QFileDialog, QCheckBox,
    QTabWidget, QWidget, QGroupBox, QInputDialog, QComboBox, QFrame
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QFont

from core.rule_engine import DEFAULT_CORRECTIONS
from ui.i18n import t, I18nManager, get_support_error_hint
from ui.theme import is_dark_mode_widget

_BUILTIN_DEFAULT_SET = {(r.strip().lower(), c.strip()) for r, c in DEFAULT_CORRECTIONS}
_HEBREW_RE = re.compile(r"[\u0590-\u05FF]")
_LATIN_RE = re.compile(r"[A-Za-z]")
_WIN_RESERVED_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)


def _sanitize_export_filename(name: str, fallback: str = "profile") -> str:
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", (name or "").strip()).strip(". ")
    if not clean:
        clean = fallback
    if clean.split(".")[0].upper() in _WIN_RESERVED_NAMES:
        clean = f"{clean}_file"
    return clean[:80]


class _ProfileEditorDialog(QDialog):
    """Single clean dialog for creating or editing a handwriting profile."""

    def __init__(
        self,
        title: str,
        name: str = "",
        description: str = "",
        show_seed_option: bool = True,
        parent=None,
    ):
        super().__init__(parent)
        is_he = (I18nManager.instance().current_lang == "he")
        self.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft if is_he else Qt.LayoutDirection.LeftToRight
        )
        self.setWindowTitle(title)
        self.resize(420, 210)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        form = QFormLayout()
        form.setSpacing(8)
        self.inp_name = QLineEdit(name)
        self.inp_desc = QLineEdit(description)
        form.addRow(t("dict_new_prof_name"), self.inp_name)
        form.addRow(t("dict_new_prof_desc"), self.inp_desc)
        layout.addLayout(form)

        self.chk_seed = QCheckBox(t("dict_new_prof_seed"))
        self.chk_seed.setChecked(True)
        self.chk_seed.setVisible(show_seed_option)
        layout.addWidget(self.chk_seed)

        btns = QHBoxLayout()
        btns.addStretch()
        btn_cancel = QPushButton(t("close_btn_cancel"))
        btn_cancel.clicked.connect(self.reject)
        btn_ok = QPushButton("OK")
        btn_ok.setObjectName("btn_primary")
        btn_ok.setDefault(True)
        btn_ok.clicked.connect(self._validate_and_accept)
        btns.addWidget(btn_cancel)
        btns.addWidget(btn_ok)
        layout.addLayout(btns)

        self.inp_name.setFocus()

    def _validate_and_accept(self):
        if not self.inp_name.text().strip():
            self.inp_name.setFocus()
            return
        self.accept()

    def get_values(self) -> Tuple[str, str, bool]:
        return (
            self.inp_name.text().strip(),
            self.inp_desc.text().strip(),
            self.chk_seed.isChecked(),
        )


class DictionaryManagerDialog(QDialog):
    def __init__(self, learning_engine, parent=None):
        super().__init__(parent)
        self.learning_engine = learning_engine
        self._loading_rules = False
        self._all_rules_cache: List[Dict[str, Any]] = []

        self.setWindowTitle(t("dict_window_title"))
        self.resize(900, 640)
        self.setMinimumSize(720, 500)

        is_hebrew = (I18nManager.instance().current_lang == "he")
        self.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft if is_hebrew else Qt.LayoutDirection.LeftToRight
        )

        self._init_ui()
        self.load_all_data()

    def _init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(10)
        main_layout.setContentsMargins(16, 16, 16, 16)

        # Top Header Banner
        header_layout = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(2)

        self.lbl_title = QLabel(t("dict_header_title"))
        self.lbl_title.setProperty("role", "accent")
        self.lbl_title.setStyleSheet("font-size: 16px; font-weight: bold;")

        self.lbl_active_profile = QLabel(t("dict_active_prof_lbl", name="..."))
        self.lbl_active_profile.setProperty("role", "success")
        self.lbl_active_profile.setStyleSheet("font-size: 13px; font-weight: bold;")

        title_box.addWidget(self.lbl_title)
        title_box.addWidget(self.lbl_active_profile)
        header_layout.addLayout(title_box)
        header_layout.addStretch()

        btn_quick_backup = QPushButton(t("dict_quick_backup_btn"))
        btn_quick_backup.setToolTip(t("dict_quick_backup_tooltip"))
        btn_quick_backup.clicked.connect(self.quick_backup_action)
        header_layout.addWidget(btn_quick_backup)

        main_layout.addLayout(header_layout)

        # Tab Widget
        self.tabs = QTabWidget()
        main_layout.addWidget(self.tabs, 1)

        # Tab 1: Learned Rules
        self.tab_rules = QWidget()
        self._init_rules_tab()
        self.tabs.addTab(self.tab_rules, t("dict_tab_rules"))

        # Tab 2: Handwriting Profiles
        self.tab_profiles = QWidget()
        self._init_profiles_tab()
        self.tabs.addTab(self.tab_profiles, t("dict_tab_profiles"))

        # Tab 3: History & Undo
        self.tab_history = QWidget()
        self._init_history_tab()
        self.tabs.addTab(self.tab_history, t("dict_tab_history"))

        # Tab 4: Backup & Restore
        self.tab_backup = QWidget()
        self._init_backup_tab()
        self.tabs.addTab(self.tab_backup, t("dict_tab_backup"))

        # Dialog Footer
        footer_layout = QHBoxLayout()
        footer_layout.addStretch()
        btn_close = QPushButton(t("dict_btn_close"))
        btn_close.setObjectName("btn_primary")
        btn_close.clicked.connect(self.accept)
        footer_layout.addWidget(btn_close)
        main_layout.addLayout(footer_layout)

    # =========================================================================
    # Tab 1: Rules Table (Quick Add + Filter + Search + Inline Edit + Multi-Del)
    # =========================================================================

    def _init_rules_tab(self):
        layout = QVBoxLayout(self.tab_rules)
        layout.setSpacing(8)
        layout.setContentsMargins(10, 10, 10, 10)

        # Inline Quick Add Rule Card
        quick_card = QFrame()
        quick_card.setProperty("role", "info_card")
        q_lay = QHBoxLayout(quick_card)
        q_lay.setContentsMargins(10, 8, 10, 8)
        q_lay.setSpacing(8)

        lbl_qa = QLabel(t("dict_quick_add_lbl"))
        lbl_qa.setProperty("role", "accent")
        q_lay.addWidget(lbl_qa)

        self.inp_quick_raw = QLineEdit()
        self.inp_quick_raw.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.inp_quick_raw.setPlaceholderText(t("dict_quick_raw_placeholder"))
        self.inp_quick_raw.returnPressed.connect(lambda: self.inp_quick_corr.setFocus())
        q_lay.addWidget(self.inp_quick_raw, 1)

        lbl_arrow = QLabel("→")
        lbl_arrow.setStyleSheet("font-weight: bold; font-size: 14px;")
        q_lay.addWidget(lbl_arrow)

        self.inp_quick_corr = QLineEdit()
        self.inp_quick_corr.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.inp_quick_corr.setPlaceholderText(t("dict_quick_corr_placeholder"))
        self.inp_quick_corr.returnPressed.connect(self._quick_add_rule)
        q_lay.addWidget(self.inp_quick_corr, 1)

        btn_quick_add = QPushButton(t("dict_quick_add_btn"))
        btn_quick_add.setObjectName("btn_primary")
        btn_quick_add.clicked.connect(self._quick_add_rule)
        q_lay.addWidget(btn_quick_add)

        layout.addWidget(quick_card)

        # Filter + Search Bar
        filter_bar = QHBoxLayout()
        filter_bar.setSpacing(8)

        self.cmb_rule_filter = QComboBox()
        self.cmb_rule_filter.addItem(t("dict_filter_all"), "all")
        self.cmb_rule_filter.addItem(t("dict_filter_learned"), "learned")
        self.cmb_rule_filter.addItem(t("dict_filter_builtin"), "builtin")
        self.cmb_rule_filter.currentIndexChanged.connect(lambda _idx: self._apply_rule_filters())
        filter_bar.addWidget(self.cmb_rule_filter)

        self.txt_search = QLineEdit()
        self.txt_search.setPlaceholderText(t("dict_search_placeholder"))
        self.txt_search.textChanged.connect(lambda _txt: self._apply_rule_filters())
        filter_bar.addWidget(self.txt_search, 1)

        layout.addLayout(filter_bar)

        # Rules Table (Hidden internal IDs — stored in UserRole!)
        # Columns: OCR Read | Corrected To | Uses | Updated | Active
        self.table_rules = QTableWidget()
        self.table_rules.setColumnCount(5)
        self.table_rules.setHorizontalHeaderLabels([
            t("dict_rules_header_raw"),
            t("dict_rules_header_corr"),
            t("dict_rules_header_count"),
            t("dict_rules_header_updated"),
            t("dict_rules_header_active"),
        ])
        self.table_rules.verticalHeader().setVisible(False)
        self.table_rules.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table_rules.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table_rules.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table_rules.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.table_rules.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.table_rules.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table_rules.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.table_rules.setAlternatingRowColors(True)
        self.table_rules.itemChanged.connect(self._on_rule_item_changed)
        self.table_rules.itemSelectionChanged.connect(self._update_delete_button_label)
        layout.addWidget(self.table_rules, 1)

        # Inline hint
        lbl_hint = QLabel(t("dict_rules_inline_hint"))
        lbl_hint.setProperty("role", "muted")
        lbl_hint.setStyleSheet("font-size: 11.5px;")
        layout.addWidget(lbl_hint)

        # Bottom stats & multi-delete
        bottom_bar = QHBoxLayout()
        self.lbl_rules_stats = QLabel("")
        self.lbl_rules_stats.setProperty("role", "muted")
        self.lbl_rules_stats.setStyleSheet("font-weight: 600;")
        bottom_bar.addWidget(self.lbl_rules_stats)
        bottom_bar.addStretch()

        self.btn_delete_rules = QPushButton(t("dict_btn_delete_rule"))
        self.btn_delete_rules.setProperty("role", "danger")
        self.btn_delete_rules.clicked.connect(self.delete_selected_rule)
        bottom_bar.addWidget(self.btn_delete_rules)

        layout.addLayout(bottom_bar)

    @staticmethod
    def _is_builtin_default(rule: Dict[str, Any]) -> bool:
        raw_k = str(rule.get("raw_text", "")).strip().lower()
        corr_v = str(rule.get("corrected_text", "")).strip()
        return (raw_k, corr_v) in _BUILTIN_DEFAULT_SET and int(rule.get("count", 1) or 1) <= 1

    @staticmethod
    def _format_updated(ts: Optional[str]) -> str:
        if not ts:
            return "—"
        s = str(ts).replace("T", " ")
        return s[:16] if len(s) >= 16 else s

    def load_rules_data(self):
        self._loading_rules = True
        try:
            self.table_rules.setRowCount(0)
            rules = self.learning_engine.get_all_replacements(active_only=False, include_all_enabled=False)
            self._all_rules_cache = rules

            word_font = QFont("David", 13)
            word_font.setStyleHint(QFont.StyleHint.Serif)

            for r in rules:
                row = self.table_rules.rowCount()
                self.table_rules.insertRow(row)
                self.table_rules.setRowHeight(row, 32)

                is_builtin = self._is_builtin_default(r)

                raw_txt_val = r["raw_text"]
                corr_txt_val = r["corrected_text"]
                raw_is_ltr = bool(_LATIN_RE.search(raw_txt_val) and not _HEBREW_RE.search(raw_txt_val))
                corr_is_ltr = bool(_LATIN_RE.search(corr_txt_val) and not _HEBREW_RE.search(corr_txt_val))
                raw_align = (
                    (Qt.AlignmentFlag.AlignLeft if raw_is_ltr else Qt.AlignmentFlag.AlignRight)
                    | Qt.AlignmentFlag.AlignVCenter
                )
                corr_align = (
                    (Qt.AlignmentFlag.AlignLeft if corr_is_ltr else Qt.AlignmentFlag.AlignRight)
                    | Qt.AlignmentFlag.AlignVCenter
                )

                item_raw = QTableWidgetItem(raw_txt_val)
                item_raw.setFont(word_font)
                item_raw.setTextAlignment(raw_align)
                item_raw.setData(Qt.ItemDataRole.UserRole, int(r["id"]))
                item_raw.setData(Qt.ItemDataRole.UserRole + 1, raw_txt_val)
                item_raw.setData(Qt.ItemDataRole.UserRole + 2, is_builtin)
                self.table_rules.setItem(row, 0, item_raw)

                item_corr = QTableWidgetItem(corr_txt_val)
                item_corr.setFont(word_font)
                item_corr.setTextAlignment(corr_align)
                item_corr.setData(Qt.ItemDataRole.UserRole + 1, corr_txt_val)
                self.table_rules.setItem(row, 1, item_corr)

                item_cnt = QTableWidgetItem(str(r["count"]))
                item_cnt.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                item_cnt.setFlags(item_cnt.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.table_rules.setItem(row, 2, item_cnt)

                item_upd = QTableWidgetItem(self._format_updated(r.get("updated_at")))
                item_upd.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                item_upd.setFlags(item_upd.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.table_rules.setItem(row, 3, item_upd)

                chk = QCheckBox()
                chk.setChecked(bool(r["is_active"]))
                chk.stateChanged.connect(
                    lambda state, rid=int(r["id"]): self._on_rule_active_toggled(rid, state == Qt.CheckState.Checked.value)
                )
                chk_widget = QWidget()
                chk_layout = QHBoxLayout(chk_widget)
                chk_layout.addWidget(chk)
                chk_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
                chk_layout.setContentsMargins(0, 0, 0, 0)
                self.table_rules.setCellWidget(row, 4, chk_widget)
        finally:
            self._loading_rules = False

        self._apply_rule_filters()
        self._update_delete_button_label()

    def _on_rule_active_toggled(self, rule_id: int, active: bool):
        self.learning_engine.toggle_replacement(rule_id, active)
        self.load_profiles_data()

    def _apply_rule_filters(self):
        mode = self.cmb_rule_filter.currentData() if hasattr(self, "cmb_rule_filter") else "all"
        query = self.txt_search.text().strip().lower() if hasattr(self, "txt_search") else ""
        total = self.table_rules.rowCount()
        shown = 0
        for row in range(total):
            it_raw = self.table_rules.item(row, 0)
            it_corr = self.table_rules.item(row, 1)
            if not it_raw or not it_corr:
                continue
            raw_txt = it_raw.text().lower()
            corr_txt = it_corr.text().lower()
            is_builtin = bool(it_raw.data(Qt.ItemDataRole.UserRole + 2))

            cat_ok = (
                mode == "all"
                or (mode == "builtin" and is_builtin)
                or (mode == "learned" and not is_builtin)
            )
            txt_ok = (not query) or (query in raw_txt) or (query in corr_txt)
            visible = cat_ok and txt_ok
            self.table_rules.setRowHidden(row, not visible)
            if visible:
                shown += 1

        self.lbl_rules_stats.setText(t("dict_rules_total", shown=shown, total=total))

    def filter_rules(self, query: str):
        """Backward-compatible helper to filter rules by text query."""
        if hasattr(self, "txt_search") and self.txt_search.text() != query:
            self.txt_search.setText(query)
        else:
            self._apply_rule_filters()

    def _quick_add_rule(self):
        raw = self.inp_quick_raw.text().strip()
        corr = self.inp_quick_corr.text().strip()
        if not raw or not corr or raw == corr:
            if not raw:
                self.inp_quick_raw.setFocus()
            else:
                self.inp_quick_corr.setFocus()
            return

        self.learning_engine.add_or_update_replacement(raw, corr, increment=2)
        self.inp_quick_raw.clear()
        self.inp_quick_corr.clear()
        self.inp_quick_raw.setFocus()
        self.load_rules_data()
        self.load_profiles_data()

    def add_rule_dialog(self):
        """Backward-compatible entry point: focuses inline Quick Add bar."""
        self.tabs.setCurrentWidget(self.tab_rules)
        self.inp_quick_raw.setFocus()

    def _on_rule_item_changed(self, item: QTableWidgetItem):
        if self._loading_rules:
            return
        row = item.row()
        col = item.column()
        if col not in (0, 1):
            return

        it_raw = self.table_rules.item(row, 0)
        it_corr = self.table_rules.item(row, 1)
        if not it_raw or not it_corr:
            return

        rule_id = it_raw.data(Qt.ItemDataRole.UserRole)
        orig_raw = it_raw.data(Qt.ItemDataRole.UserRole + 1) or ""
        orig_corr = it_corr.data(Qt.ItemDataRole.UserRole + 1) or ""
        new_raw = it_raw.text().strip()
        new_corr = it_corr.text().strip()

        if not new_raw or not new_corr or new_raw == new_corr:
            # Revert invalid edit
            self._loading_rules = True
            it_raw.setText(orig_raw)
            it_corr.setText(orig_corr)
            self._loading_rules = False
            return

        if new_raw == orig_raw and new_corr == orig_corr:
            return

        ok = self._persist_inline_rule_edit(int(rule_id), new_raw, new_corr)
        if ok:
            self._loading_rules = True
            it_raw.setText(new_raw)
            it_raw.setData(Qt.ItemDataRole.UserRole + 1, new_raw)
            it_raw.setData(Qt.ItemDataRole.UserRole + 2, False)
            it_corr.setText(new_corr)
            it_corr.setData(Qt.ItemDataRole.UserRole + 1, new_corr)
            self._loading_rules = False
            self.load_profiles_data()
        else:
            self._loading_rules = True
            it_raw.setText(orig_raw)
            it_corr.setText(orig_corr)
            self._loading_rules = False
            QMessageBox.warning(
                self,
                t("notice_title"),
                f"Could not update rule to '{new_raw}' → '{new_corr}' (an identical OCR rule may already exist).",
            )

    def _persist_inline_rule_edit(self, rule_id: int, new_raw: str, new_corr: str) -> bool:
        """Calls learning_engine.update_replacement if available, with clean SQLite fallback."""
        upd_fn = getattr(self.learning_engine, "update_replacement", None)
        if callable(upd_fn):
            try:
                sig = inspect.signature(upd_fn)
                params = list(sig.parameters.values())
                if len(params) >= 3:
                    return bool(upd_fn(rule_id, new_raw, new_corr))
                return bool(upd_fn(rule_id, new_corr))
            except Exception:
                return False

        # Fallback using existing LearningEngine methods
        try:
            conn = self.learning_engine._get_connection()
            from datetime import datetime
            now = datetime.now().isoformat()
            with conn:
                cur = conn.cursor()
                cur.execute(
                    "UPDATE replacements SET raw_text = ?, corrected_text = ?, updated_at = ? WHERE id = ?",
                    (new_raw, new_corr, now, rule_id),
                )
                changed = cur.rowcount > 0
            if changed and callable(getattr(self.learning_engine, "_bump_cache", None)):
                self.learning_engine._bump_cache()
            return changed
        except Exception:
            return False

    def _update_delete_button_label(self):
        if not hasattr(self, "btn_delete_rules"):
            return
        rows = self.table_rules.selectionModel().selectedRows() if self.table_rules.selectionModel() else []
        cnt = len(rows)
        if cnt > 1:
            self.btn_delete_rules.setText(t("dict_btn_delete_selected", count=cnt))
        else:
            self.btn_delete_rules.setText(t("dict_btn_delete_rule"))

    def delete_selected_rule(self):
        selected_rows = self.table_rules.selectionModel().selectedRows()
        if not selected_rows:
            QMessageBox.warning(self, t("notice_title"), "Please select one or more rules to delete.")
            return

        to_delete: List[Tuple[int, str, str]] = []
        for idx in selected_rows:
            r = idx.row()
            it_raw = self.table_rules.item(r, 0)
            it_corr = self.table_rules.item(r, 1)
            if it_raw and it_corr:
                rid = it_raw.data(Qt.ItemDataRole.UserRole)
                if rid is not None:
                    to_delete.append((int(rid), it_raw.text(), it_corr.text()))

        if not to_delete:
            return

        if len(to_delete) == 1:
            _, raw, corr = to_delete[0]
            prompt = f"Are you sure you want to delete rule '{raw}' → '{corr}'?"
        else:
            prompt = t("dict_confirm_delete_multi", count=len(to_delete))

        confirm = QMessageBox.question(
            self,
            t("dict_btn_delete_rule"),
            prompt,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm == QMessageBox.StandardButton.Yes:
            for rid, _, _ in to_delete:
                self.learning_engine.delete_replacement(rid)
            self.load_rules_data()
            self.load_profiles_data()

    # =========================================================================
    # Tab 2: Profiles Management
    # =========================================================================

    def _init_profiles_tab(self):
        layout = QVBoxLayout(self.tab_profiles)
        layout.setSpacing(8)
        layout.setContentsMargins(10, 10, 10, 10)

        lbl_desc = QLabel(t("dict_profiles_desc"))
        lbl_desc.setProperty("role", "muted")
        lbl_desc.setWordWrap(True)
        lbl_desc.setStyleSheet("font-size: 12px;")
        layout.addWidget(lbl_desc)

        self.table_profiles = QTableWidget()
        self.table_profiles.setColumnCount(5)
        self.table_profiles.setHorizontalHeaderLabels([
            t("dict_profiles_header_enabled"),
            t("dict_profiles_header_name"),
            t("dict_profiles_header_desc"),
            t("dict_profiles_header_count"),
            t("dict_profiles_header_status"),
        ])
        self.table_profiles.verticalHeader().setVisible(False)
        self.table_profiles.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table_profiles.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table_profiles.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table_profiles.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.table_profiles.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.table_profiles.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table_profiles.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table_profiles.setAlternatingRowColors(True)
        layout.addWidget(self.table_profiles, 1)

        actions_bar = QHBoxLayout()
        btn_new_prof = QPushButton(t("dict_btn_new_prof"))
        btn_new_prof.setObjectName("btn_primary")
        btn_new_prof.clicked.connect(self.new_profile_dialog)
        actions_bar.addWidget(btn_new_prof)

        btn_set_active = QPushButton(t("dict_btn_set_active"))
        btn_set_active.clicked.connect(self.set_active_profile_action)
        actions_bar.addWidget(btn_set_active)

        btn_dup_prof = QPushButton(t("dict_btn_dup_prof"))
        btn_dup_prof.clicked.connect(self.duplicate_profile_action)
        actions_bar.addWidget(btn_dup_prof)

        btn_edit_prof = QPushButton(t("dict_btn_edit_prof"))
        btn_edit_prof.clicked.connect(self.edit_profile_action)
        actions_bar.addWidget(btn_edit_prof)

        btn_merge_prof = QPushButton(t("dict_btn_merge_prof"))
        btn_merge_prof.setToolTip(t("dict_btn_merge_prof_tooltip"))
        btn_merge_prof.clicked.connect(self.merge_profile_action)
        actions_bar.addWidget(btn_merge_prof)

        btn_del_prof = QPushButton(t("dict_btn_del_prof"))
        btn_del_prof.setProperty("role", "danger")
        btn_del_prof.clicked.connect(self.delete_profile_action)
        actions_bar.addWidget(btn_del_prof)

        layout.addLayout(actions_bar)

    def load_profiles_data(self):
        self.table_profiles.setRowCount(0)
        profiles = self.learning_engine.list_profiles()
        active_pid = self.learning_engine.get_active_profile_id()
        enabled_pids = self.learning_engine.get_enabled_profile_ids()
        dark = is_dark_mode_widget(self.parent() or self)
        active_fg = QColor("#6ee7b7") if dark else QColor("#047857")

        self.lbl_active_profile.setText(
            t("dict_active_prof_lbl", name=self.learning_engine.get_active_profile_name())
        )

        for p in profiles:
            row = self.table_profiles.rowCount()
            self.table_profiles.insertRow(row)
            self.table_profiles.setRowHeight(row, 32)

            chk = QCheckBox()
            chk.setChecked(p["id"] in enabled_pids)
            if p["id"] == active_pid:
                chk.setEnabled(False)
            chk.stateChanged.connect(
                lambda state, pid=p["id"]: self._toggle_profile_enabled(pid, state == Qt.CheckState.Checked.value)
            )
            chk_widget = QWidget()
            chk_layout = QHBoxLayout(chk_widget)
            chk_layout.addWidget(chk)
            chk_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            chk_layout.setContentsMargins(0, 0, 0, 0)
            self.table_profiles.setCellWidget(row, 0, chk_widget)

            item_name = QTableWidgetItem(p["name"])
            item_name.setData(Qt.ItemDataRole.UserRole, p["id"])
            if p["is_active"]:
                font = item_name.font()
                font.setBold(True)
                item_name.setFont(font)
                item_name.setForeground(active_fg)
            self.table_profiles.setItem(row, 1, item_name)

            item_desc = QTableWidgetItem(p["description"])
            self.table_profiles.setItem(row, 2, item_desc)

            item_cnt = QTableWidgetItem(str(p["rule_count"]))
            item_cnt.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table_profiles.setItem(row, 3, item_cnt)

            status_text = t("dict_profiles_status_primary") if p["is_active"] else t("dict_profiles_status_secondary")
            item_status = QTableWidgetItem(status_text)
            item_status.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table_profiles.setItem(row, 4, item_status)

    def _toggle_profile_enabled(self, profile_id: str, is_enabled: bool):
        current_enabled = self.learning_engine.get_enabled_profile_ids()
        if is_enabled and profile_id not in current_enabled:
            current_enabled.append(profile_id)
        elif not is_enabled and profile_id in current_enabled:
            current_enabled.remove(profile_id)
        self.learning_engine.set_enabled_profiles(current_enabled)

    def new_profile_dialog(self):
        dlg = _ProfileEditorDialog(t("dict_new_prof_title"), show_seed_option=True, parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        name, desc, seed_defaults = dlg.get_values()
        try:
            pid = self.learning_engine.create_profile(name, desc, seed_defaults=seed_defaults)
            self.learning_engine.set_active_profile(pid)
            self.load_all_data()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to create profile: {e}")

    def set_active_profile_action(self):
        selected_rows = self.table_profiles.selectionModel().selectedRows()
        if not selected_rows:
            QMessageBox.warning(self, t("notice_title"), "Please select a profile from the table.")
            return
        row = selected_rows[0].row()
        pid = self.table_profiles.item(row, 1).data(Qt.ItemDataRole.UserRole)
        self.learning_engine.set_active_profile(pid)
        self.load_all_data()

    def duplicate_profile_action(self):
        selected_rows = self.table_profiles.selectionModel().selectedRows()
        if not selected_rows:
            QMessageBox.warning(self, t("notice_title"), "Please select a profile to duplicate.")
            return
        row = selected_rows[0].row()
        pid = self.table_profiles.item(row, 1).data(Qt.ItemDataRole.UserRole)
        old_name = self.table_profiles.item(row, 1).text()

        new_name, ok = QInputDialog.getText(
            self, t("dict_btn_dup_prof"), f"Name for clone of '{old_name}':", text=f"{old_name} (Copy)"
        )
        if not ok or not new_name.strip():
            return
        try:
            self.learning_engine.duplicate_profile(pid, new_name.strip())
            self.load_profiles_data()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to clone profile: {e}")

    def edit_profile_action(self):
        selected_rows = self.table_profiles.selectionModel().selectedRows()
        if not selected_rows:
            QMessageBox.warning(self, t("notice_title"), "Please select a profile to edit.")
            return
        row = selected_rows[0].row()
        pid = self.table_profiles.item(row, 1).data(Qt.ItemDataRole.UserRole)
        current_name = self.table_profiles.item(row, 1).text()
        current_desc = self.table_profiles.item(row, 2).text()

        dlg = _ProfileEditorDialog(
            t("dict_edit_prof_title"),
            name=current_name,
            description=current_desc,
            show_seed_option=False,
            parent=self,
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        new_name, new_desc, _ = dlg.get_values()
        self.learning_engine.rename_profile(pid, new_name, new_desc)
        self.load_all_data()

    def merge_profile_action(self):
        selected_rows = self.table_profiles.selectionModel().selectedRows()
        if not selected_rows:
            QMessageBox.warning(self, t("notice_title"), "Please select a profile to merge.")
            return
        row = selected_rows[0].row()
        src_pid = self.table_profiles.item(row, 1).data(Qt.ItemDataRole.UserRole)
        src_name = self.table_profiles.item(row, 1).text()
        active_name = self.learning_engine.get_active_profile_name()

        if src_pid == self.learning_engine.get_active_profile_id():
            QMessageBox.information(self, t("notice_title"), "This is already the active profile.")
            return

        confirm = QMessageBox.question(
            self,
            t("dict_btn_merge_prof"),
            f"Merge all rules from '{src_name}' into active profile '{active_name}'?\n\nAll rules will be added without deleting existing rules.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm == QMessageBox.StandardButton.Yes:
            try:
                count = self.learning_engine.merge_profiles(src_pid)
                self.load_all_data()
                QMessageBox.information(self, "Merge Complete", f"Successfully merged {count} rules into '{active_name}'.")
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Failed to merge rules:\n{e}")

    def delete_profile_action(self):
        selected_rows = self.table_profiles.selectionModel().selectedRows()
        if not selected_rows:
            QMessageBox.warning(self, t("notice_title"), "Please select a profile to delete.")
            return
        if len(self.learning_engine.list_profiles()) <= 1:
            QMessageBox.warning(self, t("notice_title"), "Cannot delete the only remaining profile.")
            return

        row = selected_rows[0].row()
        pid = self.table_profiles.item(row, 1).data(Qt.ItemDataRole.UserRole)
        name = self.table_profiles.item(row, 1).text()

        confirm = QMessageBox.question(
            self,
            "Confirm Profile Deletion",
            f"Are you sure you want to permanently delete profile '{name}' and all its learned rules?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm == QMessageBox.StandardButton.Yes:
            self.learning_engine.delete_profile(pid)
            self.load_all_data()

    # =========================================================================
    # Tab 3: History & Undo (v1.6)
    # =========================================================================

    def _init_history_tab(self):
        layout = QVBoxLayout(self.tab_history)
        layout.setSpacing(10)
        layout.setContentsMargins(12, 12, 12, 12)

        top_row = QHBoxLayout()
        lbl_desc = QLabel(t("dict_history_desc"))
        lbl_desc.setProperty("role", "muted")
        lbl_desc.setWordWrap(True)
        lbl_desc.setStyleSheet("font-size: 12px;")
        top_row.addWidget(lbl_desc, 1)

        self.btn_undo_last = QPushButton(t("dict_history_btn_undo"))
        self.btn_undo_last.setObjectName("btn_warning")
        self.btn_undo_last.clicked.connect(self.undo_last_learn_action)
        top_row.addWidget(self.btn_undo_last)
        layout.addLayout(top_row)

        self.table_history = QTableWidget()
        self.table_history.setColumnCount(3)
        self.table_history.setHorizontalHeaderLabels([
            t("dict_history_col_time"),
            t("dict_history_col_page"),
            t("dict_history_col_pairs"),
        ])
        self.table_history.verticalHeader().setVisible(False)
        self.table_history.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table_history.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table_history.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table_history.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table_history.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table_history.setAlternatingRowColors(True)
        layout.addWidget(self.table_history, 1)

        self.lbl_history_status = QLabel("")
        self.lbl_history_status.setProperty("role", "muted")
        self.lbl_history_status.setStyleSheet("font-size: 12px;")
        layout.addWidget(self.lbl_history_status)

    def _fetch_history_entries(self) -> List[Dict[str, Any]]:
        get_hist = getattr(self.learning_engine, "get_history", None)
        if callable(get_hist):
            try:
                return list(get_hist(limit=100))
            except TypeError:
                return list(get_hist())
            except Exception:
                pass
        # Safe SQLite fallback
        entries: List[Dict[str, Any]] = []
        try:
            conn = self.learning_engine._get_connection()
            cur = conn.cursor()
            cur.execute(
                "SELECT id, page_name, raw_line, corrected_line, timestamp FROM history ORDER BY id DESC LIMIT 100"
            )
            for row in cur.fetchall():
                entries.append({
                    "id": row[0],
                    "page_name": row[1] or "",
                    "raw_line": row[2] or "",
                    "corrected_line": row[3] or "",
                    "timestamp": row[4] or "",
                })
        except Exception:
            pass
        return entries

    def load_history_data(self):
        self.table_history.setRowCount(0)
        entries = self._fetch_history_entries()
        self.btn_undo_last.setEnabled(len(entries) > 0)

        if not entries:
            self.lbl_history_status.setText(t("dict_history_empty"))
            return

        self.lbl_history_status.setText("")
        for e in entries:
            row = self.table_history.rowCount()
            self.table_history.insertRow(row)
            self.table_history.setRowHeight(row, 32)

            ts = self._format_updated(e.get("timestamp"))
            it_ts = QTableWidgetItem(ts)
            it_ts.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table_history.setItem(row, 0, it_ts)

            it_pg = QTableWidgetItem(str(e.get("page_name") or "—"))
            self.table_history.setItem(row, 1, it_pg)

            pairs = e.get("pairs") or e.get("rules") or []
            if pairs and isinstance(pairs, list):
                summary_parts = []
                for p in pairs[:6]:
                    if isinstance(p, dict):
                        r_s = p.get("raw_text") or p.get("raw") or ""
                        c_s = p.get("corrected_text") or p.get("corrected") or ""
                        if r_s and c_s:
                            summary_parts.append(f"{r_s} → {c_s}")
                    elif isinstance(p, (list, tuple)) and len(p) >= 2:
                        summary_parts.append(f"{p[0]} → {p[1]}")
                if len(pairs) > 6:
                    summary_parts.append(f"(+{len(pairs) - 6})")
                summary = "  •  ".join(summary_parts)
            else:
                corr_preview = str(e.get("corrected_line", "")).replace("\n", " ").strip()
                summary = corr_preview[:100] + ("…" if len(corr_preview) > 100 else "") if corr_preview else "—"

            it_sum = QTableWidgetItem(summary)
            it_sum.setToolTip(summary)
            self.table_history.setItem(row, 2, it_sum)

    def undo_last_learn_action(self):
        active_name = self.learning_engine.get_active_profile_name()
        reply = QMessageBox.question(
            self,
            t("dict_history_undo_confirm_title"),
            t("dict_history_undo_confirm_msg", profile=active_name),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        undo_fn = getattr(self.learning_engine, "undo_last_learn", None)
        reverted_count = 0
        if callable(undo_fn):
            try:
                res = undo_fn()
                if isinstance(res, int):
                    reverted_count = res
                elif isinstance(res, (list, tuple)):
                    reverted_count = len(res)
                elif isinstance(res, dict):
                    reverted_count = int(
                        res.get("undone", res.get("reverted", res.get("count", 0))) or 0
                    )
                elif res:
                    reverted_count = 1
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Could not undo last learning session:\n{e}")
                return
        else:
            # Graceful fallback if backend undo isn't present yet
            QMessageBox.information(self, t("notice_title"), t("dict_history_undo_empty"))
            return

        self.load_all_data()
        if reverted_count > 0:
            self.lbl_history_status.setText(t("dict_history_undo_done", count=reverted_count))
        else:
            self.lbl_history_status.setText(t("dict_history_undo_empty"))

    # =========================================================================
    # Tab 4: Backup & Restore
    # =========================================================================

    def _init_backup_tab(self):
        layout = QVBoxLayout(self.tab_backup)
        layout.setSpacing(14)
        layout.setContentsMargins(14, 14, 14, 14)

        grp_backup = QGroupBox(t("dict_grp_backup"))
        backup_layout = QVBoxLayout(grp_backup)
        backup_layout.setSpacing(8)

        lbl_b_desc = QLabel(t("dict_lbl_backup_desc"))
        lbl_b_desc.setProperty("role", "muted")
        lbl_b_desc.setWordWrap(True)
        lbl_b_desc.setStyleSheet("font-size: 12px;")
        backup_layout.addWidget(lbl_b_desc)

        b_buttons = QHBoxLayout()
        btn_quick = QPushButton(t("dict_btn_quick_backup"))
        btn_quick.setObjectName("btn_primary")
        btn_quick.clicked.connect(self.quick_backup_action)
        b_buttons.addWidget(btn_quick)

        btn_save_as = QPushButton(t("dict_btn_save_as"))
        btn_save_as.clicked.connect(self.save_backup_as_action)
        b_buttons.addWidget(btn_save_as)

        btn_open_folder = QPushButton(t("dict_btn_open_folder"))
        btn_open_folder.clicked.connect(self.open_backups_folder_action)
        b_buttons.addWidget(btn_open_folder)
        backup_layout.addLayout(b_buttons)
        layout.addWidget(grp_backup)

        grp_restore = QGroupBox(t("dict_grp_restore"))
        restore_layout = QVBoxLayout(grp_restore)
        restore_layout.setSpacing(8)

        lbl_r_desc = QLabel(t("dict_lbl_restore_desc"))
        lbl_r_desc.setProperty("role", "muted")
        lbl_r_desc.setWordWrap(True)
        lbl_r_desc.setStyleSheet("font-size: 12px;")
        restore_layout.addWidget(lbl_r_desc)

        r_buttons = QHBoxLayout()
        btn_restore_new = QPushButton(t("dict_btn_restore_new"))
        btn_restore_new.setToolTip(t("dict_btn_restore_new_tooltip"))
        btn_restore_new.clicked.connect(lambda: self.restore_action(as_new=True))
        r_buttons.addWidget(btn_restore_new)

        btn_restore_overwrite = QPushButton(t("dict_btn_restore_overwrite"))
        btn_restore_overwrite.setToolTip(t("dict_btn_restore_overwrite_tooltip"))
        btn_restore_overwrite.clicked.connect(lambda: self.restore_action(as_new=False))
        r_buttons.addWidget(btn_restore_overwrite)

        btn_merge_file = QPushButton(t("dict_btn_merge_file"))
        btn_merge_file.setToolTip(t("dict_btn_merge_file_tooltip"))
        btn_merge_file.clicked.connect(self.merge_from_file_action)
        r_buttons.addWidget(btn_merge_file)
        restore_layout.addLayout(r_buttons)
        layout.addWidget(grp_restore)

        grp_share = QGroupBox(t("dict_grp_share"))
        share_layout = QVBoxLayout(grp_share)
        share_layout.setSpacing(8)

        lbl_s_desc = QLabel(t("dict_lbl_share_desc"))
        lbl_s_desc.setProperty("role", "muted")
        lbl_s_desc.setWordWrap(True)
        lbl_s_desc.setStyleSheet("font-size: 12px;")
        share_layout.addWidget(lbl_s_desc)

        s_buttons = QHBoxLayout()
        btn_export_json = QPushButton(t("dict_btn_export_json"))
        btn_export_json.clicked.connect(self.export_json_action)
        s_buttons.addWidget(btn_export_json)

        btn_import_json = QPushButton(t("dict_btn_import_json"))
        btn_import_json.clicked.connect(self.import_json_action)
        s_buttons.addWidget(btn_import_json)
        share_layout.addLayout(s_buttons)
        layout.addWidget(grp_share)

        layout.addStretch()

    def quick_backup_action(self):
        try:
            path = self.learning_engine.quick_backup()
            QMessageBox.information(
                self, "Backup Complete", f"Full backup of active profile created:\n\n{path}"
            )
        except Exception as e:
            QMessageBox.critical(self, "Backup Error", f"Failed to create backup:\n{e}")

    def save_backup_as_action(self):
        pname = self.learning_engine.get_active_profile_name()
        default_name = f"OhrHaKsav_{pname}.ohrhaksav"
        path, _ = QFileDialog.getSaveFileName(
            self, "Save Backup File", default_name, "Ohr HaKsav Backup (*.ohrhaksav *.ksavbackup);;SQLite Database (*.db)"
        )
        if not path:
            return
        try:
            self.learning_engine.backup_profile(self.learning_engine.get_active_profile_id(), path)
            QMessageBox.information(self, "Backup Saved", f"Backup saved successfully to:\n{path}")
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to save backup:\n{e}")

    def open_backups_folder_action(self):
        folder = self.learning_engine.backups_dir
        if os.path.exists(folder):
            try:
                os.startfile(folder)
            except Exception:
                subprocess.Popen(["explorer", folder])
        else:
            QMessageBox.information(self, t("notice_title"), "Backups folder has not been created yet.")

    def restore_action(self, as_new: bool):
        title = "Select Backup File to Restore as New Profile" if as_new else "Select Backup File to Overwrite Active Profile"
        path, _ = QFileDialog.getOpenFileName(
            self, title, "", "Backup Files (*.ohrhaksav *.ksavbackup *.db *.json);;All Files (*.*)"
        )
        if not path:
            return

        prof_name = ""
        if as_new:
            base_suggest = os.path.splitext(os.path.basename(path))[0]
            name, ok = QInputDialog.getText(self, "Restored Profile Name", "New profile name:", text=base_suggest)
            if not ok or not name.strip():
                return
            prof_name = name.strip()
        else:
            active_name = self.learning_engine.get_active_profile_name()
            confirm = QMessageBox.question(
                self,
                "Confirm Restore",
                f"This will replace all rules in active profile '{active_name}' with the backup data.\n\nAn automatic safety pre-backup will be made.\n\nContinue?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if confirm != QMessageBox.StandardButton.Yes:
                return

        try:
            pid = self.learning_engine.restore_profile(path, profile_name=prof_name, as_new_profile=as_new)
            self.learning_engine.set_active_profile(pid)
            self.load_all_data()
            QMessageBox.information(
                self, "Restore Complete", f"Data restored successfully to profile '{self.learning_engine.get_active_profile_name()}'."
            )
        except Exception as e:
            QMessageBox.critical(self, "Restore Error", f"Error restoring backup:\n{e}")

    def merge_from_file_action(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Rule File to Merge", "", "Rule Files (*.ohrhaksav *.ksavbackup *.db *.json);;All Files (*.*)"
        )
        if not path:
            return

        active_name = self.learning_engine.get_active_profile_name()
        try:
            count = self.learning_engine.merge_profiles(path)
            self.load_all_data()
            QMessageBox.information(
                self, "Merge Complete", f"Successfully added and merged {count} rules into active profile '{active_name}'."
            )
        except Exception as e:
            QMessageBox.critical(self, "Merge Error", f"Error merging file:\n{e}")

    def export_json_action(self):
        pname = _sanitize_export_filename(self.learning_engine.get_active_profile_name())
        default_file = f"ohr_haksav_rules_{pname}.json"
        path, _ = QFileDialog.getSaveFileName(self, "Export Rules to JSON", default_file, "JSON Files (*.json)")
        if not path:
            return
        try:
            rules = self.learning_engine.get_all_replacements(active_only=False, include_all_enabled=False)
            tmp_path = path + ".tmp"
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(rules, f, ensure_ascii=False, indent=2)
            os.replace(tmp_path, path)
            QMessageBox.information(self, "Export Complete", f"Saved {len(rules)} rules to file.")
        except Exception as e:
            QMessageBox.critical(
                self,
                "Export Error",
                f"Failed to export rules to JSON:\n{e}\n\n{get_support_error_hint()}",
            )

    def import_json_action(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import Rules from JSON", "", "JSON Files (*.json)")
        if not path:
            return
        try:
            count = self.learning_engine.merge_profiles(path)
            self.load_all_data()
            QMessageBox.information(self, "Import Complete", f"Imported and merged {count} rules successfully.")
        except Exception as e:
            QMessageBox.critical(self, "Import Error", f"Error reading file:\n{e}")

    # =========================================================================
    # Master Data Reload
    # =========================================================================

    def load_all_data(self):
        self.load_rules_data()
        self.load_profiles_data()
        self.load_history_data()
