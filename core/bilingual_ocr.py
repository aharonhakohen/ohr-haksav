# -*- coding: utf-8 -*-
"""
TorahNotesOCR (Ohr HaKsav) - Offline Bilingual Hebrew + English OCR Module.

Combines:
  - Mishkefet-v1 (offline Hebrew handwriting CTC neural recognizer)
  - Microsoft TrOCR-small-handwritten (offline English handwritten & printed ViT encoder-decoder)
  - Hebrew lexicon validation (model_assets/hebrew_words.pkl) + English word/phonotactic scoring
  - Two-stage line & intra-line mixed-script routing:
      * Stage 1: Whole-line dual recognition & confidence/lexicon scoring for fast pure-Hebrew / pure-English routing
      * Stage 2: Ink-valley horizontal word/span segmentation for lines mixing Hebrew and English on the same line,
                 reassembled in logical Unicode BiDi order.
"""

from __future__ import annotations

import os
import pickle
import re
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import cv2
import numpy as np
import torch
from PIL import Image

# Valid OCR language modes
VALID_LANGUAGE_MODES = ("he", "he+en", "en")
DEFAULT_ENGLISH_MODEL_ID = "microsoft/trocr-small-handwritten"
ENGLISH_MODEL_DIRNAME = "trocr-small-handwritten"

_HEBREW_CHAR_RE = re.compile(r"[\u0590-\u05FF]")
_LATIN_CHAR_RE = re.compile(r"[A-Za-z]")
_HEBREW_PREFIXES = ("ב", "ה", "ו", "כ", "ל", "מ", "ש")

# Compact high-frequency English & Torah-transliteration word set for fast offline lexicon scoring
_COMMON_ENGLISH_WORDS = frozenset({
    "a", "about", "above", "after", "again", "against", "all", "also", "am", "an", "and", "any",
    "are", "as", "at", "be", "because", "been", "before", "being", "below", "between", "both",
    "but", "by", "can", "could", "did", "do", "does", "doing", "down", "during", "each", "few",
    "for", "from", "further", "had", "has", "have", "having", "he", "her", "here", "hers", "him",
    "his", "how", "i", "if", "in", "into", "is", "it", "its", "just", "me", "more", "most", "my",
    "no", "nor", "not", "now", "of", "off", "on", "once", "only", "or", "other", "our", "out",
    "over", "own", "same", "she", "should", "so", "some", "such", "than", "that", "the", "their",
    "them", "then", "there", "these", "they", "this", "those", "through", "to", "too", "under",
    "until", "up", "very", "was", "we", "were", "what", "when", "where", "which", "while", "who",
    "whom", "why", "will", "with", "would", "you", "your",
    # Common verbs/nouns/study note terms
    "see", "note", "notes", "page", "pages", "chapter", "section", "verse", "line", "part", "book",
    "case", "cases", "law", "laws", "rule", "rules", "answer", "question", "proof", "reason",
    "explain", "explains", "explanation", "means", "meaning", "says", "said", "asks", "asked",
    "holds", "hold", "agrees", "argues", "writes", "wrote", "brings", "quotes", "cites", "comment",
    "comments", "summary", "review", "test", "exam", "class", "lecture", "shiur", "date", "name",
    "day", "week", "month", "year", "time", "first", "second", "third", "next", "last", "new",
    "old", "good", "bad", "great", "small", "big", "long", "short", "high", "low", "right", "left",
    "true", "false", "yes", "hello", "world", "english", "hebrew", "mixed", "text", "ocr", "one",
    "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "make", "made", "take",
    "give", "get", "got", "go", "goes", "went", "come", "came", "know", "think", "look", "want",
    "use", "find", "tell", "ask", "work", "seem", "feel", "try", "leave", "call", "need", "become",
    "must", "may", "might", "shall", "even", "still", "well", "back", "there", "however", "therefore",
    "since", "although", "though", "without", "within", "according", "example", "different", "similar",
    "point", "points", "person", "people", "man", "men", "woman", "child", "house", "home", "place",
    "hand", "head", "word", "words", "number", "fact", "way", "thing", "things", "life", "money",
    # Common Torah / Yeshiva English transliterations
    "torah", "gemara", "mishna", "mishnah", "rashi", "tosfos", "tosafos", "rambam", "ramban",
    "rashba", "ritva", "ran", "rosh", "rif", "tur", "shulchan", "aruch", "halacha", "halachah",
    "mitzvah", "mitzvos", "shabbos", "shabbat", "pesach", "sukkos", "yom", "tov", "bava", "kama",
    "metzia", "basra", "brachos", "berachos", "kesubos", "gittin", "kiddushin", "sanhedrin",
    "makkos", "shevuos", "chullin", "yevamos", "nedarim", "nazir", "sotah", "megillah", "taanis",
    "moed", "katan", "chagigah", "yoma", "rosh", "hashanah", "beitzah", "eruvin", "pesachim",
    "rabbi", "rav", "rebbe", "abaye", "rava", "hillel", "shammai", "akiva", "meir", "yehuda",
    "shimon", "elazar", "yochanan", "chazal", "pasuk", "parsha", "parshas", "bereishis", "shemos",
    "vayikra", "bamidbar", "devarim", "daf", "amud", "perek", "siman", "seif", "sugya", "kasha",
    "terutz", "machlokes", "shita", "sevara", "kal", "vachomer", "gezeira", "shava", "issur",
    "heter", "mutar", "assur", "chayav", "patur", "kasher", "pasul", "tamei", "tahor",
})

