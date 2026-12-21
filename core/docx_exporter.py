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
# Matches contiguous Hebrew runs inside an LTR (English-primary) paragraph so numbers/bullets/trailing punct stay LTR
_HEBREW_SPAN_RE = re.compile(
    r'["\'׳״]?[\u0590-\u05FF]+(?:["\'׳״/]+[\u0590-\u05FF]*)*(?:\s+[\u0590-\u05FF]+(?:["\'׳״/]+[\u0590-\u05FF]*)*)*'
)
_TRAILING_CLOSER_RE = re.compile(r"^[ \t]*[\)\]\}\"']+[.,;:!?]?")
# Numbered/bulleted item markers for clean indentation & spacing in exported Word notes
_TOP_ITEM_RE = re.compile(r"^(?:Cont\.?\s*)?\d{1,3}[)\].:]\s", re.IGNORECASE)
_SUB_ITEM_RE = re.compile(r"^(?:[•\-\*]|#\d+|[a-zA-Z][)\]]|\d+[)\].:])\s")
# Matches inline **bold**, __underline__, or [unclear] / [Wite-Out] annotation markers
_INLINE_RICH_RE = re.compile(
    r"(\*\*[^*]+\*\*|__[^_]+__|\[(?:unclear|Wite-Out|crossed out|smudged|clipped)[^\]]*\])",
    re.IGNORECASE,
)
# Matches inline sub-item splits when smart_structure is enabled (e.g. "1) Foo 2) Bar")
_INLINE_SPLIT_SUB_RE = re.compile(r"\s{2,}(?=\d{1,2}[)\]]\s)")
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


def _split_bidi_runs(text: str, para_is_rtl: Optional[bool] = None) -> List[Tuple[str, bool]]:
    """Splits mixed Hebrew/English text into [(segment, is_rtl), ...] runs.
    - For RTL paragraphs (default when Hebrew-primary): matches LTR Latin spans, keeping surrounding runs RTL.
    - For LTR paragraphs (English-primary mixed notes): matches RTL Hebrew spans ONLY, so leading list numbers
      ('1)', '10)'), bullets ('•'), quotes, and trailing punctuation ('.', '?') remain anchored in LTR order!
    """
    has_heb = bool(_HEBREW_RE.search(text))
    has_lat = bool(_LATIN_RE.search(text))
    if not has_lat:
        return [(text, False if para_is_rtl is False else True)]
    if not has_heb:
        return [(text, False)]

    if para_is_rtl is False:
        runs: List[Tuple[str, bool]] = []
        pos = 0
        for m in _HEBREW_SPAN_RE.finditer(text):
            start, end = m.span()
            if start < pos:
                continue
            seg = m.group(0)
            # Do not pull an opening quote into RTL run if there's no matching Hebrew quote inside/before
            if seg.startswith('"') and seg.count('"') == 1 and end < len(text) and text[end:end + 1] == '"':
                start += 1
                seg = seg[1:]
            if start > pos:
                runs.append((text[pos:start], False))
            if seg:
                runs.append((seg, True))
            pos = end
        if pos < len(text):
            runs.append((text[pos:], False))
        return runs

    runs = []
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


def add_hebrew_run(
    p,
    text,
    font_name="David",
    font_size=12,
    bold=False,
    italic=False,
    underline=False,
    color=None,
    is_rtl: bool = True,
    english_font_name: Optional[str] = None,
):
    """Adds a run with explicit RTL (Hebrew) or LTR (English) font, Complex-Script styling & direction mappings.
    Supports dual-font pairing: `font_name` drives Hebrew (`w:cs`) while `english_font_name` (when given) drives Latin (`w:ascii`, `w:hAnsi`)."""
    safe_text = _sanitize_xml_text(text)
    lat_font = english_font_name or font_name
    run = p.add_run(safe_text)
    run.font.name = lat_font if not is_rtl else font_name
    run.font.size = Pt(font_size)
    run.bold = bold
    run.italic = italic
    run.underline = underline
    if color:
        run.font.color.rgb = color

    rPr = run._r.get_or_add_rPr()

    rFonts = rPr.find(qn('w:rFonts'))
    if rFonts is None:
        rFonts = OxmlElement('w:rFonts')
        rPr.append(rFonts)
    rFonts.set(qn('w:ascii'), lat_font)
    rFonts.set(qn('w:hAnsi'), lat_font)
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


