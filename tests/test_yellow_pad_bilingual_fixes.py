# -*- coding: utf-8 -*-
"""Regression tests for yellow legal-pad bilingual Torah notes OCR fixes:
- Yellow legal-pad paper-relative ruled-line cleaning + edge-clipped binder holes + red margin
- Zero fake column gutters on single-column wide-spaced mixed pages (while keeping genuine 2-col)
- Blank ruled-line / faint grain guard in TrOCR (no Rorschach contrast stretch or sentence hallucinations)
- 3-letter ascending alphabet-run rejection ('a b c')
- Stage 1 inline minority-script protection & Stage 2 balanced word classification
- English-framed mixed-line BiDi reassembly & LTR row ordering with margin list-marker stitching
- Upgraded default-rule incremental sync (preserving user disabled rules & unseeded profiles)
- Camera timestamp filename sorter & millisecond suffix immunity
- Cosmetic high-contrast QPens in DocumentViewer
- resolve_english_model_dir() never nesting inside Mishkefet's HF snapshot cache
"""

from __future__ import annotations

import os
import sqlite3
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.bilingual_ocr import (
    HebrewLexicon,
    _clean_english_output,
    _crop_has_meaningful_ink,
    _is_degenerate_repetition,
    _preprocess_trocr_image,
    _reassemble_bidi_spans,
    recognize_lines_bilingual,
    resolve_english_model_dir,
)
from core.docx_exporter import detect_dominant_direction
from core.hebocr.page.segment import (
    LineBox,
    detect_column_gutters,
    merge_overlapping,
    reading_order,
    segment_page,
)
from core.learning_engine import LearningEngine
from core.ocr_engine import OCREngine
from core.page_sorter import (
    detect_page_number_from_text_or_filename,
    extract_camera_timestamp_key,
    normalize_reverse_camera_batch,
    sort_pages_by_detected_number,
)
from core.rule_engine import DEFAULT_CORRECTIONS


