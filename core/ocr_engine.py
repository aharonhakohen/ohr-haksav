# -*- coding: utf-8 -*-
"""
TorahNotesOCR - Offline Hebrew & Bilingual OCR Engine (v1.6)
Wraps Mishkefet-v1 (CTC Hebrew handwriting recognizer) and TrOCR-small (English),
providing:
- Thread-safe lazy model loading (threading.Lock) with smart PyTorch CPU thread tuning & CUDA auto-detect
- Safe WordUnigramLM beam decoding (beam=10, word_weight=0.12) fused with user profile vocabulary
- Hebrew charset masking (eliminating unused Arabic/European chars from Mishkefet's 198-char vocab)
- Single-pass page segmentation (reusing segmentation from upright 180° check across he, en, he+en)
- 4-point perspective dewarping ("CamScanner" flatten) & dark-desk cropping
  with pixel-exact inverse coordinate + deskew mapping back to displayed viewer pixels
- Ink-safe Looseleaf Paper Cleaner:
    * Circular dark binder-hole detection & local-paper fill (left & right margins)
    * Dual-side (left 25% & right 25%) thin vertical red margin-line detection (>=45% vertical continuity,
      width <= 8px) preserving red pen handwriting
    * Horizontal-morphologically gated pale-blue ruled-line suppression preserving curved blue pen ink
- Auto-gated contrast boost (only when dynamic range p95 - p5 < 65, e.g. faint pencil)
- Stateless per-call overrides & cancellation support on recognize_page()
"""

from __future__ import annotations

import os
import re
import sys
import threading
import weakref
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image, ImageEnhance, ImageOps


def to_rgb_white_bg(img: Image.Image) -> Image.Image:
    """Converts any PIL image to RGB, alpha-compositing transparent modes onto a clean white background."""
    if img.mode == "RGB":
        return img
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        bg = Image.new("RGB", rgba.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.split()[3])
        return bg
    return img.convert("RGB")

_TORCH_CONFIG_LOCK = threading.Lock()
_TORCH_THREADS_CONFIGURED = False


def _configure_torch_once() -> None:
    """Configures PyTorch CPU thread count sensibly once per process."""
    global _TORCH_THREADS_CONFIGURED
    if _TORCH_THREADS_CONFIGURED:
        return
    with _TORCH_CONFIG_LOCK:
        if _TORCH_THREADS_CONFIGURED:
            return
        try:
            import torch

            env_threads = os.environ.get("OHR_HAKSAV_CPU_THREADS", "").strip()
            if env_threads.isdigit():
                n_threads = max(1, int(env_threads))
            else:
                n_threads = min(os.cpu_count() or 4, 8)
            torch.set_num_threads(n_threads)
        except Exception:
            pass
        _TORCH_THREADS_CONFIGURED = True


def _resolve_device() -> Optional[str]:
    """Returns explicit OHR_HAKSAV_DEVICE override or None (auto-selects CUDA if available)."""
    env_dev = os.environ.get("OHR_HAKSAV_DEVICE", "").strip()
    return env_dev if env_dev else None


def _oriented_line_kernel(length: int, angle_deg: float, vertical: bool = False) -> np.ndarray:
    """Builds a 1px-thick oriented straight line morphological kernel."""
    length = max(3, int(length))
    drop = int(round(np.tan(np.radians(angle_deg)) * (length - 1)))
    kh = abs(drop) + 1
    kernel = np.zeros((kh, length), np.uint8)
    y0 = 0 if drop >= 0 else kh - 1
    cv2.line(kernel, (0, y0), (length - 1, y0 + drop), 1, 1)
    if vertical:
        return np.ascontiguousarray(kernel.T)
    return kernel


def _order_quad_points(pts: np.ndarray) -> np.ndarray:
    """Orders 4 corner points into [top-left, top-right, bottom-right, bottom-left]."""
    rect = np.zeros((4, 2), dtype="float32")
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)]
    rect[2] = pts[np.argmax(s)]
    diff = np.diff(pts, axis=1)
    rect[1] = pts[np.argmin(diff)]
    rect[3] = pts[np.argmax(diff)]
    return rect


def _map_box_to_original(
    box: Optional[dict],
    coord_info: Optional[dict],
    orig_w: int,
    orig_h: int,
    skew: float = 0.0,
    proc_size: Optional[Tuple[int, int]] = None,
) -> Optional[dict]:
    """
    Maps a bounding box dict {'x','y','w','h'} from deskewed/cropped/perspective-warped OCR space
    back into exact original displayed-image coordinates so DocumentViewer highlights align pixel-for-pixel.
    """
    if not box or not isinstance(box, dict):
        return box
    if not coord_info and abs(float(skew or 0.0)) <= 1e-3:
        return box
    try:
        x = float(box.get("x", 0))
        y = float(box.get("y", 0))
        bw = float(box.get("w", 0))
        bh = float(box.get("h", 0))

        # 1. Undo segment_page deskew rotation (segment_page rotated work_image CCW by +skew around proc center)
        skew_val = float(skew or 0.0)
        if abs(skew_val) > 1e-3:
            pw, ph = proc_size if proc_size is not None else (orig_w, orig_h)
            cx, cy = float(pw) / 2.0, float(ph) / 2.0
            M_unskew = cv2.getRotationMatrix2D((cx, cy), -skew_val, 1.0)
            corners_2d = np.array(
                [
                    [x, y, 1.0],
                    [x + bw, y, 1.0],
                    [x + bw, y + bh, 1.0],
                    [x, y + bh, 1.0],
                ],
                dtype="float32",
            )
            unskewed = (M_unskew @ corners_2d.T).T
            ux1 = max(0.0, float(np.min(unskewed[:, 0])))
            uy1 = max(0.0, float(np.min(unskewed[:, 1])))
            ux2 = min(float(pw), float(np.max(unskewed[:, 0])))
            uy2 = min(float(ph), float(np.max(unskewed[:, 1])))
            x, y = ux1, uy1
            bw = max(1.0, ux2 - ux1)
            bh = max(1.0, uy2 - uy1)

        if not coord_info:
            return {
                "x": int(round(x)),
                "y": int(round(y)),
                "w": max(1, int(round(bw))),
                "h": max(1, int(round(bh))),
            }

        # 1b. Undo working-resolution downscale (if preprocess_image_with_meta capped a >2400px photo)
        work_scale = float(coord_info.get("work_scale", 1.0) or 1.0)
        if abs(work_scale - 1.0) > 1e-6 and work_scale > 0.0:
            inv_scale = 1.0 / work_scale
            x *= inv_scale
            y *= inv_scale
            bw *= inv_scale
            bh *= inv_scale

        # 2. Undo any inner safety border inset
        inset_x = float(coord_info.get("inset_x", 0.0))
        inset_y = float(coord_info.get("inset_y", 0.0))
        x += inset_x
        y += inset_y

        mode = coord_info.get("mode", "identity")
        if mode == "perspective" and coord_info.get("M_inv") is not None:
            M_inv = coord_info["M_inv"]
            corners = np.array(
                [
                    [[x, y]],
                    [[x + bw, y]],
                    [[x + bw, y + bh]],
                    [[x, y + bh]],
                ],
                dtype="float32",
            )
            mapped = cv2.perspectiveTransform(corners, M_inv).reshape(4, 2)
            min_x = max(0.0, float(np.min(mapped[:, 0])))
            min_y = max(0.0, float(np.min(mapped[:, 1])))
            max_x = min(float(orig_w), float(np.max(mapped[:, 0])))
            max_y = min(float(orig_h), float(np.max(mapped[:, 1])))
            return {
                "x": int(round(min_x)),
                "y": int(round(min_y)),
                "w": max(1, int(round(max_x - min_x))),
                "h": max(1, int(round(max_y - min_y))),
            }
        elif mode == "crop":
            ox = float(coord_info.get("offset_x", 0.0))
            oy = float(coord_info.get("offset_y", 0.0))
            nx = max(0.0, x + ox)
            ny = max(0.0, y + oy)
            nw = min(float(orig_w) - nx, bw)
            nh = min(float(orig_h) - ny, bh)
            return {
                "x": int(round(nx)),
                "y": int(round(ny)),
                "w": max(1, int(round(nw))),
                "h": max(1, int(round(nh))),
            }
        elif abs(skew_val) > 1e-3 or inset_x != 0.0 or inset_y != 0.0 or abs(work_scale - 1.0) > 1e-6:
            nx = max(0.0, min(float(orig_w - 1), x))
            ny = max(0.0, min(float(orig_h - 1), y))
            nw = min(float(orig_w) - nx, bw)
            nh = min(float(orig_h) - ny, bh)
            return {
                "x": int(round(nx)),
                "y": int(round(ny)),
                "w": max(1, int(round(nw))),
                "h": max(1, int(round(nh))),
            }
    except Exception:
        pass
    return box


def _strip_has_text_strokes(strip_gray: np.ndarray) -> bool:
    """Return True if a candidate border strip looks like shadowed paper with crisp handwriting strokes."""
    if strip_gray.size == 0 or min(strip_gray.shape[:2]) < 4:
        return False
    p2, p85 = np.percentile(strip_gray, [2, 85])
    if float(p85) < 75.0 or float(p85 - p2) < 28.0:
        return False
    ink_mask = strip_gray < (float(p85) - 26.0)
    ink_frac = float(np.mean(ink_mask))
    if not (0.004 <= ink_frac <= 0.45):
        return False
    if int(np.count_nonzero(ink_mask)) < max(12, min(strip_gray.shape[:2]) * 2):
        return False
    # Check local stroke sharpness so smooth wood grain never counts as handwriting
    gx = np.abs(np.diff(strip_gray.astype(np.int16), axis=1))
    gy = np.abs(np.diff(strip_gray.astype(np.int16), axis=0))
    sharp = 0.0
    if gx.size > 0:
        sharp = max(sharp, float(np.percentile(gx, 98)))
    if gy.size > 0:
        sharp = max(sharp, float(np.percentile(gy, 98)))
    return sharp >= 24.0


def _contours_share_page(a_box: Tuple[int, int, int, int], b_box: Tuple[int, int, int, int], sh: int, sw: int) -> bool:
    """True if two bright contours are adjacent/overlapping parts of the same shadowed document."""
    ax, ay, aw, ah = a_box
    bx, by, bw, bh = b_box
    h_ov = min(ax + aw, bx + bw) - max(ax, bx)
    v_ov = min(ay + ah, by + bh) - max(ay, by)
    gap_y = max(ay, by) - min(ay + ah, by + bh)
    gap_x = max(ax, bx) - min(ax + aw, bx + bw)
    return (
        (h_ov > 0.35 * min(aw, bw) and gap_y <= sh * 0.14)
        or (v_ov > 0.35 * min(ah, bh) and gap_x <= sw * 0.14)
    )


def _compute_crisp_stroke_mask(small_gray: np.ndarray) -> np.ndarray:
    """High-pass mask identifying sharp dark handwriting/text strokes (ignoring flat table borders & soft shadows)."""
    if small_gray.size == 0 or min(small_gray.shape[:2]) < 8:
        return np.zeros_like(small_gray, dtype=bool)
    f = small_gray.astype(np.float32)
    bg = cv2.GaussianBlur(f, (0, 0), sigmaX=5.0)
    return (bg - f) > 18.0


def _quad_angles_sane(rect: np.ndarray, min_deg: float = 50.0, max_deg: float = 130.0) -> bool:
    """Returns True when all four interior angles of an ordered quad lie within [min_deg, max_deg]."""
    pts = rect.reshape(4, 2).astype(np.float64)
    for i in range(4):
        p_prev = pts[(i - 1) % 4]
        p_cur = pts[i]
        p_next = pts[(i + 1) % 4]
        v1 = p_prev - p_cur
        v2 = p_next - p_cur
        n1 = float(np.linalg.norm(v1))
        n2 = float(np.linalg.norm(v2))
        if n1 < 1e-3 or n2 < 1e-3:
            return False
        cos_a = float(np.clip(np.dot(v1, v2) / (n1 * n2), -1.0, 1.0))
        ang = float(np.degrees(np.arccos(cos_a)))
        if ang < min_deg or ang > max_deg:
            return False
    return True


def _quad_discards_too_much_ink(
    small_gray: np.ndarray,
    keep_mask: np.ndarray,
    max_loss_ratio: float = 0.03,
) -> bool:
    """Returns True if cropping/warping to `keep_mask` would discard even a single line of crisp text strokes.
    Excludes the immediate paper-to-desk step-edge rim around `keep_mask` and very dark desk pixels so a
    clean white page photographed on a dark table never triggers a false ink-loss rejection."""
    strokes = _compute_crisp_stroke_mask(small_gray)
    # Only count crisp ink inside the quad OR clearly outside its border rim (away from the desk step edge)
    rim_k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15))
    keep_dilated = cv2.dilate(keep_mask.astype(np.uint8), rim_k) > 0
    outside_strokes = strokes & (~keep_dilated)
    # Ignore very dark background wood/desk textures where paper shadow step is huge
    outside_strokes = outside_strokes & (small_gray > 75)
    kept_strokes = strokes & keep_mask
    kept_count = int(np.count_nonzero(kept_strokes))
    lost_count = int(np.count_nonzero(outside_strokes))
    # If the quad contains almost zero ink while real ink sits outside, definitely reject!
    if kept_count + lost_count < 80:
        return False
    lost_ratio = lost_count / float(kept_count + lost_count)
    return lost_ratio > max_loss_ratio


_LIST_MARKER_RE = re.compile(
    r"^\s*(?:\d{1,3}[)\].:\-]|\(\d{1,3}\)|[A-Za-z][)\].]|[\u05D0-\u05EA][)\].׳'])\s*$"
)

HANDWRITING_PRESETS: Dict[str, Dict[str, Any]] = {
    "auto": {"label": "Auto (Default)", "language_mode": None, "high_accuracy": None, "clean_bleedthrough": None, "enhance_contrast": None, "doc_mode": None},
    "typed_print": {"label": "Typed / Printed (Hebrew & English)", "language_mode": None, "high_accuracy": None, "clean_bleedthrough": False, "enhance_contrast": None, "doc_mode": "printed"},
    "typed_he": {"label": "Typed / Printed Hebrew (טקסט מודפס)", "language_mode": "he", "high_accuracy": None, "clean_bleedthrough": False, "enhance_contrast": None, "doc_mode": "printed"},
    "typed_en": {"label": "Typed / Printed English (Print)", "language_mode": "en", "high_accuracy": None, "clean_bleedthrough": False, "enhance_contrast": None, "doc_mode": "printed"},
    "sefer_rashi_niqqud": {"label": "Sefer / Rashi / Niqqud (ספרים, רש\"י וניקוד)", "language_mode": "he", "high_accuracy": None, "clean_bleedthrough": False, "enhance_contrast": None, "doc_mode": "sefer"},
    "he_cursive": {"label": "Hebrew Cursive (כתב יד)", "language_mode": "he", "high_accuracy": True, "clean_bleedthrough": False, "enhance_contrast": None, "doc_mode": "handwriting"},
    "he_block": {"label": "Hebrew Block / Print (כתיבה מרובעת)", "language_mode": "he", "high_accuracy": False, "clean_bleedthrough": False, "enhance_contrast": None, "doc_mode": "handwriting"},
    "en_print": {"label": "English Block Print", "language_mode": "en", "high_accuracy": True, "clean_bleedthrough": False, "enhance_contrast": None, "doc_mode": "handwriting"},
    "en_cursive": {"label": "English Cursive", "language_mode": "en", "high_accuracy": True, "clean_bleedthrough": False, "enhance_contrast": None, "doc_mode": "handwriting"},
    "faint_pencil": {"label": "Faint Pencil / Thin Paper", "language_mode": None, "high_accuracy": True, "clean_bleedthrough": True, "enhance_contrast": True, "doc_mode": "handwriting"},
}