_ENGLISH_VOWELS = frozenset("aeiouyAEIOUY")


def normalize_language_mode(mode: Optional[str]) -> str:
    """Normalizes user/API language mode strings into 'he', 'he+en', or 'en'."""
    if not mode:
        return "he"
    val = str(mode).strip().lower().replace(" ", "")
    if val in ("he", "heb", "hebrew"):
        return "he"
    if val in ("en", "eng", "english"):
        return "en"
    if val in ("he+en", "en+he", "heb+eng", "eng+heb", "both", "mixed", "bilingual", "hebrew+english"):
        return "he+en"
    return "he"


def resolve_english_model_dir(base_model_dir: Optional[str] = None) -> str:
    """Finds the local offline TrOCR English model directory."""
    env_dir = os.environ.get("OHR_HAKSAV_ENGLISH_MODEL_DIR")
    if env_dir and os.path.exists(os.path.join(env_dir, "config.json")):
        return env_dir

    candidates: List[str] = []
    if base_model_dir:
        candidates.append(os.path.join(base_model_dir, ENGLISH_MODEL_DIRNAME))

    if getattr(sys, "frozen", False):
        root_dir = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    else:
        root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    candidates.extend([
        os.path.join(root_dir, "model_assets", ENGLISH_MODEL_DIRNAME),
        os.path.join(root_dir, "models", ENGLISH_MODEL_DIRNAME),
    ])

    for cand in candidates:
        if os.path.exists(os.path.join(cand, "config.json")):
            return cand
    return candidates[0]


def english_model_exists(base_model_dir: Optional[str] = None) -> bool:
    """Returns True if the local offline English TrOCR model files are present."""
    d = resolve_english_model_dir(base_model_dir)
    return (
        os.path.isfile(os.path.join(d, "config.json"))
        and os.path.isfile(os.path.join(d, "sentencepiece.bpe.model"))
        and (
            os.path.isfile(os.path.join(d, "model.safetensors"))
            or os.path.isfile(os.path.join(d, "pytorch_model.bin"))
        )
    )


