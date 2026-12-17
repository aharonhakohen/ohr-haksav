# -*- coding: utf-8 -*-
"""Regression tests covering partial-document OCR completeness, AI/BiDi upgrades, data integrity, and Desktop UX parity."""

from __future__ import annotations

import inspect
import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

import cv2
import docx
import numpy as np
from docx.oxml.ns import qn
from PIL import Image

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.bilingual_ocr import (
    EnglishRecognizer,
    _clean_english_output,
    _select_best_english_beam,
    score_english_hypothesis,
)
from core.docx_exporter import _split_bidi_runs, export_notes_to_docx
from core.hebocr.page.segment import segment_page
from core.hebocr.wordlm import WordUnigramLM
from core.learning_engine import LearningEngine
from core.local_vlm import is_local_loopback_url
from core.ocr_engine import OCREngine
from core.resources import get_app_data_dir
from core.rule_engine import (
    CompiledRuleApplier,
    SAFE_COMMON_HEBREW,
    get_domain_torah_vocab,
    resolve_cursive_swap,
)
from web.rules import StatelessLearningEngine


def test_desk_crop_preserves_half_shadowed_and_text_margins():
    """Half-shadowed desk photos and shadowed margins containing handwriting must never be cropped away."""
    eng = OCREngine.__new__(OCREngine)

    # 1. Page on dark desk whose bottom 45% is in shadow (65) while top half is bright (235)
    img1 = np.full((1200, 900, 3), 20, dtype=np.uint8)
    img1[120:650, 120:780] = 235
    img1[650:1080, 120:780] = 65
    for y in range(160, 1040, 50):
        cv2.line(img1, (160, y), (740, y), (15, 15, 15), 4)
    cropped1, _ = eng.crop_document_if_desk_with_map(Image.fromarray(img1))
    assert cropped1.size[1] >= 900, f"Shadowed bottom half was cropped away: {cropped1.size}"

    # 2. Bottom 15% shadowed paper still containing handwriting lines must NOT trigger single-edge trim
    img2 = np.full((1000, 800, 3), 220, dtype=np.uint8)
    img2[850:, :] = 105
    for y in range(100, 960, 50):
        cv2.line(img2, (80, y), (720, y), (15, 15, 15), 4)
    cropped2, meta2 = eng.crop_document_if_desk_with_map(Image.fromarray(img2))
    assert meta2["mode"] == "identity"
    assert cropped2.size == (800, 1000)


def test_segment_page_keeps_jagged_indented_welded_paragraphs():
    """Welded multi-line paragraphs with wide variation in line length (pyramid / indented) must not be dropped."""
    page = np.full((1000, 800), 255, dtype=np.uint8)
    for idx in range(9):
        y = 150 + idx * 42
        x0 = 80 if idx == 0 else 540
        for gx in range(x0, 720, 18):
            cv2.ellipse(page, (gx, y), (5, 8), 10, 0, 360, 0, 2)
        if idx < 8:
            cv2.line(page, (640, y + 6), (642, y + 36), 0, 2)

    _, boxes, _ = segment_page(Image.fromarray(page))
    assert len(boxes) == 9, f"Expected all 9 irregular welded lines, got {len(boxes)}"


def test_recognize_region_disables_red_margin_noise_dropping():
    """recognize_region calls recognize_page with filter_margin_noise=False so margin notes survive."""
    called = {}

    class _StubEngine(OCREngine):
        def recognize_page(self, image_or_path, **kwargs):
            called.update(kwargs)
            return {"lines": [{"index": 0, "text": "הגהה", "raw_text": "הגהה", "confidence": 0.9, "box": {"x": 0, "y": 0, "w": 40, "h": 20}, "language": "he"}], "full_text": "הגהה", "corrections_applied": 0}

    eng = _StubEngine.__new__(_StubEngine)
    img = Image.new("RGB", (300, 300), "white")
    res = eng.recognize_region(img, (10, 10, 80, 60))
    assert called.get("filter_margin_noise") is False
    assert res["full_text"] == "הגהה"


