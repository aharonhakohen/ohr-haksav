# -*- coding: utf-8 -*-
"""Regression tests for v1.7 speed, printed/niqqud auto-detection, and bilingual HE+EN OCR fixes."""

from __future__ import annotations

import io
import json
import os
import sys
from pathlib import Path

import cv2
import fitz
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.bilingual_ocr import (
    HebrewLexicon,
    _has_strong_inline_english_signal,
    _has_strong_inline_hebrew_signal,
    recognize_lines_bilingual,
    score_hebrew_hypothesis,
    split_line_into_word_crops,
)
from core.learning_engine import LearningEngine
from core.ocr_engine import OCREngine, _map_box_to_original
from core.printed_ocr import (
    PrintedRecognizer,
    printed_model_exists,
    visual_to_logical_bidi,
)
from web import app as web_app


def _win_font(filename: str) -> str | None:
    p = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / filename
    return str(p) if p.is_file() else None


def test_heocr_niqqud_cluster_order_and_pointed_lexicon():
    """HeOCR plain-reversed CTC output (`niqqud_before_base=True`) keeps every vowel/dagesh/shin-dot on its base letter."""
    pasuk1 = "בְּרֵאשִׁית בָּרָא אֱלֹהִים אֵת הַשָּׁמַיִם וְאֵת הָאָרֶץ:"
    pasuk2 = "וְהָאָרֶץ הָיְתָה תֹהוּ וָבֹהוּ וְחֹשֶׁךְ עַל־פְּנֵי תְהוֹם"

    # HeOCR ONNX targets are logical[::-1] (combining marks precede base letter in raw visual CTC output)
    assert visual_to_logical_bidi(pasuk1[::-1], base_dir="rtl", niqqud_before_base=True) == pasuk1
    assert visual_to_logical_bidi(pasuk2[::-1], base_dir="rtl", niqqud_before_base=True) == pasuk2

    # HebrewLexicon strips niqqud & splits maqaf compounds cleanly
    lex = HebrewLexicon(model_dir=str(ROOT_DIR / "model_assets"))
    assert lex.is_valid_word("בְּרֵאשִׁית") is True
    assert lex.is_valid_word("הַשָּׁמַיִם") is True
    assert lex.is_valid_word("עַל־פְּנֵי") is True
    assert lex.word_freq("אֱלֹהִים") > 0

    # Contextual gematria headers ('שיעור ט', 'דף כד', 'פרק טו') validate at 100%
    _, valid_shiur = score_hebrew_hypothesis("שיעור ט", 0.86, lex)
    assert valid_shiur == 1.0
    _, valid_daf = score_hebrew_hypothesis("דף כד", 0.88, lex)
    assert valid_daf == 1.0


def test_printed_mixed_bidi_homoglyphs_parens_and_en_masking():
    """Repairs edge/geresh samekh-vs-'o' homoglyphs, compound RTL parens/numbers in LTR, and RTL dotted initialisms."""
    # 1. Edge/geresh homoglyph `'oות` -> `תוס'` and `קוoפ` -> `פסוק`
    ltr_visual = '1) See Rashi (קיזמה ה"ד) on daf 24b and \'oות on קוoפ there.'
    assert (
        visual_to_logical_bidi(ltr_visual, base_dir="auto", niqqud_before_base=True)
        == '1) See Rashi (ד"ה המזיק) on daf 24b and תוס\' on פסוק there.'
    )

    # 2. Compound RTL run inside LTR with adjacent parenthesized Hebrew & Hebrew-flanked numbers
    ltr_compound_vis = 'In הכלה 2 קרפ we see (יתמיאמ ה"ד) י"שר explains it.'
    assert (
        visual_to_logical_bidi(ltr_compound_vis, base_dir="auto", niqqud_before_base=True)
        == 'In פרק 2 הלכה we see רש"י (ד"ה מאימתי) explains it.'
    )

    # 3. Dotted initialisms inside RTL parens (both visual dot placements)
    assert visual_to_logical_bidi("ןמיס (B.K.) תבש", base_dir="rtl", niqqud_before_base=True) == "שבת (B.K.) סימן"
    assert visual_to_logical_bidi("ןמיס (.B.K) תבש", base_dir="rtl", niqqud_before_base=True) == "שבת (B.K.) סימן"
    assert visual_to_logical_bidi("המגוד (e.g.) האר", base_dir="rtl", niqqud_before_base=True) == "ראה (e.g.) דוגמה"

    # 4. English-only mode masks out Hebrew CTC emissions (eliminating stray 'ר' on border smudges)
    rec = PrintedRecognizer()
    rec._alphabet = ["A", "B", "ר", " "]
    rec._hebrew_ctc_ids = [3]  # 1-based CTC index for 'ר'
    logits = np.full((3, 5), -5.0, dtype=np.float32)
    logits[0, 3] = 8.0  # 'ר' highest, 'A' (idx 1) second-highest
    logits[0, 1] = 2.0
    logits[1, 0] = 6.0  # blank
    logits[2, 2] = 7.0  # 'B'
    txt_en, _ = rec._ctc_greedy_decode(logits, language_mode="en")
    assert txt_en == "AB"
    txt_bi, _ = rec._ctc_greedy_decode(logits, language_mode="he+en")
    assert txt_bi == "רB"