class HebrewLexicon:
    """Fast O(1) Hebrew word frequency lookup backed by model_assets/hebrew_words.pkl."""

    def __init__(self, model_dir: Optional[str] = None):
        self.model_dir = model_dir
        self._counts: Optional[Dict[str, int]] = None
        self._loaded = False

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        candidates: List[str] = []
        if self.model_dir:
            candidates.append(os.path.join(self.model_dir, "hebrew_words.pkl"))
        root_dir = (
            getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
            if getattr(sys, "frozen", False)
            else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )
        candidates.append(os.path.join(root_dir, "model_assets", "hebrew_words.pkl"))
        for path in candidates:
            if os.path.isfile(path):
                try:
                    with open(path, "rb") as f:
                        data = pickle.load(f)
                    if isinstance(data, dict) and isinstance(data.get("counts"), dict):
                        self._counts = data["counts"]
                    elif isinstance(data, dict):
                        self._counts = data
                    return
                except Exception:
                    pass
        self._counts = {}

    def is_valid_word(self, token: str) -> bool:
        """Checks if a Hebrew token (or stripped prefix / abbreviation) is a known Hebrew word."""
        self._ensure_loaded()
        clean = token.strip(".,:;!?()[]{}-–—/\\|")
        if not clean:
            return False
        # Hebrew acronyms / abbreviations with geresh or gershayim (e.g. רש"י, תוס', נפק"מ)
        if ("'" in clean or '"' in clean) and _HEBREW_CHAR_RE.search(clean):
            letters_only = "".join(_HEBREW_CHAR_RE.findall(clean))
            if 2 <= len(letters_only) <= 6:
                return True
        letters_only = "".join(_HEBREW_CHAR_RE.findall(clean))
        if not letters_only:
            return False
        if not self._counts:
            return len(letters_only) >= 2
        if self._counts.get(letters_only, 0) >= 3:
            return True
        # Check stripping common single-letter Hebrew prefixes (ב, ה, ו, כ, ל, מ, ש)
        if len(letters_only) >= 3 and letters_only[0] in _HEBREW_PREFIXES:
            if self._counts.get(letters_only[1:], 0) >= 5:
                return True
        if len(letters_only) >= 4 and letters_only[0] == "ו" and letters_only[1] in _HEBREW_PREFIXES:
            if self._counts.get(letters_only[2:], 0) >= 5:
                return True
        return False


def _preprocess_trocr_image(img: Image.Image) -> torch.Tensor:
    """
    Pure-PIL preprocessing for TrOCR-small (384x384 RGB normalized to [-1, 1]).
    Avoids requiring torchvision in lightweight CPU/Docker/PyInstaller builds.
    """
    im = img.convert("RGB")
    # Tightly crop excessive blank margins so small text fills the 384x384 input cleanly
    gray = np.asarray(im.convert("L"))
    bg = float(np.percentile(gray, 90)) if gray.size > 0 else 255.0
    ink_mask = gray < max(160.0, bg - 28.0)
    if np.any(ink_mask):
        ys, xs = np.where(ink_mask)
        pad_x = max(6, int((xs.max() - xs.min()) * 0.03))
        pad_y = max(4, int((ys.max() - ys.min()) * 0.08))
        x1 = max(0, int(xs.min()) - pad_x)
        y1 = max(0, int(ys.min()) - pad_y)
        x2 = min(im.width, int(xs.max()) + pad_x + 1)
        y2 = min(im.height, int(ys.max()) + pad_y + 1)
        if (x2 - x1) >= 8 and (y2 - y1) >= 8:
            im = im.crop((x1, y1, x2, y2))

    im = im.resize((384, 384), Image.BICUBIC)
    arr = np.asarray(im, dtype=np.float32) / 255.0
    arr = (arr - 0.5) / 0.5
    return torch.from_numpy(arr).permute(2, 0, 1)


