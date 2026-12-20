# -*- coding: utf-8 -*-
"""Integration and unit tests for the Ohr HaKsav Online Web Studio."""

from __future__ import annotations

import io
import json
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from web.app import _build_recognize_kwargs, _encode_preview_data_url, _humanize_page_title, app
from web.rules import StatelessLearningEngine, extract_corrections, normalize_user_rules


def _make_synthetic_page_png() -> bytes:
    """Create a realistic synthetic looseleaf page image with dark ink strokes."""
    img = Image.new("RGB", (900, 500), (248, 248, 245))
    draw = ImageDraw.Draw(img)
    # Pale blue ruled lines
    for y in (140, 210, 280):
        draw.line([(40, y), (860, y)], fill=(185, 210, 240), width=2)
    # Vertical red margin line on left
    draw.line([(95, 20), (95, 480)], fill=(215, 95, 105), width=2)
    # Dark ink-like cursive blobs across two lines
    for x in range(220, 740, 28):
        draw.line([(x, 115), (x + 12, 134), (x + 18, 118)], fill=(25, 32, 65), width=4)
        draw.line([(x, 185), (x + 10, 204), (x + 20, 190)], fill=(25, 32, 65), width=4)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_web_home_and_health() -> None:
    client = TestClient(app)
    res_home = client.get("/")
    assert res_home.status_code == 200
    assert "Ohr HaKsav Online" in res_home.text
    assert "Download Windows App (Offline)" in res_home.text

    res_health = client.get("/api/health")
    assert res_health.status_code == 200
    data = res_health.json()
    assert data["status"] == "ok"
    assert data["model_available"] is True


def test_stateless_learning_engine_and_extract() -> None:
    raw_rules = json.dumps([
        {"raw_text": "חשה", "corrected_text": "משה", "count": 2, "is_active": True},
        {"raw_text": "לאפעיל", "corrected_text": "לא_יוחלף", "is_active": False},
    ])
    normalized = normalize_user_rules(raw_rules)
    assert len(normalized) == 2

    le = StatelessLearningEngine(normalized)
    text_out, applied = le.apply_corrections("חשה אמר ביון ברור תוס ראש השנה לאפעיל")
    assert "משה" in text_out
    assert "כיון" in text_out
    assert "ברור" in text_out
    assert "תוס'" in text_out
    assert "ראש השנה" in text_out
    assert "לאפעיל" in text_out
    assert len(applied) >= 3

    pairs = extract_corrections("חשה אמר רבינו תום", "משה אמר רבינו תוס")
    pair_dict = {p["raw_text"]: p["corrected_text"] for p in pairs}
    assert pair_dict.get("חשה") == "משה"
    assert pair_dict.get("תום") == "תוס"


def test_extract_rules_endpoint() -> None:
    client = TestClient(app)
    res = client.post(
        "/api/ocr/extract-rules",
        json={"raw_text": "בסייד שיעור א", "corrected_text": 'בס"ד שיעור א\''},
    )
    assert res.status_code == 200
    pairs = res.json()["pairs"]
    assert len(pairs) >= 1


def test_export_docx_all_layouts() -> None:
    client = TestClient(app)
    for layout in ("standard", "continuous", "two_column"):
        res = client.post(
            "/api/ocr/export-docx",
            json={
                "pages": [
                    {"page_num": 1, "title": "שיעור א'", "text": 'בס"ד\nהנה יש לחקור בדברי רש"י.', "date": ""},
                    {"page_num": 2, "title": "שיעור ב'", "text": "ועוד יש להקשות מדברי הרמב\"ם.", "date": ""},
                ],
                "document_title": "חידושי תורה",
                "document_subtitle": "בבא קמא",
                "author_name": "תלמיד",
                "font_name": "David",
                "layout_mode": layout,
                "include_page_headers": True,
            },
        )
        assert res.status_code == 200
        assert "application/vnd.openxmlformats-officedocument.wordprocessingml.document" in res.headers["content-type"]
        with zipfile.ZipFile(io.BytesIO(res.content), "r") as zf:
            for name in zf.namelist():
                if name.endswith((".xml", ".rels")):
                    ET.fromstring(zf.read(name))
            doc_xml = zf.read("word/document.xml").decode("utf-8")
            assert "חידושי תורה" in doc_xml
            assert "רש\"י" in doc_xml or "רש&quot;י" in doc_xml
            if layout == "two_column":
                assert 'w:num="2"' in doc_xml


