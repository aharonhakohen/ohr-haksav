# -*- coding: utf-8 -*-
"""
TorahNotesOCR - Word (.docx) Exporter
Exports transcribed and edited Hebrew notes to Microsoft Word
with full Right-to-Left (RTL) typography, David font, and proper margins.
"""

import os
import re
from typing import List, Dict, Any, Optional, Tuple
import docx
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, Inches, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH

_HEBREW_RE = re.compile(r"[\u0590-\u05FF]")
_LATIN_RE = re.compile(r"[A-Za-z]")
# Matches contiguous English/Latin phrases (including balanced punctuation & parentheses)
_LATIN_SPAN_RE = re.compile(r"[A-Za-z][A-Za-z0-9\s.,:;!?()'\"/\-\[\]{}]*[A-Za-z0-9]|[A-Za-z]")
_TRAILING_CLOSER_RE = re.compile(r"^[ \t]*[\)\]\}\"']+[.,;:!?]?")
# XML 1.0 illegal ASCII control characters that crash lxml / python-docx
_XML_ILLEGAL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _sanitize_xml_text(text: Any) -> str:
    if text is None:
        return ""
    return _XML_ILLEGAL_RE.sub("", str(text))


def set_rtl_paragraph(p, is_rtl: bool = True):
    """Sets paragraph direction to Right-to-Left or Left-to-Right (Bidi)."""
    pPr = p._p.get_or_add_pPr()
    bidi = pPr.find(qn('w:bidi'))
    if bidi is None:
        bidi = OxmlElement('w:bidi')
        pPr.append(bidi)
    bidi.set(qn('w:val'), '1' if is_rtl else '0')


def _split_bidi_runs(text: str) -> List[Tuple[str, bool]]:
    """Splits mixed Hebrew/English text into [(segment, is_rtl), ...] runs without splitting closing brackets."""
    has_heb = bool(_HEBREW_RE.search(text))
    has_lat = bool(_LATIN_RE.search(text))
    if not has_lat:
        return [(text, True)]
    if not has_heb:
        return [(text, False)]

    runs: List[Tuple[str, bool]] = []
    pos = 0
    for m in _LATIN_SPAN_RE.finditer(text):
        start, end = m.span()
        if start < pos:
            continue
        seg = text[start:end]
        # Keep closing ) / ] / } attached to an English phrase when opened inside the English run
        has_unclosed = (
            seg.count("(") > seg.count(")")
            or seg.count("[") > seg.count("]")
            or seg.count("{") > seg.count("}")
            or (seg.count('"') % 2 == 1)
        )
        if has_unclosed and end < len(text):
            tail_m = _TRAILING_CLOSER_RE.match(text[end:])
            if tail_m and not _HEBREW_RE.search(tail_m.group(0)):
                end += len(tail_m.group(0))
                seg = text[start:end]

        if start > pos:
            runs.append((text[pos:start], True))
        runs.append((seg, False))
        pos = end
    if pos < len(text):
        runs.append((text[pos:], True))
    return runs


def add_hebrew_run(p, text, font_name="David", font_size=12, bold=False, italic=False, color=None, is_rtl: bool = True):
    """Adds a run with explicit RTL (Hebrew) or LTR (English) font, Complex-Script styling & direction mappings."""
    safe_text = _sanitize_xml_text(text)
    run = p.add_run(safe_text)
    run.font.name = font_name
    run.font.size = Pt(font_size)
    run.bold = bold
    run.italic = italic
    if color:
        run.font.color.rgb = color

    rPr = run._r.get_or_add_rPr()

    rFonts = rPr.find(qn('w:rFonts'))
    if rFonts is None:
        rFonts = OxmlElement('w:rFonts')
        rPr.append(rFonts)
    rFonts.set(qn('w:ascii'), font_name)
    rFonts.set(qn('w:hAnsi'), font_name)
    rFonts.set(qn('w:cs'), font_name)

    # Complex-Script (Hebrew/RTL) bold, italic, and font size so Microsoft Word applies them to Hebrew runs!
    if bold:
        bCs = rPr.find(qn('w:bCs'))
        if bCs is None:
            bCs = OxmlElement('w:bCs')
            rPr.append(bCs)
    if italic:
        iCs = rPr.find(qn('w:iCs'))
        if iCs is None:
            iCs = OxmlElement('w:iCs')
            rPr.append(iCs)

    szCs = rPr.find(qn('w:szCs'))
    if szCs is None:
        szCs = OxmlElement('w:szCs')
        rPr.append(szCs)
    szCs.set(qn('w:val'), str(int(round(float(font_size) * 2))))

    rtl = rPr.find(qn('w:rtl'))
    if rtl is None:
        rtl = OxmlElement('w:rtl')
        rPr.append(rtl)
    rtl.set(qn('w:val'), '1' if is_rtl else '0')
    return run