def test_bidirectional_cursive_swaps_and_writer_confusions():
    """Bidirectional cursive swaps and writer-specific char_confusions fix real typos while keeping valid Hebrew safe."""
    # Reverse swaps (ר->ד, כ->ב) against Torah targets + lexicon frequency
    mock_freq = {"דברי": 5000, "רבנים": 4000, "דבר": 5000}
    fixed = resolve_cursive_swap(
        "רברי",
        known_targets={"דברי"},
        is_common_hebrew_fn=lambda w: w in SAFE_COMMON_HEBREW,
        lexicon_freq_fn=lambda w: mock_freq.get(w, 0),
    )
    assert fixed == "דברי"

    # Learned writer confusion (e.g. writer's צ consistently misread as ע) is learned, applied & undone cleanly
    with tempfile.TemporaryDirectory() as td:
        le = LearningEngine(app_dir=td)
        try:
            le.commit_corrections([("עדיק", "צדיק"), ("עדיק", "צדיק")], page_name="p1", raw_text="עדיק", corrected_text="צדיק")
            swaps = le.get_learned_cursive_swaps(min_count=2)
            assert "צ" in swaps.get("ע", ())
            vocab = le.get_profile_vocabulary_words(min_freq=2)
            assert "צדיק" in vocab
        finally:
            le.close()


def test_torah_domain_wordlm_and_web_vocab_parity():
    """WordUnigramLM handles gershayim abbreviations cleanly and Web StatelessLearningEngine feeds WordLM."""
    lm = WordUnigramLM()
    domain = get_domain_torah_vocab()
    lm.boost_words(domain, boost_factor=200, replace=False)
    lm._applied_boosts.clear()
    assert lm.bonus('רש"י') > 0.0
    assert lm.bonus('נפק"מ') > 0.0
    assert lm.bonus("תיובתא") > 0.0

    # Web StatelessLearningEngine tracks _cache_version and atomic gershayim vocab for WordLM
    web_le = StatelessLearningEngine([{"raw_text": "רשי", "corrected_text": 'רש"י גמרא', "count": 3, "is_active": True}])
    assert hasattr(web_le, "_cache_version")
    vocab = web_le.get_profile_vocabulary_words(min_freq=1)
    assert vocab.get('רש"י') == 3
    assert vocab.get("גמרא") == 3


def test_docx_bidi_parentheses_and_english_export_labels(tmp_path):
    """Balanced parentheses stay attached to English runs and pure-English DOCX uses LTR + English labels."""
    runs = _split_bidi_runs("ראה Rashi (p. 24a) שם")
    assert runs == [("ראה ", True), ("Rashi (p. 24a)", False), (" שם", True)]

    out_en = tmp_path / "en_notes.docx"
    export_notes_to_docx(
        pages=[{"page_num": 1, "text": "See Rashi on Bava Kama 24a."}],
        output_path=str(out_en),
        document_title="Shiur Notes",
        author_name="Notes by Student",
        include_page_headers=True,
    )
    doc = docx.Document(str(out_en))
    assert doc.sections[0]._sectPr.find(qn("w:bidi")).get(qn("w:val")) == "0"
    all_text = "\n".join(p.text for p in doc.paragraphs)
    assert "[Page 1]" in all_text
    assert "עמוד" not in all_text and "דף" not in all_text


