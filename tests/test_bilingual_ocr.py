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
    ENHANCED_ENGLISH_MODEL_DIRNAME,
    ENGLISH_MODEL_DIRNAME,
    EnglishRecognizer,
    HebrewLexicon,
    _clean_english_output,
    _detect_trocr_variant,
    _is_degenerate_repetition,
    _is_valid_trocr_dir,
    _preprocess_trocr_image,
    _reassemble_bidi_spans,
    _select_best_english_beam,
    english_model_exists,
    get_english_model_variant,
    normalize_language_mode,
    resolve_english_model_dir,
    score_english_hypothesis,
    score_hebrew_hypothesis,
    split_line_into_word_crops,
)
from core.hebocr.page.segment import segment_page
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


def test_degenerate_english_repetition_and_cleanup():
    """Runaway TrOCR repetition loops ('000 000 ...') and ultra-low-conf specks must be filtered out."""
    assert _is_degenerate_repetition("000 " * 40) is True
    assert _is_degenerate_repetition("400 000 000 000") is True
    assert _is_degenerate_repetition("0 000 0 000 0 000 0 000") is True
    assert _is_degenerate_repetition("00000000") is True
    assert _is_degenerate_repetition("man man man man") is True

    # Real text and numbers must NOT trigger degenerate detection
    assert _is_degenerate_repetition("See Rashi on Bava Kama 24a") is False
    assert _is_degenerate_repetition("1,000,000") is False
    assert _is_degenerate_repetition("100 200 300 400") is False
    assert _is_degenerate_repetition("60") is False
    assert _is_degenerate_repetition("WRITE THE 3 NUMBERS WHO") is False

    # _clean_english_output rejects loops, low-conf bare zeros, and tiny low-conf specks
    assert _clean_english_output("000 " * 20, 0.92) == ("", 0.0)
    assert _clean_english_output("000", 0.45) == ("", 0.0)
    assert _clean_english_output("g.", 0.18) == ("", 0.0)
    assert _clean_english_output("60", 0.85) == ("60", 0.85)
    assert _clean_english_output("Yes, I read all the stories", 0.78) == ("Yes, I read all the stories", 0.78)

    # score_english_hypothesis must score repetition loops at 0.0 (never 1.0!)
    assert score_english_hypothesis("000 000 000 000 000", 0.95) == (0.0, 0.0)
    assert score_english_hypothesis("000", 0.90)[1] == 0.0


def test_trocr_decode_cleans_iam_punctuation_spacing():
    """TrOCR _decode_ids removes IAM-style whitespace before punctuation and contractions."""

    class _StubSP:
        def __init__(self, out: str):
            self.out = out

        def decode(self, _ids):
            return self.out

    rec = EnglishRecognizer()
    rec._sp = _StubSP("yes , I read All the stories .")
    assert rec._decode_ids([10]) == "yes, I read All the stories."

    rec._sp = _StubSP("don 't forget ( note ) !")
    assert rec._decode_ids([10]) == "don't forget (note)!"


def test_trocr_preprocessing_normalizes_dim_gray_paper():
    """Dim shadowed phone-photo paper (~170-190) is normalized cleanly to bright white before TrOCR."""
    import numpy as np

    font = _get_font(40)
    img = Image.new("RGB", (600, 120), (178, 178, 174))
    draw = ImageDraw.Draw(img)
    draw.text((120, 35), "CREATIVE WRITING", fill=(65, 65, 68), font=font)

    tensor = _preprocess_trocr_image(img)
    assert tuple(tensor.shape) == (3, 384, 384)
    # 90th percentile (paper background) should be normalized near bright white (+0.85..+1.0 in [-1, 1])
    bg_val = float(np.percentile(tensor.numpy(), 90))
    ink_val = float(np.percentile(tensor.numpy(), 2))
    assert bg_val > 0.82
    assert ink_val < -0.10


