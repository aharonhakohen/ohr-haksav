# -*- coding: utf-8 -*-
"""Tests for handwriting presets, bleed-through suppression, gray margin fallback,
local VLM health checks, Yiddish lexicon, fuzzy rule suggestions, dual-font smart DOCX,
Markdown/HTML exporters, page sorter, HEIC loader, and active-learning dataset exporter."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch

import docx
import numpy as np
import pytest
from docx.oxml.ns import qn
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.bilingual_ocr import HebrewLexicon, get_english_model_status
from core.dataset_exporter import export_corrected_line_crops
from core.docx_exporter import export_notes_to_docx
from core.exporters import export_notes_to_html, export_notes_to_markdown
from core.image_loader import is_heif_filename, open_image_safe
from core.local_vlm import is_local_vlm_available, list_local_vlm_models
from core.ocr_engine import HANDWRITING_PRESETS, OCREngine
from core.page_sorter import detect_page_number_from_lines, sort_pages_by_detected_number
from core.rule_engine import suggest_fuzzy_rule_matches
from web import app as web_app


def test_presets_bleedthrough_and_gray_margin_fallback():
    eng = OCREngine()
    assert {"auto", "he_cursive", "he_block", "en_print", "en_cursive", "faint_pencil"}.issubset(HANDWRITING_PRESETS)
    assert eng.set_handwriting_preset("faint_pencil") == "faint_pencil"
    assert eng.set_handwriting_preset("unknown") == "auto"

    # Bleed-through cleaner lifts faint ghost ink while keeping dark pen strokes
    arr = np.full((300, 300, 3), 235, dtype=np.uint8)
    arr[40:60, 40:200] = 220  # Faint mirrored bleed-through (diff=15)
    arr[140:160, 40:200] = 35  # Real dark pen stroke (diff=200)
    cleaned = np.asarray(eng.suppress_bleedthrough(Image.fromarray(arr)))
    assert float(cleaned[50, 120].mean()) > float(arr[50, 120].mean()) + 6.0
    assert float(cleaned[150, 120].mean()) < 55.0

    # Desaturated grayed-out vertical margin line in shadow is still detected cleanly
    g_arr = np.full((900, 700, 3), 200, dtype=np.uint8)
    g_arr[:, 110:112] = 175  # Pure gray vertical margin line (zero redness!)
    _, gm_x = eng.clean_looseleaf_artifacts(Image.fromarray(g_arr))
    assert gm_x is not None and 104 <= gm_x <= 118


def test_yiddish_vocab_fuzzy_rules_and_model_status():
    lex = HebrewLexicon(model_dir=str(ROOT_DIR / "model_assets"))
    for yw in ("ערלייכער", "דאווענען", "שול", "אידן"):
        assert lex.is_valid_word(yw) is True

    suggestions = suggest_fuzzy_rule_matches("You should laighn in shull", [("lain", "lein"), ("shul", "shul")])
    assert any(s["token"] == "laighn" and s["suggested_correction"] == "lein" for s in suggestions)

    st = get_english_model_status()
    assert "installed_variants" in st and "active_variant" in st


def test_local_vlm_rejects_non_loopback():
    assert is_local_vlm_available("http://example.com:11434") is False
    assert list_local_vlm_models("https://evil.example.org") == []


def test_dual_font_smart_docx_markdown_and_html_exports(tmp_path):
    pages = [
        {
            "page_num": 1,
            "title": "Perek 1",
            "text": (
                "## פרק מאימתי\n"
                '1) Start __laining__ **ק"ש** when stars come out.\n'
                "  1) First sub-item with [unclear] word\n"
                "  2) מזיקים"
            ),
        }
    ]
    out_docx = tmp_path / "smart.docx"
    export_notes_to_docx(
        pages,
        str(out_docx),
        document_title="Brachos Notes",
        font_name="David",
        english_font_name="Calibri",
        base_direction="ltr",
        smart_structure=True,
    )
    d = docx.Document(str(out_docx))
    # Verify dual font mapping (w:ascii="Calibri", w:cs="David")
    sample_p = next(p for p in d.paragraphs if "laining" in p.text)
    rfonts = sample_p.runs[0]._r.rPr.find(qn("w:rFonts"))
    assert rfonts.get(qn("w:ascii")) == "Calibri"
    assert rfonts.get(qn("w:cs")) == "David"
    assert any(r.underline for r in sample_p.runs if "laining" in r.text)
    assert any(r.bold for r in sample_p.runs if "1)" in r.text)
    sub_p = next(p for p in d.paragraphs if "[unclear]" in p.text)
    assert sub_p.paragraph_format.left_indent.inches == pytest.approx(0.65, abs=0.05)

    out_md = tmp_path / "smart.md"
    export_notes_to_markdown(pages, str(out_md), document_title="Brachos Notes", base_direction="ltr")
    md_txt = out_md.read_text(encoding="utf-8")
    assert "<u>laining</u>" in md_txt and "# Brachos Notes" in md_txt

    out_html = tmp_path / "smart.html"
    export_notes_to_html(pages, str(out_html), document_title="Brachos Notes", base_direction="ltr")
    html_txt = out_html.read_text(encoding="utf-8")
    assert 'dir="ltr"' in html_txt and '<bdi dir="rtl">ק&quot;ש</bdi>' in html_txt and "<u>laining</u>" in html_txt


def test_page_sorter_dataset_exporter_and_heic_guard(tmp_path):
    lines_p3 = [{"text": "3", "box": {"x": 20, "y": 950, "w": 25, "h": 30}}]
    assert detect_page_number_from_lines(lines_p3, (1000, 1000)) == 3

    pages = [
        {"filename": "scan_b.jpg", "lines_boxes": lines_p3, "image_size": (1000, 1000), "text": "third"},
        {"filename": "scan_a.jpg", "lines_boxes": [{"text": "1", "box": {"x": 20, "y": 950, "w": 25, "h": 30}}], "image_size": (1000, 1000), "text": "first"},
    ]
    ordered, count = sort_pages_by_detected_number(pages)
    assert count == 2 and ordered[0]["filename"] == "scan_a.jpg"

    # Active learning dataset export
    img_path = tmp_path / "note.png"
    im = Image.new("RGB", (400, 200), "white")
    ImageDraw.Draw(im).text((20, 40), "Test", fill="black")
    im.save(img_path)
    res = export_corrected_line_crops(
        [
            {
                "source_path": str(img_path),
                "edited_text": "Corrected line",
                "lines_boxes": [{"raw_text": "Wrong line", "box": {"x": 10, "y": 20, "w": 200, "h": 50}, "language": "en"}],
            }
        ],
        str(tmp_path / "ds"),
    )
    assert res["exported_lines"] == 1
    manifest_lines = Path(res["manifest_path"]).read_text(encoding="utf-8").splitlines()
    assert json.loads(manifest_lines[0])["text"] == "Corrected line"

    # HEIC friendly error when pillow-heif is missing
    assert is_heif_filename("IMG_1234.HEIC") is True
    with patch("core.image_loader.is_heif_supported", return_value=False):
        with pytest.raises(RuntimeError, match="pillow-heif"):
            open_image_safe(b"fake", filename="IMG_1234.HEIC")


def test_web_new_export_endpoints_and_health_fields():
    client = TestClient(web_app.app)
    health = client.get("/api/health").json()
    assert "heif_supported" in health and "pdf_export_available" in health

    payload = {
        "pages": [{"page_num": 1, "title": "P1", "text": '1) See __רש"י__ here.'}],
        "document_title": "Brachos Notes",
        "font_name": "David",
        "english_font_name": "Calibri",
        "base_direction": "ltr",
        "smart_structure": True,
    }
    assert client.post("/api/ocr/export-docx", json=payload).status_code == 200
    md_res = client.post("/api/ocr/export-markdown", json=payload)
    assert md_res.status_code == 200 and "<u>" in md_res.text
    html_res = client.post("/api/ocr/export-html", json=payload)
    assert html_res.status_code == 200 and '<bdi dir="rtl">' in html_res.text


def test_desktop_auto_crop_attribute_and_i18n_menu_keys():
    from ui.i18n import STRINGS

    eng = OCREngine()
    assert eng.auto_crop_desk is True
    eng.auto_crop_desk = False
    sample = Image.new("RGB", (300, 300), "white")
    with patch.object(eng, "crop_document_if_desk_with_map") as mock_crop:
        eng.preprocess_image_with_meta(sample, auto_crop_desk=None, auto_orient=False, clean_looseleaf=False)
        mock_crop.assert_not_called()
    eng.auto_crop_desk = True
    with patch.object(eng, "crop_document_if_desk_with_map", return_value=(sample, {"mode": "identity"})) as mock_crop:
        eng.preprocess_image_with_meta(sample, auto_crop_desk=None, auto_orient=False, clean_looseleaf=False)
        mock_crop.assert_called_once()

    required_keys = [
        "menu_file_auto_sort",
        "menu_file_export_md",
        "menu_file_export_html",
        "menu_file_export_pdf",
        "btn_export_md_opt",
        "btn_export_html_opt",
        "btn_export_pdf_opt",
        "menu_scan_bleedthrough",
        "menu_scan_auto_crop",
        "menu_scan_local_vlm",
        "menu_scan_preset",
        "menu_learning_export_dataset",
        "auto_sort_min_pages",
        "auto_sort_done",
        "auto_sort_none",
        "dataset_export_title",
        "dataset_export_done",
        "dataset_export_empty",
        "pdf_requires_libreoffice",
        "local_vlm_unavailable_title",
        "local_vlm_unavailable_msg",
    ] + [f"preset_{k}" for k in HANDWRITING_PRESETS]
    for lang in ("en", "he"):
        missing = [k for k in required_keys if k not in STRINGS[lang]]
        assert not missing, f"Missing i18n keys in '{lang}': {missing}"