def add_hebrew_paragraph(doc, text="", align=WD_ALIGN_PARAGRAPH.RIGHT, font_size=12, bold=False, italic=False, space_after=6, space_before=0, font_name="David"):
    """Adds a BiDi-aware paragraph supporting pure Hebrew, pure English, and mixed Hebrew+English text."""
    text = _sanitize_xml_text(text)
    has_heb = bool(_HEBREW_RE.search(text)) if text else True
    has_lat = bool(_LATIN_RE.search(text)) if text else False
    para_is_rtl = has_heb or not has_lat

    p = doc.add_paragraph()
    set_rtl_paragraph(p, is_rtl=para_is_rtl)
    if not para_is_rtl and align == WD_ALIGN_PARAGRAPH.RIGHT:
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    else:
        p.alignment = align
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.space_before = Pt(space_before)
    p.paragraph_format.line_spacing = 1.2
    if text:
        for seg_text, seg_is_rtl in _split_bidi_runs(text):
            add_hebrew_run(
                p,
                seg_text,
                font_name=font_name,
                font_size=font_size,
                bold=bold,
                italic=italic,
                is_rtl=seg_is_rtl,
            )
    return p

def export_notes_to_docx(
    pages: List[Dict[str, Any]],
    output_path: str,
    document_title: str = "שיעורי תורה וחידושים",
    document_subtitle: str = "",
    author_name: str = "",
    font_name: str = "David",
    layout_mode: str = "standard",
    include_page_headers: bool = True
) -> str:
    """
    Exports a list of page dicts to a formatted .docx document.
    Supported layout_mode values:
      - 'standard': Single column with page break between each notebook page
      - 'continuous': Continuous single-column flow without forced page breaks
      - 'two_column': Traditional Two-Column Sefer / Kuntres layout (RTL columns)
    """
    doc = docx.Document()

    pages_have_heb = any(
        _HEBREW_RE.search(str(pg.get("text", ""))) or _HEBREW_RE.search(str(pg.get("date", "")))
        for pg in pages
    )
    pages_have_lat = any(_LATIN_RE.search(str(pg.get("text", ""))) for pg in pages)
    meta_has_heb = any(
        _HEBREW_RE.search(s or "") for s in (document_title, document_subtitle, author_name)
    )
    is_english_doc = bool(
        (pages_have_lat or _LATIN_RE.search(document_title or ""))
        and not pages_have_heb
        and not meta_has_heb
    )
    sect_bidi_val = '0' if is_english_doc else '1'

    # Configure first section direction (LTR for pure English, RTL for Hebrew/Mixed)
    for section in doc.sections:
        section.top_margin = Inches(0.85)
        section.bottom_margin = Inches(0.85)
        section.left_margin = Inches(0.85)
        section.right_margin = Inches(0.85)

        sectPr = section._sectPr
        bidi = sectPr.find(qn('w:bidi'))
        if bidi is None:
            bidi = OxmlElement('w:bidi')
            sectPr.append(bidi)
        bidi.set(qn('w:val'), sect_bidi_val)

    # Main Document Header
    if document_title:
        add_hebrew_paragraph(doc, document_title, align=WD_ALIGN_PARAGRAPH.CENTER, font_size=20, bold=True, space_after=4, space_before=8, font_name=font_name)
    if document_subtitle:
        add_hebrew_paragraph(doc, document_subtitle, align=WD_ALIGN_PARAGRAPH.CENTER, font_size=14, bold=True, space_after=4, space_before=0, font_name=font_name)
    if author_name:
        add_hebrew_paragraph(doc, author_name, align=WD_ALIGN_PARAGRAPH.CENTER, font_size=12, italic=True, space_after=12, space_before=0, font_name=font_name)

    if document_title or document_subtitle:
        add_hebrew_paragraph(doc, "___________________________________________________________", align=WD_ALIGN_PARAGRAPH.CENTER, font_size=10, space_after=14, space_before=0)

    # For Two-Column Sefer / Kuntres layout, start a continuous 2-column RTL section below the centered header!
    if layout_mode == "two_column":
        from docx.enum.section import WD_SECTION
        body_sec = doc.add_section(WD_SECTION.CONTINUOUS)
        body_sec.top_margin = Inches(0.85)
        body_sec.bottom_margin = Inches(0.85)
        body_sec.left_margin = Inches(0.75)
        body_sec.right_margin = Inches(0.75)

        b_sectPr = body_sec._sectPr
        bidi = b_sectPr.find(qn('w:bidi'))
        if bidi is None:
            bidi = OxmlElement('w:bidi')
            b_sectPr.append(bidi)
        bidi.set(qn('w:val'), sect_bidi_val)

        cols = b_sectPr.find(qn('w:cols'))
        if cols is None:
            cols = OxmlElement('w:cols')
            b_sectPr.append(cols)
        cols.set(qn('w:num'), '2')
        cols.set(qn('w:space'), '540')
        cols.set(qn('w:sep'), '1')

    # Pages content
    body_font_size = 11 if layout_mode == "two_column" else 12
    for i, page_data in enumerate(pages):
        if i > 0:
            if layout_mode == "standard":
                doc.add_page_break()
            elif include_page_headers:
                add_hebrew_paragraph(doc, "• • •", align=WD_ALIGN_PARAGRAPH.CENTER, font_size=10, space_after=6, space_before=8, font_name=font_name)

        page_num = page_data.get("page_num", i + 1)
        default_page_lbl = f"Page {page_num}" if is_english_doc else f"עמוד {page_num}"
        title = page_data.get("title") or default_page_lbl
        date_str = page_data.get("date", "")
        text = page_data.get("text", "")

        if include_page_headers:
            hdr_align = WD_ALIGN_PARAGRAPH.LEFT if is_english_doc else WD_ALIGN_PARAGRAPH.RIGHT
            marker_align = WD_ALIGN_PARAGRAPH.RIGHT if is_english_doc else WD_ALIGN_PARAGRAPH.LEFT
            marker_text = f"[Page {page_num}]" if is_english_doc else f"[דף {page_num}]"
            if title:
                add_hebrew_paragraph(doc, title, align=hdr_align, font_size=14 if layout_mode == "two_column" else 16, bold=True, space_after=3, space_before=6, font_name=font_name)
            if date_str:
                add_hebrew_paragraph(doc, date_str, align=hdr_align, font_size=11, bold=True, space_after=8, space_before=0, font_name=font_name)
            add_hebrew_paragraph(doc, marker_text, align=marker_align, font_size=9, bold=False, space_after=4, space_before=0, font_name=font_name)

        paragraphs = text.split("\n")
        for para in paragraphs:
            para = para.strip()
            if para:
                add_hebrew_paragraph(doc, para, align=WD_ALIGN_PARAGRAPH.JUSTIFY, font_size=body_font_size, bold=False, space_after=6, space_before=0, font_name=font_name)

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    doc.save(output_path)
    return output_path