def _get_font(size: int = 28) -> ImageFont.FreeTypeFont:
    for p in (
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\david.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def test_yellow_legal_pad_ruled_lines_cleaned_and_ink_preserved():
    """Paper-relative cleaner removes warm-lit cyan/gray rules on yellow pad while keeping crossing pen ink."""
    arr = np.full((1200, 900, 3), (238, 232, 170), dtype=np.uint8)  # Canary-yellow legal pad
    # Horizontal greenish-blue ruled lines (absolute B-R is strongly negative!)
    rule_ys = list(range(160, 1140, 46))
    for y in rule_ys:
        arr[y : y + 2, :] = (206, 212, 178)
    # Thin vertical red margin line
    arr[:, 126:129] = (205, 115, 110)
    # Edge-clipped crescent binder holes hugging extreme left edge
    cv2.ellipse(arr, (6, 220), (18, 20), 0, 0, 360, (42, 42, 44), -1)
    cv2.ellipse(arr, (6, 620), (18, 20), 0, 0, 360, (42, 42, 44), -1)
    cv2.ellipse(arr, (6, 1020), (18, 20), 0, 0, 360, (42, 42, 44), -1)

    pil = Image.fromarray(arr)
    d = ImageDraw.Draw(pil)
    f = _get_font(28)
    # Margin list numbers + dark handwriting crossing a ruled line
    d.text((78, 260), "1)", fill=(35, 38, 52), font=f)
    d.text((150, 260), "From the pasuk you learn out", fill=(35, 38, 52), font=f)
    d.text((78, 352), "2)", fill=(35, 38, 52), font=f)
    d.text((150, 352), "Even though he didn't bring", fill=(35, 38, 52), font=f)

    eng = OCREngine()
    cleaned, red_x = eng.clean_looseleaf_artifacts(pil)
    c_arr = np.asarray(cleaned)
    assert red_x is not None and 120 <= red_x <= 135

    # Horizontal yellow-pad rule on empty row y=482 (between text) should be lifted close to yellow paper
    orig_dip = float(np.mean(arr[475, 250:700])) - float(np.mean(arr[482, 250:700]))
    clean_dip = float(np.mean(c_arr[475, 250:700])) - float(np.mean(c_arr[482, 250:700]))
    assert orig_dip >= 8.0
    assert clean_dip < orig_dip * 0.45

    # Crossing handwriting & margin numbers survive intact
    assert int(np.count_nonzero(c_arr[255:295, 70:115, 0] < 90)) > 40
    assert int(np.count_nonzero(c_arr[255:295, 150:560, 0] < 90)) > 300


def test_no_fake_column_gutters_on_single_column_mixed_page():
    """Single-column wide-spaced note fragments never split into fake columns; genuine 2-col still works."""
    # Simulate 10 single-column rows each broken into 3-4 word boxes with 24px gaps + left-margin numbers
    frag_boxes = []
    for r in range(10):
        y = 100 + r * 62
        frag_boxes.append(LineBox(70, y, 28, 28))     # left-margin '1)'..'10)'
        frag_boxes.append(LineBox(160, y, 180, 30))   # left clause
        frag_boxes.append(LineBox(368, y, 140, 26))   # middle word/clause (28px gap)
        frag_boxes.append(LineBox(534, y, 210, 30))   # right clause (26px gap)
    assert detect_column_gutters(frag_boxes, pitch=62.0, char_height=22.0) == []

    merged = merge_overlapping(frag_boxes, pitch=62.0, gutters=[], max_gap=40.0, allow_wide_single_col=True)
    assert len(merged) == 10
    ordered = reading_order(merged, pitch=62.0, gutters=[], rtl=False)
    assert [b.y for b in ordered] == sorted(b.y for b in ordered)

    # Genuine 2-column layout with wide central gutter (120px) STILL detects gutter
    two_col_boxes = []
    for r in range(6):
        y = 120 + r * 55
        two_col_boxes.append(LineBox(80, y, 300, 32))
        two_col_boxes.append(LineBox(500, y, 300, 32))
    gutters = detect_column_gutters(two_col_boxes, pitch=55.0, char_height=26.0)
    assert len(gutters) == 1 and 380 <= gutters[0] <= 500


def test_blank_ruled_line_rejected_and_no_rorschach_stretch():
    """Empty ruled lines / faint paper grain do not get contrast-stretched or sent to TrOCR."""
    # Faint paper grain + thin horizontal ruled line (no handwriting)
    rng = np.random.default_rng(7)
    blank = np.full((60, 500, 3), 240, dtype=np.uint8)
    noise = rng.integers(-6, 7, size=(60, 500, 1))
    blank = np.clip(blank.astype(np.int16) + noise, 0, 255).astype(np.uint8)
    blank[44:46, :] = (205, 212, 222)  # leftover thin ruled line
    pil_blank = Image.fromarray(blank)

    assert _crop_has_meaningful_ink(pil_blank) is False
    tensor = _preprocess_trocr_image(pil_blank)
    # p_ink is > 198, so contrast stretch must NOT amplify faint grain into black blobs
    assert float(np.percentile(tensor.numpy(), 2)) > 0.45

    # Real faint handwritten/printed word crop MUST still pass ink check
    real_crop = Image.new("RGB", (320, 64), (240, 240, 232))
    ImageDraw.Draw(real_crop).text((20, 14), "learn out", fill=(85, 85, 92), font=_get_font(28))
    assert _crop_has_meaningful_ink(real_crop) is True


def test_short_alphabet_run_rejected():
    assert _is_degenerate_repetition("a b c") is True
    assert _is_degenerate_repetition("ב a b c") is True
    assert _is_degenerate_repetition("A B C.") is True
    # Legitimate citations/parentheticals remain untouched
    assert _is_degenerate_repetition("Compare (a) and (b) then see (c)") is False
    assert _is_degenerate_repetition("Rashi explains B.K. 18a in part b") is False


def test_bilingual_inline_hebrew_preservation_and_ltr_bidi():
    """Mixed English lines with inline Hebrew Torah words keep Hebrew words and LTR order."""
    lex = HebrewLexicon(model_dir=str(ROOT_DIR / "model_assets"))

    # 1. English-framed lines with inline Hebrew stay LTR even with 2+ Hebrew spans or trailing Hebrew
    line1 = _reassemble_bidi_spans([("en", "From the"), ("he", "פסוק"), ("en", "of"), ("he", "ויהי ערב ויהי בקר יום אחד")])
    assert line1 == "From the פסוק of ויהי ערב ויהי בקר יום אחד"

    line2 = _reassemble_bidi_spans([("en", "The following 3"), ("he", "סימנים"), ("en", "are the"), ("he", "משמרות:")])
    assert line2 == "The following 3 סימנים are the משמרות:"

    line3 = _reassemble_bidi_spans([("en", "hold the whole night there just saying"), ("he", "חצות")])
    assert line3 == "hold the whole night there just saying חצות"

    # 2. Stage 1 Fast-Path 2 does NOT drop a strong inline Hebrew word ('שמע') when e_conf < 0.92
    #    and Stage 2 keeps English function words ('the', 'say', 'to', 'if') as English!
    img = Image.new("RGB", (620, 60), "white")
    d = ImageDraw.Draw(img)
    f = _get_font(28)
    words = ["that", "you", "lain", "smah", "night"]
    for i, w in enumerate(words):
        d.text((15 + i * 120, 14), w, fill="black", font=f)

    class _StubHeb:
        def read(self, images, **kwargs):
            n = len(images)
            if n == 1 and images[0].size[0] >= 550:
                return (["חאט יו לין שמע נייט"], [0.55])
            # Word crops: only word index 3 ('smah' stand-in) is real Hebrew 'שמע'
            out_t = ["טח", "יו", "אל", "שמע", "וט"][:n]
            out_c = [0.62, 0.62, 0.63, 0.80, 0.62][:n]
            return (out_t, out_c)

    class _StubEn:
        def read(self, images, **kwargs):
            n = len(images)
            if n == 1 and images[0].size[0] >= 550:
                return (["that you lain if night"], [0.86])
            if n >= 5:
                return (["that", "you", "lain", "if", "night"], [0.76, 0.72, 0.68, 0.48, 0.75])
            # Multi-word span re-read (left span 'that you lain')
            return (["that you lain"], [0.82])

    texts, _, langs = recognize_lines_bilingual(
        [img],
        hebrew_recognizer=_StubHeb(),
        english_recognizer=_StubEn(),
        lexicon=lex,
        language_mode="he+en",
    )
    assert langs[0] == "mixed"
    assert "שמע" in texts[0]
    assert texts[0].startswith("that you lain")
    assert texts[0].endswith("night")


def test_ltr_row_stitching_and_margin_marker_survival():
    """LTR-dominant mixed page orders same-row fragments LTR and stitches '5)' onto adjacent line."""
    recs = [
        {"text": "you also", "confidence": 0.85, "box": {"x": 520, "y": 200, "w": 160, "h": 30}, "language": "en"},
        {"text": "From the פסוק of", "confidence": 0.82, "box": {"x": 150, "y": 202, "w": 320, "h": 30}, "language": "mixed"},
        {"text": "5)", "confidence": 0.90, "box": {"x": 70, "y": 204, "w": 32, "h": 28}, "language": "en"},
        {"text": "learn out that the night comes", "confidence": 0.88, "box": {"x": 150, "y": 265, "w": 420, "h": 30}, "language": "en"},
    ]
    out_recs, _ = OCREngine._normalize_bilingual_ltr_rows(recs, {i: Image.new("RGB", (50, 20), "white") for i in range(4)})
    assert len(out_recs) == 3
    assert out_recs[0]["text"] == "5) From the פסוק of"
    assert out_recs[1]["text"] == "you also"
    assert out_recs[2]["text"] == "learn out that the night comes"


def test_incremental_default_rule_sync_preserves_disabled_and_unseeded(tmp_path):
    """Upgraded 45-rule default profile receives new built-in Torah rules without re-enabling disabled rules."""
    # Simulate an older upgraded default.db with 45 built-in rules (one intentionally disabled)
    db_file = tmp_path / "default.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute(
        "CREATE TABLE replacements (id INTEGER PRIMARY KEY AUTOINCREMENT, raw_text TEXT UNIQUE, "
        "corrected_text TEXT NOT NULL, count INTEGER DEFAULT 1, is_active INTEGER DEFAULT 1, "
        "created_at TEXT, updated_at TEXT)"
    )
    ts = "2026-11-01T10:00:00"
    legacy_slice = DEFAULT_CORRECTIONS[:45]
    for idx, (raw, corr) in enumerate(legacy_slice):
        active = 0 if idx == 0 else 1
        conn.execute(
            "INSERT INTO replacements (raw_text, corrected_text, count, is_active, created_at, updated_at) "
            "VALUES (?, ?, 1, ?, ?, ?)",
            (raw, corr, active, ts, ts),
        )
    conn.commit()
    conn.close()

    le = LearningEngine(db_path=str(db_file))
    try:
        rows = {r["raw_text"]: r for r in le.get_all_replacements(active_only=False)}
        assert len(rows) == len(DEFAULT_CORRECTIONS)
        assert rows['ביהמק']["corrected_text"] == 'ביהמ"ק'
        assert rows['הקבה']["corrected_text"] == 'הקב"ה'
        # User-disabled rule MUST remain disabled!
        assert rows[legacy_slice[0][0]]["is_active"] == 0
    finally:
        le.close()

    # Explicitly unseeded profile must stay empty even on reopen
    le2 = LearningEngine(app_dir=str(tmp_path / "app"))
    try:
        pid = le2.create_profile("BlankCustom", seed_defaults=False)
        le2.set_active_profile(pid)
        assert le2.get_all_replacements(active_only=False) == []
    finally:
        le2.close()


