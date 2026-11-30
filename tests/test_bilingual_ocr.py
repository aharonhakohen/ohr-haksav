# -*- coding: utf-8 -*-
"""Tests for offline simultaneous Hebrew + English (bilingual) OCR and BiDi DOCX export."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import docx
import pytest
from docx.oxml.ns import qn
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.bilingual_ocr import (
    HebrewLexicon,
    _reassemble_bidi_spans,
    english_model_exists,
    normalize_language_mode,
    score_english_hypothesis,
    score_hebrew_hypothesis,
    split_line_into_word_crops,
)
from core.docx_exporter import export_notes_to_docx
from core.ocr_engine import OCREngine
from web import app as web_app


def _get_font(size: int = 38) -> ImageFont.FreeTypeFont:
    for path in (
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\david.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def test_normalize_language_mode():
    assert normalize_language_mode("he") == "he"
    assert normalize_language_mode("Hebrew") == "he"
    assert normalize_language_mode("en") == "en"
    assert normalize_language_mode("English") == "en"
    assert normalize_language_mode("auto") == "he+en"
    assert normalize_language_mode("he+en") == "he+en"
    assert normalize_language_mode("mixed") == "he+en"
    assert normalize_language_mode("Hebrew + English") == "he+en"
    assert normalize_language_mode("") == "he+en"
    assert normalize_language_mode(None) == "he+en"


def test_scoring_separates_real_words_from_gibberish():
    lex = HebrewLexicon(model_dir=str(ROOT_DIR / "model_assets"))

    real_heb_score, real_heb_ratio = score_hebrew_hypothesis("שלום עולם הזה של התורה", 0.85, lex)
    fake_heb_score, fake_heb_ratio = score_hebrew_hypothesis("צגו חטס חצוסחם לסכשל", 0.85, lex)
    assert real_heb_ratio > fake_heb_ratio
    assert real_heb_score > fake_heb_score + 0.2

    real_en_score, real_en_ratio = score_english_hypothesis("See Rashi on Bava Kama 24a", 0.88)
    fake_en_score, fake_en_ratio = score_english_hypothesis("xzqpt brvkm qzxw", 0.55)
    assert real_en_ratio > fake_en_ratio
    assert real_en_score > fake_en_score + 0.3


def test_split_line_into_word_crops_and_bidi_reassembly():
    img = Image.new("RGB", (600, 70), "white")
    draw = ImageDraw.Draw(img)
    font = _get_font(36)
    draw.text((20, 14), "Hello   World   Test", fill="black", font=font)

    crops = split_line_into_word_crops(img)
    assert len(crops) == 3

    # Hebrew-dominant RTL base: rightmost visual span ('שלום') comes first in logical Unicode string
    rtl_mixed = _reassemble_bidi_spans([("en", "Rashi"), ("he", "עיין בפירוש")])
    assert rtl_mixed == "עיין בפירוש Rashi"

    # English-dominant LTR base: leftmost visual span comes first
    ltr_mixed = _reassemble_bidi_spans([("en", "See the Gemara in"), ("he", "שבת")])
    assert ltr_mixed == "See the Gemara in שבת"


def test_docx_bidi_mixed_hebrew_english(tmp_path):
    out_docx = tmp_path / "bilingual_notes.docx"
    export_notes_to_docx(
        pages=[
            {
                "page_num": 1,
                "title": "שיעור 1 - Introduction",
                "text": "בסוגיא דבבא קמא see Rashi p. 24a\nThis is a pure English summary line.\nשלום עולם ותורה",
            }
        ],
        output_path=str(out_docx),
        document_title="Mixed Notes",
        include_page_headers=False,
    )

    doc = docx.Document(str(out_docx))
    body_paras = [p for p in doc.paragraphs if p.text.strip() and not p.text.startswith("___")]
    # Find our 3 body paragraphs
    mixed_p = next(p for p in body_paras if "see Rashi" in p.text)
    en_p = next(p for p in body_paras if "pure English" in p.text)
    heb_p = next(p for p in body_paras if "שלום עולם" in p.text)

    # Pure English paragraph should be LTR (bidi=0)
    assert en_p._p.pPr.find(qn("w:bidi")).get(qn("w:val")) == "0"
    # Pure Hebrew paragraph should be RTL (bidi=1)
    assert heb_p._p.pPr.find(qn("w:bidi")).get(qn("w:val")) == "1"
    # Mixed paragraph should be RTL base (bidi=1) with an LTR run (rtl=0) for English
    assert mixed_p._p.pPr.find(qn("w:bidi")).get(qn("w:val")) == "1"
    run_rtls = {
        r.text.strip(): r._r.rPr.find(qn("w:rtl")).get(qn("w:val"))
        for r in mixed_p.runs
        if r.text.strip()
    }
    assert any("Rashi" in k and v == "0" for k, v in run_rtls.items())
    assert any("בסוגיא" in k and v == "1" for k, v in run_rtls.items())


@pytest.mark.skipif(
    not (os.path.isfile(ROOT_DIR / "model_assets" / "mishkefet-v1.pt") and english_model_exists()),
    reason="Offline Mishkefet and English TrOCR weights not both present",
)
def test_end_to_end_english_and_mixed_hebrew_english_ocr():
    engine = OCREngine()
    font = _get_font(42)

    # Build a realistic page size with English lines (standard ~2x font-height line spacing)
    img = Image.new("RGB", (1000, 1200), "white")
    draw = ImageDraw.Draw(img)
    draw.text((80, 120), "Hello World from Ohr HaKsav", fill="black", font=font)
    draw.text((80, 210), "See Rashi on Bava Kama 24a", fill="black", font=font)
    draw.text((80, 300), "This is a test of English OCR 123", fill="black", font=font)

    # 1. English-only mode
    res_en = engine.recognize_page(
        img,
        auto_crop_desk=False,
        auto_orient=False,
        verify_180=False,
        language_mode="en",
    )
    assert res_en["language_mode"] == "en"
    assert "Hello World" in res_en["full_text"]
    assert "Bava Kama" in res_en["full_text"]
    assert "English OCR 123" in res_en["full_text"]

    # 2. Simultaneous Hebrew + English mode should STILL recognize English lines accurately (not Hebrew gibberish!)
    res_bi = engine.recognize_page(
        img,
        auto_crop_desk=False,
        auto_orient=False,
        verify_180=False,
        language_mode="he+en",
    )
    assert res_bi["language_mode"] == "he+en"
    assert "Hello World" in res_bi["full_text"]
    assert "Bava Kama" in res_bi["full_text"]
    assert all(ln["language"] == "en" for ln in res_bi["lines"])

    # 3. Mixed page containing BOTH a Hebrew line AND an English line simultaneously
    mixed_img = Image.new("RGB", (1000, 1200), "white")
    mdraw = ImageDraw.Draw(mixed_img)
    mdraw.text((80, 140), "See Rashi on Bava Kama 24a", fill="black", font=font)
    # PIL draws visually LTR, so reverse Hebrew string to render visually RTL
    mdraw.text((80, 230), "הרותהו םלוע םולש", fill="black", font=font)
    mdraw.text((80, 320), "This is a test of English OCR 123", fill="black", font=font)

    res_mixed = engine.recognize_page(
        mixed_img,
        auto_crop_desk=False,
        auto_orient=False,
        verify_180=False,
        language_mode="he+en",
    )
    langs = {ln["language"] for ln in res_mixed["lines"]}
    assert "en" in langs
    assert "he" in langs
    assert "Bava Kama" in res_mixed["full_text"]


def test_web_scan_stream_accepts_ocr_language(monkeypatch):
    captured = {}

    class DummyBilingualEngine:
        checkpoint_path = str(ROOT_DIR / "model_assets" / "mishkefet-v1.pt")
        clean_looseleaf = True
        clean_shadows_lines = False
        check_upside_down = True
        language_mode = "he"

        def is_ready(self):
            return True

        def load_model(self):
            return None

        def load_english_model(self):
            captured["english_loaded"] = True

        def set_accuracy_mode(self, high_accuracy: bool):
            pass

        def set_language_mode(self, mode: str):
            self.language_mode = mode
            captured["language_mode"] = mode
            return mode

        def auto_orient_if_sideways(self, img):
            return img, False

        def detect_and_split_two_page_spread(self, img, force=False):
            return None

        def recognize_page(self, img, learning_engine=None, progress_callback=None, **kwargs):
            captured["recognize_language_mode"] = kwargs.get("language_mode")
            if progress_callback:
                progress_callback(100, 100, "Done!")
            return {
                "lines": [
                    {
                        "index": 0,
                        "text": "שלום Hello",
                        "raw_text": "שלום Hello",
                        "confidence": 0.92,
                        "box": {"x": 10, "y": 10, "w": 200, "h": 40},
                        "skew": 0.0,
                        "language": "mixed",
                        "applied": [],
                    }
                ],
                "full_text": "שלום Hello",
                "corrections_applied": 0,
                "image_size": img.size,
                "language_mode": kwargs.get("language_mode", "he"),
            }

    monkeypatch.setattr(web_app, "_ocr_engine", DummyBilingualEngine())
    client = TestClient(web_app.app)

    # Check /api/health reports english_model_available
    health = client.get("/api/health").json()
    assert "english_model_available" in health

    # Check /api/ocr/scan-stream with ocr_language=he+en
    import io

    img = Image.new("RGB", (300, 120), "white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    res = client.post(
        "/api/ocr/scan-stream",
        files=[("files", ("mixed.png", buf.getvalue(), "image/png"))],
        data={"ocr_language": "he+en"},
    )
    assert res.status_code == 200
    events = [json.loads(line) for line in res.text.splitlines() if line.strip()]
    page_events = [e for e in events if e.get("type") == "page_result"]
    assert len(page_events) == 1
    assert page_events[0]["full_text"] == "שלום Hello"
    # Auto (he+en) must NOT eagerly load English weights upfront — loads strictly on demand
    assert captured.get("english_loaded") is None
    assert captured["language_mode"] == "he+en"
    assert captured["recognize_language_mode"] == "he+en"

    # Explicit English-only mode eagerly loads the English model
    res_en = client.post(
        "/api/ocr/scan-stream",
        files=[("files", ("en.png", buf.getvalue(), "image/png"))],
        data={"ocr_language": "en"},
    )
    assert res_en.status_code == 200
    assert captured.get("english_loaded") is True
