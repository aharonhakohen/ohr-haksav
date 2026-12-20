# -*- coding: utf-8 -*-
"""Tests for Rashi/sefer/niqqud print OCR, opt-in digital PDF extraction, and Web HEIC/PDF export parity."""

from __future__ import annotations

import io
import json
import os
import sys

import fitz
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.digital_pdf import (
    _looks_visually_reversed_hebrew,
    extract_digital_pdf_page,
)
from core.image_loader import is_heif_supported
from core.ocr_engine import HANDWRITING_PRESETS, OCREngine
from core.printed_ocr import (
    _reverse_preserving_combining,
    sefer_model_exists,
    visual_to_logical_bidi,
)


def _win_font(name: str) -> str | None:
    path = os.path.join(r"C:\Windows\Fonts", name)
    return path if os.path.isfile(path) else None


def test_reverse_preserving_combining_keeps_niqqud_attached():
    # Logical "בָּרָא" = ב + dagesh + qamats, ר + qamats, א
    logical = "ב\u05bc\u05b8ר\u05b8א"
    visual = "אר\u05b8ב\u05bc\u05b8"
    assert _reverse_preserving_combining(visual) == logical
    assert visual_to_logical_bidi(visual, base_dir="rtl") == logical

    # Mixed LTR line with pointed Hebrew word
    mixed_vis = f"Word {visual} here"
    mixed_log = visual_to_logical_bidi(mixed_vis, base_dir="ltr")
    assert mixed_log == f"Word {logical} here"


def test_sefer_preset_registered():
    assert "sefer_rashi_niqqud" in HANDWRITING_PRESETS
    assert HANDWRITING_PRESETS["sefer_rashi_niqqud"]["doc_mode"] == "sefer"
    assert HANDWRITING_PRESETS["sefer_rashi_niqqud"]["language_mode"] == "he"