def test_camera_timestamp_sorter_and_reverse_batch():
    """Camera sub-second suffixes aren't misread as page numbers, and newest-first batches reverse."""
    f_latest = "IMG_20261220_191747_174_HQRMeZ.jpg"
    f_mid = "IMG_20261220_191732_475_EuWTYa.jpg"
    f_first = "IMG_20261220_191703_117.jpg"

    assert extract_camera_timestamp_key(f_first) == (20261220, 191703, 117)
    assert extract_camera_timestamp_key(f_latest) == (20261220, 191747, 174)
    assert detect_page_number_from_text_or_filename("", f_latest) == (None, "none")
    assert detect_page_number_from_text_or_filename("", f_first) == (None, "none")

    normalized = normalize_reverse_camera_batch([f_latest, f_mid, f_first])
    assert normalized == [f_first, f_mid, f_latest]

    # Mixed / non-descending batches stay untouched
    assert normalize_reverse_camera_batch([f_first, f_mid, f_latest]) == [f_first, f_mid, f_latest]
    assert normalize_reverse_camera_batch([f_latest, "scan_notes.jpg"]) == [f_latest, "scan_notes.jpg"]

    sorted_pgs, cnt = sort_pages_by_detected_number([
        {"filename": f_latest},
        {"filename": f_mid},
        {"filename": f_first},
    ])
    assert cnt == 3
    assert [p["filename"] for p in sorted_pgs] == [f_first, f_mid, f_latest]