def test_learning_engine_integrity_stacked_disable_undo_case_and_migrations(tmp_path):
    """Fixes stacked-profile disable bypass, undo snapshot restoration, case preservation, and legacy migrations."""
    # 1. Stacked profile suppression & exact snapshot undo & vocab decrement & case sensitivity
    with tempfile.TemporaryDirectory() as td:
        le = LearningEngine(app_dir=td)
        try:
            p1 = le.get_active_profile_id()
            p2 = le.create_profile("Rav B")
            le.set_active_profile(p2)
            le.commit_corrections([("שלים", "שלום")])

            le.set_active_profile(p1)
            le.set_enabled_profiles([p1, p2])
            le.add_or_update_replacement("שלים", "שלום")
            le.disable_rule_by_raw("שלים")
            assert le.apply_corrections("שלים")[0] == "שלים"

            # Overwrite + Undo restores prior rule & reverts vocabulary back to exact prior frequency
            le.commit_corrections([("אבג", 'רש"י')], page_name="p1", raw_text="אבג", corrected_text='אמר רש"י')
            before_vocab = le.get_profile_vocabulary_words().get("קלונימוס", 0)
            le.commit_corrections([("אבג", "קלונימוס")], page_name="p2", raw_text="אבג", corrected_text="אמר קלונימוס")
            assert le.get_profile_vocabulary_words().get("קלונימוס", 0) == before_vocab + 1
            undo = le.undo_last_learn()
            assert undo["undone"] >= 1
            rules = {r["raw_text"]: r for r in le.get_all_replacements(active_only=False)}
            assert rules["אבג"]["corrected_text"] == 'רש"י'
            assert le.get_profile_vocabulary_words().get("קלונימוס", 0) == before_vocab

            # Case preservation ('in' vs 'In')
            le.add_or_update_replacement("in", "In")
            le.add_or_update_replacement("In", "into")
            assert le.apply_corrections("in", line_lang="en")[0] == "In"
            assert le.apply_corrections("In", line_lang="en")[0] == "into"
        finally:
            le.close()

    # 2. Automatic schema migration from pre-v1.6 COLLATE NOCASE DB + deactivation of untouched harmful legacy defaults
    old_db = tmp_path / "legacy_nocase.db"
    conn = sqlite3.connect(str(old_db))
    conn.execute(
        "CREATE TABLE replacements (id INTEGER PRIMARY KEY AUTOINCREMENT, raw_text TEXT UNIQUE COLLATE NOCASE, "
        "corrected_text TEXT NOT NULL, count INTEGER DEFAULT 1, is_active INTEGER DEFAULT 1, created_at TEXT, updated_at TEXT)"
    )
    ts = "2026-10-01T12:00:00"
    conn.execute(
        "INSERT INTO replacements (raw_text, corrected_text, count, is_active, created_at, updated_at) VALUES (?, ?, 1, 1, ?, ?)",
        ("ראש", 'רא"ש', ts, ts),
    )
    conn.execute(
        "INSERT INTO replacements (raw_text, corrected_text, count, is_active, created_at, updated_at) VALUES (?, ?, 4, 1, ?, ?)",
        ("myword", "MyWord", ts, ts),
    )
    conn.commit()
    conn.close()

    le_mig = LearningEngine(db_path=str(old_db))
    try:
        rows = {r["raw_text"]: r for r in le_mig.get_all_replacements(active_only=False)}
        assert rows["ראש"]["is_active"] is False
        assert rows["myword"]["is_active"] is True
        le_mig.add_or_update_replacement("myword2", "targetA")
        le_mig.add_or_update_replacement("Myword2", "targetB")
        assert le_mig.apply_corrections("myword2", line_lang="en")[0] == "targetA"
        assert le_mig.apply_corrections("Myword2", line_lang="en")[0] == "targetB"
    finally:
        le_mig.close()


