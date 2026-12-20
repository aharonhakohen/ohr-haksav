# -*- coding: utf-8 -*-
"""
TorahNotesOCR (Ohr HaKsav) - Offline Typed / Printed Hebrew & English OCR Module.

Powered by HeOCR's `heocr-reader-modern` (`heocr_lines_modern.onnx`, ~16.9 MB, Apache-2.0):
  - Convolutional + Transformer-encoder CTC line recognizer (8.4M params, FP16 weights)
  - Reads modern printed / typed Hebrew, English, numbers, punctuation, and mixed lines
    on CPU via ONNX Runtime in milliseconds per line — 100% offline.
  - Outputs visual left-to-right characters, converted cleanly to logical Unicode BiDi order
    with pure-Python BiDi handling (mirroring brackets in RTL runs and keeping embedded
    English phrases, citations, dates, and numbers forward left-to-right).
"""

from __future__ import annotations

import json
import os
import re
import sys
import threading
import unicodedata
from typing import Any, Callable, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image

PRINTED_MODEL_REPO_ID = "HeOCR/heocr-reader-modern"
PRINTED_MODEL_DIRNAME = "heocr-reader-modern"
PRINTED_MODEL_FILENAME = "heocr_lines_modern.onnx"
PRINTED_MODEL_SHA256 = "e541e4b3c271e75876200eba6d406a6c955f9ed9206d99d72632ad549f9ebd18"
PRINTED_MIN_CONFIDENCE = 0.90

SEFER_MODEL_REPO_ID = "HeOCR/heocr-reader-print"
SEFER_MODEL_DIRNAME = "heocr-reader-print"
SEFER_MODEL_FILENAME = "heocr-reader-print-v1.1.onnx"
SEFER_MODEL_SHA256 = "5575f751902fc9095c83d5ea8aaff2692ae770585e180a789f901690e8b9796d"
SEFER_MIN_CONFIDENCE = 0.80

_HEBREW_CHAR_RE = re.compile(r"[\u0590-\u05FF]")
_LATIN_CHAR_RE = re.compile(r"[A-Za-z]")
_HEB_FLANKED_O_RE = re.compile(r"(?<=[\u0590-\u05FF])[oO](?=[\u0590-\u05FF])")

# Symmetric bracket mirroring for RTL visual-to-logical reversal
_MIRROR_TABLE = str.maketrans("()[]{}<>", ")(][}{><")

# Embedded LTR runs inside a reversed RTL string (Latin/digits joined by spaces or inline punctuation)
_LTR_RUN_CORE = r"[A-Za-z0-9]"
_LTR_RUN_MID = r"[A-Za-z0-9\s.,:;/'\"\-–—+&%$#@!?=]"
_EMBEDDED_LTR_RE = re.compile(rf"{_LTR_RUN_CORE}(?:{_LTR_RUN_MID}*{_LTR_RUN_CORE})?")

# Contiguous Hebrew runs inside an LTR string (Hebrew words joined by spaces, geresh/gershayim, maqaf, dashes)
_HEB_CHAR = r"[\u0590-\u05FF]"
_HEB_MID = r"[\u0590-\u05FF\s\"'׳״־\-–—,;:]"
_EMBEDDED_HEB_RE = re.compile(rf"{_HEB_CHAR}(?:{_HEB_MID}*{_HEB_CHAR})?")