class EnglishRecognizer:
    """
    Offline English handwriting + printed text line recognizer powered by
    Microsoft TrOCR-small-handwritten (~62M params, CPU-friendly, ~100ms/line).
    """

    def __init__(
        self,
        model_dir: Optional[str] = None,
        device: Optional[str] = None,
        allow_download: bool = True,
    ):
        self.model_dir = model_dir or resolve_english_model_dir()
        self.device = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
        self.allow_download = allow_download
        self._model = None
        self._sp = None
        self._is_loaded = False

    def is_ready(self) -> bool:
        return self._is_loaded and self._model is not None and self._sp is not None

    def load(self) -> None:
        if self.is_ready():
            return

        try:
            import sentencepiece as spm
            from transformers import VisionEncoderDecoderModel
        except ImportError as exc:
            raise ImportError(
                "Bilingual Hebrew + English OCR requires 'transformers' and 'sentencepiece'. "
                "Install them with: pip install transformers sentencepiece"
            ) from exc

        local_ready = english_model_exists(os.path.dirname(self.model_dir))
        if not local_ready and not os.path.isfile(os.path.join(self.model_dir, "config.json")):
            if not self.allow_download:
                raise FileNotFoundError(
                    f"Offline English OCR model not found at: {self.model_dir}. "
                    f"Run 'python scripts/download_model.py --english' to download it."
                )
            os.makedirs(self.model_dir, exist_ok=True)
            from huggingface_hub import hf_hub_download
            import shutil

            sp_dl = hf_hub_download(DEFAULT_ENGLISH_MODEL_ID, "sentencepiece.bpe.model")
            shutil.copy2(sp_dl, os.path.join(self.model_dir, "sentencepiece.bpe.model"))
            model = VisionEncoderDecoderModel.from_pretrained(DEFAULT_ENGLISH_MODEL_ID)
            model.save_pretrained(self.model_dir)
        else:
            model = VisionEncoderDecoderModel.from_pretrained(self.model_dir, local_files_only=True)

        sp_path = os.path.join(self.model_dir, "sentencepiece.bpe.model")
        self._sp = spm.SentencePieceProcessor(model_file=sp_path)
        self._model = model.to(self.device).eval()
        self._is_loaded = True

    def _decode_ids(self, ids: List[int]) -> str:
        # Fairseq/XLMRoberta ID mapping: 0=<s>, 1=<pad>, 2=</s>, 3=<unk>, sp_id = id - 1 for id >= 4
        sp_ids = [i - 1 for i in ids if i >= 4]
        text = self._sp.decode(sp_ids).strip()
        # Clean stray leading/trailing underscore artifacts TrOCR occasionally emits on blank margins
        text = re.sub(r"\s*_{2,}\s*", " ", text).strip()
        return text

    @torch.no_grad()
    def read(
        self,
        images: List[Image.Image],
        batch_size: int = 8,
        return_confidence: bool = False,
        max_new_tokens: int = 64,
    ) -> Any:
        """Recognizes a list of line or word crops in batches."""
        if not images:
            return ([], []) if return_confidence else []

        self.load()
        texts: List[str] = []
        confs: List[float] = []

        for start in range(0, len(images), batch_size):
            chunk = images[start : start + batch_size]
            batch_px = torch.stack([_preprocess_trocr_image(im) for im in chunk]).to(self.device)
            out = self._model.generate(
                batch_px,
                max_new_tokens=max_new_tokens,
                output_scores=True,
                return_dict_in_generate=True,
            )
            seqs = out.sequences.cpu()
            scores = out.scores  # tuple of (batch, vocab) tensors per generated step

            for b_idx in range(len(chunk)):
                seq_ids = seqs[b_idx].tolist()
                decoded = self._decode_ids(seq_ids)
                texts.append(decoded)

                # Mean max-probability over emitted non-pad/non-eos tokens
                step_probs: List[float] = []
                for step_idx, step_logits in enumerate(scores):
                    tok_id = seq_ids[step_idx + 1] if (step_idx + 1) < len(seq_ids) else 2
                    if tok_id in (0, 1, 2):
                        break
                    prob = float(torch.softmax(step_logits[b_idx], dim=-1).max().item())
                    step_probs.append(prob)
                conf = float(sum(step_probs) / len(step_probs)) if step_probs else 0.0
                confs.append(conf)

        if return_confidence:
            return texts, confs
        return texts


def score_hebrew_hypothesis(text: str, confidence: float, lexicon: HebrewLexicon) -> Tuple[float, float]:
    """
    Scores a Mishkefet Hebrew reading by combining acoustic confidence and Hebrew lexicon validity.
    Returns (composite_score, valid_word_ratio).
    """
    stripped = text.strip()
    if not stripped:
        return 0.0, 0.0

    tokens = [tok for tok in re.split(r"\s+", stripped) if tok]
    heb_tokens = [tok for tok in tokens if _HEBREW_CHAR_RE.search(tok)]
    if not heb_tokens:
        # Pure digits/punctuation — neutral
        return confidence * 0.65, 0.5

    valid = sum(1 for tok in heb_tokens if lexicon.is_valid_word(tok))
    valid_ratio = valid / float(len(heb_tokens))
    # Composite score heavily rewards real Hebrew words so gibberish Hebrew from English input scores low
    score = 0.55 * confidence + 0.45 * valid_ratio
    return score, valid_ratio