def test_ksav_kooker_profile_migration_and_offline_and_english_fixes(monkeypatch, tmp_path):
    """Legacy KsavKooker data migrates cleanly, strict offline keys stay unified, and short English words survive."""
    # 1. Legacy APPDATA\KsavKooker migration via core.resources.get_app_data_dir()
    fake_appdata = tmp_path / "Roaming"
    old_dir = fake_appdata / "KsavKooker"
    (old_dir / "profiles").mkdir(parents=True)
    (old_dir / "profiles_config.json").write_text(json.dumps({"active_profile": "default", "profiles": {}}), encoding="utf-8")
    (old_dir / "profiles" / "default.db").write_bytes(b"sqlite-placeholder")

    monkeypatch.delenv("OHR_HAKSAV_DATA_DIR", raising=False)
    monkeypatch.delenv("KSAV_KOOKER_DATA_DIR", raising=False)
    monkeypatch.setenv("APPDATA", str(fake_appdata))
    resolved = Path(get_app_data_dir())
    assert resolved == fake_appdata / "OhrHaKsav"
    assert (resolved / "profiles" / "default.db").is_file()

    # 2. English recognizer max_new_tokens >= 128 and short real words survive at low confidence (0.18)
    sig = inspect.signature(EnglishRecognizer.read)
    assert int(sig.parameters["max_new_tokens"].default) >= 128
    assert _clean_english_output("in", 0.20) == ("in", 0.20)
    assert _clean_english_output("g.", 0.18) == ("", 0.0)

    # Expanded offline English lexicon scores newly added irregular & study words
    best, _ = _select_best_english_beam([
        ("The chilren bronght thier hwmework", -0.30),
        ("The children brought their homework", -0.34),
    ])
    assert best == "The children brought their homework"

    # 3. Local VLM strictly permits loopback hosts only
    assert is_local_loopback_url("http://127.0.0.1:11434") is True
    assert is_local_loopback_url("http://localhost:11434") is True
    assert is_local_loopback_url("https://api.example.com/v1") is False

    # 4. Unified offline_only / strict_offline_mode checks
    cfg_dir = fake_appdata / "OhrHaKsav"
    (cfg_dir / "ui_settings.json").write_text(json.dumps({"offline_only": True}), encoding="utf-8")
    from core.bilingual_ocr import _is_strict_offline
    assert _is_strict_offline() is True


def test_desktop_worker_signals_no_qthread_shadowing():
    """OCRWorker and RegionOCRWorker must not shadow QThread.finished (eliminates 150ms batch scan abort race)."""
    from PyQt6.QtCore import QThread
    from ui.main_window import OCRWorker, RegionOCRWorker

    assert "scan_completed" in OCRWorker.__dict__
    assert "finished" not in OCRWorker.__dict__
    assert hasattr(QThread, "finished")
    assert "region_completed" in RegionOCRWorker.__dict__
    assert "finished" not in RegionOCRWorker.__dict__


def test_desktop_ui_ux_parity_offscreen(monkeypatch):
    """Verifies DocumentViewer amber uncertain boxes, undo-preserving editor update, rotation box sync, and line removal."""
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QApplication
    from ui.image_viewer import DocumentViewer
    from ui.main_window import MainWindow
    from ui.text_editor import HebrewTextEditor

    app = QApplication.instance() or QApplication([])

    viewer = DocumentViewer()
    viewer.set_bounding_boxes([
        {"box": {"x": 10, "y": 10, "w": 100, "h": 30}, "confidence": 0.42, "language": "en"},
        {"box": {"x": 10, "y": 50, "w": 100, "h": 30}, "confidence": 0.92, "language": "he"},
    ])
    assert len(viewer.rect_items) == 2
    assert viewer._is_low_conf_meta(viewer.box_metadata[0]) is True
    assert viewer._is_low_conf_meta(viewer.box_metadata[1]) is False

    # Box rotation keeps bounding box geometry aligned across 90/180/270 rotations
    sample_boxes = [{"box": {"x": 10, "y": 20, "w": 100, "h": 30}}]
    MainWindow._rotate_boxes_for_page(sample_boxes, 400, 300, 90)
    assert sample_boxes[0]["box"] == {"x": 250, "y": 10, "w": 30, "h": 100}

    # Editor update preserves Ctrl+Z undo history
    editor = HebrewTextEditor()
    editor.set_text("line one\nline two", "line one\nline two", confidences=[0.40, 0.95], langs=["en", "he"])
    assert editor._low_conf_lines == [0]
    editor.update_text_preserving_undo("line one\nupdated two")
    assert editor.get_text() == "line one\nupdated two"
    editor.text_edit.undo()
    assert editor.get_text() == "line one\nline two"
    viewer.deleteLater()
    editor.deleteLater()
    app.processEvents()
