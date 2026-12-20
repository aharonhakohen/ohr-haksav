# -*- coding: utf-8 -*-
"""
Ohr HaKsav - Additional Export Formats:
  - Clean Markdown (.md)
  - Google-Docs-ready BiDi HTML (.html) with proper dir/bdi isolation, underlines, bold & lists
  - Print-ready PDF (.pdf) via LibreOffice headless conversion when available
"""

from __future__ import annotations

import html
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.docx_exporter import (
    _HEBREW_RE,
    _LATIN_RE,
    detect_dominant_direction,
    export_notes_to_docx,
)

_INLINE_MARKUP_RE = re.compile(r"(\*\*[^*]+\*\*|__[^_]+__|\[(?:unclear|Wite-Out|crossed out)[^\]]*\])", re.IGNORECASE)
_HEB_RUN_RE = re.compile(
    r'[\u0590-\u05FF]+(?:["\'׳״/]+[\u0590-\u05FF]*)*(?:\s+[\u0590-\u05FF]+(?:["\'׳״/]+[\u0590-\u05FF]*)*)*'
)


def _resolve_doc_is_rtl(pages: List[Dict[str, Any]], document_title: str, base_direction: str) -> bool:
    norm = (base_direction or "auto").strip().lower()
    if norm == "ltr":
        return False
    if norm == "rtl":
        return True
    combined = "\n".join(str(p.get("text", "")) for p in pages).strip() or (document_title or "")
    return detect_dominant_direction(combined, default_rtl=True)


def _render_html_inline(text: str, para_is_rtl: bool) -> str:
    """Renders **bold**, __underline__, [unclear] tags, and BiDi <bdi> isolation safely escaped for HTML."""
    out: List[str] = []
    pos = 0
    for m in _INLINE_MARKUP_RE.finditer(text):
        if m.start() > pos:
            out.append(_wrap_bidi_html(text[pos : m.start()], para_is_rtl))
        tok = m.group(0)
        if tok.startswith("**") and tok.endswith("**") and len(tok) > 4:
            out.append(f"<strong>{_wrap_bidi_html(tok[2:-2], para_is_rtl)}</strong>")
        elif tok.startswith("__") and tok.endswith("__") and len(tok) > 4:
            out.append(f"<u>{_wrap_bidi_html(tok[2:-2], para_is_rtl)}</u>")
        else:
            out.append(f'<span class="unclear">{html.escape(tok)}</span>')
        pos = m.end()
    if pos < len(text):
        out.append(_wrap_bidi_html(text[pos:], para_is_rtl))
    return "".join(out)


def _wrap_bidi_html(seg: str, para_is_rtl: bool) -> str:
    if not seg:
        return ""
    if not para_is_rtl and _HEBREW_RE.search(seg):
        parts: List[str] = []
        p = 0
        for m in _HEB_RUN_RE.finditer(seg):
            if m.start() > p:
                parts.append(html.escape(seg[p : m.start()]))
            parts.append(f'<bdi dir="rtl">{html.escape(m.group(0))}</bdi>')
            p = m.end()
        if p < len(seg):
            parts.append(html.escape(seg[p:]))
        return "".join(parts)
    return html.escape(seg)


def export_notes_to_markdown(
    pages: List[Dict[str, Any]],
    output_path: str,
    document_title: str = "Shiur Notes",
    document_subtitle: str = "",
    author_name: str = "",
    include_page_headers: bool = True,
    base_direction: str = "auto",
) -> str:
    """Exports transcribed notes to clean UTF-8 Markdown (.md)."""
    doc_is_rtl = _resolve_doc_is_rtl(pages, document_title, base_direction)
    lines: List[str] = []
    if document_title:
        lines.append(f"# {document_title.strip()}")
    if document_subtitle:
        lines.append(f"### {document_subtitle.strip()}")
    if author_name:
        lines.append(f"*{author_name.strip()}*")
    if lines:
        lines.append("")
        lines.append("---")
        lines.append("")

    for i, pg in enumerate(pages):
        if i > 0:
            lines.append("")
            lines.append("---")
            lines.append("")
        page_num = pg.get("page_num", i + 1)
        default_lbl = f"Page {page_num}" if not doc_is_rtl else f"עמוד {page_num}"
        title = str(pg.get("title") or default_lbl).strip()
        if include_page_headers and title:
            lines.append(f"## {title}")
            lines.append("")
        for raw_ln in str(pg.get("text") or "").splitlines():
            stripped = raw_ln.strip()
            if not stripped:
                lines.append("")
                continue
            indent = "  " if (len(raw_ln) - len(raw_ln.lstrip(" \t"))) >= 2 else ""
            # Convert __underline__ to HTML <u> for Markdown renderers
            md_ln = re.sub(r"__([^_]+)__", r"<u>\1</u>", stripped)
            lines.append(f"{indent}{md_ln}")

    out_p = Path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return str(out_p)