def test_cursive_swaps_skipped_on_printed_lines_while_user_rules_apply(tmp_path):
    """Built-in cursive swaps/defaults must NOT mutate printed text, while explicit user-learned rules still apply."""
    le = LearningEngine(db_path=str(tmp_path / "rules.db"))
    try:
        le.add_or_update_replacement("הרמבם", 'הרמב"ם')
        # Handwriting mode applies built-in cursive fix ('ביון' -> 'כיון') + user rule
        hw_out, _ = le.apply_corrections("ביון שכתב הרמבם", line_lang="he", allow_cursive_swaps=True)
        assert hw_out == 'כיון שכתב הרמב"ם'

        # Printed mode preserves 'ביון' untouched while still applying explicit user rule 'הרמבם' -> 'הרמב"ם'
        pr_out, _ = le.apply_corrections("ביון שכתב הרמבם", line_lang="he", allow_cursive_swaps=False)
        assert pr_out == 'ביון שכתב הרמב"ם'
    finally:
        le.close()


def test_high_res_2400px_work_scale_box_mapping_and_red_margin():
    """12.5MP (3072x4080) looseleaf image downscales to <=2400px, detects 12px red margin, and maps boxes back accurately."""
    orig_w, orig_h = 3072, 4080
    arr = np.full((orig_h, orig_w, 3), (242, 240, 234), dtype=np.uint8)
    # 12px-wide vertical red margin line at x=420..432 (previously rejected by hardcoded 11px kernel!)
    arr[:, 420:432] = (205, 108, 105)
    img = Image.fromarray(arr)

    eng = OCREngine()
    proc_img, meta = eng.preprocess_image_with_meta(
        img,
        auto_crop_desk=False,
        auto_orient=False,
        clean_looseleaf=True,
    )
    pw, ph = proc_img.size
    assert max(pw, ph) == OCREngine.MAX_OCR_WORK_SIDE
    assert meta["red_margin_x"] is not None

    work_scale = meta["coord_info"]["work_scale"]
    expected_orig_box = {"x": 600, "y": 1200, "w": 1800, "h": 110}
    scaled_box = {
        "x": int(round(expected_orig_box["x"] * work_scale)),
        "y": int(round(expected_orig_box["y"] * work_scale)),
        "w": int(round(expected_orig_box["w"] * work_scale)),
        "h": int(round(expected_orig_box["h"] * work_scale)),
    }
    restored = _map_box_to_original(
        scaled_box,
        meta["coord_info"],
        orig_w,
        orig_h,
        skew=0.0,
        proc_size=(pw, ph),
    )
    assert abs(restored["x"] - expected_orig_box["x"]) <= 3
    assert abs(restored["y"] - expected_orig_box["y"]) <= 3
    assert abs(restored["w"] - expected_orig_box["w"]) <= 3
    assert abs(restored["h"] - expected_orig_box["h"]) <= 3


def test_mixed_handwriting_word_crop_splitting_and_stage2_routing():
    """Tall-padded cursive/mixed line crops split into words cleanly, and TrOCR digit placeholders route to Hebrew."""
    # 1. Tall-padded line crop (h=96 while actual ink body is ~34px) with connected-word spacing (~13px gaps)
    line_img = Image.new("RGB", (760, 96), (245, 245, 240))
    draw = ImageDraw.Draw(line_img)
    font_path = _win_font("segoepr.ttf") or _win_font("arial.ttf")
    heb_font_path = _win_font("DBSYAD.TTF") or _win_font("david.ttf") or font_path
    en_font = ImageFont.truetype(font_path, 26) if font_path else ImageFont.load_default()
    he_font = ImageFont.truetype(heb_font_path, 30) if heb_font_path else en_font

    x_cursor = 24
    for tok, fnt in [("See", en_font), ("the", en_font), ("ארמג", he_font), ("on", en_font), ("ףד", he_font), ("24a", en_font)]:
        draw.text((x_cursor, 32), tok, fill=(30, 32, 40), font=fnt)
        bbox = draw.textbbox((x_cursor, 32), tok, font=fnt)
        x_cursor = bbox[2] + 13  # tight 13px inter-word gap inside a 96px-tall padded crop

    word_crops = split_line_into_word_crops(line_img)
    assert len(word_crops) == 6

    # 2. Stage 1 inline Hebrew signal catches TrOCR year placeholder ('1950') + 3-letter/domain Hebrew words
    lex = HebrewLexicon(model_dir=str(ROOT_DIR / "model_assets"))
    assert _has_strong_inline_hebrew_signal("סי דה גמרא און דף", 0.34, lex, en_text="See the 1950 on 10 24a") is True
    assert _has_strong_inline_english_signal("עי' רש\"י B.K. 24a", 0.52) is True

    # 3. Stage 2 routes TrOCR numeric placeholders ('1950', '10') to Hebrew ('גמרא', 'דף') while keeping '24a' & English
    class _StubHebMixed:
        def read(self, images, **kwargs):
            n = len(images)
            if n == 1 and images[0].size[0] >= 700:
                return (["סי דה גמרא און דף 24א"], [0.46])
            if n == 6:
                return (["סי", "דה", "גמרא", "און", "דף", "24"], [0.42, 0.40, 0.84, 0.45, 0.82, 0.60])
            return (["גמרא"], [0.85])

    class _StubEnMixed:
        def read(self, images, **kwargs):
            n = len(images)
            if n == 1 and images[0].size[0] >= 700:
                return (["See the 1950 on 10 24a"], [0.84])
            if n == 6:
                return (
                    ["See", "the", "1950", "on", "10", "24a"],
                    [0.88, 0.89, 0.64, 0.82, 0.62, 0.86],
                )
            return (["See the"], [0.90])

    texts, _, langs = recognize_lines_bilingual(
        [line_img],
        hebrew_recognizer=_StubHebMixed(),
        english_recognizer=_StubEnMixed(),
        lexicon=lex,
        language_mode="he+en",
    )
    assert langs[0] == "mixed"
    assert texts[0] == "See the גמרא on דף 24a"