def test_segment_page_filters_blank_fill_in_lines_and_hollow_checkboxes():
    """Blank fill-in underlines and empty rectangular checkboxes are dropped while real text and letters survive."""
    font = _get_font(40)
    img = Image.new("RGB", (1200, 1300), (192, 192, 188))
    d = ImageDraw.Draw(img)
    d.text((380, 120), "CREATIVE WRITING", fill=(45, 45, 48), font=font)
    # Empty drawn checkbox [ ] to the left of text
    d.rectangle([(80, 260), (190, 325)], outline=(45, 45, 48), width=3)
    d.text((260, 270), "YES, I READ ALL THE STORIES", fill=(45, 45, 48), font=font)
    d.text((200, 410), "WRITE THE 3 NUMBERS WHO", fill=(45, 45, 48), font=font)
    d.text((220, 500), "YOU FELT WERE THE BEST", fill=(45, 45, 48), font=font)
    # Three slightly slanted blank fill-in lines that must NOT be boxed
    d.line([(200, 680), (390, 672)], fill=(45, 45, 48), width=3)
    d.line([(470, 676), (670, 668)], fill=(45, 45, 48), width=4)
    d.line([(750, 674), (950, 682)], fill=(45, 45, 48), width=3)
    # Numbered blank line: the '1.' must survive while the blank line is ignored
    d.text((200, 820), "1.", fill=(45, 45, 48), font=font)
    d.line([(255, 855), (560, 852)], fill=(45, 45, 48), width=3)
    # Standalone rounded letters O and 0 must NOT be mistaken for hollow checkboxes
    d.text((200, 960), "O", fill=(45, 45, 48), font=font)
    d.text((200, 1080), "0", fill=(45, 45, 48), font=font)

    _, boxes, _ = segment_page(img)
    # Expect exactly 7 boxes: 4 text lines + '1.' + 'O' + '0' (zero blank lines, zero checkbox!)
    assert len(boxes) == 7
    # Verify the 'YES, I READ...' box starts near x=260, NOT x=80 (checkbox not merged in)
    yes_box = min(boxes, key=lambda b: abs(b.y - 270))
    assert yes_box.x >= 220
    # Verify no box sits on the blank fill-in line row (y ~ 668..682)
    assert all(not (640 <= b.y <= 710) for b in boxes)


def test_web_template_english_mode_hides_torah_chips_and_calibrates_cutoff():
    """Web Studio hides Hebrew Torah quick-insert chips in English-only mode and calibrates TrOCR cutoff."""
    html = (ROOT_DIR / "web" / "templates" / "index.html").read_text(encoding="utf-8")
    assert 'torahChipsBar.classList.toggle("hidden", mode === "en")' in html
    assert "mostlyEnglish" in html


@pytest.mark.skipif(
    not english_model_exists(),
    reason="Offline English TrOCR weights not present",
)
def test_end_to_end_dim_paper_form_no_zero_hallucinations():
    """Dim gray form with checkbox and blank fill-in lines produces clean English with zero '000' loops."""
    engine = OCREngine()
    font = _get_font(40)
    img = Image.new("RGB", (1200, 950), (190, 190, 186))
    d = ImageDraw.Draw(img)
    d.text((380, 120), "CREATIVE WRITING", fill=(55, 55, 58), font=font)
    d.rectangle([(80, 260), (190, 325)], outline=(55, 55, 58), width=3)
    d.text((260, 270), "YES, I READ ALL THE STORIES", fill=(55, 55, 58), font=font)
    d.text((200, 410), "WRITE THE 3 NUMBERS WHO", fill=(55, 55, 58), font=font)
    d.text((220, 500), "YOU FELT WERE THE BEST", fill=(55, 55, 58), font=font)
    d.line([(200, 680), (390, 672)], fill=(55, 55, 58), width=3)
    d.line([(470, 676), (670, 668)], fill=(55, 55, 58), width=4)
    d.line([(750, 674), (950, 682)], fill=(55, 55, 58), width=3)

    res = engine.recognize_page(
        img,
        auto_crop_desk=False,
        auto_orient=False,
        verify_180=False,
        language_mode="en",
    )
    text_lower = res["full_text"].lower()
    assert len(res["lines"]) == 4
    assert "000" not in text_lower
    assert "creative writing" in text_lower
    assert "yes, i read all the stories" in text_lower
    assert "you felt were the best" in text_lower


