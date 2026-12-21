# -*- coding: utf-8 -*-
"""
Ohr HaKsav - Corner Page-Number Detector & Batch Auto-Sorter.
Inspects transcribed lines (and optionally filename digits) to suggest natural notebook order
for out-of-order photo uploads.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

_EXPLICIT_PAGE_RE = re.compile(
    r"(?:\b(?:page|pg|p\.?|דף|עמוד)\s*[:#\-]?\s*(\d{1,3})\b)",
    re.IGNORECASE,
)
_BARE_NUM_RE = re.compile(r"^[\[\(\s]*(\d{1,3})[\]\)\.\s]*$")
_FNAME_NUM_RE = re.compile(r"(?:^|[_\-\s])(?:page|pg|p)?(\d{1,3})(?:[_\-\s.]|$)", re.IGNORECASE)
_FIRST_ITEM_RE = re.compile(r"^(?:Cont\.?\s*)?(\d{1,3})[)\].:]\s", re.IGNORECASE)
_CAMERA_TS_RE = re.compile(
    r"(?:^|[\\/])(?:IMG|PXL|DSC|MVIMG|VID|SCAN|Screenshot|Photo)?[_-]?((?:19|20)\d{6})[_-](\d{6})(?:[_-](\d{1,6}))?(?=[_.\-\sA-Za-z]|$)",
    re.IGNORECASE,
)


def extract_camera_timestamp_key(filename: str) -> Optional[Tuple[int, int, int]]:
    """Extracts a sortable chronological (YYYYMMDD, HHMMSS, subsecond) tuple from phone/camera filenames."""
    if not filename:
        return None
    m = _CAMERA_TS_RE.search(str(filename))
    if not m:
        return None
    date_part = int(m.group(1))
    time_part = int(m.group(2))
    sub_raw = m.group(3) or "0"
    sub_part = int(sub_raw)
    return (date_part, time_part, sub_part)


def normalize_reverse_camera_batch(file_paths: List[str]) -> List[str]:
    """If every file in a batch (>= 2) has a camera timestamp and the batch is strictly
    descending (newest-first Explorer selection), reverse it so Page 1 comes first."""
    if not file_paths or len(file_paths) < 2:
        return list(file_paths or [])
    keys = [extract_camera_timestamp_key(p) for p in file_paths]
    if any(k is None for k in keys):
        return list(file_paths)
    is_strictly_desc = all(keys[i] > keys[i + 1] for i in range(len(keys) - 1))
    if is_strictly_desc:
        return list(reversed(file_paths))
    return list(file_paths)


def detect_page_number_from_lines(
    lines: List[Dict[str, Any]],
    image_size: Optional[Tuple[int, int]] = None,
) -> Optional[int]:
    """Detects a handwritten corner page number or explicit 'Page N' / 'דף N' label."""
    if not lines:
        return None
    iw, ih = image_size if image_size and image_size[0] > 0 and image_size[1] > 0 else (0, 0)

    # 1. Prefer explicit 'Page N' / 'עמוד N' / 'דף N'
    for ln in lines:
        txt = str(ln.get("text", "") or "").strip()
        m = _EXPLICIT_PAGE_RE.search(txt)
        if m:
            num = int(m.group(1))
            if 1 <= num <= 999:
                return num

    # 2. Check standalone 1-3 digit label strictly inside outer top/bottom corners
    if iw > 0 and ih > 0:
        corner_hits: List[int] = []
        for ln in lines:
            txt = str(ln.get("text", "") or "").strip()
            m = _BARE_NUM_RE.match(txt)
            if not m:
                continue
            box = ln.get("box") or {}
            bx = float(box.get("x", iw * 0.5))
            by = float(box.get("y", ih * 0.5))
            bw = float(box.get("w", 0))
            bh = float(box.get("h", 0))
            cx = bx + bw * 0.5
            cy = by + bh * 0.5
            in_corner_y = (cy < ih * 0.12) or (cy > ih * 0.88)
            in_corner_x = (cx < iw * 0.22) or (cx > iw * 0.78)
            if in_corner_y and in_corner_x:
                num = int(m.group(1))
                if 1 <= num <= 999:
                    corner_hits.append(num)
        if len(corner_hits) == 1:
            return corner_hits[0]
    return None


def detect_page_number_from_text_or_filename(
    text: str,
    filename: str = "",
) -> Tuple[Optional[int], str]:
    """Fallback detector using explicit header text, leading numbered item, or filename digits.
    Returns (number_or_None, source_tag)."""
    if text:
        for ln in text.splitlines()[:3]:
            m = _EXPLICIT_PAGE_RE.search(ln.strip())
            if m:
                return int(m.group(1)), "header"
        for ln in reversed(text.splitlines()[-2:]):
            m = _BARE_NUM_RE.match(ln.strip())
            if m:
                val = int(m.group(1))
                if 1 <= val <= 999:
                    return val, "footer"
    if filename and extract_camera_timestamp_key(filename) is None:
        m = _FNAME_NUM_RE.search(filename)
        if m:
            return int(m.group(1)), "filename"
    if text:
        for ln in text.splitlines():
            m = _FIRST_ITEM_RE.match(ln.strip())
            if m:
                return int(m.group(1)), "first_item"
    return None, "none"


def sort_pages_by_detected_number(pages: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], int]:
    """Returns (sorted_pages, detected_count) preserving original order for unnumbered pages."""
    if not pages:
        return [], 0

    tagged = []
    detected_count = 0
    for idx, pg in enumerate(pages):
        lines = pg.get("lines_boxes") or pg.get("lines") or []
        img_sz = pg.get("image_size")
        num = detect_page_number_from_lines(lines, img_sz)
        source = "corner" if num is not None else "none"
        fname = str(pg.get("filename") or pg.get("title") or pg.get("path") or "")
        cam_ts = extract_camera_timestamp_key(fname)
        if num is None:
            txt = pg.get("edited_text") or pg.get("text") or pg.get("raw_text") or ""
            num, source = detect_page_number_from_text_or_filename(txt, fname)
        if num is not None:
            detected_count += 1
        elif cam_ts is not None:
            detected_count += 1
        # Rank explicit corner/header/footer numbers ahead of fallback first_item/filename numbers,
        # and sort unnumbered camera-timestamped photos chronologically.
        if source in ("corner", "header", "footer"):
            tier = 0
            sort_key: Any = num
        elif source in ("filename", "first_item"):
            tier = 1
            sort_key = num
        elif cam_ts is not None:
            tier = 2
            sort_key = cam_ts
        else:
            tier = 3
            sort_key = (10**9, 10**9, 10**9)
        tagged.append((tier, sort_key, idx, pg))

    tagged.sort(key=lambda t: (t[0], t[1], t[2]))
    return [t[3] for t in tagged], detected_count