@pytest.mark.skipif(not printed_model_exists(), reason="heocr_lines_modern.onnx not downloaded")
def test_upfront_auto_printed_detection_in_default_bilingual_mode():
    """Default preset='auto' + language_mode='he+en' detects printed Hebrew, English, mixed, and pointed pages upfront."""
    doc = fitz.open()
    pg = doc.new_page(width=620, height=460)
    html = """
    <div style="font-size: 17pt; line-height: 1.85; color: #111;">
      <div style="direction: rtl; unicode-bidi: embed;">בְּרֵאשִׁית בָּרָא אֱלֹהִים אֵת הַשָּׁמַיִם וְאֵת הָאָרֶץ:</div>
      <div style="direction: rtl; unicode-bidi: embed;">שיעור א במסכת בבא קמא דף ב עמוד א</div>
      <div style="direction: ltr; unicode-bidi: embed;">1) See Rashi on daf 24b and תוס' there.</div>
      <div style="direction: ltr; unicode-bidi: embed;">American Red Cross Certificate of Achievement</div>
    </div>
    """
    pg.insert_htmlbox(fitz.Rect(36, 36, 584, 420), html)
    pix = pg.get_pixmap(matrix=fitz.Matrix(2.2, 2.2), alpha=False)
    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
    doc.close()

    eng = OCREngine()
    res = eng.recognize_page(
        img,
        handwriting_preset="auto",
        language_mode="he+en",
        auto_crop_desk=False,
        auto_orient=False,
        verify_180=True,
    )
    assert res["doc_mode"] in ("printed", "sefer")
    full = res["full_text"]
    # Verify exact niqqud cluster on בְּרֵאשִׁית (dagesh/sheva on ב, NOT shifted to ר)
    assert "בְּרֵאשִׁית" in full or "בראשית" in full
    assert "ברְּ" not in full
    assert "בבא קמא" in full
    assert "See Rashi on daf 24b" in full
    assert "תוס'" in full
    assert "Certificate of Achievement" in full


def test_default_prefer_digital_pdf_and_delta_patch_guard(monkeypatch):
    """prefer_digital_pdf defaults to True across OCREngine & Web Studio, and delta patch blocks missing ONNX/models."""
    eng = OCREngine()
    assert eng.prefer_digital_pdf is True

    client = TestClient(web_app.app)
    html = client.get("/").text
    assert 'id="optDigitalPdf" checked' in html

    # Uploading a digital PDF to /api/ocr/scan-stream WITHOUT passing prefer_digital_pdf now fast-extracts by default!
    doc = fitz.open()
    pg = doc.new_page(width=612, height=792)
    pg.insert_text((72, 100), "Default Fast Digital PDF Extraction Works Automatically", fontsize=16)
    pg.insert_text((72, 140), "Second line of embedded Unicode text for verification.", fontsize=14)
    pdf_bytes = doc.tobytes()
    doc.close()

    resp = client.post(
        "/api/ocr/scan-stream",
        files=[("files", ("default_digital.pdf", pdf_bytes, "application/pdf"))],
        data={"ocr_language": "en"},
    )
    assert resp.status_code == 200
    events = [json.loads(line) for line in resp.text.strip().splitlines() if line.strip()]
    page_evs = [e for e in events if e.get("type") == "page_result"]
    assert len(page_evs) == 1
    assert "Default Fast Digital PDF Extraction Works Automatically" in page_evs[0]["full_text"]

    # Delta patch safety guard: must return False when frozen if printed ONNX model is missing locally
    import core.printed_ocr as printed_mod
    import ui.update_dialog as upd_mod

    class _DummyDlg:
        latest_data = {"engineVersion": "1.7"}

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(upd_mod, "get_current_engine_version", lambda: "1.7")
    monkeypatch.setattr(printed_mod, "printed_model_exists", lambda base_model_dir=None: False)
    assert upd_mod.UpdateDialog._can_use_delta_patch(_DummyDlg()) is False