def _is_plausible_english_token(token: str) -> Tuple[bool, bool]:
    """
    Returns (is_known_word, is_plausible_english_or_number).
    """
    clean = token.strip(".,:;!?()[]{}\"'/-–—")
    if not clean:
        return False, False
    # Numbers / daf citations like "24a", "12b", "123", "3.14"
    if re.fullmatch(r"\d+[abAB]?([.,:-]\d+[abAB]?)?", clean):
        return True, True
    lower = clean.lower()
    if lower in _COMMON_ENGLISH_WORDS:
        return True, True
    # Must be mostly ASCII letters (allow apostrophes/hyphens like "don't", "well-known")
    if not re.fullmatch(r"[A-Za-z][A-Za-z'\-]*", clean):
        return False, False
    if len(clean) == 1:
        return lower in ("a", "i", "p", "v"), lower in ("a", "i", "p", "v", "b", "c")
    # Real English words (including transliterated names) almost always contain a vowel
    has_vowel = any(ch in _ENGLISH_VOWELS for ch in clean)
    # Reject bizarre repeated consonants or 5+ consecutive consonants
    bad_cluster = bool(re.search(r"[^aeiouyAEIOUY'\-]{5,}", clean))
    return False, (has_vowel and not bad_cluster)


def score_english_hypothesis(text: str, confidence: float) -> Tuple[float, float]:
    """
    Scores a TrOCR English reading by combining model confidence with English word/phonotactic plausibility.
    Returns (composite_score, plausible_ratio).
    """
    stripped = text.strip()
    if not stripped:
        return 0.0, 0.0

    tokens = [tok for tok in re.split(r"\s+", stripped) if tok]
    if not tokens:
        return 0.0, 0.0

    known_hits = 0
    plausible_hits = 0
    for tok in tokens:
        is_known, is_plaus = _is_plausible_english_token(tok)
        if is_known:
            known_hits += 1
        if is_plaus:
            plausible_hits += 1

    known_ratio = known_hits / float(len(tokens))
    plausible_ratio = plausible_hits / float(len(tokens))
    lex_score = 0.60 * plausible_ratio + 0.40 * known_ratio
    score = 0.58 * confidence + 0.42 * lex_score
    return score, plausible_ratio