def test_viewer_cosmetic_pens_and_hf_english_fallback(monkeypatch, tmp_path):
    """DocumentViewer uses cosmetic pens visible at 16% zoom; HF Mishkefet path never nests TrOCR."""
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QApplication
    from ui.image_viewer import DocumentViewer

    app = QApplication.instance() or QApplication([])
    viewer = DocumentViewer()
    viewer.set_bounding_boxes([
        {"box": {"x": 10, "y": 10, "w": 120, "h": 30}, "confidence": 0.40, "language": "en"},
        {"box": {"x": 10, "y": 50, "w": 120, "h": 30}, "confidence": 0.92, "language": "he"},
    ])
    assert all(item.pen().isCosmetic() for item in viewer.rect_items)
    viewer.highlight_line(0)
    assert viewer.rect_items[0].pen().isCosmetic() is True
    viewer.deleteLater()
    app.processEvents()

    # Direction tie-band (heb_n < lat_n <= heb_n * 1.25): English list markers win
    assert detect_dominant_direction("1) start שמע\n2) ends תרומה\n3) next מקוה") is False

    # HF Mishkefet snapshot path must NEVER become parent directory for trocr-small-handwritten
    monkeypatch.delenv("OHR_HAKSAV_ENGLISH_MODEL_DIR", raising=False)
    monkeypatch.delenv("OHR_HAKSAV_ENGLISH_MODEL", raising=False)
    mishkefet_hf = str(
        tmp_path / ".cache" / "huggingface" / "hub" / "models--itayinbar--Mishkefet-v1" / "snapshots" / "abc123"
    )
    resolved = resolve_english_model_dir(base_model_dir=mishkefet_hf)
    assert "models--itayinbar--Mishkefet" not in resolved