class OCREngine:
    HIGH_ACC_BEAM_WIDTH = 10
    HIGH_ACC_WORD_WEIGHT = 0.12
    MAX_OCR_WORK_SIDE = 2400

    def __init__(self, model_dir: Optional[str] = None):
        self.model_dir = model_dir or self._resolve_model_dir()
        self.checkpoint_path = os.path.join(self.model_dir, "mishkefet-v1.pt")
        self._load_lock = threading.Lock()
        self._word_lm_lock = threading.Lock()
        self._recognizer = None
        self._english_recognizer = None
        self._printed_recognizer = None
        self._sefer_recognizer = None
        self._hebrew_lexicon = None
        self._word_lm = None
        self._word_lm_loaded_attempted = False
        self._word_lm_vocab_sig = None
        self._word_lm_engine_ref = None
        self._is_loaded = False
        self.language_mode = "he+en"  # 'he+en' (Auto Hebrew & English default), 'he' (Force Hebrew), 'en' (Force English)
        self.high_accuracy_mode = False
        self.clean_shadows_lines = False
        self.clean_looseleaf = True  # Auto-remove binder holes, red margin line & pale blue ruled lines
        self.clean_bleedthrough = False  # Gentle opt-in reverse-side bleed-through suppression
        self.auto_crop_desk = True  # Safe ink-preserving desk crop & perspective flatten
        self.prefer_digital_pdf = True  # Fast Unicode text extraction for born-digital PDFs (falls back to OCR on scans)
        self.handwriting_preset = "auto"
        self.use_local_vlm = False  # Opt-in loopback-only local Ollama VLM refinement for uncertain/mixed lines
        self.check_upside_down = True

    def _resolve_model_dir(self) -> str:
        """Finds model assets in custom dir, frozen bundle, or local folder."""
        env_model_dir = os.environ.get("OHR_HAKSAV_MODEL_DIR") or os.environ.get("KSAV_KOOKER_MODEL_DIR")
        if env_model_dir and os.path.exists(os.path.join(env_model_dir, "mishkefet-v1.pt")):
            return env_model_dir

        if getattr(sys, "frozen", False):
            base_dir = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
        else:
            base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

        candidates = [
            os.path.join(base_dir, "model_assets"),
            os.path.join(base_dir, "models"),
            base_dir,
            os.path.expanduser(
                r"~/.cache/huggingface/hub/models--itayinbar--Mishkefet-v1/snapshots/16380452d62839f369c36f17312c94d5d1af1768"
            ),
        ]
        for c in candidates:
            if os.path.exists(os.path.join(c, "mishkefet-v1.pt")):
                return c
        return candidates[0]

    def _ensure_word_lm(self):
        """Lazily loads WordUnigramLM from hebrew_words.json (with 1-char bonus disabled)."""
        if self._word_lm is not None or self._word_lm_loaded_attempted:
            return self._word_lm
        with self._word_lm_lock:
            if self._word_lm is not None or self._word_lm_loaded_attempted:
                return self._word_lm
            self._word_lm_loaded_attempted = True
            candidates = [os.path.join(self.model_dir, "hebrew_words.json")]
            try:
                from core.resources import get_resource_path
                candidates.append(get_resource_path(os.path.join("model_assets", "hebrew_words.json")))
            except Exception:
                pass
            for path in candidates:
                if os.path.isfile(path):
                    try:
                        from core.hebocr.wordlm import WordUnigramLM
                        from core.rule_engine import get_domain_torah_vocab
                        word_lm = WordUnigramLM.load(path)
                        # Seed Aramaic/Yeshivish/rabbinic base priors permanently before profile overrides
                        word_lm.boost_words(get_domain_torah_vocab(), boost_factor=200, replace=False)
                        word_lm._applied_boosts.clear()
                        self._word_lm = word_lm
                        break
                    except Exception:
                        pass
            return self._word_lm

    def _sync_word_lm_with_learning(self, learning_engine) -> Optional[Any]:
        """Fuses user profile vocabulary words into the WordUnigramLM when High-Accuracy mode is active."""
        word_lm = self._ensure_word_lm()
        if word_lm is None:
            return None
        if learning_engine is None or not hasattr(learning_engine, "get_profile_vocabulary_words"):
            return word_lm

        with self._word_lm_lock:
            prev_eng = self._word_lm_engine_ref() if self._word_lm_engine_ref is not None else None
            cache_ver = getattr(learning_engine, "_cache_version", None)
            same_engine = prev_eng is learning_engine
            if (not same_engine) or (cache_ver != self._word_lm_vocab_sig) or (cache_ver is None):
                try:
                    vocab = learning_engine.get_profile_vocabulary_words(min_freq=1)
                    if isinstance(vocab, dict):
                        word_lm.boost_words(vocab, boost_factor=500, replace=True)
                    try:
                        self._word_lm_engine_ref = weakref.ref(learning_engine)
                    except TypeError:
                        self._word_lm_engine_ref = None
                    self._word_lm_vocab_sig = cache_ver
                except Exception:
                    pass
        return word_lm

    def _ensure_hebrew_lexicon(self):
        if self._hebrew_lexicon is None:
            from core.bilingual_ocr import HebrewLexicon
            self._hebrew_lexicon = HebrewLexicon(model_dir=self.model_dir)
        return self._hebrew_lexicon

    def load_model(self):
        """Thread-safely loads Mishkefet model into memory if not already loaded."""
        if self._is_loaded and self._recognizer is not None:
            return
        with self._load_lock:
            if self._is_loaded and self._recognizer is not None:
                return

            if not os.path.exists(self.checkpoint_path):
                raise FileNotFoundError(
                    f"Mishkefet model checkpoint not found at: {self.checkpoint_path}.\n"
                    f"Please run 'python scripts/download_model.py' to download the weights from GitHub Releases."
                )

            _configure_torch_once()
            from core.hebocr.recognize import Recognizer, build_hebrew_allowed_mask

            word_lm = self._ensure_word_lm() if self.high_accuracy_mode else None
            beam_w = self.HIGH_ACC_BEAM_WIDTH if self.high_accuracy_mode else 0
            word_w = self.HIGH_ACC_WORD_WEIGHT if (self.high_accuracy_mode and word_lm is not None) else 0.0

            rec = Recognizer(
                self.checkpoint_path,
                device=_resolve_device(),
                beam_width=beam_w,
                word_lm=word_lm,
                word_weight=word_w,
            )
            # Mask out the unused Arabic/European chars in Mishkefet's 198-char vocab
            rec.allowed_char_mask = build_hebrew_allowed_mask(rec.charset, allow_latin=True)
            self._recognizer = rec
            self._is_loaded = True

    def set_accuracy_mode(self, high_accuracy: bool):
        """Switches between Fast Greedy (beam=0) and High-Accuracy WordLM Beam Search (beam=10, word_weight=0.12) live."""
        self.high_accuracy_mode = bool(high_accuracy)
        if self._recognizer is not None:
            if self.high_accuracy_mode:
                word_lm = self._ensure_word_lm()
                self._recognizer.beam_width = self.HIGH_ACC_BEAM_WIDTH
                self._recognizer.word_lm = word_lm
                self._recognizer.word_weight = self.HIGH_ACC_WORD_WEIGHT if word_lm is not None else 0.0
            else:
                self._recognizer.beam_width = 0
                self._recognizer.word_lm = None
                self._recognizer.word_weight = 0.0

    def set_language_mode(self, mode: str) -> str:
        """Sets active OCR language mode: 'he', 'he+en', or 'en'."""
        from core.bilingual_ocr import normalize_language_mode
        self.language_mode = normalize_language_mode(mode)
        return self.language_mode

    def _ensure_english_recognizer_stub(self):
        """Creates the lightweight EnglishRecognizer wrapper WITHOUT loading weights into RAM yet."""
        if self._english_recognizer is not None:
            return self._english_recognizer
        with self._load_lock:
            if self._english_recognizer is None:
                from core.bilingual_ocr import EnglishRecognizer, resolve_english_model_dir

                en_dir = resolve_english_model_dir(self.model_dir)
                self._english_recognizer = EnglishRecognizer(
                    model_dir=en_dir,
                    device=_resolve_device(),
                )
        return self._english_recognizer

    def load_english_model(self):
        """Thread-safely loads the offline English handwriting + print recognizer (TrOCR-small)."""
        if self._english_recognizer is not None and self._english_recognizer.is_ready():
            return
        with self._load_lock:
            if self._english_recognizer is not None and self._english_recognizer.is_ready():
                return
            _configure_torch_once()
            from core.bilingual_ocr import EnglishRecognizer, resolve_english_model_dir

            if self._english_recognizer is None:
                en_dir = resolve_english_model_dir(self.model_dir)
                self._english_recognizer = EnglishRecognizer(
                    model_dir=en_dir,
                    device=_resolve_device(),
                )
            self._ensure_hebrew_lexicon()
            self._english_recognizer.load()

    def is_english_ready(self) -> bool:
        return self._english_recognizer is not None and self._english_recognizer.is_ready()

    def load_printed_model(self):
        """Thread-safely loads the offline printed/typed Hebrew & English ONNX recognizer."""
        if self._printed_recognizer is not None and self._printed_recognizer.is_ready():
            return
        with self._load_lock:
            if self._printed_recognizer is not None and self._printed_recognizer.is_ready():
                return
            from core.printed_ocr import PrintedRecognizer, resolve_printed_model_path

            if self._printed_recognizer is None:
                pr_path = resolve_printed_model_path(self.model_dir)
                self._printed_recognizer = PrintedRecognizer(model_path=pr_path)
            self._ensure_hebrew_lexicon()
            self._printed_recognizer.load()

    def is_printed_ready(self) -> bool:
        return self._printed_recognizer is not None and self._printed_recognizer.is_ready()

    def load_sefer_model(self):
        """Thread-safely loads the offline Rashi script, older print & niqqud ONNX recognizer."""
        if self._sefer_recognizer is not None and self._sefer_recognizer.is_ready():
            return
        with self._load_lock:
            if self._sefer_recognizer is not None and self._sefer_recognizer.is_ready():
                return
            from core.printed_ocr import PrintedRecognizer, resolve_sefer_model_path

            if self._sefer_recognizer is None:
                sf_path = resolve_sefer_model_path(self.model_dir)
                self._sefer_recognizer = PrintedRecognizer(model_path=sf_path)
            self._ensure_hebrew_lexicon()
            self._sefer_recognizer.load()

    def is_sefer_ready(self) -> bool:
        return self._sefer_recognizer is not None and self._sefer_recognizer.is_ready()

    def is_ready(self) -> bool:
        return self._is_loaded and self._recognizer is not None

    def crop_document_if_desk_with_map(self, img: Image.Image) -> Tuple[Image.Image, dict]:
        """
        Detects if an image is a page photographed on a darker table/desk background.
        Applies 4-point perspective dewarp ("CamScanner" flatten) when tilted, or clean crop.
        Trims a ~1.2% safety inset inside the paper edge so dark desk slivers never create phantom edge letters.
        Returns (cropped_img, coord_info) for exact inverse bounding-box mapping.
        """
        coord_info = {"mode": "identity", "inset_x": 0, "inset_y": 0}
        try:
            arr = np.array(img.convert("RGB"))
            gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)
            h, w = gray.shape

            scale = 800.0 / max(h, w) if max(h, w) > 800 else 1.0
            if scale < 1.0:
                small_gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
            else:
                small_gray = gray

            sh, sw = small_gray.shape
            small_area = sh * sw

            border_thickness = max(2, int(min(sh, sw) * 0.03))
            top = small_gray[:border_thickness, :]
            bottom = small_gray[-border_thickness:, :]
            left = small_gray[:, :border_thickness]
            right = small_gray[:, -border_thickness:]
            border_pixels = np.concatenate([top.ravel(), bottom.ravel(), left.ravel(), right.ravel()])
            border_p50 = float(np.median(border_pixels))
            border_p85 = float(np.percentile(border_pixels, 85))
            border_std = float(np.std(border_pixels))
            border_mean = float(np.mean(border_pixels))
            center_mean = float(
                np.mean(small_gray[int(sh * 0.25) : int(sh * 0.75), int(sw * 0.25) : int(sw * 0.75)])
            )

            if center_mean - border_mean > 25.0:
                blurred = cv2.GaussianBlur(small_gray, (5, 5), 0)
                # Anchor split threshold from the dark desk background so shadowed half-pages stay included
                adaptive_split = border_mean + (center_mean - border_mean) * 0.25
                desk_bound = max(border_p85 + 12.0, border_p50 + max(24.0, 2.2 * border_std))
                split_thresh = int(
                    min(
                        max(border_p50 + 18.0, adaptive_split),
                        max(border_p50 + 30.0, desk_bound),
                    )
                )
                _, thresh = cv2.threshold(blurred, split_thresh, 255, cv2.THRESH_BINARY)

                kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7))
                thresh = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, kernel)

                contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                if contours:
                    largest = max(contours, key=cv2.contourArea)
                    l_box = cv2.boundingRect(largest)
                    # Merge adjacent bright/shadowed page halves separated by a crease or shadow band
                    merged_parts = [largest]
                    for cnt in contours:
                        if cnt is largest:
                            continue
                        if cv2.contourArea(cnt) > 0.06 * small_area and _contours_share_page(
                            l_box, cv2.boundingRect(cnt), sh, sw
                        ):
                            merged_parts.append(cnt)
                    doc_contour = (
                        cv2.convexHull(np.vstack(merged_parts))
                        if len(merged_parts) > 1
                        else largest
                    )
                    c_area = cv2.contourArea(doc_contour)
                    if c_area > 0.35 * small_area:
                        peri = cv2.arcLength(doc_contour, True)
                        approx = cv2.approxPolyDP(doc_contour, 0.025 * peri, True)
                        if len(approx) == 4 and cv2.isContourConvex(approx):
                            pts_small = approx.reshape(4, 2).astype("float32")
                            rect_small = _order_quad_points(pts_small)
                            rect_orig = rect_small / scale

                            (tl, tr, br, bl) = rect_orig
                            width_a = np.linalg.norm(br - bl)
                            width_b = np.linalg.norm(tr - tl)
                            max_w = int(max(width_a, width_b))

                            height_a = np.linalg.norm(tr - br)
                            height_b = np.linalg.norm(tl - bl)
                            max_h = int(max(height_a, height_b))

                            orig_ar = w / max(1.0, float(h))
                            new_ar = max_w / max(1.0, float(max_h))
                            ar_ratio = new_ar / max(1e-3, orig_ar)

                            top_tilt = abs(tr[1] - tl[1]) / max(1.0, max_w)
                            side_tilt = abs(br[0] - tr[0]) / max(1.0, max_h)

                            # Guard against bogus interior shadow quads that chop pages or warp blank borders
                            quad_mask = np.zeros((sh, sw), dtype=np.uint8)
                            cv2.fillConvexPoly(quad_mask, rect_small.astype(np.int32), 1)
                            quad_ok = (
                                max_w > 0.55 * w
                                and max_h > 0.55 * h
                                and 0.48 <= ar_ratio <= 2.10
                                and (top_tilt > 0.02 or side_tilt > 0.02)
                                and _quad_angles_sane(rect_small, 50.0, 130.0)
                                and not _quad_discards_too_much_ink(small_gray, quad_mask > 0)
                            )
                            if quad_ok:
                                dst = np.array(
                                    [
                                        [0, 0],
                                        [max_w - 1, 0],
                                        [max_w - 1, max_h - 1],
                                        [0, max_h - 1],
                                    ],
                                    dtype="float32",
                                )
                                M = cv2.getPerspectiveTransform(rect_orig, dst)
                                M_inv = np.linalg.inv(M)
                                warped = cv2.warpPerspective(
                                    arr, M, (max_w, max_h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE
                                )

                                # Reject degenerate blank/flat warps (e.g., locked onto a solid table patch)
                                # when the original image itself actually contains content/contrast
                                warped_gray_chk = cv2.cvtColor(warped, cv2.COLOR_RGB2GRAY)
                                center_roi_chk = gray[int(h * 0.20) : int(h * 0.80), int(w * 0.20) : int(w * 0.80)]
                                orig_has_content = float(np.std(center_roi_chk)) >= 12.0 if center_roi_chk.size > 0 else False
                                warp_not_blank = (not orig_has_content) or (float(np.std(warped_gray_chk)) >= 12.0)
                                if warp_not_blank:
                                    # Trim safety border inset so dark desk edges never bleed into OCR,
                                    # using a tiny top inset (0.3%) to preserve top-corner "בס\"ד" headers
                                    ix = max(4, int(max_w * 0.012))
                                    iy_top = max(2, int(max_h * 0.003))
                                    iy_bot = max(4, int(max_h * 0.010))
                                    if max_w - 2 * ix > 100 and max_h - (iy_top + iy_bot) > 100:
                                        warped = warped[iy_top : max_h - iy_bot, ix : max_w - ix]
                                    else:
                                        ix, iy_top = 0, 0

                                    coord_info = {
                                        "mode": "perspective",
                                        "M_inv": M_inv,
                                        "inset_x": ix,
                                        "inset_y": iy_top,
                                    }
                                    try:
                                        from core.logger import log
                                        log.info(
                                            f"Perspective dewarp applied: flattened {w}x{h} -> {warped.shape[1]}x{warped.shape[0]}"
                                        )
                                    except Exception:
                                        pass
                                    return Image.fromarray(warped), coord_info

                        # Fallback: clean bounding-box crop with 1% inward trim against dark edges
                        x, y, cw, ch = cv2.boundingRect(doc_contour)
                        bbox_mask = np.zeros((sh, sw), dtype=bool)
                        bbox_mask[max(0, y) : min(sh, y + ch), max(0, x) : min(sw, x + cw)] = True
                        orig_x = max(0, int(x / scale))
                        orig_y = max(0, int(y / scale))
                        orig_w = min(w - orig_x, int(cw / scale))
                        orig_h = min(h - orig_y, int(ch / scale))
                        if (
                            orig_w > 0.45 * w
                            and orig_h > 0.45 * h
                            and not _quad_discards_too_much_ink(small_gray, bbox_mask)
                        ):
                            ix = max(2, int(orig_w * 0.008))
                            iy = max(2, int(orig_h * 0.008))
                            ix_l = ix if orig_x > 2 else 0
                            iy_t = iy if orig_y > 2 else 0
                            ix_r = ix if (orig_x + orig_w) < (w - 2) else 0
                            iy_b = iy if (orig_y + orig_h) < (h - 2) else 0
                            cx1 = min(w - 1, orig_x + ix_l)
                            cy1 = min(h - 1, orig_y + iy_t)
                            cx2 = max(cx1 + 50, orig_x + orig_w - ix_r)
                            cy2 = max(cy1 + 50, orig_y + orig_h - iy_b)
                            coord_info = {
                                "mode": "crop",
                                "offset_x": cx1,
                                "offset_y": cy1,
                                "inset_x": 0,
                                "inset_y": 0,
                            }
                            return img.crop((cx1, cy1, cx2, cy2)), coord_info

            # Single-edge / partial-border dark desk strip trimming (e.g., wood table visible on only 1-2 sides)
            center_roi = small_gray[int(sh * 0.20) : int(sh * 0.80), int(sw * 0.20) : int(sw * 0.80)]
            center_p50 = float(np.percentile(center_roi, 50)) if center_roi.size > 0 else 0.0
            if center_p50 >= 120.0 and sw >= 60 and sh >= 60:
                col_p75 = np.percentile(small_gray, 75, axis=0)
                row_p75 = np.percentile(small_gray, 75, axis=1)
                dark_gap = 28.0
                max_tx = max(4, int(sw * 0.18))
                max_ty = max(4, int(sh * 0.18))
                probe_x = max(3, int(round(sw * 0.008)))
                probe_y = max(3, int(round(sh * 0.008)))
                pad_x = max(2, int(round(sw * 0.004)))
                pad_y = max(2, int(round(sh * 0.004)))

                trim_l = 0
                if float(np.median(col_p75[:probe_x])) < (center_p50 - dark_gap):
                    edge_ref = float(np.median(col_p75[:probe_x]))
                    thresh = edge_ref + (center_p50 - edge_ref) * 0.45
                    while trim_l < max_tx and col_p75[trim_l] < thresh:
                        trim_l += 1
                    if trim_l > 0:
                        trim_l = min(max_tx, trim_l + pad_x)

                trim_r = 0
                if float(np.median(col_p75[-probe_x:])) < (center_p50 - dark_gap):
                    edge_ref = float(np.median(col_p75[-probe_x:]))
                    thresh = edge_ref + (center_p50 - edge_ref) * 0.45
                    while trim_r < max_tx and col_p75[sw - 1 - trim_r] < thresh:
                        trim_r += 1
                    if trim_r > 0:
                        trim_r = min(max_tx, trim_r + pad_x)

                trim_t = 0
                if float(np.median(row_p75[:probe_y])) < (center_p50 - dark_gap):
                    edge_ref = float(np.median(row_p75[:probe_y]))
                    thresh = edge_ref + (center_p50 - edge_ref) * 0.45
                    while trim_t < max_ty and row_p75[trim_t] < thresh:
                        trim_t += 1
                    if trim_t > 0:
                        trim_t = min(max_ty, trim_t + pad_y)

                trim_b = 0
                if float(np.median(row_p75[-probe_y:])) < (center_p50 - dark_gap):
                    edge_ref = float(np.median(row_p75[-probe_y:]))
                    thresh = edge_ref + (center_p50 - edge_ref) * 0.45
                    while trim_b < max_ty and row_p75[sh - 1 - trim_b] < thresh:
                        trim_b += 1
                    if trim_b > 0:
                        trim_b = min(max_ty, trim_b + pad_y)

                if trim_l > 0 and _strip_has_text_strokes(small_gray[:, :trim_l]):
                    trim_l = 0
                if trim_r > 0 and _strip_has_text_strokes(small_gray[:, sw - trim_r :]):
                    trim_r = 0
                if trim_t > 0 and _strip_has_text_strokes(small_gray[:trim_t, :]):
                    trim_t = 0
                if trim_b > 0 and _strip_has_text_strokes(small_gray[sh - trim_b :, :]):
                    trim_b = 0

                if trim_l > 0 or trim_r > 0 or trim_t > 0 or trim_b > 0:
                    cx1 = int(round(trim_l / scale))
                    cy1 = int(round(trim_t / scale))
                    cx2 = w - int(round(trim_r / scale))
                    cy2 = h - int(round(trim_b / scale))
                    if (cx2 - cx1) >= int(w * 0.72) and (cy2 - cy1) >= int(h * 0.72):
                        coord_info = {
                            "mode": "crop",
                            "offset_x": cx1,
                            "offset_y": cy1,
                            "inset_x": 0,
                            "inset_y": 0,
                        }
                        try:
                            from core.logger import log
                            log.info(
                                f"Single-edge desk trim applied: {w}x{h} -> {cx2 - cx1}x{cy2 - cy1} "
                                f"(L={cx1}, R={w - cx2}, T={cy1}, B={h - cy2})"
                            )
                        except Exception:
                            pass
                        return img.crop((cx1, cy1, cx2, cy2)), coord_info
        except Exception:
            pass
        return img, coord_info

    def crop_document_if_desk(self, img: Image.Image) -> Image.Image:
        """Backward-compatible wrapper returning just the cropped/warped PIL image."""
        cropped, _ = self.crop_document_if_desk_with_map(img)
        return cropped

    @staticmethod
    def _detect_and_clean_red_margin_strip(
        rgb: np.ndarray,
        gray: np.ndarray,
        redness: np.ndarray,
        r_f: np.ndarray,
        g_f: np.ndarray,
        b_f: np.ndarray,
        x_start: int,
        x_end: int,
        paper_rgb: np.ndarray,
    ) -> Tuple[Optional[int], Optional[np.ndarray], float]:
        """
        Detects a thin vertical red margin line inside [x_start:x_end], requiring vertical
        morphological continuity spanning >= 45% of page height with width <= 8px, and erases
        ONLY pixels on that thin vertical line mask (protecting red pen handwriting!).
        Returns (global_median_x_or_None, global_x_per_row_or_None, coverage_ratio).
        """
        h, w, _ = rgb.shape
        strip_w = x_end - x_start
        if strip_w < 12 or h < 120:
            return None, None, 0.0

        s_red = redness[:, x_start:x_end]
        s_r = r_f[:, x_start:x_end]
        s_g = g_f[:, x_start:x_end]
        s_b = b_f[:, x_start:x_end]
        s_gray = gray[:, x_start:x_end]

        # Local paper-relative redness handles cool/blue phone white balance (where paper B > R!)
        # and dim shadows where absolute R-B drops below zero even on a clear vertical red margin line.
        local_bg_red = cv2.GaussianBlur(s_red, (31, 1), 0)
        local_red = s_red - local_bg_red
        red_px = (
            ((s_red > 7.5) & ((s_r - s_b) > 6.0) & ((s_r - s_g) > 4.0))
            | ((local_red > 4.0) & ((s_r - s_g) > 3.5) & (s_gray > 75))
        )
        if int(np.count_nonzero(red_px)) < int(h * 0.35):
            return None, None, 0.0

        red_u8 = (red_px.astype(np.uint8) * 255)
        # Exclude wide red regions (e.g. thick red pen drawings/stamps) while scaling proportionally with camera resolution
        max_red_k = max(11, int(round(w * 0.0055)) | 1)
        thick_red = cv2.morphologyEx(red_u8, cv2.MORPH_OPEN, np.ones((1, max_red_k), np.uint8))
        thin_red = cv2.subtract(red_u8, thick_red)
        if int(np.count_nonzero(thin_red.any(axis=1))) < int(h * 0.30):
            return None, None, 0.0

        # Bridge tiny vertical crossings where dark handwriting crosses the red margin line
        thin_closed = cv2.morphologyEx(thin_red, cv2.MORPH_CLOSE, np.ones((11, 3), np.uint8))

        # Fit straight vertical track using column-wise band peaks (robust to slight lens wobble/breaks)
        seg_len = max(32, int(round(h * 0.045)))
        vert_runs = np.zeros_like(thin_red)
        for ang in (-4.0, -3.0, -2.0, -1.0, -0.5, 0.0, 0.5, 1.0, 2.0, 3.0, 4.0):
            vk = _oriented_line_kernel(seg_len, ang, vertical=True)
            vert_runs = cv2.bitwise_or(vert_runs, cv2.morphologyEx(thin_closed, cv2.MORPH_OPEN, vk))

        thin_dil = cv2.dilate(thin_red, np.ones((1, 3), np.uint8))
        vert_thin = cv2.bitwise_and(vert_runs, thin_dil)
        if int(np.count_nonzero(vert_thin.any(axis=1))) < int(h * 0.32):
            # Fallback: if morphological 1px kernel broke on a slightly curved/faded line, check thin_red bands
            # (still strictly requires >= 40% straight-line band coverage within ±8px!)
            if int(np.count_nonzero(thin_red.any(axis=1))) < int(h * 0.48):
                return None, None, 0.0
            fit_mask = thin_red
            min_cov_req = 0.40
        else:
            fit_mask = vert_thin
            min_cov_req = 0.36

        # Fit linear track x(y) across 12 vertical bands using per-band peak column (ignoring stray margin marks)
        n_bands = 12
        band_h = max(1, h // n_bands)
        band_ys: List[float] = []
        band_xs: List[float] = []
        for b_idx in range(n_bands):
            by1 = b_idx * band_h
            by2 = h if b_idx == n_bands - 1 else (b_idx + 1) * band_h
            sub = fit_mask[by1:by2, :]
            col_counts = np.count_nonzero(sub, axis=0)
            if int(col_counts.max()) >= max(4, int((by2 - by1) * 0.14)):
                peak_x = int(np.argmax(col_counts))
                near = sub[:, max(0, peak_x - 3) : min(strip_w, peak_x + 4)]
                _, xs_b = np.where(near > 0)
                if xs_b.size > 0:
                    band_ys.append(0.5 * (by1 + by2))
                    band_xs.append(float(max(0, peak_x - 3)) + float(np.median(xs_b)))

        if len(band_ys) < 4:
            return None, None, 0.0

        # Robust consensus line fit: drop outlier bands that don't agree with the dominant vertical slope/position
        ys_arr = np.array(band_ys, dtype=np.float64)
        xs_arr = np.array(band_xs, dtype=np.float64)
        med_x = float(np.median(xs_arr))
        inliers = np.abs(xs_arr - med_x) <= max(28.0, strip_w * 0.12)
        if int(np.count_nonzero(inliers)) >= 4:
            ys_arr = ys_arr[inliers]
            xs_arr = xs_arr[inliers]

        slope, intercept = np.polyfit(ys_arr, xs_arr, 1)
        # Reject diagonal strokes (> ~5 deg slant)
        if abs(float(slope)) > 0.09:
            return None, None, 0.0

        ys = np.arange(h, dtype=np.float32)
        track_local = np.clip(float(slope) * ys + float(intercept), 0.0, float(strip_w - 1))

        # Verify straight-line vertical height continuity strictly along the fitted thin vertical track
        ys_hit, xs_hit = np.where(fit_mask > 0)
        on_track = np.abs(xs_hit.astype(np.float32) - track_local[ys_hit]) <= 8.0
        covered_rows = int(np.unique(ys_hit[on_track]).size)
        coverage = covered_rows / float(h)
        if coverage < min_cov_req:
            return None, None, coverage

        # Build surgical thin-line mask: ONLY pixels within ±5.5px of track_local AND in thin_red (dilated ±1px)
        # This guarantees nearby red pen handwriting is never erased!
        col_grid = np.arange(strip_w, dtype=np.float32)[None, :]
        near_track = np.abs(col_grid - track_local[:, None]) <= max(5.5, max_red_k * 0.48)
        # Protect dark blue/black handwriting ink crossing the line (low redness), while erasing dark-red in shadows
        dark_ink = (s_gray < 120) & (local_red < 8.0) & (s_red < 15.0)
        erase_mask = near_track & (thin_dil > 0) & (~dark_ink)

        if np.any(erase_mask):
            chunk_h = 64
            for cy1 in range(0, h, chunk_h):
                cy2 = min(h, cy1 + chunk_h)
                sub_mask = erase_mask[cy1:cy2, :]
                if not np.any(sub_mask):
                    continue
                cx_global = x_start + int(round(float(np.mean(track_local[cy1:cy2]))))
                # Sample clean paper immediately inward toward page center
                if cx_global < w // 2:
                    sample_x1 = min(w - 1, cx_global + 10)
                    sample_x2 = min(w, cx_global + 34)
                else:
                    sample_x1 = max(0, cx_global - 34)
                    sample_x2 = max(1, cx_global - 10)
                local_bg = rgb[cy1:cy2, sample_x1:sample_x2]
                local_fill = (
                    np.percentile(local_bg.reshape(-1, 3), 75, axis=0).astype(np.uint8)
                    if local_bg.size >= 30
                    else paper_rgb
                )
                rgb[cy1:cy2, x_start:x_end][sub_mask] = local_fill

        track_global = track_local + float(x_start)
        red_margin_x = int(round(float(np.median(track_global))))
        return red_margin_x, track_global, coverage

    def set_handwriting_preset(self, preset: str) -> str:
        """Sets active handwriting preset ('auto', 'he_cursive', 'he_block', 'en_print', 'en_cursive', 'faint_pencil')."""
        key = str(preset or "auto").strip().lower()
        self.handwriting_preset = key if key in HANDWRITING_PRESETS else "auto"
        return self.handwriting_preset

    def suppress_bleedthrough(self, img: Image.Image) -> Image.Image:
        """Gently attenuates faint mirrored reverse-side bleed-through on thin looseleaf paper.
        Only lifts pixels sitting slightly below local paper luminance (ghost ink), preserving darker real pen strokes."""
        try:
            rgb = np.array(img.convert("RGB"))
            gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
            h, w = gray.shape
            if h < 40 or w < 40:
                return img
            # Local paper background estimate using wide dilation + Gaussian blur (tracks paper lighting, ignores text)
            scale = min(1.0, 480.0 / float(max(h, w)))
            sw = max(8, int(round(w * scale)))
            sh = max(8, int(round(h * scale)))
            small = cv2.resize(gray, (sw, sh), interpolation=cv2.INTER_AREA) if scale < 1.0 else gray
            dil = cv2.dilate(small, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11)))
            bg_sm = cv2.GaussianBlur(dil, (0, 0), sigmaX=max(6.0, min(sw, sh) / 18.0))
            bg = cv2.resize(bg_sm, (w, h), interpolation=cv2.INTER_LINEAR) if scale < 1.0 else bg_sm
            diff = bg - gray  # positive where darker than local paper
            # Ghost bleed-through typically sits in [4..28] gray levels below local paper; real pen ink is much darker
            p_ink = float(np.percentile(diff, 98.5))
            if p_ink < 35.0:
                # Faint-pencil page: stay conservative so real light strokes are untouched
                ghost_max = max(8.0, p_ink * 0.25)
            else:
                ghost_max = min(28.0, max(12.0, p_ink * 0.22))
            ghost_mask = (diff > 2.5) & (diff < ghost_max)
            if np.any(ghost_mask):
                out = rgb.astype(np.float32)
                for ch_idx in range(3):
                    ch = out[:, :, ch_idx]
                    ch[ghost_mask] = np.clip(ch[ghost_mask] + diff[ghost_mask] * 0.85, 0.0, 255.0)
                return Image.fromarray(out.astype(np.uint8))
            return img
        except Exception:
            return img

    def _detect_and_clean_gray_margin_strip(
        self,
        rgb: np.ndarray,
        gray: np.ndarray,
        x_start: int,
        x_end: int,
        paper_rgb: np.ndarray,
    ) -> Optional[int]:
        """Second-pass fallback strictly for fully desaturated/grayed-out vertical margin lines in deep shadow.
        Uses strict straight-line continuity (>= 55% height within ±3.5px, width <= 6px) and protects crossing dark pen ink."""
        h, w, _ = rgb.shape
        strip_w = x_end - x_start
        if strip_w < 24 or h < 300:
            return None
        s_gray = gray[:, x_start:x_end].astype(np.float32)
        bg = cv2.GaussianBlur(s_gray, (21, 1), 0)
        dip = bg - s_gray
        edge_mask = ((dip > 4.5) & (s_gray > 95)).astype(np.uint8) * 255
        thick = cv2.morphologyEx(edge_mask, cv2.MORPH_OPEN, np.ones((1, 7), np.uint8))
        thin = cv2.subtract(edge_mask, thick)
        if int(np.count_nonzero(thin.any(axis=1))) < int(h * 0.45):
            return None
        n_bands = 12
        band_h = max(1, h // n_bands)
        band_ys: List[float] = []
        band_xs: List[float] = []
        for b_idx in range(n_bands):
            by1 = b_idx * band_h
            by2 = h if b_idx == n_bands - 1 else (b_idx + 1) * band_h
            cc = np.count_nonzero(thin[by1:by2, :], axis=0)
            if int(cc.max()) >= max(8, int((by2 - by1) * 0.28)):
                band_ys.append(0.5 * (by1 + by2))
                band_xs.append(float(int(np.argmax(cc))))
        if len(band_ys) < 6:
            return None
        ys_arr = np.array(band_ys, dtype=np.float64)
        xs_arr = np.array(band_xs, dtype=np.float64)
        med_x = float(np.median(xs_arr))
        inliers = np.abs(xs_arr - med_x) <= 22.0
        if int(np.count_nonzero(inliers)) < 6:
            return None
        slope, intercept = np.polyfit(ys_arr[inliers], xs_arr[inliers], 1)
        if abs(float(slope)) > 0.06:
            return None
        ys = np.arange(h, dtype=np.float32)
        track = np.clip(float(slope) * ys + float(intercept), 0.0, float(strip_w - 1))
        ys_hit, xs_hit = np.where(thin > 0)
        on_track = np.abs(xs_hit.astype(np.float32) - track[ys_hit]) <= 4.0
        coverage = int(np.unique(ys_hit[on_track]).size) / float(h)
        if coverage < 0.55:
            return None
        # Erase strictly faint line pixels along track, protecting real dark crossing pen ink
        col_grid = np.arange(strip_w, dtype=np.float32)[None, :]
        near = np.abs(col_grid - track[:, None]) <= 3.5
        erase = near & (thin > 0) & (s_gray >= 115) & (dip < 26.0)
        if np.any(erase):
            for cy1 in range(0, h, 64):
                cy2 = min(h, cy1 + 64)
                sub = erase[cy1:cy2, :]
                if not np.any(sub):
                    continue
                cx = x_start + int(round(float(np.mean(track[cy1:cy2]))))
                sx1 = min(w - 1, cx + 10) if cx < w // 2 else max(0, cx - 34)
                sx2 = min(w, cx + 34) if cx < w // 2 else max(1, cx - 10)
                local_bg = rgb[cy1:cy2, sx1:sx2]
                fill = (
                    np.percentile(local_bg.reshape(-1, 3), 75, axis=0).astype(np.uint8)
                    if local_bg.size >= 30
                    else paper_rgb
                )
                rgb[cy1:cy2, x_start:x_end][sub] = fill
        return int(round(float(np.median(track)))) + x_start

    def clean_looseleaf_artifacts(self, img: Image.Image) -> Tuple[Image.Image, Optional[int]]:
        """
        Automatically cleans standard looseleaf notebook artifacts WITHOUT erasing real ink:
          1. Circular dark binder holes in left/right 14% margins -> filled with local paper color
          2. Vertical red looseleaf margin line in BOTH left 25% & right 25% (Hebrew notebooks / reverse looseleaf),
             requiring >= 45% vertical continuity and width <= 8px so red pen handwriting is preserved
          3. Pale blue horizontal ruled lines in the empty margin outside the red line, gated by horizontal
             morphological opening so curved blue pen ink (including margin numbers!) is 100% preserved.
        Returns (cleaned_img, red_margin_x_or_None).
        """
        red_margin_x = None
        try:
            rgb = np.array(img.convert("RGB"))
            h, w, _ = rgb.shape
            if h < 200 or w < 200:
                return img, None

            # Estimate bright paper background color (75th percentile in center region)
            center_patch = rgb[int(h * 0.15) : int(h * 0.85), int(w * 0.20) : int(w * 0.85)]
            paper_rgb = np.percentile(center_patch.reshape(-1, 3), 75, axis=0).astype(np.uint8)
            gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)

            # 1. Detect & fill dark circular binder holes in left 14% and right 14% strips
            margin_w = int(w * 0.14)
            page_area = float(h * w)
            min_hole_area = max(120.0, page_area * 0.00035)
            max_hole_area = page_area * 0.0075

            holes_removed = 0
            open_k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13))
            close_k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
            for x_off in (0, w - margin_w):
                strip = gray[:, x_off : x_off + margin_w]
                dark_thresh = min(148, max(55, int(np.percentile(strip, 65)) - 70))
                _, mask = cv2.threshold(strip, dark_thresh, 255, cv2.THRESH_BINARY_INV)
                mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, open_k)
                mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, close_k)
                contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                for cnt in contours:
                    area = cv2.contourArea(cnt)
                    if min_hole_area <= area <= max_hole_area:
                        bx, by, bw, bh = cv2.boundingRect(cnt)
                        aspect = bw / max(1.0, float(bh))
                        peri = cv2.arcLength(cnt, True)
                        circ = (4.0 * np.pi * area / (peri * peri)) if peri > 0 else 0.0
                        fill_ratio = area / max(1.0, float(bw * bh))
                        hugs_outer_edge = (
                            (x_off == 0 and (bx + bw) < int(w * 0.085))
                            or (x_off > 0 and (x_off + bx) > int(w * 0.915))
                        )
                        min_circ = 0.34 if hugs_outer_edge else 0.42
                        min_fill = 0.46 if hugs_outer_edge else 0.52
                        if 0.55 <= aspect <= 1.85 and circ >= min_circ and fill_ratio >= min_fill:
                            cx = x_off + bx + bw // 2
                            cy = by + bh // 2
                            rad = int(max(bw, bh) * 0.68) + 6
                            py1 = max(0, cy - rad - 24)
                            py2 = min(h, cy + rad + 24)
                            px1 = max(0, cx - rad - 24)
                            px2 = min(w, cx + rad + 24)
                            local_patch = rgb[py1:py2, px1:px2]
                            local_gray = gray[py1:py2, px1:px2]
                            bright_px = local_patch[local_gray > dark_thresh + 25]
                            fill_rgb = (
                                np.percentile(bright_px, 75, axis=0).astype(np.uint8)
                                if len(bright_px) >= 40
                                else paper_rgb
                            )
                            cv2.circle(rgb, (cx, cy), rad, tuple(int(c) for c in fill_rgb), -1)
                            holes_removed += 1

            # Recompute float channels after hole filling
            r_f = rgb[:, :, 0].astype(np.float32)
            g_f = rgb[:, :, 1].astype(np.float32)
            b_f = rgb[:, :, 2].astype(np.float32)
            redness = r_f - 0.5 * (g_f + b_f)

            # 2. Search BOTH left 25% and right 25% for a continuous thin vertical red margin line
            band_w = int(w * 0.25)
            left_x, left_track, left_cov = self._detect_and_clean_red_margin_strip(
                rgb, gray, redness, r_f, g_f, b_f, 0, band_w, paper_rgb
            )
            right_x, right_track, right_cov = self._detect_and_clean_red_margin_strip(
                rgb, gray, redness, r_f, g_f, b_f, w - band_w, w, paper_rgb
            )

            detected_margins: List[Tuple[str, int, np.ndarray, float]] = []
            if left_x is not None and left_track is not None:
                detected_margins.append(("left", left_x, left_track, left_cov))
            if right_x is not None and right_track is not None:
                detected_margins.append(("right", right_x, right_track, right_cov))

            if detected_margins:
                detected_margins.sort(key=lambda item: item[3], reverse=True)
                red_margin_x = detected_margins[0][1]
            else:
                # Second-pass grayscale fallback for completely desaturated/faded margin lines in deep shadow
                g_band = int(w * 0.22)
                gm_left = self._detect_and_clean_gray_margin_strip(rgb, gray, 0, g_band, paper_rgb)
                if gm_left is not None:
                    red_margin_x = gm_left
                else:
                    gm_right = self._detect_and_clean_gray_margin_strip(rgb, gray, w - g_band, w, paper_rgb)
                    if gm_right is not None:
                        red_margin_x = gm_right

            # 3. Clean pale-blue / paper-relative HORIZONTAL ruled lines inside the margin outside any detected red margin line,
            # intersecting HSV blue / paper-relative rule mask with horizontal morphological opening so curved blue pen margin numbers
            # and handwriting are 100% preserved!
            blue_excess = b_f - r_f
            gray_f = gray.astype(np.float32)
            local_bg_gray = cv2.GaussianBlur(gray_f, (1, 31), 0)
            local_bg_blue = cv2.GaussianBlur(blue_excess, (1, 31), 0)
            rel_blue = blue_excess - local_bg_blue
            gray_dip = local_bg_gray - gray_f
            for side, mx, track_global, _ in detected_margins:
                chunk_h = 64
                for cy1 in range(0, h, chunk_h):
                    cy2 = min(h, cy1 + chunk_h)
                    if side == "left":
                        sx1 = 0
                        sx2 = int(round(float(np.min(track_global[cy1:cy2])))) - 2
                    else:
                        sx1 = int(round(float(np.max(track_global[cy1:cy2])))) + 2
                        sx2 = w
                    strip_w = sx2 - sx1
                    if strip_w <= 16:
                        continue
                    chunk_rgb = rgb[cy1:cy2, sx1:sx2]
                    chunk_gray = gray[cy1:cy2, sx1:sx2]
                    chunk_rb = rel_blue[cy1:cy2, sx1:sx2]
                    chunk_dip = gray_dip[cy1:cy2, sx1:sx2]
                    hsv_strip = cv2.cvtColor(chunk_rgb, cv2.COLOR_RGB2HSV)
                    hl, sl, vl = cv2.split(hsv_strip)
                    blue_hsv = (
                        (
                            (hl >= 85)
                            & (hl <= 138)
                            & (sl >= 14)
                            & (sl <= 185)
                            & (vl >= 115)
                            & (blue_excess[cy1:cy2, sx1:sx2] >= 6.0)
                            & (chunk_gray >= 110)
                        )
                        | (
                            (chunk_rb >= 3.0)
                            & (chunk_dip >= 2.5)
                            & (chunk_dip <= 48.0)
                            & (chunk_gray >= 105)
                        )
                        | (
                            (chunk_rb >= 1.2)
                            & (chunk_dip >= 4.0)
                            & (chunk_dip <= 32.0)
                            & (chunk_gray >= 120)
                        )
                    )
                    if not np.any(blue_hsv):
                        continue

                    blue_u8 = (blue_hsv.astype(np.uint8) * 255)
                    rule_k = max(14, min(strip_w - 2, max(22, int(w * 0.04))))
                    horiz_blue = np.zeros_like(blue_u8)
                    for ang in (-1.5, 0.0, 1.5):
                        hk = _oriented_line_kernel(rule_k, ang, vertical=False)
                        horiz_blue = cv2.bitwise_or(horiz_blue, cv2.morphologyEx(blue_u8, cv2.MORPH_OPEN, hk))
                    thick_k = max(4, int(round(h * 0.008)))
                    thick_blue = cv2.morphologyEx(horiz_blue, cv2.MORPH_OPEN, np.ones((thick_k, 1), np.uint8))
                    thin_blue_lines = cv2.subtract(horiz_blue, thick_blue)
                    erase_blue = (thin_blue_lines > 0) & blue_hsv & (chunk_dip <= 50.0)

                    if np.any(erase_blue):
                        non_blue = chunk_rgb[(~erase_blue) & (chunk_dip < 10.0)]
                        if len(non_blue) < 40:
                            non_blue = chunk_rgb[(~erase_blue) & (chunk_gray >= 115)]
                        local_fill = (
                            np.percentile(non_blue, 70, axis=0).astype(np.uint8)
                            if len(non_blue) >= 40
                            else paper_rgb
                        )
                        chunk_rgb[erase_blue] = local_fill

            # 4. Gently suppress long, thin, pale-blue & yellow-pad paper-relative horizontal ruled lines
            #    across the writing area while protecting dark/curved pen handwriting (gray_dip <= 50 & rule >= 10% width).
            if w >= 300 and h >= 300:
                hsv_full = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
                hf, sf, vf = cv2.split(hsv_full)
                pale_blue = (
                    (
                        (hf >= 85)
                        & (hf <= 138)
                        & (sf >= 12)
                        & (sf <= 145)
                        & (vf >= 140)
                        & (blue_excess >= 4.0)
                        & (gray >= 132)
                    )
                    | (
                        (rel_blue >= 3.0)
                        & (gray_dip >= 2.5)
                        & (gray_dip <= 48.0)
                        & (gray >= 105)
                    )
                    | (
                        (rel_blue >= 1.2)
                        & (gray_dip >= 4.0)
                        & (gray_dip <= 32.0)
                        & (gray >= 120)
                    )
                )
                if np.any(pale_blue):
                    pb_u8 = pale_blue.astype(np.uint8) * 255
                    rule_len = max(40, int(round(w * 0.10)))
                    horiz_pb = np.zeros_like(pb_u8)
                    for ang in (-2.5, -1.5, -0.75, 0.0, 0.75, 1.5, 2.5):
                        hk = _oriented_line_kernel(rule_len, ang, vertical=False)
                        horiz_pb = cv2.bitwise_or(horiz_pb, cv2.morphologyEx(pb_u8, cv2.MORPH_OPEN, hk))
                    thick_k = max(4, int(round(h * 0.006)))
                    thick_pb = cv2.morphologyEx(horiz_pb, cv2.MORPH_OPEN, np.ones((thick_k, 1), np.uint8))
                    thin_pb = cv2.subtract(horiz_pb, thick_pb)
                    erase_pb = (thin_pb > 0) & pale_blue & (gray_dip <= 50.0)
                    if np.any(erase_pb):
                        # Blend line pixels gently toward local paper tone in horizontal strips
                        band_h = 128
                        for by1 in range(0, h, band_h):
                            by2 = min(h, by1 + band_h)
                            sub_erase = erase_pb[by1:by2, :]
                            if not np.any(sub_erase):
                                continue
                            sub_rgb = rgb[by1:by2, :]
                            sub_gray = gray[by1:by2, :]
                            sub_dip = gray_dip[by1:by2, :]
                            clean_px = sub_rgb[(~sub_erase) & (sub_dip < 10.0)]
                            if len(clean_px) < 120:
                                clean_px = sub_rgb[(~sub_erase) & (sub_gray >= 145)]
                            fill = (
                                np.percentile(clean_px, 65, axis=0).astype(np.uint8)
                                if len(clean_px) >= 120
                                else paper_rgb
                            )
                            sub_rgb[sub_erase] = fill

            if holes_removed > 0 or red_margin_x is not None:
                try:
                    from core.logger import log
                    log.info(f"Looseleaf cleaner: erased {holes_removed} binder hole(s), red_margin_x={red_margin_x}")
                except Exception:
                    pass

            return Image.fromarray(rgb), red_margin_x
        except Exception:
            return img, None

    def clean_shadows_and_lines(self, img: Image.Image) -> Image.Image:
        """
        Normalizes uneven desk-lamp lighting/shadows and gently suppresses ONLY thin horizontal
        pale blue/cyan looseleaf ruled lines (via horizontal morphological opening), preserving
        100% of curved blue pen ink and pencil handwriting strokes.
        """
        try:
            rgb = np.array(img.convert("RGB"))
            h, w, _ = rgb.shape

            hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
            h_ch, s_ch, v_ch = cv2.split(hsv)
            blue_hsv_mask = (h_ch >= 88) & (h_ch <= 135) & (s_ch >= 22) & (s_ch <= 160) & (v_ch >= 140)
            cleaned = rgb.copy()
            if np.any(blue_hsv_mask) and w >= 40:
                blue_u8 = (blue_hsv_mask.astype(np.uint8) * 255)
                rule_k = max(25, int(round(w * 0.06)))
                horiz_blue = np.zeros_like(blue_u8)
                for ang in (-1.5, 0.0, 1.5):
                    hk = _oriented_line_kernel(rule_k, ang, vertical=False)
                    horiz_blue = cv2.bitwise_or(horiz_blue, cv2.morphologyEx(blue_u8, cv2.MORPH_OPEN, hk))
                thick_k = max(5, int(round(h * 0.01)))
                thick_blue = cv2.morphologyEx(horiz_blue, cv2.MORPH_OPEN, np.ones((thick_k, 1), np.uint8))
                thin_horiz_blue = cv2.subtract(horiz_blue, thick_blue)
                blue_line_mask = (thin_horiz_blue > 0) & blue_hsv_mask
                if np.any(blue_line_mask):
                    cleaned[blue_line_mask] = np.clip(
                        cleaned[blue_line_mask].astype(np.int32) + 55, 0, 255
                    ).astype(np.uint8)

            lab = cv2.cvtColor(cleaned, cv2.COLOR_RGB2LAB)
            l_ch, a_ch, b_ch = cv2.split(lab)
            dilated = cv2.dilate(l_ch, np.ones((7, 7), np.uint8))
            sigma = max(12.0, min(h, w) / 28.0)
            bg_img = cv2.GaussianBlur(dilated, (0, 0), sigma)
            norm_l = np.clip(
                (l_ch.astype(np.float32) / np.maximum(bg_img.astype(np.float32), 1.0)) * 228.0,
                0,
                255,
            ).astype(np.uint8)
            blended_l = cv2.addWeighted(norm_l, 0.60, l_ch, 0.40, 0)
            merged_lab = cv2.merge([blended_l, a_ch, b_ch])
            out_rgb = cv2.cvtColor(merged_lab, cv2.COLOR_LAB2RGB)
            return Image.fromarray(out_rgb)
        except Exception:
            return img

    def detect_and_split_two_page_spread(
        self, img: Image.Image, force: bool = False
    ) -> Optional[Tuple[Image.Image, Image.Image]]:
        """
        Detects an open two-page notebook photograph (left + right pages) by locating the
        dark vertical spine gutter in the middle 30% of the image.
        Returns (right_page, left_page) in Hebrew RTL reading order, or None if single page.
        """
        try:
            img_rgb = to_rgb_white_bg(ImageOps.exif_transpose(img))
            w, h = img_rgb.size
            if not force and w < h * 1.25:
                return None

            gray = cv2.cvtColor(np.array(img_rgb), cv2.COLOR_RGB2GRAY)
            x_start = int(w * 0.35)
            x_end = int(w * 0.65)
            y_start = int(h * 0.10)
            y_end = int(h * 0.90)
            roi = gray[y_start:y_end, x_start:x_end]

            col_means = np.mean(roi, axis=0)
            k = max(5, int(w * 0.01) | 1)
            smooth = np.convolve(col_means, np.ones(k) / k, mode="same")

            min_idx = int(np.argmin(smooth))
            valley_val = float(smooth[min_idx])
            median_val = float(np.median(smooth))

            if force or (median_val - valley_val >= 16.0):
                split_x = x_start + min_idx
                right_page = img_rgb.crop((split_x, 0, w, h))
                left_page = img_rgb.crop((0, 0, split_x, h))
                return (right_page, left_page)
        except Exception:
            pass
        return None

    def auto_orient_if_sideways(self, img: Image.Image) -> Tuple[Image.Image, bool]:
        """
        Detects if a notebook page was photographed sideways (landscape mode where ruled lines run vertically)
        and automatically rotates it 90 degrees clockwise so Hebrew handwriting lines run horizontally.
        Returns (oriented_img, was_rotated).
        """
        try:
            w, h = img.size
            if w > h * 1.15:
                # Never rotate landscape 2-page open spreads sideways if a central vertical spine gutter is present
                if w > h * 1.22 and self.detect_and_split_two_page_spread(img, force=False) is not None:
                    return img, False
                small = img.convert("L")
                small.thumbnail((400, 400), Image.Resampling.LANCZOS)
                arr_sm = np.array(small)
                sob_y = cv2.Sobel(arr_sm, cv2.CV_64F, 0, 1, ksize=3)
                sob_x = cv2.Sobel(arr_sm, cv2.CV_64F, 1, 0, ksize=3)
                y_str = float(np.mean(np.abs(sob_y)))
                x_str = float(np.mean(np.abs(sob_x)))
                if x_str > y_str * 1.08:
                    try:
                        from core.logger import log
                        log.info(
                            f"Auto-orient: Detected sideways notebook page ({w}x{h}, vert_energy={x_str:.1f} > horiz_energy={y_str:.1f}). Rotating 90° CW."
                        )
                    except Exception:
                        pass
                    return img.rotate(270, expand=True), True
        except Exception:
            pass
        return img, False

    def _score_printed_line_strict(
        self,
        text: str,
        conf: float,
        lex,
        allow_high_conf_proper_nouns: bool = False,
    ) -> Tuple[float, float, int]:
        """Strictly scores a line using real Hebrew/English dictionary words (rejecting vowel-only gibberish)
        and counts intra-token script/symbol mashing (e.g. 'אינ½l', 'הkק4-') typical of ONNX on handwriting.
        Returns (composite_score, strict_valid_ratio, mashed_token_count).
        """
        stripped = (text or "").strip()
        if not stripped:
            return 0.0, 0.0, 0
        from core.bilingual_ocr import (
            _COMMON_ENGLISH_ABBREVS,
            _ENGLISH_VOWELS,
            _is_contextual_gematria_numeral,
            _is_degenerate_repetition,
            _is_plausible_english_token,
        )

        if _is_degenerate_repetition(stripped):
            return 0.0, 0.0, 1

        tokens = [tok for tok in re.split(r"\s+", stripped) if tok]
        if not tokens:
            return 0.0, 0.0, 0

        mashed_count = 0
        scored_tokens = 0
        valid_credits = 0.0
        known_en_count = 0
        title_case_candidates = 0

        for idx, tok in enumerate(tokens):
            if re.search(r"[½¼¾§¤¦]", tok):
                mashed_count += 1
            # Allow legitimate Hebrew prefix + hyphen/maqaf before English citation (e.g. 'ב־B.K.', 'ב-24a')
            de_prefixed = re.sub(r"^[\"'׳״(\[{]*[\u05D0-\u05EA][\-־]", "", tok)
            has_heb_let = bool(re.search(r"[\u05D0-\u05EA]", de_prefixed))
            has_lat_let = bool(re.search(r"[A-Za-z]", de_prefixed))
            if has_heb_let and has_lat_let:
                mashed_count += 1
                scored_tokens += 1
                continue

            if re.search(r"[\u0590-\u05FF]", tok):
                scored_tokens += 1
                prev_t = tokens[idx - 1] if idx > 0 else None
                if lex.is_valid_word(tok) or _is_contextual_gematria_numeral(tok, prev_t):
                    valid_credits += 1.0
            elif has_lat_let:
                scored_tokens += 1
                clean_dots = tok.strip(",:;!?()[]{}\"'/-–—")
                is_known, is_plaus = _is_plausible_english_token(tok)
                is_dotted_init = bool(
                    "." in clean_dots and re.fullmatch(r"(?:[A-Za-z]\.){2,4}[A-Za-z]?", clean_dots)
                )
                if is_known or is_dotted_init or clean_dots.lower() in _COMMON_ENGLISH_ABBREVS:
                    valid_credits += 1.0
                    known_en_count += 1
                elif (
                    allow_high_conf_proper_nouns
                    and conf >= 0.92
                    and is_plaus
                    and bool(re.fullmatch(r"[A-Z][a-z]{2,18}", clean_dots.strip(".")))
                    and any(ch in _ENGLISH_VOWELS for ch in clean_dots)
                ):
                    title_case_candidates += 1

        if allow_high_conf_proper_nouns and title_case_candidates > 0 and known_en_count >= 1 and mashed_count == 0:
            valid_credits += 0.75 * float(min(title_case_candidates, 3))

        if scored_tokens == 0:
            return conf * 0.70, 0.5, mashed_count

        valid_ratio = min(1.0, valid_credits / float(scored_tokens))
        mashed_penalty = min(0.45, 0.20 * float(mashed_count))
        score = max(0.0, 0.55 * conf + 0.45 * valid_ratio - mashed_penalty)
        return score, valid_ratio, mashed_count

    def _score_printed_line(self, text: str, conf: float, lex) -> Tuple[float, float]:
        """Scores a printed/typed OCR hypothesis using model confidence + strict Hebrew/English lexicon validity."""
        score, valid_ratio, _ = self._score_printed_line_strict(
            text, conf, lex, allow_high_conf_proper_nouns=True
        )
        return score, valid_ratio

    def _probe_printed_sample(
        self,
        sample_crops: List[Image.Image],
        active_lang: str,
        cancel_event: Optional[Any] = None,
    ) -> Tuple[Optional[str], float]:
        """Runs a fast (~50ms) ONNX probe on 1-5 sample line crops to check if the page is printed or sefer print.
        Returns (detected_doc_mode_or_None, modern_mean_conf).
        """
        from core.printed_ocr import printed_model_exists, sefer_model_exists

        if not sample_crops:
            return None, 0.0

        lex = self._ensure_hebrew_lexicon()
        modern_mean_conf = 0.0
        modern_mashed = 0

        if printed_model_exists(self.model_dir):
            try:
                self.load_printed_model()
                p_texts, p_confs, _ = self._printed_recognizer.read(
                    sample_crops,
                    language_mode=active_lang,
                    return_confidence=True,
                    return_languages=True,
                    cancel_event=cancel_event,
                )
                non_empty = [(t, float(c)) for t, c in zip(p_texts, p_confs) if (t or "").strip()]
                if non_empty:
                    modern_mean_conf = float(np.mean([c for _, c in non_empty]))
                    alpha_evals: List[Tuple[float, float]] = []
                    mashed_total = 0
                    for t, c in non_empty:
                        _, v_rat, m_cnt = self._score_printed_line_strict(
                            t, c, lex, allow_high_conf_proper_nouns=True
                        )
                        mashed_total += m_cnt
                        if re.search(r"[\u05D0-\u05EAA-Za-z]", t):
                            alpha_evals.append((c, v_rat))
                    modern_mashed = mashed_total
                    has_any_hebrew = any(bool(re.search(r"[\u05D0-\u05EA]", t)) for t, _ in non_empty)
                    has_any_lower_latin = any(bool(re.search(r"[a-z]", t)) for t, _ in non_empty)
                    # Pure ALL-CAPS English pages (zero Hebrew, zero lowercase) are block-handwriting worksheets best read by TrOCR
                    is_all_caps_latin_only = (not has_any_hebrew) and (not has_any_lower_latin)
                    if alpha_evals and mashed_total == 0 and modern_mean_conf >= 0.90 and not is_all_caps_latin_only:
                        mean_valid = float(np.mean([v for _, v in alpha_evals]))
                        passing = sum(1 for c, v in alpha_evals if c >= 0.88 and v >= 0.62)
                        min_req = max(1, int(np.ceil(len(alpha_evals) * 0.60)))
                        if len(alpha_evals) == 1:
                            if modern_mean_conf >= 0.93 and mean_valid >= 0.75:
                                return "printed", modern_mean_conf
                        elif passing >= min_req and mean_valid >= 0.68:
                            return "printed", modern_mean_conf
            except Exception:
                pass

        # If modern print didn't match and language allows Hebrew, check Rashi / classic Sefer / dense Niqqud ONNX
        # only when modern ONNX saw relatively clean book-like strokes (avoiding unnecessary Sefer load on cursive photos).
        if (
            active_lang != "en"
            and sefer_model_exists(self.model_dir)
            and ((modern_mean_conf >= 0.70 and modern_mashed <= 1) or not printed_model_exists(self.model_dir))
        ):
            try:
                self.load_sefer_model()
                s_texts, s_confs, _ = self._sefer_recognizer.read(
                    sample_crops,
                    language_mode=active_lang,
                    return_confidence=True,
                    return_languages=True,
                    cancel_event=cancel_event,
                )
                non_empty_s = [(t, float(c)) for t, c in zip(s_texts, s_confs) if (t or "").strip()]
                if non_empty_s:
                    sefer_mean_conf = float(np.mean([c for _, c in non_empty_s]))
                    alpha_s: List[Tuple[float, float]] = []
                    mashed_s = 0
                    for t, c in non_empty_s:
                        _, v_rat, m_cnt = self._score_printed_line_strict(
                            t, c, lex, allow_high_conf_proper_nouns=False
                        )
                        mashed_s += m_cnt
                        if re.search(r"[\u05D0-\u05EA]", t):
                            alpha_s.append((c, v_rat))
                    if alpha_s and mashed_s == 0 and sefer_mean_conf >= 0.84:
                        mean_valid_s = float(np.mean([v for _, v in alpha_s]))
                        passing_s = sum(1 for c, v in alpha_s if c >= 0.81 and v >= 0.60)
                        min_req_s = max(1, int(np.ceil(len(alpha_s) * 0.60)))
                        if len(alpha_s) == 1:
                            if sefer_mean_conf >= 0.89 and mean_valid_s >= 0.75:
                                return "sefer", modern_mean_conf
                        elif passing_s >= min_req_s and mean_valid_s >= 0.64:
                            return "sefer", modern_mean_conf
            except Exception:
                pass

        return None, modern_mean_conf

    def _detect_printed_doc_mode_upfront(
        self,
        img: Image.Image,
        seg: Tuple[Any, Any, float],
        active_lang: str,
        check_180: bool = False,
        cancel_event: Optional[Any] = None,
    ) -> Tuple[Optional[str], bool, Tuple[Any, Any, float], Image.Image]:
        """Fast upfront printed/sefer auto-detection on pre-segmented lines when preset='auto'.
        Avoids loading/running slow handwriting ViT/TrOCR models on clearly printed documents!
        Returns (detected_doc_mode_or_None, was_flipped_180, active_seg, active_img).
        """
        crops = seg[0] if seg else []
        boxes = seg[1] if (seg and len(seg) > 1) else []
        if not crops:
            return None, False, seg, img

        iw = max(1, img.size[0])
        if len(boxes) == len(crops):
            wide_pool = [i for i, b in enumerate(boxes) if b.w >= iw * 0.18 and b.h >= 12]
            pool = wide_pool if len(wide_pool) >= min(2, len(crops)) else list(range(len(crops)))
        else:
            pool = list(range(len(crops)))

        max_sample = min(4, len(pool))
        if len(pool) <= max_sample:
            chosen = pool
        else:
            chosen = [pool[int(round(k * (len(pool) - 1) / float(max_sample - 1)))] for k in range(max_sample)]
        sample_crops = [crops[i] for i in chosen]

        detected, modern_conf = self._probe_printed_sample(
            sample_crops, active_lang=active_lang, cancel_event=cancel_event
        )
        if detected is not None:
            return detected, False, seg, img

        # If check_180 is enabled and upright had book-like stroke confidence, check if it's an upside-down printed page
        if check_180 and modern_conf >= 0.62 and not self._is_cancelled(cancel_event):
            flipped_sample = [c.rotate(180) for c in sample_crops[:3]]
            det_180, _ = self._probe_printed_sample(
                flipped_sample, active_lang=active_lang, cancel_event=cancel_event
            )
            if det_180 is not None:
                from core.hebocr.page.segment import segment_page

                rot_img = img.rotate(180)
                rot_seg = segment_page(rot_img, rtl=(active_lang != "en"))
                return det_180, True, rot_seg, rot_img

        return None, False, seg, img

    def _score_orientation_crops(self, sample: List[Image.Image], mode: str, doc_mode: Optional[str] = None) -> float:
        """Scores a small sample of line crops for uprightness across 'he', 'en', or 'he+en' (handwritten or printed)."""
        if not sample:
            return 0.0
        if doc_mode == "printed" and self.is_printed_ready():
            lex = self._ensure_hebrew_lexicon()
            texts, confs, _ = self._printed_recognizer.read(
                sample, language_mode=mode, return_confidence=True, return_languages=True
            )
            scores = [self._score_printed_line(t, c, lex)[0] for t, c in zip(texts, confs)]
            return float(np.mean(scores)) if scores else 0.0
        if doc_mode == "sefer" and self.is_sefer_ready():
            lex = self._ensure_hebrew_lexicon()
            texts, confs, _ = self._sefer_recognizer.read(
                sample, language_mode=mode, return_confidence=True, return_languages=True
            )
            scores = [self._score_printed_line(t, c, lex)[0] for t, c in zip(texts, confs)]
            return float(np.mean(scores)) if scores else 0.0
        if mode == "en":
            if not self.is_english_ready():
                return 0.0
            from core.bilingual_ocr import score_english_hypothesis

            texts, confs = self._english_recognizer.read(sample, return_confidence=True, max_new_tokens=32)
            scores = [score_english_hypothesis(t, c)[0] for t, c in zip(texts, confs)]
            return float(np.mean(scores)) if scores else 0.0

        if mode == "he+en":
            from core.bilingual_ocr import english_model_exists, score_english_hypothesis, score_hebrew_hypothesis

            lex = self._ensure_hebrew_lexicon()
            heb_scores = [0.0] * len(sample)
            heb_valids = [0.0] * len(sample)
            if self.is_ready():
                htexts, hconfs = self._recognizer.read(sample, return_confidence=True, emitting_only=True)
                pairs = [score_hebrew_hypothesis(t, c, lex, allow_cursive_raw=True) for t, c in zip(htexts, hconfs)]
                heb_scores = [p[0] for p in pairs]
                heb_valids = [p[1] for p in pairs]
            heb_mean = float(np.mean(heb_scores)) if heb_scores else 0.0
            heb_valid_mean = float(np.mean(heb_valids)) if heb_valids else 0.0
            # Fast path: confident upright Hebrew page — never load or double-run TrOCR!
            if heb_mean >= 0.54 and heb_valid_mean >= 0.35:
                return max(heb_mean, 0.64)

            en_scores = [0.0] * len(sample)
            if not self.is_english_ready() and english_model_exists(self.model_dir):
                try:
                    self.load_english_model()
                except Exception:
                    pass
            if self.is_english_ready():
                etexts, econfs = self._english_recognizer.read(sample, return_confidence=True, max_new_tokens=32)
                en_scores = [score_english_hypothesis(t, c)[0] for t, c in zip(etexts, econfs)]
            combined = [max(hs, es) for hs, es in zip(heb_scores, en_scores)]
            return float(np.mean(combined)) if combined else 0.0

        # Default: 'he'
        if not self.is_ready():
            return 0.0
        _, confs = self._recognizer.read(sample, return_confidence=True)
        return float(np.mean(confs)) if confs else 0.0

    def verify_upright_orientation_with_seg(
        self,
        img: Image.Image,
        language_mode: Optional[str] = None,
        doc_mode: Optional[str] = None,
        pre_segmented: Optional[Tuple[Any, Any, float]] = None,
    ) -> Tuple[Image.Image, bool, Optional[Tuple[Any, Any, float]]]:
        """
        Checks if a page is upside-down (180°) across 'he', 'en', or 'he+en' (handwritten or printed), AND returns the
        initial `segment_page()` tuple when upright so `recognize_page()` never runs segmentation twice!
        Returns (img, was_flipped_180, cached_seg_or_None).
        """
        try:
            from core.bilingual_ocr import normalize_language_mode
            from core.hebocr.page.segment import segment_page

            mode = normalize_language_mode(language_mode or self.language_mode)
            if doc_mode == "printed":
                if not self.is_printed_ready():
                    return img, False, pre_segmented
            elif doc_mode == "sefer":
                if not self.is_sefer_ready():
                    return img, False, pre_segmented
            elif mode == "he" and not self.is_ready():
                return img, False, pre_segmented
            elif mode == "en" and not self.is_english_ready():
                return img, False, pre_segmented
            elif mode == "he+en" and not (self.is_ready() or self.is_english_ready()):
                return img, False, pre_segmented

            seg = pre_segmented if pre_segmented is not None else segment_page(img, rtl=(mode != "en"))
            crops = seg[0]
            if not crops:
                return img, False, seg

            # Sample up to 4 widest non-junk lines from the central region so narrow fragments never trigger bogus 180° flips
            iw = max(1, img.size[0])
            boxes = seg[1] if len(seg) > 1 else []
            scored_indices = list(range(len(crops)))
            if len(boxes) == len(crops):
                mid_y = img.size[1] * 0.5
                wide_indices = [
                    i for i, b in enumerate(boxes)
                    if b.w >= iw * 0.20 and b.h >= 12
                ]
                pool = wide_indices if wide_indices else scored_indices
                pool.sort(key=lambda i: (abs((boxes[i].y + boxes[i].h * 0.5) - mid_y), -boxes[i].w))
                sample = [crops[i] for i in pool[:4]]
            else:
                mid = len(crops) // 2
                sample = crops[max(0, mid - 2) : min(len(crops), mid + 2)]
            if not sample:
                return img, False, seg

            avg_up = self._score_orientation_crops(sample, mode, doc_mode=doc_mode)
            if avg_up >= 0.62:
                return img, False, seg

            sample_flipped = [c.rotate(180) for c in sample]
            avg_flip = self._score_orientation_crops(sample_flipped, mode, doc_mode=doc_mode)

            # Require a meaningful minimum confidence bar before flipping so noisy low-confidence crops never invert upright pages
            if avg_flip >= 0.45 and avg_flip > avg_up + 0.12:
                try:
                    from core.logger import log
                    log.info(
                        f"Auto-orient 180° fix ({mode}): Upright score={avg_up:.2f}, Flipped 180° score={avg_flip:.2f}. Flipping page upright."
                    )
                except Exception:
                    pass
                return img.rotate(180), True, None
            return img, False, seg
        except Exception:
            pass
        return img, False, None

    def verify_upright_orientation(
        self,
        img: Image.Image,
        language_mode: Optional[str] = None,
    ) -> Tuple[Image.Image, bool]:
        """Backward-compatible wrapper returning (img, was_flipped_180)."""
        out_img, flipped, _ = self.verify_upright_orientation_with_seg(img, language_mode=language_mode)
        return out_img, flipped

    def preprocess_image_with_meta(
        self,
        img: Image.Image,
        enhance_contrast: Optional[bool] = None,
        auto_crop_desk: Optional[bool] = None,
        auto_orient: bool = True,
        clean_shadows_lines: Optional[bool] = None,
        clean_looseleaf: Optional[bool] = None,
        clean_bleedthrough: Optional[bool] = None,
    ) -> Tuple[Image.Image, dict]:
        """
        Cleans and standardizes image for optimal handwriting recognition.
        By default (`enhance_contrast=None`), destructive unconditional Contrast/Sharpness boosting
        is disabled — a gentle contrast lift is only applied if image dynamic range (p95 - p5) < 65
        (e.g. faint pencil notes).
        Returns (preprocessed_img, meta_dict) containing inverse coordinate mapping & red_margin_x.
        """
        if img.mode != "RGB":
            img = to_rgb_white_bg(img)

        img = ImageOps.exif_transpose(img)
        orig_w, orig_h = img.size

        was_auto_oriented_90 = False
        if auto_orient:
            img, was_auto_oriented_90 = self.auto_orient_if_sideways(img)
            orig_w, orig_h = img.size

        coord_info = {"mode": "identity", "inset_x": 0, "inset_y": 0}
        use_crop = self.auto_crop_desk if auto_crop_desk is None else bool(auto_crop_desk)
        if use_crop:
            img, coord_info = self.crop_document_if_desk_with_map(img)

        # Cap working resolution to MAX_OCR_WORK_SIDE (2400px) so 12MP+ phone photos run 2.5-3x faster
        # through OpenCV morphology & segmentation while _map_box_to_original restores exact original coords.
        if max(img.size) > self.MAX_OCR_WORK_SIDE:
            pre_w, pre_h = img.size
            work_scale = float(self.MAX_OCR_WORK_SIDE) / float(max(pre_w, pre_h))
            new_w = max(64, int(round(pre_w * work_scale)))
            new_h = max(64, int(round(pre_h * work_scale)))
            img = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
            coord_info = dict(coord_info)
            coord_info["work_scale"] = work_scale

        use_looseleaf = self.clean_looseleaf if clean_looseleaf is None else bool(clean_looseleaf)
        red_margin_x = None
        if use_looseleaf:
            img, red_margin_x = self.clean_looseleaf_artifacts(img)

        use_clean = self.clean_shadows_lines if clean_shadows_lines is None else bool(clean_shadows_lines)
        if use_clean:
            img = self.clean_shadows_and_lines(img)

        use_bleed = self.clean_bleedthrough if clean_bleedthrough is None else bool(clean_bleedthrough)
        if use_bleed:
            img = self.suppress_bleedthrough(img)

        # Gentle contrast lift ONLY when explicitly requested OR dynamic range is very low (faint pencil)
        if enhance_contrast is True:
            img = ImageEnhance.Contrast(img).enhance(1.22)
        elif enhance_contrast is None:
            try:
                gray_check = np.asarray(img.convert("L"), dtype=np.float32)
                if gray_check.size > 0:
                    p_ink, p5, p95 = np.percentile(gray_check, [0.2, 5, 95])
                    # Require BOTH p95-p5 < 65 AND p95-p0.2 < 85 so sparse high-contrast pages (<1% dark ink)
                    # are never mistaken for faint low-contrast pencil scans.
                    if float(p95 - p5) < 65.0 and float(p95 - p_ink) < 85.0:
                        img = ImageEnhance.Contrast(img).enhance(1.22)
            except Exception:
                pass

        meta = {
            "coord_info": coord_info,
            "orig_size": (orig_w, orig_h),
            "proc_size": img.size,
            "red_margin_x": red_margin_x,
            "was_auto_oriented_90": was_auto_oriented_90,
        }
        return img, meta

    def preprocess_image(
        self,
        img: Image.Image,
        enhance_contrast: Optional[bool] = None,
        auto_crop_desk: Optional[bool] = None,
        auto_orient: bool = True,
        clean_shadows_lines: Optional[bool] = None,
        clean_looseleaf: Optional[bool] = None,
    ) -> Image.Image:
        """Backward-compatible wrapper returning preprocessed image."""
        out, _ = self.preprocess_image_with_meta(
            img,
            enhance_contrast=enhance_contrast,
            auto_crop_desk=auto_crop_desk,
            auto_orient=auto_orient,
            clean_shadows_lines=clean_shadows_lines,
            clean_looseleaf=clean_looseleaf,
        )
        return out

    def recognize_region(
        self,
        image_or_path: Any,
        box: Tuple[int, int, int, int],
        learning_engine=None,
        language_mode: Optional[str] = None,
        clean_looseleaf: Optional[bool] = None,
        clean_shadows_lines: Optional[bool] = None,
        high_accuracy: Optional[bool] = None,
        handwriting_preset: Optional[str] = None,
        doc_mode: Optional[str] = None,
        cancel_event: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """
        Recognizes handwriting or typed/printed text strictly inside a user-drawn selection box (x, y, w, h).
        Ideal for margin notes (hagahos) or re-scanning a single paragraph.
        """
        if isinstance(image_or_path, (str, Path)):
            from core.image_loader import open_image_safe

            with open_image_safe(str(image_or_path)) as im:
                img = ImageOps.exif_transpose(im).copy()
        else:
            img = image_or_path

        x, y, w, h = [int(v) for v in box]
        iw, ih = img.size
        x1 = max(0, min(x, iw - 1))
        y1 = max(0, min(y, ih - 1))
        x2 = max(x1 + 5, min(x + w, iw))
        y2 = max(y1 + 5, min(y + h, ih))
        crop = img.crop((x1, y1, x2, y2))

        res = self.recognize_page(
            crop,
            learning_engine=learning_engine,
            auto_crop_desk=False,
            auto_orient=False,
            verify_180=False,
            language_mode=language_mode,
            clean_looseleaf=clean_looseleaf,
            clean_shadows_lines=clean_shadows_lines,
            high_accuracy=high_accuracy,
            handwriting_preset=handwriting_preset,
            doc_mode=doc_mode,
            cancel_event=cancel_event,
            filter_margin_noise=False,
        )
        # Fallback for tight user-drawn single-word / margin-note crops that segment_page() skipped
        if not res.get("lines") and not res.get("cancelled"):
            try:
                from core.bilingual_ocr import normalize_language_mode, recognize_lines_bilingual

                preset_key = str(handwriting_preset or self.handwriting_preset or "auto").strip().lower()
                preset_cfg = HANDWRITING_PRESETS.get(preset_key, HANDWRITING_PRESETS["auto"])
                eff_doc_mode = doc_mode or preset_cfg.get("doc_mode")
                eff_lang_input = language_mode if language_mode is not None else (preset_cfg.get("language_mode") or self.language_mode)
                active_lang = normalize_language_mode(eff_lang_input)
                eff_high_acc = self.high_accuracy_mode if high_accuracy is None else bool(high_accuracy)

                proc_crop, _ = self.preprocess_image_with_meta(
                    crop,
                    auto_crop_desk=False,
                    auto_orient=False,
                    clean_shadows_lines=clean_shadows_lines,
                    clean_looseleaf=clean_looseleaf,
                )

                if eff_doc_mode in ("printed", "sefer"):
                    if eff_doc_mode == "sefer":
                        self.load_sefer_model()
                        active_rec = self._sefer_recognizer
                    else:
                        self.load_printed_model()
                        active_rec = self._printed_recognizer
                    texts, confs, langs = active_rec.read(
                        [proc_crop],
                        language_mode=active_lang,
                        return_confidence=True,
                        return_languages=True,
                        cancel_event=cancel_event,
                    )
                else:
                    if active_lang in ("he", "he+en"):
                        self.load_model()
                    if active_lang == "en":
                        self.load_english_model()
                    elif active_lang == "he+en":
                        self._ensure_english_recognizer_stub()

                    hebrew_read_kwargs: Dict[str, Any] = {"beam_width": 0, "word_lm": None, "word_weight": 0.0}
                    if eff_high_acc and active_lang in ("he", "he+en"):
                        word_lm = self._sync_word_lm_with_learning(learning_engine)
                        hebrew_read_kwargs = {
                            "beam_width": self.HIGH_ACC_BEAM_WIDTH,
                            "word_lm": word_lm,
                            "word_weight": self.HIGH_ACC_WORD_WEIGHT if word_lm is not None else 0.0,
                        }
                    texts, confs, langs = recognize_lines_bilingual(
                        crops=[proc_crop],
                        hebrew_recognizer=self._recognizer,
                        english_recognizer=self._english_recognizer,
                        lexicon=self._ensure_hebrew_lexicon(),
                        language_mode=active_lang,
                        hebrew_read_kwargs=hebrew_read_kwargs,
                        english_read_kwargs={"num_beams": 3 if eff_high_acc else 1},
                        cancel_event=cancel_event,
                    )
                raw_txt = (texts[0] or "").strip() if texts else ""
                conf = float(confs[0]) if confs else 0.0
                lang = langs[0] if langs else active_lang
                if raw_txt:
                    clean_txt = raw_txt
                    applied: List[Any] = []
                    allow_cursive_reg = eff_doc_mode not in ("printed", "sefer")
                    if learning_engine:
                        try:
                            clean_txt, applied = learning_engine.apply_corrections(
                                raw_txt,
                                line_lang=lang,
                                allow_cursive_swaps=allow_cursive_reg,
                            )
                        except TypeError:
                            try:
                                clean_txt, applied = learning_engine.apply_corrections(raw_txt, line_lang=lang)
                            except TypeError:
                                if lang != "en":
                                    clean_txt, applied = learning_engine.apply_corrections(raw_txt)
                    cw, ch = crop.size
                    res["lines"] = [
                        {
                            "index": 0,
                            "text": clean_txt,
                            "raw_text": raw_txt,
                            "confidence": conf,
                            "box": {"x": 0, "y": 0, "w": cw, "h": ch},
                            "skew": 0.0,
                            "language": lang,
                            "applied": applied,
                        }
                    ]
                    res["full_text"] = clean_txt
                    res["corrections_applied"] = len(applied)
            except Exception:
                pass
        return res

    @staticmethod
    def _is_cancelled(cancel_event: Optional[Any]) -> bool:
        return bool(
            cancel_event is not None
            and callable(getattr(cancel_event, "is_set", None))
            and cancel_event.is_set()
        )

    @staticmethod
    def _normalize_bilingual_ltr_rows(
        line_records: List[Dict[str, Any]],
        crops_by_idx: Dict[int, Image.Image],
        page_img: Optional[Image.Image] = None,
    ) -> Tuple[List[Dict[str, Any]], Dict[int, Image.Image]]:
        """On LTR-dominant mixed pages, sorts same-row fragments left-to-right and stitches
        left-margin list markers (e.g. '5)') onto their adjacent body line."""
        if len(line_records) < 2:
            return line_records, crops_by_idx

        ltr_lines = 0
        rtl_lines = 0
        for rec in line_records:
            txt = str(rec.get("text", "") or "").strip()
            if not txt:
                continue
            lat_n = len(re.findall(r"[A-Za-z]", txt))
            heb_n = len(re.findall(r"[\u0590-\u05FF]", txt))
            if lat_n == 0 and heb_n == 0:
                continue
            if lat_n > heb_n:
                ltr_lines += 1
            elif heb_n > lat_n:
                rtl_lines += 1
            elif re.match(r"^(?:\d+[)\].:]|[A-Za-z])", txt):
                ltr_lines += 1
            else:
                rtl_lines += 1

        if ltr_lines <= rtl_lines:
            try:
                from core.docx_exporter import detect_dominant_direction
                joined = "\n".join(str(r.get("text", "") or "") for r in line_records if str(r.get("text", "") or "").strip())
                if detect_dominant_direction(joined, default_rtl=True):
                    return line_records, crops_by_idx
            except Exception:
                return line_records, crops_by_idx

        # Group records that share the same horizontal row using box vertical centers
        items: List[Tuple[int, Dict[str, Any], Optional[Image.Image]]] = [
            (i, rec, crops_by_idx.get(i)) for i, rec in enumerate(line_records)
        ]
        items_sorted_y = sorted(
            items,
            key=lambda it: (
                float((it[1].get("box") or {}).get("y", 0))
                + 0.5 * float((it[1].get("box") or {}).get("h", 0))
            ),
        )

        rows: List[List[Tuple[int, Dict[str, Any], Optional[Image.Image]]]] = []
        for it in items_sorted_y:
            b = it[1].get("box")
            if not isinstance(b, dict):
                rows.append([it])
                continue
            cy = float(b.get("y", 0)) + 0.5 * float(b.get("h", 0))
            bh = max(1.0, float(b.get("h", 1)))
            if rows:
                prev_b = rows[-1][-1][1].get("box")
                if isinstance(prev_b, dict):
                    row_cy = float(
                        np.mean(
                            [
                                float(x[1]["box"].get("y", 0)) + 0.5 * float(x[1]["box"].get("h", 0))
                                for x in rows[-1]
                                if isinstance(x[1].get("box"), dict)
                            ]
                        )
                    )
                    ref_h = max(
                        bh,
                        max(
                            (float(x[1]["box"].get("h", 1)) for x in rows[-1] if isinstance(x[1].get("box"), dict)),
                            default=1.0,
                        ),
                    )
                    if abs(cy - row_cy) <= ref_h * 0.55:
                        rows[-1].append(it)
                        continue
            rows.append([it])

        out_records: List[Dict[str, Any]] = []
        out_crops: Dict[int, Image.Image] = {}
        for row in rows:
            if len(row) == 1:
                _, rec, cr = row[0]
                new_idx = len(out_records)
                out_records.append(rec)
                if cr is not None:
                    out_crops[new_idx] = cr
                continue

            row_ltr = sorted(row, key=lambda it: float((it[1].get("box") or {}).get("x", 0)))
            stitched: List[Tuple[Dict[str, Any], Optional[Image.Image]]] = []
            for _, rec, cr in row_ltr:
                txt = str(rec.get("text", "") or "").strip()
                if stitched and not str(stitched[-1][0].get("text", "") or "").strip():
                    stitched.append((rec, cr))
                    continue
                if stitched:
                    prev_rec, prev_cr = stitched[-1]
                    prev_txt = str(prev_rec.get("text", "") or "").strip()
                    if _LIST_MARKER_RE.match(prev_txt) and txt:
                        merged_rec = dict(rec)
                        merged_rec["text"] = f"{prev_txt} {txt}"
                        pb = prev_rec.get("box") or {}
                        cb = rec.get("box") or {}
                        if isinstance(pb, dict) and isinstance(cb, dict):
                            x1 = min(int(pb.get("x", 0)), int(cb.get("x", 0)))
                            y1 = min(int(pb.get("y", 0)), int(cb.get("y", 0)))
                            x2 = max(
                                int(pb.get("x", 0)) + int(pb.get("w", 0)),
                                int(cb.get("x", 0)) + int(cb.get("w", 0)),
                            )
                            y2 = max(
                                int(pb.get("y", 0)) + int(pb.get("h", 0)),
                                int(cb.get("y", 0)) + int(cb.get("h", 0)),
                            )
                            merged_rec["box"] = {"x": x1, "y": y1, "w": max(1, x2 - x1), "h": max(1, y2 - y1)}
                            if page_img is not None and x2 > x1 and y2 > y1:
                                px1 = max(0, x1)
                                py1 = max(0, y1)
                                px2 = min(page_img.width, x2)
                                py2 = min(page_img.height, y2)
                                if px2 > px1 and py2 > py1:
                                    prev_cr = page_img.crop((px1, py1, px2, py2))
                                else:
                                    prev_cr = cr
                            else:
                                prev_cr = cr
                        else:
                            prev_cr = cr
                        merged_rec["confidence"] = float(rec.get("confidence", prev_rec.get("confidence", 0.0)))
                        stitched[-1] = (merged_rec, prev_cr)
                        continue
                stitched.append((rec, cr))

            for rec, cr in stitched:
                new_idx = len(out_records)
                out_records.append(rec)
                if cr is not None:
                    out_crops[new_idx] = cr

        return out_records, out_crops

    def _maybe_upgrade_lines_with_printed(
        self,
        crops_by_idx: Dict[int, Image.Image],
        line_records: List[Dict[str, Any]],
        active_lang: str,
        cancel_event: Optional[Any] = None,
    ) -> int:
        """Auto-detects typed/printed Hebrew or English lines when preset='auto'.

        Mishkefet-v1 was trained on cursive handwriting and emits gibberish with near-0%
        lexicon validity (at high raw confidence!) on typed Hebrew fonts. When a notable
        share of lines have low lexicon validity, probes the fast local ONNX printed reader
        and replaces individual lines ONLY when printed confidence >= 0.90 and lexicon
        validity improves dramatically — leaving real handwriting untouched.
        """
        from core.printed_ocr import PRINTED_MIN_CONFIDENCE, printed_model_exists

        if not line_records or not crops_by_idx or not printed_model_exists(self.model_dir):
            return 0

        lex = self._ensure_hebrew_lexicon()
        non_empty_indices: List[int] = []
        suspect_indices: List[int] = []
        orig_scores: Dict[int, float] = {}

        for idx, rec in enumerate(line_records):
            if not isinstance(rec, dict) or idx not in crops_by_idx:
                continue
            txt = str(rec.get("text", "")).strip()
            if not txt:
                continue
            conf = float(rec.get("confidence", 0.0))
            non_empty_indices.append(idx)
            s_val, v_ratio, mashed_n = self._score_printed_line_strict(
                txt, conf, lex, allow_high_conf_proper_nouns=False
            )
            orig_scores[idx] = s_val
            if v_ratio < 0.55 or mashed_n > 0:
                suspect_indices.append(idx)

        if not suspect_indices or not non_empty_indices:
            return 0
        # Require either small snippet (<= 2 lines) OR >= 30% suspect lines to avoid loading ONNX on clean handwriting
        if len(non_empty_indices) > 2 and (len(suspect_indices) / float(len(non_empty_indices))) < 0.30:
            return 0

        try:
            self.load_printed_model()
        except Exception:
            return 0

        upgraded = 0
        probe_crops = [crops_by_idx[i] for i in suspect_indices]
        p_texts, p_confs, p_langs = self._printed_recognizer.read(
            probe_crops,
            language_mode=active_lang,
            return_confidence=True,
            return_languages=True,
            cancel_event=cancel_event,
        )
        for idx, pt, pc, pl in zip(suspect_indices, p_texts, p_confs, p_langs):
            if not pt or pc < PRINTED_MIN_CONFIDENCE:
                continue
            p_score, p_valid, p_mashed = self._score_printed_line_strict(
                pt, pc, lex, allow_high_conf_proper_nouns=True
            )
            min_valid = 0.68 if pl == "en" else 0.62
            if p_mashed == 0 and p_valid >= min_valid and p_score >= (orig_scores.get(idx, 0.0) + 0.12):
                line_records[idx]["text"] = pt
                line_records[idx]["confidence"] = float(pc)
                line_records[idx]["language"] = pl
                line_records[idx]["engine"] = "printed"
                upgraded += 1

        # If a majority of lines on the page were confirmed as printed/typed, also check the remaining
        # lines so a gibberish handwriting line that accidentally hit ~55% dictionary words gets rescued too.
        if upgraded > 0 and (upgraded / float(len(non_empty_indices))) >= 0.45:
            remaining_indices = [
                i for i in non_empty_indices
                if i not in suspect_indices and line_records[i].get("engine") != "printed"
            ]
            if remaining_indices:
                r_crops = [crops_by_idx[i] for i in remaining_indices]
                r_texts, r_confs, r_langs = self._printed_recognizer.read(
                    r_crops,
                    language_mode=active_lang,
                    return_confidence=True,
                    return_languages=True,
                    cancel_event=cancel_event,
                )
                for idx, pt, pc, pl in zip(remaining_indices, r_texts, r_confs, r_langs):
                    if not pt or pc < PRINTED_MIN_CONFIDENCE:
                        continue
                    p_score, p_valid, p_mashed = self._score_printed_line_strict(
                        pt, pc, lex, allow_high_conf_proper_nouns=True
                    )
                    min_valid = 0.68 if pl == "en" else 0.62
                    if p_mashed == 0 and p_valid >= min_valid and p_score >= (orig_scores.get(idx, 0.0) + 0.04):
                        line_records[idx]["text"] = pt
                        line_records[idx]["confidence"] = float(pc)
                        line_records[idx]["language"] = pl
                        line_records[idx]["engine"] = "printed"
                        upgraded += 1
        return upgraded

    def recognize_page(
        self,
        image_or_path: Any,
        learning_engine=None,
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
        auto_crop_desk: Optional[bool] = None,
        auto_orient: bool = True,
        verify_180: Optional[bool] = None,
        language_mode: Optional[str] = None,
        clean_looseleaf: Optional[bool] = None,
        clean_shadows_lines: Optional[bool] = None,
        clean_bleedthrough: Optional[bool] = None,
        high_accuracy: Optional[bool] = None,
        handwriting_preset: Optional[str] = None,
        doc_mode: Optional[str] = None,
        use_local_vlm: Optional[bool] = None,
        cancel_event: Optional[Any] = None,
        filter_margin_noise: bool = True,
    ) -> Dict[str, Any]:
        """
        Runs full-page segmentation and OCR recognition on an image,
        filtering looseleaf margin noise and mapping line bounding boxes
        back into exact displayed-image coordinates.
        Supports handwritten notes, typed/printed Hebrew & English notes (`typed_print`,
        `typed_he`, `typed_en`, or `doc_mode="printed"`), and automatic printed fallback
        when preset is `"auto"`.
        """
        from core.bilingual_ocr import normalize_language_mode

        preset_key = str(handwriting_preset or self.handwriting_preset or "auto").strip().lower()
        preset_cfg = HANDWRITING_PRESETS.get(preset_key, HANDWRITING_PRESETS["auto"])

        eff_doc_mode = str(doc_mode).strip().lower() if doc_mode is not None else preset_cfg.get("doc_mode")
        if eff_doc_mode not in ("printed", "sefer", "handwriting"):
            eff_doc_mode = None

        eff_lang_input = language_mode if language_mode is not None else (preset_cfg.get("language_mode") or self.language_mode)
        active_lang = normalize_language_mode(eff_lang_input)
        eff_high_acc = (
            bool(high_accuracy)
            if high_accuracy is not None
            else (bool(preset_cfg["high_accuracy"]) if preset_cfg.get("high_accuracy") is not None else self.high_accuracy_mode)
        )
        eff_bleed = (
            bool(clean_bleedthrough)
            if clean_bleedthrough is not None
            else (bool(preset_cfg["clean_bleedthrough"]) if preset_cfg.get("clean_bleedthrough") is not None else self.clean_bleedthrough)
        )
        eff_enhance = True if preset_cfg.get("enhance_contrast") is True else None
        env_vlm = os.environ.get("OHR_HAKSAV_LOCAL_VLM_ENABLED", "").strip().lower() in ("1", "true", "yes")
        eff_vlm = (self.use_local_vlm or env_vlm) if use_local_vlm is None else bool(use_local_vlm)

        def _cancelled_result(img_size: Tuple[int, int] = (0, 0)) -> Dict[str, Any]:
            return {
                "lines": [],
                "full_text": "",
                "corrections_applied": 0,
                "image_size": img_size,
                "language_mode": active_lang,
                "cancelled": True,
            }

        if self._is_cancelled(cancel_event):
            return _cancelled_result()

        if isinstance(image_or_path, (str, Path)):
            from core.image_loader import open_image_safe

            with open_image_safe(str(image_or_path)) as im:
                img = im.copy()
        else:
            img = image_or_path

        eff_crop = self.auto_crop_desk if auto_crop_desk is None else bool(auto_crop_desk)
        img, meta = self.preprocess_image_with_meta(
            img,
            enhance_contrast=eff_enhance,
            auto_crop_desk=eff_crop,
            auto_orient=auto_orient,
            clean_shadows_lines=clean_shadows_lines,
            clean_looseleaf=clean_looseleaf,
            clean_bleedthrough=eff_bleed,
        )
        proc_w, proc_h = meta["proc_size"]
        orig_w, orig_h = meta["orig_size"]
        coord_info = meta["coord_info"]
        red_margin_x = meta["red_margin_x"]

        if self._is_cancelled(cancel_event):
            return _cancelled_result((orig_w, orig_h))

        from core.hebocr.page.segment import segment_page

        do_verify_180 = self.check_upside_down if verify_180 is None else bool(verify_180)
        flipped_180 = False
        if progress_callback:
            progress_callback(6, 100, "Segmenting page lines...")
        cached_seg: Optional[Tuple[Any, Any, float]] = segment_page(img, rtl=(active_lang != "en"))

        # Upfront fast (~50ms) printed/sefer auto-detection when preset='auto':
        # Detects printed Hebrew, English, mixed, pointed Chumash, and Rashi pages BEFORE loading
        # Mishkefet/TrOCR or running 50s handwriting Stage 2 beam search!
        upfront_verified_upright = False
        if eff_doc_mode is None and preset_key == "auto" and cached_seg and cached_seg[0]:
            detected_mode, probe_flipped, probe_seg, probe_img = self._detect_printed_doc_mode_upfront(
                img,
                cached_seg,
                active_lang=active_lang,
                check_180=do_verify_180,
                cancel_event=cancel_event,
            )
            if detected_mode in ("printed", "sefer"):
                eff_doc_mode = detected_mode
                upfront_verified_upright = True
                cached_seg = probe_seg
                if probe_flipped:
                    img = probe_img
                    flipped_180 = True
                    if red_margin_x is not None:
                        red_margin_x = proc_w - red_margin_x

        if self._is_cancelled(cancel_event):
            return _cancelled_result((orig_w, orig_h))

        if eff_doc_mode == "sefer":
            if not self.is_sefer_ready():
                if progress_callback:
                    progress_callback(8, 100, "Loading offline Sefer / Rashi / Niqqud OCR engine...")
                self.load_sefer_model()
        elif eff_doc_mode == "printed":
            if not self.is_printed_ready():
                if progress_callback:
                    progress_callback(8, 100, "Loading offline typed/printed OCR engine...")
                self.load_printed_model()
        else:
            if active_lang in ("he", "he+en"):
                self.load_model()
            if active_lang == "en":
                if progress_callback:
                    progress_callback(8, 100, "Loading offline English OCR engine...")
                self.load_english_model()
            elif active_lang == "he+en":
                # Prepare lightweight lazy wrapper — weights load on-demand ONLY if a line needs English OCR!
                self._ensure_english_recognizer_stub()

        if self._is_cancelled(cancel_event):
            return _cancelled_result((orig_w, orig_h))

        if do_verify_180 and not upfront_verified_upright:
            if progress_callback:
                progress_callback(10, 100, "Checking page orientation...")
            img, flipped_180, cached_seg = self.verify_upright_orientation_with_seg(
                img,
                language_mode=active_lang,
                doc_mode=eff_doc_mode,
                pre_segmented=cached_seg,
            )
            if flipped_180 and red_margin_x is not None:
                red_margin_x = proc_w - red_margin_x

        if self._is_cancelled(cancel_event):
            return _cancelled_result((orig_w, orig_h))

        # Per-call Hebrew decode configuration (never mutates shared self._recognizer!)
        if eff_high_acc and active_lang in ("he", "he+en"):
            word_lm = self._sync_word_lm_with_learning(learning_engine)
            hebrew_read_kwargs: Dict[str, Any] = {
                "beam_width": self.HIGH_ACC_BEAM_WIDTH,
                "word_lm": word_lm,
                "word_weight": self.HIGH_ACC_WORD_WEIGHT if word_lm is not None else 0.0,
            }
        else:
            hebrew_read_kwargs = {
                "beam_width": 0,
                "word_lm": None,
                "word_weight": 0.0,
            }

        if eff_doc_mode in ("printed", "sefer"):
            from core.hebocr.page.segment import segment_page

            if cached_seg is not None and not flipped_180:
                crops, boxes, angle = cached_seg
            else:
                crops, boxes, angle = segment_page(img, rtl=(active_lang != "en"))

            vlm_crops_by_idx = {i: c for i, c in enumerate(crops)}
            if not crops:
                line_records = []
            else:
                active_rec = self._sefer_recognizer if eff_doc_mode == "sefer" else self._printed_recognizer
                engine_tag = "sefer" if eff_doc_mode == "sefer" else "printed"
                p_texts, p_confs, p_langs = active_rec.read(
                    crops,
                    language_mode=active_lang,
                    return_confidence=True,
                    return_languages=True,
                    progress_callback=progress_callback,
                    cancel_event=cancel_event,
                )
                line_records = [
                    {
                        "text": t,
                        "confidence": c,
                        "box": {"x": b.x, "y": b.y, "w": b.w, "h": b.h},
                        "skew": angle,
                        "language": lang,
                        "engine": engine_tag,
                    }
                    for t, c, b, lang in zip(p_texts, p_confs, boxes, p_langs)
                ]
                if active_lang == "he+en" and len(line_records) >= 2:
                    line_records, vlm_crops_by_idx = self._normalize_bilingual_ltr_rows(
                        line_records, vlm_crops_by_idx, img
                    )
        elif active_lang == "he":
            if cached_seg is not None and not flipped_180:
                seg_for_he = cached_seg
            else:
                from core.hebocr.page.segment import segment_page
                seg_for_he = segment_page(img)

            raw_results = self._recognizer.read_page(
                img,
                pre_segmented=seg_for_he,
                cancel_event=cancel_event,
                progress_callback=progress_callback,
                **hebrew_read_kwargs,
            )

            if isinstance(raw_results, tuple) and len(raw_results) == 2:
                _, line_records = raw_results
            elif isinstance(raw_results, list):
                line_records = raw_results
            else:
                line_records = [raw_results]
            vlm_crops_by_idx = {i: c for i, c in enumerate(seg_for_he[0])} if seg_for_he and seg_for_he[0] else {}
        else:
            from core.bilingual_ocr import recognize_lines_bilingual
            from core.hebocr.page.segment import segment_page

            if cached_seg is not None and not flipped_180:
                crops, boxes, angle = cached_seg
            else:
                crops, boxes, angle = segment_page(img, rtl=(active_lang != "en"))

            vlm_crops_by_idx = {i: c for i, c in enumerate(crops)}
            if not crops:
                line_records = []
            else:
                english_read_kwargs: Dict[str, Any] = {
                    "num_beams": 3 if eff_high_acc else 1,
                }
                texts, confs, langs = recognize_lines_bilingual(
                    crops=crops,
                    hebrew_recognizer=self._recognizer,
                    english_recognizer=self._english_recognizer,
                    lexicon=self._ensure_hebrew_lexicon(),
                    language_mode=active_lang,
                    progress_callback=progress_callback,
                    hebrew_read_kwargs=hebrew_read_kwargs,
                    english_read_kwargs=english_read_kwargs,
                    cancel_event=cancel_event,
                )
                line_records = [
                    {
                        "text": t,
                        "confidence": c,
                        "box": {"x": b.x, "y": b.y, "w": b.w, "h": b.h},
                        "skew": angle,
                        "language": lang,
                    }
                    for t, c, b, lang in zip(texts, confs, boxes, langs)
                ]

                # On LTR-dominant bilingual pages, re-order same-row fragments left-to-right
                # (segment_page ran rtl=True before language was known) and stitch left-margin
                # numbered markers (e.g. '5)') back onto their adjacent body line.
                if active_lang == "he+en" and len(line_records) >= 2:
                    line_records, vlm_crops_by_idx = self._normalize_bilingual_ltr_rows(
                        line_records, vlm_crops_by_idx, img
                    )

        # When preset='auto', transparently rescue typed/printed Hebrew or English lines
        if eff_doc_mode is None and preset_key == "auto" and line_records and not self._is_cancelled(cancel_event):
            self._maybe_upgrade_lines_with_printed(
                vlm_crops_by_idx,
                line_records,
                active_lang=active_lang,
                cancel_event=cancel_event,
            )

        # Optional strictly-local Ollama VLM refinement for uncertain (<0.65) or mixed lines
        vlm_refined_count = 0
        if eff_vlm and line_records and not self._is_cancelled(cancel_event):
            from core.local_vlm import is_local_loopback_url, is_local_vlm_available, refine_line_with_local_vlm

            vlm_url = os.environ.get("OHR_HAKSAV_LOCAL_VLM_URL", "http://127.0.0.1:11434")
            if is_local_loopback_url(vlm_url) and is_local_vlm_available(endpoint=vlm_url):
                if progress_callback:
                    progress_callback(92, 100, "Refining uncertain lines with local VLM...")
                for r_idx, rec_item in enumerate(line_records):
                    if self._is_cancelled(cancel_event):
                        break
                    if not isinstance(rec_item, dict):
                        continue
                    r_conf = float(rec_item.get("confidence", 1.0))
                    r_lang = str(rec_item.get("language", active_lang))
                    if r_conf < 0.65 or r_lang == "mixed":
                        crop_im = vlm_crops_by_idx.get(r_idx)
                        if crop_im is None and isinstance(rec_item.get("box"), dict):
                            bx = rec_item["box"]
                            x1 = max(0, int(bx.get("x", 0)))
                            y1 = max(0, int(bx.get("y", 0)))
                            x2 = min(img.size[0], x1 + max(1, int(bx.get("w", 1))))
                            y2 = min(img.size[1], y1 + max(1, int(bx.get("h", 1))))
                            if x2 > x1 and y2 > y1:
                                crop_im = img.crop((x1, y1, x2, y2))
                        if crop_im is not None:
                            refined = refine_line_with_local_vlm(
                                crop_im,
                                str(rec_item.get("text", "")),
                                language_hint=active_lang,
                                endpoint=vlm_url,
                            )
                            if refined:
                                rec_item["text"] = refined
                                rec_item["confidence"] = max(r_conf, 0.78)
                                rec_item["vlm_refined"] = True
                                vlm_refined_count += 1

        if self._is_cancelled(cancel_event):
            return _cancelled_result((orig_w, orig_h))

        total_lines = len(line_records)
        lines_data = []
        full_text_lines = []
        total_corrections = 0

        for idx, line_item in enumerate(line_records):
            if self._is_cancelled(cancel_event):
                return _cancelled_result((orig_w, orig_h))

            if progress_callback and active_lang == "he":
                pct = 20 + int((idx / max(1, total_lines)) * 75)
                progress_callback(pct, 100, f"Reading line {idx + 1} of {total_lines}...")

            if isinstance(line_item, dict):
                raw_line_text = str(line_item.get("text", "")).strip()
                confidence = float(line_item.get("confidence", 1.0))
                box = line_item.get("box", None)
                skew = float(line_item.get("skew", 0.0))
                line_lang = str(line_item.get("language", active_lang if active_lang != "he+en" else "he"))
                line_engine = str(line_item.get("engine", "handwriting"))
            else:
                raw_line_text = getattr(line_item, "text", str(line_item)).strip()
                confidence = getattr(line_item, "confidence", 1.0)
                box = getattr(line_item, "box", None)
                skew = getattr(line_item, "skew", 0.0)
                line_lang = active_lang if active_lang != "he+en" else "he"
                line_engine = "handwriting"

            if not raw_line_text or raw_line_text.startswith("{'text'") or raw_line_text.startswith("[{'text'"):
                continue

            # Filter out stray border/margin noise boxes (bypassed in manual Region Selection for margin notes)
            if filter_margin_noise and isinstance(box, dict):
                bx = float(box.get("x", 0))
                by = float(box.get("y", 0))
                bw = float(box.get("w", 0))
                bh = float(box.get("h", 0))
                clean_len = len(
                    raw_line_text.replace(" ", "")
                    .replace("'", "")
                    .replace('"', "")
                    .replace("׳", "")
                    .replace("״", "")
                )

                is_list_marker = bool(_LIST_MARKER_RE.match(raw_line_text))

                # 1. Tiny 1-2 char sliver hugging the top/bottom paper edge
                if (by < 18 or (by + bh) > proc_h - 12) and clean_len <= 2 and bh < 60:
                    continue

                # 2. Tiny 1-3 char noise blob strictly inside the empty binder-hole margin outside red_margin_x
                #    (preserve handwritten numbered list markers like '1)', '2)', '1.' in the left margin!)
                if red_margin_x is not None and clean_len <= 3 and bw < proc_w * 0.12:
                    if not (is_list_marker and bx >= proc_w * 0.015):
                        if red_margin_x < proc_w * 0.5 and (bx + bw) < (red_margin_x - 10):
                            continue
                        if red_margin_x >= proc_w * 0.5 and bx > (red_margin_x + 10):
                            continue

                # 3. Single stray character box smaller than 8% width on extreme left/right edge
                if (
                    clean_len <= 1
                    and not (is_list_marker and bx >= proc_w * 0.015)
                    and (bx < proc_w * 0.06 or (bx + bw) > proc_w * 0.96)
                    and bw < proc_w * 0.08
                ):
                    continue

            # Strip single isolated phantom Hebrew edge letters caused by thin paper border strokes (handwriting only)
            if line_lang != "en" and line_engine not in ("printed", "sefer", "digital_pdf"):
                raw_line_text = re.sub(r"^[ןך]\s+", "", raw_line_text)
                raw_line_text = re.sub(r"\s+[ןך]$", "", raw_line_text)
            raw_line_text = raw_line_text.strip()
            if not raw_line_text:
                continue

            if learning_engine:
                allow_cursive = line_engine not in ("printed", "sefer", "digital_pdf")
                try:
                    clean_text, applied = learning_engine.apply_corrections(
                        raw_line_text,
                        line_lang=line_lang,
                        allow_cursive_swaps=allow_cursive,
                    )
                except TypeError:
                    try:
                        clean_text, applied = learning_engine.apply_corrections(raw_line_text, line_lang=line_lang)
                    except TypeError:
                        # Safe fallback for legacy/mock learning_engine taking only (text,)
                        if line_lang != "en":
                            clean_text, applied = learning_engine.apply_corrections(raw_line_text)
                        else:
                            clean_text, applied = raw_line_text, []
                total_corrections += len(applied)
            else:
                clean_text = raw_line_text
                applied = []

            # Map bounding box from deskewed/preprocessed/warped OCR coordinates back to displayed image pixels!
            mapped_box = box
            if isinstance(box, dict):
                work_box = dict(box)
                if flipped_180:
                    work_box = {
                        "x": int(proc_w - work_box.get("x", 0) - work_box.get("w", 0)),
                        "y": int(proc_h - work_box.get("y", 0) - work_box.get("h", 0)),
                        "w": int(work_box.get("w", 0)),
                        "h": int(work_box.get("h", 0)),
                    }
                mapped_box = _map_box_to_original(
                    work_box,
                    coord_info,
                    orig_w,
                    orig_h,
                    skew=skew,
                    proc_size=(proc_w, proc_h),
                )

            lines_data.append({
                "index": len(lines_data),
                "text": clean_text,
                "raw_text": raw_line_text,
                "confidence": confidence,
                "box": mapped_box,
                "skew": skew,
                "language": line_lang,
                "engine": line_engine,
                "applied": applied,
            })
            if clean_text:
                full_text_lines.append(clean_text)

        if progress_callback:
            progress_callback(100, 100, "Done!")

        return {
            "lines": lines_data,
            "full_text": "\n".join(full_text_lines),
            "corrections_applied": total_corrections,
            "image_size": (orig_w, orig_h),
            "language_mode": active_lang,
            "handwriting_preset": preset_key,
            "doc_mode": eff_doc_mode
            or (
                "sefer"
                if lines_data and all(ln.get("engine") == "sefer" for ln in lines_data)
                else (
                    "printed"
                    if lines_data and all(ln.get("engine") == "printed" for ln in lines_data)
                    else "handwriting"
                )
            ),
            "vlm_refined_count": vlm_refined_count,
            "was_auto_oriented_90": bool(meta.get("was_auto_oriented_90", False)),
            "flipped_180": bool(flipped_180),
        }
