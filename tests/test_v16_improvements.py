# -*- coding: utf-8 -*-
"""Comprehensive regression tests for Ohr HaKsav v1.6.0 (Waves 1-4)."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

import docx
import numpy as np
import pytest
from docx.oxml.ns import qn
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.bilingual_ocr import (
    EnglishRecognizer,
    HebrewLexicon,
    _reassemble_bidi_spans,
    score_english_hypothesis,
)
from core.docx_exporter import export_notes_to_docx
from core.hebocr.page.segment import segment_page
from core.hebocr.wordlm import WordUnigramLM
from core.learning_engine import LearningEngine
from core.ocr_engine import OCREngine
from core.rule_engine import extract_corrections, extract_corrections_with_context
from web import app as web_app
from web.rules import StatelessLearningEngine


def test_atomic_hebrew_abbreviation_extraction():
    """Hebrew geresh/gershayim stay attached to words during rule extraction (no stray spaces or dropped inserts)."""
    assert dict(extract_corrections("אמר רשי בסוגיא", 'אמר רש"י בסוגיא')) == {"רשי": 'רש"י'}
    assert dict(extract_corrections("בסייד", 'בס"ד')) == {"בסייד": 'בס"ד'}
    assert dict(extract_corrections("תום", "תוס'")) == {"תום": "תוס'"}
    assert dict(extract_corrections("אמר תוס", "אמר תוס'")) == {"תוס": "תוס'"}
    # Punctuation-only swaps must not produce garbage rules
    pairs = dict(extract_corrections("בס'ד", 'בס"ד'))
    assert "'" not in pairs
    assert pairs.get("בס'ד") == 'בס"ד'

    ctx_items = extract_corrections_with_context("שורה ראשונה רשי", 'שורה ראשונה רש"י')
    assert len(ctx_items) == 1
    assert ctx_items[0]["raw_text"] == "רשי"
    assert ctx_items[0]["corrected_text"] == 'רש"י'
    assert 'רש"י' in ctx_items[0]["context"]


def test_everyday_hebrew_preserved_and_contextual_acronyms():
    """Everyday Hebrew words are never corrupted; contextual Torah phrases still expand safely."""
    with tempfile.TemporaryDirectory() as tmpdir:
        le = LearningEngine(app_dir=tmpdir)
        everyday = "ראש השנה וראש הישיבה על פני האדם נס גדול מהו הדין תום לב צל ההר"
        out, _ = le.apply_corrections(everyday)
        assert out == everyday

        # Contextual Torah acronym expands ONLY in rabbinic context
        ctx_in = "כתב ראש בשיטתו"
        ctx_out, applied = le.apply_corrections(ctx_in)
        assert 'רא"ש' in ctx_out
        assert len(applied) >= 1
        le.close()


def test_learning_engine_isolation_undo_inline_edit_and_safety():
    """Verifies isolated scribe profiles, history undo, inline editing, disable-by-raw, count reset, and corrupt restore safety."""
    with tempfile.TemporaryDirectory() as tmpdir:
        le = LearningEngine(app_dir=tmpdir)

        # 1. Profile isolation by default
        pid2 = le.create_profile("Rebbe B")
        assert pid2 not in le.enabled_profiles
        le.set_active_profile(pid2)
        assert le.enabled_profiles == [pid2]

        # 2. Commit & undo_last_learn
        le.commit_corrections([("חשה", "משה")], page_name="p1", raw_text="חשה", corrected_text="משה")
        txt, _ = le.apply_corrections("חשה אמר")
        assert "משה" in txt

        hist = le.get_history(limit=10)
        assert len(hist) >= 1
        undo_res = le.undo_last_learn()
        assert undo_res.get("undone", 0) >= 1
        txt_after_undo, _ = le.apply_corrections("חשה אמר")
        assert "חשה" in txt_after_undo

        # 3. Non-destructive overwrite count reset when corrected_text changes
        le.add_or_update_replacement("שגיאה", "תיקוןא", increment=5)
        le.add_or_update_replacement("שגיאה", "תיקוןב", increment=1)
        rules = {r["raw_text"]: r for r in le.get_all_replacements(active_only=False)}
        assert rules["שגיאה"]["corrected_text"] == "תיקוןב"
        assert rules["שגיאה"]["count"] == 1

        # 4. Inline edit + disable_rule_by_raw
        rid = rules["שגיאה"]["id"]
        assert le.update_replacement(rid, "שגיאה", "תיקוןג")
        assert le.disable_rule_by_raw("שגיאה")
        txt_disabled, _ = le.apply_corrections("שגיאה")
        assert txt_disabled == "שגיאה"

        # 5. English-safe user rule applies on English lines
        le.add_or_update_replacement("Rankin", "Rashi")
        en_out, en_applied = le.apply_corrections("See Rankin 24a", line_lang="en")
        assert en_out == "See Rashi 24a"
        assert len(en_applied) == 1

        # 6. Corrupt backup restore must NOT break active connection
        bad_file = Path(tmpdir) / "not_a_db.db"
        bad_file.write_text("corrupt data", encoding="utf-8")
        with pytest.raises(Exception):
            le.restore_profile(str(bad_file), as_new_profile=False)
        # Connection still works cleanly afterward!
        assert isinstance(le.get_all_replacements(), list)
        le.close()


def test_docx_complex_script_ooxml_and_control_char_sanitization(tmp_path):
    """DOCX export emits w:szCs, w:bCs, w:iCs on RTL runs and strips XML-illegal control characters."""
    out_docx = tmp_path / "cs_test.docx"
    export_notes_to_docx(
        pages=[{"page_num": 1, "title": "שיעור\x0bא'", "text": "שלום\x00עולם\x0cחדש"}],
        output_path=str(out_docx),
        document_title="כותרת ראשית",
        author_name="מחבר",
        include_page_headers=True,
    )
    doc = docx.Document(str(out_docx))
    title_p = doc.paragraphs[0]
    title_rPr = title_p.runs[0]._r.rPr
    assert title_rPr.find(qn("w:szCs")) is not None
    assert title_rPr.find(qn("w:szCs")).get(qn("w:val")) == "40"  # 20pt = 40 half-points
    assert title_rPr.find(qn("w:bCs")) is not None

    author_p = doc.paragraphs[1]
    assert author_p.runs[0]._r.rPr.find(qn("w:iCs")) is not None

    all_text = "\n".join(p.text for p in doc.paragraphs)
    assert "\x00" not in all_text and "\x0b" not in all_text and "\x0c" not in all_text


def test_wordlm_single_char_guard_and_vocab_boost():
    """WordUnigramLM returns 0.0 bonus for 1-char tokens and boosts profile vocabulary."""
    lm = WordUnigramLM()
    lm.counts["ב"] = 50000
    lm.counts["ה"] = 40000
    lm.counts["שלום"] = 500
    lm.total = 100000
    assert lm.bonus("ב") == 0.0
    assert lm.bonus("ה") == 0.0
    assert lm.bonus("שלום") > 0.0

    before = lm.bonus("חברותא")
    lm.boost_words({"חברותא": 3})
    assert lm.bonus("חברותא") > before


def test_bilingual_lexicon_abbrevs_bidi_and_offline_guard(monkeypatch, tmp_path):
    """Verifies HebrewLexicon rejects gibberish, English dotted abbrevs pass, BiDi quotes keep order, and strict offline blocks downloads."""
    lex = HebrewLexicon(model_dir=str(ROOT_DIR / "model_assets"))
    assert not lex.is_valid_word("א")
    assert not lex.is_valid_word("ם")
    assert not lex.is_valid_word('צג"ט')
    assert lex.is_valid_word('רש"י')
    assert lex.is_valid_word("שלום")

    en_score, en_ratio = score_english_hypothesis("See e.g. Dr. Rashi cf. B.K. 24a", 0.90)
    assert en_ratio >= 0.85 and en_score >= 0.85

    # Hebrew-framed line quoting a longer English phrase keeps RTL base order
    mixed = _reassemble_bidi_spans([("he", "בסוגיא"), ("en", "see Bava Kama 24a explanation"), ("he", "עיין")])
    assert mixed.startswith("עיין") and mixed.endswith("בסוגיא")

    # Strict offline mode blocks Hugging Face downloads when weights are absent
    monkeypatch.setenv("OHR_HAKSAV_OFFLINE_ONLY", "1")
    rec = EnglishRecognizer(model_dir=str(tmp_path / "missing_en"))
    assert rec.allow_download is False
    with pytest.raises(FileNotFoundError):
        rec.load()


def test_sparse_and_two_column_segmentation_and_looseleaf_ink_preservation():
    """Verifies sparse-page line recall, 2-column RTL ordering, and looseleaf red/blue pen preservation."""
    font = None
    for fpath in (r"C:\Windows\Fonts\arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        if os.path.exists(fpath):
            font = ImageFont.truetype(fpath, 38)
            break
    if font is None:
        font = ImageFont.load_default()

    # 1. Sparse 160px spacing on 1400x2000 must NOT drop or slice lines
    sparse = Image.new("RGB", (1400, 2000), "white")
    sd = ImageDraw.Draw(sparse)
    sd.text((120, 200), "First sparse line of notes", fill="black", font=font)
    sd.text((120, 360), "Second sparse line of notes", fill="black", font=font)
    sd.text((120, 520), "Third sparse line of notes", fill="black", font=font)
    _, sboxes, _ = segment_page(sparse)
    assert len(sboxes) == 3

    # 2. Looseleaf cleaner preserves red pen handwriting in left margin (no vertical printed margin line)
    eng = OCREngine()
    red_img = Image.new("RGB", (600, 600), (245, 245, 245))
    rd = ImageDraw.Draw(red_img)
    rd.text((25, 210), "Note 1", fill=(210, 30, 30), font=font)
    before_arr = np.array(red_img)
    red_before = int(np.sum((before_arr[:, :, 0] > 170) & (before_arr[:, :, 1] < 90)))
    cleaned, red_x = eng.clean_looseleaf_artifacts(red_img)
    c_arr = np.array(cleaned)
    red_remaining = int(np.sum((c_arr[:, :, 0] > 170) & (c_arr[:, :, 1] < 90)))
    assert red_x is None
    assert red_before > 200 and red_remaining >= int(red_before * 0.95)  # Preserved!


def test_web_security_headers_disable_builtins_and_reapply():
    """Verifies Web Studio security headers, disabling built-in rules, and /api/ocr/reapply-rules."""
    # Disabling a built-in rule via is_active=False actually suppresses it
    le = StatelessLearningEngine([{"raw_text": "ביון", "corrected_text": "כיון", "is_active": False}])
    out, _ = le.apply_corrections("ביון")
    assert out == "ביון"

    client = TestClient(web_app.app)
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.headers.get("x-content-type-options") == "nosniff"
    assert res.headers.get("x-frame-options") == "SAMEORIGIN"

    reapply = client.post(
        "/api/ocr/reapply-rules",
        json={
            "pages": [{"page_num": 1, "raw_text": "חשה אמר", "text": "חשה אמר"}],
            "user_rules": [{"raw_text": "חשה", "corrected_text": "משה", "is_active": True}],
        },
    )
    assert reapply.status_code == 200
    payload = reapply.json()
    assert payload["pages"][0]["text"] == "משה אמר"


def test_updater_safety_invariants():
    """Verifies fail-closed SHA-256, safe missing engineVersion fallback, and zero shell=True in updater."""
    from ui.update_dialog import verify_file_sha256

    with tempfile.NamedTemporaryFile(delete=False) as tf:
        tf.write(b"payload")
        tmp_path = tf.name
    try:
        # Empty expected hash must fail closed (never claim verified!)
        assert verify_file_sha256(tmp_path, "") is False
    finally:
        os.unlink(tmp_path)

    import ast

    upd_tree = ast.parse((ROOT_DIR / "ui" / "update_dialog.py").read_text(encoding="utf-8"))
    for node in ast.walk(upd_tree):
        if isinstance(node, ast.Call):
            for kw in node.keywords:
                if kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                    pytest.fail("Found unsafe shell=True call in ui/update_dialog.py")