def resolve_printed_model_path(base_model_dir: Optional[str] = None) -> str:
    """Finds the local offline `heocr_lines_modern.onnx` model file."""
    env_file = os.environ.get("OHR_HAKSAV_PRINTED_MODEL_PATH", "").strip()
    if env_file and os.path.isfile(env_file):
        return env_file

    candidates: List[str] = []
    if base_model_dir:
        candidates.append(os.path.join(base_model_dir, PRINTED_MODEL_DIRNAME, PRINTED_MODEL_FILENAME))
        candidates.append(os.path.join(base_model_dir, PRINTED_MODEL_FILENAME))

    env_dir = os.environ.get("OHR_HAKSAV_MODEL_DIR", "").strip()
    if env_dir:
        candidates.append(os.path.join(env_dir, PRINTED_MODEL_DIRNAME, PRINTED_MODEL_FILENAME))
        candidates.append(os.path.join(env_dir, PRINTED_MODEL_FILENAME))

    if getattr(sys, "frozen", False):
        root_dir = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    else:
        root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    candidates.append(os.path.join(root_dir, "model_assets", PRINTED_MODEL_DIRNAME, PRINTED_MODEL_FILENAME))
    candidates.append(os.path.join(root_dir, "models", PRINTED_MODEL_DIRNAME, PRINTED_MODEL_FILENAME))

    for cand in candidates:
        if os.path.isfile(cand):
            return cand
    return candidates[0] if candidates else os.path.join(root_dir, "model_assets", PRINTED_MODEL_DIRNAME, PRINTED_MODEL_FILENAME)


def printed_model_exists(base_model_dir: Optional[str] = None) -> bool:
    """Returns True if the local offline printed Hebrew/English ONNX model is present."""
    return os.path.isfile(resolve_printed_model_path(base_model_dir=base_model_dir))


def resolve_sefer_model_path(base_model_dir: Optional[str] = None) -> str:
    """Finds the local offline `heocr-reader-print-v1.1.onnx` model (Rashi, old print & niqqud)."""
    env_file = os.environ.get("OHR_HAKSAV_SEFER_MODEL_PATH", "").strip()
    if env_file and os.path.isfile(env_file):
        return env_file

    candidates: List[str] = []
    if base_model_dir:
        candidates.append(os.path.join(base_model_dir, SEFER_MODEL_DIRNAME, SEFER_MODEL_FILENAME))
        candidates.append(os.path.join(base_model_dir, SEFER_MODEL_FILENAME))

    env_dir = os.environ.get("OHR_HAKSAV_MODEL_DIR", "").strip()
    if env_dir:
        candidates.append(os.path.join(env_dir, SEFER_MODEL_DIRNAME, SEFER_MODEL_FILENAME))
        candidates.append(os.path.join(env_dir, SEFER_MODEL_FILENAME))

    if getattr(sys, "frozen", False):
        root_dir = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    else:
        root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    candidates.append(os.path.join(root_dir, "model_assets", SEFER_MODEL_DIRNAME, SEFER_MODEL_FILENAME))
    candidates.append(os.path.join(root_dir, "models", SEFER_MODEL_DIRNAME, SEFER_MODEL_FILENAME))

    for cand in candidates:
        if os.path.isfile(cand):
            return cand
    return candidates[0] if candidates else os.path.join(root_dir, "model_assets", SEFER_MODEL_DIRNAME, SEFER_MODEL_FILENAME)


def sefer_model_exists(base_model_dir: Optional[str] = None) -> bool:
    """Returns True if the local offline Rashi / sefer / niqqud ONNX model is present."""
    return os.path.isfile(resolve_sefer_model_path(base_model_dir=base_model_dir))


def _reverse_preserving_combining(text: str) -> str:
    """Reverses a string while keeping combining marks (e.g. Hebrew niqqud/dagesh/shin-dot)
    attached immediately *after* their base character."""
    if not text:
        return text
    if not any(unicodedata.combining(ch) for ch in text):
        return text[::-1]
    clusters: List[str] = []
    for ch in text:
        if unicodedata.combining(ch) and clusters:
            clusters[-1] += ch
        else:
            clusters.append(ch)
    clusters.reverse()
    return "".join(clusters)


def _repair_mixed_script_homoglyphs(text: str) -> str:
    """Repairs single Latin 'o'/'O' glyphs misread for Hebrew samekh ('ס') when flanked by Hebrew letters."""
    if not text:
        return text
    if _HEBREW_CHAR_RE.search(text) and ("o" in text or "O" in text):
        return _HEB_FLANKED_O_RE.sub("ס", text)
    return text