def split_line_into_word_crops(line_img: Image.Image) -> List[Tuple[int, int, Image.Image]]:
    """
    Splits a single line image horizontally into word/span crops using vertical ink projection valleys.
    Returns a list of (x1, x2, crop_img) sorted left-to-right (ascending x1).
    """
    rgb = line_img.convert("RGB")
    gray = np.asarray(rgb.convert("L"), dtype=np.uint8)
    h, w = gray.shape
    if w < 40 or h < 10:
        return [(0, w, rgb)]

    # Flatten lighting gently and binarize ink
    blur = cv2.GaussianBlur(gray, (0, 0), sigmaX=max(h / 6.0, 3.0))
    flat = np.clip(gray.astype(np.float32) / np.maximum(blur.astype(np.float32), 1.0) * 200.0, 0, 255).astype(np.uint8)
    _, binary = cv2.threshold(flat, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    # Vertical ink projection (column ink counts)
    col_ink = (binary > 0).sum(axis=0)
    # A column is considered blank space if it has <= 1 ink pixel
    is_space = col_ink <= 1

    # Measure ink-occupied spans
    raw_spans: List[Tuple[int, int]] = []
    in_span = False
    start_x = 0
    for x in range(w):
        if not is_space[x] and not in_span:
            start_x = x
            in_span = True
        elif is_space[x] and in_span:
            raw_spans.append((start_x, x))
            in_span = False
    if in_span:
        raw_spans.append((start_x, w))

    if len(raw_spans) <= 1:
        return [(0, w, rgb)]

    # Inter-word gap threshold: typically ~0.26 * line_height (adaptive to font/handwriting size)
    gaps = [raw_spans[i + 1][0] - raw_spans[i][1] for i in range(len(raw_spans) - 1)]
    min_word_gap = max(6, int(round(h * 0.24)))
    if gaps:
        # If there are distinct large gaps, also ensure we don't split inside letters
        med_gap = float(np.median(gaps))
        min_word_gap = max(min_word_gap, int(round(med_gap * 1.45)))

    merged: List[Tuple[int, int]] = [raw_spans[0]]
    for x1, x2 in raw_spans[1:]:
        prev_x1, prev_x2 = merged[-1]
        if (x1 - prev_x2) < min_word_gap:
            merged[-1] = (prev_x1, x2)
        else:
            merged.append((x1, x2))

    # Drop tiny noise specks narrower than 4px
    merged = [(x1, x2) for x1, x2 in merged if (x2 - x1) >= 4]
    if len(merged) <= 1:
        return [(0, w, rgb)]

    pad = max(3, int(round(h * 0.08)))
    crops: List[Tuple[int, int, Image.Image]] = []
    for x1, x2 in merged:
        cx1 = max(0, x1 - pad)
        cx2 = min(w, x2 + pad)
        crops.append((x1, x2, rgb.crop((cx1, 0, cx2, h))))
    return crops


def _reassemble_bidi_spans(spans: List[Tuple[str, str]]) -> str:
    """
    Reassembles visually left-to-right spans [(lang, text), ...] into logical Unicode BiDi order.
    - If Hebrew is present and >= English character count -> RTL base order (rightmost span first),
      while each English span's internal words remain in LTR order.
    - Otherwise -> LTR base order (leftmost span first).
    """
    non_empty = [(lang, txt.strip()) for lang, txt in spans if txt.strip()]
    if not non_empty:
        return ""
    if len(non_empty) == 1:
        return non_empty[0][1]

    heb_chars = sum(len(_HEBREW_CHAR_RE.findall(txt)) for lang, txt in non_empty if lang == "he")
    lat_chars = sum(len(_LATIN_CHAR_RE.findall(txt)) for lang, txt in non_empty if lang == "en")

    if heb_chars >= lat_chars and heb_chars > 0:
        # RTL base sentence: rightmost visual span comes first in logical Unicode string
        ordered = list(reversed(non_empty))
    else:
        # LTR base sentence: leftmost visual span comes first
        ordered = non_empty

    return " ".join(txt for _, txt in ordered)


def recognize_lines_bilingual(
    crops: List[Image.Image],
    hebrew_recognizer: Any,
    english_recognizer: EnglishRecognizer,
    lexicon: HebrewLexicon,
    language_mode: str = "he+en",
    progress_callback: Optional[Callable[[int, int, str], None]] = None,
) -> Tuple[List[str], List[float], List[str]]:
    """
    Recognizes segmented line crops according to `language_mode`:
      - 'he': Hebrew only (Mishkefet-v1)
      - 'en': English only (TrOCR-small-handwritten)
      - 'he+en': Simultaneous Hebrew + English (handles both mixed-page and mixed-line!)

    Returns (texts, confidences, detected_langs) where each detected_lang is 'he', 'en', or 'mixed'.
    """
    mode = normalize_language_mode(language_mode)
    if not crops:
        return [], [], []

    if mode == "he":
        texts, confs = hebrew_recognizer.read(crops, return_confidence=True)
        return texts, confs, ["he"] * len(crops)

    if mode == "en":
        if progress_callback:
            progress_callback(35, 100, "Reading English lines...")
        texts, confs = english_recognizer.read(crops, return_confidence=True)
        return texts, confs, ["en"] * len(crops)

    # --- Mode: 'he+en' (Simultaneous Hebrew + English) ---
    if progress_callback:
        progress_callback(20, 100, "Scanning lines with Hebrew engine...")
    heb_texts, heb_confs = hebrew_recognizer.read(crops, return_confidence=True, emitting_only=True)

    if progress_callback:
        progress_callback(48, 100, "Scanning lines with English engine...")
    en_texts, en_confs = english_recognizer.read(crops, return_confidence=True)

    final_texts: List[str] = []
    final_confs: List[float] = []
    final_langs: List[str] = []

    total = len(crops)
    for idx, crop in enumerate(crops):
        if progress_callback:
            pct = 65 + int((idx / max(1, total)) * 28)
            progress_callback(pct, 100, f"Resolving Hebrew/English on line {idx + 1} of {total}...")

        h_txt, h_conf = heb_texts[idx], heb_confs[idx]
        e_txt, e_conf = en_texts[idx], en_confs[idx]

        h_score, h_valid = score_hebrew_hypothesis(h_txt, h_conf, lexicon)
        e_score, e_valid = score_english_hypothesis(e_txt, e_conf)

        # Fast path 1: Clearly pure Hebrew line
        if (
            (h_score >= e_score + 0.14 and h_valid >= 0.45 and e_conf < 0.78)
            or (h_conf >= 0.82 and h_valid >= 0.70 and h_score > e_score and e_conf < 0.78)
        ):
            final_texts.append(h_txt)
            final_confs.append(h_conf)
            final_langs.append("he")
            continue

        # Fast path 2: Clearly pure English line
        if (
            (e_score >= h_score + 0.14 and e_valid >= 0.60 and h_valid < 0.35)
            or (e_conf >= 0.80 and e_valid >= 0.85 and e_score > h_score)
        ):
            final_texts.append(e_txt)
            final_confs.append(e_conf)
            final_langs.append("en")
            continue

        # Stage 2: Ambiguous or mixed Hebrew+English line -> split into word crops & classify per span
        word_crops = split_line_into_word_crops(crop)
        if len(word_crops) >= 2:
            w_imgs = [wc[2] for wc in word_crops]
            w_heb_texts, w_heb_confs = hebrew_recognizer.read(w_imgs, return_confidence=True, emitting_only=True)
            w_en_texts, w_en_confs = english_recognizer.read(w_imgs, return_confidence=True, max_new_tokens=24)

            word_langs: List[str] = []
            for wi in range(len(word_crops)):
                wh_s, _ = score_hebrew_hypothesis(w_heb_texts[wi], w_heb_confs[wi], lexicon)
                we_s, _ = score_english_hypothesis(w_en_texts[wi], w_en_confs[wi])
                word_langs.append("en" if we_s > wh_s else "he")

            # Only use mixed assembly if BOTH scripts actually appear on this line
            if "he" in word_langs and "en" in word_langs:
                # Merge consecutive same-language word boxes into contiguous spans and re-read with full context
                merged_spans: List[Tuple[str, int, int]] = []
                for (x1, x2, _), wlang in zip(word_crops, word_langs):
                    if merged_spans and merged_spans[-1][0] == wlang:
                        prev_lang, prev_x1, _ = merged_spans[-1]
                        merged_spans[-1] = (prev_lang, prev_x1, x2)
                    else:
                        merged_spans.append((wlang, x1, x2))

                lw, lh = crop.size
                pad = max(3, int(round(lh * 0.08)))
                span_results: List[Tuple[str, str]] = []
                span_confs: List[float] = []
                for slang, sx1, sx2 in merged_spans:
                    scrop = crop.crop((max(0, sx1 - pad), 0, min(lw, sx2 + pad), lh))
                    if slang == "en":
                        stxt_list, sconf_list = english_recognizer.read([scrop], return_confidence=True, max_new_tokens=48)
                    else:
                        stxt_list, sconf_list = hebrew_recognizer.read([scrop], return_confidence=True, emitting_only=True)
                    span_results.append((slang, stxt_list[0]))
                    span_confs.append(sconf_list[0])

                combined_text = _reassemble_bidi_spans(span_results)
                if combined_text:
                    final_texts.append(combined_text)
                    final_confs.append(float(sum(span_confs) / max(1, len(span_confs))))
                    final_langs.append("mixed")
                    continue

        # Fallback: pick higher-scoring whole-line hypothesis
        if e_score > h_score:
            final_texts.append(e_txt)
            final_confs.append(e_conf)
            final_langs.append("en")
        else:
            final_texts.append(h_txt)
            final_confs.append(h_conf)
            final_langs.append("he")

    return final_texts, final_confs, final_langs
