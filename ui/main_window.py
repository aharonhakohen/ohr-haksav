# -*- coding: utf-8 -*-
"""
TorahNotesOCR - Main Application Window (v1.6)
Modern, high-contrast side-by-side OCR & handwriting transcription studio.
Features:
- Interactive Learning Studio workflow (post-OCR diff baseline, profile switcher,
  clickable Applied Rules pill with 1-click Undo & Disable, right-click Teach Correction,
  Find & Replace 1-click Learn, instant Apply to Other Scanned Pages)
- Cooperative Cancel Scan, non-blocking batch completion, atomic debounced session saves
- Scoped Delete shortcut, data-safe page removal, persisted OCR/view settings
- Dynamic EN/HE localization, automatic RTL/LTR switching, and WCAG AA Light/Dark themes
"""

from __future__ import annotations

import hashlib
import inspect
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from PIL import Image, ImageOps

from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QFormLayout,
    QSplitter, QListWidget, QListWidgetItem, QPushButton,
    QLabel, QProgressBar, QFileDialog, QMessageBox,
    QFrame, QInputDialog, QMenu, QToolButton, QSizePolicy,
    QComboBox, QDialog, QTableWidget, QTableWidgetItem,
    QHeaderView, QLineEdit, QCheckBox
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QTimer
from PyQt6.QtGui import (
    QIcon, QImage, QPixmap, QAction, QActionGroup, QKeySequence,
    QShortcut, QFont, QGuiApplication, QCursor
)

from core.image_loader import open_image_safe
from core.resources import get_resource_path, get_app_version
from core.rule_engine import (
    build_word_boundary_pattern as _build_wb_pattern,
    extract_corrections_with_context as _re_extract_with_context,
)
from core.ocr_engine import OCREngine
from core.learning_engine import LearningEngine
from core.logger import log
from ui.image_viewer import DocumentViewer
from ui.text_editor import HebrewTextEditor
from ui.update_banner import UpdateBanner
from ui.theme import DARK_THEME, LIGHT_THEME
from ui.i18n import (
    t, I18nManager, SETTINGS_PATH, get_current_language, get_app_data_dir, get_support_error_hint,
)

SESSION_PATH = os.path.join(get_app_data_dir(), "active_session.json")


def _atomic_write_json(path: str, data: Any):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp_path, path)


def _get_windows_documents_dir() -> str:
    """Resolve user's true Documents path (respecting Windows domain Folder Redirection & OneDrive)."""
    if sys.platform == "win32":
        try:
            import ctypes
            buf = ctypes.create_unicode_buffer(260)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 0x0005, None, 0, buf) == 0:
                val = buf.value.strip()
                if val and os.path.isdir(val):
                    return val
        except Exception:
            pass
        try:
            import winreg
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
            ) as k:
                val, _ = winreg.QueryValueEx(k, "Personal")
                expanded = os.path.expandvars(val).strip()
                if expanded and os.path.isdir(expanded):
                    return expanded
        except Exception:
            pass
    docs = os.path.join(os.path.expanduser("~"), "Documents")
    return docs if os.path.isdir(docs) else os.path.expanduser("~")


_MAX_PDF_RENDER_SIDE = 2400
_HEB_TEXT_RE = re.compile(r"[\u0590-\u05FF]")
_LAT_TEXT_RE = re.compile(r"[A-Za-z]")


def _short_path_hash(path: str) -> str:
    return hashlib.sha1(os.path.abspath(path).encode("utf-8", errors="ignore")).hexdigest()[:8]


class OCRWorker(QThread):
    progress = pyqtSignal(int, int, str)
    scan_completed = pyqtSignal(int, dict)  # (target_page_idx, result_dict) - avoids shadowing QThread.finished
    cancelled = pyqtSignal(int)       # (target_page_idx,)
    error = pyqtSignal(int, str)      # (target_page_idx, error_msg)

    def __init__(
        self,
        ocr_engine: OCREngine,
        learning_engine: LearningEngine,
        image_path: str,
        rotation: int = 0,
        page_idx: int = 0,
        cancel_event: Optional[threading.Event] = None,
        pdf_source_path: str = "",
        pdf_page_index: int = -1,
        pdf_render_scale: float = 1.0,
    ):
        super().__init__()
        self.ocr_engine = ocr_engine
        self.learning_engine = learning_engine
        self.image_path = image_path
        self.rotation = rotation
        self.page_idx = page_idx
        self.cancel_event = cancel_event or threading.Event()
        self.pdf_source_path = pdf_source_path
        self.pdf_page_index = pdf_page_index
        self.pdf_render_scale = pdf_render_scale

    def run(self):
        try:
            if self.cancel_event.is_set() or self.isInterruptionRequested():
                self.cancelled.emit(self.page_idx)
                return

            with open_image_safe(self.image_path) as im:
                pil_img = ImageOps.exif_transpose(im).copy()
            if self.rotation % 360 != 0:
                pil_img = pil_img.rotate(-self.rotation, expand=True)

            if self.cancel_event.is_set() or self.isInterruptionRequested():
                self.cancelled.emit(self.page_idx)
                return

            def progress_callback(cur, tot, msg):
                if not self.cancel_event.is_set():
                    self.progress.emit(cur, tot, msg)

            raw_result = None
            if (
                getattr(self.ocr_engine, "prefer_digital_pdf", True)
                and self.pdf_source_path
                and self.pdf_page_index >= 0
                and (self.rotation % 360 == 0)
                and os.path.isfile(self.pdf_source_path)
            ):
                from core.digital_pdf import extract_digital_pdf_from_file

                progress_callback(15, 100, "Checking PDF for embedded Unicode text...")
                raw_result = extract_digital_pdf_from_file(
                    self.pdf_source_path,
                    self.pdf_page_index,
                    render_scale=self.pdf_render_scale,
                    img_size=pil_img.size,
                    learning_engine=self.learning_engine,
                    language_mode=getattr(self.ocr_engine, "language_mode", "he+en"),
                )
                if raw_result is not None:
                    progress_callback(100, 100, "Extracted digital PDF text!")

            if raw_result is None:
                kwargs: Dict[str, Any] = {
                    "learning_engine": self.learning_engine,
                    "progress_callback": progress_callback,
                }
                try:
                    sig = inspect.signature(self.ocr_engine.recognize_page)
                    if "cancel_event" in sig.parameters:
                        kwargs["cancel_event"] = self.cancel_event
                except Exception:
                    pass

                raw_result = self.ocr_engine.recognize_page(pil_img, **kwargs)

            if self.cancel_event.is_set() or self.isInterruptionRequested() or raw_result.get("cancelled"):
                self.cancelled.emit(self.page_idx)
                return

            applied_rules: List[List[str]] = []
            raw_lines = []
            for ln in raw_result.get("lines", []):
                raw_lines.append(ln.get("raw_text", ln.get("text", "")))
                for pair in ln.get("applied", []):
                    if isinstance(pair, (list, tuple)) and len(pair) >= 2:
                        applied_rules.append([str(pair[0]), str(pair[1])])

            final_result = {
                "source_path": self.image_path,
                "raw_text": "\n".join(ln_t for ln_t in raw_lines if ln_t) or raw_result.get("full_text", ""),
                "text": raw_result.get("full_text", ""),
                "lines": raw_result.get("lines", []),
                "corrections_applied": int(raw_result.get("corrections_applied", len(applied_rules))),
                "rules_details": applied_rules,
                "language_mode": raw_result.get("language_mode", "he+en"),
                "image_size": raw_result.get("image_size"),
                "was_auto_oriented_90": bool(raw_result.get("was_auto_oriented_90", False)),
                "flipped_180": bool(raw_result.get("flipped_180", False)),
            }
            self.scan_completed.emit(self.page_idx, final_result)
        except Exception as e:
            if self.cancel_event.is_set() or self.isInterruptionRequested():
                self.cancelled.emit(self.page_idx)
            else:
                self.error.emit(self.page_idx, str(e))


def _build_thumbnail_qimage(path: str, max_side: int = 64) -> Optional[QImage]:
    """Builds a thread-safe QImage thumbnail off the GUI thread (never constructs QPixmap)."""
    try:
        with open_image_safe(path) as im:
            im_t = ImageOps.exif_transpose(im).convert("RGBA")
            im_t.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
            w, h = im_t.size
            if w <= 0 or h <= 0:
                return None
            raw = im_t.tobytes("raw", "RGBA")
            return QImage(raw, w, h, w * 4, QImage.Format.Format_RGBA8888).copy()
    except Exception:
        return None


class PageImportWorker(QThread):
    """Renders PDF pages, runs spread/auto-orient checks, and creates thumbnails off the GUI thread."""

    progress = pyqtSignal(int, int, str)
    page_ready = pyqtSignal(dict)
    warning = pyqtSignal(str, str)
    import_completed = pyqtSignal(int, bool)

    def __init__(self, ocr_engine: OCREngine, file_paths: List[str]):
        super().__init__()
        self.ocr_engine = ocr_engine
        self.file_paths = list(file_paths)

    def run(self):
        expanded_entries: List[Tuple[str, str, int, float]] = []
        total_inputs = max(1, len(self.file_paths))

        for in_idx, path in enumerate(self.file_paths):
            if self.isInterruptionRequested():
                break
            fname = os.path.basename(path)
            if path.lower().endswith(".pdf"):
                try:
                    import fitz
                    base_name = os.path.splitext(fname)[0]
                    path_hash = _short_path_hash(path)
                    cache_dir = os.path.join(get_app_data_dir(), "pdf_cache", f"{path_hash}_{base_name}")
                    os.makedirs(cache_dir, exist_ok=True)
                    with fitz.open(path) as doc:
                        num_pages = len(doc)
                        log.info(f"Extracting {num_pages} page(s) from PDF '{fname}'...")
                        base_scale = 200.0 / 72.0
                        for page_idx in range(num_pages):
                            if self.isInterruptionRequested():
                                break
                            self.progress.emit(
                                in_idx,
                                total_inputs,
                                f"Rendering PDF {fname} ({page_idx + 1}/{num_pages})...",
                            )
                            page = doc[page_idx]
                            rect = page.rect
                            max_pt = max(float(rect.width), float(rect.height), 1.0)
                            render_scale = max(0.05, min(base_scale, _MAX_PDF_RENDER_SIDE / max_pt))
                            pix = page.get_pixmap(matrix=fitz.Matrix(render_scale, render_scale), alpha=False)
                            out_img = os.path.join(cache_dir, f"{base_name}_p{page_idx + 1:02d}.png")
                            pix.save(out_img)
                            expanded_entries.append((out_img, path, page_idx, render_scale))
                except Exception as e:
                    log.error(f"Error rendering PDF '{path}': {e}")
                    self.warning.emit(
                        "PDF Import Warning",
                        f"Could not extract pages from {fname}:\n{e}",
                    )
            else:
                expanded_entries.append((path, "", -1, 1.0))

        added = 0
        spread_detected = False
        total_out = max(1, len(expanded_entries))
        for idx, (path, pdf_src, pdf_pg_idx, pdf_scale) in enumerate(expanded_entries):
            if self.isInterruptionRequested():
                break
            fname = os.path.basename(path)
            self.progress.emit(idx, total_out, f"Preparing {fname} ({idx + 1}/{len(expanded_entries)})...")
            init_rot = 0
            page_spread = False
            try:
                with open_image_safe(path) as im:
                    im_trans = ImageOps.exif_transpose(im)
                    if im_trans.width > im_trans.height * 1.25 and self.ocr_engine.detect_and_split_two_page_spread(im_trans, force=False) is not None:
                        page_spread = True
                        spread_detected = True
                    else:
                        _, rotated = self.ocr_engine.auto_orient_if_sideways(im_trans)
                        if rotated:
                            init_rot = 90
                            log.info(f"Auto-orient on attach: {fname} is sideways ({im_trans.width}x{im_trans.height}). Default rotation set to 90° CW.")
            except Exception:
                pass

            if self.isInterruptionRequested():
                break
            thumb_qimg = _build_thumbnail_qimage(path, max_side=64)
            self.page_ready.emit({
                "path": path,
                "filename": fname,
                "rotation": init_rot,
                "spread_detected": page_spread,
                "thumbnail": thumb_qimg,
                "pdf_source_path": pdf_src,
                "pdf_page_index": pdf_pg_idx,
                "pdf_render_scale": pdf_scale,
            })
            added += 1

        self.import_completed.emit(added, spread_detected)


class PagePreviewWorker(QThread):
    """Decodes full-resolution page image off the GUI thread when switching notebook pages."""

    preview_loaded = pyqtSignal(int, int, object, int)  # (request_id, page_row, pil_img, rotation)
    preview_error = pyqtSignal(int, str)

    def __init__(self, request_id: int, page_row: int, image_path: str, rotation: int = 0):
        super().__init__()
        self.request_id = request_id
        self.page_row = page_row
        self.image_path = image_path
        self.rotation = rotation

    def run(self):
        try:
            if self.isInterruptionRequested():
                return
            with open_image_safe(self.image_path) as im:
                pil_img = ImageOps.exif_transpose(im).copy()
            if self.isInterruptionRequested():
                return
            self.preview_loaded.emit(self.request_id, self.page_row, pil_img, self.rotation)
        except Exception as e:
            if not self.isInterruptionRequested():
                self.preview_error.emit(self.request_id, str(e))


class ModelPreWarmWorker(QThread):
    def __init__(self, ocr_engine: OCREngine):
        super().__init__()
        self.ocr_engine = ocr_engine

    def run(self):
        try:
            if self.isInterruptionRequested():
                return
            log.info("Background model pre-warming started...")
            self.ocr_engine.load_model()
            if self.isInterruptionRequested():
                return
            try:
                from core.printed_ocr import printed_model_exists

                if printed_model_exists(getattr(self.ocr_engine, "model_dir", None)):
                    self.ocr_engine.load_printed_model()
            except Exception as pe:
                log.debug(f"Printed OCR pre-warm skipped: {pe}")
            if self.isInterruptionRequested():
                return
            try:
                from core.bilingual_ocr import english_model_exists

                lang_mode = getattr(self.ocr_engine, "language_mode", "he+en")
                if lang_mode in ("he+en", "en") and english_model_exists(getattr(self.ocr_engine, "model_dir", None)):
                    self.ocr_engine.load_english_model()
            except Exception as ee:
                log.debug(f"English OCR pre-warm skipped: {ee}")
            log.info("Background model pre-warming complete. Neural OCR engines ready.")
        except Exception as e:
            log.debug(f"Pre-warm skipped: {e}")


class RegionOCRWorker(QThread):
    region_completed = pyqtSignal(str, int)
    cancelled = pyqtSignal()
    error = pyqtSignal(str)

    def __init__(
        self,
        ocr_engine: OCREngine,
        learning_engine: LearningEngine,
        image_path: str,
        rotation: int,
        box: tuple,
        cancel_event: Optional[threading.Event] = None,
    ):
        super().__init__()
        self.ocr_engine = ocr_engine
        self.learning_engine = learning_engine
        self.image_path = image_path
        self.rotation = rotation
        self.box = box
        self.cancel_event = cancel_event or threading.Event()

    def run(self):
        try:
            if self.cancel_event.is_set() or self.isInterruptionRequested():
                self.cancelled.emit()
                return
            with open_image_safe(self.image_path) as im:
                pil_img = ImageOps.exif_transpose(im).copy()
            if self.rotation % 360 != 0:
                pil_img = pil_img.rotate(-self.rotation, expand=True)

            kwargs: Dict[str, Any] = {"learning_engine": self.learning_engine}
            try:
                sig = inspect.signature(self.ocr_engine.recognize_region)
                if "cancel_event" in sig.parameters:
                    kwargs["cancel_event"] = self.cancel_event
            except Exception:
                pass

            res = self.ocr_engine.recognize_region(pil_img, self.box, **kwargs)
            if self.cancel_event.is_set() or self.isInterruptionRequested() or res.get("cancelled"):
                self.cancelled.emit()
                return
            self.region_completed.emit(res.get("full_text", ""), int(res.get("corrections_applied", 0)))
        except Exception as e:
            if self.cancel_event.is_set() or self.isInterruptionRequested():
                self.cancelled.emit()
            else:
                self.error.emit(str(e))


class _AppliedRulesDialog(QDialog):
    """Popover/dialog listing every (OCR Read -> Auto-Corrected) rule applied on the active page with 1-click Undo & Disable."""

    def __init__(self, applied_rules: List[List[str]], on_undo_cb, parent=None):
        super().__init__(parent)
        self.on_undo_cb = on_undo_cb
        is_he = (get_current_language() == "he")
        self.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft if is_he else Qt.LayoutDirection.LeftToRight
        )
        self.setWindowTitle(t("applied_rules_title"))
        self.resize(580, 380)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        lbl_desc = QLabel(t("applied_rules_desc"))
        lbl_desc.setProperty("role", "muted")
        lbl_desc.setWordWrap(True)
        lbl_desc.setStyleSheet("font-size: 12px;")
        layout.addWidget(lbl_desc)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels([
            t("applied_rules_col_raw"),
            t("applied_rules_col_corr"),
            t("applied_rules_col_action"),
        ])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.table, 1)

        self.lbl_empty = QLabel(t("applied_rules_empty"))
        self.lbl_empty.setProperty("role", "muted")
        self.lbl_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_empty.setVisible(False)
        layout.addWidget(self.lbl_empty)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_close = QPushButton(t("dict_btn_close"))
        btn_close.setObjectName("btn_primary")
        btn_close.clicked.connect(self.accept)
        btn_row.addWidget(btn_close)
        layout.addLayout(btn_row)

        self.populate(applied_rules)

    def populate(self, applied_rules: List[List[str]]):
        # Aggregate unique (raw, corr) pairs with occurrence count
        counts: Dict[Tuple[str, str], int] = {}
        order: List[Tuple[str, str]] = []
        for pair in applied_rules or []:
            if isinstance(pair, (list, tuple)) and len(pair) >= 2:
                k = (str(pair[0]), str(pair[1]))
                if k not in counts:
                    counts[k] = 0
                    order.append(k)
                counts[k] += 1

        self.table.setRowCount(0)
        if not order:
            self.table.setVisible(False)
            self.lbl_empty.setVisible(True)
            return

        self.table.setVisible(True)
        self.lbl_empty.setVisible(False)
        word_font = QFont("David", 13)
        word_font.setStyleHint(QFont.StyleHint.Serif)

        for raw, corr in order:
            row = self.table.rowCount()
            self.table.insertRow(row)
            self.table.setRowHeight(row, 34)

            cnt = counts[(raw, corr)]
            raw_disp = f"{raw} (×{cnt})" if cnt > 1 else raw

            it_raw = QTableWidgetItem(raw_disp)
            it_raw.setFont(word_font)
            it_raw.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row, 0, it_raw)

            it_corr = QTableWidgetItem(corr)
            it_corr.setFont(word_font)
            it_corr.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row, 1, it_corr)

            btn_undo = QPushButton(t("applied_rules_undo_btn"))
            btn_undo.setObjectName("btn_warning")
            btn_undo.setStyleSheet("padding: 3px 10px; font-size: 11.5px;")
            btn_undo.clicked.connect(lambda checked=False, r=raw, c=corr: self._handle_undo(r, c))
            wrap = QWidget()
            wlay = QHBoxLayout(wrap)
            wlay.setContentsMargins(4, 2, 4, 2)
            wlay.addWidget(btn_undo)
            self.table.setCellWidget(row, 2, wrap)

    def _handle_undo(self, raw: str, corr: str):
        updated_rules = self.on_undo_cb(raw, corr)
        self.populate(updated_rules)


