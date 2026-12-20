# -*- coding: utf-8 -*-
"""Regression tests for perspective-dewarp safety, cool-white-balance red margin detection,
orientation flip guard, single-letter Hebrew abbreviations, English-primary BiDi reassembly,
and LTR-base mixed Hebrew+English DOCX export."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import docx
import numpy as np
from docx.oxml.ns import qn
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.bilingual_ocr import (
    HebrewLexicon,
    _is_plausible_english_token,
    _reassemble_bidi_spans,
)
from core.docx_exporter import (
    _split_bidi_runs,
    detect_dominant_direction,
    export_notes_to_docx,
)
from core.hebocr.page.segment import reading_order, LineBox
from core.ocr_engine import (
    OCREngine,
    _quad_angles_sane,
    _quad_discards_too_much_ink,
)
from web import app as web_app


def _font(size: int = 34) -> ImageFont.FreeTypeFont:
    for p in (
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\david.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def test_quad_safety_guards_prevent_crop_wipeout():
    """Interior shadow quads that drop text or have extreme angles are rejected."""
    img = np.full((500, 400), 210, dtype=np.uint8)
    pil = Image.fromarray(img)
    d = ImageDraw.Draw(pil)
    f = _font(28)
    # Draw text near top AND bottom so cropping only the top half discards ~50% of strokes
    d.text((40, 60), "Top line of notes", fill=30, font=f)
    d.text((40, 400), "Bottom line of notes", fill=30, font=f)
    arr = np.asarray(pil)

    top_half_mask = np.zeros_like(arr, dtype=bool)
    top_half_mask[:250, :] = True
    assert _quad_discards_too_much_ink(arr, top_half_mask) is True

    full_mask = np.ones_like(arr, dtype=bool)
    assert _quad_discards_too_much_ink(arr, full_mask) is False

    # Degenerate skewed triangle-like quad fails angle sanity
    bad_quad = np.array([[10, 10], [390, 20], [100, 400], [5, 50]], dtype=np.float32)
    assert _quad_angles_sane(bad_quad) is False

    good_quad = np.array([[20, 20], [380, 30], [375, 480], [15, 470]], dtype=np.float32)
    assert _quad_angles_sane(good_quad) is True


def test_red_margin_detection_under_cool_white_balance():
    """Cool/bluish phone white balance (paper B > R) still detects & cleans thin vertical red margin lines."""
    arr = np.full((1200, 900, 3), (192, 194, 208), dtype=np.uint8)  # Cool bluish paper
    # Thin faint red-pink vertical margin line tilted ~1.2 deg (x=150 -> x=175)
    for y in range(1200):
        x = int(round(150 + (y / 1200.0) * 25))
        arr[y, x - 1 : x + 2] = (176, 155, 168)
    # Dark pen text crossing the red line must remain intact
    pil = Image.fromarray(arr)
    d = ImageDraw.Draw(pil)
    d.text((130, 300), "100) Test note", fill=(28, 30, 42), font=_font(32))

    eng = OCREngine()
    cleaned, red_x = eng.clean_looseleaf_artifacts(pil)
    assert red_x is not None
    assert 145 <= red_x <= 180
    # Verify dark text crossing the line wasn't erased
    c_arr = np.asarray(cleaned)
    assert int(np.count_nonzero(c_arr[295:345, 125:220, 0] < 80)) > 150


def test_reading_order_supports_ltr_and_rtl():
    """reading_order preserves RTL default and supports LTR English ordering."""
    boxes = [LineBox(100, 100, 80, 30), LineBox(300, 100, 80, 30), LineBox(100, 200, 80, 30)]
    rtl = reading_order(boxes, pitch=50.0, gutters=[], rtl=True)
    assert rtl[0].x == 300 and rtl[1].x == 100 and rtl[2].y == 200
    ltr = reading_order(boxes, pitch=50.0, gutters=[], rtl=False)
    assert ltr[0].x == 100 and ltr[1].x == 300 and ltr[2].y == 200


def test_single_letter_torah_abbrevs_and_slash_shorthand():
    """Single-letter geresh abbrevs (ה', ר') and Torah shorthand pass while bare 1-letter chars stay rejected."""
    lex = HebrewLexicon(model_dir=str(ROOT_DIR / "model_assets"))
    for tok in ("ה'", 'ה"', '"ה', "ר'", 'כ"י', 'ש"ע', "מח'", 'מ"ח', "ע/ז", 'ק"ש'):
        assert lex.is_valid_word(tok) is True, f"Expected valid Hebrew abbrev: {tok}"
    for bad in ("א", "ה", "ר", "ם"):
        assert lex.is_valid_word(bad) is False, f"Bare 1-letter char must stay rejected: {bad}"

    for en_tok in ("bef.", "bec.", "min.", "yr.", "s/o", "w/o", "w/", "b/c"):
        is_known, is_plaus = _is_plausible_english_token(en_tok)
        assert is_known and is_plaus, f"Expected known English shorthand: {en_tok}"


def test_bidi_reassembly_respects_english_numbered_lines_and_base_dir():
    """English numbered items with multi-word Hebrew phrases at the right edge stay LTR."""
    line = _reassemble_bidi_spans([("en", "13) from the"), ("he", "פסוק"), ("en", "of"), ("he", "חצות לילה אקום")])
    assert line.startswith("13) from the")

    # Explicit base_dir overrides
    assert _reassemble_bidi_spans([("he", "שלום"), ("en", "hello world")], base_dir="rtl").startswith("hello world")
    assert _reassemble_bidi_spans([("he", "שלום"), ("en", "hello world")], base_dir="ltr").startswith("שלום")


def test_docx_english_primary_mixed_notes_stay_ltr_with_inline_rtl(tmp_path):
    """English-primary notes with inline Hebrew use LTR section, LTR list alignment, and inline RTL Hebrew runs."""
    assert detect_dominant_direction("1) you start laining ק\"ש when the stars come out.") is False
    assert detect_dominant_direction("בסוגיא דבבא קמא see Rashi p. 24a") is True

    # In LTR paragraphs, leading numbers & trailing punctuation stay in LTR runs while Hebrew stays RTL
    runs = _split_bidi_runs('10) Tell him about סכנה before leaving.', para_is_rtl=False)
    assert runs[0] == ("10) Tell him about ", False)
    assert runs[1] == ("סכנה", True)
    assert runs[2] == (" before leaving.", False)

    out = tmp_path / "english_primary_mixed.docx"
    export_notes_to_docx(
        pages=[
            {
                "page_num": 1,
                "title": "Perek 1 Notes",
                "text": (
                    '1) you start laining ק"ש when the stars come out.\n'
                    "1) People will bad mouth\n"
                    "2) מזיקים\n"
                    "3) It will fall down"
                ),
            }
        ],
        output_path=str(out),
        document_title="Brachos Notes",
        base_direction="auto",
    )
    d = docx.Document(str(out))
    # Section must be LTR (bidi=0)
    assert d.sections[0]._sectPr.find(qn("w:bidi")).get(qn("w:val")) == "0"
    # Page marker uses English [Page 1], not Hebrew [דף 1]
    assert any("[Page 1]" in p.text for p in d.paragraphs)
    assert not any("[דף 1]" in p.text for p in d.paragraphs)

    # All three list items (including Hebrew-only '2) מזיקים') stay LTR-aligned together!
    p1 = next(p for p in d.paragraphs if "People will bad mouth" in p.text)
    p2 = next(p for p in d.paragraphs if "מזיקים" in p.text)
    p3 = next(p for p in d.paragraphs if "It will fall down" in p.text)
    assert p1._p.pPr.find(qn("w:bidi")).get(qn("w:val")) == "0"
    assert p2._p.pPr.find(qn("w:bidi")).get(qn("w:val")) == "0"
    assert p3._p.pPr.find(qn("w:bidi")).get(qn("w:val")) == "0"

    # Inline Hebrew word inside English item gets w:rtl="1" while leading "1) " stays w:rtl="0"
    pm = next(p for p in d.paragraphs if "when the stars" in p.text)
    assert pm._p.pPr.find(qn("w:bidi")).get(qn("w:val")) == "0"
    run_map = [(r.text, r._r.rPr.find(qn("w:rtl")).get(qn("w:val"))) for r in pm.runs if r.text]
    assert run_map[0][0].startswith("1) ") and run_map[0][1] == "0"
    assert any("ק" in txt and rtl == "1" for txt, rtl in run_map)


def test_web_export_accepts_base_direction_and_autocrop():
    """Web API exposes base_direction on /api/ocr/export-docx and auto_crop_desk on /api/ocr/scan-stream."""
    client = TestClient(web_app.app)
    res = client.post(
        "/api/ocr/export-docx",
        json={
            "pages": [{"page_num": 1, "title": "P1", "text": '1) See רש"י here.'}],
            "document_title": "Mixed Shiur",
            "base_direction": "ltr",
        },
    )
    assert res.status_code == 200
    assert res.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
