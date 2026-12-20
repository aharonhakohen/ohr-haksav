# -*- coding: utf-8 -*-
"""Regression tests for real-world Hebrew cursive OCR bugs:
- Orphan descender/ruled-line sliver filtering in segment_page()
- TrOCR alphabet-sequence hallucination rejection & majority-Hebrew sliver guard
- PyQt6 RTL wrapped-line alignment (AlignRight | AlignAbsolute)
- Safe Torah/Aramaic default abbreviations, cursive typos, and WordLM priors
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.bilingual_ocr import (
    HebrewLexicon,
    _clean_english_output,
    _is_degenerate_repetition,
    recognize_lines_bilingual,
)
from core.hebocr.page.segment import LineBox, _filter_orphan_slivers, segment_page
from core.learning_engine import LearningEngine
from core.rule_engine import (
    BUILTIN_CURSIVE_FIXES,
    DEFAULT_CORRECTIONS,
    TORAH_ARAMAIC_DOMAIN_VOCAB,
)
from web.rules import StatelessLearningEngine


def test_filter_orphan_descender_sliver_drops_tails_keeps_real_lines():
    """A thin sparse descender-tail strip right beneath a full line is dropped while real short lines survive."""
    binary = np.zeros((400, 900), dtype=np.uint8)
    # Full line spanning x=100..800, y=100..140 (height 40)
    binary[100:140, 100:800] = 255
    # Thin descender sliver right below it (y=148..162, height 14) with 5 sparse 4px tail tips
    for tx in (150, 290, 460, 610, 740):
        binary[148:162, tx : tx + 4] = 255
    # Thin 1px leftover horizontal ruled line connecting the tails
    binary[155:156, 100:800] = 255
    # A genuine short standalone line farther down (x=650..760, y=240..278, height 38)
    binary[240:278, 650:760] = 255
    # A genuine compact short line even if slightly shorter (height 20, dense columns)
    binary[195:213, 660:770] = 255

    boxes = [
        LineBox(100, 100, 700, 40),
        LineBox(100, 148, 700, 14),   # orphan descender + 1px ruled line sliver
        LineBox(660, 195, 110, 18),   # dense short real line
        LineBox(650, 240, 110, 38),   # full-height short real line
    ]
    kept = _filter_orphan_slivers(binary, boxes, pitch=55.0, char_height=36.0)
    assert LineBox(100, 148, 700, 14) not in kept
    assert LineBox(100, 100, 700, 40) in kept
    assert LineBox(660, 195, 110, 18) in kept
    assert LineBox(650, 240, 110, 38) in kept


def test_filter_orphan_sliver_handles_segment_page_descenders():
    """Synthetic page with thick text lines + sparse descender tail strip preserves all real lines."""
    page = np.full((600, 900), 255, dtype=np.uint8)
    for row in range(3):
        y = 120 + row * 90
        for gx in range(120, 780, 22):
            cv2.rectangle(page, (gx, y), (gx + 12, y + 32), 0, -1)
    # Add sparse descenders below the last line separated by a gap (no body ink)
    last_y = 120 + 2 * 90
    for tx in (180, 320, 500, 650, 750):
        cv2.line(page, (tx, last_y + 44), (tx, last_y + 56), 0, 2)

    _, boxes, _ = segment_page(Image.fromarray(page))
    # All 3 real lines remain; the detached tail-only strip is excluded
    real_y = [b.y for b in boxes if b.h >= 24]
    assert len(real_y) == 3
    assert all(b.y < last_y + 38 for b in boxes)


def test_trocr_alphabet_sequence_hallucination_rejected():
    """Ascending single-letter alphabet hallucinations from TrOCR are stripped as degenerate output."""
    assert _is_degenerate_repetition("a b c d e f g h / k. I want to know") is True
    assert _is_degenerate_repetition("A B C D E F") is True
    cleaned, conf = _clean_english_output("a b c d e f g h / k. I want to know", 0.62)
    assert cleaned == "" and conf == 0.0

    # Legitimate English text and short initial lists remain untouched
    assert _is_degenerate_repetition("Rashi explains B.K. 18a in part b") is False
    assert _is_degenerate_repetition("Compare (a) and (b) then see (c)") is False
    kept, kept_conf = _clean_english_output("Rashi explains B.K. 18a", 0.85)
    assert kept == "Rashi explains B.K. 18a" and kept_conf == 0.85


def test_majority_hebrew_page_drops_stray_short_english_hallucination():
    """When a page is overwhelmingly confident Hebrew, a stray low/mid-conf 'it' sliver is dropped."""
    model_dir = os.environ.get("OHR_HAKSAV_MODEL_DIR") or str(ROOT_DIR / "model_assets")
    lex = HebrewLexicon(model_dir=model_dir)
    heb_lines = [
        "בלישה חבל משונה והוא עיקר הדין",
        "כיון שנפסק החבל ממילא משונה הוא",
        "לגבי דליל הוא רגל ואפשר להיות צרורות",
        "נפסק החבל ונשבר הדלי כיון שלא נגע",
        "לכאורה יש להעיר מה שכתב רש\"י כאן",
        "אמאי משלם נזק שלם אם לא נגע הכלי",
        "קרון נחשב כחלק של הבהמה ואמר כן",
        "ד",
    ]
    heb_confs = [0.95, 0.94, 0.93, 0.95, 0.92, 0.93, 0.94, 0.18]

    class _StubHeb:
        def read(self, images, **kwargs):
            return (heb_lines[: len(images)], heb_confs[: len(images)])

    class _StubEn:
        def read(self, images, **kwargs):
            # Return 'it' for the trailing sliver crop regardless of how many lines were skipped
            return ([""] * max(0, len(images) - 1) + ["it"], [0.0] * max(0, len(images) - 1) + [0.45])

    crops = [Image.new("RGB", (200, 40), "white") for _ in heb_lines]
    texts, confs, langs = recognize_lines_bilingual(
        crops,
        hebrew_recognizer=_StubHeb(),
        english_recognizer=_StubEn(),
        lexicon=lex,
        language_mode="he+en",
    )
    assert langs[-1] == "he"
    assert texts[-1] == ""
    assert confs[-1] == 0.0
    assert texts[0] == heb_lines[0]


def test_majority_hebrew_page_preserves_confident_english_citation():
    """High-confidence English citations / longer headings on a Hebrew page are preserved."""
    model_dir = os.environ.get("OHR_HAKSAV_MODEL_DIR") or str(ROOT_DIR / "model_assets")
    lex = HebrewLexicon(model_dir=model_dir)
    heb_lines = [
        "בלישה חבל משונה והוא עיקר הדין",
        "כיון שנפסק החבל ממילא משונה הוא",
        "לגבי דליל הוא רגל ואפשר להיות צרורות",
        "נפסק החבל ונשבר הדלי כיון שלא נגע",
        "אקאמ",
        "גופז",
    ]
    heb_confs = [0.95, 0.94, 0.93, 0.95, 0.15, 0.18]

    class _StubHeb:
        def read(self, images, **kwargs):
            return (heb_lines[: len(images)], heb_confs[: len(images)])

    class _StubEn:
        def read(self, images, **kwargs):
            n = len(images)
            pad = max(0, n - 2)
            return ([""] * pad + ["Bava Kamma 18a", "Summary"][-n:], [0.0] * pad + [0.90, 0.89][-n:])

    crops = [Image.new("RGB", (200, 40), "white") for _ in heb_lines]
    texts, _, langs = recognize_lines_bilingual(
        crops,
        hebrew_recognizer=_StubHeb(),
        english_recognizer=_StubEn(),
        lexicon=lex,
        language_mode="he+en",
    )
    assert texts[4] == "Bava Kamma 18a" and langs[4] == "en"
    assert texts[5] == "Summary" and langs[5] == "en"


def test_safe_torah_rules_and_domain_vocab_priors():
    """Unambiguous Torah abbreviations and cursive fixes apply safely without touching ambiguous words."""
    dc = dict(DEFAULT_CORRECTIONS)
    assert dc["עג"] == 'ע"ג'
    assert dc["עמב"] == 'עמ"ב'
    assert dc["במ"] == 'ב"מ'
    assert dc["אצ"] == 'א"צ'
    assert dc["אהן"] == 'אה"נ'
    for raw, corr in (
        ("שנקגלגל", "שנתגלגל"),
        ("מיקיה", "מיניה"),
        ("צרורון", "צרורות"),
        ("צרורום", "צרורות"),
        ("צרורוך", "צרורות"),
        ("עביין", "עדיין"),
        ("ואפיו", "ואפילו"),
        ("ישלהעיר", "יש להעיר"),
        ("ומילאי", "וממילא"),
    ):
        assert BUILTIN_CURSIVE_FIXES[raw] == corr

    # Ambiguous real Hebrew words must NOT be rewritten unconditionally
    for ambig in ("בליל", "קש", "אם", "בלי", "ציון", "מיה", "קמי", "אפם", "כחלה", "אכיש"):
        assert ambig not in dc
        assert ambig not in BUILTIN_CURSIVE_FIXES

    # High-value Gemara words seeded into WordLM domain vocabulary
    for term in ("דאזלינן", "הלכך", "אמרינן", "שנתגלגל", "מיניה", "הדליל", "הכא", "התם", "אה\"נ", "ב\"מ"):
        assert term in TORAH_ARAMAIC_DOMAIN_VOCAB

    # Verify both Desktop LearningEngine and Web StatelessLearningEngine apply the new fixes
    with tempfile.TemporaryDirectory() as td:
        le = LearningEngine(app_dir=td)
        try:
            out_d, _ = le.apply_corrections("ישלהעיר עמב ואפיו מיקיה צרורון עג במ אהן אצ שנקגלגל עביין ומילאי")
            assert out_d == 'יש להעיר עמ"ב ואפילו מיניה צרורות ע"ג ב"מ אה"נ א"צ שנתגלגל עדיין וממילא'
            # Ambiguous words stay untouched
            ambig_sent = "בליל שבת קש אם בלי ציון מיה קמי אפם כחלה אכיש"
            out_ambig, _ = le.apply_corrections(ambig_sent)
            assert out_ambig == ambig_sent
        finally:
            le.close()

    sle = StatelessLearningEngine([])
    out_w, _ = sle.apply_corrections("ישלהעיר עמב ואפיו מיקיה צרורום")
    assert out_w == 'יש להעיר עמ"ב ואפילו מיניה צרורות'


def test_text_editor_uses_align_absolute_for_rtl():
    """ui/text_editor.py must combine AlignAbsolute with AlignRight/AlignLeft so Qt6 never mirrors RTL wrapping."""
    src = (ROOT_DIR / "ui" / "text_editor.py").read_text(encoding="utf-8")
    assert "AlignRight | Qt.AlignmentFlag.AlignAbsolute" in src
    assert "AlignLeft | Qt.AlignmentFlag.AlignAbsolute" in src