def _detect_visual_base_is_rtl(visual_text: str, base_dir: str = "auto") -> bool:
    norm = (base_dir or "auto").strip().lower()
    if norm == "rtl":
        return True
    if norm == "ltr":
        return False

    heb_count = len(_HEBREW_CHAR_RE.findall(visual_text))
    lat_count = len(_LATIN_CHAR_RE.findall(visual_text))
    if heb_count == 0:
        return False
    if lat_count == 0:
        return True

    stripped = visual_text.strip()
    starts_ltr_marker = bool(re.match(r"^(?:\d+[)\].:]|#\d+|[•\-*])\s*[A-Za-z]", stripped))
    starts_latin = bool(re.match(r"^[(\[\"'`]*[A-Za-z]", stripped))
    ends_latin_or_colon = bool(re.search(r"[A-Za-z0-9][A-Za-z0-9.,:;!?'\"\)\]]*$", stripped))
    starts_hebrew = bool(re.match(r"^[(\[\"'`]*[\u0590-\u05FF]", stripped))
    ends_hebrew = bool(re.search(r"[\u0590-\u05FF][\"'׳״.,:;!?\)\]]*$", stripped))

    if starts_ltr_marker:
        return False
    if starts_hebrew and ends_hebrew:
        return True
    if starts_latin and ends_latin_or_colon:
        return False
    if heb_count >= lat_count:
        return True
    return False


def _reverse_ltr_embedded_run(match: re.Match[str]) -> str:
    """Re-reverses an LTR (Latin/digit) span after an RTL whole-line reversal.

    Keeps surrounding spaces/punctuation in RTL position while flipping the core run
    (including internal spaces, dashes, colons, dots, and slashes like `page 24a`,
    `12:30`, `2026-12-19`, or `3.14`) back to natural left-to-right reading order.
    """
    return match.group(0)[::-1]


def _reverse_hebrew_spans_in_ltr(text: str) -> str:
    """Reverses each contiguous Hebrew span inside an LTR line, handling trailing geresh abbreviations."""
    parts: List[str] = []
    pos = 0
    for m in _EMBEDDED_HEB_RE.finditer(text):
        start, end = m.start(), m.end()
        span = m.group(0)
        # Check for a visual-left Hebrew geresh (e.g. visual `'סות` -> logical `תוס'`) when not paired with a closing quote
        if start > pos and text[start - 1] in ("'", "׳"):
            has_closing_quote = end < len(text) and text[end] in ("'", "׳")
            if not has_closing_quote:
                preceded_by_boundary = (start - 1 == 0) or text[start - 2] in " \t([{-–—,"
                if preceded_by_boundary:
                    parts.append(text[pos : start - 1])
                    parts.append(_reverse_preserving_combining(text[start - 1] + span))
                    pos = end
                    continue
        parts.append(text[pos:start])
        parts.append(_reverse_preserving_combining(span))
        pos = end
    parts.append(text[pos:])
    return "".join(parts)


def visual_to_logical_bidi(visual_text: str, base_dir: str = "auto") -> str:
    """Converts a visual left-to-right OCR line into logical Unicode BiDi text."""
    cleaned = _repair_mixed_script_homoglyphs((visual_text or "").strip())
    if not cleaned:
        return ""

    is_rtl = _detect_visual_base_is_rtl(cleaned, base_dir=base_dir)
    if is_rtl:
        # 1. Reverse whole line (preserving combining niqqud clusters!) and mirror brackets for RTL base order
        rev = _reverse_preserving_combining(cleaned).translate(_MIRROR_TABLE)
        # 2. Restore embedded LTR (English / numeric / date / citation) runs forward
        if re.search(r"[A-Za-z0-9]", rev):
            rev = _EMBEDDED_LTR_RE.sub(_reverse_ltr_embedded_run, rev)
        return re.sub(r" {2,}", " ", rev).strip()

    # LTR base order: keep outer sequence left-to-right and reverse embedded Hebrew spans only
    if _HEBREW_CHAR_RE.search(cleaned):
        return re.sub(r" {2,}", " ", _reverse_hebrew_spans_in_ltr(cleaned)).strip()
    return re.sub(r" {2,}", " ", cleaned).strip()