def test_web_studio_bilingual_direction_and_camera_batch_parity():
    """Web Studio includes dominant LTR/RTL detection, 1-click dir toggle, and reverse camera-batch normalization."""
    import re
    import shutil
    import subprocess
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    html_path = root / "web" / "templates" / "index.html"
    js_path = root / "web" / "static" / "app.js"
    html = html_path.read_text(encoding="utf-8")
    js = js_path.read_text(encoding="utf-8")

    # 1-click direction toggle button without inline handlers (strict CSP)
    assert 'id="toggleDirBtn"' in html
    assert re.findall(r"\bon[a-z]+\s*=", html, re.I) == []

    # Required helpers & invariant markers
    for marker in (
        "detectDominantIsLtr",
        "syncToggleDirBtn",
        "extractCameraTimestampKey",
        "normalizeReverseCameraBatch",
        "editorDirOverride",
        'torahChipsBar.classList.toggle("hidden", mode === "en")',
        "mostlyEnglish",
    ):
        assert marker in js, f"Missing marker {marker} in web/static/app.js"

    # Syntax check & behavioral test via Node when available
    node_bin = shutil.which("node")
    if node_bin:
        subprocess.run([node_bin, "--check", str(js_path)], check=True)
        # Extract pure helper functions and run parity assertions
        m_dir = re.search(r"function detectDominantIsLtr\(text\)\s*\{.*?\n  \}", js, re.S)
        m_cam = re.search(
            r"function extractCameraTimestampKey\(filename\)\s*\{.*?function normalizeReverseCameraBatch\(files\)\s*\{.*?\n  \}",
            js,
            re.S,
        )
        assert m_dir and m_cam
        probe = (
            m_dir.group(0)
            + "\n"
            + m_cam.group(0)
            + "\n"
            + "const assert = require('assert');\n"
            + "assert.strictEqual(detectDominantIsLtr('פרק א\\n1) starts שמע\\n2) ends תרומה\\n3) nexts מקוה\\n4) ok'), true);\n"
            + "assert.strictEqual(detectDominantIsLtr('פרק א\\n1) When does a person read שמע at night?'), true);\n"
            + "assert.strictEqual(detectDominantIsLtr('דף ב עמוד א שמע ישראל'), false);\n"
            + "const f1 = {name: 'IMG_20261220_191747_174_HQRMeZ.jpg'};\n"
            + "const f2 = {name: 'IMG_20261220_191732_475_EuWTYa.jpg'};\n"
            + "const f3 = {name: 'IMG_20261220_191703_117.jpg'};\n"
            + "assert.deepStrictEqual(normalizeReverseCameraBatch([f1, f2, f3]).map(f => f.name), [f3.name, f2.name, f1.name]);\n"
            + "assert.deepStrictEqual(normalizeReverseCameraBatch([f3, f2, f1]).map(f => f.name), [f3.name, f2.name, f1.name]);\n"
            + "console.log('JS_PARITY_OK');\n"
        )
        res = subprocess.run([node_bin, "-e", probe], capture_output=True, text=True, check=False)
        assert res.returncode == 0, f"Node parity check failed: {res.stderr or res.stdout}"
        assert "JS_PARITY_OK" in res.stdout