def test_scan_stream_end_to_end() -> None:
    client = TestClient(app)
    png_bytes = _make_synthetic_page_png()
    res = client.post(
        "/api/ocr/scan-stream",
        files=[("files", ("sample_page.png", png_bytes, "image/png"))],
        data={
            "rotations": "[0]",
            "clean_looseleaf": "true",
            "clean_shadows": "false",
            "high_accuracy": "false",
            "split_spread": "false",
            "auto_orient": "true",
            "user_rules": json.dumps([{"raw_text": "טעות", "corrected_text": "תיקון", "is_active": True}]),
        },
    )
    assert res.status_code == 200
    events = [json.loads(line) for line in res.text.strip().splitlines() if line.strip()]
    types = [ev["type"] for ev in events]
    assert "progress" in types
    assert "page_result" in types
    assert "done" in types
    assert "error" not in types

    page_ev = next(ev for ev in events if ev["type"] == "page_result")
    assert page_ev["page_num"] == 1
    assert page_ev["image_data_url"].startswith("data:image/jpeg;base64,")
    assert isinstance(page_ev["lines"], list)
    assert isinstance(page_ev["full_text"], str)
    assert page_ev["image_width"] > 0 and page_ev["image_height"] > 0


def test_humanize_mobile_camera_page_titles_and_verify_180_english() -> None:
    """Numeric camera shares become 'Page N', user titles stay intact, and English verify_180 is enabled."""
    assert _humanize_page_title("17960600063811269097836975124732", 1) == "Page 1"
    assert _humanize_page_title("IMG_20261130_123456", 2) == "Page 2"
    assert _humanize_page_title("PXL_20261130_173412345", 3) == "Page 3"
    assert _humanize_page_title("d75bae88-4c1a-4b92-8e1f-1234567890ab", 4) == "Page 4"
    assert _humanize_page_title("image", 1) == "Page 1"
    # Meaningful filenames remain untouched
    assert _humanize_page_title("Parshas_Bereishis", 1) == "Parshas_Bereishis"
    assert _humanize_page_title("Shiur 1", 2) == "Shiur 1"

    import threading
    from core.ocr_engine import OCREngine

    kwargs = _build_recognize_kwargs(
        engine=OCREngine(),
        stateless_le=StatelessLearningEngine([]),
        progress_callback=None,
        active_lang="en",
        clean_looseleaf=True,
        clean_shadows=False,
        high_accuracy=False,
        cancel_event=threading.Event(),
    )
    assert kwargs["verify_180"] is True