def detect_line_language(text: str) -> str:
    """Classifies a logical OCR line as 'he', 'en', or 'mixed'."""
    has_h = bool(_HEBREW_CHAR_RE.search(text or ""))
    has_l = bool(_LATIN_CHAR_RE.search(text or ""))
    if has_h and has_l:
        return "mixed"
    if has_l:
        return "en"
    return "he"


def preprocess_printed_line(img: Image.Image, target_height: int = 48) -> np.ndarray:
    """Prepares a line crop for `heocr_lines_modern.onnx`: illumination flattening, tight ink crop,
    aspect-preserving resize to `target_height`, contrast anchor, and inversion to float32 [1, 1, H, W]."""
    gray = np.asarray(img.convert("L"), dtype=np.float32)
    h, w = gray.shape
    if h >= 8 and w >= 8:
        k = max(7, min(31, int(min(h, w) * 0.45) | 1))
        dil_k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
        bg = cv2.GaussianBlur(cv2.dilate(gray, dil_k), (0, 0), max(4.0, k * 0.8))
        flat = np.clip(gray / np.maximum(bg, 20.0) * 248.0, 0.0, 255.0)
        p_bg = float(np.percentile(flat, 92))
        ink = flat < (p_bg - max(24.0, p_bg * 0.14))
        if np.any(ink):
            ys, xs = np.where(ink)
            span_h = int(ys.max() - ys.min() + 1)
            py = max(2, int(round(span_h * 0.14)))
            px = max(4, int(round(span_h * 0.18)))
            y1 = max(0, int(ys.min()) - py)
            y2 = min(h, int(ys.max()) + py + 1)
            x1 = max(0, int(xs.min()) - px)
            x2 = min(w, int(xs.max()) + px + 1)
            if (y2 - y1) >= 6 and (x2 - x1) >= 6:
                flat = flat[y1:y2, x1:x2]
    else:
        flat = gray

    ch, cw = flat.shape
    scale = float(target_height) / max(ch, 1)
    new_w = max(16, int(round(cw * scale)))
    # Cap absurdly wide crops defensively to protect CPU memory on degenerate boxes
    new_w = min(new_w, 4096)
    interp = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_CUBIC
    resized = cv2.resize(flat, (new_w, int(target_height)), interpolation=interp)

    p2, p95 = np.percentile(resized, [2, 95])
    if (p95 - p2) > 40.0:
        resized = np.clip((resized - p2) / (p95 - p2) * 255.0, 0.0, 255.0)

    return (1.0 - resized / 255.0)[None, None, :, :].astype(np.float32)