def detect_dominant_direction(text: str, default_rtl: bool = True) -> bool:
    """Returns True if text is Hebrew-dominant (RTL), False if English-dominant (LTR)."""
    heb_n = len(_HEBREW_RE.findall(text or ""))
    lat_n = len(_LATIN_RE.findall(text or ""))
    if heb_n == 0 and lat_n == 0:
        return default_rtl
    if heb_n == 0:
        return False
    if lat_n == 0:
        return True
    if lat_n > heb_n * 1.25:
        return False
    if heb_n >= lat_n:
        return True
    # Tie-band (heb_n < lat_n <= heb_n * 1.25): check line-leading script/list-markers
    ltr_lead = 0
    rtl_lead = 0
    for ln in (text or "").splitlines():
        s = ln.strip()
        if not s:
            continue
        if re.match(r"^(?:\d{1,3}[)\].:]|[A-Za-z]|#)", s):
            ltr_lead += 1
        elif _HEBREW_RE.match(s):
            rtl_lead += 1
    if ltr_lead >= rtl_lead and ltr_lead > 0:
        return False
    return default_rtl


def _iter_rich_segments(
    text: str,
    base_bold: bool = False,
    base_italic: bool = False,
    base_underline: bool = False,
) -> List[Tuple[str, bool, bool, bool, Optional[RGBColor]]]:
    """Parses **bold**, __underline__, and [unclear]/[Wite-Out] tokens into styled spans."""
    out: List[Tuple[str, bool, bool, bool, Optional[RGBColor]]] = []
    pos = 0
    for m in _INLINE_RICH_RE.finditer(text):
        if m.start() > pos:
            out.append((text[pos : m.start()], base_bold, base_italic, base_underline, None))
        tok = m.group(0)
        if tok.startswith("**") and tok.endswith("**") and len(tok) > 4:
            out.append((tok[2:-2], True, base_italic, base_underline, None))
        elif tok.startswith("__") and tok.endswith("__") and len(tok) > 4:
            out.append((tok[2:-2], base_bold, base_italic, True, None))
        else:
            out.append((tok, base_bold, True, base_underline, RGBColor(0x8A, 0x5A, 0x00)))
        pos = m.end()
    if pos < len(text):
        out.append((text[pos:], base_bold, base_italic, base_underline, None))
    return out