class _TeachRuleDialog(QDialog):
    """Clean 1-step Teach OCR Correction dialog triggered from Editor right-click."""

    def __init__(self, initial_text: str, profile_name: str, parent=None):
        super().__init__(parent)
        is_he = (get_current_language() == "he")
        self.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft if is_he else Qt.LayoutDirection.LeftToRight
        )
        self.setWindowTitle(t("teach_dialog_title"))
        self.resize(460, 230)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        lbl_desc = QLabel(t("teach_dialog_desc", profile=profile_name))
        lbl_desc.setProperty("role", "muted")
        lbl_desc.setWordWrap(True)
        layout.addWidget(lbl_desc)

        form = QFormLayout()
        form.setSpacing(8)

        word_font = QFont("David", 13)
        self.inp_raw = QLineEdit(initial_text)
        self.inp_raw.setFont(word_font)
        self.inp_raw.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        self.inp_corr = QLineEdit("")
        self.inp_corr.setFont(word_font)
        self.inp_corr.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        form.addRow(t("teach_raw_lbl"), self.inp_raw)
        form.addRow(t("teach_corr_lbl"), self.inp_corr)
        layout.addLayout(form)

        row_mid = QHBoxLayout()
        btn_swap = QPushButton(t("teach_swap_btn"))
        btn_swap.clicked.connect(self._swap_fields)
        row_mid.addWidget(btn_swap)

        self.chk_apply = QCheckBox(t("teach_apply_pages_chk"))
        self.chk_apply.setChecked(True)
        row_mid.addWidget(self.chk_apply, 1)
        layout.addLayout(row_mid)

        btns = QHBoxLayout()
        btns.addStretch()
        btn_cancel = QPushButton(t("close_btn_cancel"))
        btn_cancel.clicked.connect(self.reject)
        btn_save = QPushButton(t("teach_btn_save"))
        btn_save.setObjectName("btn_success")
        btn_save.setDefault(True)
        btn_save.clicked.connect(self._validate_and_accept)
        btns.addWidget(btn_cancel)
        btns.addWidget(btn_save)
        layout.addLayout(btns)

        self.inp_corr.setFocus()

    def _swap_fields(self):
        a = self.inp_raw.text()
        b = self.inp_corr.text()
        self.inp_raw.setText(b)
        self.inp_corr.setText(a)

    def _validate_and_accept(self):
        r = self.inp_raw.text().strip()
        c = self.inp_corr.text().strip()
        if not r or not c or r == c:
            if not r:
                self.inp_raw.setFocus()
            else:
                self.inp_corr.setFocus()
            return
        self.accept()

    def get_values(self) -> Tuple[str, str, bool]:
        return (
            self.inp_raw.text().strip(),
            self.inp_corr.text().strip(),
            self.chk_apply.isChecked(),
        )


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(t("app_title"))
        self.resize(1220, 790)
        self.setMinimumSize(960, 600)

        icon_path = get_resource_path(os.path.join("assets", "ohr_haksav.png"))
        if not os.path.exists(icon_path):
            icon_path = get_resource_path(os.path.join("assets", "ohr_haksav.ico"))
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))

        # Core Engines
        self.learning_engine = LearningEngine()
        self.ocr_engine = OCREngine()

        # State & Persisted Settings
        self.pages: List[Dict[str, Any]] = []
        self.current_page_idx = -1
        self.is_dark_theme = False
        self._saved_show_stats = False
        self._saved_high_accuracy = False
        self._saved_clean_shadows = False
        self._saved_clean_bleedthrough = False
        self._saved_auto_crop_desk = True
        self._saved_handwriting_preset = "auto"
        self._saved_use_local_vlm = False
        self._saved_prefer_digital_pdf = True
        self._load_ui_settings()

        self.active_worker: Optional[OCRWorker] = None
        self._region_worker: Optional[RegionOCRWorker] = None
        self._import_worker: Optional[PageImportWorker] = None
        self._preview_worker: Optional[PagePreviewWorker] = None
        self._preview_request_id = 0
        self._retired_workers: List[QThread] = []
        self._ocr_cancel_event = threading.Event()
        self._batch_scanning = False
        self._remote_update_data = None
        self._startup_update_worker = None
        self._prewarm_worker = None

        # Debounced timers for smooth typing on roaming Windows domain profiles
        self._session_save_timer = QTimer(self)
        self._session_save_timer.setSingleShot(True)
        self._session_save_timer.setInterval(1500)
        self._session_save_timer.timeout.connect(self._save_session_state_now)

        self._learn_btn_timer = QTimer(self)
        self._learn_btn_timer.setSingleShot(True)
        self._learn_btn_timer.setInterval(300)
        self._learn_btn_timer.timeout.connect(self._update_learn_button_status_now)

        self._init_ui()
        self._restore_persisted_toggles()
        self._refresh_profiles_ui()
        self._retranslate_ui()
        self.apply_theme()

        self.setAcceptDrops(True)

        # Interactive connections between Viewer and Proofreading Editor
        self.viewer.line_clicked.connect(self._on_viewer_line_clicked)
        self.viewer.remove_line_requested.connect(self._remove_line_at_index)
        self.viewer.region_selected.connect(self._on_region_selected)
        self.viewer.selection_mode_changed.connect(self._on_viewer_selection_mode_changed)
        self.viewer.zoom_changed.connect(self._on_viewer_zoom_changed)

        self.editor.line_focused.connect(self._on_editor_line_focused)
        self.editor.replace_all_pages_requested.connect(self._replace_all_across_notebook)
        self.editor.replace_rule_requested.connect(self._on_find_replace_learn_rule)
        self.editor.teach_word_requested.connect(self._open_teach_word_dialog)

        # Restore previous session if present
        QTimer.singleShot(400, self.check_restore_previous_session)

        # Pre-warm neural vision model in background
        QTimer.singleShot(800, self._start_model_prewarm)

        # Silent background update check after UI loads
        QTimer.singleShot(2500, self._start_startup_update_check)

    # =========================================================================
    # UI Construction
    # =========================================================================

    def _init_ui(self):
        self._create_menu_bar()

        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(8, 6, 8, 8)
        main_layout.setSpacing(6)

        self._create_top_toolbar(main_layout)

        self.update_banner = UpdateBanner(
            on_install_clicked=self._on_banner_install_clicked,
            on_details_clicked=self._on_banner_details_clicked,
            parent=central,
        )
        main_layout.addWidget(self.update_banner)

        content_splitter = QSplitter(Qt.Orientation.Horizontal)
        content_splitter.setChildrenCollapsible(False)

        content_splitter.addWidget(self._create_sidebar())
        content_splitter.addWidget(self._create_viewer_panel())
        content_splitter.addWidget(self._create_editor_panel())
        content_splitter.setSizes([200, 500, 500])
        main_layout.addWidget(content_splitter, 1)

        self._create_status_bar(main_layout)

    def _create_menu_bar(self):
        mb = self.menuBar()

        # File Menu
        self.m_file = mb.addMenu(t("menu_file"))
        self.act_file_add = QAction(t("menu_file_add"), self)
        self.act_file_add.setShortcut(QKeySequence("Ctrl+O"))
        self.act_file_add.triggered.connect(self.attach_images_dialog)
        self.m_file.addAction(self.act_file_add)

        # Delete shortcut is scoped STRICTLY to self.list_pages via QShortcut below so typing Delete in Editor works!
        self.act_file_remove = QAction(t("menu_file_remove"), self)
        self.act_file_remove.triggered.connect(self.remove_selected_page)
        self.m_file.addAction(self.act_file_remove)

        self.act_file_clear = QAction(t("menu_file_clear"), self)
        self.act_file_clear.triggered.connect(self.clear_all_pages)
        self.m_file.addAction(self.act_file_clear)

        self.act_file_auto_sort = QAction(t("menu_file_auto_sort"), self)
        self.act_file_auto_sort.triggered.connect(self.auto_sort_pages_by_number)
        self.m_file.addAction(self.act_file_auto_sort)

        self.m_file.addSeparator()

        self.act_file_open_proj = QAction(t("menu_file_open_proj"), self)
        self.act_file_open_proj.setShortcut(QKeySequence("Ctrl+Shift+O"))
        self.act_file_open_proj.triggered.connect(self.open_notebook_project)
        self.m_file.addAction(self.act_file_open_proj)

        self.act_file_save_proj = QAction(t("menu_file_save_proj"), self)
        self.act_file_save_proj.setShortcut(QKeySequence("Ctrl+Alt+S"))
        self.act_file_save_proj.setToolTip(t("menu_file_save_proj_tooltip"))
        self.act_file_save_proj.setStatusTip(t("menu_file_save_proj_tooltip"))
        self.act_file_save_proj.triggered.connect(self.save_notebook_project)
        self.m_file.addAction(self.act_file_save_proj)

        self.m_file.addSeparator()

        self.act_file_exp_word = QAction(t("menu_file_export_word"), self)
        self.act_file_exp_word.setShortcut(QKeySequence("Ctrl+E"))
        self.act_file_exp_word.triggered.connect(self.export_to_docx_dialog)
        self.m_file.addAction(self.act_file_exp_word)

        self.act_file_exp_txt = QAction(t("menu_file_export_txt"), self)
        self.act_file_exp_txt.setShortcut(QKeySequence("Ctrl+S"))
        self.act_file_exp_txt.setToolTip(t("menu_file_export_txt_tooltip"))
        self.act_file_exp_txt.setStatusTip(t("menu_file_export_txt_tooltip"))
        self.act_file_exp_txt.triggered.connect(self.export_to_txt_dialog)
        self.m_file.addAction(self.act_file_exp_txt)

        self.act_file_exp_md = QAction(t("menu_file_export_md"), self)
        self.act_file_exp_md.triggered.connect(lambda: self.export_alternate_format("md"))
        self.m_file.addAction(self.act_file_exp_md)

        self.act_file_exp_html = QAction(t("menu_file_export_html"), self)
        self.act_file_exp_html.triggered.connect(lambda: self.export_alternate_format("html"))
        self.m_file.addAction(self.act_file_exp_html)

        self.act_file_exp_pdf = QAction(t("menu_file_export_pdf"), self)
        self.act_file_exp_pdf.triggered.connect(lambda: self.export_alternate_format("pdf"))
        self.m_file.addAction(self.act_file_exp_pdf)

        self.m_file.addSeparator()

        self.act_file_privacy = QAction(t("menu_file_privacy"), self)
        self.act_file_privacy.triggered.connect(self.privacy_wipe_session)
        self.m_file.addAction(self.act_file_privacy)

        self.act_file_exit = QAction(t("menu_file_exit"), self)
        self.act_file_exit.setShortcut(QKeySequence("Alt+F4"))
        self.act_file_exit.triggered.connect(self.close)
        self.m_file.addAction(self.act_file_exit)

        # Scan & OCR Menu
        self.m_scan = mb.addMenu(t("menu_scan"))
        self.act_scan_curr = QAction(t("menu_scan_current"), self)
        self.act_scan_curr.setShortcut(QKeySequence("F5"))
        self.act_scan_curr.triggered.connect(self.scan_current_page)
        self.m_scan.addAction(self.act_scan_curr)

        self.act_scan_all = QAction(t("menu_scan_all"), self)
        self.act_scan_all.setShortcut(QKeySequence("Shift+F5"))
        self.act_scan_all.triggered.connect(self.scan_all_pages)
        self.m_scan.addAction(self.act_scan_all)

        self.act_rescan_all = QAction(t("menu_rescan_all"), self)
        self.act_rescan_all.setShortcut(QKeySequence("Ctrl+Shift+F5"))
        self.act_rescan_all.triggered.connect(lambda: self.rescan_all_pages(confirm=True))
        self.m_scan.addAction(self.act_rescan_all)

        self.act_scan_region = QAction(t("menu_scan_region"), self)
        self.act_scan_region.setShortcut(QKeySequence("Ctrl+R"))
        self.act_scan_region.triggered.connect(self.start_region_selection)
        self.m_scan.addAction(self.act_scan_region)

        self.act_scan_split = QAction(t("menu_scan_split"), self)
        self.act_scan_split.triggered.connect(self.split_current_two_page_spread)
        self.m_scan.addAction(self.act_scan_split)

        self.m_scan.addSeparator()

        self.act_scan_high_acc = QAction(t("menu_scan_high_acc"), self)
        self.act_scan_high_acc.setCheckable(True)
        self.act_scan_high_acc.triggered.connect(self._toggle_high_accuracy)
        self.m_scan.addAction(self.act_scan_high_acc)

        self.act_scan_clean_bg = QAction(t("menu_scan_clean_bg"), self)
        self.act_scan_clean_bg.setCheckable(True)
        self.act_scan_clean_bg.triggered.connect(self._toggle_clean_shadows)
        self.m_scan.addAction(self.act_scan_clean_bg)

        self.act_scan_bleedthrough = QAction(t("menu_scan_bleedthrough"), self)
        self.act_scan_bleedthrough.setCheckable(True)
        self.act_scan_bleedthrough.triggered.connect(self._toggle_clean_bleedthrough)
        self.m_scan.addAction(self.act_scan_bleedthrough)

        self.act_scan_auto_crop = QAction(t("menu_scan_auto_crop"), self)
        self.act_scan_auto_crop.setCheckable(True)
        self.act_scan_auto_crop.setChecked(True)
        self.act_scan_auto_crop.triggered.connect(self._toggle_auto_crop_desk)
        self.m_scan.addAction(self.act_scan_auto_crop)

        self.act_scan_local_vlm = QAction(t("menu_scan_local_vlm"), self)
        self.act_scan_local_vlm.setCheckable(True)
        self.act_scan_local_vlm.triggered.connect(self._toggle_local_vlm)
        self.m_scan.addAction(self.act_scan_local_vlm)

        self.act_scan_digital_pdf = QAction(t("menu_scan_digital_pdf"), self)
        self.act_scan_digital_pdf.setCheckable(True)
        self.act_scan_digital_pdf.triggered.connect(self._toggle_prefer_digital_pdf)
        self.m_scan.addAction(self.act_scan_digital_pdf)

        self.m_ocr_preset = self.m_scan.addMenu(t("menu_scan_preset"))
        self.ocr_preset_group = QActionGroup(self)
        self.ocr_preset_group.setExclusive(True)
        self.ocr_preset_actions = {}
        from core.ocr_engine import HANDWRITING_PRESETS
        for preset_key in HANDWRITING_PRESETS.keys():
            act = QAction(t(f"preset_{preset_key}"), self)
            act.setCheckable(True)
            act.setChecked(self.ocr_engine.handwriting_preset == preset_key)
            act.triggered.connect(lambda checked, pk=preset_key: checked and self._set_handwriting_preset(pk))
            self.ocr_preset_group.addAction(act)
            self.m_ocr_preset.addAction(act)
            self.ocr_preset_actions[preset_key] = act

        self.m_ocr_lang = self.m_scan.addMenu(t("menu_ocr_lang"))
        self.ocr_lang_group = QActionGroup(self)
        self.ocr_lang_group.setExclusive(True)
        self.ocr_lang_actions = {}
        for mode_key, i18n_key in (
            ("he+en", "ocr_lang_he_en"),
            ("he", "ocr_lang_he"),
            ("en", "ocr_lang_en"),
        ):
            act = QAction(t(i18n_key), self)
            act.setCheckable(True)
            act.setChecked(self.ocr_engine.language_mode == mode_key)
            act.triggered.connect(lambda checked, mk=mode_key: checked and self._set_ocr_language(mk))
            self.ocr_lang_group.addAction(act)
            self.m_ocr_lang.addAction(act)
            self.ocr_lang_actions[mode_key] = act

        self.m_scan.addSeparator()

        self.act_scan_contrast = QAction(t("menu_scan_enhance"), self)
        self.act_scan_contrast.setShortcut(QKeySequence("Ctrl+I"))
        self.act_scan_contrast.triggered.connect(self.toggle_image_contrast)
        self.m_scan.addAction(self.act_scan_contrast)

        self.m_scan.addSeparator()

        self.act_find = QAction(t("menu_find"), self)
        self.act_find.setShortcut(QKeySequence("Ctrl+F"))
        self.act_find.triggered.connect(lambda: self.editor.open_find_bar(focus_replace=False))
        self.m_scan.addAction(self.act_find)

        self.act_replace = QAction(t("menu_replace"), self)
        self.act_replace.setShortcut(QKeySequence("Ctrl+H"))
        self.act_replace.triggered.connect(lambda: self.editor.open_find_bar(focus_replace=True))
        self.m_scan.addAction(self.act_replace)

        self.act_next_uncertain = QAction(t("menu_next_uncertain"), self)
        self.act_next_uncertain.setShortcut(QKeySequence("F8"))
        self.act_next_uncertain.triggered.connect(lambda: self.editor.jump_to_next_low_confidence_line())
        self.m_scan.addAction(self.act_next_uncertain)

        # Learning & Profiles Menu
        self.m_learn = mb.addMenu(t("menu_learning"))
        self.act_learn_save = QAction(t("menu_learning_save"), self)
        self.act_learn_save.setShortcut(QKeySequence("Ctrl+L"))
        self.act_learn_save.triggered.connect(self.learn_current_corrections)
        self.m_learn.addAction(self.act_learn_save)

        self.act_learn_studio = QAction(t("menu_learning_studio"), self)
        self.act_learn_studio.setShortcut(QKeySequence("Ctrl+M"))
        self.act_learn_studio.triggered.connect(self.open_dictionary_manager)
        self.m_learn.addAction(self.act_learn_studio)

        self.act_learn_new_prof = QAction(t("menu_learning_new_profile"), self)
        self.act_learn_new_prof.triggered.connect(self._quick_new_profile)
        self.m_learn.addAction(self.act_learn_new_prof)

        self.m_learn.addSeparator()

        self.act_learn_export_dataset = QAction(t("menu_learning_export_dataset"), self)
        self.act_learn_export_dataset.triggered.connect(self.export_active_learning_dataset)
        self.m_learn.addAction(self.act_learn_export_dataset)

        # View Menu
        self.m_view = mb.addMenu(t("menu_view"))
        self.act_view_cw = QAction(t("menu_view_rotate_cw"), self)
        self.act_view_cw.setShortcut(QKeySequence("Ctrl+]"))
        self.act_view_cw.triggered.connect(self.rotate_image_cw)
        self.m_view.addAction(self.act_view_cw)

        self.act_view_ccw = QAction(t("menu_view_rotate_ccw"), self)
        self.act_view_ccw.setShortcut(QKeySequence("Ctrl+["))
        self.act_view_ccw.triggered.connect(self.rotate_image_ccw)
        self.m_view.addAction(self.act_view_ccw)

        self.m_view.addSeparator()

        self.act_view_zi = QAction(t("menu_view_zoom_in"), self)
        self.act_view_zi.setShortcut(QKeySequence(QKeySequence.StandardKey.ZoomIn))
        self.act_view_zi.triggered.connect(lambda: self.viewer.zoom_in())
        self.m_view.addAction(self.act_view_zi)

        self.act_view_zo = QAction(t("menu_view_zoom_out"), self)
        self.act_view_zo.setShortcut(QKeySequence("Ctrl+-"))
        self.act_view_zo.triggered.connect(lambda: self.viewer.zoom_out())
        self.m_view.addAction(self.act_view_zo)

        self.act_view_fit = QAction(t("menu_view_fit"), self)
        self.act_view_fit.setShortcut(QKeySequence("Ctrl+0"))
        self.act_view_fit.triggered.connect(lambda: self.viewer.fit_to_window())
        self.m_view.addAction(self.act_view_fit)

        self.m_view.addSeparator()

        self.act_view_theme = QAction(t("menu_view_theme"), self)
        self.act_view_theme.setShortcut(QKeySequence("Ctrl+T"))
        self.act_view_theme.triggered.connect(self.toggle_theme)
        self.m_view.addAction(self.act_view_theme)

        self.act_view_stats = QAction(t("menu_view_stats"), self)
        self.act_view_stats.setCheckable(True)
        self.act_view_stats.setShortcut(QKeySequence("Ctrl+Shift+S"))
        self.act_view_stats.toggled.connect(self.toggle_stats_bar)
        self.m_view.addAction(self.act_view_stats)

        # Language Menu
        self.m_lang = mb.addMenu(t("menu_language"))
        self.act_lang_en = QAction(t("menu_lang_en"), self)
        self.act_lang_en.triggered.connect(lambda: self._set_lang("en"))
        self.m_lang.addAction(self.act_lang_en)

        self.act_lang_he = QAction(t("menu_lang_he"), self)
        self.act_lang_he.triggered.connect(lambda: self._set_lang("he"))
        self.m_lang.addAction(self.act_lang_he)

        # Help Menu (User Guide F1 & About live cleanly here!)
        self.m_help = mb.addMenu(t("menu_help"))
        self.act_help_guide = QAction(t("menu_help_guide"), self)
        self.act_help_guide.setShortcut(QKeySequence("F1"))
        self.act_help_guide.triggered.connect(self.open_help_dialog)
        self.m_help.addAction(self.act_help_guide)

        self.act_help_updates = QAction(t("menu_help_check_updates"), self)
        self.act_help_updates.setShortcut(QKeySequence("Ctrl+U"))
        self.act_help_updates.triggered.connect(self.open_update_dialog)
        self.m_help.addAction(self.act_help_updates)

        self.act_help_repair_start_menu = QAction(t("menu_help_repair_start_menu"), self)
        self.act_help_repair_start_menu.triggered.connect(self.repair_start_menu_shortcut)
        self.m_help.addAction(self.act_help_repair_start_menu)

        self.m_help.addSeparator()

        self.act_help_about = QAction(t("menu_help_about"), self)
        self.act_help_about.triggered.connect(self.open_about_dialog)
        self.m_help.addAction(self.act_help_about)

    def _set_lang(self, lang: str):
        I18nManager.instance().set_language(lang)
        self._retranslate_ui()

    def _create_top_toolbar(self, parent_layout):
        bar = QHBoxLayout()
        bar.setSpacing(6)

        # 1. Brand Logo & Title Hub
        self.brand_widget = QWidget()
        brand_box = QHBoxLayout(self.brand_widget)
        brand_box.setContentsMargins(0, 0, 4, 0)
        brand_box.setSpacing(6)

        logo_path = get_resource_path(os.path.join("assets", "ohr_haksav.png"))
        if os.path.exists(logo_path):
            self.lbl_logo = QLabel()
            pix = QIcon(logo_path).pixmap(26, 26)
            self.lbl_logo.setPixmap(pix)
            self.lbl_logo.setFixedSize(26, 26)
            brand_box.addWidget(self.lbl_logo)

        self.lbl_brand = QLabel(f"<b>{t('brand_name')}</b>")
        self.lbl_brand.setProperty("role", "accent")
        self.lbl_brand.setStyleSheet("font-size: 15px; font-weight: bold;")
        brand_box.addWidget(self.lbl_brand)

        self.brand_widget.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        bar.addWidget(self.brand_widget)

        self.sep_brand = QFrame()
        self.sep_brand.setFrameShape(QFrame.Shape.VLine)
        self.sep_brand.setProperty("role", "separator")
        bar.addWidget(self.sep_brand)

        # 2. Add Pages Button
        self.btn_attach = QPushButton(f"📁 {t('btn_add_pages_short')}")
        self.btn_attach.setObjectName("btn_primary")
        self.btn_attach.setToolTip(t("btn_attach_tooltip"))
        self.btn_attach.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.btn_attach.clicked.connect(self.attach_images_dialog)
        bar.addWidget(self.btn_attach)

        # 3. Stacked Scan Dropdown Button
        self.btn_scan = QToolButton()
        self.btn_scan.setText(f"⚡ {t('btn_scan_menu')}")
        self.btn_scan.setObjectName("btn_success")
        self.btn_scan.setToolTip(t("btn_scan_tooltip"))
        self.btn_scan.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.btn_scan.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.btn_scan.clicked.connect(self.scan_current_page)

        self.scan_menu = QMenu(self.btn_scan)
        self.act_scan_dropdown_curr = self.scan_menu.addAction(t("btn_scan_current_opt"))
        self.act_scan_dropdown_curr.triggered.connect(self.scan_current_page)
        self.act_scan_dropdown_all = self.scan_menu.addAction(t("btn_scan_all_opt"))
        self.act_scan_dropdown_all.triggered.connect(self.scan_all_pages)
        self.scan_menu.addSeparator()
        self.act_scan_dropdown_rescan = self.scan_menu.addAction(t("btn_rescan_all_opt"))
        self.act_scan_dropdown_rescan.triggered.connect(lambda: self.rescan_all_pages(confirm=True))
        self.btn_scan.setMenu(self.scan_menu)
        bar.addWidget(self.btn_scan)

        # 3b. Compact Quick OCR Language / Preset Selector Button (shares Scan & OCR menu actions)
        self.btn_ocr_mode = QToolButton()
        self.btn_ocr_mode.setToolTip(t("btn_ocr_mode_tooltip"))
        self.btn_ocr_mode.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.btn_ocr_mode.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.ocr_mode_menu = QMenu(self.btn_ocr_mode)
        if hasattr(self, "m_ocr_lang"):
            self.ocr_mode_menu.addMenu(self.m_ocr_lang)
        if hasattr(self, "m_ocr_preset"):
            self.ocr_mode_menu.addMenu(self.m_ocr_preset)
        self.btn_ocr_mode.setMenu(self.ocr_mode_menu)
        bar.addWidget(self.btn_ocr_mode)
        self._update_ocr_mode_button()

        # 4. Save & Learn Button (consistent 🎓 icon across normal & pending states)
        self.btn_learn = QPushButton(f"🎓 {t('btn_learn_short')}")
        self.btn_learn.setToolTip(t("btn_learn_tooltip"))
        self.btn_learn.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.btn_learn.clicked.connect(self.learn_current_corrections)
        bar.addWidget(self.btn_learn)

        # 5. Export Dropdown Button
        self.btn_export = QToolButton()
        self.btn_export.setText(f"📄 {t('btn_export_menu')}")
        self.btn_export.setToolTip(t("btn_export_tooltip"))
        self.btn_export.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.btn_export.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)

        self.export_menu = QMenu(self.btn_export)
        self.act_exp_dropdown_docx = self.export_menu.addAction(t("btn_export_word_opt"))
        self.act_exp_dropdown_docx.triggered.connect(self.export_to_docx_dialog)
        self.act_exp_dropdown_txt = self.export_menu.addAction(t("btn_export_txt_opt"))
        self.act_exp_dropdown_txt.triggered.connect(self.export_to_txt_dialog)
        self.act_exp_dropdown_md = self.export_menu.addAction(t("btn_export_md_opt"))
        self.act_exp_dropdown_md.triggered.connect(lambda: self.export_alternate_format("md"))
        self.act_exp_dropdown_html = self.export_menu.addAction(t("btn_export_html_opt"))
        self.act_exp_dropdown_html.triggered.connect(lambda: self.export_alternate_format("html"))
        self.act_exp_dropdown_pdf = self.export_menu.addAction(t("btn_export_pdf_opt"))
        self.act_exp_dropdown_pdf.triggered.connect(lambda: self.export_alternate_format("pdf"))
        self.btn_export.setMenu(self.export_menu)
        bar.addWidget(self.btn_export)

        bar.addStretch()

        # 6. Unified Profile Dropdown (shows stacked count e.g. 👤 Rebbe A (+1) ▾)
        self.btn_profile = QToolButton()
        self.btn_profile.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.btn_profile.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.profile_menu = QMenu(self.btn_profile)
        self.btn_profile.setMenu(self.profile_menu)
        bar.addWidget(self.btn_profile)

        # 7. Compact Memory Studio Button
        self.btn_dict = QPushButton(f"🧠 {t('btn_memory_short')}")
        self.btn_dict.setToolTip(t("btn_memory_tooltip"))
        self.btn_dict.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.btn_dict.clicked.connect(self.open_dictionary_manager)
        bar.addWidget(self.btn_dict)

        # 8. Theme Toggle Button
        self.btn_theme = QPushButton("🌙")
        self.btn_theme.setToolTip(t("btn_theme_tooltip"))
        self.btn_theme.setFixedSize(30, 28)
        self.btn_theme.setStyleSheet("padding: 0px; font-size: 13px;")
        self.btn_theme.clicked.connect(self.toggle_theme)
        bar.addWidget(self.btn_theme)

        # 9. Language Pill Button
        self.btn_lang = QPushButton(t("btn_lang"))
        self.btn_lang.setToolTip(t("btn_lang_tooltip"))
        self.btn_lang.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.btn_lang.clicked.connect(self.toggle_language)
        bar.addWidget(self.btn_lang)

        parent_layout.addLayout(bar)

    def _create_sidebar(self) -> QWidget:
        frame = QFrame()
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        hdr = QHBoxLayout()
        self.lbl_pages = QLabel(t("sidebar_title"))
        self.lbl_pages.setProperty("role", "accent")
        self.lbl_pages.setStyleSheet("font-weight: bold; font-size: 12px;")
        hdr.addWidget(self.lbl_pages)
        hdr.addStretch()

        self.btn_add_page = QPushButton(t("btn_add_short"))
        self.btn_add_page.setStyleSheet("padding: 2px 6px; font-size: 11px; font-weight: bold;")
        self.btn_add_page.setToolTip(t("sidebar_add_tooltip"))
        self.btn_add_page.clicked.connect(self.attach_images_dialog)
        hdr.addWidget(self.btn_add_page)

        self.btn_move_up = QPushButton("▲")
        self.btn_move_up.setStyleSheet("padding: 2px 5px; font-size: 10px;")
        self.btn_move_up.setToolTip(t("btn_move_up_tooltip"))
        self.btn_move_up.clicked.connect(self.move_page_up)
        hdr.addWidget(self.btn_move_up)

        self.btn_move_down = QPushButton("▼")
        self.btn_move_down.setStyleSheet("padding: 2px 5px; font-size: 10px;")
        self.btn_move_down.setToolTip(t("btn_move_down_tooltip"))
        self.btn_move_down.clicked.connect(self.move_page_down)
        hdr.addWidget(self.btn_move_down)

        self.btn_remove_page = QPushButton(t("btn_del_short"))
        self.btn_remove_page.setStyleSheet("padding: 2px 6px; font-size: 11px;")
        self.btn_remove_page.setToolTip(t("sidebar_remove_tooltip"))
        self.btn_remove_page.clicked.connect(self.remove_selected_page)
        hdr.addWidget(self.btn_remove_page)
        layout.addLayout(hdr)

        self.list_pages = QListWidget()
        self.list_pages.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        self.list_pages.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.list_pages.model().rowsMoved.connect(self._on_pages_reordered)
        self.list_pages.currentRowChanged.connect(self.on_page_selected)
        layout.addWidget(self.list_pages)

        # Scope Delete key STRICTLY to the page list so Delete in the text editor never removes a page!
        self._del_page_shortcut = QShortcut(QKeySequence("Delete"), self.list_pages)
        self._del_page_shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
        self._del_page_shortcut.activated.connect(self.remove_selected_page)

        return frame

    def _create_viewer_panel(self) -> QWidget:
        frame = QFrame()
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        # Clean 2-row viewer header so labels and buttons never clip even at 960px width
        v_bar = QHBoxLayout()
        v_bar.setSpacing(4)

        self.lbl_viewer = QLabel(t("viewer_title"))
        self.lbl_viewer.setProperty("role", "muted")
        self.lbl_viewer.setStyleSheet("font-weight: bold; font-size: 12px;")
        v_bar.addWidget(self.lbl_viewer)
        v_bar.addStretch()

        self.btn_fit = QPushButton(t("btn_fit"))
        self.btn_fit.setStyleSheet("padding: 3px 7px; font-size: 11.5px;")
        self.btn_fit.setToolTip(t("btn_fit_tooltip"))
        self.btn_fit.clicked.connect(lambda: self.viewer.fit_to_window())
        v_bar.addWidget(self.btn_fit)

        self.btn_fit_width = QPushButton(t("btn_fit_width"))
        self.btn_fit_width.setStyleSheet("padding: 3px 7px; font-size: 11.5px;")
        self.btn_fit_width.setToolTip(t("btn_fit_width_tooltip"))
        self.btn_fit_width.clicked.connect(lambda: self.viewer.fit_to_width())
        v_bar.addWidget(self.btn_fit_width)

        self.btn_zoom_out = QPushButton("−")
        self.btn_zoom_out.setStyleSheet("padding: 2px 7px; font-size: 13px; font-weight: bold;")
        self.btn_zoom_out.setToolTip(t("btn_zoom_out_tooltip"))
        self.btn_zoom_out.clicked.connect(lambda: self.viewer.zoom_out())
        v_bar.addWidget(self.btn_zoom_out)

        self.lbl_zoom = QLabel("100%")
        self.lbl_zoom.setProperty("role", "muted")
        self.lbl_zoom.setStyleSheet("font-size: 11px; font-weight: 600; min-width: 36px;")
        self.lbl_zoom.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v_bar.addWidget(self.lbl_zoom)

        self.btn_zoom_in = QPushButton("+")
        self.btn_zoom_in.setStyleSheet("padding: 2px 7px; font-size: 13px; font-weight: bold;")
        self.btn_zoom_in.setToolTip(t("btn_zoom_in_tooltip"))
        self.btn_zoom_in.clicked.connect(lambda: self.viewer.zoom_in())
        v_bar.addWidget(self.btn_zoom_in)

        layout.addLayout(v_bar)

        v_tools = QHBoxLayout()
        v_tools.setSpacing(4)

        self.btn_cw = QPushButton("↻ 90°")
        self.btn_cw.setStyleSheet("padding: 3px 7px; font-size: 11.5px;")
        self.btn_cw.setToolTip(t("btn_cw_tooltip"))
        self.btn_cw.clicked.connect(self.rotate_image_cw)
        v_tools.addWidget(self.btn_cw)

        self.btn_ccw = QPushButton("↺ 90°")
        self.btn_ccw.setStyleSheet("padding: 3px 7px; font-size: 11.5px;")
        self.btn_ccw.setToolTip(t("btn_ccw_tooltip"))
        self.btn_ccw.clicked.connect(self.rotate_image_ccw)
        v_tools.addWidget(self.btn_ccw)

        self.btn_scan_region = QPushButton(t("btn_region"))
        self.btn_scan_region.setCheckable(True)
        self.btn_scan_region.setStyleSheet("padding: 3px 8px; font-size: 11.5px;")
        self.btn_scan_region.setToolTip(t("btn_region_tooltip"))
        self.btn_scan_region.clicked.connect(self._toggle_region_selection)
        v_tools.addWidget(self.btn_scan_region)

        self.btn_split_spread = QPushButton(t("btn_split"))
        self.btn_split_spread.setStyleSheet("padding: 3px 8px; font-size: 11.5px;")
        self.btn_split_spread.setToolTip(t("btn_split_tooltip"))
        self.btn_split_spread.clicked.connect(self.split_current_two_page_spread)
        v_tools.addWidget(self.btn_split_spread)

        self.btn_contrast = QPushButton(t("btn_contrast"))
        self.btn_contrast.setCheckable(True)
        self.btn_contrast.setStyleSheet("padding: 3px 8px; font-size: 11.5px;")
        self.btn_contrast.setToolTip(t("btn_contrast_tooltip"))
        self.btn_contrast.clicked.connect(self.toggle_image_contrast)
        v_tools.addWidget(self.btn_contrast)

        self.btn_view_cleaned = QPushButton(t("btn_view_cleaned"))
        self.btn_view_cleaned.setCheckable(True)
        self.btn_view_cleaned.setStyleSheet("padding: 3px 7px; font-size: 11.5px;")
        self.btn_view_cleaned.setToolTip(t("btn_view_cleaned_tooltip"))
        self.btn_view_cleaned.clicked.connect(self._toggle_view_cleaned)
        v_tools.addWidget(self.btn_view_cleaned)

        self.btn_remove_line = QPushButton(t("btn_remove_line"))
        self.btn_remove_line.setStyleSheet("padding: 3px 7px; font-size: 11.5px;")
        self.btn_remove_line.setToolTip(t("btn_remove_line_tooltip"))
        self.btn_remove_line.clicked.connect(self._remove_selected_line)
        v_tools.addWidget(self.btn_remove_line)

        self.btn_undo_remove_line = QPushButton(t("btn_undo_remove_line"))
        self.btn_undo_remove_line.setStyleSheet("padding: 3px 7px; font-size: 11.5px;")
        self.btn_undo_remove_line.setToolTip(t("btn_undo_remove_line_tooltip"))
        self.btn_undo_remove_line.setEnabled(False)
        self.btn_undo_remove_line.clicked.connect(self._undo_last_removed_line)
        v_tools.addWidget(self.btn_undo_remove_line)

        v_tools.addStretch()
        layout.addLayout(v_tools)

        self.viewer = DocumentViewer()
        layout.addWidget(self.viewer)

        return frame

    def _create_editor_panel(self) -> QWidget:
        frame = QFrame()
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        hdr = QHBoxLayout()
        self.lbl_editor = QLabel(t("editor_title"))
        self.lbl_editor.setProperty("role", "accent")
        self.lbl_editor.setStyleSheet("font-weight: bold; font-size: 12px;")
        hdr.addWidget(self.lbl_editor)
        hdr.addStretch()

        # Clickable Applied Rules Pill Button (replaces static lbl_learned_badge)
        self.btn_applied_rules = QPushButton("")
        self.btn_applied_rules.setProperty("role", "pill_success")
        self.btn_applied_rules.setToolTip(t("btn_applied_rules_tooltip"))
        self.btn_applied_rules.setVisible(False)
        self.btn_applied_rules.clicked.connect(self._open_applied_rules_popover)
        self.lbl_learned_badge = self.btn_applied_rules  # backward-compatible alias
        hdr.addWidget(self.btn_applied_rules)

        layout.addLayout(hdr)

        self.editor = HebrewTextEditor()
        self.editor.text_changed.connect(self.on_text_edited)
        layout.addWidget(self.editor)

        return frame

    def _create_status_bar(self, parent_layout):
        bar = QHBoxLayout()
        bar.setSpacing(8)

        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        self.progress_bar.setFixedWidth(240)
        bar.addWidget(self.progress_bar)

        self.btn_cancel_scan = QPushButton(t("btn_cancel_scan"))
        self.btn_cancel_scan.setProperty("role", "danger")
        self.btn_cancel_scan.setStyleSheet("padding: 2px 10px; font-size: 11.5px;")
        self.btn_cancel_scan.setVisible(False)
        self.btn_cancel_scan.clicked.connect(self.cancel_active_scan)
        bar.addWidget(self.btn_cancel_scan)

        self.lbl_status = QLabel(t("status_ready"))
        self.lbl_status.setProperty("role", "muted")
        self.lbl_status.setStyleSheet("font-size: 12px;")
        bar.addWidget(self.lbl_status)

        bar.addStretch()

        self.lbl_learned_counter = QLabel("")
        self.lbl_learned_counter.setProperty("role", "accent")
        self.lbl_learned_counter.setStyleSheet("font-weight: bold; font-size: 11.5px;")
        bar.addWidget(self.lbl_learned_counter)
        self.update_learned_count_badge()

        parent_layout.addLayout(bar)

    # =========================================================================
    # Localization & Theme
    # =========================================================================

    def toggle_language(self):
        I18nManager.instance().toggle_language()
        self._retranslate_ui()

    def _retranslate_ui(self):
        is_hebrew = (I18nManager.instance().current_lang == "he")
        self.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft if is_hebrew else Qt.LayoutDirection.LeftToRight
        )

        self.setWindowTitle(t("app_title"))
        self.lbl_brand.setText(f"<b>{t('brand_name')}</b>")

        # File menu
        self.m_file.setTitle(t("menu_file"))
        self.act_file_add.setText(t("menu_file_add"))
        self.act_file_remove.setText(t("menu_file_remove"))
        self.act_file_clear.setText(t("menu_file_clear"))
        self.act_file_auto_sort.setText(t("menu_file_auto_sort"))
        self.act_file_open_proj.setText(t("menu_file_open_proj"))
        self.act_file_save_proj.setText(t("menu_file_save_proj"))
        self.act_file_save_proj.setToolTip(t("menu_file_save_proj_tooltip"))
        self.act_file_save_proj.setStatusTip(t("menu_file_save_proj_tooltip"))
        self.act_file_exp_word.setText(t("menu_file_export_word"))
        self.act_file_exp_txt.setText(t("menu_file_export_txt"))
        self.act_file_exp_txt.setToolTip(t("menu_file_export_txt_tooltip"))
        self.act_file_exp_txt.setStatusTip(t("menu_file_export_txt_tooltip"))
        self.act_file_exp_md.setText(t("menu_file_export_md"))
        self.act_file_exp_html.setText(t("menu_file_export_html"))
        self.act_file_exp_pdf.setText(t("menu_file_export_pdf"))
        self.act_file_privacy.setText(t("menu_file_privacy"))
        self.act_file_exit.setText(t("menu_file_exit"))

        # Scan menu
        self.m_scan.setTitle(t("menu_scan"))
        self.act_scan_curr.setText(t("menu_scan_current"))
        self.act_scan_all.setText(t("menu_scan_all"))
        self.act_rescan_all.setText(t("menu_rescan_all"))
        self.act_scan_region.setText(t("menu_scan_region"))
        self.act_scan_split.setText(t("menu_scan_split"))
        self.act_scan_high_acc.setText(t("menu_scan_high_acc"))
        self.act_scan_clean_bg.setText(t("menu_scan_clean_bg"))
        self.act_scan_bleedthrough.setText(t("menu_scan_bleedthrough"))
        self.act_scan_auto_crop.setText(t("menu_scan_auto_crop"))
        self.act_scan_local_vlm.setText(t("menu_scan_local_vlm"))
        self.act_scan_digital_pdf.setText(t("menu_scan_digital_pdf"))
        self.m_ocr_preset.setTitle(t("menu_scan_preset"))
        for pk, act in self.ocr_preset_actions.items():
            act.setText(t(f"preset_{pk}"))
        self.m_ocr_lang.setTitle(t("menu_ocr_lang"))
        for mk, key in (("he", "ocr_lang_he"), ("he+en", "ocr_lang_he_en"), ("en", "ocr_lang_en")):
            if mk in self.ocr_lang_actions:
                self.ocr_lang_actions[mk].setText(t(key))
        self.act_scan_contrast.setText(t("menu_scan_enhance"))
        self.act_find.setText(t("menu_find"))
        self.act_replace.setText(t("menu_replace"))
        self.act_next_uncertain.setText(t("menu_next_uncertain"))

        # Learning / View / Language / Help menus
        self.m_learn.setTitle(t("menu_learning"))
        self.act_learn_save.setText(t("menu_learning_save"))
        self.act_learn_studio.setText(t("menu_learning_studio"))
        self.act_learn_new_prof.setText(t("menu_learning_new_profile"))
        self.act_learn_export_dataset.setText(t("menu_learning_export_dataset"))

        self.m_view.setTitle(t("menu_view"))
        self.act_view_cw.setText(t("menu_view_rotate_cw"))
        self.act_view_ccw.setText(t("menu_view_rotate_ccw"))
        self.act_view_zi.setText(t("menu_view_zoom_in"))
        self.act_view_zo.setText(t("menu_view_zoom_out"))
        self.act_view_fit.setText(t("menu_view_fit"))
        self.act_view_theme.setText(t("menu_view_theme"))
        self.act_view_stats.setText(t("menu_view_stats"))

        self.m_lang.setTitle(t("menu_language"))
        self.act_lang_en.setText(t("menu_lang_en"))
        self.act_lang_he.setText(t("menu_lang_he"))

        self.m_help.setTitle(t("menu_help"))
        self.act_help_guide.setText(t("menu_help_guide"))
        if getattr(self, "_remote_update_data", None) and self._remote_update_data.get("version"):
            v = self._remote_update_data.get("version")
            self.act_help_updates.setText(
                f"{t('menu_help_check_updates')} (v{v} {t('status_update_available')})"
            )
        else:
            self.act_help_updates.setText(t("menu_help_check_updates"))
        self.act_help_repair_start_menu.setText(t("menu_help_repair_start_menu"))
        self.act_help_about.setText(t("menu_help_about"))

        if hasattr(self, "update_banner") and self.update_banner.isVisible() and getattr(self, "_remote_update_data", None):
            self.update_banner.show_update(
                self._remote_update_data.get("version", ""),
                self._remote_update_data,
                lang=get_current_language(),
            )

        # Action Toolbar (fully localized tooltips!)
        self.btn_attach.setText(f"📁 {t('btn_add_pages_short')}")
        self.btn_attach.setToolTip(t("btn_attach_tooltip"))

        self.btn_scan.setText(f"⚡ {t('btn_scan_menu')}")
        self.btn_scan.setToolTip(t("btn_scan_tooltip"))
        self.act_scan_dropdown_curr.setText(t("btn_scan_current_opt"))
        self.act_scan_dropdown_all.setText(t("btn_scan_all_opt"))
        self.act_scan_dropdown_rescan.setText(t("btn_rescan_all_opt"))
        if hasattr(self, "btn_ocr_mode"):
            self.btn_ocr_mode.setToolTip(t("btn_ocr_mode_tooltip"))
            self._update_ocr_mode_button()

        self.btn_export.setText(f"📄 {t('btn_export_menu')}")
        self.btn_export.setToolTip(t("btn_export_tooltip"))
        self.act_exp_dropdown_docx.setText(t("btn_export_word_opt"))
        self.act_exp_dropdown_txt.setText(t("btn_export_txt_opt"))
        self.act_exp_dropdown_md.setText(t("btn_export_md_opt"))
        self.act_exp_dropdown_html.setText(t("btn_export_html_opt"))
        self.act_exp_dropdown_pdf.setText(t("btn_export_pdf_opt"))

        self.btn_dict.setText(f"🧠 {t('btn_memory_short')}")
        self.btn_dict.setToolTip(t("btn_memory_tooltip"))

        self.btn_theme.setToolTip(
            t("btn_theme_to_light") if self.is_dark_theme else t("btn_theme_to_dark")
        )
        self.btn_lang.setText(t("btn_lang"))
        self.btn_lang.setToolTip(t("btn_lang_tooltip"))

        self._refresh_profiles_ui()
        self._update_learn_button_status(immediate=True)

        # Sidebar
        self.lbl_pages.setText(t("sidebar_title"))
        self.btn_add_page.setText(t("btn_add_short"))
        self.btn_add_page.setToolTip(t("sidebar_add_tooltip"))
        self.btn_move_up.setToolTip(t("btn_move_up_tooltip"))
        self.btn_move_down.setToolTip(t("btn_move_down_tooltip"))
        self.btn_remove_page.setText(t("btn_del_short"))
        self.btn_remove_page.setToolTip(t("sidebar_remove_tooltip"))

        # Viewer
        self.lbl_viewer.setText(t("viewer_title"))
        self.btn_cw.setToolTip(t("btn_cw_tooltip"))
        self.btn_ccw.setToolTip(t("btn_ccw_tooltip"))
        self.btn_scan_region.setText(t("btn_region"))
        self.btn_scan_region.setToolTip(t("btn_region_tooltip"))
        self.btn_split_spread.setText(t("btn_split"))
        self.btn_split_spread.setToolTip(t("btn_split_tooltip"))
        self.btn_contrast.setText(t("btn_contrast"))
        self.btn_contrast.setToolTip(t("btn_contrast_tooltip"))
        self.btn_view_cleaned.setText(t("btn_view_cleaned"))
        self.btn_view_cleaned.setToolTip(t("btn_view_cleaned_tooltip"))
        self.btn_remove_line.setText(t("btn_remove_line"))
        self.btn_remove_line.setToolTip(t("btn_remove_line_tooltip"))
        self.btn_undo_remove_line.setText(t("btn_undo_remove_line"))
        self.btn_undo_remove_line.setToolTip(t("btn_undo_remove_line_tooltip"))
        self.btn_fit.setText(t("btn_fit"))
        self.btn_fit.setToolTip(t("btn_fit_tooltip"))
        self.btn_fit_width.setText(t("btn_fit_width"))
        self.btn_fit_width.setToolTip(t("btn_fit_width_tooltip"))
        self.btn_zoom_in.setToolTip(t("btn_zoom_in_tooltip"))
        self.btn_zoom_out.setToolTip(t("btn_zoom_out_tooltip"))
        self.viewer.retranslate_ui()

        # Editor & Status
        self.lbl_editor.setText(t("editor_title"))
        self.btn_applied_rules.setToolTip(t("btn_applied_rules_tooltip"))
        self.btn_cancel_scan.setText(t("btn_cancel_scan"))
        self.editor.retranslate_ui()
        self._update_applied_rules_badge()
        self._update_page_list_items()
        self.update_learned_count_badge()

    # =========================================================================
    # Drag & Drop + Page Attachment / Management
    # =========================================================================

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        valid_exts = (".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".tiff", ".bmp", ".pdf")
        paths = []
        for url in event.mimeData().urls():
            p = url.toLocalFile()
            if os.path.isfile(p) and p.lower().endswith(valid_exts):
                paths.append(p)
            elif os.path.isdir(p):
                for root, _, fnames in os.walk(p):
                    for fn in sorted(fnames):
                        if fn.lower().endswith(valid_exts):
                            paths.append(os.path.join(root, fn))
        if paths:
            self.add_images(paths)
            event.acceptProposedAction()

    def attach_images_dialog(self):
        files, _ = QFileDialog.getOpenFileNames(
            self,
            t("sidebar_add_tooltip"),
            "",
            "Torah Notebook Documents (*.pdf *.png *.jpg *.jpeg *.heic *.heif *.bmp *.tiff *.webp);;PDF Documents (*.pdf);;Images (*.png *.jpg *.jpeg *.heic *.heif *.webp);;All Files (*)",
        )
        if files:
            self.add_images(files)

    def _prune_retired_workers(self):
        self._retired_workers = [w for w in self._retired_workers if w is not None and w.isRunning()]

    def _is_importing_pages(self) -> bool:
        return self._import_worker is not None and self._import_worker.isRunning()

    def _set_import_ui_busy(self, busy: bool):
        for attr in ("btn_attach", "btn_add_page"):
            btn = getattr(self, attr, None)
            if btn is not None:
                btn.setEnabled(not busy)
        if not self._is_any_scan_running():
            self.progress_bar.setVisible(busy)
            if busy:
                self.progress_bar.setRange(0, 0)
            else:
                self.progress_bar.setRange(0, 100)
                self.progress_bar.setValue(0)

    def _append_imported_page(self, payload: dict):
        path = payload["path"]
        fname = payload["filename"]
        init_rot = int(payload.get("rotation", 0))
        thumb_qimg = payload.get("thumbnail")
        was_empty = len(self.pages) == 0

        self.pages.append({
            "path": path,
            "filename": fname,
            "rotation": init_rot,
            "raw_text": "",
            "post_ocr_text": "",
            "edited_text": "",
            "last_learned_text": "",
            "applied_rules": [],
            "status": t("page_status_ready"),
            "lines_boxes": [],
            "pdf_source_path": str(payload.get("pdf_source_path") or ""),
            "pdf_page_index": int(payload.get("pdf_page_index", -1)),
            "pdf_render_scale": float(payload.get("pdf_render_scale", 1.0)),
        })

        item = QListWidgetItem()
        item.setText(f"{fname}\n⚪ {t('page_status_ready')}")
        try:
            if isinstance(thumb_qimg, QImage) and not thumb_qimg.isNull():
                item.setIcon(QIcon(QPixmap.fromImage(thumb_qimg)))
        except Exception:
            pass
        self.list_pages.addItem(item)

        if was_empty and len(self.pages) > 0:
            self.list_pages.setCurrentRow(0)

    def _on_import_progress(self, cur: int, tot: int, msg: str):
        if not self._is_any_scan_running():
            self.progress_bar.setVisible(True)
            self.progress_bar.setRange(0, max(1, tot))
            self.progress_bar.setValue(max(0, min(cur, tot)))
        self.lbl_status.setText(msg)

    def _on_import_warning(self, title: str, msg: str):
        QMessageBox.warning(self, title, msg)

    def _on_import_completed(self, added: int, spread_detected: bool):
        worker = self._import_worker
        self._import_worker = None
        if worker is not None and worker.isRunning():
            self._retired_workers.append(worker)
        self._prune_retired_workers()
        self._set_import_ui_busy(False)
        self._update_page_list_items()
        if added > 0:
            self.save_session_state(immediate=True)
        if spread_detected:
            self.lbl_status.setText(t("spread_detected_hint"))
        elif self.pages:
            self.lbl_status.setText(f"{len(self.pages)} pages attached. Ready to scan.")
        else:
            self.lbl_status.setText(t("status_ready"))

    def add_images(self, file_paths: List[str]):
        if not file_paths:
            return
        if self._is_importing_pages():
            self.lbl_status.setText("Still importing pages — please wait a moment before adding more.")
            return

        # Deduplicate identical paths within the incoming batch
        seen: set[str] = set()
        unique_paths: List[str] = []
        for p in file_paths:
            if not p:
                continue
            key = os.path.normcase(os.path.abspath(p))
            if key in seen:
                continue
            seen.add(key)
            unique_paths.append(p)
        if not unique_paths:
            return

        from core.page_sorter import normalize_reverse_camera_batch
        unique_paths = normalize_reverse_camera_batch(unique_paths)

        log.info(f"Adding {len(unique_paths)} item(s) to notebook session...")
        self._prune_retired_workers()
        self._set_import_ui_busy(True)
        self.lbl_status.setText(f"Importing {len(unique_paths)} item(s)...")

        worker = PageImportWorker(self.ocr_engine, unique_paths)
        worker.progress.connect(self._on_import_progress)
        worker.page_ready.connect(self._append_imported_page)
        worker.warning.connect(self._on_import_warning)
        worker.import_completed.connect(self._on_import_completed)
        self._import_worker = worker
        worker.start()

    def remove_selected_page(self):
        if self._is_any_scan_running() or self._is_importing_pages():
            self.lbl_status.setText("Cannot remove pages while a scan or import is running — please wait or cancel it first.")
            return
        row = self.list_pages.currentRow()
        if row < 0 or row >= len(self.pages):
            return

        pdata = self.pages[row]
        has_content = bool(
            (pdata.get("raw_text") or "").strip()
            or (pdata.get("edited_text") or "").strip()
            or (row == self.current_page_idx and self.editor.get_text().strip())
        )
        if has_content:
            reply = QMessageBox.question(
                self,
                t("confirm_remove_page_title"),
                t("confirm_remove_page_msg", name=pdata.get("filename", f"Page {row + 1}")),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

        # CRITICAL data-corruption fix: clear current_page_idx & block signals BEFORE deleting!
        self.current_page_idx = -1
        self.list_pages.blockSignals(True)
        try:
            del self.pages[row]
            self.list_pages.takeItem(row)
        finally:
            self.list_pages.blockSignals(False)

        if not self.pages:
            self.editor.set_text("", "")
            self.viewer.clear_image()
            self.btn_contrast.setChecked(False)
            self.btn_view_cleaned.setChecked(False)
            if hasattr(self, "btn_scan_region"):
                self.btn_scan_region.setEnabled(True)
            self.btn_undo_remove_line.setEnabled(False)
            self._update_applied_rules_badge()
            self.lbl_status.setText(t("status_ready"))
        else:
            new_row = min(row, len(self.pages) - 1)
            self.list_pages.setCurrentRow(new_row)
            self.on_page_selected(new_row)

        self._update_learn_button_status(immediate=True)
        self._update_page_list_items()
        self.save_session_state(immediate=True)

    def clear_all_pages(self):
        if self._is_any_scan_running() or self._is_importing_pages():
            self.lbl_status.setText("Cannot clear pages while a scan or import is running — please wait or cancel it first.")
            return
        if not self.pages:
            return
        res = QMessageBox.question(
            self,
            t("menu_file_clear"),
            "Are you sure you want to remove all attached pages from this session?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if res == QMessageBox.StandardButton.Yes:
            self.current_page_idx = -1
            self.pages.clear()
            self.list_pages.blockSignals(True)
            self.list_pages.clear()
            self.list_pages.blockSignals(False)
            self.viewer.clear_image()
            self.btn_contrast.setChecked(False)
            self.btn_view_cleaned.setChecked(False)
            if hasattr(self, "btn_scan_region"):
                self.btn_scan_region.setEnabled(True)
            self.btn_undo_remove_line.setEnabled(False)
            self.editor.set_text("", "")
            self._update_applied_rules_badge()
            self.lbl_status.setText(t("status_ready"))
            self.clear_saved_session()
            self.purge_pdf_cache()
            self._update_learn_button_status(immediate=True)

    @staticmethod
    def _page_baseline_text(pdata: dict) -> str:
        """Returns the post-OCR / last-learned baseline text for diffing (never pre-correction raw_text when post-OCR exists)."""
        if pdata.get("last_learned_text"):
            return pdata["last_learned_text"]
        if pdata.get("post_ocr_text"):
            return pdata["post_ocr_text"]
        return pdata.get("raw_text", "")

    @staticmethod
    def _line_confs_and_langs(boxes: list) -> Tuple[List[float], List[str]]:
        confs: List[float] = []
        langs: List[str] = []
        for ln in (boxes or ()):
            if isinstance(ln, dict):
                confs.append(float(ln.get("confidence", 1.0)))
                langs.append(str(ln.get("language", "he") or "he"))
        return confs, langs

    def _sync_editor_direction_for_page(self, pdata: Optional[dict] = None):
        if not hasattr(self, "editor"):
            return
        mode = getattr(self.ocr_engine, "language_mode", "he+en")
        if mode == "en":
            self.editor.set_text_direction(ltr=True, hide_hebrew_abbr=True)
            return
        if mode == "he":
            self.editor.set_text_direction(ltr=False, hide_hebrew_abbr=False)
            return
        boxes = (pdata or {}).get("lines_boxes") or []
        detected = {ln.get("language", "he") for ln in boxes if isinstance(ln, dict)}
        txt = (pdata or {}).get("edited_text") or (pdata or {}).get("post_ocr_text") or ""
        heb_n = len(_HEB_TEXT_RE.findall(txt))
        lat_n = len(_LAT_TEXT_RE.findall(txt))
        if detected and "en" in detected and not ("he" in detected or "mixed" in detected):
            self.editor.set_text_direction(ltr=True, hide_hebrew_abbr=False)
        elif lat_n > 0 and (heb_n == 0 or lat_n > heb_n * 1.25):
            # English-primary mixed notes edit LTR while keeping Torah abbreviation chips accessible
            self.editor.set_text_direction(ltr=True, hide_hebrew_abbr=False)
        elif lat_n > heb_n > 0:
            # Tie-band (heb_n < lat_n <= heb_n * 1.25): break tie using line-leading script/list markers
            ltr_lead = 0
            rtl_lead = 0
            for ln in txt.splitlines():
                s = ln.strip()
                if not s:
                    continue
                if re.match(r"^(?:\d{1,3}[)\].:]|[A-Za-z]|#)", s):
                    ltr_lead += 1
                elif _HEB_TEXT_RE.match(s):
                    rtl_lead += 1
            self.editor.set_text_direction(ltr=(ltr_lead >= rtl_lead and ltr_lead > 0), hide_hebrew_abbr=False)
        else:
            self.editor.set_text_direction(ltr=False, hide_hebrew_abbr=False)

    @staticmethod
    def _rotate_boxes_for_page(boxes: list, old_w: int, old_h: int, cw_deg: int):
        deg = cw_deg % 360
        if deg == 0 or not boxes or old_w <= 0 or old_h <= 0:
            return
        for ln in boxes:
            if not isinstance(ln, dict):
                continue
            b = ln.get("box") if isinstance(ln.get("box"), dict) else (ln if "x" in ln and "y" in ln else None)
            if not isinstance(b, dict):
                continue
            x = int(b.get("x", 0))
            y = int(b.get("y", 0))
            w = int(b.get("w", 0))
            h = int(b.get("h", 0))
            if deg == 90:
                b["x"], b["y"], b["w"], b["h"] = max(0, old_h - (y + h)), x, h, w
            elif deg == 180:
                b["x"], b["y"], b["w"], b["h"] = max(0, old_w - (x + w)), max(0, old_h - (y + h)), w, h
            elif deg == 270:
                b["x"], b["y"], b["w"], b["h"] = y, max(0, old_w - (x + w)), h, w

    def _get_displayed_image_size(self, pdata: dict) -> Tuple[int, int]:
        if self.viewer.current_pil_img is not None and 0 <= self.current_page_idx < len(self.pages) and self.pages[self.current_page_idx] is pdata:
            w, h = self.viewer.current_pil_img.size
            return (h, w) if (pdata.get("rotation", 0) % 180 != 0) else (w, h)
        with open_image_safe(pdata["path"]) as im:
            im_t = ImageOps.exif_transpose(im)
            w, h = im_t.size
        return (h, w) if (pdata.get("rotation", 0) % 180 != 0) else (w, h)

    def _on_preview_loaded(self, req_id: int, page_row: int, pil_img: object, rotation: int):
        if req_id != self._preview_request_id or page_row != self.current_page_idx:
            return
        self._prune_retired_workers()
        if pil_img is None:
            return
        self.viewer.load_image(pil_img, rotation=rotation)
        self.btn_contrast.setChecked(False)
        self.btn_view_cleaned.setChecked(False)
        if hasattr(self, "btn_scan_region"):
            self.btn_scan_region.setEnabled(True)
        if 0 <= page_row < len(self.pages):
            self.viewer.set_bounding_boxes(self.pages[page_row].get("lines_boxes", []))

    def _on_preview_error(self, req_id: int, err_msg: str):
        if req_id != self._preview_request_id:
            return
        self._prune_retired_workers()
        self.btn_view_cleaned.setChecked(False)
        if hasattr(self, "btn_scan_region"):
            self.btn_scan_region.setEnabled(True)
        self.lbl_status.setText(f"Error loading image: {err_msg}")

    def on_page_selected(self, row: int):
        if row < 0 or row >= len(self.pages):
            self._update_applied_rules_badge()
            return

        # Save previous edits safely before switching
        if 0 <= self.current_page_idx < len(self.pages) and self.current_page_idx != row:
            self.pages[self.current_page_idx]["edited_text"] = self.editor.get_text()

        self.current_page_idx = row
        pdata = self.pages[row]

        # Update editor, direction, boxes, and badges immediately while image decodes off-thread
        boxes = pdata.get("lines_boxes", [])
        self._sync_editor_direction_for_page(pdata)
        self.viewer.set_bounding_boxes(boxes)
        confs, langs = self._line_confs_and_langs(boxes)

        baseline = self._page_baseline_text(pdata)
        self.editor.set_text(pdata.get("edited_text", ""), baseline, confidences=confs, langs=langs)

        self.btn_undo_remove_line.setEnabled(bool(pdata.get("_removed_line_stack")))
        self._update_applied_rules_badge()
        self._update_learn_button_status(immediate=True)
        self.save_session_state()

        # Cancel/supersede any previous in-flight preview decode
        self._preview_request_id += 1
        req_id = self._preview_request_id
        prev_worker = self._preview_worker
        if prev_worker is not None:
            try:
                prev_worker.requestInterruption()
            except Exception:
                pass
            if prev_worker.isRunning():
                self._retired_workers.append(prev_worker)
        self._prune_retired_workers()

        worker = PagePreviewWorker(req_id, row, pdata["path"], pdata.get("rotation", 0))
        worker.preview_loaded.connect(self._on_preview_loaded)
        worker.preview_error.connect(self._on_preview_error)
        self._preview_worker = worker
        worker.start()

    def on_text_edited(self):
        if 0 <= self.current_page_idx < len(self.pages):
            self.pages[self.current_page_idx]["edited_text"] = self.editor.get_text()
        self._update_learn_button_status(immediate=False)
        self.save_session_state(immediate=False)

    def rotate_image_cw(self):
        if 0 <= self.current_page_idx < len(self.pages):
            p = self.pages[self.current_page_idx]
            try:
                old_w, old_h = self._get_displayed_image_size(p)
            except Exception:
                old_w, old_h = 0, 0
            p["rotation"] = (p.get("rotation", 0) + 90) % 360
            self.btn_view_cleaned.setChecked(False)
            self.viewer.set_preview_override(None)
            self.viewer.rotate_cw()
            if p.get("lines_boxes") and old_w and old_h:
                self._rotate_boxes_for_page(p["lines_boxes"], old_w, old_h, 90)
                self.viewer.set_bounding_boxes(p["lines_boxes"])
            self.save_session_state()

    def rotate_image_ccw(self):
        if 0 <= self.current_page_idx < len(self.pages):
            p = self.pages[self.current_page_idx]
            try:
                old_w, old_h = self._get_displayed_image_size(p)
            except Exception:
                old_w, old_h = 0, 0
            p["rotation"] = (p.get("rotation", 0) - 90) % 360
            self.btn_view_cleaned.setChecked(False)
            self.viewer.set_preview_override(None)
            self.viewer.rotate_ccw()
            if p.get("lines_boxes") and old_w and old_h:
                self._rotate_boxes_for_page(p["lines_boxes"], old_w, old_h, 270)
                self.viewer.set_bounding_boxes(p["lines_boxes"])
            self.save_session_state()

    def _toggle_view_cleaned(self, checked: bool):
        if not checked or self.viewer.current_pil_img is None or self.current_page_idx < 0:
            self.viewer.set_preview_override(None)
            self.btn_view_cleaned.setChecked(False)
            if hasattr(self, "btn_scan_region"):
                self.btn_scan_region.setEnabled(True)
            return
        try:
            pdata = self.pages[self.current_page_idx]
            img = self.viewer.current_pil_img.copy()
            rot = pdata.get("rotation", 0) % 360
            if rot:
                img = img.rotate(-rot, expand=True)
            cleaned, _ = self.ocr_engine.preprocess_image_with_meta(
                img,
                auto_crop_desk=None,
                auto_orient=False,
            )
            self.viewer.set_selection_mode(False)
            if hasattr(self, "btn_scan_region"):
                self.btn_scan_region.setChecked(False)
                self.btn_scan_region.setEnabled(False)
            self.viewer.set_preview_override(cleaned)
            self.lbl_status.setText(
                "Cleaned preview active — Region Scan is disabled while viewing the warped preview (turn off Cleaned to draw a region)."
            )
        except Exception as e:
            self.viewer.set_preview_override(None)
            self.btn_view_cleaned.setChecked(False)
            if hasattr(self, "btn_scan_region"):
                self.btn_scan_region.setEnabled(True)
            self.lbl_status.setText(f"Cleaned preview unavailable: {e}")

    def _remove_selected_line(self):
        if self.current_page_idx < 0 or self.current_page_idx >= len(self.pages):
            return
        idx = getattr(self.viewer, "_selected_line_idx", -1)
        if idx < 0:
            idx = self.editor.text_edit.textCursor().blockNumber()
        self._remove_line_at_index(idx)

    def _remove_line_at_index(self, line_idx: int):
        if self.current_page_idx < 0 or self.current_page_idx >= len(self.pages):
            return
        pdata = self.pages[self.current_page_idx]
        boxes = pdata.get("lines_boxes") or []
        if not (0 <= line_idx < len(boxes)):
            return

        cur_text = self.editor.get_text()
        text_lines = cur_text.split("\n")
        removed_text = text_lines[line_idx] if line_idx < len(text_lines) else ""
        removed_box = boxes.pop(line_idx)
        for i, ln in enumerate(boxes):
            if isinstance(ln, dict):
                ln["index"] = i

        if line_idx < len(text_lines):
            del text_lines[line_idx]
        new_text = "\n".join(text_lines)

        stack = pdata.setdefault("_removed_line_stack", [])
        stack.append({"idx": line_idx, "box_entry": removed_box, "text": removed_text, "had_text_line": line_idx <= len(text_lines)})

        pdata["edited_text"] = new_text
        self.viewer.set_bounding_boxes(boxes)
        confs, langs = self._line_confs_and_langs(boxes)
        self.editor.update_text_preserving_undo(new_text, self._page_baseline_text(pdata), confidences=confs, langs=langs)
        self.btn_undo_remove_line.setEnabled(True)
        self._update_learn_button_status(immediate=True)
        self.save_session_state()
        self.lbl_status.setText(t("status_line_removed", idx=line_idx + 1, remaining=len(boxes)))

    def _undo_last_removed_line(self):
        if self.current_page_idx < 0 or self.current_page_idx >= len(self.pages):
            return
        pdata = self.pages[self.current_page_idx]
        stack = pdata.get("_removed_line_stack") or []
        if not stack:
            self.btn_undo_remove_line.setEnabled(False)
            return
        entry = stack.pop()
        boxes = pdata.setdefault("lines_boxes", [])
        ins_idx = max(0, min(int(entry.get("idx", len(boxes))), len(boxes)))
        boxes.insert(ins_idx, entry["box_entry"])
        for i, ln in enumerate(boxes):
            if isinstance(ln, dict):
                ln["index"] = i

        text_lines = self.editor.get_text().split("\n")
        if entry.get("text") or entry.get("had_text_line"):
            line_pos = max(0, min(ins_idx, len(text_lines)))
            text_lines.insert(line_pos, entry.get("text", ""))
        new_text = "\n".join(text_lines)

        pdata["edited_text"] = new_text
        self.viewer.set_bounding_boxes(boxes)
        confs, langs = self._line_confs_and_langs(boxes)
        self.editor.update_text_preserving_undo(new_text, self._page_baseline_text(pdata), confidences=confs, langs=langs)
        self.btn_undo_remove_line.setEnabled(bool(stack))
        self._update_learn_button_status(immediate=True)
        self.save_session_state()
        self.lbl_status.setText(t("status_line_restored", idx=ins_idx + 1))

    def toggle_image_contrast(self):
        active = self.viewer.toggle_contrast()
        self.btn_contrast.setChecked(active)

    def _on_viewer_zoom_changed(self, zoom: float):
        if hasattr(self, "lbl_zoom"):
            pct = max(1, int(round(zoom * 100)))
            self.lbl_zoom.setText(f"{pct}%")

    def _on_viewer_selection_mode_changed(self, enabled: bool):
        if hasattr(self, "btn_scan_region"):
            self.btn_scan_region.blockSignals(True)
            self.btn_scan_region.setChecked(enabled)
            self.btn_scan_region.blockSignals(False)

    # =========================================================================
    # OCR Execution & Cooperative Cancellation
    # =========================================================================

    def _is_any_scan_running(self) -> bool:
        return bool(
            (self.active_worker and self.active_worker.isRunning())
            or (self._region_worker and self._region_worker.isRunning())
        )

    def _set_scanning_ui(self, scanning: bool, indeterminate: bool = False):
        self.btn_scan.setEnabled(not scanning)
        self.progress_bar.setVisible(scanning)
        self.btn_cancel_scan.setVisible(scanning)
        if scanning:
            self.progress_bar.setRange(0, 0 if indeterminate else 100)
            if not indeterminate:
                self.progress_bar.setValue(0)
        else:
            self.progress_bar.setRange(0, 100)

    def cancel_active_scan(self):
        self._batch_scanning = False
        self._ocr_cancel_event.set()
        if self.active_worker and self.active_worker.isRunning():
            self.active_worker.requestInterruption()
        if self._region_worker and self._region_worker.isRunning():
            self._region_worker.requestInterruption()
        self.btn_cancel_scan.setEnabled(False)
        self.lbl_status.setText(t("status_scan_cancelled"))
        log.info("User requested OCR scan cancellation.")

    def scan_current_page(self):
        if self.current_page_idx < 0 or self.current_page_idx >= len(self.pages):
            QMessageBox.information(self, t("notice_title"), "Please attach and select an image to scan first.")
            return
        pdata = self.pages[self.current_page_idx]
        cur_txt = self.editor.get_text()
        baseline = self._page_baseline_text(pdata)
        if cur_txt.strip() and baseline.strip() and cur_txt.strip() != baseline.strip():
            ans = QMessageBox.question(
                self,
                "Overwrite Manual Edits?",
                "This page has manual proofreading edits. Re-scanning will replace them.\n\nContinue?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return
        self.scan_page(self.current_page_idx)

    def scan_page(self, target_idx: int):
        if target_idx < 0 or target_idx >= len(self.pages):
            return
        if self._is_any_scan_running():
            return

        pdata = self.pages[target_idx]
        self._scanning_page_idx = target_idx
        self._ocr_cancel_event = threading.Event()
        pdata["status"] = t("page_status_processing")
        self._update_page_list_items()

        self.btn_cancel_scan.setEnabled(True)
        self._set_scanning_ui(True, indeterminate=False)
        self.lbl_status.setText(f"Scanning page {target_idx + 1} of {len(self.pages)} ({pdata['filename']})...")
        log.info(f"Scanning page {target_idx + 1}/{len(self.pages)}: {pdata['filename']} (rotation={pdata['rotation']})")

        self.active_worker = OCRWorker(
            self.ocr_engine,
            self.learning_engine,
            pdata["path"],
            pdata.get("rotation", 0),
            page_idx=target_idx,
            cancel_event=self._ocr_cancel_event,
            pdf_source_path=str(pdata.get("pdf_source_path") or ""),
            pdf_page_index=int(pdata.get("pdf_page_index", -1)),
            pdf_render_scale=float(pdata.get("pdf_render_scale", 1.0)),
        )
        self.active_worker.progress.connect(self._on_ocr_progress)
        self.active_worker.scan_completed.connect(self._on_ocr_finished)
        self.active_worker.cancelled.connect(self._on_ocr_cancelled)
        self.active_worker.error.connect(self._on_ocr_error)
        self.active_worker.finished.connect(self._on_ocr_thread_exited)
        self.active_worker.start()

    def _on_ocr_thread_exited(self):
        if getattr(self, "_batch_scanning", False):
            QTimer.singleShot(0, self._scan_next_batch_page)

    def _on_ocr_progress(self, cur, tot, msg):
        pct = int((cur / max(1, tot)) * 100)
        self.progress_bar.setValue(pct)
        s_idx = getattr(self, "_scanning_page_idx", -1)
        if 0 <= s_idx < len(self.pages) and len(self.pages) > 1:
            self.lbl_status.setText(f"Page {s_idx + 1}/{len(self.pages)} — {msg} ({pct}%)")
        else:
            self.lbl_status.setText(f"{msg} ({cur}/{tot})")

    def _on_ocr_cancelled(self, page_idx: int):
        self._batch_scanning = False
        self._set_scanning_ui(False)
        self.btn_cancel_scan.setEnabled(True)
        if 0 <= page_idx < len(self.pages):
            p = self.pages[page_idx]
            p["status"] = t("page_status_scanned") if p.get("raw_text") else t("page_status_ready")
            self._update_page_list_items()
        self.lbl_status.setText(t("status_scan_cancelled"))

    def _on_ocr_finished(self, page_idx: int, res: dict):
        self._set_scanning_ui(False)
        self.btn_cancel_scan.setEnabled(True)

        src_path = res.get("source_path", "")
        resolved_idx = -1
        if 0 <= page_idx < len(self.pages) and (not src_path or self.pages[page_idx].get("path") == src_path):
            resolved_idx = page_idx
        elif src_path:
            for idx, pg in enumerate(self.pages):
                if pg.get("path") == src_path:
                    resolved_idx = idx
                    break

        if 0 <= resolved_idx < len(self.pages):
            p = self.pages[resolved_idx]
            rot_delta = 0
            if res.get("was_auto_oriented_90"):
                rot_delta = (rot_delta + 90) % 360
            if res.get("flipped_180"):
                img_sz = res.get("image_size") or (0, 0)
                if img_sz[0] > 0 and img_sz[1] > 0:
                    self._rotate_boxes_for_page(res["lines"], int(img_sz[0]), int(img_sz[1]), 180)
                rot_delta = (rot_delta + 180) % 360
            if rot_delta:
                p["rotation"] = (p.get("rotation", 0) + rot_delta) % 360

            p["raw_text"] = res["raw_text"]
            p["post_ocr_text"] = res["text"]
            p["edited_text"] = res["text"]
            p["last_learned_text"] = res["text"]
            p["applied_rules"] = list(res.get("rules_details", []))
            p["status"] = t("page_status_scanned")
            p["lines_boxes"] = res["lines"]
            p.pop("_removed_line_stack", None)

            if resolved_idx == self.current_page_idx:
                if rot_delta:
                    try:
                        with open_image_safe(p["path"]) as im:
                            pil_img = ImageOps.exif_transpose(im).copy()
                        self.viewer.load_image(pil_img, rotation=p.get("rotation", 0))
                    except Exception:
                        pass
                self.btn_view_cleaned.setChecked(False)
                if hasattr(self, "btn_scan_region"):
                    self.btn_scan_region.setEnabled(True)
                self.btn_undo_remove_line.setEnabled(False)
                self._sync_editor_direction_for_page(p)
                confs, langs = self._line_confs_and_langs(res.get("lines", []))
                self.editor.set_text(res["text"], p["last_learned_text"], confidences=confs, langs=langs)
                self.viewer.set_bounding_boxes(res.get("lines", []))
                self._update_applied_rules_badge()

            self._update_learn_button_status(immediate=True)
            self._update_page_list_items()
            self.save_session_state(immediate=True)
            self.lbl_status.setText(
                f"Page {resolved_idx + 1} scanned ({len(res['lines'])} lines, {res['corrections_applied']} auto-fixes) ✓"
            )
            log.info(
                f"Page {resolved_idx + 1} scanned successfully: {len(res['lines'])} lines, {res['corrections_applied']} corrections."
            )

    def _on_ocr_error(self, page_idx: int, err_msg: str):
        self._batch_scanning = False
        self._set_scanning_ui(False)
        self.btn_cancel_scan.setEnabled(True)
        if 0 <= page_idx < len(self.pages):
            self.pages[page_idx]["status"] = t("page_status_error")
            self._update_page_list_items()
        log.error(f"OCR Error on page {page_idx + 1}: {err_msg}")
        QMessageBox.critical(
            self,
            "OCR Error",
            f"An error occurred during OCR recognition on Page {page_idx + 1}:\n{err_msg}\n\n{get_support_error_hint()}",
        )
        self.lbl_status.setText("Scan failed.")

    def scan_all_pages(self):
        if not self.pages:
            QMessageBox.information(self, t("notice_title"), "Please attach images to scan first.")
            return
        if self._is_any_scan_running():
            return

        unscanned = [i for i, p in enumerate(self.pages) if p.get("status") != t("page_status_scanned")]
        if not unscanned:
            reply = QMessageBox.question(
                self,
                t("rescan_all_title"),
                t("rescan_all_already_msg", count=len(self.pages)),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if reply == QMessageBox.StandardButton.Yes:
                self.rescan_all_pages(confirm=False)
            return

        if self.current_page_idx < 0 and self.pages:
            self.list_pages.setCurrentRow(0)

        self._batch_scanning = True
        log.info(f"Initiated 'Scan All Pages' background batch mode for {len(unscanned)} unscanned page(s)...")
        self._scan_next_batch_page()

    def rescan_all_pages(self, confirm: bool = True):
        if not self.pages:
            QMessageBox.information(self, t("notice_title"), "Please attach images to scan first.")
            return
        if self._is_any_scan_running():
            return

        if confirm:
            reply = QMessageBox.question(
                self,
                t("rescan_all_title"),
                t("rescan_all_confirm_msg", count=len(self.pages)),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

        for p in self.pages:
            p["status"] = t("page_status_ready")
        self._update_page_list_items()

        if self.current_page_idx < 0 and self.pages:
            self.list_pages.setCurrentRow(0)

        self._batch_scanning = True
        log.info(f"Initiated 'Re-scan All Pages' background batch mode for all {len(self.pages)} page(s)...")
        self._scan_next_batch_page()

    def _scan_next_batch_page(self):
        if not getattr(self, "_batch_scanning", False):
            return
        if self._is_any_scan_running():
            QTimer.singleShot(50, self._scan_next_batch_page)
            return

        for i, p in enumerate(self.pages):
            if p.get("status") != t("page_status_scanned") and p.get("status") != t("page_status_processing"):
                self.scan_page(i)
                return

        # Batch complete — non-blocking status bar message (never interrupts active proofreading!)
        self._batch_scanning = False
        log.info(f"Batch scan completed: all {len(self.pages)} pages scanned successfully.")
        self.lbl_status.setText(t("status_batch_complete", count=len(self.pages)))

    # =========================================================================
    # Learning UX Redesign (Post-OCR Diff, Applied Rules Popover, Instant Apply, Teach)
    # =========================================================================

    def _safe_apply_corrections(self, text: str, line_lang: Optional[str] = None) -> Tuple[str, List[Tuple[str, str]]]:
        """Calls learning_engine.apply_corrections passing per-line or active language_mode when supported."""
        if line_lang is None:
            mode = self.ocr_engine.language_mode
            line_lang = "en" if mode == "en" else ("mixed" if mode == "he+en" else "he")
        try:
            sig = inspect.signature(self.learning_engine.apply_corrections)
            if "line_lang" in sig.parameters:
                return self.learning_engine.apply_corrections(text, line_lang=line_lang)
        except Exception:
            pass
        return self.learning_engine.apply_corrections(text)

    def _apply_rules_line_by_line(self, text: str) -> Tuple[str, List[Tuple[str, str]]]:
        """Applies corrections line-by-line respecting English lines inside bilingual he+en mode."""
        mode = self.ocr_engine.language_mode
        if mode != "he+en":
            return self._safe_apply_corrections(text, line_lang="en" if mode == "en" else "he")
        out_lines: List[str] = []
        all_applied: List[Tuple[str, str]] = []
        for ln in text.split("\n"):
            if not ln.strip():
                out_lines.append(ln)
                continue
            eff = "en" if (_LAT_TEXT_RE.search(ln) and not _HEB_TEXT_RE.search(ln)) else "he"
            fixed, applied = self._safe_apply_corrections(ln, line_lang=eff)
            out_lines.append(fixed)
            all_applied.extend(applied)
        return "\n".join(out_lines), all_applied

    def _update_applied_rules_badge(self):
        if not hasattr(self, "btn_applied_rules"):
            return
        if 0 <= self.current_page_idx < len(self.pages):
            rules = self.pages[self.current_page_idx].get("applied_rules") or []
            if rules:
                self.btn_applied_rules.setText(t("btn_applied_rules", count=len(rules)))
                self.btn_applied_rules.setVisible(True)
                return
        self.btn_applied_rules.setText("")
        self.btn_applied_rules.setVisible(False)

    def _open_applied_rules_popover(self):
        if self.current_page_idx < 0 or self.current_page_idx >= len(self.pages):
            return
        pdata = self.pages[self.current_page_idx]
        rules = list(pdata.get("applied_rules") or [])
        if not rules:
            self._update_applied_rules_badge()
            return
        dlg = _AppliedRulesDialog(rules, on_undo_cb=self._undo_and_disable_applied_rule, parent=self)
        dlg.exec()

    def _disable_rule_by_raw(self, raw_text: str):
        disable_fn = getattr(self.learning_engine, "disable_rule_by_raw", None)
        if callable(disable_fn):
            try:
                disable_fn(raw_text)
                return
            except Exception:
                pass
        # Safe fallback: disable any matching rule in active profile
        low = raw_text.strip().lower()
        for r in self.learning_engine.get_all_replacements(active_only=False, include_all_enabled=False):
            if r["raw_text"].strip().lower() == low:
                self.learning_engine.toggle_replacement(int(r["id"]), False)

    def _undo_and_disable_applied_rule(self, raw: str, corr: str) -> List[List[str]]:
        """1-click Undo & Disable from the Applied Rules popover."""
        self._disable_rule_by_raw(raw)

        if 0 <= self.current_page_idx < len(self.pages):
            pdata = self.pages[self.current_page_idx]
            cur_text = self.editor.get_text()
            pattern = _build_wb_pattern(corr)
            reverted_text = pattern.sub(raw, cur_text)
            if reverted_text == cur_text and corr in cur_text:
                reverted_text = cur_text.replace(corr, raw)

            pdata["edited_text"] = reverted_text
            if pdata.get("post_ocr_text"):
                pdata["post_ocr_text"] = pattern.sub(raw, pdata["post_ocr_text"])
            if pdata.get("last_learned_text"):
                pdata["last_learned_text"] = pattern.sub(raw, pdata["last_learned_text"])

            remaining = [
                pair for pair in (pdata.get("applied_rules") or [])
                if not (len(pair) >= 2 and str(pair[0]) == raw and str(pair[1]) == corr)
            ]
            pdata["applied_rules"] = remaining

            boxes = pdata.get("lines_boxes", [])
            confs, langs = self._line_confs_and_langs(boxes)
            self.editor.update_text_preserving_undo(reverted_text, self._page_baseline_text(pdata), confidences=confs, langs=langs)

            self._update_applied_rules_badge()
            self._update_learn_button_status(immediate=True)
            self.update_learned_count_badge()
            self._refresh_profiles_ui()
            self.save_session_state()
            self.lbl_status.setText(t("applied_rules_undone_status", raw=raw, corr=corr))
            return remaining
        return []

    def get_pages_with_unlearned_edits(self) -> List[Tuple[int, dict]]:
        """
        Returns (page_index, page_data) for scanned pages whose edited_text differs
        from their post-OCR / last_learned_text baseline.
        """
        if 0 <= self.current_page_idx < len(self.pages):
            self.pages[self.current_page_idx]["edited_text"] = self.editor.get_text()

        pending = []
        for idx, p in enumerate(self.pages):
            has_scan = bool((p.get("raw_text") or "").strip() or (p.get("post_ocr_text") or "").strip())
            edited = (p.get("edited_text") or "").strip()
            baseline = self._page_baseline_text(p).strip()
            if has_scan and edited and edited != baseline:
                pending.append((idx, p))
        return pending

    def _extract_pending_candidates(self, pending: List[Tuple[int, dict]]) -> List[Dict[str, Any]]:
        """
        Extracts candidate rules by diffing against p['last_learned_text'] (post-OCR baseline),
        filtering out rules already identically active, and annotating existing-rule updates & context.
        """
        active_rules = self.learning_engine.get_all_replacements(active_only=True, include_all_enabled=True)
        active_map: Dict[str, str] = {
            r["raw_text"].strip().lower(): r["corrected_text"].strip()
            for r in active_rules
            if r.get("raw_text") and r.get("corrected_text")
        }

        extract_ctx_fn = getattr(self.learning_engine, "extract_corrections_with_context", None)
        if not callable(extract_ctx_fn):
            extract_ctx_fn = _re_extract_with_context

        candidates: List[Dict[str, Any]] = []
        seen_pairs = set()

        for idx, p in pending:
            baseline = self._page_baseline_text(p)
            edited = p.get("edited_text", "")
            if not baseline or not edited or baseline == edited:
                continue

            raw_items = extract_ctx_fn(baseline, edited)
            for item in raw_items:
                if isinstance(item, dict):
                    r_sub = str(item.get("raw_text", "")).strip()
                    c_sub = str(item.get("corrected_text", "")).strip()
                    ctx = str(item.get("context", "")).strip()
                else:
                    r_sub, c_sub = str(item[0]).strip(), str(item[1]).strip()
                    ctx = ""

                if not r_sub or not c_sub or r_sub == c_sub:
                    continue

                # Skip rules already identically active in enabled profiles!
                existing = active_map.get(r_sub.lower(), "")
                if existing and existing == c_sub:
                    continue

                key = (r_sub.lower(), c_sub)
                if key in seen_pairs:
                    continue
                seen_pairs.add(key)

                candidates.append({
                    "page_num": idx + 1,
                    "raw_text": r_sub,
                    "corrected_text": c_sub,
                    "context": ctx,
                    "existing_replacement": existing if (existing and existing != c_sub) else "",
                })
        return candidates

    def _update_learn_button_status(self, immediate: bool = False):
        if immediate:
            self._learn_btn_timer.stop()
            self._update_learn_button_status_now()
        else:
            self._learn_btn_timer.start()

    def _update_learn_button_status_now(self):
        if not hasattr(self, "btn_learn"):
            return

        pending = self.get_pages_with_unlearned_edits()
        if pending:
            count = len(pending)
            pages_list = ", ".join(str(idx + 1) for idx, _ in pending)
            if count == 1:
                self.btn_learn.setText(f"🎓 {t('btn_learn_pending_single', page=pending[0][0] + 1)}")
            else:
                self.btn_learn.setText(f"🎓 {t('btn_learn_pending_multi', count=count)}")

            self.btn_learn.setObjectName("btn_warning")
            self.btn_learn.setToolTip(t("btn_learn_pending_tooltip", pages=pages_list))
        else:
            self.btn_learn.setText(f"🎓 {t('btn_learn_short')}")
            self.btn_learn.setObjectName("")
            self.btn_learn.setToolTip(t("btn_learn_tooltip"))

        self.btn_learn.style().unpolish(self.btn_learn)
        self.btn_learn.style().polish(self.btn_learn)

    def _apply_rules_to_other_scanned_pages(
        self,
        exclude_indices: Optional[set] = None,
        specific_pairs: Optional[List[Tuple[str, str]]] = None,
    ) -> Tuple[int, int]:
        """
        Instantly applies newly learned rules across other scanned pages in milliseconds without re-running OCR.
        Returns (pages_updated, total_fixes_applied).
        """
        exclude_indices = exclude_indices or set()
        pages_updated = 0
        total_fixes = 0

        for idx, p in enumerate(self.pages):
            if idx in exclude_indices:
                continue
            has_scan = bool((p.get("raw_text") or "").strip() or (p.get("post_ocr_text") or "").strip())
            if not has_scan:
                continue

            cur_txt = p.get("edited_text", "")
            if not cur_txt.strip():
                continue

            baseline = self._page_baseline_text(p)
            is_unmodified = (cur_txt.strip() == baseline.strip())

            if is_unmodified:
                new_txt, applied = self._apply_rules_line_by_line(cur_txt)
            elif specific_pairs:
                # For already-edited pages, apply only the explicit new rule pairs cleanly
                new_txt = cur_txt
                applied = []
                for r_sub, c_sub in specific_pairs:
                    pat = _build_wb_pattern(r_sub)
                    new_txt, cnt = pat.subn(c_sub, new_txt)
                    for _ in range(cnt):
                        applied.append((r_sub, c_sub))
            else:
                continue

            if applied and new_txt != cur_txt:
                p["edited_text"] = new_txt
                if is_unmodified:
                    p["post_ocr_text"] = new_txt
                    p["last_learned_text"] = new_txt
                existing_applied = list(p.get("applied_rules") or [])
                for r_sub, c_sub in applied:
                    existing_applied.append([r_sub, c_sub])
                p["applied_rules"] = existing_applied
                pages_updated += 1
                total_fixes += len(applied)

                if idx == self.current_page_idx:
                    boxes = p.get("lines_boxes", [])
                    confs, langs = self._line_confs_and_langs(boxes)
                    self.editor.update_text_preserving_undo(new_txt, self._page_baseline_text(p), confidences=confs, langs=langs)
                    self._update_applied_rules_badge()

        if pages_updated > 0:
            self._update_page_list_items()
            self.save_session_state()
        return pages_updated, total_fixes

    def learn_current_corrections(self):
        self.learn_all_corrections(silent=False)

    def learn_all_corrections(self, silent: bool = False, allow_skip: bool = False) -> int:
        """
        Reviews and commits unlearned proofreading corrections into the chosen profile.
        Returns:
          >= 0: count of rules learned (or 0 if skipped / none)
          -1: user cancelled dialog (only relevant when caller checks allow_skip)
        """
        if 0 <= self.current_page_idx < len(self.pages):
            self.pages[self.current_page_idx]["edited_text"] = self.editor.get_text()

        pending = self.get_pages_with_unlearned_edits()

        if not pending:
            if 0 <= self.current_page_idx < len(self.pages):
                p = self.pages[self.current_page_idx]
                if not (p.get("raw_text") or p.get("post_ocr_text") or "").strip():
                    if not silent and not allow_skip:
                        QMessageBox.information(self, t("notice_title"), t("notice_page_not_scanned"))
                    return 0
            if not silent and not allow_skip:
                QMessageBox.information(self, t("learn_none_title"), t("learn_none_msg"))
            return 0

        candidates = self._extract_pending_candidates(pending)
        if not candidates:
            for _, p in pending:
                p["last_learned_text"] = p.get("edited_text", "")
            self._update_learn_button_status(immediate=True)
            self._update_page_list_items()
            if not silent and not allow_skip:
                QMessageBox.information(self, t("learn_none_title"), t("learn_none_msg"))
            return 0

        pending_indices = {idx for idx, _ in pending}
        other_scanned = sum(
            1 for idx, p in enumerate(self.pages)
            if idx not in pending_indices and bool((p.get("raw_text") or p.get("post_ocr_text") or "").strip())
        )

        approved_by_page: Dict[int, List[Tuple[str, str]]] = {}
        apply_to_others = False

        if not silent:
            from ui.learn_preview_dialog import LearnPreviewDialog
            dlg = LearnPreviewDialog(
                candidates,
                self.learning_engine.get_active_profile_name(),
                parent=self,
                profiles=self.learning_engine.list_profiles(),
                active_profile_id=self.learning_engine.get_active_profile_id(),
                allow_skip=allow_skip,
                other_scanned_pages_count=other_scanned,
            )
            res_code = dlg.exec()
            if dlg.was_skipped():
                return 0
            if res_code != QDialog.DialogCode.Accepted:
                return -1 if allow_skip else 0

            # Honor profile dropdown selection if user switched scribe inside dialog!
            chosen_pid = dlg.get_selected_profile_id()
            if chosen_pid and chosen_pid != self.learning_engine.get_active_profile_id():
                self.learning_engine.set_active_profile(chosen_pid)
                self._refresh_profiles_ui()

            apply_to_others = dlg.should_apply_to_other_pages()
            for pg_num, r_sub, c_sub in dlg.get_approved_pairs():
                approved_by_page.setdefault(pg_num, []).append((r_sub, c_sub))
        else:
            for cand in candidates:
                approved_by_page.setdefault(cand["page_num"], []).append(
                    (cand["raw_text"], cand["corrected_text"])
                )

        all_learned: List[Tuple[str, str]] = []
        pages_learned: List[int] = []

        for idx, p in pending:
            pg_num = idx + 1
            baseline = self._page_baseline_text(p)
            edited = p.get("edited_text", "")
            pg_pairs = approved_by_page.get(pg_num, [])
            if pg_pairs:
                learned = self.learning_engine.commit_corrections(
                    pg_pairs,
                    page_name=p.get("filename", ""),
                    raw_text=baseline,
                    corrected_text=edited,
                )
                all_learned.extend(learned)
                pages_learned.append(pg_num)
            # Advance baseline so rejected/unchecked rules never re-appear!
            p["last_learned_text"] = edited
            if idx == self.current_page_idx:
                self.editor.original_raw_text = edited
                self.editor._update_stats_now()

        applied_other_pages = 0
        applied_other_fixes = 0
        if apply_to_others and all_learned:
            applied_other_pages, applied_other_fixes = self._apply_rules_to_other_scanned_pages(
                exclude_indices=pending_indices,
                specific_pairs=all_learned,
            )

        self._refresh_profiles_ui()
        self.update_learned_count_badge()
        self._update_learn_button_status(immediate=True)
        self._update_page_list_items()
        self.save_session_state()

        log.info(
            f"Learned {len(all_learned)} rules across pages {pages_learned} into profile '{self.learning_engine.get_active_profile_name()}'."
        )

        if not silent:
            if all_learned:
                ex_str = ""
                for raw, corr in all_learned[:5]:
                    ex_str += f" • '{raw}' ➔ '{corr}'\n"
                if len(all_learned) > 5:
                    ex_str += f"... (+{len(all_learned) - 5})\n"

                pages_str = ", ".join(str(pn) for pn in pages_learned)
                msg = t(
                    "learn_success_msg_batch",
                    count=len(all_learned),
                    pages=pages_str,
                    profile=self.learning_engine.get_active_profile_name(),
                    examples=ex_str,
                )
                if applied_other_pages > 0:
                    extra = t("status_applied_other_pages", pages=applied_other_pages, fixes=applied_other_fixes)
                    msg += f"\n\n⚡ {extra}"
                    self.lbl_status.setText(extra)
                if not allow_skip:
                    QMessageBox.information(self, t("learn_success_title"), msg)
            elif not allow_skip:
                QMessageBox.information(self, t("learn_none_title"), t("learn_none_msg"))

        return len(all_learned)

    def _open_teach_word_dialog(self, selected_text: str):
        """Right-click '🎓 Teach OCR Correction for Selection...' 1-step handler."""
        dlg = _TeachRuleDialog(
            initial_text=selected_text,
            profile_name=self.learning_engine.get_active_profile_name(),
            parent=self,
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        raw, corr, apply_now = dlg.get_values()
        if not raw or not corr or raw == corr:
            return

        self.learning_engine.add_or_update_replacement(raw, corr, increment=2)
        pages_updated = 0
        if apply_now:
            # Apply to current page & all other scanned pages cleanly
            pages_updated, _ = self._apply_rules_to_other_scanned_pages(
                exclude_indices=set(),
                specific_pairs=[(raw, corr)],
            )
            # Also handle current page even if it hadn't been scanned yet (manual notes)
            if pages_updated == 0 and 0 <= self.current_page_idx < len(self.pages):
                cur_txt = self.editor.get_text()
                pat = _build_wb_pattern(raw)
                new_txt, cnt = pat.subn(corr, cur_txt)
                if cnt > 0:
                    p = self.pages[self.current_page_idx]
                    p["edited_text"] = new_txt
                    boxes = p.get("lines_boxes", [])
                    confs, langs = self._line_confs_and_langs(boxes)
                    self.editor.update_text_preserving_undo(new_txt, confidences=confs, langs=langs)
                    pages_updated = 1

        self._refresh_profiles_ui()
        self.update_learned_count_badge()
        self._update_learn_button_status(immediate=True)
        self.lbl_status.setText(t("teach_saved_status", raw=raw, corr=corr, pages=pages_updated))

    def _on_find_replace_learn_rule(self, raw: str, corr: str):
        """1-click learning when user checks 'Also learn as OCR rule' inside Find & Replace."""
        if not raw or not corr or raw == corr:
            return
        if self.learning_engine.add_or_update_replacement(raw, corr, increment=1):
            self._refresh_profiles_ui()
            self.update_learned_count_badge()
            self.lbl_status.setText(t("teach_saved_status", raw=raw, corr=corr, pages=1))

    # =========================================================================
    # Profiles & Status Counters
    # =========================================================================

    def _refresh_profiles_ui(self):
        profiles = self.learning_engine.list_profiles()
        active_pid = self.learning_engine.get_active_profile_id()
        active_pname = self.learning_engine.get_active_profile_name()
        enabled_ids = self.learning_engine.get_enabled_profile_ids()
        active_count = 0

        self.profile_menu.clear()

        for p in profiles:
            is_active = (p["id"] == active_pid)
            if is_active:
                active_count = p["rule_count"]
            prefix = "✓ " if is_active else ("+ " if p["id"] in enabled_ids else "   ")
            act = self.profile_menu.addAction(f"{prefix}{p['name']} ({p['rule_count']})")
            act.triggered.connect(lambda checked, pid=p["id"]: self._switch_profile(pid))

        self.profile_menu.addSeparator()

        act_new = self.profile_menu.addAction("➕ " + t("dict_btn_new_prof"))
        act_new.triggered.connect(self._quick_new_profile)

        # Clean concise menu label (NOT the 64-char tooltip!)
        act_studio = self.profile_menu.addAction("🧠 " + t("menu_learning_studio"))
        act_studio.triggered.connect(self.open_dictionary_manager)

        display_name = active_pname
        if len(display_name) > 15:
            display_name = display_name[:13] + "…"

        extra_stacked = max(0, len(enabled_ids) - 1)
        if extra_stacked > 0:
            self.btn_profile.setText(f"👤 {display_name} (+{extra_stacked}) ▾")
        else:
            self.btn_profile.setText(f"👤 {display_name} ({active_count}) ▾")

        stacked_names = ", ".join(p["name"] for p in profiles if p["id"] in enabled_ids) or active_pname
        self.btn_profile.setToolTip(t("profile_tooltip", name=active_pname, stacked=stacked_names))

    def _switch_profile(self, pid: str):
        if pid != self.learning_engine.get_active_profile_id():
            self.learning_engine.set_active_profile(pid)
            self._refresh_profiles_ui()
            self.update_learned_count_badge()
            self.lbl_status.setText(t("status_switched_profile", name=self.learning_engine.get_active_profile_name()))

    def _quick_new_profile(self):
        name, ok = QInputDialog.getText(self, t("btn_new_profile_tooltip"), t("dict_new_prof_name"))
        if ok and name.strip():
            try:
                pid = self.learning_engine.create_profile(name.strip())
                self.learning_engine.set_active_profile(pid)
                self._refresh_profiles_ui()
                self.update_learned_count_badge()
                self.lbl_status.setText(t("status_created_profile", name=name.strip()))
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Failed to create profile: {e}")

    def update_learned_count_badge(self):
        # Include all stacked enabled profiles so status bar count is accurate!
        rules = self.learning_engine.get_all_replacements(active_only=True, include_all_enabled=True)
        extra_stacked = max(0, len(self.learning_engine.get_enabled_profile_ids()) - 1)
        stack_info = t("status_stack_info", count=extra_stacked) if extra_stacked > 0 else ""
        self.lbl_learned_counter.setText(
            t(
                "status_active_rules",
                count=len(rules),
                profile=self.learning_engine.get_active_profile_name(),
                stack_info=stack_info,
            )
        )

    # =========================================================================
    # Exports (.docx & .txt) — NEVER silently auto-learn before confirmation!
    # =========================================================================

    def _maybe_review_learning_on_export(self) -> bool:
        """
        If unlearned extractable candidates exist AFTER user confirmed export dialog & destination,
        opens LearnPreviewDialog with a clear 'Skip Learning & Continue' button.
        Returns False only if user explicitly pressed Cancel.
        """
        pending = self.get_pages_with_unlearned_edits()
        if not pending:
            return True
        if not self._extract_pending_candidates(pending):
            return True
        res = self.learn_all_corrections(silent=False, allow_skip=True)
        if res < 0:
            return False
        if res > 0:
            self.lbl_status.setText(
                t("export_learned_notice", count=res, profile=self.learning_engine.get_active_profile_name())
            )
        return True

    def export_to_docx_dialog(self):
        if not self.pages:
            QMessageBox.information(self, t("notice_title"), "Please attach and edit pages before exporting.")
            return

        if 0 <= self.current_page_idx < len(self.pages):
            self.pages[self.current_page_idx]["edited_text"] = self.editor.get_text()

        from ui.export_dialog import WordExportDialog
        if 0 <= self.current_page_idx < len(self.pages):
            self.pages[self.current_page_idx]["edited_text"] = self.editor.get_text()

        all_texts = "\n".join(
            (p.get("edited_text") or "").strip() or (p.get("raw_text") or "").strip()
            for p in self.pages
        )
        from core.docx_exporter import detect_dominant_direction, export_notes_to_docx

        english_only = bool(
            (all_texts.strip() and _LAT_TEXT_RE.search(all_texts) and not _HEB_TEXT_RE.search(all_texts))
            or (not all_texts.strip() and self.ocr_engine.language_mode == "en")
        )
        english_primary = bool(
            english_only
            or (all_texts.strip() and not detect_dominant_direction(all_texts, default_rtl=True))
        )

        exp_dlg = WordExportDialog(self, english_mode=english_primary)
        if exp_dlg.exec() != QDialog.DialogCode.Accepted:
            return

        opts = exp_dlg.get_options()
        title = opts["title"]
        subtitle = opts["subtitle"]
        author = opts["author"]
        layout_mode = opts["layout_mode"]
        font_name = opts["font_name"]
        english_font_name = opts.get("english_font_name")
        base_direction = opts.get("base_direction", "auto")
        smart_structure = bool(opts.get("smart_structure", False))
        include_headers = opts["include_page_headers"]

        effective_english_hdrs = (
            (base_direction == "ltr")
            or (base_direction == "auto" and english_primary)
        )

        safe_title = "".join(c for c in title if c.isalnum() or c in (" ", "_", "-")).strip() or "Notes"
        docs_dir = _get_windows_documents_dir()
        default_file = os.path.join(docs_dir, f"{safe_title}.docx")
        out_path, _ = QFileDialog.getSaveFileName(self, t("export_dialog_title"), default_file, t("export_filter"))
        if not out_path:
            return

        # Export confirmed — now politely offer visual review (with Skip Learning & Continue)
        if not self._maybe_review_learning_on_export():
            return

        pages_to_export = []
        for i, p in enumerate(self.pages):
            text = (p.get("edited_text") or "").strip() or (p.get("raw_text") or "").strip()
            if text:
                pg_lbl = f"Page {i + 1} ({p['filename']})" if effective_english_hdrs else f"עמוד {i + 1} ({p['filename']})"
                pages_to_export.append({
                    "page_num": i + 1,
                    "title": pg_lbl,
                    "text": text,
                })

        if not pages_to_export:
            QMessageBox.warning(self, t("notice_title"), "No text has been recognized or transcribed yet.")
            return

        try:
            author_formatted = (
                (f"Notes by {author}" if effective_english_hdrs else f"הערות וחידושים מאת {author}")
                if author
                else ""
            )
            export_notes_to_docx(
                pages_to_export,
                out_path,
                document_title=title,
                document_subtitle=subtitle,
                author_name=author_formatted,
                font_name=font_name,
                english_font_name=english_font_name,
                layout_mode=layout_mode,
                include_page_headers=include_headers,
                base_direction=base_direction,
                smart_structure=smart_structure,
            )
            resp = QMessageBox.question(
                self,
                t("export_success_title"),
                t("export_success_msg", path=out_path),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if resp == QMessageBox.StandardButton.Yes:
                os.startfile(out_path)
        except Exception as e:
            QMessageBox.critical(self, "Export Error", f"Error saving document:\n{e}\n\n{get_support_error_hint()}")

    def export_to_txt_dialog(self):
        if not self.pages:
            QMessageBox.information(self, t("notice_title"), "Please attach and edit pages before exporting.")
            return

        if 0 <= self.current_page_idx < len(self.pages):
            self.pages[self.current_page_idx]["edited_text"] = self.editor.get_text()

        docs_dir = _get_windows_documents_dir()
        default_file = os.path.join(docs_dir, "TorahNotes_Export.txt")
        out_path, _ = QFileDialog.getSaveFileName(
            self, t("btn_export_txt_opt"), default_file, "Text Files (*.txt);;All Files (*)"
        )
        if not out_path:
            return

        if not self._maybe_review_learning_on_export():
            return

        pages_to_export = []
        for i, p in enumerate(self.pages):
            text = (p.get("edited_text") or "").strip() or (p.get("raw_text") or "").strip()
            if text:
                pages_to_export.append(f"--- Page {i + 1}: {p['filename']} ---\n{text}\n")

        if not pages_to_export:
            QMessageBox.warning(self, t("notice_title"), "No text has been recognized or transcribed yet.")
            return

        try:
            with open(out_path, "w", encoding="utf-8") as f:
                f.write("\n".join(pages_to_export))
            QMessageBox.information(self, t("export_success_title"), f"Document saved successfully to:\n{out_path}")
        except Exception as e:
            QMessageBox.critical(self, "Export Error", f"Error saving text document:\n{e}\n\n{get_support_error_hint()}")

    def export_alternate_format(self, fmt: str):
        fmt = (fmt or "").strip().lower()
        if fmt not in ("md", "html", "pdf"):
            return
        if not self.pages:
            QMessageBox.information(self, t("notice_title"), "Please attach and edit pages before exporting.")
            return

        if 0 <= self.current_page_idx < len(self.pages):
            self.pages[self.current_page_idx]["edited_text"] = self.editor.get_text()

        from core.exporters import (
            export_notes_to_html,
            export_notes_to_markdown,
            export_notes_to_pdf,
            find_libreoffice_soffice,
        )
        if fmt == "pdf" and not find_libreoffice_soffice():
            QMessageBox.information(self, t("notice_title"), t("pdf_requires_libreoffice"))
            return

        docs_dir = _get_windows_documents_dir()
        ext_meta = {
            "md": (t("menu_file_export_md"), "TorahNotes_Export.md", "Markdown Files (*.md);;All Files (*)"),
            "html": (t("menu_file_export_html"), "TorahNotes_Export.html", "HTML Files (*.html *.htm);;All Files (*)"),
            "pdf": (t("menu_file_export_pdf"), "TorahNotes_Export.pdf", "PDF Documents (*.pdf);;All Files (*)"),
        }
        dlg_title, default_name, file_filter = ext_meta[fmt]
        out_path, _ = QFileDialog.getSaveFileName(
            self, dlg_title, os.path.join(docs_dir, default_name), file_filter
        )
        if not out_path:
            return

        if not self._maybe_review_learning_on_export():
            return

        from core.docx_exporter import detect_dominant_direction
        all_texts = "\n".join(
            (p.get("edited_text") or "").strip() or (p.get("raw_text") or "").strip()
            for p in self.pages
        )
        english_primary = bool(all_texts.strip() and not detect_dominant_direction(all_texts, default_rtl=True))
        base_dir = "ltr" if english_primary else "auto"

        pages_to_export = []
        for i, p in enumerate(self.pages):
            text = (p.get("edited_text") or "").strip() or (p.get("raw_text") or "").strip()
            if text:
                pg_lbl = f"Page {i + 1} ({p['filename']})" if english_primary else f"עמוד {i + 1} ({p['filename']})"
                pages_to_export.append({
                    "page_num": i + 1,
                    "title": pg_lbl,
                    "text": text,
                })

        if not pages_to_export:
            QMessageBox.warning(self, t("notice_title"), "No text has been recognized or transcribed yet.")
            return

        default_title = os.path.splitext(os.path.basename(out_path))[0] or t("export_default_title")
        try:
            if fmt == "md":
                export_notes_to_markdown(
                    pages_to_export, out_path, document_title=default_title, base_direction=base_dir
                )
            elif fmt == "html":
                export_notes_to_html(
                    pages_to_export, out_path, document_title=default_title, base_direction=base_dir
                )
            else:
                export_notes_to_pdf(
                    pages_to_export, out_path, document_title=default_title, base_direction=base_dir
                )
            resp = QMessageBox.question(
                self,
                t("export_success_title"),
                t("export_success_msg", path=out_path),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if resp == QMessageBox.StandardButton.Yes:
                os.startfile(out_path)
        except Exception as e:
            QMessageBox.critical(self, "Export Error", f"Error saving {fmt.upper()} file:\n{e}\n\n{get_support_error_hint()}")

    def auto_sort_pages_by_number(self):
        if len(self.pages) < 2:
            QMessageBox.information(self, t("notice_title"), t("auto_sort_min_pages"))
            return
        if 0 <= self.current_page_idx < len(self.pages):
            self.pages[self.current_page_idx]["edited_text"] = self.editor.get_text()
        active_page_ref = self.pages[self.current_page_idx] if 0 <= self.current_page_idx < len(self.pages) else None
        from core.page_sorter import sort_pages_by_detected_number
        sorted_pages, detected_count = sort_pages_by_detected_number(self.pages)
        if detected_count == 0:
            self.lbl_status.setText(t("auto_sort_none"))
            QMessageBox.information(self, t("notice_title"), t("auto_sort_none"))
            return
        self.pages = sorted_pages
        new_row = 0
        if active_page_ref is not None:
            for idx, pg in enumerate(self.pages):
                if pg is active_page_ref:
                    new_row = idx
                    break
        self._rebuild_sidebar_list(new_row)
        self.save_session_state(immediate=True)
        self.lbl_status.setText(t("auto_sort_done", count=detected_count))

    def export_active_learning_dataset(self):
        if not self.pages:
            QMessageBox.information(self, t("notice_title"), t("dataset_export_empty"))
            return
        if 0 <= self.current_page_idx < len(self.pages):
            self.pages[self.current_page_idx]["edited_text"] = self.editor.get_text()
        out_dir = QFileDialog.getExistingDirectory(
            self, t("dataset_export_title"), _get_windows_documents_dir()
        )
        if not out_dir:
            return
        from core.dataset_exporter import export_corrected_line_crops
        try:
            summary = export_corrected_line_crops(self.pages, out_dir, only_edited=True)
            if summary["exported_lines"] == 0:
                QMessageBox.information(self, t("dataset_export_title"), t("dataset_export_empty"))
                return
            QMessageBox.information(
                self,
                t("export_success_title"),
                t(
                    "dataset_export_done",
                    exported=summary["exported_lines"],
                    skipped=summary["skipped_lines"],
                    out_dir=summary["output_dir"],
                    manifest=summary["manifest_path"],
                ),
            )
        except Exception as e:
            QMessageBox.critical(self, "Export Error", f"Failed to export dataset:\n{e}\n\n{get_support_error_hint()}")

    # =========================================================================
    # Dialogs & Background Update Checks
    # =========================================================================

    def open_dictionary_manager(self):
        from ui.dictionary_dialog import DictionaryManagerDialog
        dlg = DictionaryManagerDialog(self.learning_engine, self)
        dlg.exec()
        self._refresh_profiles_ui()
        self.update_learned_count_badge()

    def open_update_dialog(self, auto_start_install: bool = False):
        from ui.update_dialog import UpdateDialog
        dlg = UpdateDialog(self, auto_start_install=auto_start_install)
        dlg.exec()

    def _start_startup_update_check(self):
        try:
            from ui.update_dialog import StartupUpdateWorker, CURRENT_VERSION, is_strict_offline_mode
            if is_strict_offline_mode():
                log.info("Strict Air-Gap Mode active: skipping background online update check.")
                return
            log.info(f"Starting background update check (current version: v{CURRENT_VERSION})...")
            self._startup_update_worker = StartupUpdateWorker(CURRENT_VERSION)
            self._startup_update_worker.update_available.connect(self._on_startup_update_found)
            self._startup_update_worker.start()
        except Exception as e:
            log.debug(f"Startup update check skipped: {e}")

    def _on_startup_update_found(self, data: dict):
        version = data.get("version", "")
        if not version:
            return
        self._remote_update_data = data
        if hasattr(self, "update_banner") and self.update_banner:
            self.update_banner.show_update(version, data, lang=get_current_language())
        if hasattr(self, "act_help_updates") and self.act_help_updates:
            self.act_help_updates.setText(
                f"{t('menu_help_check_updates')} (v{version} {t('status_update_available')})"
            )

    def _on_banner_install_clicked(self, data: dict):
        self.open_update_dialog(auto_start_install=True)

    def _on_banner_details_clicked(self, data: dict):
        self.open_update_dialog(auto_start_install=False)

    def open_help_dialog(self, initial_tab: int = 0):
        from ui.help_dialog import HelpTutorialDialog
        dlg = HelpTutorialDialog(self, initial_tab=initial_tab)
        dlg.exec()

    def open_about_dialog(self):
        from ui.about_dialog import AboutDialog
        dlg = AboutDialog(self)
        dlg.exec()

    # =========================================================================
    # Persisted Settings & Theme
    # =========================================================================

    def _load_ui_settings(self):
        try:
            if os.path.exists(SETTINGS_PATH):
                with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
                    cfg = json.load(f)
                self.is_dark_theme = (cfg.get("theme", "light") == "dark")
                self.ocr_engine.set_language_mode(cfg.get("ocr_language", "he+en"))
                self._saved_show_stats = bool(cfg.get("show_editor_stats", False))
                self._saved_high_accuracy = bool(cfg.get("high_accuracy", False))
                self._saved_clean_shadows = bool(cfg.get("clean_shadows", False))
                self._saved_clean_bleedthrough = bool(cfg.get("clean_bleedthrough", False))
                self._saved_auto_crop_desk = bool(cfg.get("auto_crop_desk", True))
                self._saved_handwriting_preset = str(cfg.get("handwriting_preset", "auto") or "auto")
                self._saved_use_local_vlm = bool(cfg.get("use_local_vlm", False))
                self._saved_prefer_digital_pdf = bool(cfg.get("prefer_digital_pdf", True))
        except Exception:
            self.is_dark_theme = False

    def _restore_persisted_toggles(self):
        # Restore Show Stats
        self.act_view_stats.blockSignals(True)
        self.act_view_stats.setChecked(self._saved_show_stats)
        self.act_view_stats.blockSignals(False)
        self.editor.set_stats_visible(self._saved_show_stats)

        # Restore High Accuracy
        self.act_scan_high_acc.blockSignals(True)
        self.act_scan_high_acc.setChecked(self._saved_high_accuracy)
        self.act_scan_high_acc.blockSignals(False)
        self.ocr_engine.set_accuracy_mode(self._saved_high_accuracy)

        # Restore Clean Shadows
        self.act_scan_clean_bg.blockSignals(True)
        self.act_scan_clean_bg.setChecked(self._saved_clean_shadows)
        self.act_scan_clean_bg.blockSignals(False)
        self.ocr_engine.clean_shadows_lines = self._saved_clean_shadows

        # Restore Bleed-Through Cleaner
        self.act_scan_bleedthrough.blockSignals(True)
        self.act_scan_bleedthrough.setChecked(self._saved_clean_bleedthrough)
        self.act_scan_bleedthrough.blockSignals(False)
        self.ocr_engine.clean_bleedthrough = self._saved_clean_bleedthrough

        # Restore Auto-Crop & Flatten Desk
        self.act_scan_auto_crop.blockSignals(True)
        self.act_scan_auto_crop.setChecked(self._saved_auto_crop_desk)
        self.act_scan_auto_crop.blockSignals(False)
        self.ocr_engine.auto_crop_desk = self._saved_auto_crop_desk

        # Restore Handwriting Preset
        active_preset = self.ocr_engine.set_handwriting_preset(self._saved_handwriting_preset)
        for pk, act in self.ocr_preset_actions.items():
            act.blockSignals(True)
            act.setChecked(pk == active_preset)
            act.blockSignals(False)

        # Restore Local Ollama VLM preference (no blocking startup HTTP probe)
        self.act_scan_local_vlm.blockSignals(True)
        self.act_scan_local_vlm.setChecked(self._saved_use_local_vlm)
        self.act_scan_local_vlm.blockSignals(False)
        self.ocr_engine.use_local_vlm = self._saved_use_local_vlm

        # Restore Digital PDF fast-extract preference
        self.act_scan_digital_pdf.blockSignals(True)
        self.act_scan_digital_pdf.setChecked(self._saved_prefer_digital_pdf)
        self.act_scan_digital_pdf.blockSignals(False)
        self.ocr_engine.prefer_digital_pdf = self._saved_prefer_digital_pdf

        # Restore Editor RTL/LTR direction for persisted OCR language
        self.editor.set_text_direction(ltr=(self.ocr_engine.language_mode == "en"))

    def _persist_ui_setting(self, key: str, value: Any):
        try:
            cfg = {}
            if os.path.exists(SETTINGS_PATH):
                try:
                    with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
                        cfg = json.load(f)
                except Exception:
                    cfg = {}
            cfg[key] = value
            _atomic_write_json(SETTINGS_PATH, cfg)
        except Exception:
            pass

    def toggle_stats_bar(self, checked: bool):
        if hasattr(self, "editor"):
            self.editor.set_stats_visible(checked)
        self._persist_ui_setting("show_editor_stats", bool(checked))

    def toggle_theme(self):
        self.is_dark_theme = not self.is_dark_theme
        self._persist_ui_setting("theme", "dark" if self.is_dark_theme else "light")
        self.apply_theme()

    def apply_theme(self):
        if self.is_dark_theme:
            self.setStyleSheet(DARK_THEME)
            self.btn_theme.setText("☀")
            self.btn_theme.setToolTip(t("btn_theme_to_light"))
        else:
            self.setStyleSheet(LIGHT_THEME)
            self.btn_theme.setText("🌙")
            self.btn_theme.setToolTip(t("btn_theme_to_dark"))

        if hasattr(self, "update_banner") and self.update_banner:
            self.update_banner.apply_theme("dark" if self.is_dark_theme else "light")

    def center_on_screen(self):
        try:
            screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
            if screen:
                geo = screen.availableGeometry()
                x = geo.x() + (geo.width() - self.width()) // 2
                y = geo.y() + (geo.height() - self.height()) // 2
                self.move(x, y)
        except Exception:
            pass

    def _on_viewer_line_clicked(self, line_num: int):
        if hasattr(self, "editor"):
            self.editor.go_to_line(line_num)

    def _on_editor_line_focused(self, line_num: int):
        if hasattr(self, "viewer"):
            self.viewer.highlight_line(line_num)

    def _start_model_prewarm(self):
        try:
            self._prewarm_worker = ModelPreWarmWorker(self.ocr_engine)
            self._prewarm_worker.start()
        except Exception as e:
            log.debug(f"Pre-warm launch note: {e}")

    def _update_page_list_items(self):
        for idx, p in enumerate(self.pages):
            cur_status = p.get("status", "")
            has_scan = bool((p.get("raw_text") or "").strip() or (p.get("post_ocr_text") or "").strip())
            edited = (p.get("edited_text") or "").strip()
            baseline = self._page_baseline_text(p).strip()
            if cur_status == t("page_status_processing"):
                status_text = "⏳ " + t("page_status_processing")
            elif cur_status == t("page_status_error"):
                status_text = "❌ " + t("page_status_error")
            elif cur_status == t("page_status_ready") or not has_scan:
                status_text = "⚪ " + t("page_status_ready")
            elif edited != baseline:
                status_text = "🟠 " + t("page_status_pending")
            else:
                status_text = "🟢 " + t("page_status_scanned")

            item = self.list_pages.item(idx)
            if item:
                item.setText(f"{p['filename']}\n{status_text}")

    # =========================================================================
    # Debounced Atomic Session Persistence & Recovery
    # =========================================================================

    def save_session_state(self, immediate: bool = False):
        if immediate:
            self._session_save_timer.stop()
            self._save_session_state_now()
        else:
            self._session_save_timer.start()

    def _save_session_state_now(self):
        try:
            if not self.pages:
                if os.path.exists(SESSION_PATH):
                    os.remove(SESSION_PATH)
                return

            if 0 <= self.current_page_idx < len(self.pages):
                self.pages[self.current_page_idx]["edited_text"] = self.editor.get_text()

            valid_pages = []
            for p in self.pages:
                if os.path.exists(p.get("path", "")):
                    valid_pages.append({
                        "path": p["path"],
                        "filename": p["filename"],
                        "rotation": p.get("rotation", 0),
                        "raw_text": p.get("raw_text", ""),
                        "post_ocr_text": p.get("post_ocr_text", ""),
                        "edited_text": p.get("edited_text", ""),
                        "last_learned_text": p.get("last_learned_text", ""),
                        "applied_rules": p.get("applied_rules", []),
                        "status": p.get("status", ""),
                        "lines_boxes": p.get("lines_boxes", []),
                    })

            if not valid_pages:
                if os.path.exists(SESSION_PATH):
                    os.remove(SESSION_PATH)
                return

            data = {
                "saved_at": datetime.now().isoformat(),
                "app_version": get_app_version(),
                "active_page_idx": max(0, min(self.current_page_idx, len(valid_pages) - 1)),
                "pages": valid_pages,
            }
            _atomic_write_json(SESSION_PATH, data)
        except Exception as e:
            log.debug(f"Session save note: {e}")

    def check_restore_previous_session(self):
        try:
            if not os.path.exists(SESSION_PATH):
                return
            with open(SESSION_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            pages = data.get("pages", [])
            valid_pages = [p for p in pages if os.path.exists(p.get("path", ""))]
            if not valid_pages:
                if os.path.exists(SESSION_PATH):
                    os.remove(SESSION_PATH)
                return

            saved_at = data.get("saved_at", "")
            date_str = saved_at.split("T")[0] if "T" in saved_at else "recently"
            res = QMessageBox.question(
                self,
                t("session_restore_title"),
                t("session_restore_msg", count=len(valid_pages), date=date_str),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if res == QMessageBox.StandardButton.Yes:
                log.info(f"Restoring previous session with {len(valid_pages)} page(s)...")
                for p in valid_pages:
                    p.setdefault("post_ocr_text", p.get("last_learned_text") or p.get("raw_text", ""))
                    p.setdefault("applied_rules", [])
                self.pages = valid_pages
                target_idx = data.get("active_page_idx", 0)
                self._rebuild_sidebar_list(max(0, min(target_idx, len(self.pages) - 1)))
                self._update_learn_button_status(immediate=True)
                cur_ver = get_app_version()
                old_ver = data.get("app_version", "")
                if cur_ver and old_ver != cur_ver:
                    self.lbl_status.setText(
                        t("session_upgrade_hint", old_ver=old_ver or "earlier", new_ver=cur_ver)
                    )
            else:
                if os.path.exists(SESSION_PATH):
                    os.remove(SESSION_PATH)
        except Exception as e:
            log.error(f"Error restoring session: {e}")

    def clear_saved_session(self):
        try:
            if os.path.exists(SESSION_PATH):
                os.remove(SESSION_PATH)
        except Exception:
            pass

    def purge_pdf_cache(self):
        try:
            cache_dir = os.path.join(get_app_data_dir(), "pdf_cache")
            if os.path.exists(cache_dir):
                shutil.rmtree(cache_dir, ignore_errors=True)
                log.info("Purged temporary pdf_cache directory.")
        except Exception as e:
            log.debug(f"pdf_cache cleanup note: {e}")

    def privacy_wipe_session(self):
        res = QMessageBox.question(
            self,
            t("menu_file_privacy"),
            "This will clear all open notebook pages, remove session recovery drafts, and purge temporary cached PDF/split images.\n\n"
            "Your saved handwriting profiles and learned words will NOT be deleted.\n\nContinue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if res != QMessageBox.StandardButton.Yes:
            return

        self.current_page_idx = -1
        self.pages.clear()
        self.list_pages.blockSignals(True)
        self.list_pages.clear()
        self.list_pages.blockSignals(False)
        self.viewer.clear_image()
        self.btn_contrast.setChecked(False)
        self.btn_view_cleaned.setChecked(False)
        self.btn_undo_remove_line.setEnabled(False)
        self.editor.set_text("", "")
        self._update_applied_rules_badge()
        self.clear_saved_session()
        self.purge_pdf_cache()
        try:
            split_dir = os.path.join(get_app_data_dir(), "split_cache")
            if os.path.exists(split_dir):
                shutil.rmtree(split_dir, ignore_errors=True)
        except Exception:
            pass
        self._update_learn_button_status(immediate=True)
        self.lbl_status.setText("Privacy wipe complete. Session & temporary image cache cleared ✓")
        log.info("Privacy wipe executed by user.")

    # =========================================================================
    # Page Reordering & Projects (.ksav)
    # =========================================================================

    def _rebuild_sidebar_list(self, select_idx: int):
        self.list_pages.blockSignals(True)
        self.list_pages.clear()
        for p in self.pages:
            item = QListWidgetItem()
            item.setText(f"{p['filename']}\n{p.get('status', t('page_status_ready'))}")
            try:
                pix = QPixmap(p["path"])
                if not pix.isNull():
                    thumb = pix.scaled(
                        64, 64,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                    item.setIcon(QIcon(thumb))
            except Exception:
                pass
            self.list_pages.addItem(item)
        self.list_pages.blockSignals(False)
        self._update_page_list_items()
        if 0 <= select_idx < len(self.pages):
            self.current_page_idx = -1
            self.list_pages.setCurrentRow(select_idx)
            self.on_page_selected(select_idx)

    def move_page_up(self):
        row = self.list_pages.currentRow()
        if row <= 0 or row >= len(self.pages):
            return
        if 0 <= self.current_page_idx < len(self.pages):
            self.pages[self.current_page_idx]["edited_text"] = self.editor.get_text()
        self.pages[row - 1], self.pages[row] = self.pages[row], self.pages[row - 1]
        self._rebuild_sidebar_list(row - 1)
        self.save_session_state(immediate=True)

    def move_page_down(self):
        row = self.list_pages.currentRow()
        if row < 0 or row >= len(self.pages) - 1:
            return
        if 0 <= self.current_page_idx < len(self.pages):
            self.pages[self.current_page_idx]["edited_text"] = self.editor.get_text()
        self.pages[row + 1], self.pages[row] = self.pages[row], self.pages[row + 1]
        self._rebuild_sidebar_list(row + 1)
        self.save_session_state(immediate=True)

    def _on_pages_reordered(self, parent, start, end, destination, dest_row):
        if not (0 <= start < len(self.pages)):
            return
        if 0 <= self.current_page_idx < len(self.pages):
            self.pages[self.current_page_idx]["edited_text"] = self.editor.get_text()
        moved_item = self.pages.pop(start)
        insert_idx = dest_row if dest_row <= start else dest_row - 1
        insert_idx = max(0, min(insert_idx, len(self.pages)))
        self.pages.insert(insert_idx, moved_item)
        cur_row = self.list_pages.currentRow()
        self.current_page_idx = cur_row if 0 <= cur_row < len(self.pages) else insert_idx
        self._update_page_list_items()
        self.save_session_state(immediate=True)

    def save_notebook_project(self):
        if not self.pages:
            QMessageBox.information(self, t("notice_title"), "Please attach pages before saving a notebook project.")
            return
        if 0 <= self.current_page_idx < len(self.pages):
            self.pages[self.current_page_idx]["edited_text"] = self.editor.get_text()

        docs_dir = _get_windows_documents_dir()
        default_path = os.path.join(docs_dir, "My_Torah_Notebook.ksav")
        out_path, _ = QFileDialog.getSaveFileName(
            self, "Save Notebook Project", default_path, "Ohr HaKsav Notebook Project (*.ksav);;All Files (*)"
        )
        if not out_path:
            return
        if not out_path.lower().endswith(".ksav"):
            out_path += ".ksav"

        try:
            proj_data = {
                "format": "ohr_haksav_project_v1",
                "saved_at": datetime.now().isoformat(),
                "active_page_idx": max(0, self.current_page_idx),
                "profile_id": self.learning_engine.get_active_profile_id(),
                "pages": self.pages,
            }
            _atomic_write_json(out_path, proj_data)
            self.lbl_status.setText(f"Saved notebook project ({len(self.pages)} pages) to {os.path.basename(out_path)} ✓")
            log.info(f"Saved .ksav project to {out_path} ({len(self.pages)} pages).")
        except Exception as e:
            QMessageBox.critical(self, "Save Project Error", f"Failed to save project:\n{e}\n\n{get_support_error_hint()}")

    def open_notebook_project(self):
        docs_dir = _get_windows_documents_dir()
        in_path, _ = QFileDialog.getOpenFileName(
            self, "Open Notebook Project", docs_dir, "Ohr HaKsav Notebook Project (*.ksav);;All Files (*)"
        )
        if not in_path:
            return
        try:
            with open(in_path, "r", encoding="utf-8") as f:
                proj_data = json.load(f)
            loaded_pages = proj_data.get("pages", [])
            valid_pages = [p for p in loaded_pages if os.path.exists(p.get("path", ""))]
            missing = len(loaded_pages) - len(valid_pages)
            if not valid_pages:
                QMessageBox.warning(
                    self,
                    "Project Open Warning",
                    "None of the original page images referenced by this project were found on disk.",
                )
                return

            for p in valid_pages:
                p.setdefault("post_ocr_text", p.get("last_learned_text") or p.get("raw_text", ""))
                p.setdefault("applied_rules", [])

            self.pages = valid_pages
            target_idx = min(proj_data.get("active_page_idx", 0), len(self.pages) - 1)
            self._rebuild_sidebar_list(max(0, target_idx))
            self._update_learn_button_status(immediate=True)
            self.save_session_state(immediate=True)

            # Offer to switch to the project's saved handwriting profile if it exists & differs
            saved_pid = proj_data.get("profile_id")
            if saved_pid and saved_pid != self.learning_engine.get_active_profile_id():
                profiles = {p["id"]: p["name"] for p in self.learning_engine.list_profiles()}
                if saved_pid in profiles:
                    reply = QMessageBox.question(
                        self,
                        t("project_profile_prompt_title"),
                        t("project_profile_prompt_msg", profile=profiles[saved_pid]),
                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                        QMessageBox.StandardButton.Yes,
                    )
                    if reply == QMessageBox.StandardButton.Yes:
                        self._switch_profile(saved_pid)

            msg = f"Loaded notebook project '{os.path.basename(in_path)}' ({len(valid_pages)} pages) ✓"
            if missing > 0:
                msg += f" ({missing} missing image file(s) skipped)"
            self.lbl_status.setText(msg)
            log.info(msg)
        except Exception as e:
            QMessageBox.critical(self, "Open Project Error", f"Failed to open notebook project:\n{e}\n\n{get_support_error_hint()}")

    # =========================================================================
    # ROI Lasso Region Scan & Two-Page Spread Split
    # =========================================================================

    def _toggle_region_selection(self, checked: bool):
        if checked:
            self.start_region_selection()
        else:
            self.viewer.set_selection_mode(False)

    def start_region_selection(self):
        if self.current_page_idx < 0 or self.current_page_idx >= len(self.pages):
            self.btn_scan_region.setChecked(False)
            QMessageBox.information(self, t("notice_title"), "Please select a notebook page first.")
            return
        if hasattr(self, "btn_view_cleaned") and self.btn_view_cleaned.isChecked():
            self.btn_scan_region.setChecked(False)
            self.lbl_status.setText("Turn off Cleaned preview before selecting a region to scan.")
            return
        if self._is_any_scan_running():
            self.btn_scan_region.setChecked(False)
            self.lbl_status.setText("Another scan is currently running — please wait or cancel it first.")
            return
        self.viewer.set_selection_mode(True)
        self.lbl_status.setText(
            "✂ Draw a box on the page image around a margin note or paragraph to scan (Esc to cancel)..."
        )

    def _on_region_selected(self, box: tuple):
        if self.current_page_idx < 0 or self.current_page_idx >= len(self.pages):
            return
        # Guard against concurrent OCR workers
        if self._is_any_scan_running():
            self.lbl_status.setText("A scan is already in progress. Please wait or cancel it first.")
            return

        pdata = self.pages[self.current_page_idx]
        self._ocr_cancel_event = threading.Event()
        self.btn_cancel_scan.setEnabled(True)
        self._set_scanning_ui(True, indeterminate=True)
        self.lbl_status.setText("✂ Scanning selected region...")

        self._region_worker = RegionOCRWorker(
            self.ocr_engine,
            self.learning_engine,
            pdata["path"],
            pdata.get("rotation", 0),
            box,
            cancel_event=self._ocr_cancel_event,
        )
        self._region_worker.region_completed.connect(self._on_region_ocr_finished)
        self._region_worker.cancelled.connect(self._on_region_ocr_cancelled)
        self._region_worker.error.connect(self._on_region_ocr_error)
        self._region_worker.start()

    def _on_region_ocr_finished(self, text: str, corrections: int):
        self._set_scanning_ui(False)
        self.btn_cancel_scan.setEnabled(True)
        if text.strip():
            cursor = self.editor.text_edit.textCursor()
            prefix = "\n" if self.editor.get_text().strip() else ""
            cursor.insertText(prefix + text.strip() + "\n")
            self.lbl_status.setText(f"✂ Region scanned & inserted ({corrections} learned rules applied) ✓")
            log.info(f"Region OCR succeeded: {len(text.splitlines())} line(s) inserted.")
        else:
            self.lbl_status.setText("✂ No handwriting text detected inside the selected box.")

    def _on_region_ocr_cancelled(self):
        self._set_scanning_ui(False)
        self.btn_cancel_scan.setEnabled(True)
        self.lbl_status.setText(t("status_scan_cancelled"))

    def _on_region_ocr_error(self, err_msg: str):
        self._set_scanning_ui(False)
        self.btn_cancel_scan.setEnabled(True)
        QMessageBox.warning(
            self,
            "Region Scan Error",
            f"Could not scan selected region:\n{err_msg}\n\n{get_support_error_hint()}",
        )

    def split_current_two_page_spread(self):
        if self._is_any_scan_running():
            self.lbl_status.setText("Cannot split pages while a scan is running — please wait or cancel it first.")
            return
        if self.current_page_idx < 0 or self.current_page_idx >= len(self.pages):
            QMessageBox.information(self, t("notice_title"), "Please select an open two-page notebook photo first.")
            return
        pdata = self.pages[self.current_page_idx]
        if (pdata.get("raw_text") or "").strip() or (self.editor.get_text() or "").strip():
            ans = QMessageBox.question(
                self,
                t("spread_confirm_overwrite_title"),
                t("spread_confirm_overwrite_msg"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return
        try:
            with open_image_safe(pdata["path"]) as im:
                pil_img = ImageOps.exif_transpose(im).copy()
            if pdata.get("rotation", 0) % 360 != 0:
                pil_img = pil_img.rotate(-pdata["rotation"], expand=True)

            split_res = self.ocr_engine.detect_and_split_two_page_spread(pil_img, force=True)
            if not split_res:
                QMessageBox.warning(self, "Split Failed", "Could not split this image into two pages.")
                return

            right_img, left_img = split_res
            base = os.path.splitext(pdata["filename"])[0]
            path_hash = _short_path_hash(pdata["path"])
            split_dir = os.path.join(get_app_data_dir(), "split_cache")
            os.makedirs(split_dir, exist_ok=True)
            right_path = os.path.join(split_dir, f"{path_hash}_{base}_1_Right.png")
            left_path = os.path.join(split_dir, f"{path_hash}_{base}_2_Left.png")
            right_img.save(right_path)
            left_img.save(left_path)

            idx = self.current_page_idx
            new_right = {
                "path": right_path,
                "filename": f"{base}_1_Right.png",
                "rotation": 0,
                "raw_text": "",
                "post_ocr_text": "",
                "edited_text": "",
                "last_learned_text": "",
                "applied_rules": [],
                "status": t("page_status_ready"),
                "lines_boxes": [],
            }
            new_left = {
                "path": left_path,
                "filename": f"{base}_2_Left.png",
                "rotation": 0,
                "raw_text": "",
                "post_ocr_text": "",
                "edited_text": "",
                "last_learned_text": "",
                "applied_rules": [],
                "status": t("page_status_ready"),
                "lines_boxes": [],
            }
            self.pages[idx : idx + 1] = [new_right, new_left]
            self._rebuild_sidebar_list(idx)
            self.save_session_state(immediate=True)
            self.lbl_status.setText("📖 Split spread into Right Page → Left Page (Hebrew order) ✓")
            log.info(f"Split two-page spread '{pdata['filename']}' into Right and Left pages.")
        except Exception as e:
            QMessageBox.critical(self, "Split Spread Error", f"Failed to split two-page spread:\n{e}\n\n{get_support_error_hint()}")

    # =========================================================================
    # OCR Toggles, Language Switching & Whole-Notebook Replace
    # =========================================================================

    def _toggle_high_accuracy(self, checked: bool):
        self.ocr_engine.set_accuracy_mode(checked)
        self._persist_ui_setting("high_accuracy", bool(checked))
        mode_str = "High-Accuracy (Beam Search)" if checked else "Fast (Greedy)"
        self.lbl_status.setText(f"OCR Decoding Mode set to: {mode_str}")
        log.info(f"OCR accuracy mode changed to: {mode_str}")

    def _toggle_clean_shadows(self, checked: bool):
        self.ocr_engine.clean_shadows_lines = bool(checked)
        self._persist_ui_setting("clean_shadows", bool(checked))
        state = "Enabled" if checked else "Disabled"
        self.lbl_status.setText(f"Shadow Removal & Pale Blue Ruled-Line Suppression: {state}")
        log.info(f"Shadow & ruled-line suppression: {state}")

    def _toggle_clean_bleedthrough(self, checked: bool):
        self.ocr_engine.clean_bleedthrough = bool(checked)
        self._persist_ui_setting("clean_bleedthrough", bool(checked))
        state = "Enabled" if checked else "Disabled"
        self.lbl_status.setText(f"Bleed-Through Cleaner (Thin Paper): {state}")
        log.info(f"Bleed-through cleaner: {state}")

    def _toggle_auto_crop_desk(self, checked: bool):
        self.ocr_engine.auto_crop_desk = bool(checked)
        self._persist_ui_setting("auto_crop_desk", bool(checked))
        state = "Enabled" if checked else "Disabled"
        self.lbl_status.setText(f"Auto-Crop & Flatten Desk: {state}")
        log.info(f"Auto-crop desk flatten: {state}")

    def _toggle_local_vlm(self, checked: bool):
        if checked:
            from core.local_vlm import is_local_vlm_available
            if not is_local_vlm_available():
                self.act_scan_local_vlm.blockSignals(True)
                self.act_scan_local_vlm.setChecked(False)
                self.act_scan_local_vlm.blockSignals(False)
                self.ocr_engine.use_local_vlm = False
                self._persist_ui_setting("use_local_vlm", False)
                QMessageBox.information(
                    self,
                    t("local_vlm_unavailable_title"),
                    t("local_vlm_unavailable_msg"),
                )
                return
        self.ocr_engine.use_local_vlm = bool(checked)
        self._persist_ui_setting("use_local_vlm", bool(checked))
        state = "Enabled (loopback-only)" if checked else "Disabled"
        self.lbl_status.setText(f"Local Ollama VLM Refinement: {state}")
        log.info(f"Local Ollama VLM refinement: {state}")

    def _update_ocr_mode_button(self):
        if not hasattr(self, "btn_ocr_mode"):
            return
        mode = getattr(self.ocr_engine, "language_mode", "he+en")
        preset = getattr(self.ocr_engine, "handwriting_preset", "auto")
        lang_short = {
            "he+en": t("ocr_mode_short_he_en"),
            "he": t("ocr_mode_short_he"),
            "en": t("ocr_mode_short_en"),
        }.get(mode, t("ocr_mode_short_he_en"))
        if preset and preset != "auto":
            preset_lbl = t(f"preset_{preset}").split("(", 1)[0].strip()
            if len(preset_lbl) > 16:
                preset_lbl = preset_lbl[:15].rstrip() + "…"
            self.btn_ocr_mode.setText(f"🌐 {lang_short} · {preset_lbl} ▾")
        else:
            self.btn_ocr_mode.setText(f"🌐 {lang_short} ▾")

    def _set_handwriting_preset(self, preset_key: str):
        active = self.ocr_engine.set_handwriting_preset(preset_key)
        for pk, act in self.ocr_preset_actions.items():
            act.blockSignals(True)
            act.setChecked(pk == active)
            act.blockSignals(False)
        if active in ("typed_en", "en_print", "en_cursive") and hasattr(self, "editor"):
            self.editor.set_text_direction(ltr=True)
        elif active in ("typed_he", "sefer_rashi_niqqud", "he_cursive", "he_block") and hasattr(self, "editor"):
            self.editor.set_text_direction(ltr=False)
        self._update_ocr_mode_button()
        self._persist_ui_setting("handwriting_preset", active)
        self.lbl_status.setText(f"{t('menu_scan_preset')}: {t(f'preset_{active}')}")
        log.info(f"Handwriting/text preset changed to: {active}")

    def _toggle_prefer_digital_pdf(self, checked: bool):
        self.ocr_engine.prefer_digital_pdf = bool(checked)
        self._persist_ui_setting("prefer_digital_pdf", bool(checked))
        state = "Enabled" if checked else "Disabled"
        self.lbl_status.setText(f"{t('menu_scan_digital_pdf')}: {state}")
        log.info(f"Fast-extract digital PDFs: {state}")

    def _set_ocr_language(self, mode: str):
        active = self.ocr_engine.set_language_mode(mode)
        if hasattr(self, "ocr_lang_actions"):
            for k, act in self.ocr_lang_actions.items():
                act.blockSignals(True)
                act.setChecked(k == active)
                act.blockSignals(False)
        if hasattr(self, "combo_ocr_lang"):
            idx = self.combo_ocr_lang.findData(active)
            if idx >= 0 and self.combo_ocr_lang.currentIndex() != idx:
                self.combo_ocr_lang.blockSignals(True)
                self.combo_ocr_lang.setCurrentIndex(idx)
                self.combo_ocr_lang.blockSignals(False)

        # Auto-switch editor direction: English-only -> LTR, Hebrew / Mixed -> RTL!
        if hasattr(self, "editor"):
            self.editor.set_text_direction(ltr=(active == "en"))

        self._update_ocr_mode_button()
        label_map = {
            "he": t("ocr_lang_he"),
            "he+en": t("ocr_lang_he_en"),
            "en": t("ocr_lang_en"),
        }
        if hasattr(self, "lbl_status"):
            self.lbl_status.setText(f"{t('menu_ocr_lang')}: {label_map.get(active, active)}")
        log.info(f"OCR language mode changed to: {active}")
        self._persist_ui_setting("ocr_language", active)

    def _replace_all_across_notebook(self, query: str, repl: str):
        if not query or not self.pages:
            return
        if 0 <= self.current_page_idx < len(self.pages):
            self.pages[self.current_page_idx]["edited_text"] = self.editor.get_text()

        total_replacements = 0
        pages_affected = 0
        for p in self.pages:
            txt = p.get("edited_text", "")
            cnt = txt.count(query)
            if cnt > 0:
                p["edited_text"] = txt.replace(query, repl)
                total_replacements += cnt
                pages_affected += 1

        if 0 <= self.current_page_idx < len(self.pages):
            pdata = self.pages[self.current_page_idx]
            boxes = pdata.get("lines_boxes", [])
            confs, langs = self._line_confs_and_langs(boxes)
            self.editor.update_text_preserving_undo(pdata["edited_text"], self._page_baseline_text(pdata), confidences=confs, langs=langs)

        self._update_learn_button_status(immediate=True)
        self._update_page_list_items()
        self.save_session_state(immediate=True)
        self.lbl_status.setText(
            f"Replaced {total_replacements} occurrence(s) of '{query}' across {pages_affected} page(s) ✓"
        )
        QMessageBox.information(
            self,
            t("btn_replace_notebook"),
            f"Replaced {total_replacements} occurrence(s) of '{query}' with '{repl}' across {pages_affected} page(s)!",
        )

    # =========================================================================
    # Clean Shutdown & Cooperative Worker Cancellation
    # =========================================================================

    def closeEvent(self, event):
        log.info("Application close requested. Verifying unsaved changes and learning state...")

        if 0 <= self.current_page_idx < len(self.pages):
            self.pages[self.current_page_idx]["edited_text"] = self.editor.get_text()

        pending = self.get_pages_with_unlearned_edits()
        if pending and self._extract_pending_candidates(pending):
            res = self.learn_all_corrections(silent=False, allow_skip=True)
            if res < 0:
                log.info("User cancelled application close from learning review dialog.")
                event.ignore()
                return

        # Flush debounced session timer immediately before exiting
        self.save_session_state(immediate=True)

        # Signal cooperative cancellation on all background threads (never no-op .quit()!)
        self._batch_scanning = False
        self._ocr_cancel_event.set()
        for worker in (
            self.active_worker,
            self._region_worker,
            self._import_worker,
            self._preview_worker,
            self._startup_update_worker,
            self._prewarm_worker,
            *self._retired_workers,
        ):
            if worker is not None and worker.isRunning():
                try:
                    worker.requestInterruption()
                    worker.wait(1500)
                except Exception:
                    pass
        self._retired_workers.clear()

        try:
            if hasattr(self, "learning_engine") and self.learning_engine is not None:
                self.learning_engine.close()
        except Exception:
            pass

        log.info("Ohr HaKsav shutdown complete. Exiting.")
        event.accept()

    # =========================================================================
    # Hardened Windows Start Menu Shortcut Repair
    # =========================================================================

    def repair_start_menu_shortcut(self):
        if sys.platform != "win32":
            return

        if getattr(sys, "frozen", False):
            exe_path = sys.executable
            ico_path = os.path.join(os.path.dirname(exe_path), "_internal", "assets", "ohr_haksav.ico")
            if not os.path.exists(ico_path):
                ico_path = exe_path
        else:
            installed_exe = os.path.join(
                os.environ.get("LOCALAPPDATA", os.path.expanduser("~")),
                "Programs", "Ohr HaKsav", "OhrHaKsav.exe",
            )
            exe_path = installed_exe if os.path.exists(installed_exe) else sys.executable
            ico_path = exe_path

        common_sm = os.path.join(
            os.environ.get("PROGRAMDATA", r"C:\ProgramData"),
            r"Microsoft\Windows\Start Menu\Programs",
        )
        lnk_path = os.path.join(common_sm, "Ohr HaKsav.lnk")

        reply = QMessageBox.question(
            self,
            t("menu_help_repair_start_menu"),
            "On Windows 11 domain PCs with Folder Redirection, Windows ignores Start Menu shortcuts stored on network shares.\n\n"
            f"Ohr HaKsav can place a local shortcut in:\n{lnk_path}\n\n"
            "Windows will show a quick Administrator (UAC) confirmation so Start Menu & Search can index Ohr HaKsav immediately.\n\n"
            "Proceed now?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        try:
            import winreg
            with winreg.CreateKey(
                winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\App Paths\OhrHaKsav.exe"
            ) as key:
                winreg.SetValueEx(key, "", 0, winreg.REG_SZ, exe_path)
                winreg.SetValueEx(key, "Path", 0, winreg.REG_SZ, os.path.dirname(exe_path))
        except Exception:
            pass

        import ctypes
        fd, ps_script = tempfile.mkstemp(suffix=".ps1", prefix="ohr_haksav_sm_")
        lnk_esc = lnk_path.replace("'", "''")
        target_esc = exe_path.replace("'", "''")
        dir_esc = os.path.dirname(exe_path).replace("'", "''")
        ico_esc = ico_path.replace("'", "''")
        ps_esc = ps_script.replace("'", "''")

        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(
                "$ws = New-Object -ComObject WScript.Shell\n"
                f"$s = $ws.CreateShortcut('{lnk_esc}')\n"
                f"$s.TargetPath = '{target_esc}'\n"
                f"$s.WorkingDirectory = '{dir_esc}'\n"
                f"$s.IconLocation = '{ico_esc}'\n"
                "$s.Description = 'Ohr HaKsav - Offline Torah Notes OCR Studio'\n"
                "$s.Save()\n"
                f"Remove-Item -Path '{ps_esc}' -Force -ErrorAction SilentlyContinue\n"
            )

        ret = ctypes.windll.shell32.ShellExecuteW(
            None,
            "runas",
            "powershell.exe",
            f'-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "{ps_script}"',
            None,
            0,
        )
        if ret > 32:
            for _ in range(25):
                if os.path.exists(lnk_path):
                    break
                time.sleep(0.2)
        else:
            try:
                if os.path.exists(ps_script):
                    os.remove(ps_script)
            except Exception:
                pass

        if os.path.exists(lnk_path):
            QMessageBox.information(
                self,
                "Start Menu Shortcut Added ✓",
                "Ohr HaKsav has been added to your local Windows 11 Start Menu!\n\n"
                "Open Start Menu → All Apps → O → Ohr HaKsav (or type 'Ohr HaKsav' in Start Search).",
            )
        else:
            QMessageBox.warning(
                self,
                "Shortcut Not Created",
                "The Start Menu shortcut could not be created (the Administrator prompt may have been cancelled).\n\n"
                "You can retry anytime under Help → Add / Repair Windows Start Menu Shortcut.",
            )
