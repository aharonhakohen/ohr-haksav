# -*- coding: utf-8 -*-
"""Tests for the Windows installer license checkbox fix and offline typed/printed Hebrew + English OCR."""

from __future__ import annotations

import io
import os
import sys

import cv2
import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.ocr_engine import HANDWRITING_PRESETS, OCREngine
from core.printed_ocr import (
    detect_line_language,
    printed_model_exists,
    visual_to_logical_bidi,
)


def _win_font(name: str) -> str | None:
    path = os.path.join(r"C:\Windows\Fonts", name)
    return path if os.path.isfile(path) else None


def _render_page(visual_lines: list[str], font_path: str, size: int = 36, width: int = 1400, gap: int = 72) -> Image.Image:
    height = 90 + len(visual_lines) * gap
    img = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype(font_path, size)
    y = 45
    for ln in visual_lines:
        draw.text((60, y), ln, fill=(15, 15, 15), font=font)
        y += gap
    return img


# ---------------------------------------------------------------------------
# 1. Windows Setup Wizard license checkbox regression test
# ---------------------------------------------------------------------------

def test_installer_license_checkbox_enables_next_when_checked():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QApplication, QWizard
    from installer.setup_gui import ModernSetupWizard

    app = QApplication.instance() or QApplication([])
    wizard = ModernSetupWizard("")
    try:
        wizard.show()
        app.processEvents()

        next_btn = wizard.button(QWizard.WizardButton.NextButton)
        welcome_page = wizard.page(0)
        assert wizard.currentId() == 0
        assert wizard.chk_accept_terms.isChecked() is True
        assert welcome_page.isComplete() is True
        assert welcome_page.validatePage() is True
        assert next_btn.isEnabled() is True

        # Unchecking must disable Next and block advancing
        wizard.chk_accept_terms.setChecked(False)
        app.processEvents()
        assert welcome_page.isComplete() is False
        assert welcome_page.validatePage() is False
        assert next_btn.isEnabled() is False

        # Re-checking must re-enable Next cleanly
        wizard.chk_accept_terms.setChecked(True)
        app.processEvents()
        assert welcome_page.isComplete() is True
        assert welcome_page.validatePage() is True
        assert next_btn.isEnabled() is True
    finally:
        wizard.close()


# ---------------------------------------------------------------------------
# 2. Pure-Python visual-to-logical BiDi conversion & homoglyph repair
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "visual,base_dir,expected",
    [
        # Pure Hebrew RTL
        ('אמק אבב תכסמ - ג רועיש ד"סב', "auto", 'בס"ד שיעור ג - מסכת בבא קמא'),
        ('םלשל בייח קיזמה לכ אבר רמא', "auto", "אמר רבא כל המזיק חייב לשלם"),
        # Pure English LTR
        ("Chapter 1: Introduction to Jewish Law", "auto", "Chapter 1: Introduction to Jewish Law"),
        # Mixed RTL lines with inline English, digits, and mirrored parens
        ("ןייע page 24a אבר רמא", "auto", "אמר רבא page 24a עיין"),
        ('ד"סב - Summary of אמק אבב', "auto", 'בבא קמא Summary of - בס"ד'),
        ("(24 ףד) םש ארמגב", "auto", "בגמרא שם (דף 24)"),
        ("2026 תנש - רועיש 12", "auto", "12 שיעור - שנת 2026"),
        ("12:30 ןייע", "rtl", "עיין 12:30"),
        # Mixed LTR lines with inline Hebrew and gershayim/geresh
        ("13) From the קוספ of הליל תוצח we learn:", "auto", "13) From the פסוק of חצות לילה we learn:"),
        ("13) From the קוoפ of הליל תוצח we learn:", "auto", "13) From the פסוק of חצות לילה we learn:"),
        ('See Rashi (קיזמה ה"ד) on daf 24b.', "auto", 'See Rashi (ד"ה המזיק) on daf 24b.'),
        ("See 'סות on daf 24a.", "ltr", "See תוס' on daf 24a."),
        ("The word 'קוספ' means verse.", "ltr", "The word 'פסוק' means verse."),
    ],
)
def test_visual_to_logical_bidi(visual: str, base_dir: str, expected: str):
    assert visual_to_logical_bidi(visual, base_dir=base_dir) == expected


def test_detect_line_language():
    assert detect_line_language("אמר רבא") == "he"
    assert detect_line_language("Chapter 1 notes") == "en"
    assert detect_line_language('See Rashi (ד"ה המזיק) on daf 24b.') == "mixed"


# ---------------------------------------------------------------------------
# 3. End-to-end typed/printed OCR (Hebrew, English, mixed, auto-rescue, 180°)
# ---------------------------------------------------------------------------

def test_presets_include_typed_modes():
    assert {"typed_print", "typed_he", "typed_en"}.issubset(set(HANDWRITING_PRESETS.keys()))
    assert HANDWRITING_PRESETS["typed_print"]["doc_mode"] == "printed"
    assert HANDWRITING_PRESETS["typed_he"]["language_mode"] == "he"
    assert HANDWRITING_PRESETS["typed_en"]["language_mode"] == "en"