def export_notes_to_html(
    pages: List[Dict[str, Any]],
    output_path: str,
    document_title: str = "Shiur Notes",
    document_subtitle: str = "",
    author_name: str = "",
    font_name: str = "David",
    english_font_name: Optional[str] = None,
    include_page_headers: bool = True,
    base_direction: str = "auto",
) -> str:
    """Exports BiDi-isolated HTML (.html) optimized for pasting into Google Docs or printing to PDF."""
    doc_is_rtl = _resolve_doc_is_rtl(pages, document_title, base_direction)
    dir_attr = "rtl" if doc_is_rtl else "ltr"
    lat_font = english_font_name or font_name
    font_stack = f"'{lat_font}', '{font_name}', 'Arial', sans-serif" if not doc_is_rtl else f"'{font_name}', '{lat_font}', 'Arial', serif"

    body_parts: List[str] = []
    if document_title:
        body_parts.append(f'<h1 class="doc-title">{html.escape(document_title.strip())}</h1>')
    if document_subtitle:
        body_parts.append(f'<h2 class="doc-subtitle">{html.escape(document_subtitle.strip())}</h2>')
    if author_name:
        body_parts.append(f'<p class="doc-author"><em>{html.escape(author_name.strip())}</em></p>')
    if body_parts:
        body_parts.append('<hr class="doc-rule">')

    for i, pg in enumerate(pages):
        page_num = pg.get("page_num", i + 1)
        default_lbl = f"Page {page_num}" if not doc_is_rtl else f"עמוד {page_num}"
        title = str(pg.get("title") or default_lbl).strip()
        cls = "page-block page-break" if i > 0 else "page-block"
        body_parts.append(f'<section class="{cls}">')
        if include_page_headers and title:
            body_parts.append(f'<h3 class="page-hdr">{_render_html_inline(title, doc_is_rtl)}</h3>')

        for raw_ln in str(pg.get("text") or "").splitlines():
            stripped = raw_ln.strip()
            if not stripped:
                continue
            if stripped.startswith("## "):
                h_txt = stripped[3:].strip()
                h_rtl = bool(_HEBREW_RE.search(h_txt) and not _LATIN_RE.search(h_txt))
                body_parts.append(f'<h2 class="sec-heading" dir="{"rtl" if h_rtl else "ltr"}">{_render_html_inline(h_txt, h_rtl)}</h2>')
                continue
            if stripped.startswith("### "):
                h_txt = stripped[4:].strip()
                h_rtl = bool(_HEBREW_RE.search(h_txt) and not _LATIN_RE.search(h_txt))
                body_parts.append(f'<h3 class="sub-heading" dir="{"rtl" if h_rtl else "ltr"}">{_render_html_inline(h_txt, h_rtl)}</h3>')
                continue
            is_sub = (len(raw_ln) - len(raw_ln.lstrip(" \t"))) >= 2 or stripped.startswith("• ")
            p_cls = "note-line sub-item" if is_sub else "note-line"
            p_dir = "rtl" if (doc_is_rtl and _HEBREW_RE.search(stripped)) else ("ltr" if (not doc_is_rtl) else ("ltr" if (_LATIN_RE.search(stripped) and not _HEBREW_RE.search(stripped)) else "rtl"))
            body_parts.append(f'<p class="{p_cls}" dir="{p_dir}">{_render_html_inline(stripped, p_dir == "rtl")}</p>')
        body_parts.append("</section>")

    html_doc = f"""<!DOCTYPE html>
<html lang="{'he' if doc_is_rtl else 'en'}" dir="{dir_attr}">
<head>
<meta charset="utf-8">
<title>{html.escape(document_title or 'Ohr HaKsav Notes')}</title>
<style>
  body {{ font-family: {font_stack}; font-size: 12pt; line-height: 1.45; color: #111; max-width: 780px; margin: 28px auto; padding: 0 24px; }}
  .doc-title {{ text-align: center; font-size: 20pt; margin: 0 0 4px 0; }}
  .doc-subtitle {{ text-align: center; font-size: 14pt; font-weight: 600; margin: 0 0 4px 0; color: #333; }}
  .doc-author {{ text-align: center; margin: 0 0 12px 0; color: #555; }}
  .doc-rule {{ border: none; border-top: 1px solid #999; margin: 0 0 18px 0; }}
  .page-hdr {{ font-size: 11pt; color: #555; border-bottom: 1px solid #ddd; padding-bottom: 2px; margin: 14px 0 8px 0; }}
  .sec-heading {{ text-align: center; font-size: 15pt; margin: 16px 0 8px 0; }}
  .sub-heading {{ font-size: 12.5pt; margin: 10px 0 4px 0; }}
  .note-line {{ margin: 0 0 6px 0; }}
  .sub-item {{ margin-inline-start: 28px; margin-bottom: 2px; }}
  .unclear {{ background: #fff3cd; color: #7a4f01; padding: 0 3px; border-radius: 3px; font-style: italic; }}
  @media print {{
    body {{ max-width: none; margin: 0; padding: 0; }}
    .page-break {{ page-break-before: always; }}
  }}
</style>
</head>
<body>
{chr(10).join(body_parts)}
</body>
</html>
"""
    out_p = Path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(html_doc, encoding="utf-8")
    return str(out_p)


