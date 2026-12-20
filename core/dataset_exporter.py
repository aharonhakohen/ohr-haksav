# -*- coding: utf-8 -*-
"""
Ohr HaKsav - Opt-In Local Active-Learning Dataset Exporter.
Exports user-corrected (line_crop.png, ground_truth_text) pairs and manifest.jsonl strictly
to a local directory chosen by the user for optional future fine-tuning of Mishkefet or TrOCR.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List

from PIL import Image, ImageOps


def export_corrected_line_crops(
    pages: List[Dict[str, Any]],
    output_dir: str,
    only_edited: bool = True,
) -> Dict[str, Any]:
    """Saves cropped line images alongside corrected transcriptions into `output_dir`.
    Returns summary dict {'exported_lines', 'skipped_lines', 'manifest_path', 'output_dir'}."""
    out_root = Path(output_dir)
    crops_dir = out_root / "crops"
    crops_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = out_root / "manifest.jsonl"

    exported = 0
    skipped = 0
    records: List[Dict[str, Any]] = []

    for p_idx, pg in enumerate(pages):
        img_path = pg.get("source_path") or pg.get("path") or ""
        lines_meta = pg.get("lines_boxes") or pg.get("lines") or []
        edited_text = str(pg.get("edited_text") or pg.get("text") or "")
        edited_lines = [ln.strip() for ln in edited_text.splitlines()]
        if not img_path or not os.path.isfile(img_path) or not lines_meta:
            skipped += len(lines_meta)
            continue

        try:
            with Image.open(img_path) as raw_im:
                im = ImageOps.exif_transpose(raw_im).convert("RGB")
                rot = int(pg.get("rotation", 0) or 0) % 360
                if rot:
                    im = im.rotate(-rot, expand=True)
        except Exception:
            skipped += len(lines_meta)
            continue

        iw, ih = im.size
        if len(edited_lines) != len(lines_meta):
            # Line counts diverged during editing; skip unaligned pages to avoid noisy training labels
            skipped += len(lines_meta)
            continue

        for l_idx, (meta, gt_text) in enumerate(zip(lines_meta, edited_lines)):
            if not isinstance(meta, dict):
                skipped += 1
                continue
            orig_text = str(meta.get("raw_text") or meta.get("text") or "").strip()
            if not gt_text or (only_edited and gt_text == orig_text):
                skipped += 1
                continue
            box = meta.get("box") or meta
            x = int(box.get("x", 0))
            y = int(box.get("y", 0))
            w = int(box.get("w", 0))
            h = int(box.get("h", 0))
            if w < 8 or h < 8:
                skipped += 1
                continue
            pad = max(2, int(round(h * 0.08)))
            x1 = max(0, x - pad)
            y1 = max(0, y - pad)
            x2 = min(iw, x + w + pad)
            y2 = min(ih, y + h + pad)
            crop = im.crop((x1, y1, x2, y2))
            fname = f"p{p_idx + 1:03d}_l{l_idx + 1:03d}.png"
            crop.save(crops_dir / fname, format="PNG")
            records.append({
                "image": f"crops/{fname}",
                "text": gt_text,
                "ocr_draft": orig_text,
                "language": str(meta.get("language", "he+en")),
                "page_filename": os.path.basename(img_path),
                "line_index": l_idx,
            })
            exported += 1

    with open(manifest_path, "w", encoding="utf-8") as mf:
        for rec in records:
            mf.write(json.dumps(rec, ensure_ascii=False) + "\n")

    return {
        "exported_lines": exported,
        "skipped_lines": skipped,
        "manifest_path": str(manifest_path),
        "output_dir": str(out_root),
    }
