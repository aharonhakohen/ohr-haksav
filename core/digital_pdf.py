# -*- coding: utf-8 -*-
"""
Ohr HaKsav - Opt-In Fast Unicode Text Extraction for Born-Digital PDFs.

When a user enables "Fast Extract Text from Digital PDFs", PDFs exported directly
from Word, Google Docs, or Sefaria are read instantaneously with exact embedded
Unicode text and pixel-accurate line bounding boxes — bypassing raster OCR while
automatically falling back to normal OCR on scanned or image-only PDF pages.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from core.printed_ocr import detect_line_language, visual_to_logical_bidi

_HEB_WORD_RE = re.compile(r"[\u05D0-\u05EA]+")
_HEB_FINALS = frozenset("ךםןףץ")
_ALNUM_UNI_RE = re.compile(r"[\u0590-\u05FFA-Za-z0-9]")


def _looks_visually_reversed_hebrew(text: str) -> bool:
    """Detects legacy PDFs that embed Hebrew glyphs in visual left-to-right order."""
    words = [w for w in _HEB_WORD_RE.findall(text or "") if len(w) >= 2]
    if len(words) < 2:
        return False
    start_finals = sum(1 for w in words if w[0] in _HEB_FINALS and w[-1] not in _HEB_FINALS)
    end_finals = sum(1 for w in words if w[-1] in _HEB_FINALS and w[0] not in _HEB_FINALS)
    return start_finals >= 2 and start_finals > (end_finals * 2)


def _is_usable_embedded_text(full_text: str) -> bool:
    """Returns True only when a PDF page carries clean, substantial embedded Unicode text."""
    stripped = re.sub(r"\s+", "", full_text or "")
    if len(stripped) < 15:
        return False
    alnum_hits = len(_ALNUM_UNI_RE.findall(stripped))
    if alnum_hits < 10:
        return False
    bad_chars = sum(
        1 for ch in stripped if ch == "\ufffd" or ("\uE000" <= ch <= "\uF8FF")
    )
    if (bad_chars / float(len(stripped))) >= 0.05:
        return False
    return True


def extract_digital_pdf_page(
    pdf_page: Any,
    render_scale: float = 1.0,
    img_size: Optional[Tuple[int, int]] = None,
    learning_engine: Any = None,
    language_mode: str = "he+en",
) -> Optional[Dict[str, Any]]:
    """Extracts embedded Unicode text lines & scaled bounding boxes from a PyMuPDF page.

    Returns a standard OCR result dict (`doc_mode="digital_pdf"`) or `None` when the page
    is scanned/image-only or lacks clean embedded Unicode text (caller falls back to OCR).
    """
    try:
        data = pdf_page.get_text("dict")
    except Exception:
        return None

    blocks = data.get("blocks") if isinstance(data, dict) else None
    if not blocks:
        return None

    raw_entries: List[Tuple[str, Tuple[float, float, float, float]]] = []
    for block in blocks:
        if not isinstance(block, dict) or block.get("type") != 0:
            continue
        for ln in block.get("lines", []):
            spans = ln.get("spans", [])
            if not spans:
                continue
            txt = "".join(str(sp.get("text", "")) for sp in spans)
            txt = re.sub(r"[ \t\r\f\v]+", " ", txt).strip()
            if not txt:
                continue
            bbox = ln.get("bbox")
            if not bbox or len(bbox) != 4:
                continue
            raw_entries.append((txt, (float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3]))))

    if not raw_entries:
        return None

    joined_check = "\n".join(t for t, _ in raw_entries)
    if not _is_usable_embedded_text(joined_check):
        return None

    is_visual_reversed = _looks_visually_reversed_hebrew(joined_check)
    eff_w = img_size[0] if img_size else max(1, int(round(float(pdf_page.rect.width) * render_scale)))
    eff_h = img_size[1] if img_size else max(1, int(round(float(pdf_page.rect.height) * render_scale)))

    lines_data: List[Dict[str, Any]] = []
    full_text_lines: List[str] = []
    total_corrections = 0

    for raw_txt, (x0, y0, x1, y1) in raw_entries:
        logical_txt = visual_to_logical_bidi(raw_txt, base_dir="auto") if is_visual_reversed else raw_txt
        logical_txt = logical_txt.strip()
        if not logical_txt:
            continue
        line_lang = detect_line_language(logical_txt)
        clean_txt = logical_txt
        applied: List[Any] = []
        if learning_engine is not None:
            try:
                clean_txt, applied = learning_engine.apply_corrections(logical_txt, line_lang=line_lang)
            except TypeError:
                if line_lang != "en":
                    clean_txt, applied = learning_engine.apply_corrections(logical_txt)
            total_corrections += len(applied)

        px = max(0, min(eff_w - 1, int(round(x0 * render_scale))))
        py = max(0, min(eff_h - 1, int(round(y0 * render_scale))))
        pw = max(1, min(eff_w - px, int(round((x1 - x0) * render_scale))))
        ph = max(1, min(eff_h - py, int(round((y1 - y0) * render_scale))))

        lines_data.append(
            {
                "index": len(lines_data),
                "text": clean_txt,
                "raw_text": logical_txt,
                "confidence": 1.0,
                "box": {"x": px, "y": py, "w": pw, "h": ph},
                "skew": 0.0,
                "language": line_lang,
                "engine": "digital_pdf",
                "applied": applied,
            }
        )
        if clean_txt:
            full_text_lines.append(clean_txt)

    if not lines_data:
        return None

    return {
        "lines": lines_data,
        "full_text": "\n".join(full_text_lines),
        "raw_text": "\n".join(ln["raw_text"] for ln in lines_data if ln["raw_text"]),
        "corrections_applied": total_corrections,
        "image_size": (eff_w, eff_h),
        "language_mode": language_mode,
        "doc_mode": "digital_pdf",
        "flipped_180": False,
        "was_auto_oriented_90": False,
    }


def extract_digital_pdf_from_file(
    pdf_path: str,
    page_index: int,
    render_scale: float = 1.0,
    img_size: Optional[Tuple[int, int]] = None,
    learning_engine: Any = None,
    language_mode: str = "he+en",
) -> Optional[Dict[str, Any]]:
    """Opens a PDF file safely with PyMuPDF and runs `extract_digital_pdf_page` on `page_index`."""
    try:
        import fitz

        with fitz.open(pdf_path) as doc:
            if page_index < 0 or page_index >= len(doc):
                return None
            return extract_digital_pdf_page(
                doc[page_index],
                render_scale=render_scale,
                img_size=img_size,
                learning_engine=learning_engine,
                language_mode=language_mode,
            )
    except Exception:
        return None