def find_libreoffice_soffice() -> Optional[str]:
    """Returns path to LibreOffice `soffice` binary if installed, else None."""
    found = shutil.which("soffice") or shutil.which("libreoffice")
    if found:
        return found
    for cand in (
        r"C:\Program Files\LibreOffice\program\soffice.exe",
        r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    ):
        if os.path.isfile(cand):
            return cand
    return None


def export_notes_to_pdf(
    pages: List[Dict[str, Any]],
    output_path: str,
    document_title: str = "Shiur Notes",
    document_subtitle: str = "",
    author_name: str = "",
    font_name: str = "David",
    english_font_name: Optional[str] = None,
    layout_mode: str = "standard",
    include_page_headers: bool = True,
    base_direction: str = "auto",
    smart_structure: bool = True,
) -> str:
    """Exports print-ready PDF by generating BiDi-perfect DOCX and converting via LibreOffice headless.
    Raises RuntimeError with a helpful plain-English message if LibreOffice is not installed."""
    soffice = find_libreoffice_soffice()
    if not soffice:
        raise RuntimeError(
            "PDF export requires LibreOffice (not found on this computer). "
            "Export as Word (.docx) or printable HTML (.html) and use Save as PDF."
        )
    out_p = Path(output_path).resolve()
    out_p.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_docx = Path(tmpdir) / (out_p.stem + ".docx")
        export_notes_to_docx(
            pages=pages,
            output_path=str(tmp_docx),
            document_title=document_title,
            document_subtitle=document_subtitle,
            author_name=author_name,
            font_name=font_name,
            english_font_name=english_font_name,
            layout_mode=layout_mode,
            include_page_headers=include_page_headers,
            base_direction=base_direction,
            smart_structure=smart_structure,
        )
        subprocess.run(
            [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(tmpdir), str(tmp_docx)],
            check=True,
            capture_output=True,
            timeout=90,
        )
        tmp_pdf = Path(tmpdir) / (out_p.stem + ".pdf")
        if not tmp_pdf.is_file():
            raise RuntimeError("LibreOffice finished without creating the expected PDF file.")
        shutil.copy2(tmp_pdf, out_p)
    return str(out_p)