def add_hebrew_paragraph(
    doc,
    text="",
    align=WD_ALIGN_PARAGRAPH.RIGHT,
    font_size=12,
    bold=False,
    italic=False,
    underline=False,
    space_after=6,
    space_before=0,
    font_name="David",
    english_font_name: Optional[str] = None,
    force_rtl: Optional[bool] = None,
    left_indent_in: float = 0.0,
    right_indent_in: float = 0.0,
    first_line_indent_in: float = 0.0,
    doc_is_rtl: bool = True,
    parse_inline_markup: bool = False,
    keep_with_next: bool = False,
    color: Optional[RGBColor] = None,
):
    """Adds a BiDi-aware paragraph supporting pure Hebrew, pure English, mixed Hebrew+English,
    dual Hebrew/English fonts, hanging indents, and optional inline **bold** / __underline__ / [unclear] markup."""
    text = _sanitize_xml_text(text)
    if force_rtl is not None:
        para_is_rtl = bool(force_rtl)
    elif not text:
        para_is_rtl = doc_is_rtl
    else:
        has_heb = bool(_HEBREW_RE.search(text))
        has_lat = bool(_LATIN_RE.search(text))
        if has_lat and not has_heb:
            para_is_rtl = False
        elif has_heb and not has_lat:
            # Short Hebrew numbered sub-item (e.g. '2) מזיקים') inside an LTR English doc inherits LTR alignment!
            if (not doc_is_rtl) and _SUB_ITEM_RE.match(text):
                para_is_rtl = False
            else:
                para_is_rtl = True
        else:
            # Mixed line: respect dominant script (plus leading LTR list marker bias)
            starts_ltr_item = bool(re.match(r"^(?:Cont\.?\s*)?(?:\d+[)\].:]|#\d+|[•\-\*])\s*[A-Za-z]", text, re.IGNORECASE))
            if starts_ltr_item and not doc_is_rtl:
                para_is_rtl = False
            else:
                para_is_rtl = detect_dominant_direction(text, default_rtl=doc_is_rtl)

    p = doc.add_paragraph()
    set_rtl_paragraph(p, is_rtl=para_is_rtl)
    if align == WD_ALIGN_PARAGRAPH.CENTER:
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    elif not para_is_rtl and align in (WD_ALIGN_PARAGRAPH.RIGHT,):
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    else:
        p.alignment = align
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.space_before = Pt(space_before)
    p.paragraph_format.line_spacing = 1.18
    p.paragraph_format.keep_with_next = keep_with_next
    if left_indent_in:
        p.paragraph_format.left_indent = Inches(left_indent_in)
    if right_indent_in:
        p.paragraph_format.right_indent = Inches(right_indent_in)
    if first_line_indent_in:
        p.paragraph_format.first_line_indent = Inches(first_line_indent_in)
    if text:
        rich_spans = (
            _iter_rich_segments(text, base_bold=bold, base_italic=italic, base_underline=underline)
            if parse_inline_markup
            else [(text, bold, italic, underline, color)]
        )
        for span_text, s_bold, s_italic, s_ul, s_color in rich_spans:
            for seg_text, seg_is_rtl in _split_bidi_runs(span_text, para_is_rtl=para_is_rtl):
                add_hebrew_run(
                    p,
                    seg_text,
                    font_name=font_name,
                    font_size=font_size,
                    bold=s_bold,
                    italic=s_italic,
                    underline=s_ul,
                    color=s_color if s_color is not None else color,
                    is_rtl=seg_is_rtl,
                    english_font_name=english_font_name,
                )
    return p