def test_web_scan_region_endpoint_and_ui_controls() -> None:
    """POST /api/ocr/scan-region re-scans a normalized region and Web UI exposes Remove Line & Region controls."""
    client = TestClient(app)

    res_health = client.get("/api/health")
    assert res_health.status_code == 200
    assert "english_model_variant" in res_health.json()

    res_home = client.get("/")
    assert res_home.status_code == 200
    js_text = (ROOT_DIR / "web" / "static" / "app.js").read_text(encoding="utf-8")
    for token in ("regionScanBtn", "activeBoxDeleteBtn", "removeLineBtn", "undoRemoveLineBtn"):
        assert token in res_home.text
    assert "/api/ocr/scan-region" in js_text

    # Invalid image payload fails cleanly with HTTP 400
    bad = client.post(
        "/api/ocr/scan-region",
        json={
            "image_data_url": "https://example.com/not-a-data-url.jpg",
            "nbox": {"x": 0.1, "y": 0.1, "w": 0.5, "h": 0.2},
            "ocr_language": "en",
        },
    )
    assert bad.status_code == 400

    # Valid region scan over synthetic English page image
    from PIL import ImageFont

    img = Image.new("RGB", (900, 400), (245, 245, 242))
    draw = ImageDraw.Draw(img)
    font = None
    for fpath in (r"C:\Windows\Fonts\arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        if Path(fpath).exists():
            font = ImageFont.truetype(fpath, 40)
            break
    draw.text((120, 140), "Hello Region", fill="black", font=font)
    data_url = _encode_preview_data_url(img)

    res = client.post(
        "/api/ocr/scan-region",
        json={
            "image_data_url": data_url,
            "nbox": {"x": 0.08, "y": 0.25, "w": 0.65, "h": 0.35},
            "ocr_language": "en",
            "clean_looseleaf": False,
            "clean_shadows": False,
            "high_accuracy": False,
            "user_rules": [],
        },
    )
    assert res.status_code == 200
    payload = res.json()
    assert payload["language_mode"] == "en"
    assert "hello" in payload["text"].lower()
    assert len(payload["lines"]) >= 1
    nb = payload["lines"][0]["nbox"]
    assert nb is not None and 0.0 <= nb["x"] <= 1.0 and nb["w"] > 0


def test_cross_app_hub_rtl_and_param_handoff() -> None:
    """Hub back-link preserves lang/theme query params and Hebrew UI toggles <html dir='rtl'>."""
    client = TestClient(app)
    res_home = client.get("/")
    assert res_home.status_code == 200
    js_app = (ROOT_DIR / "web" / "static" / "app.js").read_text(encoding="utf-8")
    js_theme = (ROOT_DIR / "web" / "static" / "theme-init.js").read_text(encoding="utf-8")
    assert 'id="backToHubLink"' in res_home.text
    assert 'data-base-href="' in res_home.text
    assert 'document.documentElement.dir = uiLang === "he" ? "rtl" : "ltr";' in js_app
    assert "syncBackToHubLink()" in js_app
    assert 'sp.get("theme")' in js_theme
    assert 'sp.get("lang")' in js_theme
    assert "→ כל הכלים" in js_app
    assert 'data-i18n-html="privacy_notice"' in res_home.text
    assert "[data-i18n-html]" in js_app
    assert "פרטיות ומהירות" in js_app
    assert "mailto:support@torahdesk.org" in res_home.text
    assert 'id="supportErrorHint"' in res_home.text
    assert "screenshot" in res_home.text.lower()


def test_web_static_assets_draft_autosave_and_full_res_crop() -> None:
    """Extracted static assets load via /static with cache-busting, CSP drops unsafe-inline for scripts, and draft/crop helpers exist."""
    import re

    client = TestClient(app)
    res_home = client.get("/")
    assert res_home.status_code == 200

    # Strict script-src CSP without 'unsafe-inline'
    csp = res_home.headers["Content-Security-Policy"]
    script_src = next(part.strip() for part in csp.split(";") if part.strip().startswith("script-src"))
    assert script_src == "script-src 'self'", f"Unexpected script-src CSP: {script_src}"

    # No inline executable <script> and no inline on*= event handlers
    script_tags = re.findall(r"<script\b[^>]*>", res_home.text, re.I)
    assert all(("src=" in tag or 'type="application/json"' in tag) for tag in script_tags), script_tags
    assert re.findall(r"\bon[a-z]+\s*=", res_home.text, re.I) == []
    assert 'id="app-config" type="application/json"' in res_home.text
    assert 'id="draftBanner"' in res_home.text
    assert 'id="restoreDraftBtn"' in res_home.text
    assert 'id="discardDraftBtn"' in res_home.text

    # Static assets served cleanly with cache-busting hash
    m = re.search(r'/static/app\.js\?v=([0-9a-f]+)', res_home.text)
    assert m, "Missing cache-busted /static/app.js link"
    asset_hash = m.group(1)
    for asset_path in (f"/static/app.js?v={asset_hash}", f"/static/theme-init.js?v={asset_hash}", f"/static/app.css?v={asset_hash}"):
        r = client.get(asset_path)
        assert r.status_code == 200 and len(r.content) > 100

    # IndexedDB draft autosave + full-res crop markers present in extracted app.js
    js_app = (ROOT_DIR / "web" / "static" / "app.js").read_text(encoding="utf-8")
    for marker in ("ohr_haksav_drafts", "DRAFT_AUTOSAVE_DEBOUNCE_MS", "cropFullResRegion", "mapCroppedLinesToPage", "hasUnsavedEditsSinceExport"):
        assert marker in js_app, f"Missing expected feature marker {marker} in web/static/app.js"

    # Full-res metadata emitted by scan-stream
    png_bytes = _make_synthetic_page_png()
    res_scan = client.post(
        "/api/ocr/scan-stream",
        files=[("files", ("meta_check.png", png_bytes, "image/png"))],
        data={"rotations": "[0]", "auto_orient": "false"},
    )
    assert res_scan.status_code == 200
    events = [json.loads(line) for line in res_scan.text.strip().splitlines() if line.strip()]
    page_ev = next(ev for ev in events if ev["type"] == "page_result")
    assert page_ev["source_index"] == 0
    assert page_ev["source_is_pdf"] is False
    assert page_ev["is_spread_split"] is False
    assert page_ev["source_rotation"] in (0, 90, 180, 270)
    assert isinstance(page_ev["flipped_180"], bool)


def test_processing_eta_metadata_and_bilingual_progress_callbacks() -> None:
    """Web scan-stream emits structured ETA/timing metadata and bilingual OCR emits fine-grained ticks."""
    from PIL import Image
    from core.bilingual_ocr import HebrewLexicon, recognize_lines_bilingual
    from web.app import _parse_progress_units

    assert _parse_progress_units("Reading line 4 of 18...") == (4, 18)
    assert _parse_progress_units("Scanning English/mixed line 2 of 6...") == (2, 6)
    assert _parse_progress_units("Reading typed line 3/9...") == (3, 9)
    assert _parse_progress_units("Segmenting handwriting lines...") == (None, None)

    class _CbHebRec:
        def read(self, images, return_confidence=False, emitting_only=False, progress_callback=None, cancel_event=None, **kw):
            n = len(images)
            if progress_callback:
                for i in range(n):
                    progress_callback(20 + int(((i + 1) / n) * 75), 100, f"Reading line {i + 1} of {n}...")
            texts = ["hello"] * n
            confs = [0.40] * n
            return (texts, confs) if return_confidence else texts

    class _CbEnRec:
        def read(self, images, return_confidence=False, progress_callback=None, cancel_event=None, **kw):
            n = len(images)
            if progress_callback:
                for i in range(n):
                    progress_callback(i + 1, n)
            texts = ["Hello world"] * n
            confs = [0.95] * n
            return (texts, confs) if return_confidence else texts

    class _BareEnRec:
        def read(self, images, return_confidence=False, **kw):
            texts = ["Hello"] * len(images)
            confs = [0.95] * len(images)
            return (texts, confs) if return_confidence else texts

    crops = [Image.new("RGB", (60, 20), "white") for _ in range(3)]
    lex = HebrewLexicon(set())

    bi_events = []
    recognize_lines_bilingual(
        crops,
        _CbHebRec(),
        _CbEnRec(),
        lex,
        language_mode="he+en",
        progress_callback=lambda d, t, lbl: bi_events.append((d, t, lbl)),
    )
    pcts = [d for d, _, _ in bi_events]
    assert len(pcts) >= 6
    assert pcts == sorted(pcts)
    assert any("Hebrew line 3 of 3" in lbl for _, _, lbl in bi_events)
    assert any("English/mixed line 3 of 3" in lbl for _, _, lbl in bi_events)

    # Lightweight recognizer without progress_callback/cancel_event still works
    en_texts, en_confs, en_langs = recognize_lines_bilingual(
        crops, _CbHebRec(), _BareEnRec(), lex, language_mode="en",
        progress_callback=lambda d, t, lbl: None,
    )
    assert en_langs == ["en"] * 3
    assert len(en_texts) == len(en_confs) == 3

    client = TestClient(app)
    home = client.get("/")
    assert home.status_code == 200
    for marker in ('id="scanEstimateHint"', 'id="progressMeta"', 'id="progressElapsed"', 'id="progressEta"'):
        assert marker in home.text

    png_bytes = _make_synthetic_page_png()
    res = client.post(
        "/api/ocr/scan-stream",
        files=[("files", ("eta_check.png", png_bytes, "image/png"))],
        data={"rotations": "[0]", "auto_orient": "false"},
    )
    assert res.status_code == 200
    events = [json.loads(line) for line in res.text.strip().splitlines() if line.strip()]
    prog_events = [ev for ev in events if ev["type"] == "progress"]
    assert prog_events
    first_prog = prog_events[0]
    assert first_prog["phase"] in ("model_load", "digital")
    assert isinstance(first_prog["model_warm"], bool)
    assert isinstance(first_prog["elapsed_ms"], int) and first_prog["elapsed_ms"] >= 0
    done_ev = next(ev for ev in events if ev["type"] == "done")
    assert done_ev["phase"] == "done"
    assert isinstance(done_ev["elapsed_ms"], int) and done_ev["elapsed_ms"] >= 0


def test_robots_opengraph_brand_png_and_tta_progress_forwarding() -> None:
    """Web app serves robots.txt, og:image PNG, OG tags, and read_tta forwards progress & cancel."""
    import threading
    from PIL import Image
    from core.hebocr.recognize import Recognizer
    from web.app import TORAH_TOOLS_HUB_URL

    client = TestClient(app)
    r_robots = client.get("/robots.txt")
    assert r_robots.status_code == 200
    assert "Disallow: /api/" in r_robots.text
    assert r_robots.headers["content-type"].startswith("text/plain")

    r_png = client.get("/assets/ohr_haksav.png")
    assert r_png.status_code == 200
    assert r_png.headers["content-type"].startswith("image/png")

    r_home = client.get("/")
    assert r_home.status_code == 200
    for marker in ('property="og:title"', 'property="og:image"', 'name="twitter:card"', "/assets/ohr_haksav.png"):
        assert marker in r_home.text
    assert "davka-converter-805981380730.us-east1.run.app" in TORAH_TOOLS_HUB_URL

    # Verify read_tta forwards scaled progress_callback and honors cancel_event
    dummy = object.__new__(Recognizer)
    dummy.tta = 2
    calls = []

    def _fake_read(imgs, batch_size=12, return_confidence=False, emitting_only=False, cancel_event=None, progress_callback=None, **kw):
        calls.append(len(imgs))
        if progress_callback is not None:
            progress_callback(58, 100, "Reading line 1 of 2...")
            progress_callback(95, 100, "Reading line 2 of 2...")
        return (["שלום"] * len(imgs), [0.9] * len(imgs))

    dummy.read = _fake_read
    events = []
    crops = [Image.new("RGB", (40, 16), "white"), Image.new("RGB", (40, 16), "white")]
    texts, confs = dummy.read_tta(crops, return_confidence=True, progress_callback=lambda d, t, lbl: events.append((d, t, lbl)))
    assert len(calls) == 2
    assert len(texts) == len(confs) == 2
    assert len(events) == 4
    assert [d for d, _, _ in events] == sorted(d for d, _, _ in events)
    assert events[0][2].startswith("Pass 1/2:")
    assert events[-1][2].startswith("Pass 2/2:")

    # Pre-cancelled event stops immediately with zero calls
    calls.clear()
    ev_cancel = threading.Event()
    ev_cancel.set()
    dummy.read_tta(crops, return_confidence=True, cancel_event=ev_cancel)
    assert calls == []