@pytest.mark.skipif(not sefer_model_exists(), reason="heocr-reader-print-v1.1.onnx not downloaded")
def test_sefer_rashi_niqqud_model_reads_classic_hebrew_print():
    font_path = _win_font("frank.ttf") or _win_font("david.ttf")
    if not font_path:
        pytest.skip("Hebrew serif font not installed")

    img = Image.new("RGB", (1400, 260), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype(font_path, 40)
    draw.text((60, 45), 'ןיבייח ןיקיזמה לכ ה"ד תופסות', fill=(15, 15, 15), font=font)
    draw.text((60, 140), "םלשל בייח קיזמה לכ אבר רמא", fill=(15, 15, 15), font=font)

    eng = OCREngine()
    res = eng.recognize_page(
        img,
        handwriting_preset="sefer_rashi_niqqud",
        auto_crop_desk=False,
        auto_orient=False,
        verify_180=False,
    )
    assert res["doc_mode"] == "sefer"
    assert "תוספות" in res["full_text"]
    assert "המזיקין" in res["full_text"]
    assert "אמר רבא כל המזיק חייב לשלם" in res["full_text"]


def test_digital_pdf_extraction_and_scanned_fallback():
    # 1. Born-digital English PDF extracts text with scaled boxes
    doc = fitz.open()
    pg = doc.new_page(width=612, height=792)
    pg.insert_text((72, 90), "Chapter 1: Introduction to Jewish Law", fontsize=16)
    pg.insert_text((72, 130), "The Talmud discusses this question on page 24a.", fontsize=14)
    pdf_bytes = doc.tobytes()
    doc.close()

    with fitz.open(stream=pdf_bytes, filetype="pdf") as opened:
        res = extract_digital_pdf_page(opened[0], render_scale=2.0, img_size=(1224, 1584))
    assert res is not None
    assert res["doc_mode"] == "digital_pdf"
    assert "Chapter 1: Introduction to Jewish Law" in res["full_text"]
    assert "page 24a" in res["full_text"]
    assert len(res["lines"]) == 2
    assert res["lines"][0]["box"]["w"] > 100

    # 2. Image-only scanned PDF returns None (falls back to OCR)
    img_buf = io.BytesIO()
    Image.new("RGB", (400, 200), "white").save(img_buf, format="PNG")
    scan_doc = fitz.open()
    spg = scan_doc.new_page(width=400, height=200)
    spg.insert_image(spg.rect, stream=img_buf.getvalue())
    scan_bytes = scan_doc.tobytes()
    scan_doc.close()

    with fitz.open(stream=scan_bytes, filetype="pdf") as opened:
        assert extract_digital_pdf_page(opened[0], render_scale=1.0) is None

    # 3. Visually reversed Hebrew detector
    assert _looks_visually_reversed_hebrew("םולש םלוע ךורב") is True
    assert _looks_visually_reversed_hebrew("שלום עולם ברוך") is False


def test_web_parity_health_html_digital_pdf_heic_and_pdf_export(monkeypatch):
    import web.app as web_app

    client = TestClient(web_app.app)
    health = client.get("/api/health").json()
    assert health["sefer_model_available"] == sefer_model_exists()
    assert health["heif_supported"] == is_heif_supported()

    html = client.get("/").text
    assert 'value="sefer_rashi_niqqud"' in html
    assert 'id="optDigitalPdf"' in html
    assert 'id="exportPdfBtn"' in html
    assert ".heic,.heif" in html

    # Digital PDF fast path through /api/ocr/scan-stream (without loading OCR models)
    doc = fitz.open()
    pg = doc.new_page(width=612, height=792)
    pg.insert_text((72, 100), "Digital Shiur Notes: Bava Kamma daf 24a", fontsize=16)
    pg.insert_text((72, 140), "Tosafos discusses two separate reasons here.", fontsize=14)
    pdf_bytes = doc.tobytes()
    doc.close()

    resp = client.post(
        "/api/ocr/scan-stream",
        files=[("files", ("shiur.pdf", pdf_bytes, "application/pdf"))],
        data={"ocr_language": "en", "prefer_digital_pdf": "true"},
    )
    assert resp.status_code == 200
    events = [json.loads(line) for line in resp.text.strip().splitlines() if line.strip()]
    page_evs = [e for e in events if e.get("type") == "page_result"]
    assert len(page_evs) == 1
    assert "Digital Shiur Notes: Bava Kamma daf 24a" in page_evs[0]["full_text"]
    assert "Tosafos discusses two separate reasons here." in page_evs[0]["full_text"]

    # HEIC upload through /api/ocr/scan-stream if pillow-heif is installed
    if is_heif_supported():
        heic_buf = io.BytesIO()
        Image.new("RGB", (320, 120), "white").save(heic_buf, format="HEIF")
        heic_bytes = heic_buf.getvalue()

        class _DummyEngine:
            def auto_orient_if_sideways(self, im):
                return im, False

            def detect_and_split_two_page_spread(self, im, force=False):
                return None

            def load_printed_model(self):
                pass

            def set_language_mode(self, m):
                pass

            def set_accuracy_mode(self, b):
                pass

            def recognize_page(self, im, **kw):
                return {
                    "lines": [],
                    "full_text": "",
                    "corrections_applied": 0,
                    "image_size": im.size,
                    "flipped_180": False,
                }

        monkeypatch.setattr(web_app, "_get_ocr_engine", lambda: _DummyEngine())
        heic_resp = client.post(
            "/api/ocr/scan-stream",
            files=[("files", ("note.heic", heic_bytes, "image/heic"))],
            data={"ocr_language": "en", "handwriting_preset": "typed_en"},
        )
        assert heic_resp.status_code == 200
        heic_evs = [json.loads(line) for line in heic_resp.text.strip().splitlines() if line.strip()]
        assert any(e.get("type") == "page_result" for e in heic_evs)

    # /api/ocr/export-pdf gracefully returns 503 with clear message if LibreOffice is absent
    monkeypatch.setattr(web_app, "find_libreoffice_soffice", lambda: None)
    pdf_resp = client.post(
        "/api/ocr/export-pdf",
        json={
            "pages": [{"page_num": 1, "title": "Page 1", "text": "Shalom"}],
            "document_title": "Test PDF",
        },
    )
    assert pdf_resp.status_code == 503
    assert "LibreOffice" in pdf_resp.json()["detail"]