class PrintedRecognizer:
    """Thread-safe offline line recognizer for typed/printed Hebrew, English, numbers & mixed text."""

    def __init__(self, model_path: Optional[str] = None):
        self.model_path = model_path or resolve_printed_model_path()
        self._load_lock = threading.Lock()
        self._session = None
        self._input_name: str = "image"
        self._alphabet: List[str] = []
        self._target_height: int = 48
        self._min_confidence: float = PRINTED_MIN_CONFIDENCE
        self._is_loaded: bool = False

    def is_ready(self) -> bool:
        return self._is_loaded and self._session is not None and bool(self._alphabet)

    def load(self) -> None:
        if self.is_ready():
            return
        with self._load_lock:
            if self.is_ready():
                return
            if not os.path.isfile(self.model_path):
                raise FileNotFoundError(
                    f"Offline printed Hebrew/English OCR model not found at: {self.model_path}.\n"
                    f"Please run 'python scripts/download_model.py --printed' to download it (~16.9 MB, Apache-2.0)."
                )
            try:
                import onnxruntime as ort
            except ImportError as exc:
                raise ImportError(
                    "Printed/typed notes OCR requires 'onnxruntime'. "
                    "Install it with: pip install onnxruntime"
                ) from exc

            sess_opts = ort.SessionOptions()
            env_threads = os.environ.get("OHR_HAKSAV_CPU_THREADS", "").strip()
            if env_threads.isdigit():
                sess_opts.intra_op_num_threads = max(1, int(env_threads))
            else:
                sess_opts.intra_op_num_threads = min(os.cpu_count() or 4, 4)

            sess = ort.InferenceSession(
                self.model_path,
                sess_options=sess_opts,
                providers=["CPUExecutionProvider"],
            )
            meta = sess.get_modelmeta().custom_metadata_map or {}
            raw_alphabet = meta.get("heocr.crnn.alphabet", "")
            alphabet = json.loads(raw_alphabet) if raw_alphabet else []
            if not isinstance(alphabet, list) or not alphabet:
                raise ValueError(f"Printed OCR model metadata is missing alphabet: {self.model_path}")

            self._session = sess
            self._input_name = sess.get_inputs()[0].name
            self._alphabet = [str(ch) for ch in alphabet]
            try:
                self._target_height = max(16, int(meta.get("heocr.crnn.height", 48)))
            except (TypeError, ValueError):
                self._target_height = 48
            try:
                self._min_confidence = float(meta.get("heocr.crnn.min_confidence", PRINTED_MIN_CONFIDENCE))
            except (TypeError, ValueError):
                self._min_confidence = PRINTED_MIN_CONFIDENCE
            self._is_loaded = True

    def _ctc_greedy_decode(self, logits: np.ndarray) -> Tuple[str, float]:
        """CTC greedy decode with blank=0; returns (visual_text, mean_emission_confidence)."""
        shifted = logits - logits.max(axis=-1, keepdims=True)
        probs = np.exp(shifted)
        probs /= np.maximum(probs.sum(axis=-1, keepdims=True), 1e-12)
        ids = probs.argmax(axis=-1)
        maxp = probs.max(axis=-1)

        n_alpha = len(self._alphabet)
        chars: List[str] = []
        confs: List[float] = []
        prev = 0
        for raw_idx, prob in zip(ids, maxp):
            idx = int(raw_idx)
            if idx != 0 and idx != prev and (idx - 1) < n_alpha:
                chars.append(self._alphabet[idx - 1])
                confs.append(float(prob))
            prev = idx
        mean_conf = float(sum(confs) / len(confs)) if confs else 0.0
        return "".join(chars), mean_conf

    def read(
        self,
        images: List[Image.Image],
        language_mode: str = "he+en",
        base_dir: str = "auto",
        return_confidence: bool = False,
        return_languages: bool = False,
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
        cancel_event: Optional[Any] = None,
    ) -> Any:
        """Reads a list of printed/typed line crops in visual order and converts to logical BiDi text."""
        if not images:
            if return_confidence and return_languages:
                return [], [], []
            if return_confidence:
                return [], []
            return []

        self.load()

        eff_base_dir = base_dir
        if (eff_base_dir or "auto").lower() == "auto":
            if language_mode == "en":
                eff_base_dir = "ltr"
            elif language_mode == "he":
                eff_base_dir = "rtl"

        texts: List[str] = []
        confs: List[float] = []
        langs: List[str] = []
        total = len(images)

        for idx, crop in enumerate(images):
            if cancel_event is not None and callable(getattr(cancel_event, "is_set", None)) and cancel_event.is_set():
                break
            tensor = preprocess_printed_line(crop, target_height=self._target_height)
            logits = self._session.run(None, {self._input_name: tensor})[0][0]
            visual_txt, conf = self._ctc_greedy_decode(logits)
            logical_txt = visual_to_logical_bidi(visual_txt, base_dir=eff_base_dir)
            line_lang = detect_line_language(logical_txt)
            texts.append(logical_txt)
            confs.append(conf)
            langs.append(line_lang)
            if progress_callback is not None:
                pct = 20 + int(((idx + 1) / max(1, total)) * 75)
                progress_callback(pct, 100, f"Reading typed line {idx + 1} of {total}...")

        if return_confidence and return_languages:
            return texts, confs, langs
        if return_confidence:
            return texts, confs
        return texts