def export_notes_to_docx(
    pages: List[Dict[str, Any]],
    output_path: str,
    document_title: str = "שיעורי תורה וחידושים",
    document_subtitle: str = "",
    author_name: str = "",
    font_name: str = "David",
    english_font_name: Optional[str] = None,
    layout_mode: str = "standard",
    include_page_headers: bool = True,
    base_direction: str = "auto",
    smart_structure: bool = False,
) -> str:
    """
    Exports a list of page dicts to a formatted .docx document.
    Supported layout_mode values:
      - 'standard': Single column with page break between each notebook page
      - 'continuous': Continuous single-column flow without forced page breaks
      - 'two_column': Traditional Two-Column Sefer / Kuntres layout (RTL or LTR columns)
    Supported base_direction values:
      - 'auto': Chooses LTR when English dominates (e.g. English notes with inline Hebrew), else RTL
      - 'ltr': Forces LTR English-base section & mixed-line direction (keeps inline Hebrew RTL runs)
      - 'rtl': Forces RTL Hebrew-base section & mixed-line direction (keeps inline English LTR runs)
    """
    doc = docx.Document()

    all_body_text = "\n".join(str(pg.get("text", "")) for pg in pages)
    all_meta_text = "\n".join(s or "" for s in (document_title, document_subtitle, author_name))
    norm_dir = (base_direction or "auto").strip().lower()
    if norm_dir == "ltr":
        doc_is_rtl = False
    elif norm_dir == "rtl":
        doc_is_rtl = True
    else:
        combined = all_body_text.strip() or all_meta_text
        doc_is_rtl = detect_dominant_direction(combined, default_rtl=True)
    is_english_doc = not doc_is_rtl
    sect_bidi_val = '0' if is_english_doc else '1'

    # Configure first section direction (LTR for English/English-primary mixed, RTL for Hebrew-primary)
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
        add_hebrew_paragraph(
            doc, document_title, align=WD_ALIGN_PARAGRAPH.CENTER, font_size=20,
            bold=True, space_after=4, space_before=8, font_name=font_name,
            english_font_name=english_font_name, doc_is_rtl=doc_is_rtl, parse_inline_markup=smart_structure
        )
    if document_subtitle:
        add_hebrew_paragraph(
            doc, document_subtitle, align=WD_ALIGN_PARAGRAPH.CENTER, font_size=14,
            bold=True, space_after=4, space_before=0, font_name=font_name,
            english_font_name=english_font_name, doc_is_rtl=doc_is_rtl, parse_inline_markup=smart_structure
        )
    if author_name:
        add_hebrew_paragraph(
            doc, author_name, align=WD_ALIGN_PARAGRAPH.CENTER, font_size=12,
            italic=True, space_after=12, space_before=0, font_name=font_name,
            english_font_name=english_font_name, doc_is_rtl=doc_is_rtl
        )

    if document_title or document_subtitle:
        add_hebrew_paragraph(
            doc, "___________________________________________________________",
            align=WD_ALIGN_PARAGRAPH.CENTER, font_size=10, space_after=14, space_before=0,
            force_rtl=doc_is_rtl, doc_is_rtl=doc_is_rtl
        )

    # For Two-Column Sefer / Kuntres layout, start a continuous 2-column section below the centered header!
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
                add_hebrew_paragraph(
                    doc, "• • •", align=WD_ALIGN_PARAGRAPH.CENTER, font_size=10,
                    space_after=6, space_before=8, font_name=font_name,
                    force_rtl=doc_is_rtl, doc_is_rtl=doc_is_rtl
                )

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
                add_hebrew_paragraph(
                    doc, title, align=hdr_align, font_size=13 if layout_mode == "two_column" else 14,
                    bold=True, space_after=3, space_before=8, font_name=font_name,
                    english_font_name=english_font_name, doc_is_rtl=doc_is_rtl,
                    keep_with_next=True, color=RGBColor(0x1F, 0x3A, 0x5F) if smart_structure else None,
                )
            if date_str:
                add_hebrew_paragraph(
                    doc, date_str, align=hdr_align, font_size=11, bold=True,
                    space_after=6, space_before=0, font_name=font_name,
                    english_font_name=english_font_name, doc_is_rtl=doc_is_rtl
                )
            add_hebrew_paragraph(
                doc, marker_text, align=marker_align, font_size=9, bold=False,
                space_after=4, space_before=0, font_name=font_name,
                english_font_name=english_font_name, force_rtl=doc_is_rtl, doc_is_rtl=doc_is_rtl,
                color=RGBColor(0x66, 0x66, 0x66) if smart_structure else None,
            )

        paragraphs = text.split("\n")
        in_main_item = False
        for raw_para in paragraphs:
            para = raw_para.strip()
            if not para:
                continue

            # Rich section heading markers (## Centered Title, ### Sub-heading) when smart_structure is enabled
            if smart_structure and para.startswith("## "):
                h_txt = para[3:].strip()
                in_main_item = False
                h_rtl = bool(_HEBREW_RE.search(h_txt) and not _LATIN_RE.search(h_txt))
                add_hebrew_paragraph(
                    doc, h_txt, align=WD_ALIGN_PARAGRAPH.CENTER,
                    font_size=15 if layout_mode == "two_column" else 16,
                    bold=True, space_after=8, space_before=10,
                    font_name=font_name, english_font_name=english_font_name,
                    force_rtl=h_rtl, doc_is_rtl=doc_is_rtl, parse_inline_markup=True,
                    keep_with_next=True, color=RGBColor(0x16, 0x2F, 0x4E),
                )
                continue
            if smart_structure and para.startswith("### "):
                h_txt = para[4:].strip()
                h_rtl = bool(_HEBREW_RE.search(h_txt) and not _LATIN_RE.search(h_txt))
                add_hebrew_paragraph(
                    doc, h_txt, align=WD_ALIGN_PARAGRAPH.LEFT if is_english_doc else WD_ALIGN_PARAGRAPH.RIGHT,
                    font_size=12.5, bold=True, space_after=4, space_before=8,
                    font_name=font_name, english_font_name=english_font_name,
                    force_rtl=h_rtl, doc_is_rtl=doc_is_rtl, parse_inline_markup=True,
                    keep_with_next=True,
                )
                continue

            # Optionally split inline sub-lists like "1) Foo   2) Bar" when smart_structure is enabled
            expanded = [raw_para]
            if smart_structure and _INLINE_SPLIT_SUB_RE.search(para) and not re.match(r"^\d{1,3}[)\].:]\s", para):
                expanded = ["  " + part.strip() for part in _INLINE_SPLIT_SUB_RE.split(para) if part.strip()]

            for sub_raw in expanded:
                cur_para = sub_raw.strip()
                if not cur_para:
                    continue

                is_leading_indented = (len(sub_raw) - len(sub_raw.lstrip(" \t"))) >= 2
                top_m = re.match(r"^(?:Cont\.?\s*)?(\d{1,3})[)\].:]\s", cur_para, re.IGNORECASE)
                hash_m = re.match(r"^#\d+\s", cur_para)
                is_bullet = bool(re.match(r"^[•\-\*]\s", cur_para))
                is_sub = False
                if is_leading_indented or is_bullet or hash_m:
                    is_sub = True
                elif top_m and in_main_item:
                    if sub_raw.startswith(" ") or sub_raw.startswith("\t"):
                        is_sub = True

                if top_m and not is_sub:
                    in_main_item = True

                explicit_rtl: Optional[bool] = None
                if norm_dir == "ltr":
                    has_lat = bool(_LATIN_RE.search(cur_para))
                    explicit_rtl = False if (has_lat or _SUB_ITEM_RE.match(cur_para)) else None
                elif norm_dir == "rtl":
                    has_heb = bool(_HEBREW_RE.search(cur_para))
                    explicit_rtl = True if has_heb else False

                is_short_or_list = is_sub or bool(top_m) or is_bullet or len(cur_para) < 55
                if is_english_doc:
                    para_align = WD_ALIGN_PARAGRAPH.LEFT if is_short_or_list else WD_ALIGN_PARAGRAPH.JUSTIFY
                    l_ind = 0.65 if is_sub else (0.35 if (smart_structure and top_m) else 0.0)
                    fl_ind = -0.25 if (smart_structure and is_sub) else (-0.35 if (smart_structure and top_m) else 0.0)
                    r_ind = 0.0
                else:
                    para_align = WD_ALIGN_PARAGRAPH.RIGHT if is_short_or_list else WD_ALIGN_PARAGRAPH.JUSTIFY
                    l_ind = 0.0
                    r_ind = 0.65 if is_sub else (0.35 if (smart_structure and top_m) else 0.0)
                    fl_ind = -0.25 if (smart_structure and is_sub) else (-0.35 if (smart_structure and top_m) else 0.0)

                # Bold the leading item number (e.g. "10)") slightly when smart_structure is enabled
                render_text = cur_para
                if smart_structure and top_m and not cur_para.startswith("**"):
                    m_end = top_m.end()
                    render_text = f"**{cur_para[:m_end].rstrip()}** {cur_para[m_end:]}"

                add_hebrew_paragraph(
                    doc,
                    render_text,
                    align=para_align,
                    font_size=body_font_size,
                    bold=False,
                    space_after=2.5 if is_sub else 5.5,
                    space_before=0,
                    font_name=font_name,
                    english_font_name=english_font_name,
                    force_rtl=explicit_rtl,
                    left_indent_in=l_ind,
                    right_indent_in=r_ind,
                    first_line_indent_in=fl_ind,
                    doc_is_rtl=doc_is_rtl,
                    parse_inline_markup=smart_structure,
                )

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    doc.save(output_path)
    return output_path