def test_english_beam_lm_rescoring_and_trocr_base_resolution(tmp_path, monkeypatch):
    """Beam LM rescoring breaks near-ties toward valid English words and trocr-base dirs resolve cleanly."""
    # 1. Beam rescorer favors real English word over near-tied non-word & rejects repetition loops
    best_txt, best_conf = _select_best_english_beam([
        ("WRITE THE 3 NUBRIS WHO", -0.25),
        ("WRITE THE 3 NUMBERS WHO", -0.28),
        ("000 000 000 000", -0.05),
    ])
    assert best_txt == "WRITE THE 3 NUMBERS WHO"
    assert 0.5 < best_conf <= 1.0

    # Strongly decisive acoustic winner (proper noun / transliteration) is NOT overridden
    decisive_txt, _ = _select_best_english_beam([
        ("Chaim Yankel", -0.05),
        ("the best", -0.95),
    ])
    assert decisive_txt == "Chaim Yankel"

    # 2. Both trocr-small (SentencePiece) and trocr-base (HF BPE tokenizer) directories validate
    small_dir = tmp_path / ENGLISH_MODEL_DIRNAME
    small_dir.mkdir()
    (small_dir / "config.json").write_text("{}", encoding="utf-8")
    (small_dir / "sentencepiece.bpe.model").write_bytes(b"sp")
    (small_dir / "model.safetensors").write_bytes(b"w")

    base_dir = tmp_path / ENHANCED_ENGLISH_MODEL_DIRNAME
    base_dir.mkdir()
    (base_dir / "config.json").write_text("{}", encoding="utf-8")
    (base_dir / "vocab.json").write_text("{}", encoding="utf-8")
    (base_dir / "merges.txt").write_text("", encoding="utf-8")
    (base_dir / "model.safetensors").write_bytes(b"w")

    assert _is_valid_trocr_dir(str(small_dir)) is True
    assert _is_valid_trocr_dir(str(base_dir)) is True
    assert _detect_trocr_variant(str(small_dir)) == "small"
    assert _detect_trocr_variant(str(base_dir)) == "base"

    monkeypatch.delenv("OHR_HAKSAV_ENGLISH_MODEL_DIR", raising=False)
    monkeypatch.delenv("OHR_HAKSAV_ENGLISH_MODEL", raising=False)
    # Auto mode prefers installed trocr-base-handwritten
    assert resolve_english_model_dir(str(tmp_path)) == str(base_dir)
    assert get_english_model_variant(str(tmp_path)) == "base"

    # Explicit 'small' preference overrides back to trocr-small-handwritten
    monkeypatch.setenv("OHR_HAKSAV_ENGLISH_MODEL", "small")
    assert resolve_english_model_dir(str(tmp_path)) == str(small_dir)
    assert get_english_model_variant(str(tmp_path)) == "small"

    # HF tokenizer path in _decode_ids cleans IAM punctuation spacing identically
    class _StubHFTokenizer:
        def decode(self, _ids, skip_special_tokens=True):
            return "creative writing , don 't stop !"

    rec = EnglishRecognizer(model_dir=str(base_dir))
    rec._hf_tokenizer = _StubHFTokenizer()
    assert rec._decode_ids([1, 2, 3]) == "creative writing, don't stop!"


def test_single_edge_dark_desk_trim_preserves_clean_pages():
    """Single-edge dark desk strips are trimmed with exact offset mapping without cropping clean pages."""
    eng = OCREngine()

    # Right-edge-only dark wood strip (both wide and narrow single-edge desk strips)
    right_desk = Image.new("RGB", (1000, 1200), (195, 195, 190))
    d = ImageDraw.Draw(right_desk)
    d.rectangle([(930, 0), (1000, 1200)], fill=(65, 55, 48))
    d.text((120, 200), "CREATIVE WRITING", fill=(45, 45, 48), font=_get_font(40))
    cropped_r, info_r = eng.crop_document_if_desk_with_map(right_desk)
    assert info_r["mode"] == "crop"
    assert info_r["offset_x"] == 0
    assert 880 <= cropped_r.size[0] <= 935

    # Narrow single-edge wood sliver (border_mean delta < 25 — specifically exercises single-edge trimmer!)
    sliver_desk = Image.new("RGB", (1000, 1200), (195, 195, 190))
    ds = ImageDraw.Draw(sliver_desk)
    ds.rectangle([(972, 0), (1000, 1200)], fill=(105, 98, 92))
    cropped_s, info_s = eng.crop_document_if_desk_with_map(sliver_desk)
    assert info_s["mode"] == "crop"
    assert info_s["offset_x"] == 0
    assert 950 <= cropped_s.size[0] <= 974

    # Left-edge-only dark desk strip records exact offset_x for inverse box mapping
    left_desk = Image.new("RGB", (1000, 1200), (195, 195, 190))
    dl = ImageDraw.Draw(left_desk)
    dl.rectangle([(0, 0), (65, 1200)], fill=(60, 52, 46))
    cropped_l, info_l = eng.crop_document_if_desk_with_map(left_desk)
    assert info_l["mode"] == "crop"
    assert 60 <= info_l["offset_x"] <= 95
    assert cropped_l.size[0] == 1000 - info_l["offset_x"]

    # Clean white page with dark text near margins must NOT be cropped
    clean = Image.new("RGB", (1000, 1200), (245, 245, 242))
    dc = ImageDraw.Draw(clean)
    dc.text((18, 120), "Left margin text", fill="black", font=_get_font(36))
    dc.text((740, 220), "Right text", fill="black", font=_get_font(36))
    cropped_c, info_c = eng.crop_document_if_desk_with_map(clean)
    assert info_c["mode"] == "identity"
    assert cropped_c.size == clean.size