@pytest.mark.skipif(not printed_model_exists(), reason="heocr_lines_modern.onnx not downloaded")
def test_printed_ocr_typed_english_and_hebrew_and_mixed():
    arial = _win_font("arial.ttf")
    david = _win_font("david.ttf")
    if not arial or not david:
        pytest.skip("Windows Arial/David fonts not present")

    eng = OCREngine()

    # English typed page
    en_page = _render_page(
        [
            "Chapter 1: Introduction to Jewish Law",
            "The Talmud discusses this question on page 24a.",
            "Please review notes before the shiur on Monday.",
        ],
        arial,
        size=34,
    )
    res_en = eng.recognize_page(
        en_page,
        handwriting_preset="typed_en",
        auto_crop_desk=False,
        auto_orient=False,
        verify_180=False,
    )
    assert res_en["doc_mode"] == "printed"
    en_text = res_en["full_text"]
    assert "Chapter 1: Introduction to Jewish Law" in en_text
    assert "The Talmud discusses this question on page 24a." in en_text
    assert "Please review notes before the shiur on Monday." in en_text

    # Hebrew typed page (with slight phone-photo simulation: shadow + tilt + blur + JPEG)
    he_vis = [
        'אמק אבב תכסמ - ג רועיש ד"סב',
        "םלשל בייח קיזמה לכ אבר רמא",
        'י"שר תודוסי יפל לודג קוליח שי יכ הארנ',
    ]
    he_img = _render_page(he_vis, david, size=36)
    arr = np.asarray(he_img, dtype=np.float32)
    grad = np.linspace(0.78, 1.0, arr.shape[1])[None, :, None]
    he_noisy = Image.fromarray(np.clip(arr * grad, 0, 255).astype(np.uint8)).rotate(
        1.5, resample=Image.BICUBIC, fillcolor=(242, 242, 242)
    ).filter(ImageFilter.GaussianBlur(radius=0.4))
    ok, buf = cv2.imencode(".jpg", np.asarray(he_noisy), [int(cv2.IMWRITE_JPEG_QUALITY), 75])
    assert ok
    he_noisy = Image.fromarray(cv2.imdecode(buf, cv2.IMREAD_COLOR))

    res_he = eng.recognize_page(
        he_noisy,
        handwriting_preset="typed_he",
        auto_crop_desk=False,
        auto_orient=False,
        verify_180=False,
    )
    assert res_he["doc_mode"] == "printed"
    he_text = res_he["full_text"]
    assert "מסכת בבא קמא" in he_text
    assert "אמר רבא כל המזיק חייב לשלם" in he_text
    assert "נראה כי יש חילוק גדול" in he_text

    # Mixed Hebrew + English typed page via typed_print
    mix_page = _render_page(
        [
            'אמק אבב תכסמ - ג רועיש ד"סב',
            "See Tosafos daf 24a for full discussion.",
            "13) From the קוספ of הליל תוצח we learn:",
        ],
        arial,
        size=34,
    )
    res_mix = eng.recognize_page(
        mix_page,
        handwriting_preset="typed_print",
        auto_crop_desk=False,
        auto_orient=False,
        verify_180=False,
    )
    assert res_mix["doc_mode"] == "printed"
    mix_text = res_mix["full_text"]
    assert "מסכת בבא קמא" in mix_text
    assert "See Tosafos daf 24a for full discussion." in mix_text
    assert "פסוק" in mix_text
    assert "חצות לילה" in mix_text

    # Region scan on a single typed Hebrew line
    first_box = res_he["lines"][1]["box"]
    reg_res = eng.recognize_region(
        he_noisy,
        (
            max(0, first_box["x"] - 8),
            max(0, first_box["y"] - 8),
            first_box["w"] + 16,
            first_box["h"] + 16,
        ),
        handwriting_preset="typed_he",
    )
    assert "אמר רבא" in reg_res["full_text"]

    # Upside-down typed Hebrew page auto-flips 180° upright
    res_flip = eng.recognize_page(
        he_img.rotate(180),
        handwriting_preset="typed_he",
        auto_crop_desk=False,
        auto_orient=False,
        verify_180=True,
    )
    assert res_flip["flipped_180"] is True
    assert "אמר רבא כל המזיק חייב לשלם" in res_flip["full_text"]


@pytest.mark.skipif(not printed_model_exists(), reason="heocr_lines_modern.onnx not downloaded")
def test_auto_preset_rescues_typed_hebrew_from_handwriting_gibberish():
    david = _win_font("david.ttf")
    if not david:
        pytest.skip("Windows David font not present")

    eng = OCREngine()
    if not os.path.isfile(eng.checkpoint_path):
        pytest.skip("Mishkefet checkpoint not present")

    he_page = _render_page(
        [
            "ספדומ טסקט תקידב םלוע םולש",
            'אמק אבב תכסמב א רועיש ד"סב',
            "םלשל בייח קיזמה לכ אבר רמא",
        ],
        david,
        size=40,
    )
    res = eng.recognize_page(
        he_page,
        handwriting_preset="auto",
        language_mode="he",
        auto_crop_desk=False,
        auto_orient=False,
        verify_180=False,
    )
    assert "שלום עולם בדיקת טקסט מודפס" in res["full_text"]
    assert "בבא קמא" in res["full_text"]
    assert "אמר רבא כל המזיק חייב לשלם" in res["full_text"]
    assert res["doc_mode"] == "printed"


def test_web_health_reports_printed_model_and_region_accepts_preset():
    from fastapi.testclient import TestClient
    from web.app import app

    client = TestClient(app)
    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert "printed_model_available" in data
    assert data["printed_model_available"] == printed_model_exists()

    html = client.get("/").text
    assert 'value="typed_print"' in html
    assert 'value="typed_he"' in html
    assert 'value="typed_en"' in html
